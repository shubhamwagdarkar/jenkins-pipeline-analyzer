from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.analyzer import (
    FLAKY_THRESHOLD,
    TREND_DELTA,
    analyze_job,
    build_report,
    calculate_avg_duration,
    calculate_flaky_score,
    calculate_pass_rate,
    detect_trend,
)
from src.models import BuildResult, BuildStatus


def _build(
    status: BuildStatus,
    number: int = 1,
    duration: float = 60.0,
    job: str = "test-job",
) -> BuildResult:
    return BuildResult(
        job_name=job,
        build_number=number,
        status=status,
        duration_seconds=duration,
        timestamp=datetime(2024, 1, number % 28 + 1, tzinfo=timezone.utc),
    )


S = BuildStatus.SUCCESS
F = BuildStatus.FAILURE
U = BuildStatus.UNSTABLE
A = BuildStatus.ABORTED


# ---------------------------------------------------------------------------
# calculate_pass_rate
# ---------------------------------------------------------------------------

class TestPassRate:
    def test_all_success(self):
        builds = [_build(S, i) for i in range(1, 6)]
        assert calculate_pass_rate(builds) == 1.0

    def test_all_failure(self):
        builds = [_build(F, i) for i in range(1, 6)]
        assert calculate_pass_rate(builds) == 0.0

    def test_mixed(self):
        builds = [_build(S, 1), _build(S, 2), _build(F, 3), _build(F, 4)]
        assert calculate_pass_rate(builds) == pytest.approx(0.5)

    def test_unstable_counts_as_failure(self):
        builds = [_build(S, 1), _build(U, 2), _build(U, 3)]
        assert calculate_pass_rate(builds) == pytest.approx(1 / 3)

    def test_aborted_counts_as_non_success(self):
        builds = [_build(S, 1), _build(A, 2)]
        assert calculate_pass_rate(builds) == pytest.approx(0.5)

    def test_empty_returns_zero(self):
        assert calculate_pass_rate([]) == 0.0

    def test_single_success(self):
        assert calculate_pass_rate([_build(S)]) == 1.0

    def test_single_failure(self):
        assert calculate_pass_rate([_build(F)]) == 0.0


# ---------------------------------------------------------------------------
# calculate_avg_duration
# ---------------------------------------------------------------------------

class TestAvgDuration:
    def test_uniform_duration(self):
        builds = [_build(S, i, duration=120.0) for i in range(1, 4)]
        assert calculate_avg_duration(builds) == pytest.approx(120.0)

    def test_varying_durations(self):
        builds = [_build(S, 1, duration=60.0), _build(S, 2, duration=120.0)]
        assert calculate_avg_duration(builds) == pytest.approx(90.0)

    def test_empty_returns_zero(self):
        assert calculate_avg_duration([]) == 0.0

    def test_single_build(self):
        assert calculate_avg_duration([_build(S, 1, duration=45.0)]) == pytest.approx(45.0)


# ---------------------------------------------------------------------------
# calculate_flaky_score
# ---------------------------------------------------------------------------

class TestFlakyScore:
    def test_perfectly_alternating_is_one(self):
        builds = [_build(S, 1), _build(F, 2), _build(S, 3), _build(F, 4), _build(S, 5)]
        assert calculate_flaky_score(builds) == pytest.approx(1.0)

    def test_all_success_is_zero(self):
        builds = [_build(S, i) for i in range(1, 5)]
        assert calculate_flaky_score(builds) == pytest.approx(0.0)

    def test_all_failure_is_zero(self):
        builds = [_build(F, i) for i in range(1, 5)]
        assert calculate_flaky_score(builds) == pytest.approx(0.0)

    def test_single_build_is_zero(self):
        assert calculate_flaky_score([_build(S)]) == 0.0

    def test_empty_is_zero(self):
        assert calculate_flaky_score([]) == 0.0

    def test_aborted_builds_ignored(self):
        # ABORTED between two SUCCESS should not count as alternation
        builds = [_build(S, 1), _build(A, 2), _build(S, 3)]
        assert calculate_flaky_score(builds) == pytest.approx(0.0)

    def test_unstable_treated_as_non_success(self):
        # SUCCESS -> UNSTABLE -> SUCCESS -> UNSTABLE -> SUCCESS = alternating
        builds = [_build(S, 1), _build(U, 2), _build(S, 3), _build(U, 4), _build(S, 5)]
        assert calculate_flaky_score(builds) == pytest.approx(1.0)

    def test_partial_alternation(self):
        # S S F S F  -> alternations at positions (2,3) and (3,4) and (4,5) = 3/4 = 0.75
        builds = [_build(S, 1), _build(S, 2), _build(F, 3), _build(S, 4), _build(F, 5)]
        assert calculate_flaky_score(builds) == pytest.approx(3 / 4)

    def test_threshold_constant_value(self):
        assert FLAKY_THRESHOLD == pytest.approx(0.4)


# ---------------------------------------------------------------------------
# detect_trend
# ---------------------------------------------------------------------------

class TestDetectTrend:
    def _builds_with_rates(self, early_statuses: list, recent_statuses: list) -> list[BuildResult]:
        builds = []
        for i, st in enumerate(early_statuses + recent_statuses, start=1):
            builds.append(_build(st, i))
        return builds

    def test_improving(self):
        # Early half: all failures, recent half: all successes
        builds = self._builds_with_rates([F, F, F, F], [S, S, S, S])
        assert detect_trend(builds) == "improving"

    def test_degrading(self):
        builds = self._builds_with_rates([S, S, S, S], [F, F, F, F])
        assert detect_trend(builds) == "degrading"

    def test_stable(self):
        # Both halves same pass rate
        builds = self._builds_with_rates([S, F, S, F], [S, F, S, F])
        assert detect_trend(builds) == "stable"

    def test_insufficient_data_fewer_than_four(self):
        builds = [_build(S, i) for i in range(1, 4)]
        assert detect_trend(builds) == "insufficient_data"

    def test_insufficient_data_empty(self):
        assert detect_trend([]) == "insufficient_data"

    def test_trend_delta_constant(self):
        assert TREND_DELTA == pytest.approx(0.10)


# ---------------------------------------------------------------------------
# analyze_job
# ---------------------------------------------------------------------------

class TestAnalyzeJob:
    def test_counts_are_correct(self):
        builds = [_build(S, 1), _build(F, 2), _build(U, 3), _build(A, 4)]
        stats = analyze_job("my-job", builds)
        assert stats.total_builds == 4
        assert stats.successful_builds == 1
        assert stats.failed_builds == 2  # F + U

    def test_last_build_status(self):
        builds = [_build(S, 1), _build(F, 2)]
        stats = analyze_job("my-job", builds)
        assert stats.last_build_status == BuildStatus.FAILURE

    def test_empty_builds(self):
        stats = analyze_job("empty-job", [])
        assert stats.total_builds == 0
        assert stats.pass_rate == 0.0
        assert stats.last_build_status is None

    def test_job_name_preserved(self):
        stats = analyze_job("pipeline-x", [_build(S)])
        assert stats.job_name == "pipeline-x"


# ---------------------------------------------------------------------------
# build_report
# ---------------------------------------------------------------------------

class TestBuildReport:
    def _make_jobs_data(self) -> dict:
        return {
            "job-a": [_build(S, 1, job="job-a"), _build(S, 2, job="job-a")],
            "job-b": [_build(F, 1, job="job-b"), _build(F, 2, job="job-b")],
        }

    def test_total_jobs_count(self):
        report = build_report(self._make_jobs_data(), "http://jenkins.local", 7)
        assert report.total_jobs == 2

    def test_overall_pass_rate(self):
        report = build_report(self._make_jobs_data(), "http://jenkins.local", 7)
        # 2 success out of 4 total = 0.5
        assert report.overall_pass_rate == pytest.approx(0.5)

    def test_flaky_jobs_detected(self):
        # Alternating S/F pattern -> flaky score = 1.0, above threshold
        builds = [
            _build(S if i % 2 == 0 else F, i + 1, job="flaky-job")
            for i in range(6)
        ]
        report = build_report({"flaky-job": builds}, "http://jenkins.local", 7)
        assert "flaky-job" in report.flaky_jobs

    def test_stable_job_not_in_flaky_list(self):
        jobs_data = {"stable-job": [_build(S, i, job="stable-job") for i in range(1, 6)]}
        report = build_report(jobs_data, "http://jenkins.local", 7)
        assert "stable-job" not in report.flaky_jobs

    def test_jenkins_url_stored(self):
        report = build_report(self._make_jobs_data(), "http://my-jenkins:8080", 7)
        assert report.jenkins_url == "http://my-jenkins:8080"

    def test_period_days_stored(self):
        report = build_report(self._make_jobs_data(), "http://jenkins.local", 14)
        assert report.period_days == 14
