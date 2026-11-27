from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
import pytest

from kiln.config import get_settings
from kiln.domain.schemas import EligibilitySpec, LaunchPlanRecord, LaunchState, ProductManifest
from kiln.execution.executor import StagedExecutor
from kiln.execution.journal import atomic_write_json
from kiln.execution.undo import disable_offering
from kiln.flagsmith.admin import FlagsmithAdminAdapter


class _FakeFlagsmithAPI:
    """Stateful in-memory Flagsmith Management API mock for httpx.MockTransport."""

    def __init__(self) -> None:
        self.features: list[dict] = []
        self.feature_states: list[dict] = []
        self.segments: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self._next_id = 100

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        self.calls.append((method, path))

        if method == "GET" and path.endswith("/features/"):
            return httpx.Response(200, json={"results": self.features})
        if method == "POST" and path.endswith("/features/"):
            body = json.loads(request.content)
            fid = self._next_id
            self._next_id += 1
            feat = {"id": fid, "name": body["name"], "default_enabled": body.get("default_enabled", False)}
            self.features.append(feat)
            self.feature_states.append({"id": fid + 1000, "feature": fid, "enabled": feat["default_enabled"], "feature_segment": None})
            return httpx.Response(201, json=feat)
        if method == "GET" and path.endswith("/featurestates/"):
            return httpx.Response(200, json={"results": self.feature_states})
        if method == "POST" and path.endswith("/featurestates/"):
            body = json.loads(request.content)
            sid = self._next_id
            self._next_id += 1
            st = {"id": sid, **body}
            self.feature_states.append(st)
            return httpx.Response(201, json=st)
        if method == "PATCH" and "/featurestates/" in path:
            state_id = int(path.rstrip("/").split("/")[-1])
            body = json.loads(request.content)
            for st in self.feature_states:
                if st["id"] == state_id:
                    st.update(body)
                    return httpx.Response(200, json=st)
            return httpx.Response(404, json={"detail": "Not found"})
        if method == "GET" and path.endswith("/segments/"):
            return httpx.Response(200, json={"results": self.segments})
        if method == "POST" and path.endswith("/segments/"):
            body = json.loads(request.content)
            seg_id = self._next_id
            self._next_id += 1
            seg = {"id": seg_id, **body}
            self.segments.append(seg)
            return httpx.Response(201, json=seg)
        return httpx.Response(404, json={"detail": f"Unhandled {method} {path}"})


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FLAGSMITH_PROJECT_ID", "56839")
    monkeypatch.setenv("FLAGSMITH_LAUNCH_ENV_ID", "env_test")
    monkeypatch.setenv("FLAGSMITH_WRITE_TOKEN", "test_token")
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str(Path("data").resolve()))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _make_plan(launch_id: str, snap_hash: str) -> LaunchPlanRecord:
    manifest = ProductManifest(
        product_id="business-starter",
        product_name="AI Business Starter",
        price_minor=249900,
        resolved_modules=["basic_chat", "document_analysis", "storage", "collaboration", "auth"],
        excluded_modules=["premium_model"],
        limits={"storage_gb": 10, "team_seats": 5},
        eligibility=EligibilitySpec(country="IN", account_type="SMB", prospect_rollout_pct=10),
        cost_minor=100000,
        margin_bps=5998,
        min_margin_bps=3000,
        environment_id="env_test",
    )
    return LaunchPlanRecord(
        launch_id=launch_id,
        manifest=manifest,
        operations=[],
        before_snapshot_hash=snap_hash,
        policy_hash="pol_1",
        registry_hash="reg_1",
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
    )


def test_missing_approval_blocks_all_writes(isolated_env: Path):
    api = _FakeFlagsmithAPI()
    admin = FlagsmithAdminAdapter(transport=httpx.MockTransport(api.handler))
    plan = _make_plan("lnch_no_approval", admin.snapshot("env_test")["hash"])
    atomic_write_json(isolated_env / "state" / "launches" / "lnch_no_approval.json", plan.model_dump())

    api.calls.clear()
    with pytest.raises(RuntimeError, match="Missing approval"):
        StagedExecutor(admin=admin).execute("lnch_no_approval")
    assert api.calls == []


def test_stale_snapshot_rejects_with_zero_writes(isolated_env: Path):
    api = _FakeFlagsmithAPI()
    admin = FlagsmithAdminAdapter(transport=httpx.MockTransport(api.handler))
    plan = _make_plan("lnch_stale", "outdated_snapshot_hash")
    atomic_write_json(isolated_env / "state" / "launches" / "lnch_stale.json", plan.model_dump())
    atomic_write_json(isolated_env / "state" / "approvals" / "lnch_stale.json", {"plan_hash": plan.plan_hash(), "status": "APPROVED"})

    with pytest.raises(RuntimeError, match="STALE_APPROVAL"):
        StagedExecutor(admin=admin).execute("lnch_stale")
    assert not any(m in ("POST", "PATCH") for m, _ in api.calls)


def test_staged_execution_and_undo(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    api = _FakeFlagsmithAPI()
    admin = FlagsmithAdminAdapter(transport=httpx.MockTransport(api.handler))
    plan = _make_plan("lnch_ok", admin.snapshot("env_test")["hash"])
    atomic_write_json(isolated_env / "state" / "launches" / "lnch_ok.json", plan.model_dump())
    atomic_write_json(isolated_env / "state" / "approvals" / "lnch_ok.json", {"plan_hash": plan.plan_hash(), "status": "APPROVED"})

    monkeypatch.setattr(
        "kiln.execution.executor.run_verification_matrix",
        lambda flag_key: {"flag_key": flag_key, "total_tenants": 400, "eligible_exposed": 20, "wrong_country_exposed": 0, "wrong_account_type_exposed": 0, "passed": True},
    )

    res = StagedExecutor(admin=admin).execute("lnch_ok")
    assert res["state"] == LaunchState.LIVE.value

    undo_res = disable_offering("lnch_ok", admin=admin)
    assert undo_res["enabled"] is False


def test_failed_matrix_triggers_gate_off_containment(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    api = _FakeFlagsmithAPI()
    admin = FlagsmithAdminAdapter(transport=httpx.MockTransport(api.handler))
    plan = _make_plan("lnch_fail", admin.snapshot("env_test")["hash"])
    atomic_write_json(isolated_env / "state" / "launches" / "lnch_fail.json", plan.model_dump())
    atomic_write_json(isolated_env / "state" / "approvals" / "lnch_fail.json", {"plan_hash": plan.plan_hash(), "status": "APPROVED"})

    monkeypatch.setattr(
        "kiln.execution.executor.run_verification_matrix",
        lambda flag_key: {"flag_key": flag_key, "total_tenants": 400, "eligible_exposed": 0, "wrong_country_exposed": 1, "wrong_account_type_exposed": 0, "passed": False},
    )

    with pytest.raises(RuntimeError, match="Verification matrix failed"):
        StagedExecutor(admin=admin).execute("lnch_fail")

    status = json.loads((isolated_env / "state" / "status" / "lnch_fail.json").read_text(encoding="utf-8"))
    assert status["state"] == LaunchState.FAILED_SAFE.value
    avail_feat = next(f for f in api.features if f["name"] == "kiln_business_starter_available")
    base_state = next(s for s in api.feature_states if s["feature"] == avail_feat["id"] and s["feature_segment"] is None)
    assert base_state["enabled"] is False
