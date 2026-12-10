"""REQ-FONT-001: 대체표의 폭 호환 쌍과 docx 글꼴 표의 altName이 조판 백엔드(LibreOffice)의 글꼴 바꾸기 표에 들어간다.

실제 LibreOffice 시험은 DOCENGINE_TEST_LO_COMMAND가 있을 때만 돈다. 그 값은 DOCENGINE_SOFFICE_COMMAND와 같은 틀이다.
"""

import io
import itertools
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from docengine import api, fonts
from docengine.engines.render import LibreOfficeBackend, RenderFailed, render_first_working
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
    assert [name for name in ("Arial Unicode MS", "Cambria Math", "Helv", "Helvetica") if name in pairs] == []


def test_req_font_001_calibri_light_gets_nearest_width_carlito() -> None:
    # 정답 PDF 세 문서의 Calibri Light 179자 너비 비율 중앙값: Carlito 1.011, LibreOffice가 대신 쓰던 DejaVu Sans 1.222(pptxview14 측정).
    assert layout_replacements({}).get("Calibri Light") == "Carlito"


def test_req_font_001_near_width_and_same_width_fonts_are_replaced_but_missing_fonts_are_not() -> None:
    # near_width는 폭이 같다고 보장하지 않을 뿐 same_width와 똑같이 바꾸기 표에 넣는다. missing은 docx altName이 있을 때만 바꾼다.
    table = json.loads(Path(fonts.__file__).with_name("substitution.json").read_text("utf-8"))["fonts"]
    pairs = layout_replacements({})
    by_kind: dict[str, set[bool]] = {}
    for name, entry in table.items():
        if entry.get("reference_pc") and entry["metric_compatible"] and not entry.get("reference_layout"):
            by_kind.setdefault(entry["reference_pc"], set()).add(pairs.get(name) == entry["metric_compatible"])
    assert by_kind == {"same_width": {True}, "near_width": {True}, "missing": {False}}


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
def test_req_font_001_libreoffice_draws_calibri_light_with_carlito() -> None:
    # 바꾸기 표 없이는 LibreOffice 26.2.6 이미지가 이 시험 문서의 Calibri Light를 Noto Serif로 그렸다(측정함).
    assert "Carlito" in _pdf_fonts(_docx("Calibri Light", "Light words"))


@needs_real_libreoffice
def test_req_font_001_libreoffice_follows_docx_alt_name() -> None:
    # altName 없이는 MinionPro-Regular를 Noto Serif로 그렸다(poi bug59058 측정).
    font_table = '<w:font w:name="MinionPro-Regular"><w:altName w:val="Times New Roman"/></w:font>'
    aliases = {"MinionPro-Regular": "Times New Roman"}
    assert "LiberationSerif" in _pdf_fonts(_docx("MinionPro-Regular", "Minion words", font_table), aliases)


def test_req_font_001_font_missing_on_reference_pc_gets_the_font_matching_its_office_drawing() -> None:
    # 정답 PC의 Word는 Humnst777 Lt BT를 Sans Serif Collection(라틴 폭은 Noto Sans, 줄 높이 2.651em)으로 그렸다(govuk financial_close·Annex 정답).
    pairs = layout_replacements({})
    assert pairs.get("Humnst777 Lt BT") == "Docengine Tall Sans"
    assert "Humnst777 BT" not in pairs


def _fonts_listing_soffice(folder: Path) -> tuple[Path, Path]:
    """임시 프로필 user/fonts의 파일 이름을 proof에 적고 실패로 끝나는 가짜 LibreOffice."""
    proof = folder / "fonts.txt"
    script = folder / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys, urllib.parse\n"
        "profile = next(a for a in sys.argv if a.startswith('-env:UserInstallation='))\n"
        "fonts = pathlib.Path(urllib.parse.urlparse(profile.partition('=')[2]).path) / 'user' / 'fonts'\n"
        f"pathlib.Path({str(proof)!r}).write_text('\\n'.join(sorted(p.name for p in fonts.iterdir())) if fonts.is_dir() else '')\n"
        "sys.exit(3)\n"
    )
    script.chmod(0o755)
    return script, proof


def test_req_font_001_layout_fonts_reach_libreoffice_profile(tmp_path: Path) -> None:
    script, proof = _fonts_listing_soffice(tmp_path)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", None, 30.0)
    assert proof.read_text("utf-8").split("\n") == [
        "DocengineNarrowMono-Bold.ttf",
        "DocengineNarrowMono-BoldItalic.ttf",
        "DocengineNarrowMono-Italic.ttf",
        "DocengineNarrowMono-Regular.ttf",
        "DocengineTallSans-Bold.ttf",
        "DocengineTallSans-BoldItalic.ttf",
        "DocengineTallSans-Italic.ttf",
        "DocengineTallSans-Regular.ttf",
    ]


def test_req_font_001_font_folder_keeps_layout_fonts_out_of_libreoffice_profile(tmp_path: Path) -> None:
    script, proof = _fonts_listing_soffice(tmp_path)
    fonts = tmp_path / "licensed"
    fonts.mkdir()
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", fonts, 30.0)
    assert proof.read_text("utf-8") == ""


def test_req_font_001_font_dir_variable_reaches_libreoffice_instead_of_layout_fonts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fonts = tmp_path / "licensed"
    fonts.mkdir()
    proof = tmp_path / "proof.txt"
    script = tmp_path / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys, urllib.parse\n"
        "profile = next(a for a in sys.argv if a.startswith('-env:UserInstallation='))\n"
        "user = pathlib.Path(urllib.parse.urlparse(profile.partition('=')[2]).path) / 'user'\n"
        "listed = sorted(p.name for p in (user / 'fonts').iterdir()) if (user / 'fonts').is_dir() else []\n"
        "config = pathlib.Path(os.environ['FONTCONFIG_FILE']).read_text() if 'FONTCONFIG_FILE' in os.environ else ''\n"
        f"pathlib.Path({str(proof)!r}).write_text(json.dumps([listed, config, (user / 'registrymodifications.xcu').read_text()]))\n"
        "sys.exit(3)\n"
    )
    script.chmod(0o755)
    monkeypatch.delenv("FONTCONFIG_FILE", raising=False)
    monkeypatch.setenv("DOCENGINE_FONT_DIR", str(fonts))
    output, failures = render_first_working(
        [LibreOfficeBackend(str(script))], b"x", ".docx", 30.0, {"Consolas": "Consolas"}
    )
    listed, config, profile = json.loads(proof.read_text("utf-8"))
    assert (output, len(failures)) == (None, 1)
    assert listed == []
    assert f"<dir>{fonts}</dir>" in config
    assert _font_pairs(profile) == {}


@needs_real_libreoffice
def test_req_font_001_libreoffice_spaces_lines_like_office_for_humnst777_light() -> None:
    import pymupdf  # type: ignore[import-untyped]

    assert REAL_COMMAND is not None
    words = " ".join(["validation"] * 60)
    pdf = LibreOfficeBackend(REAL_COMMAND).render(_docx("Humnst777 Lt BT", words), ".docx", None, 120.0).pdf
    page = pymupdf.open(stream=pdf, filetype="pdf")[0]
    spans = [line["spans"][0] for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
    # span의 글꼴 이름은 pymupdf가 줄이므로 쪽 자원의 BaseFont로 본다.
    assert {re.sub(r"^[A-Z]{6}\+", "", font[3]) for font in page.get_fonts()} == {"DocengineTallSans-Regular"}
    # 정답 PDF에서 10pt 글줄이 26.4pt 간격이었다(Sans Serif Collection hhea 1621+1030, 1000 단위). 바꾸기 전에는 이 문서를 Noto Serif로 그렸다.
    pitches = {round((b["origin"][1] - a["origin"][1]) / a["size"], 2) for a, b in itertools.pairwise(spans)}
    assert pitches == {2.65}


def test_req_font_001_consolas_gets_a_monospace_font_of_the_same_width() -> None:
    # 정답 PC에 있는 Consolas(모든 글자 폭 1126/2048em)를 LibreOffice는 비례 폭 Noto Sans로 그렸다(oasis stix·taxii).
    assert layout_replacements({}).get("Consolas") == "Docengine Narrow Mono"


@needs_real_libreoffice
def test_req_font_001_libreoffice_draws_consolas_at_its_width() -> None:
    import pymupdf

    assert REAL_COMMAND is not None
    pdf = LibreOfficeBackend(REAL_COMMAND).render(_docx("Consolas", "il" * 20), ".docx", None, 120.0).pdf
    page = pymupdf.open(stream=pdf, filetype="pdf")[0]
    assert {re.sub(r"^[A-Z]{6}\+", "", font[3]) for font in page.get_fonts()} == {"DocengineNarrowMono-Regular"}
    chars = [
        (char["origin"][0], span["size"])
        for block in page.get_text("rawdict")["blocks"]
        for line in block["lines"]
        for span in line["spans"]
        for char in span["chars"]
    ]
    # Consolas의 글자 폭은 1126/2048em이다. LibreOffice가 글자 위치를 1/20pt 격자에 놓으므로 줄 전체의 평균 폭으로 본다.
    (first, size), (last, _) = chars[0], chars[-1]
    assert abs((last - first) / (len(chars) - 1) / size - 1126 / 2048) < 0.002
