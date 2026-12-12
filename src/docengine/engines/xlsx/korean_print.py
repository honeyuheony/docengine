"""조판 백엔드에 넘길 xlsx 사본에 한국어판 Excel이 인쇄할 때 쓰는 글꼴·행 높이·용지를 적는다. 문서 모델과 격자는 원본으로 만든다.
근거는 o-office xlsx 정답 PDF(한국어판 Windows·Excel 16)와 LibreOffice PDF의 쪽 대조다(docs/mission/xlsxview13.md)."""

import io
import re
import zipfile
from dataclasses import replace
from xml.sax.saxutils import quoteattr

from docengine.engines.limits import LimitGuard, open_zip_archive
from docengine.engines.ooxml import IgnoreText, parse_part
from docengine.engines.xlsx.package import read_workbook

#: 열 너비를 기본 글꼴 숫자 폭으로 정하므로 숫자 폭이 같은 글꼴로 적는다. 측정함: 내장 맑은 고딕 0.551em, Liberation Sans 0.556em, Noto Sans 0.572em.
_LAYOUT_STAND_IN = {"맑은 고딕": "Liberation Sans", "Malgun Gothic": "Liberation Sans"}
#: 기본 글꼴이 맑은 고딕 11pt일 때 자동 높이 행의 인쇄 높이. 측정함: 정답 PDF 세 문서 16.683pt(600dpi 139점). 다른 크기는 정답이 없다.
_KOREAN_ROW_POINTS = 16.68
_KOREAN_ROW_FONTS = frozenset(_LAYOUT_STAND_IN)
_KOREAN_ROW_FONT_SIZE = 11.0
#: paperSize가 없는 시트를 정답 PC는 A4(paperSize 9)로 인쇄했다(정답 PDF 네 문서). ECMA-376 1부 18.3.1.64의 기본값은 1(Letter)이다.
_A4 = "9"
#: pageSetup 뒤에 오는 worksheet 자식(ECMA-376 1부 18.3.1.99 CT_Worksheet 차례). 이 앞에 넣으면 pageMargins가 있을 때 그 바로 뒤가 된다.
_AFTER_PAGE_SETUP = (
    "headerFooter", "rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags",
    "drawing", "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls",
    "webPublishItems", "tableParts", "extLst",
)  # fmt: skip
_APP_PART = "docProps/app.xml"

_PREFIX = r"(?:[A-Za-z_][\w.-]*:)?"
_FONT = re.compile(rf"<({_PREFIX})font\b(?:\s[^>]*)?>(.*?)</\1font>", re.DOTALL)
_FONTS = re.compile(rf"<({_PREFIX})fonts\b[^>]*>(.*?)</\1fonts>", re.DOTALL)
_SCHEME = re.compile(rf"<{_PREFIX}scheme\s+val=([\"'])(minor|major)\1\s*/>")
_NAME = re.compile(rf"<({_PREFIX})name\s+val=([\"'])[^\"']*\2\s*/>")
_SIZE = re.compile(rf"<{_PREFIX}sz\s+val=([\"'])([^\"']*)\1\s*/>")
_ROW = re.compile(rf"<({_PREFIX})row\b([^>]*?)(/?)>")
_SHEET_FORMAT = re.compile(rf"<({_PREFIX})sheetFormatPr\b([^>]*?)(?:/>|>\s*</\1sheetFormatPr>)")
_SHEET_FORMAT_ANCHOR = re.compile(rf"<({_PREFIX})(?:cols|sheetData)\b")
_PAGE_SETUP = re.compile(rf"<({_PREFIX})pageSetup\b([^>]*?)(/?)>")
_AFTER_PAGE_SETUP_TAG = re.compile(rf"<({_PREFIX})(?:{'|'.join(_AFTER_PAGE_SETUP)})\b|</({_PREFIX})worksheet>")
_APPLICATION = re.compile(r"<((?:[A-Za-z_][\w.-]*:)?)Application>[^<]*</\1Application>")


def _attribute(name: str) -> re.Pattern[str]:
    return re.compile(rf"\s{name}=([\"'])([^\"']*)\1")


_HT = _attribute("ht")
_CUSTOM_HEIGHT = _attribute("customHeight")
_DEFAULT_ROW_HEIGHT = _attribute("defaultRowHeight")
_PAPER_SIZE = _attribute("paperSize")
_PAPER_HEIGHT = _attribute("paperHeight")


class _ThemeFonts(IgnoreText):
    """테마 글꼴 체계의 minorFont·majorFont마다 script="Hang" 글꼴 이름(ECMA-376 1부 20.1.4.1.16)."""

    def __init__(self) -> None:
        self.hang: dict[str, str] = {}
        self._scheme: str | None = None

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name in ("minorFont", "majorFont"):
            self._scheme = local_name.removesuffix("Font")
        elif local_name == "font" and self._scheme and attributes.get("script") == "Hang":
            self.hang.setdefault(self._scheme, attributes.get("typeface", ""))

    def end(self, local_name: str) -> None:
        if local_name in ("minorFont", "majorFont"):
            self._scheme = None


def korean_print_copy(data: bytes, guard: LimitGuard) -> bytes:
    """바꿀 것이 없으면 data를 그대로 돌려준다."""
    guard.check_time()
    with open_zip_archive(data, guard.limits) as archive:
        # workbook·styles·시트는 XlsxEngine._read_sheets가 이미 guard에 센 부품이라,
        # 남은 시간만 공유하는 별도 감시기로 상한을 지키되 guard의 풀린 바이트를 이중 계수하지 않는다.
        reread_guard = LimitGuard(replace(guard.limits, max_seconds=max(guard.remaining_seconds(), 0.0)))
        workbook = read_workbook(archive, reread_guard)
        hang: dict[str, str] = {}
        if workbook.theme_part is not None:
            theme = _ThemeFonts()
            parse_part(archive, workbook.theme_part, theme, guard)
            hang = {scheme: name for scheme, name in theme.hang.items() if name}
        changed: dict[str, bytes] = {}
        already_read: dict[str, bytes] = {}
        rows_rewritten = False
        styles = (
            _utf8(archive, workbook.styles_part, reread_guard, already_read)
            if hang and workbook.styles_part is not None
            else None
        )
        if styles is not None and workbook.styles_part is not None:
            changed_styles = _FONT.sub(lambda font: _with_hang_font(font, hang), styles)
            if changed_styles != styles:
                changed[workbook.styles_part] = changed_styles.encode("utf-8")
            rows_rewritten = _normal_font_has_korean_rows(styles, hang)
        for entry in workbook.sheets:
            sheet = _utf8(archive, entry.part, reread_guard, already_read)
            if sheet is None:
                continue
            changed_sheet = _with_paper_size(sheet)
            if rows_rewritten:
                changed_sheet = _with_korean_row_heights(changed_sheet)
            if changed_sheet != sheet:
                changed[entry.part] = changed_sheet.encode("utf-8")
        app = _utf8(archive, _APP_PART, guard, already_read) if rows_rewritten else None
        # LibreOffice 26.2는 Application이 Microsoft Excel인 문서의 행 높이를 화소(0.75pt) 단위로 반올림한다(측정함: 16.68pt → 16.5pt).
        renamed_app = _APPLICATION.sub(r"<\1Application>docengine</\1Application>", app) if app is not None else None
        if renamed_app is not None and renamed_app != app:
            changed[_APP_PART] = renamed_app.encode("utf-8")
        if not changed:
            return data
        return _rewritten(archive, changed, already_read, guard)


def _utf8(archive: zipfile.ZipFile, part: str | None, guard: LimitGuard, cache: dict[str, bytes]) -> str | None:
    """UTF-8이 아닌 부품은 고치지 않는다(표본에 없다)."""
    if part is None or part not in archive.namelist():
        return None
    raw = guard.read_zip_member(archive, part)
    cache[part] = raw
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _with_hang_font(font: re.Match[str], hang: dict[str, str]) -> str:
    whole, prefix, inner = font.group(0), font.group(1), font.group(2)
    scheme = _SCHEME.search(inner)
    if scheme is None or scheme.group(2) not in hang:
        return whole
    name = hang[scheme.group(2)]
    stand_in = f"<{prefix}name val={quoteattr(_LAYOUT_STAND_IN.get(name, name))}/>"
    inner = _SCHEME.sub("", inner)
    inner = _NAME.sub(stand_in, inner, count=1) if _NAME.search(inner) else stand_in + inner
    return whole[: font.start(2) - font.start(0)] + inner + whole[font.end(2) - font.start(0) :]


def _normal_font_has_korean_rows(styles: str, hang: dict[str, str]) -> bool:
    """첫 글꼴은 기본(Normal) 스타일 글꼴이다. 그것이 테마 글꼴(minor·major)이고 Hang 글꼴이 맑은 고딕 11pt일 때만 행 높이를 바꾼다."""
    fonts = _FONTS.search(styles)
    first = _FONT.search(fonts.group(2)) if fonts else None
    if first is None:
        return False
    scheme = _SCHEME.search(first.group(2))
    size = _SIZE.search(first.group(2))
    return (
        scheme is not None
        and hang.get(scheme.group(2)) in _KOREAN_ROW_FONTS
        and size is not None
        and _float(size.group(2)) == _KOREAN_ROW_FONT_SIZE
    )


def _with_korean_row_heights(sheet: str) -> str:
    """customHeight가 없는 행은 한국어판 Excel이 자동 높이로 다시 계산하므로 맑은 고딕 기본 높이보다 낮지 않게 고정한다."""
    sheet = _ROW.sub(_korean_row, sheet)
    sheet_format = _SHEET_FORMAT.search(sheet)
    if sheet_format is None:
        anchor = _SHEET_FORMAT_ANCHOR.search(sheet)
        if anchor is None:
            return sheet
        tag = f'<{anchor.group(1)}sheetFormatPr defaultRowHeight="{_KOREAN_ROW_POINTS}" customHeight="1"/>'
        return sheet[: anchor.start()] + tag + sheet[anchor.start() :]
    attributes = sheet_format.group(2)
    default = _DEFAULT_ROW_HEIGHT.search(attributes)
    height = _raised_height(default.group(2) if default else None)
    attributes = _CUSTOM_HEIGHT.sub("", _DEFAULT_ROW_HEIGHT.sub("", attributes))
    tag = f'<{sheet_format.group(1)}sheetFormatPr defaultRowHeight="{height}" customHeight="1"{attributes}/>'
    return sheet[: sheet_format.start()] + tag + sheet[sheet_format.end() :]


def _korean_row(row: re.Match[str]) -> str:
    prefix, attributes, closing = row.group(1), row.group(2), row.group(3)
    custom = _CUSTOM_HEIGHT.search(attributes)
    if custom is not None and custom.group(2) in ("1", "true"):
        return row.group(0)
    stored = _HT.search(attributes)
    height = _raised_height(stored.group(2) if stored else None)
    attributes = _CUSTOM_HEIGHT.sub("", _HT.sub("", attributes))
    return f'<{prefix}row ht="{height}" customHeight="1"{attributes}{closing}>'


def _raised_height(stored: str | None) -> str:
    """파일 값이 기본 높이보다 높으면(큰 글꼴 행) 그 값을 그대로 둔다. 한국어판 Excel의 큰 글꼴 행 높이는 정답이 적어 맞추지 않았다."""
    if stored is not None and _float(stored) >= _KOREAN_ROW_POINTS:
        return stored
    return str(_KOREAN_ROW_POINTS)


def _with_paper_size(sheet: str) -> str:
    page_setup = _PAGE_SETUP.search(sheet)
    if page_setup is not None:
        attributes = page_setup.group(2)
        # paperHeight·paperWidth가 있으면 그 값이 paperSize보다 앞선다(ECMA-376 1부 18.3.1.64).
        if _PAPER_SIZE.search(attributes) or _PAPER_HEIGHT.search(attributes):
            return sheet
        tag = f'<{page_setup.group(1)}pageSetup paperSize="{_A4}"{attributes}{page_setup.group(3)}>'
        return sheet[: page_setup.start()] + tag + sheet[page_setup.end() :]
    anchor = _AFTER_PAGE_SETUP_TAG.search(sheet)
    if anchor is None:
        return sheet
    prefix = anchor.group(1) if anchor.group(1) is not None else anchor.group(2)
    return sheet[: anchor.start()] + f'<{prefix}pageSetup paperSize="{_A4}"/>' + sheet[anchor.start() :]


def _float(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        # 숫자가 아닌 값은 0으로 읽는다. 행 높이는 기본 높이로 올라가고, 글꼴 크기는 11pt가 아니라서 행을 바꾸지 않는다.
        return 0.0


def _rewritten(
    archive: zipfile.ZipFile, changed: dict[str, bytes], already_read: dict[str, bytes], guard: LimitGuard
) -> bytes:
    """바뀐 부품만 새 내용으로 쓰고 나머지는 원래 압축 방식으로 다시 담는다."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as copy:
        for info in archive.infolist():
            if info.filename in changed:
                content = changed[info.filename]
            elif info.filename in already_read:
                content = already_read[info.filename]
            else:
                content = guard.read_zip_member(archive, info)
            copy.writestr(info, content)
    return buffer.getvalue()
