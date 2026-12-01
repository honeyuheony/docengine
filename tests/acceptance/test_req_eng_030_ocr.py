"""REQ-ENG-030: OCR CPU 구현. 모델 파일이 있는 기계에서만 실제 모델을 돌린다. 재현율 판정은 말뭉치 측정이 맡는다."""

import hashlib
import io
import os
from pathlib import Path

import pytest
from external_inputs import REPO

numpy = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw, ImageFont

from docengine import api
from docengine.engines.image.models import DETECTION_MODEL, MODEL_DIR_ENV, RECOGNITION_MODEL
from docengine.engines.image.ocr import OnnxPageOcr, _mask_components
from docengine.errors import ErrorCode, ParseError
from docengine.model import to_json

#: 저장소 data 아래 모델 폴더. 다른 위치는 DOCENGINE_OCR_MODEL_DIR로 준다.
MODEL_FOLDER = Path(os.environ.get(MODEL_DIR_ENV) or REPO / "data" / "models" / "ocr")
needs_models = pytest.mark.skipif(not (MODEL_FOLDER / DETECTION_MODEL.name).is_file(), reason="OCR 모델 파일이 없다")


def text_page() -> Image.Image:
    page = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=48)
    draw.text((40, 40), "HELLO WORLD", fill="black", font=font)
    draw.text((40, 180), "OCR 2026", fill="black", font=font)
    return page


def page_png() -> bytes:
    buffer = io.BytesIO()
    text_page().save(buffer, format="PNG")
    return buffer.getvalue()


def test_req_eng_030_mask_components_join_touching_runs_and_split_apart_ones() -> None:
    mask = numpy.array(
        [
            [1, 1, 0, 0, 1],
            [0, 1, 1, 0, 1],
            [0, 0, 0, 0, 0],
            [1, 0, 0, 1, 1],
        ],
        dtype=bool,
    )
    parts = _mask_components(mask, mask.astype(numpy.float32) * 0.5)
    boxes = sorted((p.x0, p.y0, p.x1, p.y1, p.pixels) for p in parts)
    assert boxes == [(0, 0, 3, 2, 4), (0, 3, 1, 4, 1), (3, 3, 5, 4, 2), (4, 0, 5, 2, 2)]
    assert sum(p.score_sum for p in parts) == pytest.approx(4.5)


def test_req_eng_030_model_with_other_hash_is_missing_component(tmp_path: Path) -> None:
    (tmp_path / DETECTION_MODEL.name).write_bytes(b"not a model")
    with pytest.raises(ParseError) as info:
        OnnxPageOcr(tmp_path)
    assert info.value.code is ErrorCode.MISSING_COMPONENT
    assert hashlib.sha256(b"not a model").hexdigest() != DETECTION_MODEL.sha256


def test_req_eng_030_absent_model_folder_is_missing_component(tmp_path: Path) -> None:
    with pytest.raises(ParseError) as info:
        OnnxPageOcr(tmp_path / "없는 폴더")
    assert info.value.code is ErrorCode.MISSING_COMPONENT


def test_req_eng_030_model_files_have_pinned_sha256() -> None:
    assert len(DETECTION_MODEL.sha256) == len(RECOGNITION_MODEL.sha256) == 64


@needs_models
def test_req_eng_030_reads_printed_lines_with_positions_inside_their_box() -> None:
    lines = OnnxPageOcr(MODEL_FOLDER).read_lines(text_page())
    assert any("HELLO" in line.text for line in lines)
    for line in lines:
        assert len(line.x) == len(line.text)
        assert list(line.x) == sorted(line.x)
        assert line.box[0] <= line.x[0] and line.x[-1] <= line.box[2]
        assert 0.0 <= line.confidence <= 1.0


@needs_models
def test_req_eng_030_same_input_gives_same_bytes_apart_from_timings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
    data = page_png()
    first, second = api.parse(data, "a.png"), api.parse(data, "a.png")
    assert "HELLO" in "".join(element.text or "" for element in first.document.body)
    assert to_json(first).split('"timings"')[0] == to_json(second).split('"timings"')[0]
    assert first.document == second.document and first.pages == second.pages
