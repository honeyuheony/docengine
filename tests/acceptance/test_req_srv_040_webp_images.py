"""REQ-SRV-040: WebP 축소(image_format·image_max_side·image_quality), 그림 이름·href, 예외 폴백, Pillow 501(C2-4, A2-1·A2-3)."""

from __future__ import annotations

import asyncio
import builtins
import concurrent.futures
import dataclasses
import gzip
import hashlib
import http.client
import io
import json
import re
import socket
import tarfile
import threading
import time
import urllib.request
from typing import Any

import numpy as np
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from external_inputs import corpus_root
from PIL import Image as PilImage
from starlette.testclient import TestClient
from test_req_eng_001_engine_interface import PDF_BYTES, blank_page, canonical_of
from test_req_srv_023_streaming import WAIT_SECONDS, LiveServer

import docengine.server
from docengine import api
from docengine.bench.perf import _multipart
from docengine.model import FormatCode, Image
from docengine.package import NONCE_BYTES, _image_name
from docengine.server import ServerConfig, create_app

CORPUS = corpus_root()
LARGE_PNG_HWP = CORPUS / "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
HREF_PATTERN = re.compile(r'href="\.\./(images/[^"]+)"')


def _tar_entries(raw: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        return [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]


def _wait_job_done(client: TestClient, status_url: str, timeout: float = 60.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot: dict[str, Any] = client.get(status_url).json()
        if snapshot["status"] in ("succeeded", "failed", "cancelled"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")


def _pdf_with_rgb_image(width: int, height: int) -> bytes:
    """width×height RGB 그림 XObject를 담은 1쪽 PDF를 만든다."""
    import zlib

    # 세로·가로 계조 + 블록 무늬로 PNG 크기는 크고 WebP 축소 효과는 분명하게 만든다.
    y = np.arange(height, dtype=np.uint16)[:, None]
    x = np.arange(width, dtype=np.uint16)[None, :]
    arr = np.empty((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = ((x * 255) // width).astype(np.uint8)
    arr[:, :, 1] = ((y * 255) // height).astype(np.uint8)
    arr[:, :, 2] = (((x // 16) * 17 + (y // 16) * 31) % 256).astype(np.uint8)
    compressed = zlib.compress(arr.tobytes(), level=1)

    content = b"q 400 0 0 300 72 400 cm /Im0 Do Q\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>",
        (
            f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} ".encode()
            + b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "
            + b"/Length "
            + str(len(compressed)).encode()
            + b" >>\nstream\n"
            + compressed
            + b"\nendstream"
        ),
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, obj in enumerate(objects, 1):
        offs.append(len(pdf))
        pdf += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offs:
        pdf += f"{off:010d} 00000 n \n".encode()
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(pdf)


def _pdf_with_4000x3000_png() -> bytes:
    """4,000×3,000 RGB 그림 XObject를 담은 1쪽 PDF를 만든다."""
    return _pdf_with_rgb_image(4000, 3000)


def _make_image_bytes(
    width: int,
    height: int,
    fmt: str,
    *,
    mode: str = "RGB",
    exif_orientation: int | None = None,
    noisy: bool = True,
) -> bytes:
    if noisy:
        rng = np.random.default_rng(42)
        channels = 4 if mode == "RGBA" else 3
        data = rng.integers(0, 256, size=(height, width, channels), dtype=np.uint8)
        if mode == "RGBA":
            data[:, :, 3] = np.linspace(40, 220, width, dtype=np.uint8)[None, :]
        img = PilImage.fromarray(data, mode=mode)
    else:
        color: tuple[int, ...] = (120, 180, 240, 128) if mode == "RGBA" else (120, 180, 240)
        img = PilImage.new(mode, (width, height), color)
    buf = io.BytesIO()
    save_kwargs: dict[str, Any] = {}
    if exif_orientation is not None:
        exif = img.getexif()
        exif[0x0112] = exif_orientation
        save_kwargs["exif"] = exif.tobytes()
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


def test_req_srv_040_a2_3_4000x3000_png_downscales_to_webp_and_updates_svg_href_and_a2_1_combined() -> None:
    pdf_bytes = _pdf_with_4000x3000_png()
    key = bytes(range(32))
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        orig_resp = client.post("/v1/convert", files={"file": ("big4k.pdf", pdf_bytes)}, data={"outputs": "package"})
        assert orig_resp.status_code == 200, orig_resp.text
        orig_files = dict(api.open_package(orig_resp.content))
        orig_imgs = [n for n in orig_files if n.startswith("images/")]
        assert len(orig_imgs) == 1 and orig_imgs[0].endswith(".png")
        orig_ref = orig_imgs[0].removeprefix("images/").removesuffix(".png")
        with PilImage.open(io.BytesIO(orig_files[orig_imgs[0]])) as im:
            assert im.size == (4000, 3000)

        webp_resp = client.post(
            "/v1/convert",
            files={"file": ("big4k.pdf", pdf_bytes)},
            data={"outputs": "package", "image_format": "webp", "image_max_side": "2000", "include_index": "true"},
        )
        assert webp_resp.status_code == 200, webp_resp.text
        webp_files = dict(api.open_package(webp_resp.content))
        webp_imgs = [n for n in webp_files if n.startswith("images/")]
        assert webp_imgs == [f"images/{orig_ref}.webp"]
        with PilImage.open(io.BytesIO(webp_files[webp_imgs[0]])) as im:
            assert im.format == "WEBP"
            assert max(im.size) <= 2000
            assert im.size == (2000, 1500)
        assert len(webp_files[webp_imgs[0]]) < len(orig_files[orig_imgs[0]])

        svg_text = webp_files["pages/0001.svg"].decode("utf-8")
        assert f'href="../images/{orig_ref}.webp"' in svg_text
        assert f'href="../images/{orig_ref}.png"' not in svg_text

        complete = json.loads(webp_files["complete.json"])
        assert complete["files"][f"images/{orig_ref}.webp"] == hashlib.sha256(webp_files[webp_imgs[0]]).hexdigest()
        assert complete["page_images"]["1"] == [f"images/{orig_ref}.webp"]

        # 정본 안의 그림 ref(원본 바이트 SHA-256)는 바꾸지 않는다(C2-4).
        canonical_obj = json.loads(webp_files["canonical.json"])
        page_refs = [item["ref"] for item in canonical_obj["pages"][0]["items"] if item.get("type") == "image"]
        assert page_refs == [orig_ref]

        # A2-1 전체 조합: include_index=true + package_encoding=gzip + image_format=webp + key.
        combo_resp = client.post(
            "/v1/convert",
            files={"file": ("big4k.pdf", pdf_bytes)},
            data={
                "outputs": "package",
                "include_index": "true",
                "package_encoding": "gzip",
                "image_format": "webp",
                "image_max_side": "2000",
                "key": key.hex(),
            },
        )
        assert combo_resp.status_code == 200, combo_resp.text
        tar_bytes = combo_resp.content
        raw_tar = _tar_entries(tar_bytes)
        cipher = AESGCM(key)
        complete_plain = cipher.decrypt(raw_tar[-1][1][:NONCE_BYTES], raw_tar[-1][1][NONCE_BYTES:], b"complete.json")
        combo_complete = json.loads(complete_plain)
        for name, meta in combo_complete["entries"].items():
            sliced = tar_bytes[meta["offset"] : meta["offset"] + meta["size"]]
            decrypted = cipher.decrypt(sliced[:NONCE_BYTES], sliced[NONCE_BYTES:], name.encode("utf-8"))
            restored = gzip.decompress(decrypted) if meta["encoding"] == "gzip" else decrypted
            assert hashlib.sha256(restored).hexdigest() == combo_complete["files"][name]
        combo_opened = dict(api.open_package(tar_bytes, key=key))
        assert f"images/{orig_ref}.webp" in combo_opened


@pytest.mark.corpus
def test_req_srv_040_real_hwp_with_large_png_shrinks_and_matches_jobs_tar_bytes() -> None:
    assert LARGE_PNG_HWP.is_file(), f"HWP 표본 {LARGE_PNG_HWP}이 없다"
    raw_doc = LARGE_PNG_HWP.read_bytes()
    fields = {
        "outputs": "package",
        "image_format": "webp",
        "image_max_side": "2000",
        "image_quality": "85",
        "package_encoding": "gzip",
        "include_index": "true",
    }
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        orig_files = dict(
            api.open_package(
                client.post(
                    "/v1/convert", files={"file": (LARGE_PNG_HWP.name, raw_doc)}, data={"outputs": "package"}
                ).content
            )
        )
        large_refs = []
        for name, raw_img in orig_files.items():
            if name.startswith("images/") and name.endswith(".png"):
                with PilImage.open(io.BytesIO(raw_img)) as im:
                    if max(im.size) > 2000:
                        large_refs.append(name.removeprefix("images/").removesuffix(".png"))
        assert large_refs, "긴 변 2000px 초과 PNG가 표본에 없다"

        conv = client.post("/v1/convert", files={"file": (LARGE_PNG_HWP.name, raw_doc)}, data=fields)
        assert conv.status_code == 200, conv.text
        submitted = client.post("/v1/jobs", files={"file": (LARGE_PNG_HWP.name, raw_doc)}, data=fields)
        assert submitted.status_code == 202
        urls = submitted.json()
        assert _wait_job_done(client, urls["status_url"])["status"] == "succeeded"
        job_tar = client.get(urls["result_url"]).content
        assert conv.content == job_tar

        opened = dict(api.open_package(conv.content))
        complete = json.loads(opened["complete.json"])
        for ref in large_refs:
            webp_name = f"images/{ref}.webp"
            assert webp_name in opened
            with PilImage.open(io.BytesIO(opened[webp_name])) as im:
                assert im.format == "WEBP"
                assert max(im.size) <= 2000
            assert len(opened[webp_name]) < len(orig_files[f"images/{ref}.png"])
            assert any(webp_name in imgs for imgs in complete["page_images"].values())


def test_req_srv_040_webp_edge_cases_exif_alpha_60m_fallback_corrupt_and_passthrough(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _image_name("abc", "image/webp") == "images/abc.webp"

    # 1) 6,000만 화소 초과 PNG(10,000×6,001 = 60,010,000): 디코딩(exif_transpose) 전에 원본 유지.
    huge_img = PilImage.new("1", (10_000, 6_001), 0)
    huge_buf = io.BytesIO()
    huge_img.save(huge_buf, format="PNG")
    huge_png = huge_buf.getvalue()
    from PIL import ImageOps

    from docengine.server import outputs as server_outputs

    transcode_fn = getattr(server_outputs, "transcode_image_to_webp", None)
    assert callable(transcode_fn), "server.outputs.transcode_image_to_webp가 없다"
    transposed_sizes: list[tuple[int, int]] = []
    real_transpose = ImageOps.exif_transpose

    def spy_transpose(im: PilImage.Image) -> PilImage.Image:
        transposed_sizes.append(im.size)
        return real_transpose(im)

    monkeypatch.setattr(ImageOps, "exif_transpose", spy_transpose)
    assert transcode_fn(huge_png, "image/png", max_side=2000, quality=85) == (huge_png, "image/png")
    assert transposed_sizes == []
    monkeypatch.setattr(ImageOps, "exif_transpose", real_transpose)

    # 2) EXIF 회전(Orientation=6, 90도 시계방향): 600×300 -> 회전 후 300×600 -> max_side=300이면 150×300.
    exif_jpg = _make_image_bytes(600, 300, "JPEG", mode="RGB", exif_orientation=6, noisy=True)

    # 3) 알파 채널 있는 PNG(RGBA 유지) + 불투명 BMP·TIFF(RGB 변환).
    rgba_png = _make_image_bytes(400, 300, "PNG", mode="RGBA", noisy=True)
    bmp_bytes = _make_image_bytes(400, 300, "BMP", mode="RGB", noisy=True)
    tiff_bytes = _make_image_bytes(400, 300, "TIFF", mode="RGB", noisy=True)

    # 4) 결과가 원본 이상인 1비트 체크무늬 PNG(PNG 105B vs WebP ~8.7KB) -> 원본 유지.
    checker = PilImage.new("1", (200, 200), 0)
    checker_px = checker.load()
    assert checker_px is not None
    for y in range(200):
        for x in range(200):
            checker_px[x, y] = (x + y) & 1
    checker_buf = io.BytesIO()
    checker.save(checker_buf, format="PNG", optimize=True)
    tiny_png = checker_buf.getvalue()

    # 5) 풀지 못하는 손상 PNG -> 원본 유지.
    corrupt_png = b"\x89PNG\r\n\x1a\ncorrupt-payload-bytes"

    # 6) 대상 밖 형식(GIF·SVG·WebP) -> 바이트 그대로 유지(WebP는 확장자 .webp).
    gif_buf = io.BytesIO()
    PilImage.new("RGB", (300, 300), (10, 20, 30)).save(gif_buf, format="GIF")
    gif_bytes = gif_buf.getvalue()
    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
    webp_buf = io.BytesIO()
    PilImage.new("RGB", (500, 500), (20, 40, 60)).save(webp_buf, format="WEBP", quality=90)
    orig_webp = webp_buf.getvalue()

    samples = [
        ("huge", huge_png, "image/png"),
        ("exif", exif_jpg, "image/jpeg"),
        ("rgba", rgba_png, "image/png"),
        ("bmp", bmp_bytes, "image/bmp"),
        ("tiff", tiff_bytes, "image/tiff"),
        ("tiny", tiny_png, "image/png"),
        ("corrupt", corrupt_png, "image/png"),
        ("gif", gif_bytes, "image/gif"),
        ("svg", svg_bytes, "image/svg+xml"),
        ("webp", orig_webp, "image/webp"),
    ]
    refs: dict[str, str] = {}
    images_map: dict[str, tuple[bytes, str]] = {}
    draw_items = []
    for idx, (label, data, mt) in enumerate(samples):
        ref = hashlib.sha256(data).hexdigest()
        refs[label] = ref
        images_map[ref] = (data, mt)
        draw_items.append(Image(f"s0/p{idx}", (0.0, float(idx * 10), 10.0, float(idx * 10 + 10)), ref, mt))
    page = dataclasses.replace(blank_page(1), items=tuple(draw_items))

    class _EdgeRun:
        def __init__(self) -> None:
            self.pages = (page,)
            self.images = images_map

        def __iter__(self) -> Any:
            return iter(self.pages)

        def result(self) -> Any:
            return canonical_of("edge", FormatCode.PDF, self.pages)

        def kill(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(docengine.server, "run", lambda *_a, **_kw: _EdgeRun())
    app = create_app(ServerConfig(max_active=1, retention_seconds=60.0, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp_webp = client.post(
            "/v1/convert",
            files={"file": ("edge.pdf", PDF_BYTES)},
            data={
                "outputs": "package",
                "image_format": "webp",
                "image_max_side": "300",
                "image_quality": "80",
                "include_index": "true",
            },
        )
        assert resp_webp.status_code == 200, resp_webp.text
        files = dict(api.open_package(resp_webp.content))
        svg_text = files["pages/0001.svg"].decode("utf-8")

        # 6000만 화소 초과: 원본 PNG 유지.
        assert files[f"images/{refs['huge']}.png"] == huge_png
        assert f'href="../images/{refs["huge"]}.png"' in svg_text

        # EXIF 회전 선반영 후 300 축소 -> 150×300 WebP.
        exif_out = files[f"images/{refs['exif']}.webp"]
        with PilImage.open(io.BytesIO(exif_out)) as im:
            assert im.format == "WEBP"
            assert im.size == (150, 300)
            assert im.mode == "RGB"

        # RGBA PNG -> RGBA WebP.
        with PilImage.open(io.BytesIO(files[f"images/{refs['rgba']}.webp"])) as im:
            assert im.format == "WEBP"
            assert im.mode == "RGBA"
            assert im.size == (300, 225)

        # BMP·TIFF -> RGB WebP.
        for label in ("bmp", "tiff"):
            with PilImage.open(io.BytesIO(files[f"images/{refs[label]}.webp"])) as im:
                assert im.format == "WEBP"
                assert im.mode == "RGB"
                assert im.size == (300, 225)

        # 결과가 원본 이상(tiny), 손상(corrupt), 비대상(gif·svg·webp) -> 원본 바이트 유지.
        assert files[f"images/{refs['tiny']}.png"] == tiny_png
        assert files[f"images/{refs['corrupt']}.png"] == corrupt_png
        assert files[f"images/{refs['gif']}.gif"] == gif_bytes
        assert files[f"images/{refs['svg']}.svg"] == svg_bytes
        assert files[f"images/{refs['webp']}.webp"] == orig_webp

        # 같은 보관 결과에 image_format=original 요청 시 원본 PNG를 그대로 받는다(결과 공유 키 미분리, 원본 images 미변조).
        resp_orig = client.post(
            "/v1/convert",
            files={"file": ("edge.pdf", PDF_BYTES)},
            data={"outputs": "package"},
        )
        assert resp_orig.status_code == 200
        assert app.state.retained.size() == 1
        orig_files = dict(api.open_package(resp_orig.content))
        assert orig_files[f"images/{refs['rgba']}.png"] == rgba_png
        assert orig_files[f"images/{refs['webp']}.webp"] == orig_webp


def test_req_srv_040_missing_pillow_returns_501_before_starting_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []

    def fail_if_started(*_args: Any, **_kwargs: Any) -> Any:
        started.append("called")
        raise AssertionError("Pillow가 없을 때 변환을 시작하면 안 된다")

    monkeypatch.setattr(docengine.server, "run", fail_if_started)

    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("No module named 'PIL'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app)
    for endpoint in ("/v1/convert", "/v1/jobs"):
        resp = client.post(
            endpoint,
            files={"file": ("a.pdf", PDF_BYTES)},
            data={"outputs": "package", "image_format": "webp"},
        )
        assert resp.status_code == 501, (endpoint, resp.status_code, resp.text)
        assert resp.json()["error"] == "MISSING_COMPONENT"
    assert started == []


def test_req_srv_040_webp_conversion_does_not_run_on_event_loop_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    from docengine.server import outputs as server_outputs

    big_png = _make_image_bytes(600, 400, "PNG", mode="RGB", noisy=True)
    ref = hashlib.sha256(big_png).hexdigest()
    page = dataclasses.replace(blank_page(1), items=(Image("s0/p0", (0.0, 0.0, 100.0, 100.0), ref, "image/png"),))

    class _OneImgRun:
        def __init__(self) -> None:
            self.pages = (page,)
            self.images = {ref: (big_png, "image/png")}

        def __iter__(self) -> Any:
            return iter(self.pages)

        def result(self) -> Any:
            return canonical_of("loopcheck", FormatCode.PDF, self.pages)

        def kill(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(docengine.server, "run", lambda *_a, **_kw: _OneImgRun())

    transcode_fn = getattr(server_outputs, "transcode_image_to_webp", None)
    assert callable(transcode_fn), "server.outputs.transcode_image_to_webp가 없다"
    in_running_loop: list[bool] = []
    threads_seen: list[int] = []

    def spy_transcode(*args: Any, **kwargs: Any) -> Any:
        threads_seen.append(threading.get_ident())
        try:
            asyncio.get_running_loop()
            in_running_loop.append(True)
        except RuntimeError:
            in_running_loop.append(False)
        return transcode_fn(*args, **kwargs)

    monkeypatch.setattr(server_outputs, "transcode_image_to_webp", spy_transcode)
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": ("a.pdf", PDF_BYTES)},
            data={"outputs": "package", "image_format": "webp", "image_max_side": "300"},
        )
        assert resp.status_code == 200
    assert threads_seen, "transcode_image_to_webp가 호출되지 않았다"
    assert in_running_loop == [False]


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("image_format", "avif"),
        ("image_format", "WEBP"),
        ("image_format", ""),
        ("image_max_side", "255"),
        ("image_max_side", "8193"),
        ("image_max_side", "abc"),
        ("image_max_side", "2000.5"),
        ("image_max_side", "+300"),
        ("image_max_side", "\u0662\u0660\u0660\u0660"),
        ("image_max_side", "\uff12\uff10\uff10\uff10"),
        ("image_quality", "0"),
        ("image_quality", "101"),
        ("image_quality", "-5"),
        ("image_quality", "+85"),
        ("image_quality", "\u0668\u0665"),
        ("image_quality", "\uff18\uff15"),
        ("image_quality", "high"),
    ],
)
def test_req_srv_040_invalid_image_options_return_400_bad_request(endpoint: str, field: str, value: str) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "package", field: value},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert field in body["message"]


def test_req_srv_040_webp_concurrency_is_bounded_and_excess_requests_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import ImageOps

    from docengine.server import outputs as server_outputs

    monkeypatch.delenv("DOCENGINE_OCR_MODEL_DIR", raising=False)
    small_pdf = _pdf_with_rgb_image(400, 300)

    lock = threading.Lock()
    active = 0
    peak = 0
    total_calls = 0
    job_entered = threading.Event()
    exceeded = threading.Event()
    real_transpose = ImageOps.exif_transpose

    def spy_transpose(im: PilImage.Image) -> PilImage.Image:
        nonlocal active, peak, total_calls
        with lock:
            active += 1
            total_calls += 1
            peak = max(peak, active)
            job_entered.set()
            if active > 2:
                exceeded.set()
        try:
            exceeded.wait(timeout=0.25)
            return real_transpose(im)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(ImageOps, "exif_transpose", spy_transpose)

    def _post_convert(base: str, filename: str, payload: bytes, fields: dict[str, str]) -> bytes:
        body, content_type = _multipart(fields, {"file": (filename, payload)})
        req = urllib.request.Request(f"{base}/v1/convert", data=body, headers={"Content-Type": content_type})
        with urllib.request.urlopen(req, timeout=WAIT_SECONDS * 3) as resp:
            assert resp.status == 200
            return resp.read()

    def _run_job(base: str, filename: str, payload: bytes, fields: dict[str, str]) -> bytes:
        body, content_type = _multipart(fields, {"file": (filename, payload)})
        req = urllib.request.Request(f"{base}/v1/jobs", data=body, headers={"Content-Type": content_type})
        with urllib.request.urlopen(req, timeout=WAIT_SECONDS * 3) as resp:
            assert resp.status == 202
            urls = json.loads(resp.read())
        deadline = time.monotonic() + WAIT_SECONDS * 3
        while time.monotonic() < deadline:
            with urllib.request.urlopen(f"{base}{urls['status_url']}", timeout=WAIT_SECONDS) as sresp:
                snap = json.loads(sresp.read())
            if snap["status"] in ("succeeded", "failed", "cancelled"):
                assert snap["status"] == "succeeded", snap
                break
            time.sleep(0.05)
        else:
            raise AssertionError("비동기 작업이 제한 시간 안에 끝나지 않았다")
        with urllib.request.urlopen(f"{base}{urls['result_url']}", timeout=WAIT_SECONDS) as rresp:
            assert rresp.status == 200
            return rresp.read()

    webp_fields = {"outputs": "package", "image_format": "webp", "image_max_side": "256", "image_quality": "80"}
    config = ServerConfig(
        max_active=2,
        max_active_jobs=2,
        retention_seconds=60.0,
        ready_interval_seconds=3600.0,
    )
    with LiveServer(config) as server:
        # 보관 경로 준비: 먼저 original로 1회 변환해 retained에 적재한다(WebP 변환 미호출).
        warm = _post_convert(server.base, "retained.pdf", small_pdf, {"outputs": "package"})
        assert any(name.endswith(".png") for name, _ in api.open_package(warm))
        assert total_calls == 0

        # /v1/jobs 2건 + 보관 경로 /v1/convert 3건이 동시에 WebP 변환을 요청해 상한(2) 초과 경합을 만든다.
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            job_futures = [
                pool.submit(_run_job, server.base, f"job{i}.pdf", small_pdf + f"\n%j{i}".encode(), webp_fields)
                for i in range(2)
            ]
            assert job_entered.wait(timeout=WAIT_SECONDS * 2), "비동기 작업이 WebP 변환에 진입하지 않았다"
            conv_futures = [
                pool.submit(_post_convert, server.base, "retained.pdf", small_pdf, webp_fields) for _ in range(3)
            ]
            results = [fut.result(timeout=WAIT_SECONDS * 3) for fut in (*job_futures, *conv_futures)]

    assert total_calls == 5
    for tar_bytes in results:
        opened = dict(api.open_package(tar_bytes))
        assert any(name.startswith("images/") and name.endswith(".webp") for name in opened)
    assert peak <= 2, f"동시 WebP 변환 수가 상한(2)을 넘었다: peak={peak}"
    assert peak == 2, f"동시 WebP 변환 경합이 실제로 상한(2)에 닿지 않았다: peak={peak}"
    assert getattr(server_outputs, "WEBP_MAX_CONCURRENT", None) == 2


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize("outputs_val", ["chunks", "markdown", "canonical"])
def test_req_srv_040_image_options_and_pillow_check_ignored_without_package(
    monkeypatch: pytest.MonkeyPatch, endpoint: str, outputs_val: str
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("No module named 'PIL'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        # Pillow가 없어도 outputs에 package가 없으면 image_format=webp에서 501을 내지 않는다.
        webp_resp = client.post(
            endpoint,
            files={"file": ("note.txt", b"hello\n")},
            data={
                "outputs": outputs_val,
                "image_format": "webp",
                "image_max_side": "1",
                "image_quality": "999",
            },
        )
        assert webp_resp.status_code == (200 if endpoint == "/v1/convert" else 202), webp_resp.text

        # 범위 밖·형식 오류 image_* 값도 outputs에 package가 없으면 무시한다.
        bad_resp = client.post(
            endpoint,
            files={"file": ("note.txt", b"hello\n")},
            data={
                "outputs": outputs_val,
                "image_format": "avif",
                "image_max_side": "not-an-int",
                "image_quality": "-5",
            },
        )
        assert bad_resp.status_code == (200 if endpoint == "/v1/convert" else 202), bad_resp.text


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize(
    ("field", "huge_value"),
    [
        ("image_max_side", "0" * 5000 + "300"),
        ("image_max_side", "1" * 5000),
        ("image_quality", "0" * 5000 + "85"),
        ("image_quality", "9" * 5000),
    ],
)
def test_req_srv_040_image_int_options_reject_huge_digit_strings_with_400(
    endpoint: str, field: str, huge_value: str
) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "package", field: huge_value},
    )
    assert resp.status_code == 400, (endpoint, field, len(huge_value), resp.status_code, resp.text)
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert field in body["message"]


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
def test_req_srv_040_image_int_options_accept_ascii_leading_zero(endpoint: str) -> None:
    pdf_bytes = _pdf_with_rgb_image(600, 400)
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))

    def fetch_tar(client: TestClient, fields: dict[str, str]) -> bytes:
        resp = client.post(endpoint, files={"file": ("leadzero.pdf", pdf_bytes)}, data=fields)
        if endpoint == "/v1/convert":
            assert resp.status_code == 200, resp.text
            return resp.content
        assert resp.status_code == 202, resp.text
        urls = resp.json()
        assert _wait_job_done(client, urls["status_url"])["status"] == "succeeded"
        result_resp = client.get(urls["result_url"])
        assert result_resp.status_code == 200
        return result_resp.content

    with TestClient(app) as client:
        padded_tar = fetch_tar(
            client,
            {"outputs": "package", "image_format": "webp", "image_max_side": "0300", "image_quality": "075"},
        )
        plain_tar = fetch_tar(
            client,
            {"outputs": "package", "image_format": "webp", "image_max_side": "300", "image_quality": "75"},
        )

    padded_files = dict(api.open_package(padded_tar))
    plain_files = dict(api.open_package(plain_tar))
    padded_imgs = [name for name in padded_files if name.startswith("images/") and name.endswith(".webp")]
    plain_imgs = [name for name in plain_files if name.startswith("images/") and name.endswith(".webp")]
    assert padded_imgs == plain_imgs and len(padded_imgs) == 1
    webp_name = padded_imgs[0]
    with PilImage.open(io.BytesIO(padded_files[webp_name])) as im:
        assert im.format == "WEBP"
        assert im.size == (300, 200)
    assert padded_files[webp_name] == plain_files[webp_name]
    assert padded_files["pages/0001.svg"] == plain_files["pages/0001.svg"]


def _active_metric(base: str) -> float:
    with urllib.request.urlopen(f"{base}/metrics", timeout=WAIT_SECONDS) as resp:
        text = resp.read().decode("utf-8")
    for line in text.splitlines():
        if line.startswith("docengine_active "):
            return float(line.split()[1])
    raise AssertionError("docengine_active 지표를 찾지 못했다")


def test_req_srv_040_webp_wait_aborts_on_timeout_disconnect_and_job_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import ImageOps

    from docengine.server import outputs as server_outputs

    monkeypatch.delenv("DOCENGINE_OCR_MODEL_DIR", raising=False)
    small_pdf = _pdf_with_rgb_image(400, 300)
    webp_fields = {"outputs": "package", "image_format": "webp", "image_max_side": "256"}

    calls: list[float] = []
    calls_lock = threading.Lock()
    t0 = time.monotonic()
    real_transpose = ImageOps.exif_transpose

    def spy_transpose(im: PilImage.Image) -> PilImage.Image:
        with calls_lock:
            calls.append(round(time.monotonic() - t0, 3))
        return real_transpose(im)

    monkeypatch.setattr(ImageOps, "exif_transpose", spy_transpose)

    timeout_s = 3.0
    hold_s = 6.5
    config = ServerConfig(
        max_active=4,
        max_active_jobs=2,
        timeout_seconds=timeout_s,
        ready_interval_seconds=3600.0,
    )
    results: dict[str, dict[str, Any]] = {}
    held = 0
    try:
        for _ in range(server_outputs.WEBP_MAX_CONCURRENT):
            assert server_outputs._WEBP_SEMAPHORE.acquire(timeout=2.0)
            held += 1

        with LiveServer(config) as server:
            port = int(server.base.rsplit(":", 1)[1])

            def convert_timeout() -> None:
                body, ct = _multipart(webp_fields, {"file": ("to.pdf", small_pdf + b"\n%to")})
                started = time.monotonic()
                req = urllib.request.Request(f"{server.base}/v1/convert", data=body, headers={"Content-Type": ct})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                elapsed = time.monotonic() - started
                entries = _tar_entries(raw)
                err_payload = next((json.loads(b) for n, b in entries if n == "error.json"), None)
                results["convert_timeout"] = {
                    "elapsed": elapsed,
                    "names": [n for n, _ in entries],
                    "error": err_payload,
                }

            def convert_disconnect() -> None:
                body, ct = _multipart(webp_fields, {"file": ("disc.pdf", small_pdf + b"\n%disc")})
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                conn.request("POST", "/v1/convert", body=body, headers={"Content-Type": ct})
                resp = conn.getresponse()
                first = resp.read1(512)
                time.sleep(0.15)
                assert conn.sock is not None
                conn.sock.shutdown(socket.SHUT_RDWR)
                conn.close()
                results["convert_disconnect"] = {"status": resp.status, "first_bytes": len(first)}

            def job_cancel() -> None:
                body, ct = _multipart(webp_fields, {"file": ("cancel.pdf", small_pdf + b"\n%cancel")})
                req = urllib.request.Request(f"{server.base}/v1/jobs", data=body, headers={"Content-Type": ct})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    urls = json.loads(resp.read())
                deadline = time.monotonic() + hold_s
                while time.monotonic() < deadline:
                    with urllib.request.urlopen(f"{server.base}{urls['status_url']}", timeout=10) as sresp:
                        snap = json.loads(sresp.read())
                    if snap["status"] == "running":
                        break
                    time.sleep(0.05)
                time.sleep(0.2)
                del_req = urllib.request.Request(f"{server.base}{urls['status_url']}", method="DELETE")
                with urllib.request.urlopen(del_req, timeout=10) as dresp:
                    results["job_cancel"] = {
                        "delete_status": dresp.status,
                        "snapshot": json.loads(dresp.read()),
                    }

            def job_timeout() -> None:
                body, ct = _multipart(webp_fields, {"file": ("jto.pdf", small_pdf + b"\n%jto")})
                started = time.monotonic()
                req = urllib.request.Request(f"{server.base}/v1/jobs", data=body, headers={"Content-Type": ct})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    urls = json.loads(resp.read())
                deadline = time.monotonic() + hold_s + 10.0
                final_snap: dict[str, Any] = {}
                while time.monotonic() < deadline:
                    with urllib.request.urlopen(f"{server.base}{urls['status_url']}", timeout=10) as sresp:
                        final_snap = json.loads(sresp.read())
                    if final_snap["status"] in ("succeeded", "failed", "cancelled"):
                        break
                    time.sleep(0.1)
                results["job_timeout"] = {
                    "elapsed": time.monotonic() - started,
                    "snapshot": final_snap,
                }

            threads = [
                threading.Thread(target=fn) for fn in (convert_timeout, convert_disconnect, job_cancel, job_timeout)
            ]
            for thread in threads:
                thread.start()

            hold_deadline = time.monotonic() + hold_s
            finished_before_release = False
            while time.monotonic() < hold_deadline:
                if all(not thread.is_alive() for thread in threads) and _active_metric(server.base) == 0.0:
                    finished_before_release = True
                    break
                time.sleep(0.1)

            while held > 0:
                server_outputs._WEBP_SEMAPHORE.release()
                held -= 1

            for thread in threads:
                thread.join(timeout=30)
            time.sleep(0.4)
    finally:
        while held > 0:
            server_outputs._WEBP_SEMAPHORE.release()
            held -= 1

    got_back = [server_outputs._WEBP_SEMAPHORE.acquire(timeout=2.0) for _ in range(server_outputs.WEBP_MAX_CONCURRENT)]
    for acquired in got_back:
        if acquired:
            server_outputs._WEBP_SEMAPHORE.release()

    assert got_back == [True, True]
    assert finished_before_release, f"멈춘 요청이 세마포어 해제 전에 빠져나오지 않았다: results={results}"
    assert results["convert_timeout"]["names"] == ["head.json", "error.json"]
    assert results["convert_timeout"]["error"]["error"] == "TIMEOUT"
    assert results["convert_timeout"]["elapsed"] < timeout_s + 2.0
    assert results["job_timeout"]["snapshot"]["status"] == "failed"
    assert results["job_timeout"]["snapshot"]["error"]["error"] == "TIMEOUT"
    assert results["job_timeout"]["elapsed"] < timeout_s + 2.5
    assert results["job_cancel"]["delete_status"] == 200
    assert results["job_cancel"]["snapshot"]["status"] == "cancelled"
    assert calls == [], f"이미 멈춘 요청이 세마포어 해제 뒤 그림을 변환했다: calls={calls}"


def test_req_srv_040_webp_wait_alive_request_succeeds_within_timeout_while_stopped_requests_drop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import ImageOps

    from docengine.server import outputs as server_outputs

    monkeypatch.delenv("DOCENGINE_OCR_MODEL_DIR", raising=False)
    small_pdf = _pdf_with_rgb_image(400, 300)
    webp_fields = {"outputs": "package", "image_format": "webp", "image_max_side": "256"}

    calls: list[float] = []
    calls_lock = threading.Lock()
    t0 = time.monotonic()
    real_transpose = ImageOps.exif_transpose

    def spy_transpose(im: PilImage.Image) -> PilImage.Image:
        with calls_lock:
            calls.append(round(time.monotonic() - t0, 3))
        return real_transpose(im)

    monkeypatch.setattr(ImageOps, "exif_transpose", spy_transpose)

    timeout_s = 3.0
    config = ServerConfig(
        max_active=3,
        max_active_jobs=1,
        timeout_seconds=timeout_s,
        ready_interval_seconds=3600.0,
    )
    alive_result: dict[str, Any] = {}
    held = 0
    try:
        for _ in range(server_outputs.WEBP_MAX_CONCURRENT):
            assert server_outputs._WEBP_SEMAPHORE.acquire(timeout=2.0)
            held += 1

        with LiveServer(config) as server:
            port = int(server.base.rsplit(":", 1)[1])

            def convert_disconnect() -> None:
                body, ct = _multipart(webp_fields, {"file": ("disc2.pdf", small_pdf + b"\n%disc2")})
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                conn.request("POST", "/v1/convert", body=body, headers={"Content-Type": ct})
                resp = conn.getresponse()
                resp.read1(512)
                time.sleep(0.15)
                assert conn.sock is not None
                conn.sock.shutdown(socket.SHUT_RDWR)
                conn.close()

            def job_cancel() -> None:
                body, ct = _multipart(webp_fields, {"file": ("cancel2.pdf", small_pdf + b"\n%cancel2")})
                req = urllib.request.Request(f"{server.base}/v1/jobs", data=body, headers={"Content-Type": ct})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    urls = json.loads(resp.read())
                deadline = time.monotonic() + timeout_s
                while time.monotonic() < deadline:
                    with urllib.request.urlopen(f"{server.base}{urls['status_url']}", timeout=10) as sresp:
                        snap = json.loads(sresp.read())
                    if snap["status"] == "running":
                        break
                    time.sleep(0.05)
                time.sleep(0.15)
                del_req = urllib.request.Request(f"{server.base}{urls['status_url']}", method="DELETE")
                with urllib.request.urlopen(del_req, timeout=10) as dresp:
                    assert dresp.status == 200

            def alive_convert() -> None:
                body, ct = _multipart(webp_fields, {"file": ("alive.pdf", small_pdf + b"\n%alive")})
                started = time.monotonic()
                req = urllib.request.Request(f"{server.base}/v1/convert", data=body, headers={"Content-Type": ct})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                    alive_result["status"] = resp.status
                alive_result["elapsed"] = time.monotonic() - started
                alive_result["raw"] = raw

            t_disc = threading.Thread(target=convert_disconnect)
            t_cancel = threading.Thread(target=job_cancel)
            t_alive = threading.Thread(target=alive_convert)
            for thread in (t_disc, t_cancel, t_alive):
                thread.start()
            t_disc.join(timeout=10)
            t_cancel.join(timeout=10)
            # 멈춘 두 요청이 세마포어 대기를 빠져나갈 짧은 시간을 둔 뒤 자리를 푼다.
            time.sleep(0.25)

            while held > 0:
                server_outputs._WEBP_SEMAPHORE.release()
                held -= 1

            t_alive.join(timeout=15)
            time.sleep(0.3)
    finally:
        while held > 0:
            server_outputs._WEBP_SEMAPHORE.release()
            held -= 1

    got_back = [server_outputs._WEBP_SEMAPHORE.acquire(timeout=2.0) for _ in range(server_outputs.WEBP_MAX_CONCURRENT)]
    for acquired in got_back:
        if acquired:
            server_outputs._WEBP_SEMAPHORE.release()

    assert got_back == [True, True]
    assert alive_result["status"] == 200
    assert alive_result["elapsed"] < timeout_s
    opened = dict(api.open_package(alive_result["raw"]))
    webp_imgs = [name for name in opened if name.startswith("images/") and name.endswith(".webp")]
    assert len(webp_imgs) == 1
    with PilImage.open(io.BytesIO(opened[webp_imgs[0]])) as im:
        assert max(im.size) <= 256
    assert len(calls) == 1, f"살아 있는 요청 하나만 변환해야 한다: calls={calls}"


def test_req_srv_040_webp_checks_stop_before_each_image_on_same_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import ImageOps

    from docengine.server import outputs as server_outputs

    img1 = _make_image_bytes(400, 300, "PNG", mode="RGB", noisy=True)
    img2 = _make_image_bytes(420, 300, "PNG", mode="RGB", noisy=True)
    ref1 = hashlib.sha256(img1).hexdigest()
    ref2 = hashlib.sha256(img2).hexdigest()
    page = dataclasses.replace(
        blank_page(1),
        items=(
            Image("s0/p0", (0.0, 0.0, 100.0, 100.0), ref1, "image/png"),
            Image("s0/p1", (0.0, 110.0, 100.0, 210.0), ref2, "image/png"),
        ),
    )

    class _TwoImgRun:
        def __init__(self) -> None:
            self.pages = (page,)
            self.images = {ref1: (img1, "image/png"), ref2: (img2, "image/png")}

        def __iter__(self) -> Any:
            return iter(self.pages)

        def result(self) -> Any:
            return canonical_of("twoimg", FormatCode.PDF, self.pages)

        def kill(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(docengine.server, "run", lambda *_a, **_kw: _TwoImgRun())

    calls: list[int] = []
    real_transpose = ImageOps.exif_transpose

    def slow_first_transpose(im: PilImage.Image) -> PilImage.Image:
        calls.append(len(calls) + 1)
        if len(calls) == 1:
            time.sleep(0.55)
        return real_transpose(im)

    monkeypatch.setattr(ImageOps, "exif_transpose", slow_first_transpose)

    app = create_app(ServerConfig(max_active=1, timeout_seconds=0.4, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": ("two.pdf", PDF_BYTES)},
            data={"outputs": "package", "image_format": "webp", "image_max_side": "256"},
        )
        assert resp.status_code == 200
        entries = _tar_entries(resp.content)
        names = [name for name, _ in entries]
        err = next((json.loads(body) for name, body in entries if name == "error.json"), None)

    got_back = [server_outputs._WEBP_SEMAPHORE.acquire(timeout=2.0) for _ in range(server_outputs.WEBP_MAX_CONCURRENT)]
    for acquired in got_back:
        if acquired:
            server_outputs._WEBP_SEMAPHORE.release()

    assert got_back == [True, True]
    assert names == ["head.json", "error.json"]
    assert err is not None and err["error"] == "TIMEOUT"
    assert len(calls) == 1, f"첫 그림 처리 중 시간 초과가 났는데 둘째 그림까지 변환했다: calls={calls}"
