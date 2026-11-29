from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol
import httpx

from kiln.config import get_settings


class FlagsmithReader(Protocol):
    """Read-only interface exposed to planner/discovery."""

    def list_features(self) -> list[dict[str, Any]]: ...
    def snapshot(self, environment_id: str) -> dict[str, Any]: ...


class FlagsmithAdminAdapter:
    """Flagsmith Management API adapter using httpx with explicit timeouts and no blind write retries."""

    def __init__(
        self,
        api_url: str | None = None,
        token: str | None = None,
        project_id: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        s = get_settings()
        self.api_url = (api_url or s.flagsmith_api_url).rstrip("/")
        self.token = token or s.flagsmith_write_token or s.flagsmith_read_token
        self.project_id = project_id or s.flagsmith_project_id
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.api_url,
            headers={"Authorization": f"Api-Key {self.token}"},
            timeout=15.0,
            transport=self._transport,
        )

    @staticmethod
    def _unwrap(data: Any) -> list[dict[str, Any]]:
        if isinstance(data, dict) and "results" in data:
            return list(data["results"])
        return list(data) if isinstance(data, list) else []

    def list_features(self) -> list[dict[str, Any]]:
        with self._client() as c:
            r = c.get(f"/projects/{self.project_id}/features/")
            r.raise_for_status()
            return self._unwrap(r.json())

    def list_segments(self) -> list[dict[str, Any]]:
        with self._client() as c:
            r = c.get(f"/projects/{self.project_id}/segments/")
            r.raise_for_status()
            return self._unwrap(r.json())

    def snapshot(self, environment_id: str) -> dict[str, Any]:
        with self._client() as c:
            feat_r = c.get(f"/projects/{self.project_id}/features/")
            feat_r.raise_for_status()
            state_r = c.get(f"/environments/{environment_id}/featurestates/")
            state_r.raise_for_status()
            seg_r = c.get(f"/projects/{self.project_id}/segments/")
            seg_r.raise_for_status()
        snap = {
            "features": self._unwrap(feat_r.json()),
            "feature_states": self._unwrap(state_r.json()),
            "segments": self._unwrap(seg_r.json()),
        }
        raw = json.dumps(snap, sort_keys=True, separators=(",", ":"))
        snap["hash"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return snap

    def create_feature(self, name: str, default_enabled: bool = False, initial_value: str | None = None, description: str = "") -> dict[str, Any]:
        existing = next((f for f in self.list_features() if f.get("name") == name), None)
        if existing:
            return existing
        payload: dict[str, Any] = {
            "name": name,
            "type": "STANDARD",
            "default_enabled": default_enabled,
            "description": description,
        }
        if initial_value is not None:
            payload["initial_value"] = initial_value
        with self._client() as c:
            r = c.post(f"/projects/{self.project_id}/features/", json=payload)
            r.raise_for_status()
            return r.json()

    @staticmethod
    def _v2_value(val: str | None) -> dict[str, Any]:
        return {"type": "unicode", "string_value": val}

    def set_flag_state(self, environment_id: str, feature_id: int, enabled: bool, value: str | None = None) -> dict[str, Any]:
        with self._client() as c:
            states = self._unwrap(c.get(f"/environments/{environment_id}/featurestates/").raise_for_status().json())
            match = next((s for s in states if s.get("feature") == feature_id and s.get("feature_segment") is None), None)
            if not match:
                raise RuntimeError(f"Base feature state not found for feature={feature_id} in env={environment_id}")

            if match.get("environment_feature_version"):
                num_env = match["environment"]
                val = value if value is not None else match.get("feature_state_value")
                fs_payload: dict[str, Any] = {
                    "feature": feature_id,
                    "enabled": enabled,
                    "feature_state_value": self._v2_value(str(val) if val is not None else None),
                }
                r = c.post(
                    f"/environments/{num_env}/features/{feature_id}/versions/",
                    json={"publish_immediately": True, "feature_states_to_update": [fs_payload]},
                )
                r.raise_for_status()
                return r.json()

            body: dict[str, Any] = {"enabled": enabled}
            if value is not None:
                body["feature_state_value"] = value
            r = c.patch(f"/environments/{environment_id}/featurestates/{match['id']}/", json=body)
            r.raise_for_status()
            return r.json()

    def create_segment(self, name: str, country: str, account_type: str, rollout_pct: int) -> dict[str, Any]:
        existing = next((s for s in self.list_segments() if s.get("name") == name), None)
        if existing:
            return existing
        payload = {
            "name": name,
            "project": int(self.project_id),
            "rules": [
                {
                    "type": "ALL",
                    "rules": [
                        {"type": "ANY", "conditions": [{"property": "country", "operator": "EQUAL", "value": country}]},
                        {"type": "ANY", "conditions": [{"property": "account_type", "operator": "EQUAL", "value": account_type}]},
                        {"type": "ANY", "conditions": [{"property": "prospect", "operator": "EQUAL", "value": "true"}]},
                        {"type": "ANY", "conditions": [{"property": None, "operator": "PERCENTAGE_SPLIT", "value": str(rollout_pct)}]},
                    ],
                }
            ],
        }
        with self._client() as c:
            r = c.post(f"/projects/{self.project_id}/segments/", json=payload)
            r.raise_for_status()
            return r.json()

    def set_segment_override(self, environment_id: str, feature_id: int, segment_id: int, enabled: bool, priority: int = 0) -> dict[str, Any]:
        with self._client() as c:
            states = self._unwrap(c.get(f"/environments/{environment_id}/featurestates/").raise_for_status().json())
            base = next((s for s in states if s.get("feature") == feature_id and s.get("feature_segment") is None), None)
            existing = next(
                (s for s in states if s.get("feature") == feature_id and isinstance(s.get("feature_segment"), dict) and s["feature_segment"].get("segment") == segment_id),
                None,
            )

            if base and base.get("environment_feature_version"):
                num_env = base["environment"]
                ver_uuid = base["environment_feature_version"]
                ver_states = self._unwrap(
                    c.get(f"/environments/{num_env}/features/{feature_id}/versions/{ver_uuid}/featurestates/").raise_for_status().json()
                )
                ver_existing = next(
                    (s for s in ver_states if isinstance(s.get("feature_segment"), dict) and s["feature_segment"].get("segment") == segment_id),
                    None,
                )
                key = "feature_states_to_update" if ver_existing else "feature_states_to_create"
                fs_payload: dict[str, Any] = {
                    "feature": feature_id,
                    "enabled": enabled,
                    "feature_state_value": self._v2_value(None),
                    "feature_segment": {"segment": segment_id, "priority": priority},
                }
                if ver_existing:
                    fs_payload["id"] = ver_existing["id"]
                    fs_payload["feature_segment"]["priority"] = ver_existing["feature_segment"].get("priority", priority)
                r = c.post(
                    f"/environments/{num_env}/features/{feature_id}/versions/",
                    json={"publish_immediately": True, key: [fs_payload]},
                )
                r.raise_for_status()
                return r.json()

            if existing:
                r = c.patch(f"/environments/{environment_id}/featurestates/{existing['id']}/", json={"enabled": enabled})
                r.raise_for_status()
                return r.json()
            r = c.post(
                f"/environments/{environment_id}/featurestates/",
                json={
                    "feature": feature_id,
                    "enabled": enabled,
                    "feature_segment": {"segment": segment_id, "priority": priority},
                },
            )
            r.raise_for_status()
            return r.json()

    def read_back(self, environment_id: str, feature_id: int) -> list[dict[str, Any]]:
        with self._client() as c:
            states = self._unwrap(c.get(f"/environments/{environment_id}/featurestates/").raise_for_status().json())
            return [s for s in states if s.get("feature") == feature_id]

    def reconcile(self, environment_id: str, feature_name: str) -> dict[str, Any] | None:
        feat = next((f for f in self.list_features() if f.get("name") == feature_name), None)
        if not feat:
            return None
        return {"feature": feat, "states": self.read_back(environment_id, feat["id"])}
