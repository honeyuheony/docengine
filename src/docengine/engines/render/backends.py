"""교체할 수 있는 조판 백엔드 인터페이스와 세 구현(REQ-ENG-041·042·046).

입력은 파일과 글꼴 설정, 출력은 고정 배치 PDF와 백엔드 이름·판이다. 설정은 환경 변수로 받는다.
- DOCENGINE_SOFFICE_COMMAND: LibreOffice 실행 명령 틀. 기본값 soffice. {workdir}·{timeout}·{uid}·{gid}·{memory_mib}를 채운다. 작업 폴더는 컨테이너에도 같은 경로로 마운트한다.
  {memory_mib}는 그 형식의 변환 프로세스 메모리 상한(MiB)이다. 직접 띄운 soffice는 그 상한을 물려받지만 컨테이너는 받지 않으므로 docker에 넘긴다.
  예: docker run --rm --network none --memory {memory_mib}m --memory-swap {memory_mib}m --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice
- DOCENGINE_OFFICE_NODE_URL: Office 변환 노드 주소(선택). 파일 바이트를 POST로 받아 PDF를 돌려준다.
- DOCENGINE_COMMERCIAL_RENDER_COMMAND: 상용 엔진 명령 틀(선택). {input}·{output}을 채운다.
- DOCENGINE_RENDER_ORDER, DOCENGINE_RENDER_ORDER_<형식>: 쉼표로 적은 시도 순서. LibreOffice는 적지 않아도 마지막에 붙는다.
- DOCENGINE_RENDER_TIMEOUT: 백엔드 한 번의 시간 상한(초). DOCENGINE_FONT_DIR: 원본 글꼴 폴더.
"""

import hashlib
import logging
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from docengine.engines.limits import LimitGuard, memory_limit_bytes
from docengine.engines.render.docx_tables import match_word_table_layout
from docengine.engines.render.pptx_text import match_powerpoint_text_position
from docengine.errors import ErrorCode, ParseError
from docengine.fonts import layout_font_files, layout_replacements
from docengine.model import FormatCode

#: 엔진 상한 240초(limits.py) 안에서 문서 모델과 쪽 변환 시간을 남긴 값이다.
DEFAULT_TIMEOUT_SECONDS = 180.0
#: 실행 명령 틀의 timeout이 프로세스를 끝내고 결과를 정리할 틈. 이 시간이 지나도 끝나지 않으면 프로세스 묶음을 죽인다.
PROCESS_GRACE_SECONDS = 10.0
_MAX_OUTPUT_BYTES = 1 << 30
_DEFAULT_ORDER = ("libreoffice",)
#: 새 임시 프로필에 넣는 설정. 매크로를 끄고(보안 수준 3, 실행 금지) 신뢰하지 않는 문서의 외부 링크를 막는다.
_PROFILE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="FirstRun" oor:op="fuse"><value>false</value></prop></item>
<item oor:path="/org.openoffice.Office.Update/Service"><prop oor:name="LastCheck" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""
#: 글꼴 대체표(도구 > 옵션 > 글꼴의 바꾸기 표). Always가 거짓이면 fontconfig가 아무 글꼴이나 돌려주는 한 바꾸지 않는다(26.2.6에서 측정함).
_REPLACEMENT_SWITCH = '<item oor:path="/org.openoffice.Office.Common/Font/Substitution"><prop oor:name="Replacement" oor:op="fuse"><value>true</value></prop></item>\n'
_REPLACEMENT_PAIR = (
    '<item oor:path="/org.openoffice.Office.Common/Font/Substitution/FontPairs"><node oor:name="_{index}" oor:op="replace">'
    '<prop oor:name="Always" oor:op="fuse"><value>true</value></prop><prop oor:name="OnScreenOnly" oor:op="fuse"><value>false</value></prop>'
    '<prop oor:name="ReplaceFont" oor:op="fuse"><value>{font}</value></prop><prop oor:name="SubstituteFont" oor:op="fuse"><value>{substitute}</value></prop>'
    "</node></item>\n"
)
#: 문서가 준 글꼴 이름은 신뢰하지 않으므로 길이와 수를 묶는다. 추측함: 표본 문서의 글꼴 이름은 64자, 글꼴 표는 100개를 넘지 않았다.
_MAX_FONT_NAME = 128
_MAX_REPLACEMENTS = 512
_LO_VERSION = re.compile(rb"LibreOffice[ /]([0-9][0-9.]*)")
#: 확장자별 LibreOffice 입력 필터. 이 확장자로 넘기는 바이트는 UTF-8이고, csv는 모든 필드를 따옴표로 감싼 쉼표 구분이다.
#: csv의 true,false는 따옴표 필드를 글로 두고 수·날짜로 바꾸지 않는다(측정함, 26.2.6: 007·=1+1·2024-01-02가 원문 그대로 찍힌다).
_INPUT_FILTERS = {
    ".txt": "Text (encoded):UTF8,,,,",
    ".csv": "CSV:44,34,76,1,,0,true,false",
    ".html": "HTML (StarWriter)",
}
_FONTS_CONF = '<?xml version="1.0"?><fontconfig><dir>{font_dir}</dir><include ignore_missing="yes">/etc/fonts/fonts.conf</include></fontconfig>\n'


#: 지원 판 범위(REQ-NFR-033). 측정에 쓴 26.2 계열과 그 앞 지원 계열을 받는다. 추측함: 정의서가 수치를 정하지 않았다.
SUPPORTED_LIBREOFFICE = ((25, 8), (27, 0))
ENV_OFFICE_RENDERER = "DOCENGINE_OFFICE_RENDERER"
VALID_OFFICE_RENDERERS: frozenset[str] = frozenset({"libreoffice", "none"})
_VERSION_PROBE_TIMEOUT_SECONDS = 15.0


def office_renderer_mode(env: Mapping[str, str] | None = None) -> str:
    """DOCENGINE_OFFICE_RENDERER 값을 검증해 'libreoffice' 또는 'none'을 돌려준다."""
    source = os.environ if env is None else env
    raw = source.get(ENV_OFFICE_RENDERER)
    if raw is None or not raw.strip():
        return "libreoffice"
    normalized = raw.strip().lower()
    if normalized not in VALID_OFFICE_RENDERERS:
        raise ValueError(f"{ENV_OFFICE_RENDERER}는 libreoffice 또는 none이어야 한다: {raw!r}")
    return normalized


def office_renderer_disabled(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get(ENV_OFFICE_RENDERER)
    return raw is not None and raw.strip().lower() == "none"


def require_supported_libreoffice(version: str) -> None:
    """판을 읽지 못한 경우(unknown)는 막지 않는다. 범위 밖이 확실할 때만 MISSING_COMPONENT로 끝낸다."""
    parts = version.split(".")
    if len(parts) < 2 or not (parts[0].isdecimal() and parts[1].isdecimal()):
        return
    low, high = SUPPORTED_LIBREOFFICE
    if not low <= (int(parts[0]), int(parts[1])) < high:
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"LibreOffice {version}은 지원 판 범위 {low}~{high} 밖이다")


def _replacement_settings(pairs: Mapping[str, str]) -> str:
    kept = [
        (font, substitute) for font, substitute in pairs.items() if max(len(font), len(substitute)) <= _MAX_FONT_NAME
    ]
    return _REPLACEMENT_SWITCH + "".join(
        _REPLACEMENT_PAIR.format(index=index, font=escape(font), substitute=escape(substitute))
        for index, (font, substitute) in enumerate(kept[:_MAX_REPLACEMENTS])
    )


class RenderFailed(Exception):
    """백엔드 한 번의 실패. 다음 백엔드로 넘어간다."""


@dataclass(frozen=True)
class RenderOutput:
    pdf: bytes
    backend: str
    version: str


class RenderBackend(ABC):
    name: str

    @abstractmethod
    def render(
        self,
        source: bytes,
        extension: str,
        font_dir: Path | None,
        timeout: float,
        font_aliases: Mapping[str, str] | None = None,
        guard: LimitGuard | None = None,
    ) -> RenderOutput:
        """고정 배치 PDF를 돌려준다. 실패하면 RenderFailed를 올린다. font_aliases는 문서가 적은 (글꼴 → 대체 이름)이다."""

    @abstractmethod
    def available(self) -> bool:
        """설정이 있어 시도할 수 있으면 참이다. 참이어도 실행은 실패할 수 있다."""


def _run(command: list[str], timeout: float, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    """시간 상한을 넘기면 프로세스 묶음을 끝낸다. 대화 상자를 띄운 채 멈춘 경우도 여기서 끝난다."""
    try:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd, env=env, start_new_session=True
        )
    except OSError as error:
        raise RenderFailed(f"{command[0]}을 실행하지 못했다: {error}") from error
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise RenderFailed(f"{command[0]}이 시간 상한 {timeout:.0f}초를 넘겼다") from error
    if process.returncode != 0:
        tail = output[-300:].decode("utf-8", "replace").strip()
        raise RenderFailed(f"{command[0]}이 종료 코드 {process.returncode}로 끝났다: {tail}")


def _read_output(path: Path) -> bytes:
    if not path.is_file():
        raise RenderFailed(f"결과 파일 {path.name}이 만들어지지 않았다")
    if path.stat().st_size > _MAX_OUTPUT_BYTES:
        raise RenderFailed(f"결과 파일이 상한 {_MAX_OUTPUT_BYTES}바이트를 넘었다")
    return path.read_bytes()


#: 변환 서버 프로세스가 자기 사용자 id와 pid를 붙여 만드는 프로필 템플릿 폴더 이름 앞부분. 풀 작업자는 부모 pid로 찾는다.
_PROFILE_TEMPLATE_PREFIX = "docengine-lo-profile-"
#: 프로필 템플릿을 만드는 LibreOffice 한 번의 시간 상한. 측정함(2026-12-17): 시험 환경 docker run 포함 약 0.8초.
_PROFILE_TEMPLATE_SECONDS = 60.0
#: 이 프로세스가 쓰는 프로필 템플릿 폴더. 풀 작업자에서만 정한다(문서마다 프로세스가 바뀌는 경로에서는 템플릿이 오히려 LibreOffice를 한 번 더 부른다).
_profile_template_root: Path | None = None
#: 이 프로세스에서 템플릿을 만들지 못한 실행 명령 틀. 문서마다 다시 만들려다 LibreOffice를 한 번 더 부르지 않게 한다.
_failed_profile_templates: set[str] = set()
#: 이 프로세스가 만든 템플릿 폴더와 그 폴더를 쓰는 풀 수. 마지막 풀이 닫힐 때 지운다.
_owned_root: list[Path] = []
_owned_root_users = 0
_owned_root_lock = threading.Lock()
_logger = logging.getLogger(__name__)


def _profile_templates_supported() -> bool:
    # 작업자끼리 템플릿을 한 번만 만들게 fcntl.flock을 쓴다. POSIX 밖에서는 문서마다 빈 프로필로 둔다.
    return os.name == "posix"


def _profile_template_root_path(pid: int) -> Path:
    return Path(tempfile.gettempdir()) / f"{_PROFILE_TEMPLATE_PREFIX}{os.getuid()}-{pid}"


def acquire_profile_template_root() -> None:
    """변환 서버의 작업자 풀이 시작할 때 부른다. 이 프로세스가 띄우는 풀 작업자가 함께 쓸 템플릿 폴더(0700)를 만든다."""
    global _owned_root_users
    if not _profile_templates_supported():
        return
    with _owned_root_lock:
        if not _owned_root:
            root = _profile_template_root_path(os.getpid())
            try:
                root.mkdir(mode=0o700)
            except OSError as error:
                # 같은 이름의 폴더가 이미 있으면 남이 만든 것일 수 있어 쓰지 않는다. 작업자는 문서마다 빈 프로필로 변환한다.
                _logger.warning("LibreOffice 프로필 템플릿 폴더를 만들지 못해 쓰지 않는다: %s", error)
                return
            _owned_root.append(root)
        _owned_root_users += 1


def release_profile_template_root() -> None:
    """작업자 풀이 닫힐 때 부른다. 마지막 풀이면 템플릿 폴더를 지운다."""
    global _owned_root_users
    with _owned_root_lock:
        if not _owned_root:
            return
        _owned_root_users -= 1
        if _owned_root_users > 0:
            return
        root = _owned_root.pop()
    shutil.rmtree(root, ignore_errors=True)


def use_parent_profile_template_root() -> None:
    """풀 작업자가 시작할 때 부른다. 부모(변환 서버)가 만든 템플릿 폴더가 이 사용자 소유의 0700 폴더일 때만 쓴다."""
    global _profile_template_root
    if not _profile_templates_supported():
        return
    root = _profile_template_root_path(os.getppid())
    try:
        found = root.lstat()
    except OSError:
        # 부모가 템플릿 폴더를 만들지 않았다(변환 서버가 아닌 부모, 또는 만들기 실패). 문서마다 빈 프로필로 변환한다.
        return
    if stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and stat.S_IMODE(found.st_mode) == 0o700:
        _profile_template_root = root


def _memory_limit_mib(extension: str) -> int:
    """원본 확장자 형식의 변환 프로세스 메모리 상한. LibreOffice는 그 형식의 엔진 프로세스 안에서 불린다."""
    try:
        fmt: FormatCode | None = FormatCode(extension.lstrip(".").lower())
    except ValueError:
        # 형식 코드가 아닌 확장자는 형식을 모르는 입력과 같은 기본 상한을 쓴다.
        fmt = None
    return memory_limit_bytes(fmt) >> 20


def _run_version_probe(command: list[str], timeout: float) -> str | None:
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=(os.name == "posix"),
        )
    except OSError:
        # 실행 파일이 없거나 실행할 수 없으면 판을 알 수 없음(None)으로 처리한다.
        return None
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.communicate()
        return None
    if process.returncode != 0:
        return None
    match = _LO_VERSION.search(output)
    return match.group(1).decode("ascii") if match else None


class LibreOfficeBackend(RenderBackend):
    """문서마다 새 임시 프로필과 작업 폴더로 실행한다(REQ-ENG-046). 네트워크 차단은 실행 명령 틀(docker --network none)이 맡는다."""

    name = "libreoffice"

    def __init__(self, command: str | None = None, *, disabled: bool | None = None) -> None:
        self._command = command or os.environ.get("DOCENGINE_SOFFICE_COMMAND") or "soffice"
        self._disabled = disabled

    def _is_disabled(self) -> bool:
        return office_renderer_disabled() if self._disabled is None else self._disabled

    def available(self) -> bool:
        if self._is_disabled():
            return False
        first = shlex.split(self._command)[0] if self._command.strip() else ""
        return bool(first) and shutil.which(first) is not None

    def version_command_line(self, workdir: Path, timeout: float = _VERSION_PROBE_TIMEOUT_SECONDS) -> list[str]:
        uid = os.getuid() if hasattr(os, "getuid") else 0
        gid = os.getgid() if hasattr(os, "getgid") else 0
        filled = {
            "workdir": str(workdir),
            "timeout": str(round(timeout)),
            "uid": str(uid),
            "gid": str(gid),
            "memory_mib": str(_memory_limit_mib(".docx")),
        }
        prefix = [part.format(**filled) if "{" in part else part for part in shlex.split(self._command)]
        return [*prefix, "--version"]

    def probe_version(self, timeout: float = _VERSION_PROBE_TIMEOUT_SECONDS) -> str | None:
        """설치된 LibreOffice의 판 문자열(예: '26.2.6.3')을 확인한다. 없거나 실패하면 None."""
        if not self.available():
            return None
        if "{workdir}" in self._command:
            with tempfile.TemporaryDirectory(prefix="docengine-lo-ver-") as name:
                return _run_version_probe(self.version_command_line(Path(name), timeout), timeout)
        return _run_version_probe(self.version_command_line(Path("."), timeout), timeout)

    def command_line(
        self, workdir: Path, timeout: float, target: str, source_name: str, input_filter: str | None = None
    ) -> list[str]:
        uid = os.getuid() if hasattr(os, "getuid") else 0
        gid = os.getgid() if hasattr(os, "getgid") else 0
        filled = {
            "workdir": str(workdir),
            "timeout": str(round(timeout)),
            "uid": str(uid),
            "gid": str(gid),
            "memory_mib": str(_memory_limit_mib(Path(source_name).suffix)),
        }
        prefix = [part.format(**filled) if "{" in part else part for part in shlex.split(self._command)]
        return [
            *prefix,
            "--headless", "--norestore", "--nolockcheck", "--nologo", "--nodefault", "--nofirststartwizard",
            f"-env:UserInstallation={(workdir / 'profile').as_uri()}",
            *([f"--infilter={input_filter}"] if input_filter else []),
            "--convert-to", target, "--outdir", str(workdir / "out"), str(workdir / source_name),
        ]  # fmt: skip

    def _convert(
        self,
        source: bytes,
        extension: str,
        target: str,
        font_dir: Path | None,
        timeout: float,
        settings: str = "",
        font_files: Sequence[Path] = (),
        input_filter: str | None = None,
    ) -> tuple[bytes, str]:
        template = self._profile_template()
        with tempfile.TemporaryDirectory(prefix="docengine-render-") as name:
            workdir = Path(name)
            source_name = f"input{extension}"
            (workdir / source_name).write_bytes(source)
            user = workdir / "profile" / "user"
            if template is None:
                user.mkdir(parents=True)
            else:
                # 문서마다 새 프로필이되, 첫 시작 산출물(확장 등록 캐시 등)은 빈 입력으로 미리 만든 템플릿에서 복사한다. 설정 파일은 아래에서 새로 쓴다.
                shutil.copytree(template / "profile", workdir / "profile", symlinks=True)
                if (template / ".cache").is_dir():
                    # HOME을 작업 폴더로 두는 실행 명령 틀(컨테이너)에서 fontconfig가 글꼴 캐시를 다시 만들지 않게 한다.
                    shutil.copytree(template / ".cache", workdir / ".cache", symlinks=True)
            (user / "registrymodifications.xcu").write_text(
                _PROFILE_SETTINGS.replace("</oor:items>", settings + "</oor:items>"), "utf-8"
            )
            # LibreOffice는 프로필의 user/fonts에 둔 글꼴도 읽는다. 컨테이너에도 작업 폴더가 그대로 마운트되므로 이미지를 바꾸지 않아도 된다.
            if font_files:
                (user / "fonts").mkdir(exist_ok=True)
                for font_file in font_files:
                    shutil.copyfile(font_file, user / "fonts" / font_file.name)
            env = dict(os.environ)
            if font_dir is not None:
                config = workdir / "fonts.conf"
                config.write_text(_FONTS_CONF.format(font_dir=font_dir), "utf-8")
                env["FONTCONFIG_FILE"] = str(config)
            command = self.command_line(workdir, timeout, target, source_name, input_filter)
            _run(command, timeout + PROCESS_GRACE_SECONDS, env=env)
            content = _read_output(workdir / "out" / f"input.{target.partition(':')[0]}")
        match = _LO_VERSION.search(content[-4096:] + content[:4096])
        return content, match.group(1).decode("ascii") if match else "unknown"

    def _profile_template(self) -> Path | None:
        """이 실행 명령 틀로 만든 첫 시작 프로필 템플릿. 풀 작업자가 아니거나 만들지 못했으면 None(문서마다 빈 프로필)."""
        root = _profile_template_root
        if root is None or self._command in _failed_profile_templates:
            return None
        template = root / hashlib.sha256(self._command.encode("utf-8")).hexdigest()[:16]
        if (template / "ready").is_file():
            return template
        import fcntl

        with open(root / "lock", "ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (template / "ready").is_file():
                try:
                    self._build_profile_template(root, template)
                except (RenderFailed, OSError) as error:
                    # 템플릿은 시간만 줄인다. 만들지 못하면 지금 문서부터 빈 프로필로 변환하고, 변환 자체의 실패는 그 변환이 올린다.
                    _failed_profile_templates.add(self._command)
                    _logger.warning("LibreOffice 프로필 템플릿을 만들지 못해 문서마다 빈 프로필로 변환한다: %s", error)
                    return None
        return template

    def _build_profile_template(self, root: Path, template: Path) -> None:
        """우리가 쓴 빈 txt 하나만 변환해 첫 시작 프로필을 만든다. 문서 내용은 템플릿에 들어가지 않는다."""
        building = Path(tempfile.mkdtemp(prefix="building-", dir=root))
        user = building / "profile" / "user"
        user.mkdir(parents=True)
        (user / "registrymodifications.xcu").write_text(_PROFILE_SETTINGS, "utf-8")
        (building / "input.txt").write_bytes(b"")
        command = self.command_line(building, _PROFILE_TEMPLATE_SECONDS, "pdf", "input.txt", _INPUT_FILTERS[".txt"])
        _run(command, _PROFILE_TEMPLATE_SECONDS + PROCESS_GRACE_SECONDS, env=dict(os.environ))
        _read_output(building / "out" / "input.pdf")
        building.rename(template)
        (template / "ready").write_bytes(b"")

    def render(
        self,
        source: bytes,
        extension: str,
        font_dir: Path | None,
        timeout: float,
        font_aliases: Mapping[str, str] | None = None,
        guard: LimitGuard | None = None,
    ) -> RenderOutput:
        if self._is_disabled():
            raise RenderFailed("DOCENGINE_OFFICE_RENDERER=none으로 LibreOffice 조판이 꺼져 있다")
        # 원본 글꼴 폴더가 있으면 그 글꼴을 써야 하므로 바꾸기 표를 넣지 않는다. 표는 Always로만 동작해 원본도 가린다.
        if font_dir is not None:
            settings, font_files = "", []
        else:
            settings, font_files = _replacement_settings(layout_replacements(font_aliases or {})), layout_font_files()
        if extension.lower() == ".docx":
            source = match_word_table_layout(source, guard=guard)
        elif extension.lower() == ".pptx":
            source = match_powerpoint_text_position(source, guard=guard)
        input_filter = _INPUT_FILTERS.get(extension.lower())
        pdf, version = self._convert(source, extension, "pdf", font_dir, timeout, settings, font_files, input_filter)
        return RenderOutput(pdf, self.name, version)

    def convert_binary(self, source: bytes, extension: str, target: str, timeout: float) -> bytes:
        """doc·ppt·xls를 OOXML로 바꾼다(REQ-ENG-045). 글꼴과 무관한 단계이다."""
        if self._is_disabled():
            raise RenderFailed("DOCENGINE_OFFICE_RENDERER=none으로 LibreOffice 변환이 꺼져 있다")
        content, _ = self._convert(source, extension, target, None, timeout)
        return content


class OfficeNodeBackend(RenderBackend):
    """Office 변환 노드(선택). 매크로 차단과 대화 상자 처리는 노드가 하고, 여기서는 시간 상한만 지킨다."""

    name = "office_node"

    def __init__(self, url: str | None = None) -> None:
        self._url = url or os.environ.get("DOCENGINE_OFFICE_NODE_URL") or ""

    def available(self) -> bool:
        return bool(self._url)

    def render(
        self,
        source: bytes,
        extension: str,
        font_dir: Path | None,
        timeout: float,
        font_aliases: Mapping[str, str] | None = None,
        guard: LimitGuard | None = None,
    ) -> RenderOutput:
        if not self._url:
            raise RenderFailed("DOCENGINE_OFFICE_NODE_URL이 없다")
        request = urllib.request.Request(
            self._url,
            data=source,
            headers={"Content-Type": "application/octet-stream", "X-Docengine-Extension": extension},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # 운영자가 설정한 주소만 쓴다
                pdf = response.read(_MAX_OUTPUT_BYTES + 1)
                version = response.headers.get("X-Render-Version", "unknown")
        except (urllib.error.URLError, OSError) as error:
            raise RenderFailed(f"Office 변환 노드 호출이 실패했다: {error}") from error
        if len(pdf) > _MAX_OUTPUT_BYTES:
            raise RenderFailed(f"결과가 상한 {_MAX_OUTPUT_BYTES}바이트를 넘었다")
        return RenderOutput(pdf, self.name, version)


class CommercialBackend(RenderBackend):
    """상용 엔진(선택). 별도 프로세스로 실행한다."""

    name = "commercial"

    def __init__(self, command: str | None = None) -> None:
        self._command = command or os.environ.get("DOCENGINE_COMMERCIAL_RENDER_COMMAND") or ""

    def available(self) -> bool:
        return bool(self._command.strip())

    def render(
        self,
        source: bytes,
        extension: str,
        font_dir: Path | None,
        timeout: float,
        font_aliases: Mapping[str, str] | None = None,
        guard: LimitGuard | None = None,
    ) -> RenderOutput:
        if not self.available():
            raise RenderFailed("DOCENGINE_COMMERCIAL_RENDER_COMMAND가 없다")
        with tempfile.TemporaryDirectory(prefix="docengine-render-") as name:
            workdir = Path(name)
            source_path, output_path = workdir / f"input{extension}", workdir / "output.pdf"
            source_path.write_bytes(source)
            filled = {"input": str(source_path), "output": str(output_path)}
            _run([part.format(**filled) if "{" in part else part for part in shlex.split(self._command)], timeout)
            return RenderOutput(
                _read_output(output_path), self.name, os.environ.get("DOCENGINE_COMMERCIAL_RENDER_VERSION", "unknown")
            )


_BACKENDS: dict[str, type[RenderBackend]] = {
    "libreoffice": LibreOfficeBackend,
    "office_node": OfficeNodeBackend,
    "commercial": CommercialBackend,
}


def backends_for(fmt: FormatCode) -> list[RenderBackend]:
    """설정한 시도 순서대로 돌려준다. LibreOffice는 항상 마지막 대체 경로로 남긴다(REQ-ENG-042)."""
    if office_renderer_disabled():
        return []
    raw = (
        os.environ.get(f"DOCENGINE_RENDER_ORDER_{fmt.value.upper()}") or os.environ.get("DOCENGINE_RENDER_ORDER") or ""
    )
    names = [name.strip() for name in raw.split(",") if name.strip() in _BACKENDS] or list(_DEFAULT_ORDER)
    names = [name for name in names if name != "libreoffice"] + ["libreoffice"]
    return [_BACKENDS[name]() for name in dict.fromkeys(names)]


def layout_backend_available(fmt: FormatCode) -> bool:
    """그 형식에 시도할 조판 백엔드가 하나라도 있으면 참이다. 참이어도 실행은 실패할 수 있다."""
    return any(backend.available() for backend in backends_for(fmt))


def any_backend_configured() -> bool:
    return LibreOfficeBackend().available()


def detect_office_renderer(mode: str | None = None) -> tuple[str, str | None]:
    """서버 시작 시 1회 호출해 (office_renderer, libreoffice_version)을 판정한다."""
    resolved = office_renderer_mode() if mode is None else mode
    if resolved == "none":
        return "none", None
    backend = LibreOfficeBackend(disabled=False)
    if not backend.available():
        return "none", None
    return "libreoffice", backend.probe_version()


def render_first_working(
    backends: list[RenderBackend],
    source: bytes,
    extension: str,
    timeout: float | None = None,
    font_aliases: Mapping[str, str] | None = None,
    guard: LimitGuard | None = None,
) -> tuple[RenderOutput | None, list[str]]:
    """(결과, 실패 사유 목록)을 돌려준다. 모두 실패하면 결과가 None이다."""
    limit = (
        timeout if timeout is not None else float(os.environ.get("DOCENGINE_RENDER_TIMEOUT") or DEFAULT_TIMEOUT_SECONDS)
    )
    fonts = os.environ.get("DOCENGINE_FONT_DIR")
    failures: list[str] = []
    for backend in backends:
        try:
            output = backend.render(source, extension, Path(fonts) if fonts else None, limit, font_aliases, guard=guard)
        except RenderFailed as error:
            failures.append(f"{backend.name}: {error}")
            continue
        if not output.pdf.startswith(b"%PDF-"):
            failures.append(f"{backend.name}: 결과가 PDF가 아니다")
            continue
        return output, failures
    return None, failures
