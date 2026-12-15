"""docengine review 화면을 chromium으로 띄워 쪽 보기·탭 넷·쪽 맞춤·흐름 보기·오류 표시·외부 요청 없음을 확인한다."""

import io
import json
import shutil
import socket
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self

import pytest
import uvicorn
from external_inputs import corpus_root
from PIL import Image as PilImage

from docengine.review import VIEWER_APP, create_review_app

pytestmark = [pytest.mark.corpus, pytest.mark.browser]
#: 3쪽짜리 공개 hwp 표본.
HWP = "public/kr_156369128_189359172.hwp"
WAIT_MS = 120_000


class LiveReview:
    def __init__(self, folder: Path) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.origin = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(create_review_app(folder), host="127.0.0.1", port=port, log_level="critical")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        deadline = time.monotonic() + 30
        while not self._server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert self._server.started
        return self

    def __exit__(self, *_: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=30)


def write_short_pdf(path: Path) -> None:
    """쪽 영역에 두 쪽이 다 들어가 스크롤이 생기지 않는 2쪽 PDF(쪽마다 글 요소 하나)."""
    import pymupdf

    document = pymupdf.open()
    for number, text in ((1, "첫 쪽 글이다."), (2, "둘째 쪽 글이다.")):
        page = document.new_page(width=400, height=150)
        page.insert_text((40, 40 * number), text, fontsize=14, fontname="korea")
    document.save(path)


def write_picture_hwpx(path: Path) -> None:
    """그림 한 장이 든 최소 hwpx(검토 화면 흐름 보기 그림·CSS 확인용)."""
    png = io.BytesIO()
    PilImage.new("RGB", (64, 48), (40, 120, 200)).save(png, format="PNG")
    section = (
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
        'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core">'
        "<hp:p><hp:run><hp:t>검토 흐름 그림 본문</hp:t></hp:run></hp:p>"
        '<hp:p><hp:run><hp:pic id="1"><hc:img binaryItemIDRef="img1"/></hp:pic></hp:run></hp:p>'
        "</hs:sec>"
    )
    hpf = (
        '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>'
        '<opf:item id="img1" href="BinData/image1.png" media-type="image/png" isEmbeded="1"/>'
        "</opf:manifest></opf:package>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("version.xml", "<hv:HCFVersion xmlns:hv='http://www.hancom.co.kr/hwpml/2011/version'/>")
        archive.writestr("Contents/content.hpf", hpf)
        archive.writestr("Contents/header.xml", "<hh:head xmlns:hh='http://www.hancom.co.kr/hwpml/2011/head'/>")
        archive.writestr("Contents/section0.xml", section)
        archive.writestr("BinData/image1.png", png.getvalue())


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveReview]:
    assert (VIEWER_APP / "index.html").is_file(), "viewer에서 npm ci && npm run build를 먼저 한다"
    folder = tmp_path_factory.mktemp("review") / "docs"
    (folder / "hwp").mkdir(parents=True)
    shutil.copyfile(corpus_root() / HWP, folder / "hwp" / "sample.hwp")
    (folder / "note.md").write_text("# 흐름 제목\n\n흐름 본문이다.\n", encoding="utf-8")
    (folder / "bad.pdf").write_bytes(b"not a pdf")
    write_short_pdf(folder / "short.pdf")
    write_picture_hwpx(folder / "pic.hwpx")
    with LiveReview(folder) as server:
        yield server


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    from playwright.sync_api import sync_playwright

    from docengine.bench.chromium import chromium_executable

    with sync_playwright() as playwright:
        launched = playwright.chromium.launch(executable_path=str(chromium_executable()))
        yield launched
        launched.close()


class Screen:
    def __init__(self, browser: Any, origin: str) -> None:
        self.origin = origin
        self.requests: list[str] = []
        self.page = browser.new_page(viewport={"width": 1600, "height": 1000})
        self.page.on("request", lambda request: self.requests.append(request.url))
        # CSP가 막은 요청은 request 이벤트 없이 콘솔 오류로만 남는다.
        self.errors: list[str] = []
        self.page.on("console", lambda message: self.errors.append(message.text) if message.type == "error" else None)
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(f"{origin}/")
        self.page.wait_for_selector("#file-rows tr")

    def open(self, file_id: str) -> None:
        self.page.click(f'#file-rows tr[data-id="{file_id}"] button')
        # 화면 CSP가 eval을 막아 wait_for_function 대신 속성 선택자로 기다린다.
        self.page.wait_for_selector("body[data-state=ready], body[data-state=failed]", timeout=WAIT_MS)

    def viewer(self) -> Any:
        frame = self.page.frame_locator("#viewer")
        frame.locator("body[data-ready=true]").wait_for(timeout=WAIT_MS)
        return frame

    def tab(self, name: str) -> Any:
        self.page.click(f'.tabs button[data-tab="{name}"]')
        self.page.wait_for_selector(f'#tab-body[data-tab="{name}"]')
        return self.page.locator("#tab-body")

    def api(self, path: str) -> Any:
        return self.page.evaluate("async (path) => (await fetch(path)).text()", path)


@pytest.fixture
def screen(browser: Any, live: LiveReview) -> Iterator[Screen]:
    opened = Screen(browser, live.origin)
    yield opened
    opened.page.close()


def test_hwp_shows_every_page_in_the_viewer(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")

    assert screen.viewer().locator(".page").count() == 3
    assert screen.page.locator('#file-rows tr[data-id="hwp/sample.hwp"] td').nth(2).inner_text() == "3"


def test_markdown_tab_shows_the_markdown_output(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")

    shown = screen.tab("markdown").locator("pre").inner_text()

    assert shown.strip() == screen.api("/api/part/markdown?id=hwp%2Fsample.hwp").strip()


def test_chunk_tab_lists_section_path_and_length_of_first_page_chunks(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")
    chunks = json.loads(screen.api("/api/part/chunks?id=hwp%2Fsample.hwp"))
    on_first = [c for c in chunks if c["page_start"] is not None and c["page_start"] <= 1 <= c["page_end"]]

    headers = screen.tab("chunks").locator(".item > header").all_inner_texts()

    assert len(headers) == len(on_first) >= 1
    assert all(f"{c['char_count']}자" in h for c, h in zip(on_first, headers, strict=True))


def test_okf_tab_follows_the_page_scrolled_in_the_viewer(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")
    elements = json.loads(screen.api("/api/part/okf?id=hwp%2Fsample.hwp"))["elements"]
    viewer = screen.viewer()
    screen.tab("okf")

    viewer.locator('.page[data-page="2"]').evaluate("element => element.scrollIntoView({block: 'start'})")
    screen.page.wait_for_selector("body[data-page='2']")
    screen.page.wait_for_selector("#tab-body .item[data-page='2']")

    assert screen.page.locator("#tab-body .item:not([data-page='2'])").count() == 0
    assert screen.page.locator("#tab-body .item").count() == len([e for e in elements if e.get("page") == 2])


def test_chunk_tab_keeps_a_chunk_that_started_on_an_earlier_page(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")
    chunks = json.loads(screen.api("/api/part/chunks?id=hwp%2Fsample.hwp"))
    on_second = [c for c in chunks if c["page_start"] is not None and c["page_start"] <= 2 <= c["page_end"]]
    viewer = screen.viewer()
    screen.tab("chunks")

    viewer.locator('.page[data-page="2"]').evaluate("element => element.scrollIntoView({block: 'start'})")
    screen.page.wait_for_selector("body[data-page='2']")
    screen.page.wait_for_selector("#tab-body .note")

    assert [c["page_start"] for c in on_second] == [1]
    assert screen.page.locator("#tab-body .item").count() == len(on_second)


def test_viewer_opens_fitted_to_the_page_width(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")
    area = screen.viewer().locator("#pages")
    first = screen.viewer().locator('.page[data-page="1"]')

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        fitted = area.evaluate("area => area.clientWidth - 24")
        if abs(first.evaluate("page => page.offsetWidth") - fitted) <= 2:
            break
        time.sleep(0.1)

    assert abs(first.evaluate("page => page.offsetWidth") - fitted) <= 2


def test_page_view_column_is_wider_than_the_parsed_column(screen: Screen) -> None:
    view = screen.page.locator("main.view").evaluate("element => element.getBoundingClientRect().width")
    parsed = screen.page.locator("section.parsed").evaluate("element => element.getBoundingClientRect().width")

    assert 1.25 < view / parsed < 1.35


def test_file_names_stay_within_two_lines_when_an_error_column_appears(screen: Screen) -> None:
    screen.open("bad.pdf")

    buttons = screen.page.locator("#file-rows td:first-child button")
    line = float(buttons.first.evaluate("button => getComputedStyle(button).lineHeight").removesuffix("px"))
    heights = buttons.evaluate_all("buttons => buttons.map((button) => button.getBoundingClientRect().height)")

    assert "UNSUPPORTED_FORMAT" in screen.page.locator('#file-rows tr[data-id="bad.pdf"]').inner_text()
    assert max(heights) <= 2 * line + 1


def open_short_document_on_okf_tab(screen: Screen) -> tuple[Any, list[dict[str, Any]]]:
    screen.open("short.pdf")
    elements: list[dict[str, Any]] = json.loads(screen.api("/api/part/okf?id=short.pdf"))["elements"]
    viewer = screen.viewer()
    screen.tab("okf")
    assert viewer.locator("#pages").evaluate("area => area.scrollHeight <= area.clientHeight")
    assert [e["page"] for e in elements] == [1, 2]
    return viewer, elements


def expect_items_on_page(screen: Screen, page: int) -> None:
    from playwright.sync_api import expect

    items = screen.page.locator("#tab-body .item")
    expect(items).to_have_count(1, timeout=5_000)
    expect(items).to_have_attribute("data-page", str(page), timeout=5_000)


def test_short_document_opens_on_its_first_page(screen: Screen) -> None:
    open_short_document_on_okf_tab(screen)

    expect_items_on_page(screen, 1)


def test_short_document_follows_the_viewer_page_buttons(screen: Screen) -> None:
    viewer, _ = open_short_document_on_okf_tab(screen)
    expect_items_on_page(screen, 1)

    viewer.locator("#next").click()
    expect_items_on_page(screen, 2)
    viewer.locator("#prev").click()
    expect_items_on_page(screen, 1)


def test_short_document_follows_the_viewer_page_number_input(screen: Screen) -> None:
    viewer, _ = open_short_document_on_okf_tab(screen)
    expect_items_on_page(screen, 1)

    viewer.locator("#page").fill("2")
    viewer.locator("#page").press("Enter")

    expect_items_on_page(screen, 2)
    assert screen.page.locator("body").get_attribute("data-page") == "2"


def test_canonical_tab_opens_the_json_folded(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")

    keys = json.loads(screen.api("/api/part/canonical?id=hwp%2Fsample.hwp")).keys()

    body = screen.tab("canonical")
    body.locator(".tree > details > details").first.wait_for()

    assert body.locator(".tree > details > summary").inner_text() == f"정본 {{{len(keys)}}}"
    assert body.locator(".tree > details > :is(details, .leaf)").count() == len(keys)
    assert body.locator(".tree details details[open]").count() == 0


def test_document_without_pages_shows_the_flow_view(screen: Screen) -> None:
    screen.open("note.md")

    flow = screen.viewer().frame_locator("iframe.flow")

    assert "흐름 본문이다." in flow.locator("body").inner_text()


def test_hwpx_flow_view_shows_image_and_flow_css_without_csp_error(screen: Screen) -> None:
    screen.open("pic.hwpx")
    viewer = screen.viewer()
    viewer.locator("body[data-flow-ready=true]").wait_for(timeout=WAIT_MS)
    info = screen.page.evaluate(
        """() => {
            const viewerDoc = document.getElementById('viewer').contentDocument;
            const frame = viewerDoc.querySelector('iframe.flow');
            const doc = frame.contentDocument;
            const img = doc.querySelector('img');
            return {
                sandbox: frame.getAttribute('sandbox'),
                maxWidth: getComputedStyle(doc.body).maxWidth,
                text: doc.body.innerText,
                img: img ? { src: img.getAttribute('src'), complete: img.complete, w: img.naturalWidth, h: img.naturalHeight } : null,
            };
        }"""
    )
    assert info["sandbox"] == "allow-same-origin"
    assert info["maxWidth"] == "820px"
    assert "검토 흐름 그림 본문" in info["text"]
    assert info["img"] is not None
    assert info["img"]["src"].startswith("blob:")
    assert info["img"]["complete"] is True
    assert (info["img"]["w"], info["img"]["h"]) == (64, 48)
    assert screen.errors == []


def test_failed_file_shows_its_error_code_in_the_list(screen: Screen) -> None:
    screen.open("bad.pdf")

    row = screen.page.locator('#file-rows tr[data-id="bad.pdf"]')

    assert row.get_attribute("data-status") == "failed"
    assert "UNSUPPORTED_FORMAT" in row.inner_text()


def test_conversion_answer_that_is_not_json_shows_an_error(screen: Screen) -> None:
    from playwright.sync_api import expect

    screen.page.route(
        "**/api/convert*",
        lambda route: route.fulfill(status=500, body="Internal Server Error", content_type="text/plain"),
    )

    row = screen.page.locator('#file-rows tr[data-id="note.md"]')
    before = row.get_attribute("data-status")

    screen.page.click('#file-rows tr[data-id="note.md"] button')

    expect(screen.page.locator("body")).to_have_attribute("data-state", "failed", timeout=10_000)
    assert screen.page.locator("#view-error").inner_text() == "HTTP 500: Internal Server Error"
    assert row.get_attribute("data-status") == before != "busy"


def test_screen_sends_no_request_outside_the_server(screen: Screen) -> None:
    screen.open("hwp/sample.hwp")
    screen.viewer()
    for name in ("chunks", "okf", "canonical"):
        screen.tab(name)
    screen.open("note.md")
    screen.viewer().frame_locator("iframe.flow").locator("body").wait_for()

    outside = [url for url in screen.requests if not url.startswith((f"{screen.origin}/", "blob:", "data:"))]

    assert len(screen.requests) > 10
    assert outside == []
    assert screen.errors == []
