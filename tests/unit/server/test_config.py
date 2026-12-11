"""변환 서버 설정(ServerConfig·명령줄 인자·환경 변수) 검증 단위 시험."""

from __future__ import annotations

from typing import Any

import pytest

from docengine import cli
from docengine.server import (
    ENV_DRAIN_SECONDS,
    ENV_MAX_ACTIVE,
    ENV_MAX_JOBS_PER_WORKER,
    ENV_MAX_WAITING,
    ENV_MAX_WORKER_RSS_MIB,
    ENV_READY_INTERVAL_SECONDS,
    ENV_TIMEOUT_SECONDS,
    ServerConfig,
)


def test_server_config_keeps_default_max_active_and_max_waiting() -> None:
    config = ServerConfig.from_cli_and_env(env={})
    assert (config.max_active, config.max_waiting, config.timeout_seconds) == (2, 8, 300.0)
    assert config.max_jobs_per_worker == 100
    assert config.effective_drain_seconds == 300.0


def test_server_config_reads_environment_variables_and_prefers_cli_flags() -> None:
    env = {
        ENV_MAX_ACTIVE: "4",
        ENV_MAX_WAITING: "32",
        ENV_TIMEOUT_SECONDS: "120.5",
        ENV_MAX_JOBS_PER_WORKER: "50",
        ENV_MAX_WORKER_RSS_MIB: "768",
        ENV_READY_INTERVAL_SECONDS: "30",
        ENV_DRAIN_SECONDS: "45",
    }
    from_env = ServerConfig.from_cli_and_env(env=env)
    assert (from_env.max_active, from_env.max_waiting, from_env.timeout_seconds) == (4, 32, 120.5)
    assert (from_env.max_jobs_per_worker, from_env.max_worker_rss_mib) == (50, 768)
    assert (from_env.ready_interval_seconds, from_env.effective_drain_seconds) == (30.0, 45.0)

    overridden = ServerConfig.from_cli_and_env(
        max_active=6, max_waiting=16, timeout_seconds=90.0, max_jobs_per_worker=25, env=env
    )
    assert (overridden.max_active, overridden.max_waiting, overridden.timeout_seconds) == (6, 16, 90.0)
    assert overridden.max_jobs_per_worker == 25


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
