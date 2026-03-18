from __future__ import annotations

from datetime import datetime, timezone

from .models import AnalysisReport, BuildResult, BuildStatus, JobStats

# Flaky score threshold: jobs above this are flagged in the report.
FLAKY_THRESHOLD: float = 0.4

# Pass-rate delta required to classify a job's trend as improving/degrading.
TREND_DELTA: float = 0.10

_TERMINAL_STATUSES = {BuildStatus.SUCCESS, BuildStatus.FAILURE, BuildStatus.UNSTABLE}


def calculate_pass_rate(builds: list[BuildResult]) -> float:
    """Fraction of builds with SUCCESS status. Returns 0.0 for empty input."""
    if not builds:
        return 0.0
    return sum(1 for b in builds if b.status == BuildStatus.SUCCESS) / len(builds)


def calculate_avg_duration(builds: list[BuildResult]) -> float:
    """Mean build duration in seconds. Returns 0.0 for empty input."""
    if not builds:
        return 0.0
    return sum(b.duration_seconds for b in builds) / len(builds)


def calculate_flaky_score(builds: list[BuildResult]) -> float:
    """
    Proportion of adjacent build pairs where the pass/fail outcome flips.

    Range: 0.0 (fully stable) → 1.0 (perfectly alternating).
    Only terminal statuses (SUCCESS / FAILURE / UNSTABLE) are considered;
    ABORTED and NOT_BUILT builds are ignored.
    """
    relevant = [b for b in builds if b.status in _TERMINAL_STATUSES]
    if len(relevant) < 2:
        return 0.0

    alternations = sum(
        1
        for i in range(1, len(relevant))
        if (relevant[i].status == BuildStatus.SUCCESS)
        != (relevant[i - 1].status == BuildStatus.SUCCESS)
    )
    return alternations / (len(relevant) - 1)


def detect_trend(builds: list[BuildResult]) -> str:
    """
    Compare pass rate of the first half vs the second half of builds.

    Returns one of: "improving", "degrading", "stable", "insufficient_data".
    """
    if len(builds) < 4:
        return "insufficient_data"

    mid = len(builds) // 2
    early_rate = calculate_pass_rate(builds[:mid])
    recent_rate = calculate_pass_rate(builds[mid:])
    delta = recent_rate - early_rate

    if delta > TREND_DELTA:
        return "improving"
    if delta < -TREND_DELTA:
        return "degrading"
    return "stable"


def analyze_job(job_name: str, builds: list[BuildResult]) -> JobStats:
    """Compute all statistics for a single job."""
    successful = sum(1 for b in builds if b.status == BuildStatus.SUCCESS)
    failed = sum(
        1 for b in builds if b.status in {BuildStatus.FAILURE, BuildStatus.UNSTABLE}
    )
    return JobStats(
        job_name=job_name,
        total_builds=len(builds),
        successful_builds=successful,
        failed_builds=failed,
        pass_rate=calculate_pass_rate(builds),
        avg_duration_seconds=calculate_avg_duration(builds),
        flaky_score=calculate_flaky_score(builds),
        trend=detect_trend(builds),
        last_build_status=builds[-1].status if builds else None,
    )


def build_report(
    jobs_data: dict[str, list[BuildResult]],
    jenkins_url: str,
    period_days: int,
) -> AnalysisReport:
    """Aggregate per-job statistics into a single report."""
    job_stats = [analyze_job(name, builds) for name, builds in jobs_data.items()]

    total_builds = sum(j.total_builds for j in job_stats)
    total_success = sum(j.successful_builds for j in job_stats)
    overall_rate = total_success / total_builds if total_builds > 0 else 0.0

    return AnalysisReport(
        generated_at=datetime.now(tz=timezone.utc),
        period_days=period_days,
        jenkins_url=jenkins_url,
        total_jobs=len(job_stats),
        jobs=job_stats,
        overall_pass_rate=overall_rate,
        flaky_jobs=[j.job_name for j in job_stats if j.flaky_score > FLAKY_THRESHOLD],
    )
