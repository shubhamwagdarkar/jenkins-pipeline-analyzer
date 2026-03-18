from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class BuildStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    UNSTABLE = "UNSTABLE"
    ABORTED = "ABORTED"
    NOT_BUILT = "NOT_BUILT"
    UNKNOWN = "UNKNOWN"


class BuildResult(BaseModel):
    job_name: str
    build_number: int
    status: BuildStatus
    duration_seconds: float
    timestamp: datetime


class JobStats(BaseModel):
    job_name: str
    total_builds: int
    successful_builds: int
    failed_builds: int
    pass_rate: float = Field(ge=0.0, le=1.0)
    avg_duration_seconds: float
    flaky_score: float = Field(ge=0.0, le=1.0)
    trend: str  # "improving" | "degrading" | "stable" | "insufficient_data"
    last_build_status: Optional[BuildStatus] = None


class AnalysisReport(BaseModel):
    generated_at: datetime
    period_days: int
    jenkins_url: str
    total_jobs: int
    jobs: list[JobStats]
    overall_pass_rate: float
    flaky_jobs: list[str]
