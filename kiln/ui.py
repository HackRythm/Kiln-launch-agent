from __future__ import annotations

from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from kiln.domain.schemas import LaunchPlanRecord, Registry, Result

CORAL = "#D97757"
MUTED = "#9CA3AF"
DIM = "#6B7280"
EMERALD = "#34D399"
ROSE = "#F87171"
AMBER = "#FBBF24"

KILN_ASCII = (
    "██╗  ██╗██╗██╗     ███╗   ██╗\n"
    "██║ ██╔╝██║██║     ████╗  ██║\n"
    "█████╔╝ ██║██║     ██╔██╗ ██║\n"
    "██╔═██╗ ██║██║     ██║╚██╗██║\n"
    "██║  ██╗██║███████╗██║ ╚████║\n"
    "╚═╝  ╚═╝╚═╝╚══════╝╚═╝  ╚═══╝\n"
    " ██████╗██╗     ██╗          \n"
    "██╔════╝██║     ██║          \n"
    "██║     ██║     ██║          \n"
    "██║     ██║     ██║          \n"
    "╚██████╗███████╗██║          \n"
    " ╚═════╝╚══════╝╚═╝          "
)


def render_banner(console: Console, provider_label: str, flagsmith_label: str) -> None:
    console.print()
    console.print(
        Panel(
            f"[bold {CORAL}]*[/] Welcome to [bold white]Kiln CLI[/] launch preview!",
            box=box.ROUNDED,
            border_style=CORAL,
            padding=(0, 2),
            expand=False,
        )
    )
    console.print()
    console.print(Text(KILN_ASCII, style=f"bold {CORAL}"))
    console.print()
    console.print(
        f"[{DIM}]Provider:[/] [white]{provider_label}[/]  "
        f"[{DIM}]Flagsmith:[/] [white]{flagsmith_label}[/]  "
        f"[{DIM}]Mode:[/] [{EMERALD}]Read-Only Planner[/]"
    )
    console.print()
    console.print("[bold white]Launch & Security notes:[/]")
    console.print()
    console.print("1. [bold white]Kiln plans in read-only mode by default[/]")
    console.print(f"   [{MUTED}]Dependency solving and unit economics run locally with zero Flagsmith writes.[/{MUTED}]")
    console.print()
    console.print("2. [bold white]Deterministic validation & margin enforcement[/]")
    console.print(f"   [{MUTED}]Capabilities, limits, and margin floors are checked before staging diffs.[/{MUTED}]")
    console.print()
    console.print("3. [bold white]Explicit hash approval required to go live[/]")
    console.print(f"   [{MUTED}]Review diffs and run [white]/approve[/] (or [white]kiln approve <id>[/]) to execute writes.[/{MUTED}]")
    console.print()


def render_tool_event(console: Console, ev: dict[str, Any]) -> None:
    kind = ev.get("event", "info")
    if kind == "tool":
        tool = ev.get("tool", "step")
        rnd = ev.get("round", "")
        console.print(f"[{CORAL}]●[/] [bold white]{tool}[/] [{DIM}](round {rnd})[/]")
    elif kind == "result":
        console.print(f"  [{DIM}]⎿  {ev.get('summary', 'done')}[/]")
    else:
        console.print(f"  [{DIM}]⎿  {ev}[/]")


def render_plan_result(
    console: Console,
    result: Result,
    registry: Registry,
    plan: LaunchPlanRecord | None = None,
) -> None:
    if not result.manifest:
        err_lines = "\n".join(f"• [{i.code}] {i.message}" for i in result.issues) or "Planning failed."
        console.print(
            Panel(
                err_lines,
                title=f"[bold {ROSE}]✕ {result.status}[/]",
                box=box.ROUNDED,
                border_style=ROSE,
                padding=(1, 2),
            )
        )
        return

    m = result.manifest
    console.print()
    console.print(f"[{CORAL}]●[/] [bold white]Compiled Manifest[/] [{DIM}]({m.product_id})[/]")

    econ = Table(
        box=box.ROUNDED,
        border_style=DIM,
        header_style=f"bold {CORAL}",
        show_edge=True,
        padding=(0, 1),
    )
    econ.add_column("Field", style=MUTED)
    econ.add_column("Value", style="bold white")
    econ.add_row("Product", f"{m.spec.product_name} ({m.product_id})")
    econ.add_row("Price", f"₹{m.spec.price_minor / 100:,.2f} / {m.spec.interval}")
    econ.add_row("Modeled Cost", f"₹{m.cost_minor / 100:,.2f} (synthetic)")
    econ.add_row("Contribution", f"[{EMERALD}]₹{m.contribution_minor / 100:,.2f} ({m.margin_bps / 100:.2f}%)[/]")
    econ.add_row(
        "Eligibility",
        f"{m.spec.eligibility.country} / {m.spec.eligibility.account_type} / {m.spec.eligibility.prospect_rollout_pct}%",
    )
    econ.add_row("Limits", f"{m.spec.limits.storage_gb} GB storage, {m.spec.limits.team_seats} seats")
    console.print(econ)

    tree = Tree(f"[{CORAL}]●[/] [bold white]Capability Tree[/] [{DIM}]({len(m.resolved_modules)} modules)[/]")
    for mod in m.resolved_modules:
        deps = registry.capabilities.get(mod)
        dep_txt = f" [{DIM}](deps: {', '.join(deps.dependencies)})[/]" if deps and deps.dependencies else ""
        tree.add(f"[{EMERALD}]{mod}[/]{dep_txt}")
    console.print(tree)

    if plan:
        diff_lines = "\n".join(
            f"[{CORAL}]•[/] [bold white]{op.action.upper()}[/] {op.resource_type}: [{MUTED}]{op.target}[/]"
            for op in plan.operations
        )
        console.print(
            Panel(
                f"{diff_lines}\n\n"
                f"[{AMBER}]Plan Hash:[/] [white]{plan.plan_hash()[:12]}[/]   "
                f"[{DIM}]Launch ID:[/] [bold white]{plan.launch_id}[/]\n"
                f"[{DIM}]No external writes performed. Run:[/] [bold {CORAL}]kiln approve {plan.launch_id}[/]",
                title=f"[bold {CORAL}]* FLAGSMITH DIFF — APPROVAL REQUIRED[/]",
                box=box.ROUNDED,
                border_style=CORAL,
                padding=(1, 2),
            )
        )


def render_matrix_result(console: Console, res: dict[str, Any]) -> None:
    passed = bool(res.get("passed"))
    color = EMERALD if passed else ROSE
    tbl = Table(
        title="[bold white]400-Tenant SDK Verification Matrix[/]",
        box=box.ROUNDED,
        border_style=color,
        header_style=f"bold {CORAL}",
    )
    tbl.add_column("Metric", style=MUTED)
    tbl.add_column("Observed", style="bold white")
    tbl.add_row("Flag Key", str(res["flag_key"]))
    tbl.add_row("Total Tenants", str(res["total_tenants"]))
    tbl.add_row("Eligible IN/SMB Exposed (expect 8–32)", str(res["eligible_exposed"]))
    tbl.add_row("Wrong Country Exposed (expect 0)", str(res["wrong_country_exposed"]))
    tbl.add_row("Wrong Account Type Exposed (expect 0)", str(res["wrong_account_type_exposed"]))
    tbl.add_row("Elapsed", f"{res['elapsed_s']}s")
    tbl.add_row("Verdict", f"[bold {EMERALD}]PASS[/]" if passed else f"[bold {ROSE}]FAIL[/]")
    console.print(tbl)
