"""REQ-ENG-030: OCR CPU 구현. 모델 파일이 있는 기계에서만 실제 모델을 돌린다. 재현율 판정은 말뭉치 측정이 맡는다."""

import hashlib
import io
import os
import re
import shutil
from pathlib import Path

import pytest
from external_inputs import REPO

numpy = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw, ImageFont

from docengine import api
from docengine.engines.image.models import (
    DETECTION_MODEL,
    MODEL_DIR_ENV,
    OCR_MODELS,
    RECOGNITION_DICTIONARY,
    RECOGNITION_MODEL,
)
from docengine.engines.image.ocr import OnnxPageOcr, _mask_components, _recognition_characters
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
    assert [len(model.sha256) for model in OCR_MODELS] == [64, 64, 64]


def test_req_eng_030_model_urls_pin_a_commit_revision_not_main() -> None:
    for model in OCR_MODELS:
        assert re.fullmatch(
            r"https://huggingface\.co/PaddlePaddle/[^/]+/resolve/[0-9a-f]{40}/inference\.(onnx|yml)", model.url
        )
    assert len({model.name for model in OCR_MODELS}) == len(OCR_MODELS)


def test_req_eng_030_dictionary_keeps_quoted_and_special_characters_in_order(tmp_path: Path) -> None:
    source = tmp_path / "dict.yml"
    source.write_text(
        "Global:\n  model_name: x\nPostProcess:\n  name: CTCLabelDecode\n  character_dict:\n"
        "  - 가\n  - '0'\n  - ':'\n  - '#'\n  - '-'\n  - \"'\"\n  - ᄀ\n",
        encoding="utf-8",
    )
    assert _recognition_characters(source) == ["가", "0", ":", "#", "-", "'", "ᄀ"]


@pytest.mark.parametrize(
    "text",
    [
        "Global:\n  model_name: x\n",
        "PostProcess:\n  character_dict: abc\n",
        "PostProcess:\n  character_dict:\n  - 1\n",
        "[: 깨진",
    ],
)
def test_req_eng_030_dictionary_without_character_list_is_missing_component(tmp_path: Path, text: str) -> None:
    source = tmp_path / "dict.yml"
    source.write_text(text, encoding="utf-8")
    with pytest.raises(ParseError) as info:
        _recognition_characters(source)
    assert info.value.code is ErrorCode.MISSING_COMPONENT


@needs_models
def test_req_eng_030_dictionary_with_other_hash_is_missing_component(tmp_path: Path) -> None:
    for model in (DETECTION_MODEL, RECOGNITION_MODEL):
        shutil.copyfile(MODEL_FOLDER / model.name, tmp_path / model.name)
    (tmp_path / RECOGNITION_DICTIONARY.name).write_text("PostProcess:\n  character_dict:\n  - 가\n", encoding="utf-8")
    with pytest.raises(ParseError) as info:
        OnnxPageOcr(tmp_path)
    assert info.value.code is ErrorCode.MISSING_COMPONENT
    assert RECOGNITION_DICTIONARY.name in info.value.message


@needs_models
def test_req_eng_030_pinned_dictionary_matches_recognizer_output_width() -> None:
    characters = _recognition_characters(MODEL_FOLDER / RECOGNITION_DICTIONARY.name)
    ocr = OnnxPageOcr(MODEL_FOLDER)
    width = ocr._recognizer.get_outputs()[0].shape[-1]
    assert len(characters) == 11945
    assert len(characters) + 2 == width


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
