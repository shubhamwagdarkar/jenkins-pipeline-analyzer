from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.models import AnalysisReport, BuildStatus, JobStats
from src.report_generator import (
    _duration_label,
    build_flaky_chart,
    build_pass_rate_chart,
    render_report,
    save_report,
)

TEMPLATES_DIR = Path(__file__).parent.parent / "templates"


def _sample_report() -> AnalysisReport:
    jobs = [
        JobStats(
            job_name="api-tests",
            total_builds=20,
            successful_builds=18,
            failed_builds=2,
            pass_rate=0.90,
            avg_duration_seconds=75.0,
            flaky_score=0.05,
            trend="stable",
            last_build_status=BuildStatus.SUCCESS,
        ),
        JobStats(
            job_name="deploy-prod",
            total_builds=10,
            successful_builds=6,
            failed_builds=4,
            pass_rate=0.60,
            avg_duration_seconds=300.0,
            flaky_score=0.50,
            trend="degrading",
            last_build_status=BuildStatus.FAILURE,
        ),
    ]
    return AnalysisReport(
        generated_at=datetime(2024, 3, 1, 12, 0, tzinfo=timezone.utc),
        period_days=7,
        jenkins_url="http://jenkins.local:8080",
        total_jobs=2,
        jobs=jobs,
        overall_pass_rate=0.80,
        flaky_jobs=["deploy-prod"],
    )


class TestDurationLabel:
    def test_seconds(self):
        assert _duration_label(45) == "45s"

    def test_minutes(self):
        assert _duration_label(90) == "1.5m"

    def test_hours(self):
        assert _duration_label(7200) == "2.0h"

    def test_exactly_one_minute(self):
        assert _duration_label(60) == "1.0m"


class TestCharts:
    def test_pass_rate_chart_returns_html(self):
        report = _sample_report()
        html = build_pass_rate_chart(report.jobs)
        assert "<div" in html
        assert "plotly" in html.lower() or "api-tests" in html

    def test_flaky_chart_empty_when_no_flaky_jobs(self):
        jobs = [
            JobStats(
                job_name="stable",
                total_builds=10,
                successful_builds=10,
                failed_builds=0,
                pass_rate=1.0,
                avg_duration_seconds=30.0,
                flaky_score=0.0,
                trend="stable",
            )
        ]
        assert build_flaky_chart(jobs) == ""

    def test_flaky_chart_returns_html_when_flaky_jobs_exist(self):
        report = _sample_report()
        html = build_flaky_chart(report.jobs)
        assert "<div" in html


class TestRenderReport:
    def test_contains_job_names(self):
        report = _sample_report()
        html = render_report(report, TEMPLATES_DIR)
        assert "api-tests" in html
        assert "deploy-prod" in html

    def test_contains_jenkins_url(self):
        report = _sample_report()
        html = render_report(report, TEMPLATES_DIR)
        assert "jenkins.local" in html

    def test_contains_flaky_job_alert(self):
        report = _sample_report()
        html = render_report(report, TEMPLATES_DIR)
        assert "deploy-prod" in html

    def test_contains_plotly_script_tag(self):
        report = _sample_report()
        html = render_report(report, TEMPLATES_DIR)
        assert "plotly" in html.lower()

    def test_is_valid_html(self):
        report = _sample_report()
        html = render_report(report, TEMPLATES_DIR)
        assert html.startswith("<!DOCTYPE html")
        assert "</html>" in html


class TestSaveReport:
    def test_creates_file(self, tmp_path):
        out = tmp_path / "reports" / "report.html"
        save_report("<html>ok</html>", out)
        assert out.exists()
        assert out.read_text() == "<html>ok</html>"

    def test_creates_parent_directories(self, tmp_path):
        out = tmp_path / "a" / "b" / "c" / "report.html"
        save_report("content", out)
        assert out.exists()
