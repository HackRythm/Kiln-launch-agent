from __future__ import annotations

from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from kiln.domain.schemas import LaunchPlanRecord, Registry, Result

ACCENT = "#F59E0B"      # Warm Kiln Amber
ACCENT_HI = "#FDE68A"   # Molten Highlight
CORAL = "#FB7185"       # Ember Rose
TEAL = "#2DD4BF"        # Crisp Teal
MUTED = "#94A3B8"       # Slate Muted
DIM = "#64748B"         # Dim Slate
EMERALD = "#34D399"
ROSE = "#F87171"
AMBER = "#FBBF24"

KILN_ASCII_LINES = [
    ("██╗  ██╗██╗██╗     ███╗   ██╗", "#FEF08A"),
    ("██║ ██╔╝██║██║     ████╗  ██║", "#FDE047"),
    ("█████╔╝ ██║██║     ██╔██╗ ██║", "#FBBF24"),
    ("██╔═██╗ ██║██║     ██║╚██╗██║", "#F59E0B"),
    ("██║  ██╗██║███████╗██║ ╚████║", "#F97316"),
    ("╚═╝  ╚═╝╚═╝╚══════╝╚═╝  ╚═══╝", "#EA580C"),
    (" ██████╗██╗     ██╗          ", "#FB7185"),
    ("██╔════╝██║     ██║          ", "#FB7185"),
    ("██║     ██║     ██║          ", "#F43F5E"),
    ("██║     ██║     ██║          ", "#F43F5E"),
    ("╚██████╗███████╗██║          ", "#E11D48"),
    (" ╚═════╝╚══════╝╚═╝          ", "#BE123C"),
]


def render_banner(console: Console, provider_label: str, flagsmith_label: str) -> None:
    console.print()
    console.print(
        Panel(
            f"[bold {ACCENT_HI}]◆[/] Welcome to [bold white]Kiln Launch OS[/] [bold {TEAL}]v0.1[/] [{DIM}]· Interactive CLI[/]",
            box=box.ROUNDED,
            border_style=ACCENT,
            padding=(0, 2),
            expand=False,
        )
    )
    console.print()
    logo = Text()
    for idx, (line, color) in enumerate(KILN_ASCII_LINES):
        logo.append(line + ("\n" if idx < len(KILN_ASCII_LINES) - 1 else ""), style=f"bold {color}")
    console.print(logo)
    console.print()
    console.print(
        f"[bold {TEAL}]PROVIDER[/] [white]{provider_label}[/]   "
        f"[bold {TEAL}]FLAGSMITH[/] [white]{flagsmith_label}[/]   "
        f"[bold {EMERALD}]MODE[/] [white]Read-Only Planner[/]"
    )
    console.print()
    console.print(Rule(f"[bold {ACCENT}]Launch & Security Guardrails[/]", style=DIM, align="left"))
    console.print()
    console.print(f"[bold {ACCENT}]01[/] [bold white]Kiln plans in read-only mode by default[/]")
    console.print(f"   [{MUTED}]Dependency solving and unit economics run locally with zero Flagsmith writes.[/{MUTED}]")
    console.print()
    console.print(f"[bold {ACCENT}]02[/] [bold white]Deterministic validation & margin enforcement[/]")
    console.print(f"   [{MUTED}]Capabilities, limits, and margin floors are checked before staging diffs.[/{MUTED}]")
    console.print()
    console.print(f"[bold {ACCENT}]03[/] [bold white]Explicit hash approval required to go live[/]")
    console.print(f"   [{MUTED}]Review staged diffs and run [bold {TEAL}]/approve[/] (or [bold {TEAL}]kiln approve <id>[/]) to deploy.[/{MUTED}]")
    console.print()


def render_help_panel(console: Console) -> None:
    tbl = Table(
        box=box.ROUNDED,
        border_style=ACCENT,
        header_style=f"bold {ACCENT_HI}",
        show_edge=True,
        padding=(0, 1),
        title=f"[bold white]Slash Commands[/]",
    )
    tbl.add_column("Command", style=f"bold {TEAL}", no_wrap=True)
    tbl.add_column("Description", style=MUTED)
    tbl.add_row("/doctor", "Check environment & Flagsmith API connectivity")
    tbl.add_row("/discover", "Intersect live Flagsmith features with registry.json")
    tbl.add_row("/approve [id]", "Approve & execute last (or given) launch plan")
    tbl.add_row("/verify [id]", "Run 400-tenant Flagsmith SDK verification matrix")
    tbl.add_row("/catalog <tenant>", "Inspect live Flagsmith offers for a tenant")
    tbl.add_row("/undo <id>", "Disable Flagsmith availability flag for a launch")
    tbl.add_row("/audit <id>", "Show audit trail events for a launch")
    tbl.add_row("/receipt [id]", "Generate deterministic launch receipt markdown file")
    tbl.add_row("/demo", "Run offline judge quickstart demo (no network/keys)")
    tbl.add_row("/clear", "Clear screen and re-render welcome banner")
    tbl.add_row("/exit", "Exit Kiln CLI")
    console.print(tbl)


def render_tool_event(console: Console, ev: dict[str, Any]) -> None:
    kind = ev.get("event", "info")
    if kind == "tool":
        tool = ev.get("tool", "step")
        rnd = ev.get("round", "")
        console.print(f"[{ACCENT}]◆[/] [bold white]{tool}[/] [{DIM}](round {rnd})[/]")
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
    console.print(f"[{TEAL}]◆[/] [bold white]Compiled Manifest[/] [{DIM}]({m.product_id})[/]")

    econ = Table(
        box=box.ROUNDED,
        border_style=TEAL,
        header_style=f"bold {ACCENT_HI}",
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

    tree = Tree(f"[{ACCENT}]◆[/] [bold white]Capability Tree[/] [{DIM}]({len(m.resolved_modules)} modules)[/]")
    for mod in m.resolved_modules:
        deps = registry.capabilities.get(mod)
        dep_txt = f" [{DIM}](deps: {', '.join(deps.dependencies)})[/]" if deps and deps.dependencies else ""
        tree.add(f"[{EMERALD}]{mod}[/]{dep_txt}")
    console.print(tree)

    if plan:
        diff_lines = "\n".join(
            f"[{TEAL}]•[/] [bold white]{op.action.upper()}[/] {op.resource_type}: [{MUTED}]{op.target}[/]"
            for op in plan.operations
        )
        console.print(
            Panel(
                f"{diff_lines}\n\n"
                f"[{ACCENT_HI}]Plan Hash:[/] [white]{plan.plan_hash()[:12]}[/]   "
                f"[{DIM}]Launch ID:[/] [bold white]{plan.launch_id}[/]\n"
                f"[{DIM}]No external writes performed. Run:[/] [bold {TEAL}]kiln approve {plan.launch_id}[/]",
                title=f"[bold {ACCENT}]◆ FLAGSMITH DIFF — APPROVAL REQUIRED[/]",
                box=box.ROUNDED,
                border_style=ACCENT,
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
        header_style=f"bold {ACCENT_HI}",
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
