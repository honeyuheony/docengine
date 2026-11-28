"""조판 백엔드에 넘기는 파생 글꼴(src/docengine/fonts/layout)을 LibreOffice 배포본의 OFL 글꼴에서 만든다.

쓰는 법: uv run --with fonttools==4.69.1 python tools/make_layout_fonts.py <원본 글꼴 폴더> <출력 폴더>
원본 폴더에는 docengine-lo:26.2.6의 /opt/libreoffice26.2/share/fonts/truetype에 든 NotoSans-*.ttf와 LiberationMono-*.ttf를 둔다.
"""

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

#: 라틴·그리스·키릴 문자와 흔한 문장 부호·기호만 남긴다. 나머지 글자는 LibreOffice가 다른 글꼴로 대신 그린다.
UNICODES = (
    "U+0000-024F,U+0250-02FF,U+0300-036F,U+0370-03FF,U+0400-052F,U+1E00-1EFF,"
    "U+2000-206F,U+20A0-20CF,U+2100-214F,U+2150-218F,U+2190-21FF,U+2200-22FF,U+25A0-25FF,U+FB00-FB06"
)
STYLES = ("Regular", "Bold", "Italic", "Bold Italic")


@dataclass(frozen=True)
class Family:
    name: str
    #: 굵기별 원본 파일 이름과 sha256. 다른 판이면 글자 폭이 달라질 수 있어 멈춘다.
    sources: dict[str, tuple[str, str]]
    #: hhea·typo 값(ascent, descent, lineGap)과 usWin 값(ascent, descent). 원본과 같은 단위(unitsPerEm)다.
    hhea: tuple[int, int, int]
    win: tuple[int, int]
    #: 고정폭 글꼴의 새 글자 폭. 이 값이 있으면 모든 글자의 모양과 폭을 가로로 같은 비율만큼 줄인다.
    advance: int | None = None


FAMILIES = (
    # 정답 PC(Windows 11, Word 16)가 Humnst777 Lt BT 대신 쓴 Sans Serif Collection. 라틴 글자 폭과 PANOSE가 Noto Sans 2.015와 같고
    # 세로 값만 다르다(정답 PDF에 든 부분 글꼴의 hhea 1621/-1030, 1000 단위). Word는 hhea 높이로 줄을 놓고 LibreOffice는 usWin 값을 쓰므로 둘을 같게 둔다.
    Family(
        "Docengine Tall Sans",
        {
            "Regular": ("NotoSans-Regular.ttf", "f5f552c8c5edb61fe6efb824baf4d4de47b1a8689ab4925ff43f7bd6a4ebece5"),
            "Bold": ("NotoSans-Bold.ttf", "3a08a47daa00cade516425c15c57615aef2fd418ec9811a7b9f465088f92cc05"),
            "Italic": ("NotoSans-Italic.ttf", "126522ae1bb9cd92120287fc47dfc74ef981e73931d93e52c565fb7e09b2d74a"),
            "Bold Italic": (
                "NotoSans-BoldItalic.ttf",
                "2e34b41a4b9c234b1be7dff6d06cba18811ecb694b41350873edf0ec16a0f0fa",
            ),
        },
        hhea=(1621, -1030, 0),
        win=(1621, 1030),
    ),
    # 정답 PC에 있는 Consolas. 모든 글자 폭이 1126(2048 단위)이고 세로 값이 hhea 1521/-527/350, usWin 1884/514다(oasis stix 정답 PDF의 부분 글꼴로 측정함).
    # Liberation Mono 2.1.5(폭 1229)를 가로로 1126/1229배 줄인다.
    Family(
        "Docengine Narrow Mono",
        {
            "Regular": (
                "LiberationMono-Regular.ttf",
                "f2b83c763e8afd21709333370bed4774337fae82267937e2b5aea7e2fbd922c1",
            ),
            "Bold": ("LiberationMono-Bold.ttf", "bd62a0672d0b9b6710b01df434c80ad54fa5f0835207eb7b17b7a761463067bb"),
            "Italic": ("LiberationMono-Italic.ttf", "605c01c711b44480a7508d349dfbf3264e81fa43d69e61cfa7d10b86e764c4d1"),
            "Bold Italic": (
                "LiberationMono-BoldItalic.ttf",
                "79451f3c09fe25116098853b7a2ca6e2436220ccc11af022979adbcf195be130",
            ),
        },
        hhea=(1521, -527, 350),
        win=(1884, 514),
        advance=1126,
    ),
)


def _subset(font: TTFont, drop_positioning: bool) -> None:
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.notdef_outline = True
    # 조판은 PDF로만 나가므로 화면 힌팅이 필요 없다. 글자 폭(hmtx)은 그대로 남는다.
    options.hinting = False
    if drop_positioning:
        # 가로로 줄이면 GPOS의 결합 부호 위치가 맞지 않으므로 뺀다. LibreOffice가 부호를 기본 위치에 둔다.
        options.drop_tables += ["GPOS"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=subset.parse_unicodes(UNICODES))
    subsetter.subset(font)


def _narrow(font: TTFont, advance: int) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    widths = {width for width, _ in hmtx.metrics.values() if width}
    if len(widths) != 1:
        raise ValueError(f"고정폭 글꼴이 아니다: 글자 폭 {sorted(widths)}")
    scale = advance / widths.pop()
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.isComposite():
            for component in glyph.components:
                component.x = round(component.x * scale)
        elif glyph.numberOfContours > 0:
            glyph.coordinates.scale((scale, 1))
            glyph.coordinates.toInt()
        glyph.recalcBounds(glyf)
        width, _ = hmtx.metrics[name]
        hmtx.metrics[name] = (advance if width else 0, glyph.xMin if glyph.numberOfContours else 0)
    font["OS/2"].xAvgCharWidth = advance


def derive(family: Family, style: str, source: Path, output: Path) -> Path:
    font = TTFont(source)
    _subset(font, drop_positioning=family.advance is not None)
    if family.advance is not None:
        _narrow(font, family.advance)
    hhea, os2 = font["hhea"], font["OS/2"]
    hhea.ascent, hhea.descent, hhea.lineGap = family.hhea
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = family.hhea
    os2.usWinAscent, os2.usWinDescent = family.win
    # Noto는 Google, Liberation은 Red Hat의 상표이고 Liberation은 OFL 예약 이름이라서 이름을 바꾼다(OFL 3조·5조).
    postscript = f"{family.name.replace(' ', '')}-{style.replace(' ', '')}"
    full = family.name if style == "Regular" else f"{family.name} {style}"
    names = {1: family.name, 3: postscript, 4: full, 6: postscript, 16: family.name, 17: style}
    table = font["name"]
    for record in table.names:
        if record.nameID in names:
            record.string = names[record.nameID]
    table.names = [record for record in table.names if record.nameID != 7]
    target = output / f"{postscript}.ttf"
    font.save(target)
    return target


def main() -> int:
    source_dir, output = Path(sys.argv[1]), Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    for family in FAMILIES:
        for style in STYLES:
            name, digest = family.sources[style]
            path = source_dir / name
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != digest:
                print(f"{path}의 sha256이 {actual}로 기대값 {digest}와 다르다. 원본 판을 확인한다.", file=sys.stderr)
                return 2
            target = derive(family, style, path, output)
            print(target, target.stat().st_size, hashlib.sha256(target.read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
