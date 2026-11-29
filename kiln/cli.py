from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
import typer
from rich.console import Console

load_dotenv()
from rich.prompt import Confirm, Prompt
from rich.table import Table

from kiln.agent.loop import plan_intent
from kiln.agent.providers import configured_provider
from kiln.config import get_settings
from kiln.customer.catalog import get_catalog_for_tenant
from kiln.customer.subscriptions import subscribe_tenant
from kiln.customer.workspace import add_team_seat, run_document_analysis, run_simulated_module
from kiln.domain.adapter import (
    discovery_from_flagsmith_reader,
    legacy_policy_to_operational_policy,
    result_to_launch_plan,
)
from kiln.domain.compiler import compile_product
from kiln.domain.registry import load_policy, load_registry
from kiln.domain.schemas import DiffOperation, Discovery, IntentSpec, LaunchPlanRecord
from kiln.execution.approval import approve_plan_interactive
from kiln.execution.executor import StagedExecutor
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.execution.undo import disable_offering
from kiln.flagsmith.admin import FlagsmithAdminAdapter
from kiln.receipt import write_receipt
from kiln.ui import ACCENT, CORAL, DIM, EMERALD, MUTED, ROSE, TEAL, render_banner, render_help_panel, render_matrix_result, render_plan_result, render_tool_event
from kiln.verify.matrix import run_verification_matrix

app = typer.Typer(name="kiln", help="Kiln — Forge business intent into a live, verified product.")
console = Console()


def _read_only_admin() -> FlagsmithAdminAdapter:
    s = get_settings()
    token = s.flagsmith_read_token or s.flagsmith_write_token
    return FlagsmithAdminAdapter(api_url=s.flagsmith_api_url, token=token, project_id=s.flagsmith_project_id)


def _build_planned_operations(product_id: str, country: str, account_type: str, rollout_pct: int) -> list[DiffOperation]:
    slug = product_id.replace("-", "_")
    return [
        DiffOperation(resource_type="feature", action="create", target=f"kiln_{slug}_manifest"),
        DiffOperation(resource_type="feature", action="create", target=f"kiln_{slug}_available", after={"enabled": False}),
        DiffOperation(
            resource_type="segment",
            action="create",
            target=f"kiln_{slug}_eligible",
            after={"country": country, "account_type": account_type, "rollout_pct": rollout_pct},
        ),
        DiffOperation(resource_type="segment_override", action="enable", target=f"kiln_{slug}_available"),
    ]


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    """Interactive planning shell when invoked without subcommands."""
    if ctx.invoked_subcommand is not None:
        return
    s = get_settings()
    provider_label = f"Gemini ({s.gemini_model})" if s.gemini_enabled else f"Ollama ({s.ollama_model})"
    render_banner(console, provider_label, s.flagsmith_api_url)
    console.print(f"[{DIM}]Type a launch prompt, or [bold {TEAL}]/help[/] for slash commands ([bold {TEAL}]/exit[/] to quit).[/]")
    last_launch_id: str | None = None
    while True:
        console.print()
        try:
            raw = Prompt.ask(f"[bold {ACCENT}]kiln[/] [bold {TEAL}]❯[/]", console=console).strip()
        except (EOFError, KeyboardInterrupt):
            console.print(f"\n[{DIM}]Session ended.[/]")
            break
        if not raw:
            continue
        if raw.lower().startswith("kiln "):
            raw = raw[5:].strip()
        low = raw.lower()
        cmd_word = low.split(maxsplit=1)[0]
        if cmd_word in {"exit", "quit", "/exit", "/quit"}:
            console.print(f"[{DIM}]Session ended.[/]")
            break
        if cmd_word in {"/help", "help"}:
            render_help_panel(console)
            continue
        if cmd_word in {"/clear", "clear"}:
            console.clear()
            render_banner(console, provider_label, s.flagsmith_api_url)
            continue
        if cmd_word in {"/doctor", "doctor"}:
            doctor()
            continue
        if cmd_word in {"/discover", "discover"}:
            discover()
            continue
        if cmd_word in {"/approve", "approve"}:
            parts = raw.split(maxsplit=1)
            lid = parts[1].strip() if len(parts) > 1 else last_launch_id
            if not lid:
                console.print(f"[{ROSE}]No launch ID specified and no prior plan in this session.[/]")
            else:
                approve(lid)
            continue
        if cmd_word in {"/verify", "verify"}:
            parts = raw.split(maxsplit=1)
            lid = parts[1].strip() if len(parts) > 1 else last_launch_id
            if not lid:
                console.print(f"[{ROSE}]No launch ID specified and no prior plan in this session.[/]")
            else:
                verify(lid)
            continue
        if cmd_word in {"/catalog", "catalog"}:
            parts = raw.split(maxsplit=1)
            if len(parts) < 2:
                console.print(f"[{ROSE}]Usage: /catalog <tenant_id>[/]")
            else:
                catalog(parts[1].strip())
            continue
        if cmd_word in {"/undo", "undo"}:
            parts = raw.split(maxsplit=1)
            lid = parts[1].strip() if len(parts) > 1 else last_launch_id
            if not lid:
                console.print(f"[{ROSE}]Usage: /undo <launch_id>[/]")
            else:
                undo(lid)
            continue
        if cmd_word in {"/audit", "audit"}:
            parts = raw.split(maxsplit=1)
            lid = parts[1].strip() if len(parts) > 1 else last_launch_id
            if not lid:
                console.print(f"[{ROSE}]Usage: /audit <launch_id>[/]")
            else:
                audit(lid)
            continue
        if cmd_word in {"/receipt", "receipt"}:
            parts = raw.split(maxsplit=1)
            lid = parts[1].strip() if len(parts) > 1 else last_launch_id
            if not lid:
                console.print(f"[{ROSE}]Usage: /receipt <launch_id> (or run after planning/executing a launch)[/]")
            else:
                receipt(lid)
            continue
        if cmd_word in {"/demo", "demo"}:
            from kiln.demo import run_demo
            run_demo()
            continue
        if raw.startswith("/"):
            console.print(f"[{ROSE}]Unknown command '{raw}'. Type /help for commands.[/]")
            continue

        planned_id = _execute_plan(prompt=raw)
        if planned_id:
            last_launch_id = planned_id


@app.command()
def doctor() -> None:
    """Check environment, model config, Flagsmith connectivity, and seeded data."""
    s = get_settings()
    tbl = Table(title="Kiln Doctor", border_style="#67E8F9")
    tbl.add_column("Check")
    tbl.add_column("Status")
    tbl.add_row("data/registry.json", "OK" if (s.data_dir / "registry.json").exists() else "MISSING")
    tbl.add_row("data/policy.json", "OK" if (s.data_dir / "policy.json").exists() else "MISSING")
    tbl.add_row("data/tenants.json", "OK" if (s.data_dir / "tenants.json").exists() else "MISSING")
    tbl.add_row("LLM Provider", f"Gemini ({s.gemini_model})" if s.gemini_enabled else f"Ollama ({s.ollama_model})")
    try:
        feats = _read_only_admin().list_features()
        tbl.add_row("Flagsmith API", f"[#34D399]OK ({len(feats)} features)[/]")
    except Exception as exc:
        tbl.add_row("Flagsmith API", f"[#F87171]FAIL ({exc})[/]")
    console.print(tbl)


@app.command()
def discover() -> None:
    """Intersect live Flagsmith features with data/registry.json."""
    s = get_settings()
    reg = load_registry(s.data_dir / "registry.json")
    disc = discovery_from_flagsmith_reader(_read_only_admin(), s.flagsmith_launch_env_id, reg)
    tbl = Table(title=f"Discovered Capabilities (env={disc.environment_id})", border_style="#67E8F9")
    tbl.add_column("Capability")
    tbl.add_column("Flag Key")
    tbl.add_column("Flagsmith ID")
    for cap_id, cap in reg.capabilities.items():
        fid = disc.flag_ids.get(cap.flag, "[#F87171]MISSING[/]")
        tbl.add_row(cap_id, cap.flag, fid)
    console.print(tbl)


def _execute_plan(
    prompt: Optional[str] = None,
    spec: Optional[Path] = None,
    discovery_file: Optional[Path] = None,
) -> str | None:
    if not prompt and not spec:
        raise typer.BadParameter("Provide either a prompt or --spec <file.json>.")

    s = get_settings()
    reg = load_registry(s.data_dir / "registry.json")
    pol = load_policy(s.data_dir / "policy.json")
    op_pol = legacy_policy_to_operational_policy(json.loads((s.data_dir / "policy.json").read_text(encoding="utf-8")))

    reader = _read_only_admin()
    if discovery_file:
        disc = Discovery.model_validate_json(discovery_file.read_text(encoding="utf-8"))
        snap_hash = "offline_fixture_snapshot"
    else:
        disc = discovery_from_flagsmith_reader(reader, s.flagsmith_launch_env_id, reg)
        snap_hash = reader.snapshot(s.flagsmith_launch_env_id)["hash"]

    if spec:
        console.print("[bold #FBBF24]MODE: SPEC_NO_AI[/]")
        intent = IntentSpec.model_validate_json(spec.read_text(encoding="utf-8"))
        result = compile_product(intent, reg, pol, disc, operational_policy=op_pol)
    else:
        provider = configured_provider()
        result = plan_intent(prompt or "", reg, pol, disc, provider, lambda ev: render_tool_event(console, ev))

    launch_plan: LaunchPlanRecord | None = None
    if result.manifest:
        launch_id = f"lnch_{uuid.uuid4().hex[:8]}"
        m = result.manifest
        ops = _build_planned_operations(
            m.product_id,
            m.spec.eligibility.country,
            m.spec.eligibility.account_type,
            m.spec.eligibility.prospect_rollout_pct,
        )
        launch_plan = result_to_launch_plan(
            result,
            launch_id=launch_id,
            before_snapshot_hash=snap_hash,
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            operations=ops,
            operational_policy=op_pol,
        )
        atomic_write_json(s.state_dir / "launches" / f"{launch_id}.json", launch_plan.model_dump())
        append_audit_event(launch_id, "PLAN_SAVED", {"plan_hash": launch_plan.plan_hash()})

    render_plan_result(console, result, reg, launch_plan)
    return launch_plan.launch_id if launch_plan else None


@app.command()
def plan(
    prompt: Optional[str] = typer.Argument(default=None, help="Natural language launch intent"),
    spec: Optional[Path] = typer.Option(default=None, help="Explicit IntentSpec JSON (non-AI SPEC MODE)"),
    discovery_file: Optional[Path] = typer.Option(default=None, help="Optional offline Discovery JSON fixture"),
) -> None:
    """Plan, validate, and persist an immutable LaunchPlanRecord (zero external writes)."""
    _execute_plan(prompt=prompt, spec=spec, discovery_file=discovery_file)


@app.command()
def approve(launch_id: str) -> None:
    """Explicitly approve a saved plan and run staged Flagsmith activation."""
    approve_plan_interactive(launch_id, console=console)
    res = StagedExecutor().execute(launch_id)
    console.print(f"[bold #34D399]Launch {launch_id} is {res['state']}![/]")
    render_matrix_result(console, res["matrix"])


@app.command()
def verify(launch_id: str) -> None:
    """Run the 400-tenant Flagsmith SDK verification matrix for a launch."""
    s = get_settings()
    st = json.loads((s.state_dir / "status" / f"{launch_id}.json").read_text(encoding="utf-8"))
    res = run_verification_matrix(st["avail_flag"])
    render_matrix_result(console, res)


@app.command()
def catalog(tenant: str = typer.Option(..., "--tenant")) -> None:
    """List live offerings available to a tenant via Flagsmith SDK."""
    offers = get_catalog_for_tenant(tenant)
    if not offers:
        console.print(f"[#FBBF24]No eligible live offers for tenant '{tenant}'.[/]")
        return
    tbl = Table(title=f"Catalog for {tenant}", border_style="#34D399")
    tbl.add_column("Product ID")
    tbl.add_column("Name")
    tbl.add_column("Price")
    tbl.add_column("Modules")
    for o in offers:
        tbl.add_row(o["product_id"], o["product_name"], f"₹{o['price_minor']/100:,.2f}/{o['interval']}", ", ".join(o["modules"]))
    console.print(tbl)


@app.command()
def subscribe(tenant: str = typer.Option(..., "--tenant"), product: str = typer.Option(..., "--product")) -> None:
    """Confirm local synthetic subscription for an eligible tenant."""
    if not Confirm.ask(f"Create local sandbox subscription for '{tenant}' -> '{product}' (no real payment)?", console=console):
        raise typer.Abort()
    sub = subscribe_tenant(tenant, product)
    console.print(f"[bold #34D399]Subscribed![/] ID: {sub['subscription_id']} | Modules: {', '.join(sub['modules'])}")


@app.command()
def workspace(
    tenant: str = typer.Option(..., "--tenant"),
    op: str = typer.Option("document_analysis", "--op", help="document_analysis | collaboration | basic_chat | storage | premium_model"),
    text: str = typer.Option("Kiln automates bounded commercial product launches on Flagsmith.", "--text"),
    member: str = typer.Option("teammate@example.com", "--member"),
) -> None:
    """Run gated sandbox workspace operations for a subscribed tenant."""
    if op == "document_analysis":
        res = run_document_analysis(tenant, text)
    elif op == "collaboration":
        res = add_team_seat(tenant, member)
    else:
        res = run_simulated_module(tenant, op)
    console.print_json(data=res)


@app.command()
def undo(launch_id: str) -> None:
    """Disable offering availability gate in Flagsmith."""
    if not Confirm.ask(f"Disable Flagsmith availability flag for launch '{launch_id}'?", console=console):
        raise typer.Abort()
    res = disable_offering(launch_id)
    console.print(f"[bold #FBBF24]Disabled[/] {res['avail_flag']}")


@app.command()
def audit(launch_id: str) -> None:
    """Show audit events for a launch."""
    s = get_settings()
    path = s.evidence_dir / f"audit_{launch_id}.jsonl"
    if not path.exists():
        console.print(f"[#F87171]No audit log found at {path}[/]")
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        console.print(line)


@app.command()
def receipt(launch_id: str) -> None:
    """Generate a deterministic launch receipt markdown file at receipts/<launch_id>.md."""
    try:
        path = write_receipt(launch_id)
        console.print(f"[bold #34D399]Receipt generated successfully:[/] [white]{path}[/]")
    except Exception as exc:
        console.print(f"[#F87171]Failed to generate receipt: {exc}[/]")
        raise typer.Exit(code=1)


@app.command()
def demo(no_color: bool = typer.Option(False, "--no-color", help="Disable colored output")) -> None:
    """Run offline judge quickstart demo (no Docker, no Ollama, no API keys)."""
    from kiln.demo import run_demo
    code = run_demo(no_color=no_color)
    if code != 0:
        raise typer.Exit(code=code)

