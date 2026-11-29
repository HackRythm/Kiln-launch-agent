from __future__ import annotations

import json
from typing import Any

from kiln.config import get_settings
from kiln.domain.schemas import LaunchPlanRecord, LaunchState
from kiln.flagsmith.evaluator import FlagsmithEvaluator


def load_tenant(tenant_id: str) -> dict[str, Any]:
    """Load a server-derived synthetic tenant record from data/tenants.json."""
    s = get_settings()
    tenants = json.loads((s.data_dir / "tenants.json").read_text(encoding="utf-8"))
    match = next((t for t in tenants if t["id"] == tenant_id), None)
    if not match:
        raise KeyError(f"Unknown tenant '{tenant_id}' in {s.data_dir / 'tenants.json'}")
    return match


def list_live_offerings() -> list[tuple[LaunchPlanRecord, dict[str, Any]]]:
    """Return all LIVE launch plans paired with their status records."""
    s = get_settings()
    status_dir = s.state_dir / "status"
    if not status_dir.exists():
        return []
    live: list[tuple[LaunchPlanRecord, dict[str, Any]]] = []
    for st_file in sorted(status_dir.glob("*.json")):
        st = json.loads(st_file.read_text(encoding="utf-8"))
        if st.get("state") != LaunchState.LIVE.value:
            continue
        plan_file = s.state_dir / "launches" / st_file.name
        if plan_file.exists():
            plan = LaunchPlanRecord.model_validate_json(plan_file.read_text(encoding="utf-8"))
            live.append((plan, st))
    return live


def get_catalog_for_tenant(tenant_id: str, evaluator: FlagsmithEvaluator | None = None) -> list[dict[str, Any]]:
    """Query Flagsmith SDK with server-derived tenant traits to list eligible live offers."""
    tenant = load_tenant(tenant_id)
    ev = evaluator or FlagsmithEvaluator()
    traits = {
        "country": tenant["country"],
        "account_type": tenant["account_type"],
        "prospect": "true",
    }
    offers: list[dict[str, Any]] = []
    for plan, st in list_live_offerings():
        avail_flag = st["avail_flag"]
        if ev.is_feature_enabled(avail_flag, tenant_id=tenant_id, traits=traits):
            m = plan.manifest
            offers.append(
                {
                    "product_id": m.product_id,
                    "product_name": m.product_name,
                    "price_minor": m.price_minor,
                    "currency": m.currency,
                    "interval": m.interval,
                    "modules": m.resolved_modules,
                    "limits": m.limits,
                    "avail_flag": avail_flag,
                    "launch_id": plan.launch_id,
                }
            )
    return offers
