"""
Applied Jobs Report — Detailed analytics of jobs applied by the AI Agent & Models.

Usage:
    python scripts/applied_jobs_report.py
    python scripts/applied_jobs_report.py --limit 50
    python scripts/applied_jobs_report.py --min-score 70
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root & venv site-packages are loaded
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

for _vdir in [_PROJECT_ROOT / "venv", _PROJECT_ROOT / ".venv"]:
    _win_sp = _vdir / "Lib" / "site-packages"
    if _win_sp.is_dir() and str(_win_sp) not in sys.path:
        sys.path.insert(0, str(_win_sp))
    for _psp in _vdir.glob("lib/python*/site-packages"):
        if _psp.is_dir() and str(_psp) not in sys.path:
            sys.path.insert(0, str(_psp))

import typer
from rich.console import Console
from rich.table import Table
from rich import box

from app.services.applied_jobs_service import applied_jobs_service

cli = typer.Typer(help="AI Applied Jobs Report CLI")
console = Console()


@cli.command()
def main(
    limit: int = typer.Option(25, "--limit", "-l", help="Number of jobs to list"),
    min_score: float = typer.Option(0.0, "--min-score", "-s", help="Filter by minimum final score"),
):
    """Generate comprehensive report of jobs applied by AI bot and models."""
    console.rule("[bold cyan]🤖 AI Job Hunter — Model Applications Report[/bold cyan]")

    summary = applied_jobs_service.get_summary()

    console.print(f"  [bold]Total Jobs Applied:[/bold] [bold green]{summary['total_applied']}[/bold green]")
    console.print(f"  [bold]Today:[/bold] {summary['today_applied']}  |  [bold]This Week:[/bold] {summary['this_week_applied']}  |  [bold]This Month:[/bold] {summary['this_month_applied']}")
    console.print(f"  [bold]Average Match Score:[/bold] [bold yellow]{summary['avg_match_score']}/100[/bold yellow]")
    console.print(f"  [bold]High Match (≥70%):[/bold] [green]{summary['high_match_count']}[/green]  |  [bold]Mid Match (50-69%):[/bold] [yellow]{summary['mid_match_count']}[/yellow]")
    console.print()

    # Model / Method Breakdown
    m_table = Table(title="Application Methods / Channels", box=box.SIMPLE_HEAVY)
    m_table.add_column("Channel / Notes", style="cyan", width=45)
    m_table.add_column("Applications Count", justify="right", style="bold green", width=22)
    for row in summary["method_breakdown"]:
        m_table.add_row(row["method"], str(row["count"]))
    console.print(m_table)

    # Top Companies
    c_table = Table(title="Top Companies Applied To", box=box.SIMPLE_HEAVY)
    c_table.add_column("#", width=4)
    c_table.add_column("Company", style="bold white", width=35)
    c_table.add_column("Jobs Applied", justify="right", style="yellow", width=15)
    for i, c in enumerate(summary["top_companies"][:7], 1):
        c_table.add_row(str(i), c["company"] or "Unknown", str(c["applications"]))
    console.print(c_table)

    # Detailed Applied Jobs List
    applied_list = applied_jobs_service.get_applied_jobs(limit=limit, min_score=min_score if min_score > 0 else None)
    if applied_list:
        j_table = Table(title=f"Recent {len(applied_list)} Applied Jobs", box=box.SIMPLE_HEAVY, show_lines=True)
        j_table.add_column("#", width=3)
        j_table.add_column("Title", style="bold white", width=28)
        j_table.add_column("Company", style="cyan", width=20)
        j_table.add_column("Location", width=14)
        j_table.add_column("Score", justify="right", width=7)
        j_table.add_column("Applied At", width=19)
        j_table.add_column("Skills", width=22)

        for i, item in enumerate(applied_list, 1):
            score = item["final_score"]
            color = "green" if score >= 70 else "yellow" if score >= 50 else "red"
            j_table.add_row(
                str(i),
                item["title"][:26],
                item["company"][:18],
                item["location"][:12],
                f"[{color}]{score:.0f}[/{color}]",
                item["applied_at"],
                ", ".join(item["required_skills"][:3]),
            )
        console.print(j_table)
    else:
        console.print("[yellow]No applications matching criteria.[/yellow]")


if __name__ == "__main__":
    cli()
