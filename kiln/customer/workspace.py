from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from kiln.config import get_settings
from kiln.customer.catalog import load_tenant
from kiln.customer.subscriptions import get_tenant_subscriptions
from kiln.execution.journal import atomic_write_json


def _require_entitlement(tenant_id: str, module_id: str) -> dict[str, Any]:
    load_tenant(tenant_id)
    subs = get_tenant_subscriptions(tenant_id)
    active = [s for s in subs.values() if s.get("status") == "ACTIVE"]
    if not active:
        raise PermissionError(f"Tenant '{tenant_id}' has no active sandbox subscription.")

    modules: set[str] = set()
    limits: dict[str, int] = {}
    for sub in active:
        modules.update(sub.get("modules", []))
        for k, v in sub.get("limits", {}).items():
            limits[k] = max(limits.get(k, 0), int(v))

    if module_id not in modules:
        raise PermissionError(f"Module '{module_id}' is not enabled in tenant '{tenant_id}' entitlements.")
    return {"modules": sorted(modules), "limits": limits}


def run_document_analysis(tenant_id: str, text: str) -> dict[str, Any]:
    """Functional sandbox operation: deterministic word count, top terms, and summary."""
    _require_entitlement(tenant_id, "document_analysis")
    _require_entitlement(tenant_id, "storage")
    tokens = re.findall(r"[A-Za-z0-9']+", text.lower())
    top_terms = [w for w, _ in Counter(tokens).most_common(5)]
    words = text.split()
    summary = " ".join(words[:20]) + ("..." if len(words) > 20 else "")
    return {
        "operation": "document_analysis",
        "word_count": len(words),
        "top_terms": top_terms,
        "summary": summary,
    }


def add_team_seat(tenant_id: str, member_email: str) -> dict[str, Any]:
    """Functional sandbox operation: enforce configured team_seats limit."""
    ent = _require_entitlement(tenant_id, "collaboration")
    seat_cap = ent["limits"].get("team_seats", 5)

    s = get_settings()
    seats_path = s.state_dir / "workspace" / f"{tenant_id}_seats.json"
    members: list[str] = json.loads(seats_path.read_text(encoding="utf-8")) if seats_path.exists() else []
    if member_email in members:
        return {"operation": "collaboration", "member": member_email, "seats_used": len(members), "seat_cap": seat_cap}
    if len(members) >= seat_cap:
        raise PermissionError(f"Team seat cap ({seat_cap}) reached for tenant '{tenant_id}'.")
    members.append(member_email)
    atomic_write_json(seats_path, members)
    return {"operation": "collaboration", "member": member_email, "seats_used": len(members), "seat_cap": seat_cap}


def run_simulated_module(tenant_id: str, module_id: str) -> dict[str, Any]:
    """Explicitly labeled simulated handler for basic_chat / storage; denies unentitled modules like premium_model."""
    _require_entitlement(tenant_id, module_id)
    return {
        "operation": module_id,
        "simulated": True,
        "detail": f"Simulated local handler executed for '{module_id}' (not a production service).",
    }
