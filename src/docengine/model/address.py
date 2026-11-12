"""원본 주소(요구사항 정의서 4.3절). 요소 id는 이 문자열을 그대로 쓴다.

hwp5·hwpx 표기, 쪽 기반 표기, 시트 표기, md·txt 줄 범위 표기, html DOM 번호 표기, docx·odt XML 위치 표기, pptx·odp 슬라이드 표기를 둔다. 다른 형식의 규칙은 그 형식 엔진과 함께 더한다.
"""

import re

_N = r"(?:0|[1-9][0-9]*)"
_CONTROL = rf"\.c{_N}(?:/r{_N}c{_N})?"
#: s구역 .p문단, 이어서 (.c컨트롤 [/r행c열] /p안쪽문단)이 반복되고, 끝은 컨트롤이나 칸에서 멈출 수 있다.
_HWP_ADDRESS = re.compile(rf"s{_N}(?:\.p{_N}(?:{_CONTROL}/p{_N})*(?:{_CONTROL})?)?")
HTML_BODY = "html/body"
_HTML_UNSAFE_TAG_CHARS = re.compile(r"[^a-z0-9:_-]")
_HTML_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
#: 번호를 뺀 머리가 h1~h6·글 조각(t)·링크(l)와 같아지는 태그 이름. 숫자로 끝나는 이름과 함께 뒤에 -를 붙여 주소가 겹치지 않게 한다.
_HTML_RESERVED_TAGS = frozenset({"h", "t", "l"})


def _index(value: int, name: str) -> int:
    if value < 0:
        raise ValueError(f"{name} 번호는 0 이상이어야 한다: {value}")
    return value


def hwp_section(section: int) -> str:
    return f"s{_index(section, '구역')}"


def hwp_paragraph(section: int, paragraph: int) -> str:
    return f"{hwp_section(section)}.p{_index(paragraph, '문단')}"


def hwp_control(paragraph_address: str, control: int) -> str:
    return f"{paragraph_address}.c{_index(control, '컨트롤')}"


def hwp_cell(control_address: str, row: int, col: int) -> str:
    return f"{control_address}/r{_index(row, '행')}c{_index(col, '열')}"


def hwp_inner_paragraph(container_address: str, paragraph: int) -> str:
    """표 칸·글상자·각주처럼 문단을 담는 컨트롤 안의 문단 주소."""
    return f"{container_address}/p{_index(paragraph, '문단')}"


def page_block(page: int, block: int) -> str:
    return f"pg{_index(page, '쪽')}.b{_index(block, '블록')}"


def page_cell(table_address: str, row: int, col: int) -> str:
    """쪽 기반 표(pg쪽.b블록) 안의 칸 주소."""
    return f"{table_address}/r{_index(row, '행')}c{_index(col, '열')}"


def page_cell_paragraph(cell_address: str, paragraph: int) -> str:
    return f"{cell_address}/p{_index(paragraph, '문단')}"


def cell_ref(row: int, col: int) -> str:
    """0부터 세는 행·열을 A1 꼴 셀 주소로 바꾼다."""
    letters = ""
    remaining = _index(col, "열") + 1
    while remaining:
        remaining, letter = divmod(remaining - 1, 26)
        letters = chr(ord("A") + letter) + letters
    return f"{letters}{_index(row, '행') + 1}"


def column_index(letters: str) -> int:
    """A1 꼴의 열 글자를 0부터 세는 열 번호로 바꾼다."""
    index = 0
    for letter in letters.upper():
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def sheet_cell(sheet_name: str, ref: str) -> str:
    return f"{sheet_name}!{ref}"


def sheet_range(sheet_name: str, first_ref: str, last_ref: str) -> str:
    return f"{sheet_name}!{first_ref}:{last_ref}"


def line_block(first_line: int, last_line: int, structure: tuple[str, ...] = ()) -> str:
    """줄 번호는 1부터 센다. 줄 범위가 겹치는 중첩 블록은 structure(자식 번호, r0c1 등)를 뒤에 붙여 구분한다."""
    if not 1 <= first_line <= last_line:
        raise ValueError(f"줄 범위는 1 이상이고 시작이 끝보다 크지 않아야 한다: {first_line}-{last_line}")
    return "/".join((f"L{first_line}-L{last_line}", *structure))


def html_element(parent_address: str, tag: str, child_number: int) -> str:
    """child_number는 부모의 요소 자식 전체에서 0부터 센 순번이다(주석과 글 노드는 세지 않는다)."""
    name = _HTML_UNSAFE_TAG_CHARS.sub("", tag)
    if name not in _HTML_HEADINGS and (name in _HTML_RESERVED_TAGS or name[-1:].isdigit()):
        name += "-"
    return f"{parent_address}/{name}{_index(child_number, '자식')}"


def html_text(parent_address: str, fragment_number: int) -> str:
    return f"{parent_address}/t{_index(fragment_number, '글 조각')}"


def html_link(owner_address: str, link_number: int) -> str:
    return f"{owner_address}/l{_index(link_number, '링크')}"


def docx_block(index: int) -> str:
    """본문 XML의 index번째 자식. 처리 순서가 아니라 XML 위치로만 정한다."""
    return f"b{_index(index, '블록')}"


def docx_part(prefix: str, index: int) -> str:
    """본문 밖 부품의 요소. prefix는 hdr·ftr·fn·en·cm이다."""
    return f"{prefix}{_index(index, prefix)}"


def docx_child(parent_address: str, tag: str, index: int) -> str:
    return f"{parent_address}/{tag}{_index(index, tag)}"


def docx_cell(table_address: str, row: int, col: int) -> str:
    return f"{table_address}/r{_index(row, '행')}c{_index(col, '열')}"


def slide(index: int) -> str:
    """pptx·odp 슬라이드. 도형과 문단은 docx_child로 잇는다(sl3/sp17/p1)."""
    return f"sl{_index(index, '슬라이드')}"


def is_hwp_address(text: str) -> bool:
    return _HWP_ADDRESS.fullmatch(text) is not None
