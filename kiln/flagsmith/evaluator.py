from __future__ import annotations

from flagsmith import Flagsmith
from kiln.config import get_settings


class FlagsmithEvaluator:
    """Official Flagsmith Python SDK evaluator using server-derived identity traits."""

    def __init__(self, sdk_key: str | None = None, sdk_url: str | None = None):
        s = get_settings()
        self.sdk_key = sdk_key or s.flagsmith_launch_sdk_key
        base = (sdk_url or s.flagsmith_sdk_url).rstrip("/")
        self.client = Flagsmith(environment_key=self.sdk_key, api_url=f"{base}/") if self.sdk_key else None

    def is_feature_enabled(self, flag_key: str, tenant_id: str, traits: dict[str, str | int | bool]) -> bool:
        if not self.client:
            raise RuntimeError("FLAGSMITH_LAUNCH_SDK_KEY is not configured")
        flags = self.client.get_identity_flags(identifier=tenant_id, traits=traits)
        return bool(flags.is_feature_enabled(flag_key))
