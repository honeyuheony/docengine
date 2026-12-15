# mission-13 corpus18 노드: 말뭉치 패키지 바이트 비교(120df55 대비, LibreOffice 있음·없음)

이 문서는 mission-13의 `corpus18` 노드(브랜치 `mission/corpus18`, 출발 커밋 develop `01a47e3`)에서 18차 변경(흐름 보기 그림, 흐름 보기 스타일과 시트 탭, 문서별 화면 서명, 기본 뷰어)을 합친 develop 서버의 패키지 응답이 0.0.4(develop `120df55`)의 응답과 바이트가 같은지 말뭉치로 비교한 결과를 기록합니다. 이 노드는 코드를 고치지 않았고, 이 문서 하나만 커밋합니다.

## 1. 결론

develop `01a47e3` 서버로 기준 수집(base18)과 같은 표본을 LibreOffice 있음 조건 1,299건, 조판기를 끈 조건 495건으로 받아 문서마다 120df55의 tar와 tar 헤더 필드, 항목 이름·차례, 페이로드, 패딩, 끝 블록까지 비교했습니다.

- LibreOffice 있음: 1,234건은 계약이 허용한 차이만 있었고, 61건은 두 커밋이 같은 상태 코드·오류 코드로 실패했으며, 허용 밖 차이는 4건이었습니다. 4건은 모두 변환할 때의 시각을 쪽 글로 담는 오피스 문서(`customIndexedColors.xlsx`, `numfmt.pptx`가 두 묶음에 하나씩)입니다. 같은 커밋으로 다시 받아도 시각 글만 달라지고, 120df55로 같은 시간대(UTC 오후)에 다시 받으면 시각 숫자 말고는 같았습니다.
- 조판기 끔(`DOCENGINE_OFFICE_RENDERER=none`): 230건은 허용 차이만, 26건은 같은 실패, 239건은 정본 `warnings`의 RENDER_DEGRADED 경고 문구 하나만 달랐습니다. 기준 수집은 soffice가 없는 서버였고 이번 조건은 조판기를 끈 서버라서 경고 문구가 다릅니다. develop 서버를 기준 수집과 같은 soffice 없는 환경으로 한 번 더 띄워 받았더니 495건 가운데 469건이 허용 차이만, 26건이 같은 실패였고 허용 밖 차이는 0건이었습니다.
- hwp 5.0 546건과 PDF 200건은 쪽 SVG·글 층·그림·`search.json`이 모두 바이트로 같았고 `view_signature`는 모두 `pm1:vo1`이었습니다(계약 C0-3).
- ppt 2건의 정본 그림 요소에 `image_ref`가 붙은 것을 찾아 지휘자에게 알렸고, 지휘자가 계약 C0-2에 doc·ppt를 더해 허용 차이(계약 보완)로 정했습니다. `image_ref`를 걷으면 두 문서의 정본은 120df55와 바이트가 같습니다.

이번 변경 때문에 생긴 허용 밖 차이는 찾지 못했습니다.

## 2. 비교 기준

18차 계약 C0-2는 0.0.4(120df55)와 비교한 허용 차이를 아래로 한정하고, 나머지는 바이트가 같아야 한다고 정합니다.

1. 모든 형식: 정본(`canonical.json`)과 `head.json`의 `schema_version`이 `1.2`, `parse_signature`가 `s1.2`로 시작합니다. 그 때문에 두 파일의 바이트와 `complete.json`의 해당 해시가 바뀝니다.
2. 쪽 모델이 없는 문서(hwpx, txt·md·html·csv, 조판기가 없거나 실패한 오피스 문서)와 xlsx·ods: `flow.html`의 마크업이 바뀌고, 새 항목 `flow.css`와 흐름 보기 그림(`images/<SHA-256>.<확장자>`)이 들어가며, `complete.json`에 `flow_images` 키가 생기고 `files`가 그만큼 바뀝니다. `head.json`의 `view_signature`에는 흐름 보기 판 접미사 `:fl2`가 붙습니다. xlsx·ods는 쪽이 있어도 시트 탭 흐름 보기를 함께 담습니다.
3. LibreOffice 조판을 거친 오피스 문서: `view_signature`에 `:lo26.2`(실제로 실행한 LibreOffice의 주·부 판) 접미사가 붙습니다.
4. hwpx·docx·pptx·odt·odp의 정본, 그리고 LibreOffice로 docx·pptx로 바꿔 같은 엔진이 읽는 doc·ppt의 정본: 그림 요소의 `image_ref`(그림 원본 바이트의 SHA-256). doc·ppt는 이 노드가 찾은 뒤 지휘자가 승인해 더한 항목입니다.
5. LibreOffice 쪽 변환이 중간에 실패해 흐름 보기로 내려간 오피스 문서의 정본 `engine_log`에 `layout_backend` 항목.

계약 C0-3은 hwp 5.0·PDF·이미지 형식의 쪽 SVG·글 층(`text/*.json`)·그림·`search.json`이 0.0.4와 바이트가 같고 `view_signature`가 `pm1:vo1`이어야 한다고 정합니다. 계약 C0-4는 흐름 보기에 원문의 스크립트·이벤트 속성·외부 주소를 내지 않고, `img src`는 패키지 안의 `images/<64자리 16진>.<확장자>`만 쓴다고 정합니다.

### 2.1 비교 방법

비교 스크립트 `data/mission18/corpus/compare.py`(17차 비교 스크립트를 18차 허용 차이에 맞게 고친 것)는 문서마다 아래 순서로 판정합니다.

- 두 커밋의 `results.jsonl`에서 같은 `doc_id`를 짝짓고, 디스크의 tar SHA-256이 `results.jsonl`의 `tar_sha256`과 같은지 먼저 확인합니다.
- 어느 한쪽이라도 200이 아니면 상태 코드와 오류 코드(`error`)를 비교합니다. 같으면 「실패」, 다르면 「차이」로 셉니다.
- 둘 다 200이면 tar를 512바이트 블록 단위로 직접 나눠 항목마다 헤더 512바이트, 페이로드, 패딩, 끝 블록을 얻습니다.
- 기준 항목 차례에 허용된 새 항목만 끼운 기대 차례를 만들고 대상 차례와 비교합니다. `flow.css`는 `flow.html` 바로 뒤, 흐름 보기 그림은 `search.json` 바로 앞, xlsx·ods에서 새로 생긴 `flow.html`은 글 층 뒤 `search.json` 앞입니다. 그 밖의 항목이 더해지거나 빠지거나 차례가 바뀌면 「차이」입니다.
- 항목별 판정 규칙은 아래와 같습니다.
  - `head.json`: `schema_version`·`parse_signature`·`view_signature` 세 값이 기대값과 같아야 하고, 기준 JSON에 세 값만 바꿔 패키지와 같은 직렬화(`sort_keys`, 공백 없는 구분자, `ensure_ascii=False`)로 다시 쓰면 대상 바이트와 같아야 합니다. 기대 `view_signature`는 `pm1:vo1`에 `flow.html`이 있으면 `:fl2`, 쪽이 있는 오피스 문서이고 서버가 LibreOffice를 쓰면 `:lo26.2`를 붙인 값입니다.
  - `canonical.json`: 대상 정본에서 `schema_version`을 기준 값으로 되돌리고, 2절 4항의 형식이면 모든 `image_ref` 키를, 쪽이 없는 오피스 문서이면 `engine_log`에 새로 생긴 `layout_backend` 항목만 걷어 낸 뒤 같은 직렬화로 쓰면 기준 바이트와 같아야 합니다. 그 밖의 형식에서 `image_ref`가 보이면 「차이」입니다.
  - `complete.json`: `files`는 대상 tar 항목의 실제 SHA-256과 같아야 하고, `flow_images`는 `flow.html`이 있을 때만 있으며 `flow.html`의 `<img src>`를 처음 나온 차례로 겹치지 않게 적은 목록과 같아야 합니다. 나머지 키(`page_count`, `toc`, `page_sizes`, `metadata`)는 기준과 같아야 합니다.
  - `flow.html`: 마크업은 달라도 되지만 태그를 걷고 HTML 문자 참조를 푼 글이 기준과 같아야 합니다. 기준의 그림 자리 표시 「[그림] 」은 빼고, 대상에서는 `<img>`의 `alt` 글을 그림 자리에 되살리며 시트 탭 이름표(`de-tab-bar`)는 뺍니다. 그리고 `<script>`, `<style>` 요소, `style` 속성, 이벤트 속성, 패키지 밖 `img src`가 없고 `<link rel="stylesheet" href="flow.css">`가 있어야 합니다.
  - `flow.css`: `url(`, `@import`, `http`가 없어야 합니다.
  - 흐름 보기 그림: 파일 이름의 64자리가 페이로드의 SHA-256과 같고 `flow.html`이 참조해야 합니다.
  - 나머지 항목(쪽 SVG, 글 층, 쪽 그림, 썸네일, `search.json`): 바이트가 같아야 합니다.
- 기대 헤더는 기준 헤더(새 항목이면 기준 `head.json`의 헤더)에서 name과 size 필드만 바꾸고 chksum을 다시 계산해 만듭니다. 그 밖의 필드(mode, uid, gid, mtime, typeflag, magic, uname, gname, prefix 등)는 바이트가 같아야 합니다. 패딩은 0으로 채운 길이, 끝 블록은 0 1,024바이트여야 합니다.
- 위가 모두 맞으면 「허용 차이만」, tar 전체가 처음부터 같으면 「같음」, 하나라도 어긋나면 「차이」로 판정합니다.

스크립트가 차이를 놓치지 않는지는 develop tar를 일부러 바꿔 확인했습니다. hwp 문서의 쪽 SVG·글 층·`search.json` 페이로드 한 바이트, `head.json` 헤더의 mtime 필드, 패딩 한 바이트, hwp 정본에 더한 `image_ref`, hwp `view_signature`에 붙인 `:fl2`, docx 흐름 보기 글 한 글자 삭제, `flow.html`에 더한 `style` 속성을 각각 바꾸자 모두 해당 항목과 종류 이름으로 「차이」가 났습니다.

## 3. 실행 조건

| 항목 | 120df55(기준, base18 수집) | develop 01a47e3(대상) |
| --- | --- | --- |
| 코드 | `git archive 120df55`로 푼 사본 `data/mission18/corpus/src-120df55`, `PYTHONPATH=<사본>/src` | worktree `mission/corpus18`(01a47e3, image18·style18·sig18·viewer18을 합친 develop) |
| 파이썬 환경 | Python 3.12, uv.lock 그대로 | Python 3.12.16, 같은 uv.lock(120df55..01a47e3 사이 `uv.lock`·`pyproject.toml` 변경 없음) |
| OCR 모델 | `DOCENGINE_OCR_MODEL_DIR` 없음 | 같음 |
| 서버 옵션 | `--max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json`, 포트 18194 | 같은 옵션, 포트 18195 |
| 받기 | `data/mission18/corpus/fetch_packages.py --jobs 4` | 같은 스크립트·같은 묶음 인자 |
| 요청 폼 | `outputs=package`만 보냄(새 필드·`key` 없음) | 같음 |
| LibreOffice 있음(`with-lo`) | `DOCENGINE_SOFFICE_COMMAND`에 Docker `docengine-lo:26.2.6` 명령, 6개 묶음 1,299건 | 같은 명령, 같은 1,299건 |
| LibreOffice 없음(`no-lo`) | soffice가 PATH에 없고 `DOCENGINE_SOFFICE_COMMAND`를 비운 서버, 4개 묶음에서 이미지 형식을 뺀 495건 | `DOCENGINE_OFFICE_RENDERER=none`(LibreOffice 명령은 그대로 둠), 같은 495건 |
| soffice 없음 보조 조건(`no-soffice`) | 없음 | 기준 no-lo와 같은 환경(soffice 없음, 두 변수 비움), 같은 495건 |
| 실행 시각(UTC, `server.log`의 첫·마지막 요청) | with-lo 2026-12-15 09:41~09:49, no-lo 09:50~09:50 | with-lo 16:42~16:50, no-lo 16:51~16:52, no-soffice 16:53~16:54 |
| 벽시계 시간 | with-lo 449.8초, no-lo 32.9초 | with-lo 459.0초, no-lo 36.8초, no-soffice 33.8초 |

여섯 묶음은 `h1`(hwp 5.0 548건), `o-office`(오피스 112건), `p-pdf`(PDF 200건), `parse-gold`(여러 형식 369건), `hwpx-corpus`(hwpx 46건), `flow-sample`(txt·md·html·csv 각 6건)입니다. 표본 선정은 base18이 정했고 이 노드는 받기 스크립트를 고치지 않았습니다.

develop 서버의 `GET /v1/health`는 세 조건 모두 `schema_version` `1.2`, `parse_signature` `s1.2:dm1:ocroff`, `view_signature` `pm1:vo1`, `flow_view_version` `2`였습니다. with-lo는 `office_renderer` `libreoffice`, `libreoffice_version` `26.2.6.3`이고 지원 형식 17개(doc·ppt·xls 포함)였습니다. no-lo와 no-soffice는 `office_renderer` `none`, `libreoffice_version` `null`이고 지원 형식이 doc·ppt·xls를 뺀 14개로 기준 no-lo와 같았습니다(근거 `data/mission18/corpus/develop-01a47e3/*/health.json`). 받기 시작 직전 가용 메모리는 20,239MiB였습니다.

develop 서버 실행 명령과 받기·비교 명령은 아래와 같습니다(`<worktree>`는 checkout 최상위, 전체 명령은 `data/mission18/corpus/develop-01a47e3/command.txt`).

```sh
LO='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice'
SERVE='uv run --python 3.12 docengine serve --host 127.0.0.1 --port 18195 --max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json'

# with-lo
env -u DOCENGINE_OCR_MODEL_DIR -u DOCENGINE_OFFICE_RENDERER TMPDIR=<worktree>/data/tmp DOCENGINE_SOFFICE_COMMAND="$LO" $SERVE
TMPDIR=<worktree>/data/tmp uv run --python 3.12 python data/mission18/corpus/fetch_packages.py --port 18195 \
  --out data/mission18/corpus/develop-01a47e3/with-lo --bundles h1,o-office,p-pdf,parse-gold,hwpx-corpus,flow-sample --jobs 4

# no-lo
env -u DOCENGINE_OCR_MODEL_DIR TMPDIR=<worktree>/data/tmp DOCENGINE_OFFICE_RENDERER=none DOCENGINE_SOFFICE_COMMAND="$LO" $SERVE
TMPDIR=<worktree>/data/tmp uv run --python 3.12 python data/mission18/corpus/fetch_packages.py --port 18195 \
  --out data/mission18/corpus/develop-01a47e3/no-lo --bundles o-office,parse-gold,hwpx-corpus,flow-sample --exclude-formats image --jobs 4

# no-soffice(command -v soffice 종료 코드 1 확인)
env -u DOCENGINE_OCR_MODEL_DIR -u DOCENGINE_SOFFICE_COMMAND -u DOCENGINE_OFFICE_RENDERER TMPDIR=<worktree>/data/tmp $SERVE
TMPDIR=<worktree>/data/tmp uv run --python 3.12 python data/mission18/corpus/fetch_packages.py --port 18195 \
  --out data/mission18/corpus/develop-01a47e3/no-soffice --bundles o-office,parse-gold,hwpx-corpus,flow-sample --exclude-formats image --jobs 4

# 비교(no-lo·no-soffice는 --base data/mission18/corpus/base-120df55/no-lo)
uv run --python 3.12 python -I data/mission18/corpus/compare.py --base data/mission18/corpus/base-120df55/with-lo \
  --target data/mission18/corpus/develop-01a47e3/with-lo --out data/mission18/corpus/develop-01a47e3/with-lo/compare.jsonl --jobs 3
```

## 4. 결과

근거는 `data/mission18/corpus/develop-01a47e3/{with-lo,no-lo,no-soffice}/compare.jsonl`의 `bundle`, `format`, `verdict` 필드이고, 표는 `data/mission18/corpus/develop-01a47e3/summarize.py`로 셌습니다. 「같음」이 0건인 까닭은 200 응답이면 늘 `head.json`과 정본의 `schema_version`이 바뀌기 때문입니다.

### 4.1 조건·묶음별

| 조건 | 묶음 | 건수 | 같음 | 허용 차이만 | 차이 | 실패 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| with-lo | `h1` | 548 | 0 | 546 | 0 | 2 |
| with-lo | `o-office` | 112 | 0 | 109 | 2 | 1 |
| with-lo | `p-pdf` | 200 | 0 | 200 | 0 | 0 |
| with-lo | `parse-gold` | 369 | 0 | 310 | 2 | 57 |
| with-lo | `hwpx-corpus` | 46 | 0 | 45 | 0 | 1 |
| with-lo | `flow-sample` | 24 | 0 | 24 | 0 | 0 |
| with-lo | 합계 | 1,299 | 0 | 1,234 | 4 | 61 |
| no-lo | `o-office` | 112 | 0 | 0 | 88 | 24 |
| no-lo | `parse-gold`(이미지 제외) | 313 | 0 | 161 | 151 | 1 |
| no-lo | `hwpx-corpus` | 46 | 0 | 45 | 0 | 1 |
| no-lo | `flow-sample` | 24 | 0 | 24 | 0 | 0 |
| no-lo | 합계 | 495 | 0 | 230 | 239 | 26 |
| no-soffice | `o-office` | 112 | 0 | 88 | 0 | 24 |
| no-soffice | `parse-gold`(이미지 제외) | 313 | 0 | 312 | 0 | 1 |
| no-soffice | `hwpx-corpus` | 46 | 0 | 45 | 0 | 1 |
| no-soffice | `flow-sample` | 24 | 0 | 24 | 0 | 0 |
| no-soffice | 합계 | 495 | 0 | 469 | 0 | 26 |

### 4.2 형식별

| 형식 | with-lo 건수 | with-lo 허용 차이만 / 차이 / 실패 | no-lo 건수 | no-lo 허용 차이만 / 차이 / 실패 | no-soffice 허용 차이만 / 차이 / 실패 |
| --- | ---: | --- | ---: | --- | --- |
| `hwp` | 548 | 546 / 0 / 2 | - | - | - |
| `pdf` | 200 | 200 / 0 / 0 | - | - | - |
| `image` | 56 | 0 / 0 / 56 | - | - | - |
| `hwpx` | 189 | 188 / 0 / 1 | 189 | 188 / 0 / 1 | 188 / 0 / 1 |
| `docx` | 110 | 110 / 0 / 0 | 110 | 0 / 110 / 0 | 110 / 0 / 0 |
| `pptx` | 118 | 115 / 2 / 1 | 118 | 0 / 117 / 1 | 117 / 0 / 1 |
| `xlsx` | 30 | 28 / 2 / 0 | 30 | 18 / 12 / 0 | 30 / 0 / 0 |
| `doc` | 12 | 12 / 0 / 0 | 12 | 0 / 0 / 12 | 0 / 0 / 12 |
| `ppt` | 12 | 11 / 0 / 1 | 12 | 0 / 0 / 12 | 0 / 0 / 12 |
| `txt`·`md`·`html`·`csv` | 24 | 24 / 0 / 0 | 24 | 24 / 0 / 0 | 24 / 0 / 0 |
| 합계 | 1,299 | 1,234 / 4 / 61 | 495 | 230 / 239 / 26 | 469 / 0 / 26 |

no-lo의 xlsx 30건 가운데 차이 12건은 인쇄 영역이 있어 조판을 시도하는 통합 문서이고, 허용 차이만 있는 18건은 인쇄 영역이 없어 처음부터 조판을 부르지 않는 통합 문서입니다(5.2절).

### 4.3 view_signature 값별 문서 수

200 응답의 대상 `head.json` `view_signature`입니다(근거 `compare.jsonl`의 `notes.view_signature`). 모든 문서가 2.1절의 기대값과 같았습니다.

| 조건 | `view_signature` | 문서 수 | 형식(문서 수) |
| --- | --- | ---: | --- |
| with-lo | `pm1:vo1` | 746 | hwp 546, pdf 200 |
| with-lo | `pm1:vo1:lo26.2` | 250 | docx 110, pptx 117, doc 12, ppt 11 |
| with-lo | `pm1:vo1:fl2` | 230 | hwpx 188, xlsx 18, txt·md·html·csv 24 |
| with-lo | `pm1:vo1:fl2:lo26.2` | 12 | xlsx 12 |
| no-lo | `pm1:vo1:fl2` | 469 | hwpx 188, docx 110, pptx 117, xlsx 30, txt·md·html·csv 24 |
| no-soffice | `pm1:vo1:fl2` | 469 | no-lo와 같음 |

with-lo의 xlsx 18건이 `:lo` 없이 `pm1:vo1:fl2`인 까닭은 인쇄 영역이 없는 통합 문서라 xlsx 엔진이 조판을 부르지 않아 쪽이 없기 때문입니다. 120df55에서도 같은 18건이 흐름 보기만 담았고, 이번 정본의 `engine_log`에도 `docengine-xlsx` 하나만 있습니다.

### 4.4 허용 차이가 적용된 곳

근거는 `compare.jsonl`의 `exceptions`와 `notes` 필드입니다.

| 허용 차이 | with-lo | no-lo |
| --- | --- | --- |
| `head.json` 서명 세 값, 정본 `schema_version` | 1,238건 | 469건 |
| `view_signature` 접미사(`:fl2`·`:lo26.2`) | 492건 | 469건 |
| `flow.html` 마크업(글은 기준과 같음) | 230건 | 469건 |
| 새 `flow.html`(쪽이 있는 xlsx) | 12건 | 0건 |
| 새 `flow.css` | 242건 | 469건 |
| 흐름 보기 그림 항목 | hwpx 22건에 52개 | docx 50건에 367개, pptx 25건에 115개, hwpx 22건에 52개(97건에 534개) |
| 정본 `image_ref` | 106건 816개(docx 57건 418개, pptx 25건 271개, hwpx 22건 99개, ppt 2건 28개) | 104건 788개(docx 57건 418개, pptx 25건 271개, hwpx 22건 99개) |
| 정본 `engine_log`의 `layout_backend` | 0건 | 0건 |

- `flow_images`는 `flow.html`이 있는 패키지 모두에 있었고(그림이 없으면 빈 목록), 쪽만 있는 패키지에는 없었습니다. 비어 있지 않은 `flow_images`는 with-lo 22건, no-lo 97건이었습니다.
- with-lo에서 쪽이 있는 xlsx 12건에 새로 생긴 `flow.html`의 글(태그를 걷고 시트 탭 이름표를 뺀 글)은 base18 no-lo 조건의 같은 문서 `flow.html` 글과 12건 모두 같았습니다.
- 허용 차이만 있는 문서에서 `complete.json`의 `files` 해시가 바뀐 기존 항목은 `head.json`, `canonical.json`, `flow.html`뿐이었습니다.
- 허용 차이만 있는 문서에서 tar 헤더의 name·size·chksum 밖 필드, 패딩, 끝 블록이 다른 문서는 없었습니다. tar 합계는 with-lo가 5,138,578,944바이트에서 5,151,525,376바이트로, no-lo가 539,016,192바이트에서 601,869,312바이트로 늘었습니다(근거 `base_bytes`·`target_bytes`). 늘어난 바이트는 `flow.css`, 흐름 보기 그림, 바뀐 `flow.html`·정본·`head.json`에서 옵니다.
- 정본 `engine_log`의 `layout_backend` 허용 차이는 LibreOffice 쪽 변환이 중간에 실패한 문서에만 쓰이는데, 이번 표본에는 그런 문서가 없어 한 번도 쓰이지 않았습니다.

### 4.5 hwp 5.0·PDF 불변(계약 C0-3)

with-lo의 hwp 546건과 PDF 200건은 모두 「허용 차이만」이었고, 쓰인 허용 차이는 `head.json` 서명 세 값과 정본 `schema_version`뿐이었습니다. 바이트로 같음을 확인한 항목 수는 아래와 같습니다(대상 tar 항목 이름으로 셈).

| 형식 | 문서 | 쪽 SVG | 글 층 | 그림 | `search.json` | `view_signature` |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `hwp` | 546 | 22,352 | 22,352 | 3,184 | 546 | 모두 `pm1:vo1` |
| `pdf` | 200 | 200 | 200 | 188 | 200 | 모두 `pm1:vo1` |

두 형식 모두 정본에 `image_ref`가 없었고, `flow.html`·`flow.css`·`flow_images`도 없었습니다. 이미지 형식 56건은 두 커밋 모두 OCR 모델 변수가 없어 501로 끝나 C0-3의 이미지 쪽 비교는 하지 못했습니다(8절).

### 4.6 실패

실패 건은 모두 두 커밋의 상태 코드와 오류 코드가 같았습니다(근거 `compare.jsonl`의 `base_status`·`base_error`·`target_error`).

| 조건 | 대상 | 건수 | 상태 | 오류 코드 | 원인 |
| --- | --- | ---: | ---: | --- | --- |
| with-lo | `parse-gold:image/*` | 56 | 501 | `MISSING_COMPONENT` | OCR 모델 변수를 주지 않아 이미지 엔진이 꺼져 있습니다 |
| with-lo | `h1`의 암호 hwp 2건 | 2 | 422 | `ENCRYPTED` | 요청에 `password`를 주지 않았습니다 |
| 세 조건 | 암호 hwpx 1건 | 1 | 422 | `ENCRYPTED` | 위와 같습니다 |
| 세 조건 | `parse-gold:pptx/keyframes.pptx` | 1 | 415 | `UNSUPPORTED_FORMAT` | ZIP 안에 OOXML·HWPX·ODF 주 문서 표시가 없습니다 |
| with-lo | `o-office:tdf173869.ppt` | 1 | 501 | `MISSING_COMPONENT` | LibreOffice 26.2.6이 ppt를 pptx로 바꾸지 못하고 종료 코드 1로 끝났습니다 |
| no-lo·no-soffice | `o-office`의 doc 12건·ppt 12건 | 24 | 501 | `MISSING_COMPONENT` | 조판기가 없어 옛 이진 오피스 형식을 바꾸지 못합니다 |

## 5. 허용 밖 차이와 원인

### 5.1 실행 시각을 쪽 글로 담는 오피스 문서 4건(with-lo)

| `doc_id` | 다른 항목 | 다른 글(120df55 → develop → develop 재수집) |
| --- | --- | --- |
| `o-office:customIndexedColors.xlsx`, `parse-gold:xlsx/customIndexedColors.xlsx` | `pages/0001.svg`, `canonical.json`(그리고 그 해시만큼 `complete.json`) | 쪽 글의 인쇄 시각 `09:45:38` → `16:46:32` → `16:54:43` |
| `o-office:numfmt.pptx`, `parse-gold:pptx/numfmt.pptx` | `pages/0004.svg`~`pages/0007.svg`, `text/0006.json`, `text/0007.json`, `search.json`, `canonical.json`(그리고 `complete.json`) | 4~7쪽의 시각 필드 `09:45:07`·`09:45`·`09:45AM`·`09:45:07AM` → `16:46:01`·`16:46`·`04:46PM`·`04:46:01PM` |

두 문서는 문서 안의 날짜·시각 필드를 LibreOffice가 변환할 때의 시각(UTC)으로 채웁니다. 원인을 가리려고 두 번 더 받았습니다.

- 같은 커밋 재수집: with-lo 서버를 다시 띄워 같은 문서를 받았습니다(`data/mission18/corpus/develop-01a47e3/with-lo-repeat/`). 처음 응답과 비교하면 customIndexedColors는 `pages/0001.svg`·`canonical.json`·`complete.json`, numfmt는 `pages/0004.svg`~`0007.svg`·`canonical.json`·`complete.json`이 시각 글만큼 달랐고, 항목 이름·차례와 tar 헤더는 같았습니다(근거 `with-lo-repeat/repeat_diff.py` 출력).
- numfmt의 글 층·`search.json` 차이: 원본 pptx는 6·7쪽 시각 필드의 저장 값으로 「3:35 PM」·「3:35:09 PM」을 담고, 정본은 이 글을 LibreOffice가 그린 쪽 글과 글자 대조로 잇습니다. 120df55 수집(09:45 UTC)에서는 쪽 글이 「09:45AM」이라 이어지는 글자가 없어 6·7쪽 글 층이 비었고, develop 수집(16:46 UTC)에서는 쪽 글 「04:46PM」의 「PM」이 이어져 글 층에 두 조각이 생겼습니다. 이를 가리려고 120df55 사본 서버로 같은 오후(16:57 UTC)에 네 문서를 다시 받았습니다(`data/mission18/corpus/develop-01a47e3/base120df55-pm/`). develop 재수집과 비교하면 글 층·`search.json`은 같았고, 다른 것은 쪽 SVG의 시각 숫자(SVG 한 개에 1~3바이트)와 정본뿐이었습니다. 정본도 `schema_version`·`image_ref`를 걷고 `HH:MM` 꼴 시각을 가리면 네 문서 모두 같았습니다.

따라서 네 건은 같은 커밋으로 두 번 받아도 달라지는 출력이며, 오전·오후에 따라 글 층까지 달라집니다. 부하나 이번 변경 때문이 아닙니다. 쪽 머리글에 날짜만 담는 `56644.xlsx`(두 묶음)는 두 커밋을 같은 UTC 날짜(12월 15일)에 실행해서 「허용 차이만」이었고, 재수집도 처음 응답과 바이트가 같았습니다.

### 5.2 조판기 끔 조건의 RENDER_DEGRADED 경고 문구 239건(no-lo)

no-lo의 차이 239건(docx 110, pptx 117, xlsx 12)은 모두 `canonical.json`의 `warnings` 키 하나에서 났습니다. 문서마다 RENDER_DEGRADED 경고 한 건의 문구가 아래처럼 바뀌었고, 경고 위치·다른 경고·정본의 나머지 키는 같았습니다(근거 `data/mission18/corpus/develop-01a47e3/no-lo/check_warnings.py` 출력 `{'message_only': 239, 'other': 0}`).

- 120df55(soffice 없는 서버): 「조판 백엔드가 모두 실패해 쪽 모델 없이 흐름 보기만 낸다: libreoffice: soffice을 실행하지 못했다: [Errno 2] No such file or directory: 'soffice'」
- develop(`DOCENGINE_OFFICE_RENDERER=none` 서버): 「DOCENGINE_OFFICE_RENDERER=none으로 조판기가 꺼져 있어 쪽 모델 없이 흐름 보기만 낸다」

경고 문구는 서버가 왜 쪽을 만들지 못했는지를 적으므로, 기준 수집과 이번 조건의 서버 환경이 다르면 달라집니다. 이 문구 차이가 서버 환경에서만 오는지 가리려고 develop 서버를 기준 수집과 같은 soffice 없는 환경(no-soffice)으로 띄워 같은 495건을 받았습니다. 그 결과 469건이 허용 차이만, 26건이 같은 실패, 차이가 0건이어서 경고 문구까지 120df55와 같았습니다. 따라서 239건의 차이는 계약 C4-3이 정한 조판기 끄기 경로의 의도된 경고 문구이며, 기준 수집과 서버 환경이 달라서 생겼습니다. 두 조건 모두 오피스 문서가 RENDER_DEGRADED와 함께 흐름 보기(`flow.html`·`flow.css`, `view_signature` `pm1:vo1:fl2`)로 내려갔습니다. xlsx 30건 가운데 인쇄 영역이 없는 18건은 조판을 부르지 않으므로 경고가 없어 차이도 없었습니다.

### 5.3 ppt 정본의 image_ref 2건(with-lo, 허용 차이(계약 보완))

`o-office:crop.ppt`(그림 요소 1개)와 `o-office:tdf168736-2.ppt`(그림 요소 27개)의 정본 그림 요소에 `image_ref`가 붙었습니다. ppt는 LibreOffice로 pptx로 바꾼 뒤 pptx 엔진이 읽으므로(정본 `engine_log`의 엔진 `docengine-pptx`·`libreoffice`), pptx 엔진이 그림 요소에 `image_ref`를 다는 이번 변경이 그대로 닿았습니다. `image_ref`를 걷으면 두 문서의 정본은 120df55와 바이트가 같고, 쪽 SVG·글 층·그림·`search.json`은 바이트가 같았으며 `head.json`·`complete.json`은 허용 차이만 있었습니다. doc 12건에는 그림 요소가 없어 같은 일이 보이지 않았습니다.

이 차이는 처음에 계약 C0-2의 `image_ref` 형식 목록(hwpx·docx·pptx·odt·odp) 밖이어서 고치지 않고 지휘자에게 알렸습니다. 지휘자는 doc·ppt가 docx·pptx와 같은 엔진을 거치므로 계약의 뜻에 맞는다고 판단해 C0-2에 「LibreOffice로 docx·pptx로 바꿔 같은 엔진이 읽는 doc·ppt의 정본」을 더했습니다. 비교 스크립트도 이 보완에 맞춰 doc·ppt를 `image_ref` 허용 형식에 넣었고, 4절의 표는 보완 뒤의 판정입니다.

## 6. 처리 시간

시간은 판정 대상이 아니지만 같은 부하 조건이었는지 보려고 적습니다(근거 `compare.jsonl`의 `base_seconds`·`target_seconds`). with-lo의 문서별 응답 시간 중앙값은 120df55가 0.071초, develop이 0.070초였습니다. 가장 오래 걸린 문서는 두 커밋 모두 `o-office:govuk__UKGT_1.27.docx`(219.1초, 221.1초)와 `parse-gold:docx/govuk__UKGT_1.27.docx`(120.8초, 121.2초)였습니다. no-lo 중앙값은 0.033초와 0.036초였습니다. 시간 상한(504)이나 스트림 끝 `error.json`에 걸린 문서는 세 조건 모두 0건이었습니다.

## 7. 공통 확인 명령

이 노드는 코드를 바꾸지 않았으므로 아래 시험은 develop `01a47e3`의 코드를 그대로 돌린 결과입니다. mission 공통 규칙의 시험 환경 변수를 주고 `TMPDIR`은 `data/tmp`로 두었습니다. 전체 시험은 이 노드의 범위가 아니라서 돌리지 않았습니다.

| 명령 | 결과 | 근거 |
| --- | --- | --- |
| `uv run --python 3.12 pytest -q -p no:cacheprovider` + `tests/acceptance/`의 `test_req_srv_001_package.py`, `test_req_srv_006_encryption.py`, `test_req_srv_020_server.py`, `test_req_srv_023_streaming.py`, `test_req_srv_025_result_keys.py`, `test_req_srv_034_jobs.py`, `test_req_ver_001_versions.py` | 93건 통과(44.96초) | `data/mission18/corpus/develop-01a47e3/check.out` |

## 8. 확인하지 못한 것

- 이미지 형식의 C0-3(쪽 SVG·글 층·그림·`search.json` 불변)은 두 커밋 모두 OCR 모델 변수 없이 501로 끝나 비교하지 못했습니다.
- odt·odp·ods 문서는 표본에 없어 이 형식의 `image_ref`·시트 탭 흐름 보기를 말뭉치로 비교하지 못했습니다.
- 정본 `engine_log`의 `layout_backend` 허용 차이(LibreOffice 쪽 변환이 중간에 실패한 문서)는 표본에 해당 문서가 없어 비교하지 못했습니다.
- 작업 API(`POST /v1/jobs`) 경로와 새 폼 필드(`image_format=webp`, `include_index`, `package_encoding=gzip`, `key`)를 준 요청은 받지 않았습니다. 모든 문서는 `outputs=package`만 준 스트리밍 변환(`POST /v1/convert`)으로 받았습니다.
- 흐름 보기 그림 바이트는 이름의 SHA-256과 페이로드가 같은지만 확인했고, 기준(0.0.4)에는 흐름 보기 그림이 없어 바이트 대조 상대가 없습니다.

## 9. 원자료

checkout 최상위의 `data/`는 git이 무시하는 폴더이며, 아래 경로는 그 안의 위치입니다.

| 경로 | 내용 |
| --- | --- |
| `data/mission18/corpus/fetch_packages.py` | 말뭉치를 서버에 보내 tar와 `results.jsonl`을 저장하는 받기 스크립트(base18이 만들고 이 노드는 그대로 씀) |
| `data/mission18/corpus/compare.py` | 2.1절의 비교 스크립트 |
| `data/mission18/corpus/base-120df55/` | 120df55 기준 출력(`with-lo/`·`no-lo/`의 tar, `results.jsonl`, `health.json`, `server.log`, 그리고 `command.txt`, `summary.md`) |
| `data/mission18/corpus/develop-01a47e3/command.txt` | 이 노드의 서버 실행·받기·비교 명령 전체 |
| `data/mission18/corpus/develop-01a47e3/with-lo/` | with-lo 출력(tar 1,238개, `results.jsonl`, `health.json`, `server.log`, `fetch.log`, `compare.jsonl`, `compare.out`) |
| `data/mission18/corpus/develop-01a47e3/no-lo/` | no-lo 출력(tar 469개와 같은 구성), `check_warnings.py`(5.2절 경고 문구 확인) |
| `data/mission18/corpus/develop-01a47e3/no-soffice/` | soffice 없는 develop 서버 출력(같은 구성) |
| `data/mission18/corpus/develop-01a47e3/with-lo-repeat/` | 5.1절의 같은 커밋 재수집 6건, `repeat_diff.py` |
| `data/mission18/corpus/develop-01a47e3/base120df55-pm/` | 5.1절의 120df55 오후 재수집 4건 |
| `data/mission18/corpus/develop-01a47e3/summarize.py` | 4절 표의 수치를 센 스크립트 |
| `data/mission18/corpus/develop-01a47e3/check.out` | 7절의 시험 출력 |

`compare.jsonl`의 행마다 `verdict`(판정), `exceptions`(적용한 허용 차이 수), `differences`(허용 밖 차이), `notes`(`view_signature`, 바뀐 `complete.json` 해시 항목 등)가 있습니다. 비교 실행 출력의 합계는 with-lo `{"documents": 1299, "exception_only": 1234, "failed": 61, "diff": 4}`, no-lo `{"documents": 495, "exception_only": 230, "failed": 26, "diff": 239}`, no-soffice `{"documents": 495, "exception_only": 469, "failed": 26}`입니다.
