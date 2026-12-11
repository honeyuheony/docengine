"""고정한 URL에서 OCR 모델 파일을 받아 고정한 SHA-256과 대조한다(`docengine fetch-ocr-models`).
엔진은 실행 중에 받지 않고 DOCENGINE_OCR_MODEL_DIR에서만 읽는다. 표준 라이브러리만 써서 extras 없는 설치에서도 돈다."""

import hashlib
import http.client
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from docengine.engines.image.models import OcrModelFile

#: 검증 안 됨: 응답이 멈췄을 때 끝내려는 값이다(tools/build_offline_bundle.py와 같은 값). 느린 망에서 잰 적은 없다
DOWNLOAD_TIMEOUT_SECONDS = 120
_BLOCK = 1 << 20
_NETWORK_HINT = (
    "네트워크 연결과 프록시 설정(HTTPS_PROXY)을 확인하고 같은 명령을 다시 실행한다. "
    "이 기계에서 받을 수 없으면 받을 수 있는 기계에서 이 명령으로 받은 폴더를 옮긴다"
)
_FILE_HINT = (
    "그 폴더가 있고 이 사용자가 쓸 수 있는지(권한·남은 공간), 같은 이름의 파일이나 폴더가 자리를 막고 있지 않은지 "
    "확인한다. 아니면 쓸 수 있는 다른 폴더를 준다"
)
#: URLError·HTTPError·시간 초과·연결 끊김은 모두 OSError다. 응답 머리가 깨지면 HTTPException이다
_NETWORK_ERRORS = (OSError, http.client.HTTPException)


class FetchFailed(Exception):
    """받기·해시 대조·파일 쓰기 실패. 받다 만 파일은 남기지 않는다."""


@dataclass(frozen=True)
class FetchedModel:
    path: Path
    #: False면 이미 해시가 맞는 파일이 있어 받지 않았다
    downloaded: bool


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(_BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_models(
    folder: Path, models: Sequence[OcrModelFile], timeout: float = DOWNLOAD_TIMEOUT_SECONDS
) -> list[FetchedModel]:
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _file_failure("모델 폴더를 만들지 못했다", folder, error) from error
    fetched = []
    for model in models:
        target = folder / model.name
        if target.is_file() and _existing_sha256(target) == model.sha256:
            fetched.append(FetchedModel(target, downloaded=False))
            continue
        _download(model, target, timeout)
        fetched.append(FetchedModel(target, downloaded=True))
    return fetched


def _existing_sha256(target: Path) -> str:
    try:
        return sha256_of(target)
    except OSError as error:
        raise _file_failure("이미 있는 모델 파일을 읽지 못했다", target, error) from error


def _download(model: OcrModelFile, target: Path, timeout: float) -> None:
    partial = target.with_name(target.name + ".part")
    try:
        try:
            with partial.open("wb") as stream:
                received, expected_bytes, actual = _receive(model, stream, timeout)
        # 네트워크 오류는 _receive가 FetchFailed로 바꾸므로 여기 오는 OSError는 파일을 열고 쓰고 닫다 난 것이다
        except OSError as error:
            raise _file_failure("받은 파일을 쓰지 못했다", partial, error) from error
        if expected_bytes is not None and received < expected_bytes:
            raise FetchFailed(
                f"{model.name}을 받는 중 연결이 끊겼다(받은 {received} / {expected_bytes} 바이트, {model.url}). "
                f"받다 만 파일은 지웠다. {_NETWORK_HINT}"
            )
        if actual != model.sha256:
            raise FetchFailed(
                f"{model.name}의 SHA-256이 고정한 값과 다르다(받은 값 {actual}, 고정한 값 {model.sha256}, {model.url}). "
                "받은 파일은 지웠다. 다시 실행해도 다르면 배포처의 파일이 바뀐 것이므로 docengine을 새 버전으로 올린다"
            )
        try:
            partial.replace(target)
        except OSError as error:
            raise _file_failure("받은 파일을 제자리로 옮기지 못했다", target, error) from error
    finally:
        partial.unlink(missing_ok=True)


def _receive(model: OcrModelFile, stream: BinaryIO, timeout: float) -> tuple[int, int | None, str]:
    """(받은 바이트 수, Content-Length, SHA-256). 네트워크 오류만 FetchFailed로 바꾸고 stream 쓰기 오류는 그대로 올린다."""
    digest = hashlib.sha256()
    received = 0
    try:
        response = urllib.request.urlopen(model.url, timeout=timeout)
    except _NETWORK_ERRORS as error:
        raise _network_failure(model, error) from error
    with response:
        length = response.headers.get("Content-Length")
        while block := _read_block(model, response):
            digest.update(block)
            stream.write(block)
            received += len(block)
    return received, int(length) if length is not None and length.isdigit() else None, digest.hexdigest()


def _read_block(model: OcrModelFile, response: http.client.HTTPResponse) -> bytes:
    try:
        return response.read(_BLOCK)
    except _NETWORK_ERRORS as error:
        raise _network_failure(model, error) from error


def _network_failure(model: OcrModelFile, error: Exception) -> FetchFailed:
    return FetchFailed(f"{model.url}에서 {model.name}을 받지 못했다({error}). {_NETWORK_HINT}")


def _file_failure(action: str, path: Path, error: OSError) -> FetchFailed:
    return FetchFailed(f"{action}: {path}({error}). 받다 만 파일은 남기지 않았다. {_FILE_HINT}")
