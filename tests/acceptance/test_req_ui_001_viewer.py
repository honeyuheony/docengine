"""REQ-UI-001~010, REQ-VIEW-040~042, REQ-SRV-003: 기본 뷰어 화면과 viewer-js 브라우저 시험(viewer/tests)의 결과를 요구사항별로 확인한다.

브라우저 시험은 `npm --prefix viewer run test:acceptance`이고, 이 모듈은 그것을 한 번 돌려 시험 이름의 REQ 표시로 결과를 나눈다.
"""

import os
import re
import subprocess
from functools import cache
from pathlib import Path

import pytest
from external_inputs import corpus_root

pytestmark = [pytest.mark.corpus, pytest.mark.viewer_npm]
REPO = Path(__file__).resolve().parents[2]


@cache
def results() -> dict[str, bool]:
    environment = os.environ | {"REA_HWP_CORPUS": str(corpus_root())}
    completed = subprocess.run(
        ["npm", "--prefix", str(REPO / "viewer"), "run", "test:acceptance"],
        capture_output=True,
        text=True,
        timeout=900,
        env=environment,
        check=False,
    )
    lines = re.findall(r"^(ok|not ok) \d+ - (.+)$", completed.stdout, re.MULTILINE)
    assert lines, completed.stdout[-2000:] + completed.stderr[-2000:]
    passed: dict[str, bool] = {}
    for status, name in lines:
        for req in re.findall(r"(REQ-[A-Z]+-\d+|TH-\d+)", name):
            passed[req] = passed.get(req, True) and status == "ok"
    return passed


def check(req: str) -> None:
    assert results().get(req) is True, f"{req}: {results()}"


def test_req_ui_001_static_viewer_shows_pages() -> None:
    check("REQ-UI-001")


def test_req_ui_002_encrypted_package_opens_with_posted_key() -> None:
    check("REQ-UI-002")


def test_req_ui_003_navigation_zoom_search() -> None:
    check("REQ-UI-003")


def test_req_ui_004_highlight_and_selection_messages() -> None:
    check("REQ-UI-004")


def test_req_ui_006_watermark_over_pages() -> None:
    check("REQ-UI-006")


def test_req_ui_007_copy_and_print_can_be_turned_off() -> None:
    check("REQ-UI-007")


def test_req_ui_008_strict_csp_and_no_outside_request() -> None:
    check("REQ-UI-008")


def test_req_ui_009_keyboard_and_readable_text_layer() -> None:
    check("REQ-UI-009")


def test_req_ui_010_works_at_360px() -> None:
    check("REQ-UI-010")


def test_req_view_040_viewer_js_highlights_by_element_range() -> None:
    check("REQ-VIEW-040")


def test_req_view_041_viewer_js_has_no_runtime_dependency() -> None:
    check("REQ-VIEW-041")


def test_req_view_042_viewer_works_in_firefox() -> None:
    check("REQ-VIEW-042")


def test_req_ui_005_fetches_only_pages_near_the_view() -> None:
    check("REQ-UI-005")


def test_req_srv_003_package_alone_drives_the_viewer() -> None:
    check("REQ-SRV-003")


def test_req_srv_005_viewer_rejects_tampered_package() -> None:
    check("REQ-SRV-005")


def test_req_ui_011_bundle_size_within_th18() -> None:
    check("TH-18")
