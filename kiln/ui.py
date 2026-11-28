from __future__ import annotations

from typing import Any
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree

from kiln.domain.schemas import DiffOperation, LaunchPlanRecord, Registry, Result


def render_banner(console: Console, provider_label: str, flagsmith_label: str) -> None:
    console.print(
        Panel(
            f"[bold #A78BFA]K I L N[/] — Intent → Composition → Verification → Launch\n"
            f"[#94A3B8]Provider:[/] [#67E8F9]{provider_label}[/]   "
            f"[#94A3B8]Flagsmith:[/] [#67E8F9]{flagsmith_label}[/]   "
            f"[#94A3B8]Budget:[/] [#34D399]₹0[/]",
            border_style="#A78BFA",
        )
    )


def render_plan_result(
    console: Console,
    result: Result,
    registry: Registry,
    plan: LaunchPlanRecord | None = None,
) -> None:
    if not result.manifest:
        err_lines = "\n".join(f"• [{i.code}] {i.message}" for i in result.issues) or "Planning failed."
        console.print(Panel(err_lines, title=f"[bold #F87171]{result.status}[/]", border_style="#F87171"))
        return

    m = result.manifest
    econ = Table(title="Product Manifest & Economics (Synthetic)", border_style="#67E8F9")
    econ.add_column("Field", style="#94A3B8")
    econ.add_column("Value", style="bold")
    econ.add_row("Product", f"{m.spec.product_name} ({m.product_id})")
    econ.add_row("Price", f"₹{m.spec.price_minor / 100:,.2f} / {m.spec.interval}")
    econ.add_row("Modeled Cost", f"₹{m.cost_minor / 100:,.2f} (synthetic)")
    econ.add_row("Contribution", f"₹{m.contribution_minor / 100:,.2f} ({m.margin_bps / 100:.2f}%)")
    econ.add_row("Eligibility", f"{m.spec.eligibility.country} / {m.spec.eligibility.account_type} / {m.spec.eligibility.prospect_rollout_pct}%")
    econ.add_row("Limits", f"{m.spec.limits.storage_gb} GB storage, {m.spec.limits.team_seats} seats")
    console.print(econ)

    tree = Tree(f"[bold #A78BFA]Capability Tree ({len(m.resolved_modules)} modules)[/]")
    for mod in m.resolved_modules:
        deps = registry.capabilities.get(mod)
        dep_txt = f" [dim](deps: {', '.join(deps.dependencies)})[/]" if deps and deps.dependencies else ""
        tree.add(f"[#34D399]{mod}[/]{dep_txt}")
    console.print(tree)

    if plan:
        diff_lines = "\n".join(f"• {op.action.upper()} {op.resource_type}: {op.target}" for op in plan.operations)
        console.print(
            Panel(
                f"{diff_lines}\n\n[bold #FBBF24]Plan Hash:[/] {plan.plan_hash()[:12]}...\n"
                f"[dim]No external writes performed. Run:[/] [bold]kiln approve {plan.launch_id}[/]",
                title="[bold #67E8F9]FLAGSMITH DIFF — APPROVAL REQUIRED[/]",
                border_style="#FBBF24",
            )
        )


def render_matrix_result(console: Console, res: dict[str, Any]) -> None:
    color = "#34D399" if res.get("passed") else "#F87171"
    tbl = Table(title="400-Tenant SDK Verification Matrix", border_style=color)
    tbl.add_column("Metric", style="#94A3B8")
    tbl.add_column("Observed", style="bold")
    tbl.add_row("Flag Key", str(res["flag_key"]))
    tbl.add_row("Total Tenants", str(res["total_tenants"]))
    tbl.add_row("Eligible IN/SMB Exposed (expect 8–32)", str(res["eligible_exposed"]))
    tbl.add_row("Wrong Country Exposed (expect 0)", str(res["wrong_country_exposed"]))
    tbl.add_row("Wrong Account Type Exposed (expect 0)", str(res["wrong_account_type_exposed"]))
    tbl.add_row("Elapsed", f"{res['elapsed_s']}s")
    tbl.add_row("Verdict", "[bold #34D399]PASS[/]" if res["passed"] else "[bold #F87171]FAIL[/]")
    console.print(tbl)
