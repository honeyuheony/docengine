"""변환 서버 설정(ServerConfig·명령줄 인자·환경 변수) 검증 단위 시험."""

from __future__ import annotations

from typing import Any

import pytest

from docengine import cli
from docengine.server import (
    ENV_DRAIN_SECONDS,
    ENV_HMAC_SECRET,
    ENV_JOB_RETENTION_SECONDS,
    ENV_JOB_STORE_MAX_BYTES,
    ENV_LOG_FORMAT,
    ENV_MAX_ACTIVE,
    ENV_MAX_ACTIVE_JOBS,
    ENV_MAX_JOBS_PER_WORKER,
    ENV_MAX_QUEUED_JOBS,
    ENV_MAX_WAITING,
    ENV_MAX_WORKER_RSS_MIB,
    ENV_OFFICE_RENDERER,
    ENV_READY_INTERVAL_SECONDS,
    ENV_TIMEOUT_SECONDS,
    ServerConfig,
)


def test_server_config_keeps_default_max_active_and_max_waiting() -> None:
    config = ServerConfig.from_cli_and_env(env={})
    assert (config.max_active, config.max_waiting, config.timeout_seconds) == (2, 8, 300.0)
    assert config.max_jobs_per_worker == 100
    assert config.effective_drain_seconds == 300.0
    assert config.job_retention_seconds == 600.0
    assert config.job_store_max_bytes == 1024 * 1024 * 1024
    assert config.max_queued_jobs == 64
    assert config.effective_max_active_jobs == 1
    assert config.log_format == "json"
    assert config.office_renderer == "libreoffice"
    assert config.hmac_secret is None
    assert ServerConfig(max_active=4).effective_max_active_jobs == 3
    assert ServerConfig(max_active=1).effective_max_active_jobs == 1


def test_server_config_reads_environment_variables_and_prefers_cli_flags() -> None:
    env = {
        ENV_MAX_ACTIVE: "4",
        ENV_MAX_WAITING: "32",
        ENV_TIMEOUT_SECONDS: "120.5",
        ENV_MAX_JOBS_PER_WORKER: "50",
        ENV_MAX_WORKER_RSS_MIB: "768",
        ENV_READY_INTERVAL_SECONDS: "30",
        ENV_DRAIN_SECONDS: "45",
        ENV_JOB_RETENTION_SECONDS: "120",
        ENV_JOB_STORE_MAX_BYTES: "4194304",
        ENV_MAX_QUEUED_JOBS: "16",
        ENV_MAX_ACTIVE_JOBS: "2",
        ENV_LOG_FORMAT: "text",
        ENV_OFFICE_RENDERER: "none",
        ENV_HMAC_SECRET: "  env-secret-값  ",
    }
    from_env = ServerConfig.from_cli_and_env(env=env)
    assert (from_env.max_active, from_env.max_waiting, from_env.timeout_seconds) == (4, 32, 120.5)
    assert (from_env.max_jobs_per_worker, from_env.max_worker_rss_mib) == (50, 768)
    assert (from_env.ready_interval_seconds, from_env.effective_drain_seconds) == (30.0, 45.0)
    assert (
        from_env.job_retention_seconds,
        from_env.job_store_max_bytes,
        from_env.max_queued_jobs,
        from_env.effective_max_active_jobs,
        from_env.log_format,
        from_env.office_renderer,
        from_env.hmac_secret,
    ) == (120.0, 4194304, 16, 2, "text", "none", "  env-secret-값  ".encode())
    assert "env-secret" not in repr(from_env)
    assert ServerConfig.from_cli_and_env(env={ENV_HMAC_SECRET: ""}).hmac_secret is None

    overridden = ServerConfig.from_cli_and_env(
        max_active=6,
        max_waiting=16,
        timeout_seconds=90.0,
        max_jobs_per_worker=25,
        job_retention_seconds=30.0,
        job_store_max_bytes=1024,
        max_queued_jobs=8,
        max_active_jobs=4,
        log_format="json",
        office_renderer="libreoffice",
        env=env,
    )
    assert (overridden.max_active, overridden.max_waiting, overridden.timeout_seconds) == (6, 16, 90.0)
    assert overridden.max_jobs_per_worker == 25
    assert (
        overridden.job_retention_seconds,
        overridden.job_store_max_bytes,
        overridden.max_queued_jobs,
        overridden.effective_max_active_jobs,
        overridden.log_format,
        overridden.office_renderer,
    ) == (30.0, 1024, 8, 4, "json", "libreoffice")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_active": 0},
        {"max_active": -2},
        {"max_waiting": -1},
        {"timeout_seconds": 0.0},
        {"timeout_seconds": -5.0},
        {"timeout_seconds": float("nan")},
        {"timeout_seconds": float("inf")},
        {"max_jobs_per_worker": 0},
        {"max_worker_rss_mib": 0},
        {"ready_interval_seconds": -1.0},
        {"drain_seconds": -0.5},
        {"job_retention_seconds": 0.0},
        {"job_retention_seconds": -1.0},
        {"job_store_max_bytes": 0},
        {"max_queued_jobs": -1},
        {"max_active": 2, "max_active_jobs": 0},
        {"max_active": 2, "max_active_jobs": 3},
        {"log_format": "yaml"},
        {"office_renderer": "off"},
        {"office_renderer": "pdf"},
    ],
)
def test_server_config_rejects_invalid_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ServerConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("env_name", "bad_value"),
    [
        (ENV_MAX_ACTIVE, "abc"),
        (ENV_MAX_ACTIVE, "0"),
        (ENV_MAX_WAITING, "-1"),
        (ENV_TIMEOUT_SECONDS, "0"),
        (ENV_TIMEOUT_SECONDS, "not-a-number"),
        (ENV_MAX_JOBS_PER_WORKER, "0"),
        (ENV_JOB_RETENTION_SECONDS, "0"),
        (ENV_JOB_STORE_MAX_BYTES, "0"),
        (ENV_MAX_QUEUED_JOBS, "-1"),
        (ENV_MAX_ACTIVE_JOBS, "99"),
        (ENV_LOG_FORMAT, "xml"),
        (ENV_OFFICE_RENDERER, "off"),
        (ENV_OFFICE_RENDERER, "invalid"),
    ],
)
def test_cli_serve_exits_2_on_invalid_environment_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], env_name: str, bad_value: str
) -> None:
    monkeypatch.setenv(env_name, bad_value)
    assert cli.main(["serve"]) == 2
    assert capsys.readouterr().err.strip()


@pytest.mark.parametrize(
    "argv",
    [
        ["serve", "--max-active", "0"],
        ["serve", "--max-waiting", "-1"],
        ["serve", "--timeout-seconds", "0"],
        ["serve", "--max-jobs-per-worker", "0"],
        ["serve", "--job-retention-seconds", "0"],
        ["serve", "--job-store-max-bytes", "0"],
        ["serve", "--max-queued-jobs", "-1"],
        ["serve", "--max-active-jobs", "99"],
    ],
)
def test_cli_serve_exits_2_on_invalid_cli_argument(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    assert cli.main(argv) == 2
    assert capsys.readouterr().err.strip()


def test_cli_serve_passes_parsed_config_to_create_app(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    captured: list[tuple[ServerConfig, str, int]] = []

    def fake_run(app: Any, host: str, port: int) -> None:
        config: ServerConfig = app.state.config
        captured.append((config, host, port))

    monkeypatch.setattr(uvicorn, "run", fake_run)
    code = cli.main(
        [
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            "18162",
            "--max-active",
            "4",
            "--max-waiting",
            "16",
            "--timeout-seconds",
            "90",
            "--max-jobs-per-worker",
            "40",
        ]
    )
    assert code == 0
    assert len(captured) == 1
    config, host, port = captured[0]
    assert (host, port) == ("127.0.0.1", 18162)
    assert (config.max_active, config.max_waiting, config.timeout_seconds, config.max_jobs_per_worker) == (
        4,
        16,
        90.0,
        40,
    )
