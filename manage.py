"""
CLI management tool — ai_job_hunter admin commands.

Usage:
    python manage.py profile          # Show current profile
    python manage.py jobs [--n 20]    # Show top N jobs
    python manage.py gaps             # Show skill gaps
    python manage.py stats            # Application statistics
    python manage.py credits          # AI Model credit & token audit
    python manage.py export-jobs      # Export jobs to CSV
    python manage.py reset-alerts     # Reset alert_sent flags
    python manage.py run-once         # Trigger one discovery cycle
"""
from __future__ import annotations

import asyncio
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Ensure project root & venv site-packages are on sys.path before third-party imports
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

for venv_path in [PROJECT_ROOT / "venv", PROJECT_ROOT / ".venv"]:
    win_sp = venv_path / "Lib" / "site-packages"
    if win_sp.is_dir() and str(win_sp) not in sys.path:
        sys.path.insert(0, str(win_sp))
    for posix_sp in venv_path.glob("lib/python*/site-packages"):
        if posix_sp.is_dir() and str(posix_sp) not in sys.path:
            sys.path.insert(0, str(posix_sp))

os.environ.setdefault("CONFIG_PATH", "config/config.yaml")

import typer
from rich.console import Console
from rich.table import Table
from rich import box

from app.db.session import init_db, session_scope
from app.db.models import (
    Application, Job, SkillGap, UserProfile, UserSkill,
    ApplicationStatus,
)

cli = typer.Typer(help="AI Job Hunter — management CLI")
console = Console()


def _init():
    init_db()


# ─────────────────────────────────────────────────────────────────────────────
# Profile
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def profile():
    """Show the current user profile and skills."""
    _init()
    with session_scope() as db:
        p = db.query(UserProfile).first()
        if not p:
            console.print("[red]No profile found. Run the agent first.[/red]")
            return

        skills = db.query(UserSkill).filter_by(profile_id=p.id).all()

    console.rule("[bold cyan]User Profile[/bold cyan]")
    console.print(f"[bold]Name:[/bold] {p.name}")
    console.print(f"[bold]Email:[/bold] {p.email}")
    console.print(f"[bold]Experience:[/bold] {p.total_experience_years} years")
    console.print(f"[bold]Preferred Locations:[/bold] {', '.join(p.get_preferred_locations())}")
    console.print(f"[bold]Target Roles:[/bold] {', '.join(p.get_preferred_roles())}")
    console.print()

    # Skills by category
    cats: dict[str, list[str]] = {}
    for sk in skills:
        cat = sk.category or "other"
        cats.setdefault(cat, []).append(f"{'★ ' if sk.is_primary else ''}{sk.name}")

    table = Table(title="Skills by Category", box=box.SIMPLE_HEAVY)
    table.add_column("Category", style="cyan", width=12)
    table.add_column("Skills", style="white")
    for cat, sk_list in sorted(cats.items()):
        table.add_row(cat, ", ".join(sk_list))
    console.print(table)


# ─────────────────────────────────────────────────────────────────────────────
# Jobs
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def jobs(n: int = typer.Option(20, "--n", "-n", help="Number of jobs to show")):
    """Show top N matched jobs sorted by score."""
    _init()
    with session_scope() as db:
        top_jobs = (
            db.query(Job)
            .filter(Job.final_score.isnot(None))
            .order_by(Job.final_score.desc())
            .limit(n)
            .all()
        )

    if not top_jobs:
        console.print("[yellow]No scored jobs found. Run a discovery cycle first.[/yellow]")
        return

    table = Table(title=f"Top {n} Jobs", box=box.SIMPLE_HEAVY, show_lines=True)
    table.add_column("#", width=3)
    table.add_column("Title", style="bold white", width=30)
    table.add_column("Company", style="cyan", width=20)
    table.add_column("Location", style="green", width=12)
    table.add_column("Score", style="yellow", width=7)
    table.add_column("Resume%", width=8)
    table.add_column("Skill%", width=7)
    table.add_column("Skills", width=30)

    for i, job in enumerate(top_jobs, 1):
        score = job.final_score or 0
        color = "green" if score >= 70 else "yellow" if score >= 50 else "red"
        table.add_row(
            str(i),
            job.title[:28],
            (job.company or "—")[:18],
            (job.location or "—")[:10],
            f"[{color}]{score:.0f}[/{color}]",
            f"{job.resume_match_score or 0:.0f}%",
            f"{job.skill_match_score or 0:.0f}%",
            ", ".join(job.get_required_skills()[:4]),
        )
    console.print(table)


# ─────────────────────────────────────────────────────────────────────────────
# Skill Gaps
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def gaps(n: int = typer.Option(25, "--n")):
    """Show your most demanded skill gaps."""
    _init()
    from sqlalchemy import func
    with session_scope() as db:
        rows = (
            db.query(SkillGap.skill_name, func.count(SkillGap.id).label("cnt"))
            .group_by(SkillGap.skill_name)
            .order_by(func.count(SkillGap.id).desc())
            .limit(n)
            .all()
        )

    if not rows:
        console.print("[yellow]No skill gaps recorded yet.[/yellow]")
        return

    table = Table(title="Skill Gaps (Most Demanded)", box=box.SIMPLE_HEAVY)
    table.add_column("#", width=4)
    table.add_column("Skill", style="bold red", width=25)
    table.add_column("# Jobs Requiring It", style="yellow", width=20)
    table.add_column("Bar", width=30)

    max_cnt = rows[0][1] if rows else 1
    for i, (skill, cnt) in enumerate(rows, 1):
        bar_len = int(cnt / max_cnt * 25)
        bar = "█" * bar_len + "░" * (25 - bar_len)
        table.add_row(str(i), skill, str(cnt), f"[red]{bar}[/red]")
    console.print(table)


# ─────────────────────────────────────────────────────────────────────────────
# Stats
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def stats():
    """Show application and discovery statistics."""
    _init()
    from sqlalchemy import func
    with session_scope() as db:
        total_jobs = db.query(Job).count()
        scored_jobs = db.query(Job).filter(Job.final_score.isnot(None)).count()
        high_match = db.query(Job).filter(Job.final_score >= 70).count()
        avg_score = db.query(func.avg(Job.final_score)).filter(Job.final_score.isnot(None)).scalar()
        app_rows = (
            db.query(Application.status, func.count(Application.id))
            .group_by(Application.status)
            .all()
        )
        top_companies = (
            db.query(Job.company, func.count(Job.id).label("cnt"))
            .filter(Job.company.isnot(None))
            .group_by(Job.company)
            .order_by(func.count(Job.id).desc())
            .limit(5)
            .all()
        )

    console.rule("[bold cyan]Discovery Stats[/bold cyan]")
    console.print(f"  Total jobs tracked  : [bold]{total_jobs}[/bold]")
    console.print(f"  Scored jobs         : [bold]{scored_jobs}[/bold]")
    console.print(f"  High match (≥70)    : [bold green]{high_match}[/bold green]")
    console.print(f"  Average score       : [bold yellow]{(avg_score or 0.0):.1f}[/bold yellow]")

    console.rule("[bold cyan]Applications[/bold cyan]")
    for status, count in app_rows:
        console.print(f"  {status:<25}: [bold]{count}[/bold]")

    console.rule("[bold cyan]Top Companies[/bold cyan]")
    for company, cnt in top_companies:
        console.print(f"  {(company or 'Unknown'):<30}: {cnt} jobs")


# ─────────────────────────────────────────────────────────────────────────────
# Model Credits & Token Audit
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def applied(
    limit: int = typer.Option(25, "--limit", "-l", help="Number of applied jobs to show"),
    min_score: float = typer.Option(0.0, "--min-score", "-s", help="Minimum final score"),
):
    """Show jobs applied by the agent and AI models."""
    from app.services.applied_jobs_service import applied_jobs_service

    summary = applied_jobs_service.get_summary()

    console.rule("[bold cyan]🤖 AI Model Applications[/bold cyan]")
    console.print(f"  [bold]Total Jobs Applied:[/bold] [bold green]{summary['total_applied']}[/bold green]")
    console.print(f"  [bold]Today:[/bold] {summary['today_applied']}  |  [bold]This Week:[/bold] {summary['this_week_applied']}  |  [bold]This Month:[/bold] {summary['this_month_applied']}")
    console.print(f"  [bold]Average Score:[/bold] [yellow]{summary['avg_match_score']}/100[/yellow]  |  [bold]High Match (≥70%):[/bold] [green]{summary['high_match_count']}[/green]")
    console.print()

    # Breakdown table
    m_table = Table(title="Application Methods / Channels", box=box.SIMPLE_HEAVY)
    m_table.add_column("Channel / Notes", style="cyan", width=45)
    m_table.add_column("Applications Count", justify="right", style="bold green", width=22)
    for row in summary["method_breakdown"]:
        m_table.add_row(row["method"], str(row["count"]))
    console.print(m_table)

    # Detailed table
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


@cli.command()
def credits(limit: int = typer.Option(15, "--limit", "-l", help="Number of recent calls to show")):
    """Show AI model credit, token usage, and daily quota audit."""
    from app.services.model_audit import model_audit

    summary = model_audit.get_summary()
    today = summary["today"]
    all_time = summary["all_time"]
    q_gemini = summary["quota_status"]["gemini"]
    q_groq = summary["quota_status"]["groq"]

    console.rule("[bold cyan]AI Model Credit & Token Audit[/bold cyan]")
    console.print(f"  [bold]Audit Date:[/bold] {summary['date']}")
    console.print(f"  [bold]Today's Total Calls:[/bold] {today['total_calls']}")
    console.print(f"  [bold]Today's Total Tokens:[/bold] {today['total_tokens']:,}")
    console.print(f"  [bold]Theoretical Value Consumed:[/bold] ${today['total_cost_usd']:.5f} (100% covered by Free Tiers)")
    console.print()

    # Quota table
    q_table = Table(title="Daily Free Quota Status", box=box.SIMPLE_HEAVY)
    q_table.add_column("Provider", style="bold white", width=22)
    q_table.add_column("Used Today", justify="right", width=12)
    q_table.add_column("Daily Free Limit", justify="right", width=16)
    q_table.add_column("Remaining", justify="right", style="green", width=12)
    q_table.add_column("Usage %", justify="right", width=10)

    q_table.add_row(
        "Google Gemini 2.0 Flash",
        str(q_gemini["used_today"]),
        f"{q_gemini['free_limit']:,} req/day",
        str(q_gemini["remaining"]),
        f"{q_gemini['used_pct']}%",
    )
    q_table.add_row(
        "Groq Llama 3.1 8B",
        str(q_groq["used_today"]),
        f"{q_groq['free_limit']:,} req/day",
        str(q_groq["remaining"]),
        f"{q_groq['used_pct']}%",
    )
    console.print(q_table)

    # Provider breakdown table
    p_table = Table(title="Token & Cost Breakdown (Today)", box=box.SIMPLE_HEAVY)
    p_table.add_column("Provider", style="cyan", width=15)
    p_table.add_column("Calls", justify="right", width=8)
    p_table.add_column("Prompt Tokens", justify="right", width=14)
    p_table.add_column("Completion Tokens", justify="right", width=18)
    p_table.add_column("Total Tokens", justify="right", width=14)
    p_table.add_column("Avg Latency", justify="right", width=12)
    p_table.add_column("Retail Cost", justify="right", style="yellow", width=12)

    for prov, p_data in today["by_provider"].items():
        if p_data["calls"] > 0:
            p_table.add_row(
                prov.capitalize(),
                str(p_data["calls"]),
                f"{p_data['prompt_tokens']:,}",
                f"{p_data['completion_tokens']:,}",
                f"{p_data['total_tokens']:,}",
                f"{p_data['avg_latency_ms']:.1f}ms",
                f"${p_data['cost_usd']:.5f}",
            )
    if today["total_calls"] > 0:
        console.print(p_table)

    # Recent calls table
    recent_logs = model_audit.get_recent_logs(limit=limit)
    if recent_logs:
        log_table = Table(title=f"Recent {len(recent_logs)} Model Calls", box=box.SIMPLE_HEAVY)
        log_table.add_column("Time (UTC)", width=12)
        log_table.add_column("Task", width=22)
        log_table.add_column("Provider", width=12)
        log_table.add_column("Model", width=20)
        log_table.add_column("Tokens", justify="right", width=10)
        log_table.add_column("Latency", justify="right", width=10)
        log_table.add_column("Status", width=10)

        for log in recent_logs:
            status_str = "[green]OK[/green]" if log.get("success") else "[red]FAIL[/red]"
            ts = log.get("timestamp", "")
            time_str = ts[11:19] if len(ts) >= 19 else ts
            log_table.add_row(
                time_str,
                log.get("task", ""),
                log.get("provider", ""),
                log.get("model", ""),
                str(log.get("total_tokens", 0)),
                f"{log.get('latency_ms', 0):.0f}ms",
                status_str,
            )
        console.print(log_table)
    else:
        console.print("[dim]No model calls logged yet today. Calls are logged automatically when the agent interacts with screening questions.[/dim]")


# ─────────────────────────────────────────────────────────────────────────────
# Export
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def export_jobs(
    output: str = typer.Option("data/exports/jobs.csv", "--output", "-o"),
    min_score: float = typer.Option(0, "--min-score"),
):
    """Export jobs to CSV."""
    _init()
    Path(output).parent.mkdir(parents=True, exist_ok=True)

    with session_scope() as db:
        query = db.query(Job)
        if min_score > 0:
            query = query.filter(Job.final_score >= min_score)
        all_jobs = query.order_by(Job.final_score.desc()).all()

    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "id", "title", "company", "location", "final_score",
            "resume_match", "skill_match", "required_skills",
            "apply_url", "discovered_at",
        ])
        writer.writeheader()
        for job in all_jobs:
            writer.writerow({
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "final_score": job.final_score,
                "resume_match": job.resume_match_score,
                "skill_match": job.skill_match_score,
                "required_skills": "|".join(job.get_required_skills()),
                "apply_url": job.apply_url,
                "discovered_at": job.discovered_at,
            })

    console.print(f"[green]Exported {len(all_jobs)} jobs to {output}[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# Reset alerts
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def reset_alerts():
    """Reset alert_sent flag — re-trigger Telegram alerts on next cycle."""
    _init()
    with session_scope() as db:
        count = db.query(Job).filter_by(alert_sent=True).update({"alert_sent": False})
    console.print(f"[green]Reset {count} alert flags.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard & Web UI
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def dashboard(
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Bind host"),
    port: int = typer.Option(8000, "--port", "-p", help="Bind port"),
    reload: bool = typer.Option(False, "--reload", help="Enable auto-reload"),
):
    """Launch the Web Frontend Dashboard and API server."""
    _init()
    import uvicorn
    console.print(f"[bold cyan]🚀 Launching NaukriBot Dashboard at:[/bold cyan] [bold green]http://{host}:{port}[/bold green]")
    console.print("[dim]Press Ctrl+C to stop.[/dim]")
    uvicorn.run("app.api.main:app", host=host, port=port, reload=reload)


# ─────────────────────────────────────────────────────────────────────────────
# Run once
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
def run_once():
    """Trigger one job discovery cycle immediately."""
    asyncio.run(_run_once_async())


async def _run_once_async():
    _init()
    console.print("[cyan]Running single discovery cycle...[/cyan]")
    from app.agents.job_hunter_agent import JobHunterAgent
    agent = JobHunterAgent()
    await agent.bootstrap()
    await agent.run_cycle()
    console.print("[green]Cycle complete.[/green]")


if __name__ == "__main__":
    cli()
