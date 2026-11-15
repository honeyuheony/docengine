"""REQ-PAR-030~037, REQ-LINK-005: 검색용 청크. 글자 보존은 markdown-it으로 다시 읽어 원문 글자와 맞춰 본다."""

import json
import re
import time
from collections import Counter
from functools import cache
from html import unescape
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root
from jsonschema import Draft202012Validator
from markdown_it import MarkdownIt

from docengine import api
from docengine.engines.hwp import convert
from docengine.link import locate
from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineLog,
    HeadingInfo,
    HeadingSource,
    IdStability,
    Kind,
    Metadata,
    Method,
    ResultVersion,
    iter_all_elements,
)
from docengine.understand.chunks import _pieces, _split_gfm_table, _split_html_table, _split_lines, _top_level_rows
from docengine.understand.markdown import Options, blocks_of

CORPUS = corpus_root()
SPEC = Path(__file__).parents[2] / "docs" / "spec"
SAMPLES = [
    "oss/rhwp/143E433F503322BD33.hwp",
    "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp",
    "oss/rhwp/hwpctl_API_v2.4.hwp",
    "oss/pyhwp/tests__hwp5_tests__fixtures__footnote-endnote.hwp",
    "public/law_18543285.hwp",
]
#: H1 본문 보존 측정에서 md 변환 결함으로 글자가 빠지거나 덧붙던 문서.
FIDELITY_SAMPLES = ["public/kr_156369056_189351613.hwp", "oss/rhwp/mel-001.hwp", "oss/rhwp/synam-001.hwp"]
PARSER = MarkdownIt("commonmark", {"html": True}).enable("table")


@cache
def canonical_of(relative: str) -> Canonical:
    return convert((CORPUS / relative).read_bytes()).canonical


def letters_in_markdown(markdown: str) -> Counter[str]:
    markdown = re.sub(r"(?s)\$\$.*?\$\$", "", markdown)
    markdown = re.sub(r"(?m)^\[\^\d+\]: ", "", markdown)
    markdown = re.sub(r"\[\^\d+\]", "", markdown)
    out: list[str] = []
    for token in PARSER.parse(markdown):
        if token.type == "inline":
            for child in token.children or []:
                if child.type in {"text", "code_inline", "image"}:
                    out.append(child.content)
                elif child.type == "html_inline":
                    out.append(unescape(re.sub(r"<[^>]+>", "", child.content)))
        elif token.type in {"fence", "code_block"}:
            out.append(token.content)
        elif token.type == "html_block":
            out.append(unescape(re.sub(r"<[^>]+>", "", token.content)))
    return Counter(re.sub(r"\s", "", "".join(out)))


def body_letters(canonical: Canonical) -> Counter[str]:
    letters: Counter[str] = Counter()

    def walk(elements: Any) -> None:
        for element in elements:
            if element.text and element.kind is not Kind.FORMULA and not element.hidden:
                letters.update(re.sub(r"\s", "", element.text))
            walk(element.children)

    walk(canonical.document.body)
    walk(canonical.document.notes)
    return letters


def typed_dash_markers(canonical: Canonical) -> Counter[str]:
    """표 밖 글 앞의 「-」는 md 목록 표지로 쓰여 파서가 글자로 돌려주지 않는다."""
    elements = {e.id: e for e in iter_all_elements(canonical.document)}
    outside_tables = [i for b in blocks_of(canonical, Options()) if b.table is None for i in b.element_ids]
    count = sum(
        1
        for i in outside_tables
        if (item := elements[i].list_item) and item.marker == "-" and (elements[i].text or "").lstrip().startswith("-")
    )
    return Counter({"-": count})


def allowed_extra_letters(canonical: Canonical, ceiling: int) -> Counter[str]:
    """글에 없어도 md에 있는 글자: 자동 번호 표지, 나눈 표에서 반복한 머리글 행(REQ-PAR-033의 예외)."""
    extra: Counter[str] = Counter()
    for element in iter_all_elements(canonical.document):
        marker = (
            element.numbering.marker if element.numbering else element.list_item.marker if element.list_item else None
        )
        if marker and marker != "-" and not (element.text or "").lstrip().startswith(marker):
            extra.update(re.sub(r"\s", "", marker))
    for block in blocks_of(canonical, Options()):
        if block.table is None:
            continue
        parts = list(_pieces(block, ceiling, "md"))
        if len(parts) > 1:
            head = re.search(r"<tr>.*?</tr>", block.text, re.DOTALL)
            lines = block.text.split("\n")
            first = (
                f"<table>{head.group()}</table>" if block.text.startswith("<table>") and head else "\n".join(lines[:2])
            )
            for _ in parts[1:]:
                extra.update(letters_in_markdown(first))
    return extra


def list_item_depths(markdown: str) -> list[tuple[int, str]]:
    """목록 항목마다 (몇 겹 목록 안에 있는가, 항목 첫 줄 글)."""
    depth = 0
    items: list[tuple[int, str]] = []
    tokens = PARSER.parse(markdown)
    for number, token in enumerate(tokens):
        if token.type in ("bullet_list_open", "ordered_list_open"):
            depth += 1
        elif token.type in ("bullet_list_close", "ordered_list_close"):
            depth -= 1
        elif token.type == "list_item_open":
            inline = next(t for t in tokens[number:] if t.type == "inline")
            items.append((depth, inline.content.split("\n")[0]))
    return items


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.parametrize("ceiling", [1200, 300])
@pytest.mark.corpus
def test_req_par_030_every_chunk_is_within_the_ceiling(relative: str, ceiling: int) -> None:
    chunks = api.chunk(canonical_of(relative), ceiling=ceiling)
    assert chunks
    assert max(int(str(c["char_count"])) for c in chunks) <= ceiling
    assert all(c["char_count"] == len(str(c["text"])) for c in chunks)


def test_req_par_030_small_adjacent_sections_merge_and_large_ones_split() -> None:
    canonical = api.parse(
        "# 가\n\n짧은 글\n\n# 나\n\n짧은 글 둘\n\n# 다\n\n".encode() + ("긴 문장입니다. " * 200).encode(),
        filename="a.md",
    )
    chunks = api.chunk(canonical, ceiling=200, context_header=False)
    assert "짧은 글 둘" in str(chunks[0]["text"]) and "짧은 글\n" in str(chunks[0]["text"])
    assert len(chunks) > 3
    assert all(str(c["text"]).rstrip().endswith((".", "다")) for c in chunks[1:-1])


@pytest.mark.parametrize("markdown", ["# 가\n\n" + "글\n\n" * 30000, "# 가\n\n글\n\n" * 15000])
def test_req_par_030_chunk_time_grows_linearly_with_a_large_ceiling(markdown: str) -> None:
    """현재 청크의 글자 수를 조각마다 처음부터 다시 더하면 상한이 클 때 조각 수의 제곱에 비례한다."""
    canonical = api.parse(markdown.encode(), filename="a.md")
    started = time.perf_counter()
    chunks = api.chunk(canonical, ceiling=10**7, context_header=False)
    assert time.perf_counter() - started < 3
    assert len(chunks) == 1


def test_req_par_030_split_note_keeps_formula_whole_and_parts_are_not_code_blocks() -> None:
    latex = "$$\nx\n$$"
    body = "\n    ".join(["[^1]: 앞 글", *(f"글 {i}\n{latex}" for i in range(40))])
    parts = list(_split_lines(body, 100))
    assert len(parts) > 2
    assert all(part.count("$$") % 2 == 0 for part in parts)
    assert not [part for part in parts if part.startswith("    ")]


def test_req_par_031_split_table_parts_point_at_their_own_rows() -> None:
    cells = "".join(f"<tr><td>칸{i}</td><td>값{i}</td></tr>" for i in range(60))
    canonical = api.parse(f"<table>{cells}</table>".encode(), filename="a.html")
    chunks = [c for c in api.chunk(canonical, ceiling=300, context_header=False) if c["role"] == "table"]
    elements = {e.id: e for e in iter_all_elements(canonical.document)}
    assert len(chunks) > 1
    table_cells_total = sum(1 for e in elements.values() if e.kind is Kind.TABLE_CELL)
    for item in chunks:
        ids = item["element_ids"]
        assert len(ids) < table_cells_total
        texts = [elements[i].text for i in ids[1:]]  # type: ignore[index]
        row = next(t for t in texts if t and t.startswith("칸"))
        assert row in str(item["text"])


def test_req_par_031_nested_table_rows_do_not_lose_the_text_after_them() -> None:
    inner = "<table><tr><td>안쪽</td></tr></table>"
    row = f"<tr><td>{inner}바깥 뒤 글</td></tr>"
    table = f"<table><tr><td>머리</td></tr>{row}{row}</table>"
    assert _top_level_rows(table) == ["<tr><td>머리</td></tr>", row, row]
    parts = [text for text, _ in _split_html_table(table, 70)]
    assert sum(text.count("바깥 뒤 글") for text in parts) == 2


def test_req_par_031_header_row_longer_than_the_ceiling_is_kept() -> None:
    head = "<tr><td>" + "머리 " * 60 + "</td></tr>"
    table = f"<table>{head}<tr><td>둘째 행</td></tr></table>"
    parts = [text for text, _ in _split_html_table(table, 100)]
    assert "".join(parts).count("머리") == 60
    assert "".join(parts).count("둘째 행") == 1


def test_req_par_031_header_row_part_points_at_the_header_row_elements() -> None:
    head = '<tr><td colspan="2">' + "머리 " * 60 + "</td></tr>"
    canonical = api.parse(f"<table>{head}<tr><td>둘째 행</td><td>값</td></tr></table>".encode(), filename="a.html")
    chunks = api.chunk(canonical, ceiling=100, context_header=False)
    elements = {e.id: e for e in iter_all_elements(canonical.document)}
    head_ids = [i for c in chunks if "둘째 행" not in str(c["text"]) for i in c["element_ids"]]  # type: ignore[union-attr]
    texts = {elements[i].text for i in head_ids if elements[i].text}
    assert any(text.startswith("머리") for text in texts)
    assert "둘째 행" not in texts


@pytest.mark.corpus
def test_req_par_031_real_table_whose_first_row_exceeds_the_ceiling_keeps_that_row() -> None:
    chunks = api.chunk(canonical_of("oss/rhwp/aift.hwp"), context_header=False)
    text = "".join(str(c["text"]) for c in chunks)
    assert "진공폄프 설치" in text
    assert "1차 시제품 가공 및 평가" in text


def test_req_par_031_head_row_is_kept_when_no_data_row_fits_beside_it() -> None:
    rows = "\n".join(f"| {'가나다 ' * 60}{number} | 값{number} |" for number in range(3))
    canonical = api.parse(f"| 머리 하나 | 머리 둘 |\n| --- | --- |\n{rows}\n".encode(), filename="a.md")
    text = "\n".join(str(c["text"]) for c in api.chunk(canonical, ceiling=200, context_header=False))
    assert "머리 하나" in text
    assert "머리 둘" in text


def test_req_par_031_head_row_longer_than_the_ceiling_is_cut_within_the_ceiling_without_a_rule_only_part() -> None:
    head = "| " + "머리 " * 60 + "| 둘 |"
    table = "\n".join([head, "| --- | --- |", "| " + "값 " * 80 + "| 끝 |"])
    parts = [text for text, _ in _split_gfm_table(table, 100)]
    assert [len(part) for part in parts if len(part) > 100] == []
    assert [part for part in parts if not re.search(r"[^\s|\-]", part)] == []
    assert "".join(parts).count("머리") == 60


def test_req_par_031_head_row_is_written_once_when_only_the_first_data_row_exceeds_the_ceiling() -> None:
    long_row = "| " + "가" * 150 + " | 끝 |"
    canonical = api.parse(
        f"| 머리 | 둘 |\n| --- | --- |\n{long_row}\n| 짧다 | 1 |\n| 짧다 | 2 |\n".encode(), filename="a.md"
    )
    chunks = api.chunk(canonical, ceiling=100, context_header=False)
    assert sum(str(c["text"]).count("| 머리 | 둘 |") for c in chunks) == 1
    assert "".join(str(c["text"]) for c in chunks).count("가") == 150


@pytest.mark.corpus
def test_req_par_031_real_table_whose_first_data_row_is_long_writes_its_head_row_only_beside_data_rows() -> None:
    # 「수출 현황」 표는 첫 데이터 행만 상한 300을 넘고, 그 뒤 행은 머리 행과 함께 들어간다.
    canonical = canonical_of("_clones/rhwp/samples/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp")
    texts = [str(c["text"]) for c in api.chunk(canonical, ceiling=300)]
    with_head = [text for text in texts if "| 구분 | ’23년 | ’23.5 |" in text]
    assert len(with_head) == 1
    assert "| 무선통신기기 |" in with_head[0]


def test_req_par_031_no_chunk_is_only_the_closing_border_of_a_long_head_row_and_the_rule() -> None:
    head = "| " + "머리" * 40 + " | 둘 |"
    rows = "\n".join("| " + "값 " * 60 + f"| 끝{number} |" for number in range(2))
    canonical = api.parse(f"{head}\n| --- | --- |\n{rows}\n".encode(), filename="a.md")
    chunks = [str(c["text"]) for c in api.chunk(canonical, ceiling=100, context_header=False)]
    assert [text for text in chunks if not re.search(r"[^\s|\-:]", text)] == []
    assert "".join(chunks).count("머리") == 40
    assert "".join(chunks).count("둘") == 1


@pytest.mark.parametrize(
    ("head", "rule"),
    [
        # 상한 100이면 머리 행을 자를 몫은 74자이고, _hard_cut만 쓰면 끝 조각이 빈 칸 「|  |」뿐이다.
        ("| " + "머리" * 32 + " | 둘 |  |  |", "| --- | --- | --- | --- |"),
        # 상한 100이면 몫은 86자이고, _hard_cut만 쓰면 닫는 「|」 바로 앞에서 잘려 끝 조각이 「|」뿐이다.
        ("| " + "머리" * 38 + " | 둘둘둘둘 |", "| --- | --- |"),
    ],
    ids=["head-row-ends-in-empty-cells", "cut-before-the-closing-border"],
)
def test_req_par_031_head_row_parts_all_carry_content_within_the_ceiling(head: str, rule: str) -> None:
    columns = rule.count("---")
    rows = ["| " + "값 " * 60 + "|" + " 끝 |" * (columns - 1) for _ in range(2)]
    parts = [text for text, _ in _split_gfm_table("\n".join([head, rule, *rows]), 100)]
    assert [len(part) for part in parts if len(part) > 100] == []
    assert [part for part in parts if not re.search(r"[^\s|\-:]", part)] == []
    head_parts = parts[: next(number for number, part in enumerate(parts) if rule in part) + 1]
    assert "".join(head_parts) == f"{head}\n{rule}"


def test_req_par_031_head_row_of_only_empty_cells_is_not_written_apart_when_no_data_row_fits_beside_it() -> None:
    rows = ["| " + "값 " * 60 + f"| 끝{number} |" for number in range(2)]
    parts = [text for text, _ in _split_gfm_table("\n".join(["|  |  |", "| --- | --- |", *rows]), 100)]
    assert [part for part in parts if not re.search(r"[^\s|\-:]", part)] == []
    assert "".join(parts).count("값") == 120


def test_req_par_031_long_row_is_not_cut_inside_a_tag() -> None:
    row = "<tr>" + '<td rowspan="2">값</td>' * 40 + "</tr>"
    table = f"<table><tr><td>머리</td></tr>{row}</table>"
    parts = [text for text, _ in _split_html_table(table, 100)]
    assert len(parts) > 2
    assert [p for p in parts if not re.fullmatch(r"(?:<[^<>]*>|[^<>])*", p)] == []


def test_req_par_030_split_nested_list_part_is_not_a_code_block() -> None:
    lines = ["- 1", "  - 2", "    - 3", "      - 4", *(f"        - 다섯째 깊이 항목 {i}" for i in range(40))]
    parts = list(_split_lines("\n".join(lines), 120))
    assert len(parts) > 2
    assert [p for p in parts if "code_block" in [t.type for t in PARSER.parse(p)]] == []


def test_req_par_030_split_list_part_starting_two_spaces_in_keeps_child_items_under_their_parent() -> None:
    parts = list(_split_lines("- " + "가" * 30 + "\n  - 나\n- 다\n  - 라", 33))
    assert len(parts) == 2
    assert list_item_depths(parts[1]) == [(1, "나"), (1, "다"), (2, "라")]


def test_req_par_030_split_part_that_was_a_code_block_keeps_child_items_under_their_parent() -> None:
    lines = ["- " + "가" * 50, " " * 12 + "- 깊은", " " * 8 + "- 얕은", " " * 10 + "- 얕은 자식"]
    parts = list(_split_lines("\n".join(lines), 60))
    assert len(parts) == 2
    assert list_item_depths(parts[1]) == [(1, "깊은"), (1, "얕은"), (2, "얕은 자식")]


def test_req_par_031_split_table_repeats_the_header_row() -> None:
    rows = "\n".join(f"| 칸{i} | 값{i} |" for i in range(200))
    canonical = api.parse(
        f"머리 앞\n\n<table>\n</table>\n\n| 이름 | 값 |\n| --- | --- |\n{rows}\n".encode(), filename="a.md"
    )
    chunks = [c for c in api.chunk(canonical, ceiling=300, context_header=False) if c["role"] == "table"]
    assert len(chunks) > 1
    assert all(
        str(c["text"]).startswith("| 이름 | 값 |\n| --- | --- |\n") or "이름" in str(c["text"]).split("\n")[0]
        for c in chunks
    )
    joined = "\n".join(str(c["text"]) for c in chunks)
    assert all(f"칸{i} " in joined for i in range(200))


def test_req_par_032_context_header_has_title_and_section_path_and_can_be_turned_off() -> None:
    canonical = api.parse("# 큰 제목\n\n## 작은 제목\n\n본문\n".encode(), filename="a.md")
    with_header = api.chunk(canonical)
    assert "큰 제목 > 작은 제목" in str(with_header[-1]["text"]) or with_header[0]["section_path"]
    without = api.chunk(canonical, context_header=False)
    assert not str(without[0]["text"]).startswith("큰 제목 >")


def canonical_with_endnote(note_kind: Kind) -> Canonical:
    def element(kind: Kind, element_id: str, text: str | None = None, **fields: Any) -> Element:
        return Element(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)

    body = (
        element(Kind.HEADING, "s0.p0", "기하", heading=HeadingInfo(1, HeadingSource.OUTLINE_LEVEL)),
        element(Kind.PARAGRAPH, "s0.p1", "기하 문항의 짧은 본문"),
    )
    note = element(note_kind, "s0.p1.c0", children=(element(Kind.PARAGRAPH, "s0.p1.c0/p0", "공통 문항의 풀이"),))
    return Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        Metadata(),
        Document(body, (), (note,), (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
        pages=(),
    )


@pytest.mark.parametrize("note_kind", [Kind.FOOTNOTE, Kind.ENDNOTE])
def test_req_par_034_note_definitions_after_body_do_not_inherit_last_section_path(note_kind: Kind) -> None:
    # 형식에 기대지 않고 정본을 직접 만든다. 작은 절끼리 합치는 상한 안이어도 각주·미주 묶음은 본문 절과 합치지 않는다.
    chunks = api.chunk(canonical_with_endnote(note_kind), context_header=False)

    assert [(c["role"], c["section_path"], c["heading_text"]) for c in chunks] == [
        ("body", ["기하"], "기하"),
        ("note", [], ""),
    ]
    assert "공통 문항의 풀이" in str(chunks[1]["text"]) and "공통 문항의 풀이" not in str(chunks[0]["text"])


@pytest.mark.parametrize("relative", [*SAMPLES, *FIDELITY_SAMPLES])
@pytest.mark.corpus
def test_req_par_033_body_letters_are_in_exactly_one_chunk(relative: str) -> None:
    canonical = canonical_of(relative)
    chunks = api.chunk(canonical, context_header=False)
    found: Counter[str] = Counter()
    for item in chunks:
        found.update(letters_in_markdown(str(item["text"])))
    wanted = body_letters(canonical) - typed_dash_markers(canonical) + allowed_extra_letters(canonical, 1200)
    assert (wanted - found) == Counter()
    assert (found - wanted) == Counter()


@pytest.mark.corpus
def test_req_par_034_chunks_pass_the_published_schema_and_have_unique_ids() -> None:
    validator = Draft202012Validator(json.loads((SPEC / "chunk.schema.json").read_text(encoding="utf-8")))
    for relative in SAMPLES:
        chunks = api.chunk(canonical_of(relative), source_name="표본")
        assert [e.message for c in chunks for e in validator.iter_errors(c)] == []
        ids = [c["chunk_id"] for c in chunks]
        assert len(ids) == len(set(ids))
        assert all(str(c["chunk_id"]).startswith(f"{c['doc_id']}:") for c in chunks)
        assert all(c["source_kind"] == "hwp5" and c["source_name"] == "표본" for c in chunks)


@pytest.mark.corpus
def test_req_par_034_pages_and_reading_order_come_from_the_elements() -> None:
    canonical = canonical_of(SAMPLES[2])
    chunks = api.chunk(canonical)
    pages = {e.id: [a.page for a in e.anchors if a.boxes] for e in iter_all_elements(canonical.document)}
    for item in chunks:
        wanted = [page for i in item["element_ids"] for page in pages[i]]  # type: ignore[union-attr]
        assert (item["page_start"], item["page_end"]) == (min(wanted), max(wanted))
    orders = [c["reading_order_start"] for c in chunks if c["role"] != "note"]
    assert orders == sorted(orders)  # type: ignore[type-var]


def test_req_par_035_key_value_uses_header_path_and_cell_value() -> None:
    canonical = api.parse(
        "<table><tr><th>이름</th><th>값</th></tr><tr><td>가</td><td>1</td></tr></table>".encode(), filename="a.html"
    )
    chunks = api.chunk(canonical, table_format="key_value", context_header=False)
    text = "\n".join(str(c["text"]) for c in chunks)
    assert "이름: 가" in text and "값: 1" in text


def test_req_par_036_merged_value_is_not_copied_to_each_row() -> None:
    table = "<table><tr><td rowspan='3'>같은값</td><td>가</td></tr><tr><td>나</td></tr><tr><td>다</td></tr></table>"
    canonical = api.parse(table.encode(), filename="a.html")
    text = "\n".join(str(c["text"]) for c in api.chunk(canonical, context_header=False))
    assert text.count("같은값") == 1


def test_req_par_037_spec_and_schema_are_published_with_a_version() -> None:
    assert "판 1.0" in (SPEC / "chunk.md").read_text(encoding="utf-8")
    schema = json.loads((SPEC / "chunk.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert "1.0" in schema["$id"]
    documented = (SPEC / "chunk.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in documented for name in schema["required"])


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_link_005_every_chunk_has_boxes_through_locate(relative: str) -> None:
    canonical = canonical_of(relative)
    chunks = api.chunk(canonical)
    no_box = [c["chunk_id"] for c in chunks if not any(locate(canonical, i) for i in c["element_ids"])]  # type: ignore[union-attr]
    assert no_box == []
