"""서버·자손 프로세스 RSS, Docker LibreOffice 컨테이너 수, /metrics를 주기적으로 수집한다."""

from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stress.client import get_text

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None

DEFAULT_LO_IMAGE = "docengine-lo:26.2.6"
_METRIC_LINE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*(?:\{[^}]*\})?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)$")
_PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def count_docker_containers(image: str = DEFAULT_LO_IMAGE) -> int | None:
    """지정 이미지의 실행 중 컨테이너 수를 돌려준다. docker가 없거나 실패하면 None."""
    if shutil.which("docker") is None:
        return None
    try:
        completed = subprocess.run(
            ["docker", "ps", "--filter", f"ancestor={image}", "-q"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    return len([line for line in completed.stdout.splitlines() if line.strip()])


def _proc_tree_psutil(root_pid: int) -> dict[str, Any]:
    assert psutil is not None
    try:
        root = psutil.Process(root_pid)
        if not root.is_running() or root.status() == psutil.STATUS_ZOMBIE:
            return {
                "server_alive": False,
                "server_rss_bytes": 0,
                "descendant_count": 0,
                "zombie_count": 0,
                "descendant_rss_bytes": 0,
                "total_rss_bytes": 0,
                "soffice_proc_count": 0,
                "descendant_names": {},
            }
        server_rss = int(root.memory_info().rss)
        children = root.children(recursive=True)
    except psutil.Error:
        return {
            "server_alive": False,
            "server_rss_bytes": 0,
            "descendant_count": 0,
            "zombie_count": 0,
            "descendant_rss_bytes": 0,
            "total_rss_bytes": 0,
            "soffice_proc_count": 0,
            "descendant_names": {},
        }
    desc_rss = 0
    alive_desc = 0
    zombies = 0
    soffice_procs = 0
    names: collections.Counter[str] = collections.Counter()
    for child in children:
        try:
            status = child.status()
            name = child.name()
            if status == psutil.STATUS_ZOMBIE:
                zombies += 1
                names[f"{name}(zombie)"] += 1
                continue
            alive_desc += 1
            desc_rss += int(child.memory_info().rss)
            names[name] += 1
            cmdline = " ".join(child.cmdline()).lower()
            if "soffice" in name.lower() or "soffice" in cmdline or "docker" in name.lower():
                soffice_procs += 1
        except psutil.Error:
            continue
    return {
        "server_alive": True,
        "server_rss_bytes": server_rss,
        "descendant_count": alive_desc,
        "zombie_count": zombies,
        "descendant_rss_bytes": desc_rss,
        "total_rss_bytes": server_rss + desc_rss,
        "soffice_proc_count": soffice_procs,
        "descendant_names": dict(names),
    }


def _read_proc_linux_entry(pid: int) -> tuple[int, str, str, int, str] | None:
    """(ppid, name, state, rss_bytes, cmdline)를 /proc/<pid>에서 읽는다."""
    proc_dir = Path("/proc") / str(pid)
    try:
        stat_text = (proc_dir / "stat").read_text(encoding="utf-8", errors="replace")
        rparen = stat_text.rfind(")")
        lparen = stat_text.find("(")
        if lparen < 0 or rparen < 0:
            return None
        name = stat_text[lparen + 1 : rparen]
        rest = stat_text[rparen + 2 :].split()
        state = rest[0]
        ppid = int(rest[1])
        rss_pages = int(rest[21])
        cmdline = (proc_dir / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        return ppid, name, state, max(0, rss_pages) * _PAGE_SIZE, cmdline
    except (OSError, ValueError, IndexError):
        return None


def _proc_tree_linux(root_pid: int) -> dict[str, Any]:
    entries: dict[int, tuple[int, str, str, int, str]] = {}
    children_map: dict[int, list[int]] = collections.defaultdict(list)
    proc_root = Path("/proc")
    if proc_root.is_dir():
        for entry in proc_root.iterdir():
            if not entry.name.isdecimal():
                continue
            pid = int(entry.name)
            parsed = _read_proc_linux_entry(pid)
            if parsed is not None:
                entries[pid] = parsed
                children_map[parsed[0]].append(pid)
    root_info = entries.get(root_pid)
    if root_info is None or root_info[2] == "Z":
        return {
            "server_alive": False,
            "server_rss_bytes": 0,
            "descendant_count": 0,
            "zombie_count": 0,
            "descendant_rss_bytes": 0,
            "total_rss_bytes": 0,
            "soffice_proc_count": 0,
            "descendant_names": {},
        }
    server_rss = root_info[3]
    queue = collections.deque(children_map.get(root_pid, ()))
    desc_rss = 0
    alive_desc = 0
    zombies = 0
    soffice_procs = 0
    names: collections.Counter[str] = collections.Counter()
    while queue:
        pid = queue.popleft()
        queue.extend(children_map.get(pid, ()))
        info = entries.get(pid)
        if info is None:
            continue
        _, name, state, rss, cmdline = info
        if state == "Z":
            zombies += 1
            names[f"{name}(zombie)"] += 1
            continue
        alive_desc += 1
        desc_rss += rss
        names[name] += 1
        lowered = f"{name} {cmdline}".lower()
        if "soffice" in lowered or "docker" in name.lower():
            soffice_procs += 1
    return {
        "server_alive": True,
        "server_rss_bytes": server_rss,
        "descendant_count": alive_desc,
        "zombie_count": zombies,
        "descendant_rss_bytes": desc_rss,
        "total_rss_bytes": server_rss + desc_rss,
        "soffice_proc_count": soffice_procs,
        "descendant_names": dict(names),
    }


def sample_process_tree(
    root_pid: int | None,
    docker_image: str = DEFAULT_LO_IMAGE,
    docker_baseline: int | None = None,
) -> dict[str, Any]:
    """서버와 모든 자손 프로세스 수·RSS 합과 Docker LibreOffice 컨테이너 수를 1회 잰다."""
    if root_pid is None:
        base: dict[str, Any] = {
            "server_alive": None,
            "server_rss_bytes": None,
            "descendant_count": None,
            "zombie_count": None,
            "descendant_rss_bytes": None,
            "total_rss_bytes": None,
            "soffice_proc_count": None,
            "descendant_names": {},
        }
    elif psutil is not None:
        base = _proc_tree_psutil(root_pid)
    else:
        base = _proc_tree_linux(root_pid)
    docker_count = count_docker_containers(docker_image)
    docker_delta = docker_count - docker_baseline if docker_count is not None and docker_baseline is not None else None
    return base | {
        "docker_lo_containers": docker_count,
        "docker_lo_baseline": docker_baseline,
        "docker_lo_delta": docker_delta,
    }


def parse_prometheus_metrics(text: str) -> dict[str, float]:
    """/metrics 텍스트에서 지표 이름(레이블 포함) → 숫자 표를 뽑는다."""
    parsed: dict[str, float] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _METRIC_LINE.match(stripped)
        if match:
            parsed[match.group(1)] = float(match.group(2))
    return parsed


@dataclass
class RunMonitor:
    """procs.jsonl(1초)과 metrics.jsonl(10초)을 백그라운드 스레드에서 기록한다."""

    base_url: str
    root_pid: int | None
    procs_path: Path
    metrics_path: Path
    docker_image: str = DEFAULT_LO_IMAGE
    docker_baseline: int | None = None
    proc_interval: float = 1.0
    metrics_interval: float = 10.0

    def __post_init__(self) -> None:
        self._stop_event = threading.Event()
        self._phase = "run"
        self._started = 0.0
        self._proc_thread: threading.Thread | None = None
        self._metrics_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.proc_samples: list[dict[str, Any]] = []
        self.metrics_samples: list[dict[str, Any]] = []

    def set_phase(self, phase: str) -> None:
        with self._lock:
            self._phase = phase

    def start(self) -> None:
        self.procs_path.parent.mkdir(parents=True, exist_ok=True)
        self.metrics_path.parent.mkdir(parents=True, exist_ok=True)
        self._started = time.monotonic()
        self._stop_event.clear()
        self._proc_thread = threading.Thread(target=self._proc_loop, name="stress-proc-monitor", daemon=True)
        self._metrics_thread = threading.Thread(target=self._metrics_loop, name="stress-metrics-monitor", daemon=True)
        self._proc_thread.start()
        self._metrics_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._proc_thread is not None:
            self._proc_thread.join(timeout=5.0)
        if self._metrics_thread is not None:
            self._metrics_thread.join(timeout=5.0)

    def _proc_loop(self) -> None:
        with self.procs_path.open("a", encoding="utf-8") as stream:
            while True:
                tick_started = time.monotonic()
                with self._lock:
                    phase = self._phase
                snap = sample_process_tree(self.root_pid, self.docker_image, self.docker_baseline)
                record = {
                    "ts": round(time.time(), 3),
                    "elapsed_s": round(tick_started - self._started, 3),
                    "phase": phase,
                } | snap
                self.proc_samples.append(record)
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                wait = max(0.0, self.proc_interval - (time.monotonic() - tick_started))
                if self._stop_event.wait(wait):
                    break

    def _metrics_loop(self) -> None:
        with self.metrics_path.open("a", encoding="utf-8") as stream:
            while True:
                tick_started = time.monotonic()
                status, body, error = get_text(self.base_url, "/metrics", timeout=5.0)
                record: dict[str, Any] = {
                    "ts": round(time.time(), 3),
                    "elapsed_s": round(tick_started - self._started, 3),
                    "status_code": status,
                    "metrics": parse_prometheus_metrics(body) if status == 200 else {},
                    "error": error,
                }
                self.metrics_samples.append(record)
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                wait = max(0.0, self.metrics_interval - (time.monotonic() - tick_started))
                if self._stop_event.wait(wait):
                    break
