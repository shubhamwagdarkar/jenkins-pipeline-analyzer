from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import typer
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from src.analyzer import build_report
from src.jenkins_client import JenkinsClient, JenkinsClientError
from src.report_generator import render_report, save_report

app = typer.Typer(help="Analyze Jenkins pipeline health and generate an HTML report.")
console = Console()
load_dotenv()


def _load_settings() -> dict:
    path = Path(__file__).parent / "config" / "settings.yaml"
    if path.exists():
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {}


@app.command()
def analyze(
    days: int = typer.Option(None, "--days", "-d", help="Days of build history to include"),
    output: Path = typer.Option(None, "--output", "-o", help="Output path for HTML report"),
    jobs_filter: str = typer.Option(
        "", "--jobs", "-j", help="Comma-separated job names to include (all if empty)"
    ),
    build_count: int = typer.Option(
        None, "--build-count", help="Recent builds to fetch per job"
    ),
) -> None:
    """Fetch Jenkins build history and generate a pipeline health report."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    settings = _load_settings()
    jenkins_cfg = settings.get("jenkins", {})
    report_cfg = settings.get("report", {})

    period_days = days if days is not None else int(jenkins_cfg.get("default_period_days", 7))
    count = build_count if build_count is not None else int(jenkins_cfg.get("default_build_count", 50))
    out_path = output if output is not None else Path(report_cfg.get("default_output_path", "output/report.html"))
    timeout = int(jenkins_cfg.get("request_timeout_seconds", 30))

    jenkins_url = os.getenv("JENKINS_URL", "").strip()
    username = os.getenv("JENKINS_USER", "").strip()
    token = os.getenv("JENKINS_TOKEN", "").strip()

    if not all([jenkins_url, username, token]):
        console.print(
            "[red]Error:[/red] JENKINS_URL, JENKINS_USER, and JENKINS_TOKEN must be set "
            "in the environment or .env file."
        )
        raise typer.Exit(1)

    client = JenkinsClient(base_url=jenkins_url, username=username, token=token, timeout=timeout)

    console.print(f"[bold]Connecting to Jenkins:[/bold] {jenkins_url}")
    try:
        job_names = client.get_job_names()
    except JenkinsClientError as exc:
        console.print(f"[red]Connection failed:[/red] {exc}")
        raise typer.Exit(1)

    if jobs_filter:
        filter_set = {j.strip() for j in jobs_filter.split(",") if j.strip()}
        job_names = [j for j in job_names if j in filter_set]

    if not job_names:
        console.print("[yellow]No jobs found matching the filter.[/yellow]")
        raise typer.Exit(0)

    console.print(f"Fetching builds for [bold]{len(job_names)}[/bold] job(s) (last {period_days} days)...")
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=period_days)

    jobs_data: dict = {}
    for job_name in job_names:
        try:
            builds = client.get_builds(job_name, count=count)
            builds = [b for b in builds if b.timestamp >= cutoff]
            if builds:
                jobs_data[job_name] = builds
        except JenkinsClientError as exc:
            console.print(f"  [yellow]Skipping {job_name}:[/yellow] {exc}")

    if not jobs_data:
        console.print("[yellow]No build data found for the specified period.[/yellow]")
        raise typer.Exit(0)

    report = build_report(jobs_data=jobs_data, jenkins_url=jenkins_url, period_days=period_days)

    templates_dir = Path(__file__).parent / "templates"
    html = render_report(report, templates_dir)
    save_report(html, out_path)

    # Print summary table
    table = Table(title="Pipeline Summary", show_header=True)
    table.add_column("Job", style="bold")
    table.add_column("Builds", justify="right")
    table.add_column("Pass Rate", justify="right")
    table.add_column("Avg Duration", justify="right")
    table.add_column("Flaky Score", justify="right")
    table.add_column("Trend")

    for job in sorted(report.jobs, key=lambda j: j.pass_rate):
        rate_str = f"{job.pass_rate:.0%}"
        rate_color = "green" if job.pass_rate >= 0.9 else "yellow" if job.pass_rate >= 0.7 else "red"
        dur_min = job.avg_duration_seconds / 60
        dur_str = f"{dur_min:.1f}m"
        flaky_color = "red" if job.flaky_score > 0.4 else "yellow" if job.flaky_score > 0.2 else "white"
        trend_color = {"improving": "green", "degrading": "red", "stable": "blue"}.get(job.trend, "white")
        table.add_row(
            job.job_name,
            str(job.total_builds),
            f"[{rate_color}]{rate_str}[/{rate_color}]",
            dur_str,
            f"[{flaky_color}]{job.flaky_score:.2f}[/{flaky_color}]",
            f"[{trend_color}]{job.trend}[/{trend_color}]",
        )

    console.print(table)
    console.print(
        f"\n[bold green]Report saved:[/bold green] {out_path}  "
        f"([bold]{report.total_jobs}[/bold] jobs, "
        f"overall pass rate [bold]{report.overall_pass_rate:.0%}[/bold])"
    )
    if report.flaky_jobs:
        console.print(f"[yellow]Flaky jobs:[/yellow] {', '.join(report.flaky_jobs)}")


if __name__ == "__main__":
    app()
