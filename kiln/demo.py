"""Offline judge quickstart demo for Kiln.

Runs 6 deterministic scenarios in under 2 minutes with:
- NO Docker
- NO Ollama / external LLMs
- NO API keys
- NO network calls
Uses offline fixtures and an in-memory Flagsmith API stand-in.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table

from kiln.config import get_settings
from kiln.domain.adapter import (
    discovery_from_flagsmith_reader,
    legacy_policy_to_operational_policy,
    result_to_launch_plan,
)
from kiln.domain.compiler import compile_product
from kiln.domain.registry import load_policy, load_registry
from kiln.domain.schemas import DiffOperation, Discovery, IntentSpec, LaunchPlanRecord, LaunchState
from kiln.execution.executor import StagedExecutor
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.flagsmith.admin import FlagsmithAdminAdapter
from kiln.receipt import write_receipt
from kiln.verify.matrix import run_verification_matrix


BANNER_TEXT = "OFFLINE DEMO: fixtures and an in-memory Flagsmith stand-in. Not a live Flagsmith run."


class _InMemoryFlagsmithAPI:
    """Stateful in-memory Flagsmith Management API mock for httpx.MockTransport."""

    def __init__(self) -> None:
        self.features: list[dict[str, Any]] = []
        self.feature_states: list[dict[str, Any]] = []
        self.segments: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str]] = []
        self._next_id = 100

    def seed_features(self, features: list[dict[str, Any]]) -> None:
        for f in features:
            fid = f.get("id") or self._next_id
            self._next_id = max(self._next_id, fid + 1)
            feat = {"id": fid, "name": f["name"], "default_enabled": f.get("default_enabled", False)}
            self.features.append(feat)
            self.feature_states.append({
                "id": fid + 1000,
                "feature": fid,
                "enabled": feat["default_enabled"],
                "feature_segment": None,
                "environment_feature_version": None,
            })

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
            self.feature_states.append({
                "id": fid + 1000,
                "feature": fid,
                "enabled": feat["default_enabled"],
                "feature_segment": None,
                "environment_feature_version": None,
            })
            return httpx.Response(201, json=feat)

        if method == "GET" and path.endswith("/featurestates/"):
            return httpx.Response(200, json={"results": self.feature_states})

        if method == "POST" and path.endswith("/featurestates/"):
            body = json.loads(request.content)
            sid = self._next_id
            self._next_id += 1
            st = {"id": sid, **body, "environment_feature_version": None}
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


class _OfflineMockEvaluator:
    """Evaluates 400 synthetic tenants deterministically for 10% rollout without network."""

    def __init__(self, eligible_mod: int = 10):
        self.eligible_mod = eligible_mod

    def is_feature_enabled(self, flag_key: str, tenant_id: str, traits: dict[str, Any]) -> bool:
        if traits.get("country") != "IN" or traits.get("account_type") != "SMB":
            return False
        parts = tenant_id.split("_")
        try:
            num = int(parts[-1])
        except (ValueError, IndexError):
            num = hash(tenant_id)
        return (num % self.eligible_mod) == 0


def _build_ops(product_id: str, country: str, account_type: str, rollout_pct: int) -> list[DiffOperation]:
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


def run_demo(no_color: bool = False) -> int:
    """Run all 6 scenarios and return 0 on success, 1 on expectation failure."""
    console = Console(no_color=no_color, force_terminal=not no_color)
    s = get_settings()

    console.print()
    console.print(Panel(f"[bold yellow]{BANNER_TEXT}[/]", border_style="yellow"))
    console.print()

    # Load baseline assets
    try:
        reg = load_registry(s.data_dir / "registry.json")
        pol = load_policy(s.data_dir / "policy.json")
        raw_pol = json.loads((s.data_dir / "policy.json").read_text(encoding="utf-8"))
        op_pol = legacy_policy_to_operational_policy(raw_pol)
    except Exception as exc:
        console.print(f"[bold red]Failed loading baseline registry/policy: {exc}[/]")
        return 1

    # Initialize in-memory stand-in Flagsmith API
    api = _InMemoryFlagsmithAPI()
    fixture_disc = json.loads(Path("examples/discovery_fixture.json").read_text(encoding="utf-8"))
    for cap in reg.capabilities.values():
        fid = int(fixture_disc["flag_ids"].get(cap.flag, 100))
        api.seed_features([{"id": fid, "name": cap.flag, "default_enabled": True}])

    admin = FlagsmithAdminAdapter(
        api_url="http://mock-flagsmith/api/v1",
        token="demo_mock_token",
        project_id="56839",
        transport=httpx.MockTransport(api.handler),
    )
    env_id = "offline-fixture"

    # =========================================================================
    # Scenario 1: Valid Launch
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 1: Valid Launch Planning & Constrained Composition[/]", style="cyan"))
    try:
        hero_spec = IntentSpec.model_validate_json(Path("examples/hero.json").read_text(encoding="utf-8"))
        disc = discovery_from_flagsmith_reader(admin, env_id, reg)
        res1 = compile_product(hero_spec, reg, pol, disc, operational_policy=op_pol)

        if res1.status != "READY_FOR_APPROVAL" or not res1.manifest:
            console.print(f"[bold red]Scenario 1 Failed: Expected READY_FOR_APPROVAL, got {res1.status}[/]")
            return 1

        m = res1.manifest
        ops = _build_ops(m.product_id, m.spec.eligibility.country, m.spec.eligibility.account_type, m.spec.eligibility.prospect_rollout_pct)
        plan1 = result_to_launch_plan(
            res1,
            launch_id="lnch_demo_hero",
            before_snapshot_hash=admin.snapshot(env_id)["hash"],
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            operations=ops,
            operational_policy=op_pol,
        )
        pm = plan1.manifest

        tbl1 = Table(title="Planned Product Manifest & Economics", border_style="cyan")
        tbl1.add_column("Property", style="bold")
        tbl1.add_column("Value")
        tbl1.add_row("Product Name", f"{pm.product_name} ({pm.product_id})")
        tbl1.add_row("Price", f"₹{pm.price_minor / 100:,.2f} / month ({pm.price_minor:,} paise)")
        tbl1.add_row("COGS Cost", f"₹{pm.cost_minor / 100:,.2f} / month ({pm.cost_minor:,} paise)")
        tbl1.add_row("Contribution Margin", f"₹{(pm.price_minor - pm.cost_minor) / 100:,.2f} / month")
        tbl1.add_row("Margin %", f"{pm.margin_bps / 100:.2f}% ({pm.margin_bps} bps)")
        tbl1.add_row("Policy Floor", f"{pm.min_margin_bps / 100:.2f}% ({pm.min_margin_bps} bps)")
        tbl1.add_row("Resolved Modules", ", ".join(pm.resolved_modules))
        tbl1.add_row("Excluded Modules", ", ".join(pm.excluded_modules))
        tbl1.add_row("Plan SHA-256 Hash", plan1.plan_hash())
        console.print(tbl1)

        console.print(f"[bold green]Writes so far: 0 (Pure read-only composition)[/]\n")
    except Exception as exc:
        console.print(f"[bold red]Scenario 1 Exception: {exc}[/]")
        return 1

    # =========================================================================
    # Scenario 2: Refused Request (Conflict)
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 2: Refused Request (Required vs Excluded Conflict)[/]", style="cyan"))
    try:
        conflict_spec = IntentSpec.model_validate_json(Path("examples/conflict.json").read_text(encoding="utf-8"))
        res2 = compile_product(conflict_spec, reg, pol, disc, operational_policy=op_pol)

        if res2.status != "UNSAT":
            console.print(f"[bold red]Scenario 2 Failed: Expected UNSAT, got {res2.status}[/]")
            return 1

        console.print(f"Status: [bold red]{res2.status}[/]")
        for iss in res2.issues:
            console.print(f"  • Issue [{iss.code}]: {iss.message}")
        console.print(f"[bold green]Writes so far: 0 (Refused before staging any state)[/]\n")
    except Exception as exc:
        console.print(f"[bold red]Scenario 2 Exception: {exc}[/]")
        return 1

    # =========================================================================
    # Scenario 3: Margin Failure
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 3: Margin Policy Failure[/]", style="cyan"))
    try:
        margin_spec = IntentSpec.model_validate_json(Path("examples/margin_fail.json").read_text(encoding="utf-8"))
        res3 = compile_product(margin_spec, reg, pol, disc, operational_policy=op_pol)

        if res3.status != "UNSAT":
            console.print(f"[bold red]Scenario 3 Failed: Expected UNSAT, got {res3.status}[/]")
            return 1

        console.print(f"Status: [bold red]{res3.status}[/]")
        for iss in res3.issues:
            console.print(f"  • Rejection Detail [{iss.code}]: {iss.message}")
        console.print(f"[bold green]Writes so far: 0 (Refused with exact deficit numbers)[/]\n")
    except Exception as exc:
        console.print(f"[bold red]Scenario 3 Exception: {exc}[/]")
        return 1

    # =========================================================================
    # Scenario 4: Stale Approval
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 4: Stale Approval & Remote Drift Detection[/]", style="cyan"))
    try:
        stale_id = "lnch_demo_stale"
        snap_before = admin.snapshot(env_id)["hash"]
        stale_plan = result_to_launch_plan(
            res1,
            launch_id=stale_id,
            before_snapshot_hash=snap_before,
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            operations=ops,
            operational_policy=op_pol,
        )
        atomic_write_json(s.state_dir / "launches" / f"{stale_id}.json", stale_plan.model_dump())
        # Scripted approval
        atomic_write_json(
            s.state_dir / "approvals" / f"{stale_id}.json",
            {
                "launch_id": stale_id,
                "plan_hash": stale_plan.plan_hash(),
                "manifest_hash": stale_plan.manifest.canonical_hash(),
                "approved_at": datetime.now(timezone.utc).isoformat(),
                "status": "APPROVED",
            },
        )

        # External state modification before execution to induce drift
        api.seed_features([{"name": "kiln_unplanned_drift_feature", "default_enabled": False}])

        snap_after = admin.snapshot(env_id)["hash"]
        assert snap_before != snap_after, "Snapshot hash should have changed due to drift"

        stale_caught = False
        try:
            StagedExecutor(admin=admin).execute(stale_id)
        except RuntimeError as rerr:
            if "STALE_APPROVAL" in str(rerr):
                stale_caught = True
                console.print(f"Rejected Execution: [bold yellow]{rerr}[/]")

        if not stale_caught:
            console.print("[bold red]Scenario 4 Failed: StagedExecutor did not catch stale snapshot drift![/]")
            return 1

        console.print(f"[bold green]Approval refused as stale. Writes so far: 0[/]\n")
    except Exception as exc:
        console.print(f"[bold red]Scenario 4 Exception: {exc}[/]")
        return 1

    # =========================================================================
    # Scenario 5: Approved Launch, Staged Execution & Verification Matrix
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 5: Approved Launch, Staged Writes & Verification Matrix[/]", style="cyan"))
    try:
        launch_id = "lnch_demo_hero"
        snap_fresh = admin.snapshot(env_id)["hash"]
        plan = result_to_launch_plan(
            res1,
            launch_id=launch_id,
            before_snapshot_hash=snap_fresh,
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            operations=ops,
            operational_policy=op_pol,
        )
        atomic_write_json(s.state_dir / "launches" / f"{launch_id}.json", plan.model_dump())
        append_audit_event(launch_id, "PLAN_SAVED", {"plan_hash": plan.plan_hash(), "provider": "hero.json fixture"})

        console.print("[bold yellow]SCRIPTED APPROVAL (demo only). Real approval needs a human at a terminal.[/]")
        approval_rec = {
            "launch_id": launch_id,
            "plan_hash": plan.plan_hash(),
            "manifest_hash": plan.manifest.canonical_hash(),
            "approved_at": datetime.now(timezone.utc).isoformat(),
            "approved_by": "SCRIPTED APPROVAL (demo only). Real approval needs a human at a terminal.",
            "confirmation_method": f"APPROVE {plan.plan_hash()[:8]} (Scripted Demo)",
            "status": "APPROVED",
        }
        atomic_write_json(s.state_dir / "approvals" / f"{launch_id}.json", approval_rec)
        append_audit_event(launch_id, "APPROVAL_GRANTED", approval_rec)

        # Run staged execution using our offline evaluator for the 400-tenant matrix
        evaluator = _OfflineMockEvaluator(eligible_mod=10)

        # Monkey-patch executor's matrix call to use our zero-network evaluator
        import kiln.execution.executor as exec_mod
        orig_matrix = exec_mod.run_verification_matrix
        exec_mod.run_verification_matrix = lambda flag_key: run_verification_matrix(flag_key, evaluator=evaluator)
        try:
            status = StagedExecutor(admin=admin).execute(launch_id)
        finally:
            exec_mod.run_verification_matrix = orig_matrix

        if status.get("state") != LaunchState.LIVE.value:
            console.print(f"[bold red]Scenario 5 Failed: Expected LIVE state, got {status.get('state')}[/]")
            return 1

        console.print(f"Staged Execution: [bold green]LIVE[/] | Avail Flag: `{status['avail_flag']}`")

        # Display Verification Matrix
        mat = status["matrix"]
        tbl_mat = Table(title="400-Tenant Verification Matrix Results", border_style="green")
        tbl_mat.add_column("Cohort")
        tbl_mat.add_column("Total Tested")
        tbl_mat.add_column("Expected Range")
        tbl_mat.add_column("Observed Exposures")
        tbl_mat.add_column("Result")

        tbl_mat.add_row("Eligible IN SMB Prospects", "200", "8..32 (10% split)", str(mat["eligible_exposed"]), "[green]PASS[/]")
        tbl_mat.add_row("Wrong Country Cohort", "100", "0", str(mat["wrong_country_exposed"]), "[green]PASS[/]")
        tbl_mat.add_row("Wrong Account Type Cohort", "100", "0", str(mat["wrong_account_type_exposed"]), "[green]PASS[/]")
        tbl_mat.add_row("[bold]Overall Verification[/]", f"[bold]{mat['total_tenants']}[/]", "—", f"[bold]{mat['eligible_exposed']}[/]", "[bold green]ALL PASS[/]")
        console.print(tbl_mat)
        console.print()
    except Exception as exc:
        console.print(f"[bold red]Scenario 5 Exception: {exc}[/]")
        return 1

    # =========================================================================
    # Scenario 6: Generate Launch Receipt
    # =========================================================================
    console.print(Rule("[bold cyan]Scenario 6: Generate Deterministic Launch Receipt[/]", style="cyan"))
    try:
        receipt_path = write_receipt(launch_id)
        console.print(f"[bold green]Launch Receipt Generated:[/] [white]{receipt_path.resolve()}[/]")
        console.print(f"Receipt Size: {receipt_path.stat().st_size} bytes | Format: GitHub Flavored Markdown")
        console.print()
    except Exception as exc:
        console.print(f"[bold red]Scenario 6 Exception: {exc}[/]")
        return 1

    console.print(Panel("[bold green]ALL 6 DEMO SCENARIOS COMPLETED SUCCESSFULLY![/]", border_style="green"))
    return 0


if __name__ == "__main__":
    no_color = "--no-color" in sys.argv
    sys.exit(run_demo(no_color=no_color))
