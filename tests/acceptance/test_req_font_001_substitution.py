"""REQ-FONT-001·002·003·007·008: 글꼴 대체표와 분류, 글꼴 파일 허용 목록, 글꼴 폴더 전달.

표지(FONT-004 기록 필드), 점수판(FONT-005), 쪽 SVG 내장(FONT-006)은 소유 범위 밖이라 여기서 다루지 않는다.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine import api
from docengine.engines.render import LibreOfficeBackend, RenderFailed
from docengine.fonts import classify, normalized_name, substitution_kind
from docengine.model import FontSubstitution, GlyphRun, iter_draw_items

REPO = Path(__file__).resolve().parents[2]
TABLE = json.loads((REPO / "src" / "docengine" / "fonts" / "substitution.json").read_text("utf-8"))["fonts"]
FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".woff", ".woff2", ".pfb")
#: 측정함: tools/check_office_truth.py 표본(docx·pptx·odt·odp 약 190건)에 나온 글꼴 이름. 평가 묶음의 정답이 없어 이 표본으로 본다.
NAMES_IN_SAMPLES = (
    "Arial", "Times New Roman", "Liberation Serif", "Liberation Sans", "Calibri", "Courier New", "Consolas", "Arial Unicode MS",
    "MS Gothic", "Cambria", "Humnst777 BT", "Humnst777 Lt BT", "Times", "Segoe UI", "DejaVu Sans", "Noto Sans", "Aptos Display",
    "Aptos", "Open Sans", "Khmer UI", "Bookman Old Style", "Cambria Math", "Lucida Sans Unicode", "MinionPro-Regular", "MS Mincho",
    "Helv", "Courier 10 Pitch", "Courier", "Tahoma", "Verdana", "DFKai-SB", "Segoe UI Symbol", "FangSong", "FrankRuehl",
    "Franklin Gothic Book", "Franklin Gothic Medium", "Segoe UI Light", "Calibri Light", "Roboto", "Roboto Light",
)  # fmt: skip


def test_req_font_001_table_covers_names_seen_in_samples() -> None:
    assert [name for name in NAMES_IN_SAMPLES if not classify(name).in_table] == []


def test_req_font_001_every_table_entry_is_complete() -> None:
    for name, entry in TABLE.items():
        assert entry["class"] in ("serif", "sans-serif", "monospace"), name
        assert entry["general"], name


@pytest.mark.parametrize(
    ("name", "font_class", "metric"),
    [("Calibri", "sans-serif", "Carlito"), ("Cambria", "serif", "Caladea"), ("Arial", "sans-serif", "Liberation Sans"),
     ("Times New Roman", "serif", "Liberation Serif"), ("Courier New", "monospace", "Liberation Mono"), ("맑은 고딕", "sans-serif", None),
     ("함초롬바탕", "serif", None), ("Arial,Consolas", "sans-serif", "Liberation Sans")],
)  # fmt: skip
def test_req_font_001_table_gives_class_and_metric_substitute(name: str, font_class: str, metric: str | None) -> None:
    entry = classify(name)
    assert (entry.in_table, entry.font_class, entry.metric_compatible) == (True, font_class, metric)


@pytest.mark.parametrize(
    ("name", "font_class"),
    [("새명조", "serif"), ("우리바탕체", "serif"), ("Some Batang", "serif"), ("Fancy Serif", "serif"), ("Fancy Sans Serif", "sans-serif"),
     ("My Mono", "monospace"), ("이름모름", "sans-serif")],
)  # fmt: skip
def test_req_font_001_unknown_names_are_classified_by_name_rule(name: str, font_class: str) -> None:
    entry = classify(name)
    assert (entry.in_table, entry.font_class) == (False, font_class)


def test_req_font_001_pdf_subset_prefix_and_style_are_ignored() -> None:
    assert normalized_name("ABCDEF+Carlito-Bold") == normalized_name("Carlito")


def test_req_font_004_substitution_kind_follows_fonts_used_in_layout() -> None:
    assert substitution_kind("Calibri", frozenset({"Calibri-Bold"})) is FontSubstitution.ORIGINAL
    assert substitution_kind("Calibri", frozenset({"ABCDEF+Carlito"})) is FontSubstitution.METRIC_COMPATIBLE
    assert substitution_kind("맑은 고딕", frozenset({"NotoSansCJKkr-Regular"})) is FontSubstitution.GENERAL


def test_req_font_002_repository_has_no_font_file_outside_third_party_list() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    fonts = [name for name in tracked if name.lower().endswith(FONT_SUFFIXES)]
    # 지금은 글꼴 파일을 저장소에 넣지 않는다. 넣을 때는 이 시험이 THIRD_PARTY.md의 출처·라이선스 적기를 요구한다.
    third_party = (REPO / "THIRD_PARTY.md").read_text("utf-8") if (REPO / "THIRD_PARTY.md").exists() else ""
    assert [name for name in fonts if Path(name).name not in third_party] == []


def test_req_font_003_font_folder_reaches_libreoffice_through_fontconfig(tmp_path: Path) -> None:
    fonts = tmp_path / "licensed"
    fonts.mkdir()
    proof = tmp_path / "conf.txt"
    script = tmp_path / "fake"
    script.write_text(
        f"#!{sys.executable}\nimport os, shutil\nshutil.copy(os.environ['FONTCONFIG_FILE'], {str(proof)!r})\nraise SystemExit(3)\n"
    )
    script.chmod(0o755)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", fonts, 30.0)
    assert f"<dir>{fonts}</dir>" in proof.read_text("utf-8")
    assert "/etc/fonts/fonts.conf" in proof.read_text("utf-8")


def test_req_font_003_without_font_folder_fontconfig_is_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FONTCONFIG_FILE", raising=False)
    proof = tmp_path / "env.txt"
    script = tmp_path / "fake"
    script.write_text(
        f"#!{sys.executable}\nimport os\nopen({str(proof)!r}, 'w').write(os.environ.get('FONTCONFIG_FILE', 'none'))\nraise SystemExit(3)\n"
    )
    script.chmod(0o755)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(b"x", ".docx", None, 30.0)
    assert proof.read_text() == "none"


CORPUS = corpus_root()


@pytest.mark.corpus
def test_req_font_007_font_folder_does_not_move_hwp_glyph_origins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = CORPUS / "oss/rhwp/KTX.hwp"
    assert sample.is_file(), f"H1 표본 {sample}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다"

    def origins() -> list[tuple[int, str, tuple[float, ...], float]]:
        canonical = api.parse(sample.read_bytes(), filename=sample.name)
        return [
            (page.page, item.text, item.x, item.baseline_y)
            for page in canonical.pages or ()
            for item in iter_draw_items(page.items)
            if isinstance(item, GlyphRun)
        ]

    monkeypatch.delenv("DOCENGINE_FONT_DIR", raising=False)
    without_folder = origins()
    monkeypatch.setenv("DOCENGINE_FONT_DIR", str(tmp_path))
    assert without_folder and origins() == without_folder


IMAGE = os.environ.get("DOCENGINE_TEST_LO_IMAGE")
#: 재배포할 수 없는 글꼴(REQ-FONT-008). 한컴오피스 번들과 Windows 글꼴의 이름이다.
FORBIDDEN_FAMILIES = (
    "HY",
    "Hancom",
    "한컴",
    "HCR",
    "함초롬",
    "Malgun",
    "맑은 고딕",
    "Batang",
    "Gulim",
    "Dotum",
    "Gungsuh",
    "Calibri",
    "Cambria",
    "Arial",
    "Times New Roman",
)


@pytest.mark.skipif(not IMAGE, reason="DOCENGINE_TEST_LO_IMAGE가 있을 때만 실제 컨테이너 이미지를 본다")
def test_req_font_008_container_image_has_no_forbidden_fonts() -> None:
    assert IMAGE is not None
    listed = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", IMAGE, "fc-list", ":", "family"],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    ).stdout
    families = {part.strip() for line in listed.splitlines() for part in line.split(",")}
    assert sorted(family for family in families if family.startswith(FORBIDDEN_FAMILIES)) == []
