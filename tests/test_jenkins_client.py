from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from src.jenkins_client import JenkinsClient, JenkinsClientError
from src.models import BuildStatus


@pytest.fixture()
def client() -> JenkinsClient:
    return JenkinsClient(
        base_url="http://jenkins.local:8080",
        username="admin",
        token="secret-token",
        timeout=5,
    )


def _mock_response(json_data: dict, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = json_data
    resp.status_code = status_code
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
            response=resp
        )
    else:
        resp.raise_for_status.return_value = None
    return resp


class TestGetJobNames:
    def test_returns_all_job_names(self, client):
        mock_resp = _mock_response({"jobs": [{"name": "api-tests"}, {"name": "deploy-prod"}]})
        with patch.object(client.session, "get", return_value=mock_resp):
            names = client.get_job_names()
        assert names == ["api-tests", "deploy-prod"]

    def test_empty_jobs_list(self, client):
        mock_resp = _mock_response({"jobs": []})
        with patch.object(client.session, "get", return_value=mock_resp):
            assert client.get_job_names() == []

    def test_missing_jobs_key(self, client):
        mock_resp = _mock_response({})
        with patch.object(client.session, "get", return_value=mock_resp):
            assert client.get_job_names() == []

    def test_passes_tree_param(self, client):
        mock_resp = _mock_response({"jobs": []})
        with patch.object(client.session, "get", return_value=mock_resp) as mock_get:
            client.get_job_names()
        call_kwargs = mock_get.call_args
        assert "tree" in call_kwargs.kwargs.get("params", {}) or \
               "tree" in (call_kwargs.args[1] if len(call_kwargs.args) > 1 else {})


class TestGetBuilds:
    def _raw_build(
        self,
        number: int,
        result: str = "SUCCESS",
        duration_ms: int = 60000,
        timestamp_ms: int = 1_700_000_000_000,
    ) -> dict:
        return {
            "number": number,
            "result": result,
            "duration": duration_ms,
            "timestamp": timestamp_ms,
        }

    def test_returns_build_results(self, client):
        mock_resp = _mock_response(
            {"builds": [self._raw_build(1, "SUCCESS"), self._raw_build(2, "FAILURE")]}
        )
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-job", count=10)
        assert len(builds) == 2
        assert builds[0].status == BuildStatus.SUCCESS
        assert builds[1].status == BuildStatus.FAILURE

    def test_skips_in_progress_builds(self, client):
        raw = self._raw_build(1)
        raw["result"] = None
        mock_resp = _mock_response({"builds": [raw]})
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-job")
        assert builds == []

    def test_duration_converted_from_ms(self, client):
        mock_resp = _mock_response({"builds": [self._raw_build(1, duration_ms=90_000)]})
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-job")
        assert builds[0].duration_seconds == pytest.approx(90.0)

    def test_unknown_result_maps_to_unknown_status(self, client):
        mock_resp = _mock_response({"builds": [self._raw_build(1, result="SOME_NEW_STATUS")]})
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-job")
        assert builds[0].status == BuildStatus.UNKNOWN

    def test_builds_sorted_oldest_first(self, client):
        earlier = self._raw_build(2, timestamp_ms=1_700_000_000_000)
        later = self._raw_build(1, timestamp_ms=1_700_100_000_000)
        mock_resp = _mock_response({"builds": [later, earlier]})
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-job")
        assert builds[0].build_number == 2
        assert builds[1].build_number == 1

    def test_job_name_set_on_each_build(self, client):
        mock_resp = _mock_response({"builds": [self._raw_build(1)]})
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("pipeline-x")
        assert builds[0].job_name == "pipeline-x"


class TestConnectionErrors:
    def test_connection_error_raises_client_error(self, client):
        with patch.object(
            client.session, "get", side_effect=requests.exceptions.ConnectionError("refused")
        ):
            with pytest.raises(JenkinsClientError, match="Cannot connect"):
                client.get_job_names()

    def test_timeout_raises_client_error(self, client):
        with patch.object(
            client.session, "get", side_effect=requests.exceptions.Timeout("timed out")
        ):
            with pytest.raises(JenkinsClientError, match="timed out"):
                client.get_job_names()

    def test_http_error_raises_client_error(self, client):
        mock_resp = _mock_response({}, status_code=401)
        with patch.object(client.session, "get", return_value=mock_resp):
            with pytest.raises(JenkinsClientError):
                client.get_job_names()
