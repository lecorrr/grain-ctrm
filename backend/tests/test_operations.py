import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.test import Client, override_settings

from grain_ctrm import __version__
from grain_ctrm.core.logging import JsonFormatter
from grain_ctrm.core.metrics import render_metrics
from grain_ctrm.core.middleware import REQUEST_ID_HEADER

pytestmark = pytest.mark.django_db


def test_liveness_reports_the_version() -> None:
    response = Client().get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


@pytest.mark.usefixtures("live_redis")
def test_readiness_when_database_and_redis_answer() -> None:
    response = Client().get("/readyz")

    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "redis": "ok"}


@override_settings(REDIS_URL="redis://127.0.0.1:1/0")
def test_readiness_fails_when_redis_is_down() -> None:
    response = Client().get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "ok", "redis": "unavailable"}


def test_metrics_count_requests_by_route() -> None:
    client = Client()
    client.get("/api/v1/contracts/")

    body = client.get("/metrics").content.decode()

    assert 'ctrm_http_requests_total{method="GET",route="api/v1/contracts/",status="401"}' in body
    assert "ctrm_http_request_db_statements_bucket" in body


@pytest.mark.parametrize(
    ("incoming", "echoed"),
    [("3f2a9c1e-77aa-4c5e", True), ("bad id with spaces", False), ("", False)],
)
def test_request_id_is_echoed_only_when_well_formed(incoming: str, echoed: bool) -> None:
    response = Client(headers={REQUEST_ID_HEADER: incoming}).get("/healthz")

    assert (response[REQUEST_ID_HEADER] == incoming) is echoed
    assert len(response[REQUEST_ID_HEADER]) >= 8


def test_every_api_request_is_logged_with_its_statement_count(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="grain_ctrm.request"):
        Client().get("/api/v1/contracts/")

    [record] = caplog.records
    assert record.status == 401  # type: ignore[attr-defined]
    assert record.db_queries == 0  # type: ignore[attr-defined]
    assert record.route == "api/v1/contracts/"  # type: ignore[attr-defined]


def test_json_log_lines_carry_extra_fields() -> None:
    record = logging.makeLogRecord(
        {"name": "x", "levelname": "INFO", "msg": "hello %s", "args": ("you",), "status": 201}
    )

    line = json.loads(JsonFormatter(service="grain-ctrm", version="1.2.3").format(record))

    assert line["message"] == "hello you"
    assert line["status"] == 201
    assert line["service"] == "grain-ctrm"
    assert line["version"] == "1.2.3"


def _load_settings(variable: str, value: str | None) -> subprocess.CompletedProcess[str]:
    """Import the settings in a fresh interpreter, with one variable set or removed."""
    env = os.environ | {
        "DJANGO_SECRET_KEY": "x",
        "DATABASE_URL": "postgres://u:p@localhost/db",
        "REDIS_URL": "redis://localhost:6379/0",
    }
    if value is None:
        del env[variable]
    else:
        env[variable] = value
    return subprocess.run(
        [sys.executable, "-c", "import grain_ctrm.settings"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("variable", "value", "message"),
    [
        ("MARKET_DATA_PROVIDER", "bloomberg", "MARKET_DATA_PROVIDER must be"),
        ("DJANGO_SECRET_KEY", None, "DJANGO_SECRET_KEY"),
        ("PROMETHEUS_MULTIPROC_DIR", "/nonexistent/metrics", "PROMETHEUS_MULTIPROC_DIR="),
    ],
)
def test_bad_configuration_stops_startup(variable: str, value: str | None, message: str) -> None:
    result = _load_settings(variable, value)

    assert result.returncode != 0
    assert message in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to any directory")
def test_metrics_directory_the_workers_cannot_write_stops_startup(tmp_path: Path) -> None:
    # As in a container whose tmpfs belongs to root: every request would fail to record
    # its metrics and answer 500 while the health check, which records none, stays green.
    tmp_path.chmod(0o555)
    try:
        result = _load_settings("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))
    finally:
        tmp_path.chmod(0o755)

    assert result.returncode != 0
    assert "PROMETHEUS_MULTIPROC_DIR=" in result.stderr


def test_writable_metrics_directory_is_accepted(tmp_path: Path) -> None:
    result = _load_settings("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))

    assert result.returncode == 0, result.stderr


def test_metrics_merge_gunicorn_workers_from_the_shared_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))

    payload, content_type = render_metrics()

    assert content_type.startswith("text/plain")
    assert b"python_gc_objects_collected_total" not in payload
