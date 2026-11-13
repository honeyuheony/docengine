# docengine 공개 API

`docengine.api`는 공개 함수 17개를 둔다(REQ-API-001). 모든 함수는 타입 힌트를 가지고 패키지는 `py.typed`를 포함한다. 처리에 실패하면 오류 코드(`docengine.errors.ErrorCode`)를 가진 `ParseError`를 올린다. 아래 예제는 시험(`tests/acceptance/test_req_api_001_public_api.py`)이 실행한다. 예제의 `CORPUS`는 시험이 넣어 주는 rea-hwp 말뭉치 폴더다.

| 함수 | 하는 일 |
|---|---|
| `detect(data, filename)` | 파일 서명으로 형식 판별 |
| `parse(source, filename, password, options, images)` | 경로나 바이트를 정본으로. `images`를 주면 그림 바이트를 채운다 |
| `load(path)`, `to_json(canonical)` | 정본 JSON 읽기·쓰기 |
| `render_page(canonical, page, format, images)` | 쪽 SVG(`svg`) 또는 글 층을 얹은 쪽 HTML(`html`) |
| `build_package(canonical, images)`, `open_package(data, key)` | 뷰 패키지 만들기, 읽고 검증하기(키를 주면 풀기) |
| `locate`, `hit_test`, `find_text`, `locate_cell` | 연결 조회 |
| `needs_reprocess(canonical)` | 스키마·결과 판이 지금 판보다 뒤처졌으면 True. 더 새 판의 정본은 False(`docengine.model.versions.needs_reprocess`와 같은 판정) |
| `to_markdown`, `chunk`, `export_docling`, `render_sheet`, `render_thumbnail` | 아직 만들지 않아 `MISSING_COMPONENT`를 올린다(썸네일은 래스터 함수를 주면 만든다) |

## 정본 만들기와 저장

```python
from docengine import api

canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
assert canonical.metadata.format.value == "hwp5"
text = api.to_json(canonical)
assert api.needs_reprocess(canonical) is False
```

## 쪽 보기와 연결 조회

```python
from docengine import api

canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
svg = api.render_page(canonical, 1, "svg")
assert svg.startswith("<svg")
spans = api.find_text(canonical, "연금")
element_id, start, end = spans[0]
boxes = api.locate(canonical, element_id, start, end)
assert boxes and boxes[0][0] >= 1
```

## 뷰 패키지

```python
import io

from docengine import api
from docengine.package import write_tar

images = {}
canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp", images=images)
buffer = io.BytesIO()
write_tar(api.build_package(canonical, images), buffer)
files = dict(api.open_package(buffer.getvalue()))
assert "head.json" in files and "complete.json" in files
```

## 명령줄

- `docengine perf --out <폴더>`: 평가 묶음(`--corpus`, 기본 `h1`)에서 고른 표본으로 성능·서버 지표 TH-51~58을 측정해 `perf.json`을 쓴다. 표본 수(`--samples`), 반복 수(`--repeats`), TH-55 부하 시간(`--load-seconds`, 기본 1800초)과 동시 작업 수(`--concurrency`)를 옵션으로 받고, 문서 폴더는 `REA_HWP_CORPUS`로 준다. `--only TH-57,TH-55`처럼 고른 지표만 측정할 수 있고, 고르지 않은 지표와 실패한 단계의 지표는 unmeasured와 사유로 남는다. 실패한 단계가 있으면 그 단계의 서버 기록을 `--out` 폴더의 `server-logs/` 아래에 남기고 종료 코드 1로 끝난다.
