from __future__ import annotations

import json
from kiln.config import get_settings
from kiln.execution.journal import append_audit_event
from kiln.flagsmith.admin import FlagsmithAdminAdapter


def disable_offering(launch_id: str, admin: FlagsmithAdminAdapter | None = None) -> dict:
    """Disable offering availability flag after explicit operator undo confirmation."""
    s = get_settings()
    status_path = s.state_dir / "status" / f"{launch_id}.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    avail_flag = status["avail_flag"]
    adm = admin or FlagsmithAdminAdapter()
    rec = adm.reconcile(s.flagsmith_launch_env_id, avail_flag)
    if not rec:
        raise RuntimeError(f"Feature {avail_flag} not found in Flagsmith")
    adm.set_flag_state(s.flagsmith_launch_env_id, rec["feature"]["id"], enabled=False)
    append_audit_event(launch_id, "UNDO_GATE_OFF", {"avail_flag": avail_flag})
    return {"launch_id": launch_id, "avail_flag": avail_flag, "enabled": False}
