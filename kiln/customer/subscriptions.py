from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from kiln.config import get_settings
from kiln.customer.catalog import get_catalog_for_tenant
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.flagsmith.evaluator import FlagsmithEvaluator


def subscribe_tenant(
    tenant_id: str,
    product_id: str,
    evaluator: FlagsmithEvaluator | None = None,
) -> dict[str, Any]:
    """Recheck prospect eligibility via Flagsmith SDK and write a local synthetic subscription record."""
    offers = get_catalog_for_tenant(tenant_id, evaluator=evaluator)
    offer = next((o for o in offers if o["product_id"] == product_id), None)
    if not offer:
        raise PermissionError(f"Tenant '{tenant_id}' is not eligible for '{product_id}' (or product is not LIVE).")

    s = get_settings()
    sub_path = s.state_dir / "subscriptions" / f"{tenant_id}.json"
    existing: dict[str, Any] = {}
    if sub_path.exists():
        existing = json.loads(sub_path.read_text(encoding="utf-8"))

    if product_id in existing:
        return existing[product_id]

    record = {
        "subscription_id": f"sub_{uuid.uuid4().hex[:10]}",
        "tenant_id": tenant_id,
        "product_id": product_id,
        "product_name": offer["product_name"],
        "modules": offer["modules"],
        "limits": offer["limits"],
        "launch_id": offer["launch_id"],
        "status": "ACTIVE",
        "sandbox_billing": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    existing[product_id] = record
    atomic_write_json(sub_path, existing)
    append_audit_event(offer["launch_id"], "SANDBOX_SUBSCRIPTION", record)
    return record


def get_tenant_subscriptions(tenant_id: str) -> dict[str, dict[str, Any]]:
    s = get_settings()
    sub_path = s.state_dir / "subscriptions" / f"{tenant_id}.json"
    if not sub_path.exists():
        return {}
    return json.loads(sub_path.read_text(encoding="utf-8"))
