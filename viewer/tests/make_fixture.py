"""뷰어 시험용 패키지를 만든다: 평문(plain), 암호화(enc), 쪽 파일 하나를 바꾼 것(bad), 흐름 보기(flow, grid). 말뭉치 문서는 저장소에 넣지 않는다.

사용: uv run python tests/make_fixture.py <출력 폴더>. 표준 출력에 시험이 쓸 값(JSON)을 낸다.
"""

import dataclasses
import io
import json
import os
import sys
import zipfile
from pathlib import Path

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import convert
from docengine.package import build_package, encrypt_package

DOCUMENT = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
KEY = bytes(range(32))
#: 열 폭을 정한 시트 하나짜리 xlsx. 흐름 보기 표가 칸마다 style 속성(열 폭)을 단다.
XLSX_PARTS = {
    "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>",
    "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>",
    "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="표" sheetId="1" r:id="rId1"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
    'Target="worksheets/sheet1.xml"/></Relationships>',
    "xl/worksheets/sheet1.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<cols><col min="1" max="1" width="30" customWidth="1"/></cols><sheetData><row r="1" ht="30" customHeight="1">'
    '<c r="A1" t="inlineStr"><is><t>격자 칸 글</t></is></c></row></sheetData></worksheet>',
}


def write(folder: Path, files: list[tuple[str, bytes]]) -> None:
    for name, data in files:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main() -> int:
    out = Path(sys.argv[1])
    corpus = os.environ.get("REA_HWP_CORPUS")
    if not corpus:
        raise SystemExit("REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다")
    conversion = convert((Path(corpus) / DOCUMENT).read_bytes())
    files = build_package(conversion.canonical, conversion.images)
    write(out / "plain", files)
    write(out / "enc", encrypt_package(files, KEY))
    write(out / "bad", [(n, d.replace(b"#ffffff", b"#fffffe", 1) if n == "pages/0001.svg" else d) for n, d in files])
    flow = run("# 흐름 제목\n\n흐름 본문 글\n".encode(), "a.md", EngineOptions()).result()
    write(out / "flow", build_package(flow, {}))
    workbook = io.BytesIO()
    with zipfile.ZipFile(workbook, "w") as archive:
        for name, text in XLSX_PARTS.items():
            archive.writestr(name, text)
    # 조판 백엔드가 있는 기계에서도 쪽 없는 흐름 보기가 되게 쪽 모델을 뺀다.
    grid = dataclasses.replace(run(workbook.getvalue(), "a.xlsx", EngineOptions()).result(), pages=None)
    write(out / "grid", build_package(grid, {}))
    spans = json.loads(dict(files)["text/0001.json"])["spans"]
    target = next(s for s in spans if len(s["text"].strip()) >= 4)
    page_count = len(conversion.canonical.pages or ())
    print(json.dumps({"eid": target["eid"], "off": target["off"], "term": target["text"].strip()[:4], "key": KEY.hex(), "pages": page_count}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
