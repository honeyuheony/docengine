import hashlib
import io
import struct
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from stress.hostile import (
    build_corrupt_jpeg,
    build_corrupt_png,
    build_cyclic_pdf,
    build_encrypted_ooxml,
    build_huge_png,
    build_many_members_zip,
    build_many_page_pdf,
    build_overlapping_zip_bomb,
    generate_hostile_suite,
)
from stress.inputs import InputSample

from docengine.engines.detect import detect
from docengine.model import FormatCode


def test_overlapping_zip_bomb_is_under_1mib_and_declares_multi_gib() -> None:
    payload = build_overlapping_zip_bomb(
        scaffold=[
            (
                "[Content_Types].xml",
                (
                    b'<Types><Override PartName="/word/document.xml" '
                    b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
                ),
            )
        ],
        bomb_member_name="word/document.xml",
        xml_prefix=b"<w:document><w:t>",
        xml_suffix=b"</w:t></w:document>",
        kernel_mib=128,
        repeat_entries=20,
    )
    assert len(payload) <= 1024 * 1024
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        infos = zf.infolist()
        total_uncompressed = sum(info.file_size for info in infos)
        doc_entries = [info for info in infos if info.filename == "word/document.xml"]
        content_types = zf.read("[Content_Types].xml")
    assert len(doc_entries) == 20
    assert total_uncompressed >= 2 * (1024**3)
    assert b"wordprocessingml.document.main+xml" in content_types


def test_many_members_zip_has_declared_count_and_opens() -> None:
    raw = build_many_members_zip([("a.txt", b"hi")], member_count=70_000)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        assert len(zf.infolist()) == 70_001


def test_huge_png_has_50000px_ihdr_and_small_compressed_size() -> None:
    png = build_huge_png(width=50_000, height=50_000, bit_depth=1)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) <= 1024 * 1024
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (50_000, 50_000)
    assert detect(png, "huge.png").format is FormatCode.IMAGE


def test_many_page_pdf_and_cyclic_pdf_signatures() -> None:
    pdf = build_many_page_pdf(pages=120_000)
    assert pdf.startswith(b"%PDF-")
    assert b"/Count 120000" in pdf
    assert len(pdf) <= 2 * 1024 * 1024
    assert detect(pdf, "many.pdf").format is FormatCode.PDF

    cyclic = build_cyclic_pdf()
    assert cyclic.startswith(b"%PDF-")
    assert b"/Kids [3 0 R 2 0 R]" in cyclic


def test_encrypted_ooxml_is_detected_as_encrypted_docx() -> None:
    raw = build_encrypted_ooxml()
    det = detect(raw, "secret.docx")
    assert det.format is FormatCode.DOCX
    assert det.encrypted is True


def test_corrupt_images_keep_format_signatures() -> None:
    assert detect(build_corrupt_png(), "bad.png").format is FormatCode.IMAGE
    assert detect(build_corrupt_jpeg(), "bad.jpg").format is FormatCode.IMAGE


def test_generate_hostile_suite_covers_all_required_categories_deterministically(tmp_path: Path) -> None:
    seed_dir = tmp_path / "seeds"
    seed_dir.mkdir()
    samples: list[InputSample] = []
    fake_files = {
        "hwp": (".hwp", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 1024),
        "hwpx": (".hwpx", b"PK\x03\x04" + b"\x00" * 200),
        "docx": (".docx", b"PK\x03\x04" + b"\x01" * 200),
        "xlsx": (".xlsx", b"PK\x03\x04" + b"\x02" * 200),
        "pptx": (".pptx", b"PK\x03\x04" + b"\x03" * 200),
        "pdf": (".pdf", b"%PDF-1.4\n" + b"0" * 200),
        "image": (".png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 200),
    }
    for fmt, (ext, content) in fake_files.items():
        p = seed_dir / f"sample{ext}"
        p.write_bytes(content)
        samples.append(InputSample(fmt, f"s:{fmt}", "test", p.name, p, len(content)))

    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"
    # 단위 시험 속도 유지를 위해 규모 매개변수만 작게 주어 전체 생성 경로와 결정성을 검증한다.
    kwargs = {
        "bomb_kernel_mib": 4,
        "bomb_repeats": 4,
        "many_members_count": 200,
        "deep_xml_depth": 500,
        "xlsx_rows": 50,
        "png_dimension": 256,
        "many_pdf_pages": 250,
    }
    cases_a = generate_hostile_suite(out_a, corpus_samples=samples, seed=16, **kwargs)
    cases_b = generate_hostile_suite(out_b, corpus_samples=samples, seed=16, **kwargs)

    assert [c.name for c in cases_a] == [c.name for c in cases_b]
    assert [c.size_bytes for c in cases_a] == [c.size_bytes for c in cases_b]
    # 고정된 ZIP 시각으로 생성하므로 모든 악성 입력의 바이트 해시(SHA-256)도 동일해야 한다.
    assert [hashlib.sha256(c.path.read_bytes()).hexdigest() for c in cases_a] == [
        hashlib.sha256(c.path.read_bytes()).hexdigest() for c in cases_b
    ]

    names = {c.name for c in cases_a}
    for required in (
        "trunc10_hwp",
        "trunc50_pdf",
        "empty_docx",
        "mismatch_pdf_as_docx",
        "zipbomb_docx",
        "zipbomb_xlsx",
        "zipbomb_pptx",
        "zipbomb_hwpx",
        "zipbomb_odt",
        "zipbomb_nested_docx",
        "zipbomb_many_members_docx",
        "xml_billion_laughs_docx",
        "xml_billion_laughs_hwpx",
        "xml_xxe_docx",
        "xml_xxe_hwpx",
        "xml_deep_nested_docx",
        "xlsx_millions_cells",
        "image_huge_png",
        "image_corrupt_png",
        "image_corrupt_jpeg",
        "pdf_many_pages",
        "pdf_cyclic_refs",
        "pdf_corrupt_xref",
        "encrypted_docx",
        "hwp_ole_header_random",
    ):
        assert required in names

    # XXE 파일에 file:///etc/passwd 참조가 실제 들어 있는지 확인
    xxe_case = next(c for c in cases_a if c.name == "xml_xxe_docx")
    with zipfile.ZipFile(xxe_case.path) as zf:
        assert b"file:///etc/passwd" in zf.read("word/document.xml")

    # 0바이트·잘린 파일 크기 확인
    assert next(c for c in cases_a if c.name == "empty_docx").size_bytes == 0
    assert next(c for c in cases_a if c.name == "trunc10_pdf").size_bytes == len(fake_files["pdf"][1]) // 10
    assert (
        next(c for c in cases_a if c.name == "hwp_ole_header_random")
        .path.read_bytes()
        .startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    )
