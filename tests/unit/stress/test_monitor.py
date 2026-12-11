import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from stress import monitor


def test_proc_tree_reports_live_current_process_and_missing_pid() -> None:
    pid = os.getpid()
    snap = monitor.sample_process_tree(pid, docker_image="nonexistent-image-for-unit-test", docker_baseline=0)
    assert snap["server_alive"] is True
    assert snap["server_rss_bytes"] > 0
    assert snap["descendant_count"] >= 0
    assert snap["total_rss_bytes"] >= snap["server_rss_bytes"]

    missing = monitor.sample_process_tree(
        999_999_999, docker_image="nonexistent-image-for-unit-test", docker_baseline=0
    )
    assert missing["server_alive"] is False
    assert missing["server_rss_bytes"] == 0
    assert missing["descendant_count"] == 0


def test_proc_tree_none_pid_returns_null_process_fields() -> None:
    snap = monitor.sample_process_tree(None, docker_image="nonexistent-image-for-unit-test", docker_baseline=None)
    assert snap["server_alive"] is None
    assert snap["server_rss_bytes"] is None
    assert snap["descendant_count"] is None


def test_proc_tree_linux_matches_psutil_when_both_available() -> None:
    if not Path("/proc").is_dir() or monitor.psutil is None:
        return
    pid = os.getpid()
    from_psutil = monitor._proc_tree_psutil(pid)
    from_linux = monitor._proc_tree_linux(pid)
    assert from_psutil["server_alive"] is True
    assert from_linux["server_alive"] is True
    assert from_linux["descendant_count"] == from_psutil["descendant_count"]
    # 같은 프로세스를 연이어 읽으므로 RSS 차이는 10MiB 이내여야 한다.
    assert abs(from_linux["server_rss_bytes"] - from_psutil["server_rss_bytes"]) < 10 * 1024 * 1024
