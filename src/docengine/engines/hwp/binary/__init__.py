"""HWP 5.0 파서: OLE 컨테이너·레코드·복호화·문서 모델(rea-hwp 0.2.22에서 옮김). 쪽 조판 이름은 hwp_layout이 내보낸다.

본 제품은 한글과컴퓨터의 한/글 문서 파일(.hwp) 공개 문서를 참고하여 개발하였습니다.
"""

from .container import FileHeader, Limits
from .document import HwpDocument
from .errors import (
    CorruptEncryptedStreamError,
    CorruptFileError,
    DrmProtectedError,
    HwpDecryptError,
    HwpFormatError,
    LimitExceededError,
    PasswordRequiredError,
    ReaHwpError,
    UnsupportedFormatError,
    WrongPasswordError,
)
from .models.paragraph import ControlChar
from .structure import BinDataItem, Paragraph, RecordView, picture_bin_data_id, record_id, subtree_end

#: 옮겨 온 rea-hwp 판. 정본 엔진 기록·docparse rea_hwp_version 메타·점수판 엔진 판이 이 값을 그대로 낸다.
HWP_CORE_VERSION = "0.2.22"

__all__ = [
    "HWP_CORE_VERSION",
    "BinDataItem",
    "ControlChar",
    "CorruptEncryptedStreamError",
    "CorruptFileError",
    "DrmProtectedError",
    "FileHeader",
    "HwpDecryptError",
    "HwpDocument",
    "HwpFormatError",
    "LimitExceededError",
    "Limits",
    "Paragraph",
    "PasswordRequiredError",
    "ReaHwpError",
    "RecordView",
    "UnsupportedFormatError",
    "WrongPasswordError",
    "picture_bin_data_id",
    "record_id",
    "subtree_end",
]
