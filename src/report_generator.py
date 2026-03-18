from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import AnalysisReport, BuildStatus, JobStats


def _duration_label(seconds: float) -> str:
    """Human-readable duration string."""
    if seconds < 60:
        return f"{seconds:.0f}s"
    minutes = seconds / 60
    if minutes < 60:
        return f"{minutes:.1f}m"
    return f"{minutes / 60:.1f}h"


def _status_color(pass_rate: float) -> str:
    if pass_rate >= 0.9:
        return "#22c55e"
    if pass_rate >= 0.7:
        return "#f59e0b"
    return "#ef4444"


def build_pass_rate_chart(jobs: list[JobStats]) -> str:
    df = pd.DataFrame(
        [{"job": j.job_name, "pass_rate": j.pass_rate} for j in jobs]
    ).sort_values("pass_rate")

    fig = go.Figure(
        go.Bar(
            x=df["pass_rate"],
            y=df["job"],
            orientation="h",
            marker_color=[_status_color(r) for r in df["pass_rate"]],
            text=[f"{r:.0%}" for r in df["pass_rate"]],
            textposition="outside",
        )
    )
    fig.update_layout(
        title="Pass Rate by Job",
        xaxis=dict(tickformat=".0%", range=[0, 1.15]),
        height=max(300, len(jobs) * 42),
        margin=dict(l=10, r=40, t=45, b=20),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def build_duration_chart(jobs: list[JobStats]) -> str:
    df = pd.DataFrame(
        [{"job": j.job_name, "minutes": j.avg_duration_seconds / 60} for j in jobs]
    ).sort_values("minutes", ascending=False)

    fig = go.Figure(
        go.Bar(
            x=df["job"],
            y=df["minutes"],
            marker_color="#6366f1",
            text=[_duration_label(m * 60) for m in df["minutes"]],
            textposition="outside",
        )
    )
    fig.update_layout(
        title="Average Build Duration",
        yaxis_title="Minutes",
        height=350,
        margin=dict(l=10, r=10, t=45, b=80),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def build_flaky_chart(jobs: list[JobStats]) -> str:
    flaky = [j for j in jobs if j.flaky_score > 0]
    if not flaky:
        return ""

    df = pd.DataFrame(
        [{"job": j.job_name, "score": j.flaky_score} for j in flaky]
    ).sort_values("score", ascending=False)

    colors = ["#ef4444" if s > 0.4 else "#f59e0b" for s in df["score"]]

    fig = go.Figure(
        go.Bar(
            x=df["job"],
            y=df["score"],
            marker_color=colors,
            text=[f"{s:.2f}" for s in df["score"]],
            textposition="outside",
        )
    )
    fig.update_layout(
        title="Flakiness Score by Job",
        yaxis=dict(title="Flaky Score", range=[0, 1.15]),
        height=350,
        margin=dict(l=10, r=10, t=45, b=80),
        plot_bgcolor="white",
        paper_bgcolor="white",
        shapes=[
            dict(
                type="line",
                x0=-0.5,
                x1=len(df) - 0.5,
                y0=0.4,
                y1=0.4,
                line=dict(color="#ef4444", width=1, dash="dash"),
            )
        ],
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def build_trend_chart(jobs: list[JobStats]) -> str:
    counts: dict[str, int] = {}
    for j in jobs:
        counts[j.trend] = counts.get(j.trend, 0) + 1

    labels = ["Improving", "Stable", "Degrading", "Insufficient Data"]
    keys = ["improving", "stable", "degrading", "insufficient_data"]
    values = [counts.get(k, 0) for k in keys]
    colors = ["#22c55e", "#6366f1", "#ef4444", "#94a3b8"]

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            marker_colors=colors,
            hole=0.4,
            textinfo="label+value",
        )
    )
    fig.update_layout(
        title="Pipeline Trend Distribution",
        height=320,
        margin=dict(l=10, r=10, t=45, b=20),
        paper_bgcolor="white",
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def render_report(report: AnalysisReport, template_dir: Path) -> str:
    """Render the full HTML report from a Jinja2 template."""
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("report.html.j2")

    charts = {
        "pass_rate": build_pass_rate_chart(report.jobs),
        "duration": build_duration_chart(report.jobs),
        "flaky": build_flaky_chart(report.jobs),
        "trend": build_trend_chart(report.jobs),
    }

    return template.render(
        report=report,
        charts=charts,
        generated_at=report.generated_at.strftime("%Y-%m-%d %H:%M UTC"),
        duration_label=_duration_label,
    )


def save_report(html: str, output_path: Path) -> None:
    """Write rendered HTML to disk, creating parent directories as needed."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
