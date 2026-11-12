from docengine.model import Canonical, Kind, iter_all_elements, iter_reading_order


def test_reading_order_is_depth_first_over_body(sample: Canonical) -> None:
    assert [e.id for e in iter_reading_order(sample.document)] == [
        "s0",
        "s0.p0",
        "s0.p1",
        "s0.p2.c0",
        "s0.p2.c0/r0c0",
        "s0.p2.c0/r0c0/p0",
        "s0.p2.c0/r0c1",
        "s0.p2.c0/r0c1/p0",
        "s0.p2.c0/r1c0",
        "s0.p2.c0/r1c0/p0",
        "s0.p2.c0/r1c1",
        "s0.p2.c0/r1c1/p0",
    ]


def test_reading_order_excludes_furniture_and_notes(sample: Canonical) -> None:
    kinds = {e.kind for e in iter_reading_order(sample.document)}
    assert Kind.HEADER not in kinds and Kind.FOOTNOTE not in kinds


def test_all_elements_follow_body_then_furniture_then_notes(sample: Canonical) -> None:
    ids = [e.id for e in iter_all_elements(sample.document)]
    assert ids[-4:] == ["s0.p0.c0", "s0.p0.c0/p0", "s0.p1.c0", "s0.p1.c0/p0"]


def test_sample_ids_equal_source_addresses(sample: Canonical) -> None:
    assert all(e.id == e.source_address for e in iter_all_elements(sample.document))
