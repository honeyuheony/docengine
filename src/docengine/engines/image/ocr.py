"""OCR 인터페이스와 PP-OCRv5 ONNX CPU 구현(REQ-ENG-030). 외부 OCR 묶음과 영상 처리 라이브러리 없이 onnxruntime·numpy·Pillow만 쓴다.

검출은 회전 상자 없이 축에 맞춘 상자만 낸다. 기울어진 스캔은 인식률이 떨어지며, 회전 보정이 필요해지면 여기서 더한다.
"""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy
import onnxruntime  # type: ignore[import-untyped]  # 타입 정보를 배포하지 않는다
import yaml  # type: ignore[import-untyped]  # bench/report.py와 같이 타입 정보 없이 쓴다
from numpy.typing import NDArray
from PIL import Image

from docengine.engines.image import models as _models
from docengine.engines.image.models import (
    DETECTION_MODEL,
    MODEL_DIR_ENV,
    RECOGNITION_DICTIONARY,
    RECOGNITION_MODEL,
    OcrModelFile,
)
from docengine.engines.image.page_model import OcrLine
from docengine.errors import ErrorCode, ParseError

#: 같은 입력이 같은 바이트를 내도록 스레드 수를 고정한다. 측정함: 2스레드에서 검출 1600×1120 입력 0.37초.
_THREADS = 2
#: 측정함: 736(기본)보다 1600에서 H1 표본 재현이 크게 올랐다.
_DETECTION_LONG_SIDE = 1600
_DETECTION_STRIDE = 32
#: PP-OCR DB 후처리 기본값을 옮겼다. 측정함: 이 값으로 H1 12건 평균 재현 0.9607, 정밀 중앙값 0.9310.
_MASK_THRESHOLD = 0.3
_BOX_SCORE_MIN = 0.5
_UNCLIP_RATIO = 1.6
_MIN_BOX_SIDE = 3
_RECOGNITION_HEIGHT = 48
#: PP-OCR 인식 입력 기본 폭. 짧은 줄은 오른쪽을 비워 이 폭까지 채운다.
_RECOGNITION_MIN_WIDTH = 320
#: 검증 안 됨: 메모리 상한으로 정한 값. 이보다 긴 줄은 가로로 눌려 인식률이 떨어진다.
_RECOGNITION_MAX_WIDTH = 3200
#: 인식 모델 출력 한 칸이 입력 폭에서 차지하는 화소 수. 측정함: 입력 폭 320에 출력 40칸.
_RECOGNITION_STEP = 8
#: PP-OCR 인식 점수 기본값(text_score). 검증 안 됨: 이 값 자체를 비교 측정하지 않았다.
_LINE_SCORE_MIN = 0.5
#: 세로로 긴 상자는 돌려서도 읽는다. PP-OCR의 세로줄 판단 값.
_TALL_RATIO = 1.5
_SPACE = " "


def verify_model_file(folder: Path, model: OcrModelFile) -> Path:
    path = folder / model.name
    if not path.is_file():
        raise ParseError(
            ErrorCode.MISSING_COMPONENT, f"OCR 모델 {path}이 없다. docengine fetch-ocr-models {folder}로 받는다"
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != model.sha256:
        raise ParseError(
            ErrorCode.MISSING_COMPONENT,
            f"OCR 모델 {path}의 SHA-256이 고정한 값과 다르다. docengine fetch-ocr-models {folder}로 다시 받는다",
        )
    return path


def ocr_model_tag(folder: Path) -> str:
    """폴더의 OCR 모델 세 파일을 검증하고 검출·인식 SHA-256 앞 8자리 표지를 돌려준다."""
    for model in _models.OCR_MODELS:
        verify_model_file(folder, model)
    return f"{_models.DETECTION_MODEL.sha256[:8]}+{_models.RECOGNITION_MODEL.sha256[:8]}"


_model_path = verify_model_file


def _recognition_characters(path: Path) -> list[str]:
    """인식 모델 출력 칸 1번부터의 글자. 0번 CTC 빈칸과 끝의 공백은 부르는 쪽이 붙인다."""
    try:
        listed = yaml.safe_load(path.read_text(encoding="utf-8"))["PostProcess"]["character_dict"]
    except (yaml.YAMLError, KeyError, TypeError, UnicodeDecodeError) as error:
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"OCR 문자 사전 {path}을 읽지 못했다: {error}") from error
    if not isinstance(listed, list) or not all(isinstance(character, str) for character in listed):
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"OCR 문자 사전 {path}의 character_dict가 글자 목록이 아니다")
    return listed


def _session(path: Path) -> Any:
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = _THREADS
    options.inter_op_num_threads = 1
    options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    # 공식 허깅페이스 ONNX는 세션마다 쓰지 않는 initializer 경고를 수십 줄 낸다. 3은 ERROR 이상만 남긴다.
    options.log_severity_level = 3
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def _bgr_input(image: Image.Image) -> NDArray[numpy.float32]:
    """PP-OCR 입력: BGR 차례, (화소/255 - 0.5)/0.5, NCHW."""
    pixels = numpy.asarray(image, dtype=numpy.float32)[:, :, ::-1] / 127.5 - 1.0
    return pixels.transpose(2, 0, 1)[numpy.newaxis]


@dataclass
class _Component:
    x0: int
    y0: int
    x1: int
    y1: int
    pixels: int
    score_sum: float


def _mask_components(mask: NDArray[numpy.bool_], scores: NDArray[numpy.float32]) -> list[_Component]:
    """가로 구간 단위 연결 요소(4방향). 영상 처리 의존성을 늘리지 않으려고 직접 짰다."""
    parents: list[int] = []
    stats: list[_Component] = []

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    previous: list[tuple[int, int, int]] = []
    edges = numpy.zeros(mask.shape[1] + 2, dtype=numpy.int8)
    for y, row in enumerate(mask):
        edges[1:-1] = row
        changes = numpy.flatnonzero(numpy.diff(edges))
        if not len(changes):
            previous = []
            continue
        summed = numpy.concatenate(([0.0], numpy.cumsum(scores[y], dtype=numpy.float64)))
        current: list[tuple[int, int, int]] = []
        scan = 0
        for start, end in zip(changes[0::2].tolist(), changes[1::2].tolist(), strict=True):
            label = len(parents)
            parents.append(label)
            stats.append(_Component(start, y, end, y + 1, end - start, float(summed[end] - summed[start])))
            while scan < len(previous) and previous[scan][1] <= start:
                scan += 1
            above = scan
            while above < len(previous) and previous[above][0] < end:
                parents[root(previous[above][2])] = root(label)
                above += 1
            current.append((start, end, label))
        previous = current
    merged: dict[int, _Component] = {}
    for label, part in enumerate(stats):
        top = root(label)
        whole = merged.get(top)
        if whole is None:
            merged[top] = part
        else:
            whole.x0, whole.y0 = min(whole.x0, part.x0), min(whole.y0, part.y0)
            whole.x1, whole.y1 = max(whole.x1, part.x1), max(whole.y1, part.y1)
            whole.pixels += part.pixels
            whole.score_sum += part.score_sum
    return [merged[label] for label in sorted(merged)]


def _decode_ctc(probabilities: NDArray[numpy.float32], characters: list[str]) -> tuple[list[tuple[str, int]], float]:
    """(글자, 첫 출력 칸) 목록과 글자 점수 평균. 0번은 CTC 빈칸이다."""
    best = probabilities.argmax(axis=1)
    scores = probabilities.max(axis=1)
    letters: list[tuple[str, int]] = []
    kept: list[float] = []
    last = 0
    for step, index in enumerate(best.tolist()):
        if index != 0 and index != last:
            letters.append((characters[index], step))
            kept.append(float(scores[step]))
        last = index
    return letters, sum(kept) / len(kept) if kept else 0.0


class OnnxPageOcr:
    name = "pp-ocrv5-mobile-onnx"

    def __init__(self, folder: Path) -> None:
        self._detector = _session(_model_path(folder, DETECTION_MODEL))
        self._recognizer = _session(_model_path(folder, RECOGNITION_MODEL))
        self._characters = ["", *_recognition_characters(_model_path(folder, RECOGNITION_DICTIONARY)), _SPACE]
        short_hash = f"{DETECTION_MODEL.sha256[:8]}+{RECOGNITION_MODEL.sha256[:8]}"
        self.version = f"onnxruntime-{onnxruntime.__version__}/{short_hash}"

    @classmethod
    def from_environment(cls) -> OnnxPageOcr:
        folder = os.environ.get(MODEL_DIR_ENV)
        if not folder:
            raise ParseError(ErrorCode.MISSING_COMPONENT, f"{MODEL_DIR_ENV}에 OCR 모델 폴더를 지정하지 않았다")
        return cls(Path(folder))

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        lines = (self._read_box(page, box) for box in self._detect(page))
        return [line for line in lines if line is not None and line.confidence >= _LINE_SCORE_MIN]

    def _detect(self, page: Image.Image) -> list[tuple[int, int, int, int]]:
        scale = min(1.0, _DETECTION_LONG_SIDE / max(page.size))
        width = max(_DETECTION_STRIDE, round(page.width * scale / _DETECTION_STRIDE) * _DETECTION_STRIDE)
        height = max(_DETECTION_STRIDE, round(page.height * scale / _DETECTION_STRIDE) * _DETECTION_STRIDE)
        resized = page.resize((width, height), Image.Resampling.BILINEAR)
        scores = self._detector.run(None, {"x": _bgr_input(resized)})[0][0, 0]
        x_scale, y_scale = page.width / width, page.height / height
        boxes = []
        for part in _mask_components(scores > _MASK_THRESHOLD, scores):
            box_width, box_height = part.x1 - part.x0, part.y1 - part.y0
            if min(box_width, box_height) < _MIN_BOX_SIDE or part.score_sum / part.pixels < _BOX_SCORE_MIN:
                continue
            # DB는 글자보다 좁게 찍으므로 넓이·둘레 비만큼 넓힌다(축에 맞춘 상자에 옮긴 unclip).
            grow = box_width * box_height * _UNCLIP_RATIO / (2 * (box_width + box_height))
            box = (
                max(0, math.floor((part.x0 - grow) * x_scale)),
                max(0, math.floor((part.y0 - grow) * y_scale)),
                min(page.width, math.ceil((part.x1 + grow) * x_scale)),
                min(page.height, math.ceil((part.y1 + grow) * y_scale)),
            )
            boxes.append(box)
        return boxes

    def _read_box(self, page: Image.Image, box: tuple[int, int, int, int]) -> OcrLine | None:
        crop = page.crop(box)
        letters, confidence, step_width = self._recognize(crop)
        if crop.height >= crop.width * _TALL_RATIO:
            # 한두 글자는 세로로 길어도 가로줄이고 세로쓰기는 돌려야 읽히므로, 두 방향 중 점수가 높은 쪽을 쓴다.
            turned = self._recognize(crop.transpose(Image.Transpose.ROTATE_270))
            if turned[1] > confidence:
                letters, confidence, _ = turned
                # 세로줄의 글자 위치는 줄 폭 안에 고르게 둔다. 정밀한 위치는 세로쓰기 조판을 다룰 때 더한다.
                step_width = 0.0
        return _ocr_line(box, letters, confidence, step_width)

    def _recognize(self, crop: Image.Image) -> tuple[list[tuple[str, int]], float, float]:
        """글자·첫 칸 목록, 점수, 원본 화소 기준 출력 칸 하나의 폭."""
        fitted = max(1, math.ceil(_RECOGNITION_HEIGHT * crop.width / max(1, crop.height)))
        fitted = min(fitted, _RECOGNITION_MAX_WIDTH)
        pixels = _bgr_input(crop.resize((fitted, _RECOGNITION_HEIGHT), Image.Resampling.BILINEAR))
        canvas = numpy.zeros((1, 3, _RECOGNITION_HEIGHT, max(fitted, _RECOGNITION_MIN_WIDTH)), dtype=numpy.float32)
        canvas[:, :, :, :fitted] = pixels
        probabilities = self._recognizer.run(None, {"x": canvas})[0][0]
        letters, confidence = _decode_ctc(probabilities, self._characters)
        return letters, confidence, _RECOGNITION_STEP * crop.width / fitted


def _ocr_line(
    box: tuple[int, int, int, int], letters: list[tuple[str, int]], confidence: float, step_width: float
) -> OcrLine | None:
    x0, y0, x1, y1 = box
    width = x1 - x0
    places = [
        min(x1, x0 + step * step_width) if step_width else x0 + width * index / max(1, len(letters))
        for index, (_, step) in enumerate(letters)
    ]
    chars = [(char, place) for (char, _), place in zip(letters, places, strict=True)]
    while chars and chars[0][0].isspace():
        chars.pop(0)
    while chars and chars[-1][0].isspace():
        chars.pop()
    if not chars:
        return None
    return OcrLine(
        (float(x0), float(y0), float(x1), float(y1)),
        "".join(char for char, _ in chars),
        tuple(place for _, place in chars),
        confidence,
    )
