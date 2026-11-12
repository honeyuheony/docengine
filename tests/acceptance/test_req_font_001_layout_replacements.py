"""REQ-FONT-001: 대체표의 폭 호환 쌍과 docx 글꼴 표의 altName이 조판 백엔드(LibreOffice)의 글꼴 바꾸기 표에 들어간다.

실제 LibreOffice 시험은 DOCENGINE_TEST_LO_COMMAND가 있을 때만 돈다. 그 값은 DOCENGINE_SOFFICE_COMMAND와 같은 틀이다.
"""

import io
import os
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from docengine import api
from docengine.engines.render import LibreOfficeBackend, RenderFailed
from docengine.fonts import layout_replacements

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
REAL_COMMAND = os.environ.get("DOCENGINE_TEST_LO_COMMAND")
needs_real_libreoffice = pytest.mark.skipif(
    not REAL_COMMAND, reason="DOCENGINE_TEST_LO_COMMAND가 있을 때만 실제 LibreOffice로 돈다"
)
#: 1쪽짜리 빈 PDF. 가짜 LibreOffice가 결과로 내놓는다.
EMPTY_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
)


def _docx(font: str, text: str, font_table: str = "") -> bytes:
    run = f'<w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/></w:rPr><w:t>{text}</w:t></w:r>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/fontTable.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="f1" Type="{REL}/fontTable" Target="fontTable.xml"/></Relationships>',
        )
        archive.writestr("word/fontTable.xml", f"<w:fonts {W_NS}>{font_table}</w:fonts>")
        archive.writestr("word/document.xml", f"<w:document {W_NS}><w:body><w:p>{run}</w:p></w:body></w:document>")
    return buffer.getvalue()


def _profile_copying_soffice(folder: Path, exit_code: int) -> tuple[Path, Path]:
    """임시 프로필의 registrymodifications.xcu를 proof로 복사하고, exit_code가 0이면 빈 PDF를 내는 가짜 LibreOffice."""
    proof = folder / "profile.xcu"
    payload = folder / "payload.pdf"
    payload.write_bytes(EMPTY_PDF)
    script = folder / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, shutil, sys, urllib.parse\n"
        "profile = next(a for a in sys.argv if a.startswith('-env:UserInstallation='))\n"
        "root = pathlib.Path(urllib.parse.urlparse(profile.partition('=')[2]).path)\n"
        f"shutil.copy(root / 'user' / 'registrymodifications.xcu', {str(proof)!r})\n"
        f"sys.exit({exit_code}) if {exit_code} else None\n"
        "out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1]); out.mkdir(parents=True, exist_ok=True)\n"
        f"shutil.copy({str(payload)!r}, out / 'input.pdf')\n"
    )
    script.chmod(0o755)
    return script, proof


def _font_pairs(profile: str) -> dict[str, str]:
    root = ElementTree.fromstring(profile)
    pairs: dict[str, str] = {}
    for node in root.iter("node"):
        values = {prop.get("{http://openoffice.org/2001/registry}name"): prop.findtext("value") for prop in node}
        assert values["Always"] == "true"
        pairs[str(values["ReplaceFont"])] = str(values["SubstituteFont"])
    return pairs


def test_req_font_001_table_metric_pairs_reach_libreoffice_profile(tmp_path: Path) -> None:
    script, proof = _profile_copying_soffice(tmp_path, exit_code=3)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", None, 30.0)
    pairs = _font_pairs(proof.read_text("utf-8"))
    assert pairs["Times"] == "Liberation Serif"
    assert pairs["Courier"] == "Liberation Mono"
    assert pairs["Calibri"] == "Carlito"
    assert "Liberation Sans" not in pairs


def test_req_font_001_font_folder_keeps_original_fonts_unreplaced(tmp_path: Path) -> None:
    script, proof = _profile_copying_soffice(tmp_path, exit_code=3)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", tmp_path, 30.0, {"MinionPro-Regular": "Times New Roman"})
    assert _font_pairs(proof.read_text("utf-8")) == {}


def test_req_font_001_fonts_office_does_not_draw_at_same_width_are_left_to_libreoffice() -> None:
    # 한국어판 Windows에 없는 Arial Unicode MS를 Office는 함초롬바탕으로 그렸다(oasis stix 정답). 나머지는 폭이 같은 쌍이 아니다.
    pairs = layout_replacements({})
    assert [
        name for name in ("Arial Unicode MS", "Calibri Light", "Cambria Math", "Helv", "Helvetica") if name in pairs
    ] == []


def test_req_font_001_document_alias_replaces_fonts_missing_on_reference_pc() -> None:
    pairs = layout_replacements({"MinionPro-Regular": "Times New Roman", "Courier 10 Pitch": "Courier New"})
    assert pairs["MinionPro-Regular"] == "Liberation Serif"
    assert pairs["Courier 10 Pitch"] == "Liberation Mono"


def test_req_font_001_document_alias_without_reference_pc_evidence_changes_nothing() -> None:
    # 근거 없는 글꼴은 병합 직후처럼 LibreOffice에 맡긴다. Arial Narrow·Trebuchet MS는 정답 PC에 있을 수 있는 글꼴이다.
    aliases = {
        "Arial Narrow": "Arial",
        "Trebuchet MS": "Arial",
        "맑은 고딕": "Malgun Gothic",
        "Zqx Invented Face": "Times New Roman",
    }
    assert layout_replacements(aliases) == layout_replacements({})


def test_req_font_001_document_alias_does_not_replace_installed_windows_fonts() -> None:
    # Word는 글꼴이 있으면 altName을 쓰지 않는다. oasis sarif 정답은 Segoe UI(altName Arial)를 Segoe UI로 그렸다.
    pairs = layout_replacements({"Segoe UI": "Arial", "MS Mincho": "Calibri", "Arial": "Comic Sans MS"})
    assert "Segoe UI" not in pairs
    assert "MS Mincho" not in pairs
    assert pairs["Arial"] == "Liberation Sans"


def test_req_font_001_document_alias_with_markup_stays_well_formed(tmp_path: Path) -> None:
    script, proof = _profile_copying_soffice(tmp_path, exit_code=3)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", None, 30.0, {"MinionPro-Regular": '</value>x<&"'})
    assert _font_pairs(proof.read_text("utf-8"))["MinionPro-Regular"] == '</value>x<&"'


def test_req_font_001_docx_font_table_alt_name_reaches_libreoffice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script, proof = _profile_copying_soffice(tmp_path, exit_code=0)
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", str(script))
    monkeypatch.delenv("DOCENGINE_FONT_DIR", raising=False)
    font_table = '<w:font w:name="MinionPro-Regular"><w:altName w:val="Times New Roman"/></w:font>'
    api.parse(_docx("MinionPro-Regular", "Words", font_table), filename="a.docx")
    assert _font_pairs(proof.read_text("utf-8"))["MinionPro-Regular"] == "Liberation Serif"


def _pdf_fonts(source: bytes, aliases: dict[str, str] | None = None) -> set[str]:
    assert REAL_COMMAND is not None
    backend = LibreOfficeBackend(REAL_COMMAND)
    output = (
        backend.render(source, ".docx", None, 120.0)
        if aliases is None
        else backend.render(source, ".docx", None, 120.0, aliases)
    )
    pdf = output.pdf
    return {re.sub(rb"^[A-Z]{6}\+", b"", name).decode() for name in re.findall(rb"/BaseFont\s*/([^\s/>]+)", pdf)}


@needs_real_libreoffice
def test_req_font_001_libreoffice_draws_times_with_its_metric_substitute() -> None:
    # 바꾸기 표 없이는 LibreOffice 26.2.6 이미지가 Times를 Noto Serif로 그렸다(이 시험 문서로 측정함).
    assert "LiberationSerif" in _pdf_fonts(_docx("Times", "Times words"))


@needs_real_libreoffice
def test_req_font_001_libreoffice_follows_docx_alt_name() -> None:
    # altName 없이는 MinionPro-Regular를 Noto Serif로 그렸다(poi bug59058 측정).
    font_table = '<w:font w:name="MinionPro-Regular"><w:altName w:val="Times New Roman"/></w:font>'
    aliases = {"MinionPro-Regular": "Times New Roman"}
    assert "LiberationSerif" in _pdf_fonts(_docx("MinionPro-Regular", "Minion words", font_table), aliases)
