from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

from kiln.config import get_settings
from kiln.domain.schemas import LaunchPlanRecord
from kiln.execution.journal import append_audit_event, atomic_write_json


def approve_plan_interactive(launch_id: str, console: Console | None = None) -> dict:
    """Prompt operator for `APPROVE <hash-prefix>` and bind full SHA-256 plan hash."""
    con = console or Console()
    s = get_settings()
    plan_path = s.state_dir / "launches" / f"{launch_id}.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"Launch plan not found: {plan_path}")

    plan = LaunchPlanRecord.model_validate_json(plan_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    if now > datetime.fromisoformat(plan.expires_at):
        append_audit_event(launch_id, "APPROVAL_EXPIRED", {"expires_at": plan.expires_at})
        raise RuntimeError("Approval window expired; re-plan required.")

    full_hash = plan.plan_hash()
    prefix = full_hash[:8]
    con.print(f"[bold yellow]Approval Required[/] for launch [cyan]{launch_id}[/]")
    con.print(f"Product: [bold]{plan.manifest.product_name}[/] | Full hash: [dim]{full_hash}[/]")
    con.print(f"Type [bold green]APPROVE {prefix}[/] to authorize Flagsmith writes (anything else aborts):")

    reply = Prompt.ask("Confirm", console=con).strip()
    if reply != f"APPROVE {prefix}":
        append_audit_event(launch_id, "APPROVAL_REJECTED", {"reply": reply})
        raise RuntimeError("Approval rejected by operator; zero external writes performed.")

    approval_record = {
        "launch_id": launch_id,
        "plan_hash": full_hash,
        "manifest_hash": plan.manifest.canonical_hash(),
        "approved_at": now.isoformat(),
        "status": "APPROVED",
    }
    atomic_write_json(s.state_dir / "approvals" / f"{launch_id}.json", approval_record)
    append_audit_event(launch_id, "APPROVAL_GRANTED", approval_record)
    return approval_record
