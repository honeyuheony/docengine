"""OCR 모델 파일 목록. 엔진과 받기 명령(docengine fetch-ocr-models, fetch_models.py)이 같이 쓴다."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

MODEL_DIR_ENV = "DOCENGINE_OCR_MODEL_DIR"
#: PaddlePaddle 공식 허깅페이스 저장소(Apache-2.0). revision은 커밋 해시로 고정한다: main은 올릴 때마다 바뀌어 고정 SHA-256과 어긋난다.
_HF_BASE = "https://huggingface.co/PaddlePaddle"
_DETECTION_REVISION = "e6f4fa85f00e168c862bc462aebca69eef9b3d3d"
_RECOGNITION_REVISION = "5c6f574b8e2230adf4287b33e736d71b9fabd28e"


@dataclass(frozen=True)
class OcrModelFile:
    name: str
    url: str
    sha256: str


#: 허깅페이스 파일 이름이 둘 다 inference.onnx라 로컬 이름만 바꿔 저장한다. 바이트는 원본 그대로다.
DETECTION_MODEL = OcrModelFile(
    "PP-OCRv5_mobile_det.onnx",
    f"{_HF_BASE}/PP-OCRv5_mobile_det_onnx/resolve/{_DETECTION_REVISION}/inference.onnx",
    "a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d",
)
RECOGNITION_MODEL = OcrModelFile(
    "korean_PP-OCRv5_mobile_rec.onnx",
    f"{_HF_BASE}/korean_PP-OCRv5_mobile_rec_onnx/resolve/{_RECOGNITION_REVISION}/inference.onnx",
    "92f0b7785e64fc9090106a241cf4c1eb97472824558272751b88a2a4476d3a08",
)
#: 공식 ONNX에는 문자 사전 메타데이터가 없어 같은 revision의 inference.yml(PostProcess.character_dict)에서 읽는다.
RECOGNITION_DICTIONARY = OcrModelFile(
    "korean_PP-OCRv5_mobile_rec.yml",
    f"{_HF_BASE}/korean_PP-OCRv5_mobile_rec_onnx/resolve/{_RECOGNITION_REVISION}/inference.yml",
    "f757fa1c40e99edcf27e9cce879b93eb2a51fa46f5ef39095689b8c37dd75998",
)

#: 받기 명령과 오프라인 묶음이 이 순서로 받는다
OCR_MODELS = (DETECTION_MODEL, RECOGNITION_MODEL, RECOGNITION_DICTIONARY)
_HASH_BLOCK_BYTES = 1 << 20


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(_HASH_BLOCK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_model_file(folder: Path, model: OcrModelFile) -> Path:
    from docengine.errors import ErrorCode, ParseError

    path = folder / model.name
    if not path.is_file():
        raise ParseError(
            ErrorCode.MISSING_COMPONENT, f"OCR 모델 {path}이 없다. docengine fetch-ocr-models {folder}로 받는다"
        )
    if _sha256_file(path) != model.sha256:
        raise ParseError(
            ErrorCode.MISSING_COMPONENT,
            f"OCR 모델 {path}의 SHA-256이 고정한 값과 다르다. docengine fetch-ocr-models {folder}로 다시 받는다",
        )
    return path


def ocr_model_tag(folder: Path) -> str:
    """폴더의 OCR 모델 세 파일을 검증하고 검출·인식 SHA-256 앞 8자리 표지를 돌려준다."""
    for model in OCR_MODELS:
        verify_model_file(folder, model)
    return f"{DETECTION_MODEL.sha256[:8]}+{RECOGNITION_MODEL.sha256[:8]}"
