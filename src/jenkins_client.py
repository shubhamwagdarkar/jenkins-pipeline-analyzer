from __future__ import annotations

import logging
from datetime import datetime, timezone

import requests
from requests.auth import HTTPBasicAuth

from .models import BuildResult, BuildStatus

logger = logging.getLogger(__name__)


class JenkinsClientError(Exception):
    pass


class JenkinsClient:
    """Thin wrapper around the Jenkins JSON REST API."""

    def __init__(self, base_url: str, username: str, token: str, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.auth = HTTPBasicAuth(username, token)

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.ConnectionError as exc:
            raise JenkinsClientError(f"Cannot connect to Jenkins at {self.base_url}: {exc}") from exc
        except requests.exceptions.Timeout as exc:
            raise JenkinsClientError(f"Request timed out after {self.timeout}s: {exc}") from exc
        except requests.exceptions.HTTPError as exc:
            raise JenkinsClientError(
                f"HTTP {resp.status_code} from Jenkins: {exc}"
            ) from exc

    def get_job_names(self) -> list[str]:
        """Return all top-level job names."""
        data = self._get("/api/json", params={"tree": "jobs[name]"})
        return [job["name"] for job in data.get("jobs", [])]

    def get_builds(self, job_name: str, count: int = 50) -> list[BuildResult]:
        """
        Return up to *count* completed builds for a job, sorted oldest-first.
        In-progress builds (result=null) are skipped.
        """
        tree = f"builds[number,result,duration,timestamp]{{{0},{count}}}"
        data = self._get(f"/job/{job_name}/api/json", params={"tree": tree})

        builds: list[BuildResult] = []
        for raw in data.get("builds", []):
            if raw.get("result") is None:
                continue  # skip in-progress builds
            try:
                status = BuildStatus(raw["result"])
            except ValueError:
                status = BuildStatus.UNKNOWN

            builds.append(
                BuildResult(
                    job_name=job_name,
                    build_number=raw["number"],
                    status=status,
                    duration_seconds=raw.get("duration", 0) / 1000.0,  # ms -> seconds
                    timestamp=datetime.fromtimestamp(
                        raw["timestamp"] / 1000, tz=timezone.utc
                    ),
                )
            )

        return sorted(builds, key=lambda b: b.timestamp)  # oldest first
