import pytest

from docengine.model import address


def test_section_paragraph_control_cell_paragraph_matches_section_4_3_example() -> None:
    control = address.hwp_control(address.hwp_paragraph(0, 12), 1)
    assert address.hwp_inner_paragraph(address.hwp_cell(control, 2, 3), 0) == "s0.p12.c1/r2c3/p0"


def test_section_address() -> None:
    assert address.hwp_section(3) == "s3"


def test_nested_table_in_cell_extends_parent_address() -> None:
    outer = address.hwp_inner_paragraph(address.hwp_cell("s0.p12.c1", 2, 3), 0)
    inner = address.hwp_inner_paragraph(address.hwp_cell(address.hwp_control(outer, 0), 0, 1), 4)
    assert inner == "s0.p12.c1/r2c3/p0.c0/r0c1/p4"


def test_text_box_paragraph_has_no_cell_segment() -> None:
    assert address.hwp_inner_paragraph(address.hwp_control("s1.p2", 0), 1) == "s1.p2.c0/p1"


def test_page_block_matches_section_4_3_example() -> None:
    assert address.page_block(4, 17) == "pg4.b17"


@pytest.mark.parametrize("bad", [-1])
def test_negative_index_is_rejected(bad: int) -> None:
    with pytest.raises(ValueError, match="0 이상"):
        address.hwp_paragraph(0, bad)
    with pytest.raises(ValueError, match="0 이상"):
        address.page_block(bad, 0)


@pytest.mark.parametrize(
    "text",
    ["s0", "s0.p12", "s0.p12.c1", "s0.p12.c1/r2c3", "s0.p12.c1/r2c3/p0", "s0.p12.c1/r2c3/p0.c0/r0c1/p4", "s1.p2.c0/p1"],
)
def test_hwp_addresses_are_recognised(text: str) -> None:
    assert address.is_hwp_address(text)


@pytest.mark.parametrize("text", ["", "s0.", "p12", "s0.p12/r2c3", "s0.p12.c1/r2", "pg4.b17", "s01", "decoration"])
def test_non_hwp_addresses_are_rejected(text: str) -> None:
    assert not address.is_hwp_address(text)
