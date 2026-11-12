"""OCR 모델 파일 목록. 엔진과 내려받기 도구(tools/fetch_ocr_models.py)가 같이 쓴다."""

from dataclasses import dataclass

MODEL_DIR_ENV = "DOCENGINE_OCR_MODEL_DIR"
_BASE_URL = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5"


@dataclass(frozen=True)
class OcrModelFile:
    name: str
    url: str
    sha256: str


DETECTION_MODEL = OcrModelFile(
    "ch_PP-OCRv5_det_mobile.onnx",
    f"{_BASE_URL}/det/ch_PP-OCRv5_det_mobile.onnx",
    "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae",
)
RECOGNITION_MODEL = OcrModelFile(
    "korean_PP-OCRv5_rec_mobile.onnx",
    f"{_BASE_URL}/rec/korean_PP-OCRv5_rec_mobile.onnx",
    "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b",
)
