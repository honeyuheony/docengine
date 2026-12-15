# mission-13 accept18 노드: 실서버 인수(18차 계약 A 번호 전부)와 격리 iframe 브라우저 확인

이 문서는 mission-13의 `accept18` 노드(브랜치 `mission/accept18`, 출발 커밋 develop `ea7409c`)에서 18차 기능 노드(image18·style18·sig18·viewer18)와 corpus18·fix18을 모두 합친 develop을 실제 uvicorn 서버로 띄워 18차 계약 6절의 인수 조건(A4-1~A4-3, A8-1·A8-2, A7-1·A7-2)을 확인하고, 패키지에서 꺼낸 흐름 보기를 실제 브라우저의 격리 iframe에 넣어 본 결과와 서버·패키지·뷰어 시험 묶음의 결과를 기록합니다. 이 노드는 코드를 고치지 않았고, 커밋하는 파일은 이 문서 하나입니다.

18차 변경을 짧게 요약하면 다음과 같습니다. 쪽 모델이 없는 문서(hwpx, txt·md·html·csv, LibreOffice 조판 없이 내려간 오피스 문서)의 흐름 보기 `flow.html`이 그림을 `<img src="images/<SHA-256>.<확장자>">`로 내고 그 그림을 패키지에 담으며, `complete.json`에 `flow_images`를 적습니다. 흐름 보기의 스타일은 별도 항목 `flow.css`로 옮겼고, xlsx·ods는 쪽과 함께 JavaScript 없이 동작하는 시트 탭 표를 담습니다. `head.json`의 `view_signature`에는 흐름 보기가 있으면 `:fl2`, 실제로 LibreOffice로 쪽을 만들었으면 `:lo<주판>.<부판>`이 붙고, `/v1/health`는 조판기 상태를 알립니다. 환경 변수 `DOCENGINE_OFFICE_RENDERER=none`은 조판기를 끕니다.

## 1. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: sig18·viewer18까지 합친 develop의 실제 uvicorn 서버와 실제 브라우저로 계약 A 번호 인수 조건 전부를 확인한 명령과 결과가 docs/mission/accept18.md에 있고, 서버·패키지·뷰어 시험 묶음이 통과한다 | 통과(A 번호 7개 모두 통과, 관찰 103건 통과·실패 0·검사불가 0, 브라우저 시트 탭 16건 통과, 뷰어 시험 24건·44건과 서버·판·흐름 보기 묶음 318건 통과) | 4절·5절·7절, `data/mission18/accept18/run2/`, `browser4/`, `tests/` |
| `check`: 공통 확인 명령 | 통과(93건) | 7.3절, `data/mission18/accept18/tests/check.out` |

원자료 경로는 모두 주 checkout 기준(`data/mission18/accept18/...`)입니다. 이 폴더는 git이 무시하므로 저장소에는 올라가지 않습니다.

## 2. 실행 조건

### 2.1 서버

세 서버 모두 worktree의 같은 venv(파이썬 3.12)로 `docengine serve --host 127.0.0.1 --max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json`을 띄웠고, LibreOffice는 공통 규칙의 docker 명령(`docengine-lo:26.2.6`, `--network none`)을 `DOCENGINE_SOFFICE_COMMAND`로 주었습니다. 실행 명령 원문은 `servers/<이름>.command`, 로그는 `servers/<이름>.log`, 시작 직후 `/v1/health`는 `servers/<이름>.health.json`에 있습니다.

| 이름 | 포트 | 코드 | OCR 모델 | 조판기 | `/v1/health` 요지 | 쓴 곳 |
|---|---|---|---|---|---|---|
| `D-lo` | 18196 | develop `ea7409c` | 모델 폴더 | LibreOffice | `schema_version` `1.2`, `parse_signature` `s1.2:dm1:ocra4319856+92f0b778`, `view_signature` `pm1:vo1`, `office_renderer` `libreoffice`, `libreoffice_version` `26.2.6.3`, `flow_view_version` `2`, 형식 17개 | hwpx 흐름 보기, 쪽만 있는 패키지, A4-3의 develop 쪽, A8, A7-2 |
| `D-none` | 18207 | develop `ea7409c` | 없음 | `DOCENGINE_OFFICE_RENDERER=none`(LibreOffice 명령은 그대로 줌) | `parse_signature` `s1.2:dm1:ocroff`, `office_renderer` `none`, `libreoffice_version` `null`, `flow_view_version` `2`, 형식 14개(doc·ppt·xls 없음) | docx·pptx·odt·odp 흐름 보기, A7-1, A7-2의 조판기 끔 예시 |
| `B-120df55` | 18208 | `git archive 120df55` 사본(`pyproject.toml` 포함, `PYTHONPATH=<사본>/src`) | 모델 폴더 | LibreOffice | `schema_version` `1.1`, `parse_signature` `s1.1:dm1:ocra4319856+92f0b778`, `view_signature` `pm1:vo1`, 조판기 키 없음 | A4-3 기준(0.0.4) |

세 서버는 동시에 떠 있었고, 끝낼 때는 `scripts/stop.sh`로 내가 띄운 pid에만 SIGTERM을 보냈으며 자식 프로세스가 남지 않았음을 확인했습니다. 서버 로그에 남은 HTTP 상태는 `D-lo`가 200·202, `D-none`이 200·202·501, `B-120df55`가 200뿐이었습니다. 501 두 건은 A7-1에서 일부러 보낸 doc 문서입니다(두 실행 `run1`·`run2`에 한 번씩).

### 2.2 받는 쪽 스크립트

`scripts/recv.py`가 받는 쪽 스크립트입니다. 표준 라이브러리와 `cryptography`만 import하며, docengine이 설치되지 않은 시스템 파이썬 3.14를 격리 모드(`python3 -I`)로 실행했습니다(`python3 -I -c "import docengine"`가 `ModuleNotFoundError`).

1. `http.client`로 multipart 요청을 보내고 응답을 64KiB씩 받아 파일에 쓰면서, 같은 조각을 USTAR 헤더 해석기에 넣어 항목마다 이름, 헤더 위치, 페이로드 위치, 크기를 기록합니다. 헤더 체크섬, `ustar` 표지, 끝 블록 두 개, 받은 바이트 수와 해석 위치가 맞는지도 봅니다.
2. 마지막 항목이 `complete.json`인지 보고 그 위치로 잘라 (키가 있으면) AES-256-GCM(앞 12바이트 nonce, AAD = 항목 이름)으로 복호화합니다.
3. `entries`가 있으면 기록한 위치를 쓰지 않고 `entries`의 `offset`·`size`만으로 모든 항목을 잘라 복호화하고, `encoding`이 `gzip`이면 풉니다. 풀어낸 바이트의 길이를 `raw_size`와, SHA-256을 `files[name]`과 맞추고, `entries` 위치가 직접 기록한 위치와 같은지, `encoding`이 규칙(`head.json`·`complete.json`·`error.json`·`images/`만 `identity`)과 같은지, `encrypted`가 키 유무와 같은지 봅니다.
4. 흐름 보기 검사(이번 노드에서 더함): `flow.html`이 있으면 `<img src>`를 처음 나온 차례로 겹치지 않게 뽑아 `flow_images`와 같은지, 각 이름이 `images/<64자리 16진>.<확장자>` 꼴이고 tar에 있으며 SHA-256이 `files`와 같고 `entries`에 있는지, `flow.css`가 `flow.html` 바로 뒤 항목이고 `files`에 있는지 봅니다. `flow.html`이 없는데 `flow_images` 키가 있으면 실패로 셉니다.

A 번호 판정 스크립트 `scripts/accept18.py`도 같은 방식으로 docengine 없이 실행했습니다. 흐름 보기의 금지 요소는 표준 `html.parser`로 셌습니다(`<script>`, `<style>`, `style` 속성, `on*` 속성, 외부 주소를 부르는 자원 속성, `flow.css` 말고 다른 `<link>`, 패키지 밖 `img src`, `iframe`·`object`·`embed`, 그리고 `flow.css` 안의 `url(`·`@import`·`http`). docengine API가 필요한 두 확인(`read_package`·`open_package`, 1.1 정본의 라이브러리 읽기)만 develop venv의 `scripts/open_check.py`로 저장한 tar와 정본을 따로 열었습니다.

받는 쪽 검사가 결함을 놓치지 않는지는 `scripts/negative_check.py`로 확인했습니다(`run2/negative/negative.json`). hwpx 패키지의 `complete.json`에서 `flow_images` 하나를 빼거나 차례를 뒤집으면 「flow_images가 flow.html img 차례와 다르다」로, 흐름 보기 그림 한 바이트를 바꾸면 SHA-256 불일치로, 쪽만 있는 hwp 패키지에 `flow_images` 키를 넣으면 「flow.html이 없는데 complete.json에 flow_images가 있다」로 잡았습니다. `<style>`·`style` 속성·`onclick`·외부 `img`·`<script>`와 `url(`이 든 CSS를 넣은 HTML은 금지 요소 검사가 각 항목을 1건씩 세어 「깨끗하지 않음」으로 판정했습니다.

### 2.3 입력 문서

| 형식 | 문서 | 쓴 곳 |
|---|---|---|
| hwpx | hwp-corpus `hwpjs` 시험 자료의 `noori.hwpx`(그림 4개), `sample-5017.hwpx`(그림 2개) | A4-1·A4-2, A4-3(1.1 정본), A7-2, 6절 srcdoc 실측 |
| hwp | `latex.hwp`, rhwp 자료의 `143E433F503322BD33.hwp` | A4-2, A4-3, A7-2 |
| pdf | `odl-bench` `01030000000005.pdf`, `01030000000118.pdf` | A4-2, A4-3, A7-2 |
| 이미지 | `omnidocbench-data` `show_pdf_types_1.png`, `show_pdf_types_2.jpg` | A4-2, A4-3(OCR 모델을 준 두 서버), A7-2 |
| docx | `docx-sample` `poi__VariousPictures.docx`(그림 5개, 그중 3개는 브라우저가 못 여는 형식), `govuk__02_Industrial_5G...Application_Form.docx` | A4-1·A4-2, A4-3(1.1 정본), A7-1, A7-2 |
| pptx | `pptx-sample` `ShapePlusImage.pptx` | A4-1·A4-2, A7-1 |
| odt | `odf-sample` `tdf107392.odt`(PNG·SVG 그림), `tdf128737.odt` | A4-1·A4-2, A7-1, A7-2 |
| odp | `odf-sample` `document_with_two_images.odp`, `tdf68759.odp` | A4-1·A4-2, A7-1, A7-2 |
| xlsx | `scripts/make_inputs.py`가 표준 라이브러리로 만든 `sheets3.xlsx`(보이는 시트 셋 `매출현황`·`상세내역`·`요약`과 숨김 시트 하나, 병합 `A1:D1`·`A1:B2`·`A1:B1`, 숫자 서식 `#,##0`·`0.0%`·`yyyy-mm-dd`, 첫 시트 2행·1열 틀 고정, 첫 시트 26열×60행, 시트마다 인쇄 영역), `xlsx-judge` `56644.xlsx`(2시트, 인쇄 영역 있음, 틀 고정 없음), `49156.xlsx` | A8-1, A7-1, A7-2 |
| ods | `sheets3.xlsx`를 같은 LibreOffice 컨테이너로 바꾼 `sheets3.ods` | A8-1, A7-1, A7-2 |
| md·txt·csv·html | corpus18 흐름 표본 목록의 `csv-spectrum/readme.md`, `odl-bench` 정답 `01030000000001.md`, `cmark-gfm-spec-27d942c.txt`, `SampleSS.txt`, `simple.csv`, `utf8.csv`, `kowiki-748c1535.html` | A8-2, A7-2 |
| doc | `binary-sample` `bnc636128.doc` | A7-1(조판기 끔 501), A7-2(LibreOffice 서명) |

odt·odp는 공개 표본이 있어 그대로 썼고, ods는 그림·여러 시트가 함께 든 공개 표본을 찾지 못해 시험용 xlsx를 LibreOffice로 바꿔 만들었습니다.

## 3. 실행한 명령

```bash
# 표본(시스템 파이썬, ods는 LibreOffice 컨테이너)
python3 -I scripts/make_inputs.py data/mission18/accept18/inputs

# 서버(이름 포트 model|nomodel lo|none [사본 src])
scripts/serve.sh D-lo 18196 model lo
scripts/serve.sh D-none 18207 nomodel none
scripts/serve.sh B-120df55 18208 model lo data/mission18/corpus/src-120df55/src

# 받는 쪽 확인(시스템 파이썬, docengine 없음)
python3 -I scripts/accept18.py --out run2            # A4-1·A4-2·A4-3·A8·A7 전부, 출력 run2.out
python3 -I scripts/negative_check.py run2            # 받는 쪽 검사의 결함 검출 확인
# docengine API 보조 확인(develop venv)
.venv/bin/python -I scripts/open_check.py data/mission18/accept18/run2

# 잘못된 조판기 값(서버 시작 거부)
DOCENGINE_OFFICE_RENDERER=bogus .venv/bin/docengine serve --host 127.0.0.1 --port 18207

# 실제 브라우저(develop venv의 playwright 1.64.1, Chromium headless shell 1248, Firefox 1555)
.venv/bin/python -I scripts/browser_check.py browser4 run2/flow run2/flow-images/18196-noori.hwpx
```

`run1`은 A7만 먼저 돌려 스크립트를 점검한 실행입니다(24건 통과). 판정은 같은 스크립트로 네 묶음을 한 번에 돌린 `run2`를 씁니다. 브라우저 실측의 `browser1`~`browser3`은 판정 스크립트를 고치기 전 출력이라 판정에 쓰지 않았습니다(5.2절).

## 4. 인수 조건별 결과

셈은 각 A 번호에서 실제로 판정한 관찰 건수입니다. 근거는 모두 `run2/results-a4_a4_3_a8_a7.json`의 같은 이름 항목이고, tar는 `run2/tars/`에 있습니다. A8-1의 브라우저 판정은 5절에 따로 셉니다.

| A 번호 | 확인한 것 | 결과 | 통과·실패·검사불가 |
|---|---|---|---|
| A4-1 | 그림이 든 hwpx 2건(`D-lo`)과 docx·pptx·odt 2건·odp 2건(`D-none`, 조판기 끔) 8건을 `outputs=package,chunks`로, 그리고 `image_format=webp`·`include_index=true`·`package_encoding=gzip`·`key`를 함께 준 조합으로 `/v1/convert`에 보냈습니다. 16개 패키지 모두 `flow.html`에 「[그림]」이 0건이고 `<img src="images/<ref>.<ext>">`가 있었으며, `img`의 ref 집합이 정본 그림 요소의 `image_ref` 집합과 같았고, `chunks.json`이 있었고, `view_signature`가 `pm1:vo1:fl2`였습니다. webp 조합에서는 바꿀 수 있는 그림이 `.webp`가 되고 파일 머리가 `RIFF…WEBP`였습니다. 같은 webp 조합을 `/v1/jobs`로 보낸 8건은 복호화·해제한 모든 항목과 `complete.json`이 `/v1/convert`와 같았습니다 | 통과 | 24·0·0(패키지 16, 작업 API 비교 8) |
| A4-2 | 위 16개 패키지에서 `flow_images`가 `flow.html`의 `img` 차례와 같고 모든 그림이 `files`에(include_index 조합은 `entries`에도) 있었으며, 받는 쪽 검증(SHA-256·`raw_size`·위치)을 통과했습니다. 쪽만 있는 패키지 7건(hwp·pdf·png와 LibreOffice로 그린 docx·pptx·odt·odp)은 `complete.json`에 `flow_images` 키와 `flow.html`이 없었습니다. `run2`의 tar 94개 전부가 `open_package`와 `read_package`로 열렸고, 키를 준 27개는 키 없이 열면 모두 거부됐습니다(`run2/open_check.json`) | 통과 | 23·0·0(흐름 16, 쪽만 7) |
| A4-3 | 120df55 서버가 낸 1.1 정본 4건(hwp·pdf·docx·hwpx)을 develop 서버의 `/v1/render`·`/v1/locate`가 200으로 처리했고, hwp·pdf·docx의 1쪽 SVG는 120df55 서버가 같은 정본으로 그린 SVG와 바이트가 같았습니다. 라이브러리(`docengine.api.load`)도 네 정본을 읽어 `schema_version` `1.1`, 그림 요소의 `image_ref` 0개, `needs_reprocess` 참을 돌려줬습니다. OCR 모델을 준 두 서버에 hwp 2·pdf 2·이미지 2건을 보내 쪽 SVG·글 층·그림·`search.json`의 페이로드와 tar 헤더가 모두 같고, 항목 이름·차례가 같으며, `view_signature`가 양쪽 모두 `pm1:vo1`이었습니다(4.2절) | 통과 | 10·0·0(1.1 정본 4, 바이트 비교 6) |
| A8-1(서버) | `sheets3.xlsx`·`sheets3.ods`·`56644.xlsx`를 `D-lo`에, `sheets3.xlsx`를 `D-none`에 `include_index=true`와 webp·gzip·key 조합으로 보냈습니다. 8건 모두 `flow.html`·`flow.css`가 있고 `flow_images`가 빈 목록이었으며, `D-lo`의 6건은 쪽 SVG(11·11·7쪽)도 함께 있고 `view_signature`가 `pm1:vo1:fl2:lo26.2`, `D-none`의 2건은 쪽 없이 `pm1:vo1:fl2`였습니다. `sheets3`의 탭은 3개(`매출현황`·`상세내역`·`요약`)이고 숨김 시트는 탭에 없었습니다. 브라우저 확인은 5절 | 통과 | 8·0·0 |
| A8-2 | md 2·txt 2·csv 2·html 1건을 `include_index=true`와 gzip·key 조합으로 받은 14개 패키지 모두 `flow.html`의 외부 자원·`<script>`·`<style>`·`style` 속성·이벤트 속성이 0건이고 `<link rel="stylesheet" href="flow.css">`가 1건이었으며, `flow.css`(md·txt·html 1,424바이트, csv 3,003바이트)에 `url(`·`@import`·`http`가 없었고, `flow.css`가 `files`와 `entries`에 있었습니다 | 통과 | 14·0·0 |
| A7-1 | `D-lo`의 `/v1/health`는 `office_renderer` `libreoffice`, `libreoffice_version` `26.2.6.3`, `flow_view_version` `2`, `D-none`은 `none`, `null`, `2`였고, 둘 다 `view_signature` `pm1:vo1`이었습니다. `D-none`에 보낸 오피스 문서 8건(docx 2, pptx, xlsx 2, odt, odp, ods)은 모두 쪽 없이 `flow.html`과 정본 경고 `RENDER_DEGRADED`로 끝났고 `view_signature`가 `pm1:vo1:fl2`였으며, doc는 `501` `MISSING_COMPONENT`였습니다. `DOCENGINE_OFFICE_RENDERER=bogus`이면 서버가 종료 코드 2와 「DOCENGINE_OFFICE_RENDERER는 libreoffice 또는 none이어야 한다」로 시작을 거부했습니다(`servers/bad-renderer-bogus.log`, 셈 밖 보조 확인) | 통과 | 11·0·0(health 2, 문서 9) |
| A7-2 | 계약 C4-1의 다섯 예시와 추가 다섯 형식(4.3절)을 `/v1/convert`와 `/v1/jobs`로 받아 13건 모두 두 경로의 `view_signature`가 기대값과 같고 tar 바이트가 같았습니다. `pm1:vo1`인 hwp·pdf·이미지는 `parse_signature`도 health와 같았습니다 | 통과 | 13·0·0 |

합계는 관찰 103건 통과, 실패 0건, 검사불가 0건입니다(`run2.out` 마지막 줄 `합계 {'passed': 103, 'failed': 0, 'unchecked': 0}`).

### 4.1 A4-1 문서별 흐름 보기 그림

| 서버 | 문서 | 정본 `image_ref` | 원본 조합의 `img`(확장자) | webp 조합의 `img`(그중 `.webp`) | 「[그림]」 | 작업 API = 스트리밍 |
|---|---|---:|---|---|---:|---|
| `D-lo` | `noori.hwpx` | 4 | 4(`.bmp`·`.jpg`) | 4(4) | 0 | 같음 |
| `D-lo` | `sample-5017.hwpx` | 2 | 2(`.jpg`·`.png`) | 2(2) | 0 | 같음 |
| `D-none` | `poi__VariousPictures.docx` | 5 | 5(`.bin`·`.jpg`·`.png`) | 5(1, `.bin`·`.png`은 그대로) | 0 | 같음 |
| `D-none` | `ShapePlusImage.pptx` | 1 | 1(`.png`) | 1(1) | 0 | 같음 |
| `D-none` | `tdf107392.odt` | 2 | 2(`.png`·`.svg`) | 2(1, `.svg`는 그대로) | 0 | 같음 |
| `D-none` | `tdf128737.odt` | 1 | 1(`.png`) | 1(1) | 0 | 같음 |
| `D-none` | `document_with_two_images.odp` | 2 | 2(`.jpg`) | 2(2) | 0 | 같음 |
| `D-none` | `tdf68759.odp` | 1 | 1(`.png`) | 1(0, WebP가 원본보다 커서 원본 유지) | 0 | 같음 |

webp 조합에서 그대로 남은 그림은 0.0.4의 WebP 규칙(대상 형식이 아니거나 바꾼 결과가 원본 이상이면 원본 유지)에 따른 것이며, image18 기록의 같은 표본 결과와 같습니다.

### 4.2 A4-3 120df55 대비 바이트 비교(OCR 모델을 준 두 서버)

| 문서 | 비교한 항목(쪽 SVG·글 층·그림·`search.json`) | 페이로드 차이 | tar 헤더 차이 | `view_signature`(develop / 120df55) | `schema_version`(develop / 120df55) |
|---|---|---:|---:|---|---|
| `latex.hwp` | 1·1·1·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |
| `143E433F503322BD33.hwp` | 1·1·4·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |
| `01030000000005.pdf` | 1·1·2·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |
| `01030000000118.pdf` | 1·1·5·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |
| `show_pdf_types_1.png` | 1·1·1·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |
| `show_pdf_types_2.jpg` | 1·1·1·1 | 0 | 0 | `pm1:vo1` / `pm1:vo1` | `1.2` / `1.1` |

이미지 두 건은 corpus18이 OCR 모델 없이 501로 끝나 비교하지 못한 형식이며, 여기서는 두 서버 모두 OCR 모델 폴더를 주어 200으로 받았습니다. 여섯 건 모두 항목 이름과 차례가 같았고 `complete.json`에 `flow_images` 키가 없었습니다. 1.1 정본의 `/v1/render` 결과에서 hwpx(`format=html`)는 흐름 보기 마크업이 바뀌어 두 서버의 바이트가 달랐고(계약 C0-2의 허용 차이), hwp·pdf·docx 1쪽 SVG는 바이트가 같았습니다.

### 4.3 A7-2 문서별 화면 서명

| 서버 | 문서 | 기대값(계약 C4-1) | `/v1/convert` | `/v1/jobs` | tar 바이트 |
|---|---|---|---|---|---|
| `D-lo` | `latex.hwp` | `pm1:vo1` | `pm1:vo1` | `pm1:vo1` | 같음 |
| `D-lo` | `143E433F503322BD33.hwp` | `pm1:vo1` | `pm1:vo1` | `pm1:vo1` | 같음 |
| `D-lo` | `01030000000005.pdf` | `pm1:vo1` | `pm1:vo1` | `pm1:vo1` | 같음 |
| `D-lo` | `govuk__02_Industrial_5G...docx`(LibreOffice docx) | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | 같음 |
| `D-lo` | `49156.xlsx`(LibreOffice xlsx) | `pm1:vo1:fl2:lo26.2` | `pm1:vo1:fl2:lo26.2` | `pm1:vo1:fl2:lo26.2` | 같음 |
| `D-lo` | `noori.hwpx` | `pm1:vo1:fl2` | `pm1:vo1:fl2` | `pm1:vo1:fl2` | 같음 |
| `D-lo` | `readme.md` | `pm1:vo1:fl2` | `pm1:vo1:fl2` | `pm1:vo1:fl2` | 같음 |
| `D-none` | `govuk__02_Industrial_5G...docx`(LibreOffice 꺼진 docx) | `pm1:vo1:fl2` | `pm1:vo1:fl2` | `pm1:vo1:fl2` | 같음 |
| `D-lo` | `show_pdf_types_1.png`(추가) | `pm1:vo1` | `pm1:vo1` | `pm1:vo1` | 같음 |
| `D-lo` | `tdf107392.odt`(추가) | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | 같음 |
| `D-lo` | `document_with_two_images.odp`(추가) | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | 같음 |
| `D-lo` | `sheets3.ods`(추가) | `pm1:vo1:fl2:lo26.2` | `pm1:vo1:fl2:lo26.2` | `pm1:vo1:fl2:lo26.2` | 같음 |
| `D-lo` | `bnc636128.doc`(추가) | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | `pm1:vo1:lo26.2` | 같음 |

corpus18이 보지 못한 odt·odp·ods와 `/v1/jobs` 경로를 여기서 함께 확인했습니다.

## 5. 브라우저 확인(A8-1): JavaScript가 꺼진 격리 iframe의 시트 탭

`scripts/browser_check.py`는 포트를 열지 않고 playwright의 요청 가로채기(`page.route`)로 가짜 출처 `http://accept18.test`를 만들어 파일을 내줍니다. 서버에서 받은 패키지(`run2`)에서 꺼낸 `flow.html`과 `flow.css`를 같은 폴더(`/flow.html`, `/flow.css`)에 두고, 부모 페이지에 `<iframe sandbox="" src="/flow.html">`(`src` 방식)과 같은 HTML을 `srcdoc`에 넣은 `<iframe sandbox="" srcdoc="…">`(`srcdoc` 방식)을 두었습니다. `sandbox=""`이므로 틀 안의 스크립트는 실행되지 않습니다. 이를 직접 확인하려고 `flow.html` 끝에 표시용 스크립트(실행되면 `data-script-ran` 속성을 씀) 하나를 덧붙였습니다.

틀 안의 상태는 playwright가 읽고(페이지 스크립트가 아닌 자동화 도구의 격리된 실행 공간), 조작은 실제 입력 이벤트로 했습니다. 탭은 `<label>`을 클릭하고, 스크롤은 스크롤 상자 위에서 마우스 휠을 세로 400·가로 400만큼 굴렸습니다.

| 브라우저 | 문서(서버) | 방식 | 탭 전환(클릭한 탭 → 보이는 패널) | 가로·세로 스크롤 | 틀 고정(휠 뒤 머리 행·첫 열 위치 차) | 표시용 스크립트 | CSS 적용 | 콘솔 오류·밖 요청 | 판정 |
|---|---|---|---|---|---|---|---|---|---|
| Chromium 156 | `sheets3.xlsx`(`D-lo`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨(2505×1473 안의 734×355) | 1px·1px(`position:sticky`) | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Chromium 156 | `sheets3.xlsx`(`D-none`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨 | 1px·1px | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Chromium 156 | `sheets3.ods`(`D-lo`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨(2649×1503) | 틀 고정 없는 문서 | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Chromium 156 | `56644.xlsx`(`D-lo`) | src·srcdoc | 2→2, 1→1 | 됨(1581×687) | 틀 고정 없는 문서 | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Firefox 157 | `sheets3.xlsx`(`D-lo`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨(2507×1473) | 1px·1px(`position:sticky`) | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Firefox 157 | `sheets3.xlsx`(`D-none`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨 | 1px·1px | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Firefox 157 | `sheets3.ods`(`D-lo`) | src·srcdoc | 2→2, 3→3, 1→1 | 됨 | 틀 고정 없는 문서 | 실행 안 됨 | 됨 | 0·0 | 통과 2 |
| Firefox 157 | `56644.xlsx`(`D-lo`) | src·srcdoc | 2→2, 1→1 | 됨 | 틀 고정 없는 문서 | 실행 안 됨 | 됨 | 0·0 | 통과 2 |

합계는 16건 통과, 실패 0, 검사불가 0입니다(`browser4/browser.json`의 `sheet_tabs`). 각 줄의 판정 기준은 아래와 같습니다.

- 탭: 처음에는 첫 시트 패널만 보이고(`display`가 `none`이 아닌 패널이 하나), 라벨을 누를 때마다 그 패널 하나만 보입니다.
- 스크롤: 스크롤 상자(`.de-sheet-scroll`)의 `scrollWidth > clientWidth`이고 `scrollHeight > clientHeight`이며, 휠 뒤 `scrollTop`·`scrollLeft`가 0보다 큽니다(Chromium 400·400, Firefox 321·400).
- 틀 고정: 틀 고정이 있는 문서는 휠 뒤 머리 행 칸의 위쪽과 첫 열 칸의 왼쪽이 스크롤 상자의 위쪽·왼쪽과 3px 안으로 같습니다. 틀 고정이 없는 `56644.xlsx`와 `sheets3.ods`는 이 항목을 「해당 없음」으로 두고 스크롤만 봤습니다(5.2절).
- CSS 적용: 시트 보기의 `body`가 `display:flex`이고 스크롤 상자가 `overflow:auto`입니다(둘 다 `flow.css` 규칙).
- 그 밖에 `sheets3` 첫 시트의 병합 칸 `A1:D1`이 `colSpan` 4, 숫자 칸이 `text-align:right`이고 표시 글이 `3,001`·`6,001`·`9,001`(`#,##0` 서식)이었습니다.

`src` 방식은 `/flow.html`과 `/flow.css`를, `srcdoc` 방식은 `/flow.css`만 요청했고, 가짜 출처 밖 요청은 0건이었습니다. `srcdoc` 문서의 상대 주소 `flow.css`는 부모 페이지 주소를 기준으로 풀렸습니다.

### 5.1 LibreOffice가 있으면 같은 패키지에 쪽도 있음

A8-1의 「LibreOffice가 있으면 같은 패키지에 쪽도 있다」는 서버 판정(4절 A8-1 줄)에서 확인했습니다. `D-lo`가 낸 `sheets3.xlsx` 패키지에는 `pages/0001.svg`~`pages/0011.svg`와 `flow.html`·`flow.css`가 함께 있었고, `view_signature`는 `pm1:vo1:fl2:lo26.2`였습니다.

### 5.2 판정 스크립트를 고친 경위

첫 판정 실행(`browser2`)에서는 32건이 실패로 나왔습니다. 원인은 브라우저 동작이 아니라 판정 기준 세 가지였습니다.

1. CSS 적용을 본문 최대 폭 820px로 봤는데, 시트 보기는 `body.de-grid{max-width:none}` 규칙이라 해당하지 않습니다. 시트 보기 규칙(`display:flex`, `overflow:auto`)으로 바꿨습니다.
2. `56644.xlsx`(원본에 틀 고정 없음)와 `sheets3.ods`에도 틀 고정을 요구했습니다. `sheets3.ods`는 headless LibreOffice가 바꿀 때 화면 설정(`settings.xml`의 분할 위치)을 쓰지 않아 틀 고정이 없는 문서가 됐고, `flow.html`에도 `frozen` 칸이 0개입니다. ods 엔진은 `settings.xml`의 분할 방식 2를 틀 고정으로 읽으므로 엔진 문제가 아니며, 틀 고정이 있는 문서(`frozen` 칸이 있는 문서)에서만 틀 고정을 보도록 바꿨습니다.
3. Chromium 콘솔의 「Blocked script execution … the 'allow-scripts' permission is not set」을 오류로 셌습니다. `scripts/blocked_probe.py`로 단계를 나눠 보니, 표시용 스크립트 없이 적재만 했을 때는 0건이고 틀 안을 클릭할 때마다 생겼으며(라벨 클릭 1회에 7건), 자동화 도구의 클릭이 아닌 원시 마우스 클릭(`page.mouse.click`)에서도 생겼습니다. `flow.html`에는 스크립트와 이벤트 속성이 0건이므로(A8-2와 같은 검사) 이 메시지는 문서 내용이 아니라 격리된 틀에서 입력 이벤트를 처리할 때 생기는 것입니다. 이 메시지는 「스크립트 차단」으로 따로 세고 오류에서 뺐습니다. Firefox에서는 같은 메시지가 없었습니다. 메시지를 내는 Chromium 내부 경로는 확인하지 못했습니다.

고친 스크립트로 다시 돌린 `browser3`과, CSP 조건 두 줄을 더해 다시 돌린 `browser4` 모두 16건이 통과했고, 판정은 `browser4`를 씁니다.

## 6. 호출하는 서비스의 `<iframe sandbox="" srcdoc>` 실측

호출하는 서비스는 `flow.html`을 `<iframe sandbox="" srcdoc>`로 넣습니다. 이때 `flow.html`의 `<link rel="stylesheet" href="flow.css">`와 `<img src="images/…">`가 어떻게 되는지, 그림을 `data:` 주소로 바꾸면 보이는지, `flow.css`를 어떤 방식으로 넣어야 적용되는지를 부모 페이지 CSP 다섯 가지에서 쟀습니다. 부모 페이지는 같은 가짜 출처의 `index.html`이고, `parent.js`가 `srcdoc`을 만들어 `sandbox=""` 틀을 붙입니다. 그림은 `noori.hwpx` 패키지의 흐름 보기 그림 4개(JPEG 2, BMP 2)입니다. 각 조합에는 표시용 `<script>`와 `<img src="data:," onerror="…">`를 함께 넣어 스크립트·이벤트 속성 실행 여부를 봤습니다. 원자료는 `browser4/browser.json`의 `srcdoc`(60줄)이고, Chromium 156과 Firefox 157의 결과가 60개 조합 모두 같아서 한 표로 적습니다.

CSS 적용은 본문의 계산된 `max-width`가 `flow.css`의 `820px`인지로, 그림은 `naturalWidth > 0`인 그림 수로 봤습니다.

| `flow.css`·그림을 넣는 방식 | CSP 없음 | `style-src 'self'` | `style-src 'self'; img-src 'self'` | `style-src 'self' 'unsafe-inline'` | `style-src 'self' 'sha256-<flow.css 해시>'` |
|---|---|---|---|---|---|
| (1) `<link href>`와 `<img src>`를 상대 주소 그대로 두고, 같은 상대 위치(부모 페이지 기준)에서 `flow.css`·그림을 내줌 | CSS 됨, 그림 4/4 | CSS 됨, 그림 4/4 | CSS 됨, 그림 4/4 | CSS 됨, 그림 4/4 | CSS 됨, 그림 4/4 |
| (2) (1)과 같되 그 위치에서 파일을 내주지 않음(404) | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 |
| (3) `<link href="data:text/css;base64,…">`, 그림은 `data:` 주소 | CSS 됨, 그림 4/4 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 4/4 |
| (4) `flow.css` 내용을 `<style>`로 넣음, 그림은 `data:` 주소 | CSS 됨, 그림 4/4 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 0/4 | CSS 됨, 그림 4/4 | CSS 됨, 그림 4/4 |
| (5) 부모가 만든 `blob:` 주소(`<link href>`·`<img src>`) | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 0/4 |
| (6) CSS 없이 그림만 `data:` 주소 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 0/4 | CSS 안 됨, 그림 4/4 | CSS 안 됨, 그림 4/4 |

모든 조합에서 표시용 `<script>`와 `onerror` 속성은 실행되지 않았습니다(60줄 중 0줄). 콘솔에 남은 차단 사유는 아래와 같습니다.

- (3)·(4)의 CSS: `style-src 'self'`에 걸립니다(Chromium 「violates the following Content Security Policy directive: "style-src 'self'"」, Firefox 「blocked a style (style-src-elem)」·「blocked an inline style」). `'unsafe-inline'`이나 `flow.css` 내용의 `sha256` 해시를 `style-src`에 더하면 (4)는 적용되지만 (3)의 `data:` 스타일시트는 여전히 막힙니다.
- `data:` 그림: `img-src`에 `data:`가 없으면(`img-src 'self'`) 막힙니다.
- (5)의 `blob:`: `sandbox=""` 틀은 불투명 출처(`self.origin`이 `"null"`)라서 부모 출처의 `blob:`을 읽지 못합니다(Chromium 「Not allowed to load local resource: blob:…」, Firefox 「Security Error: Content at moz-nullprincipal… may not load data from blob:…」).
- (1)의 상대 주소는 `srcdoc` 문서가 부모 페이지 주소를 기준 주소로 물려받아 부모 출처로 요청되므로 `'self'`에 맞습니다. 다만 암호화·gzip 패키지라면 서비스가 먼저 풀어서 그 주소로 내줘야 하고, 같은 부모 페이지에서 여러 문서를 열면 주소가 겹치지 않게 경로를 나눠야 합니다.

이 표에서 나오는 호출 서비스 안내는 아래와 같습니다.

| 부모 페이지 CSP | CSS를 넣는 방법 | 그림을 넣는 방법 |
|---|---|---|
| 없음 | `flow.css` 내용을 `<style>`로 넣거나(4), `data:` 스타일시트(3), 또는 상대 주소로 내줌(1) | `data:` 주소로 바꿔 넣거나 상대 주소로 내줌 |
| `style-src 'self'`(인라인 금지) | 상대 주소(1)로 부모와 같은 출처에서 `flow.css`를 내줌. 아니면 CSP에 `flow.css`의 `sha256` 해시나 `'unsafe-inline'`을 더하고 `<style>`(4) | `img-src`가 없거나 `data:`를 허용하면 `data:` 주소, 아니면 같은 출처에서 내줌 |
| `img-src 'self'`처럼 `data:`가 없는 정책 | 위와 같음 | 같은 출처에서 상대 주소로 내줌(1). `data:`·`blob:`은 막힘 |
| 어느 정책이든 | `blob:`은 쓰지 않음(`sandbox=""`의 불투명 출처가 막음) | `blob:`은 쓰지 않음 |

`flow.css`의 `sha256` 해시는 문서마다 다를 수 있습니다(시트 서식 class가 문서마다 생김). md·txt·html 흐름 보기의 `flow.css`는 이번 표본에서 모두 1,424바이트로 같았고, csv는 3,003바이트, xlsx·ods는 문서마다 달랐습니다. 해시 방식은 문서마다 CSP를 바꿔야 하므로 고정 해시 목록으로는 쓸 수 없습니다.

기본 뷰어(`viewer/`)는 이와 달리 `sandbox="allow-same-origin"`과 `adoptedStyleSheets`, `blob:` 그림을 씁니다. 그 선택 근거는 viewer18 기록에 있고, 이번 노드는 기본 뷰어의 동작을 7.1절의 뷰어 시험으로만 확인했습니다.

## 7. 시험

시험 환경 변수는 공통 규칙의 값(`REA_HWP_CORPUS`, `DOCENGINE_TEST_LO_IMAGE`, `DOCENGINE_TEST_LO_COMMAND`, `DOCPARSE_CONTRACT_JSON`, `DOCENGINE_KATEX`)에 `TMPDIR=<worktree>/data/tmp`와 Chromium headless shell 1248 경로의 `DOCENGINE_CHROMIUM`을 더했고, `DOCENGINE_OCR_MODEL_DIR`과 `DOCENGINE_OFFICE_RENDERER`는 주지 않았습니다(`scripts/testenv.sh`). worktree `data/`에는 `models`, `odl-bench`, `docx-sample`, `xlsx-judge`, `pptx-sample`, `odf-sample`을 주 checkout `data/`의 기호 링크로 연결했습니다. 출력 원문은 `data/mission18/accept18/tests/`에 있습니다.

### 7.1 뷰어 빌드와 뷰어 시험

```bash
cd viewer && npm ci && npm run build          # viewer-build.out, dist/app·viewer.js·viewer.mjs 생성
npm --prefix viewer run test:acceptance      # viewer-acceptance.out
# tests 24 / pass 24 / fail 0 / skipped 0 (duration_ms 16428)
uv run --python 3.12 pytest -q -p no:cacheprovider tests/unit/test_viewer_flow.py \
  tests/unit/test_review_browser.py tests/acceptance/test_req_ui_001_viewer.py   # viewer-pytest.out
# 44 passed, 1 warning in 37.30s
```

### 7.2 서버·판·흐름 보기 시험 묶음

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_srv_*.py \
  tests/acceptance/test_req_ver_*.py tests/acceptance/test_req_view_006_flow_views.py   # server-bundle.out
# 318 passed, 1 warning in 195.49s (0:03:15)
```

### 7.3 공통 확인 명령(`check`)

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_srv_001_package.py \
  tests/acceptance/test_req_srv_006_encryption.py tests/acceptance/test_req_srv_020_server.py \
  tests/acceptance/test_req_srv_023_streaming.py tests/acceptance/test_req_srv_025_result_keys.py \
  tests/acceptance/test_req_srv_034_jobs.py tests/acceptance/test_req_ver_001_versions.py   # check.out
# 93 passed, 1 warning in 41.84s
```

## 8. 전체 pytest를 다시 돌리지 않은 근거

- 기능 노드마다 노드 끝에서 전체 pytest가 통과했습니다. image18은 3,743건, style18은 3,777건, sig18은 3,769건, viewer18은 3,793건 통과였습니다(각 노드 기록 문서의 `check` 줄).
- corpus18의 출발점 `01a47e3`은 네 기능 노드를 합친 develop이고, 그 뒤 develop에 들어온 것은 corpus18(기록 문서 하나)과 fix18뿐입니다. fix18은 뷰어 소스 두 줄과 시험·문서만 고쳤으며 파이썬 소스(`src/`)는 바뀌지 않았습니다.

```text
$ git diff 01a47e3..ea7409c --stat
 docs/mission/corpus18.md                           | 268 +++++++++++++++++++++
 docs/mission/sig18.md                              |  24 +-
 docs/mission/viewer18.md                           |  21 +-
 docs/ops/README.md                                 |   4 +-
 docs/spec/package.md                               |  12 +-
 .../test_req_srv_043_office_renderer_signature.py  | 214 +++++++++++++++-
 tests/unit/test_viewer_flow.py                     | 198 +++++++++++++--
 viewer/src/app/app.ts                              |   2 +
 viewer/tests/make_fixture.py                       |  63 ++++-
 viewer/tests/viewer.test.mjs                       | 140 +++++++++--
 10 files changed, 876 insertions(+), 70 deletions(-)
```

- 바뀐 시험 파일 세 개(`test_req_srv_043_office_renderer_signature.py`, `test_viewer_flow.py`, `viewer.test.mjs`)와 바뀐 뷰어 소스를 쓰는 시험은 모두 7.1~7.2절 묶음에 들어 있습니다.

## 9. 관찰과 확인하지 못한 것

### 9.1 관찰(실패로 세지 않음)

- `DOCENGINE_OFFICE_RENDERER`는 대소문자를 가리지 않습니다. `LibreOffice`를 주면 `libreoffice`로 받아들여 서버가 시작했습니다(`servers/bad-renderer-LibreOffice.log`, 포트가 이미 쓰여 종료 코드 3으로 끝남). `src/docengine/engines/render/backends.py`의 `office_renderer_mode`가 앞뒤 공백을 걷고 소문자로 바꾼 뒤 판정하기 때문입니다. 계약 C4-3은 「값이 없거나 `libreoffice`면 지금 동작, 그 밖의 값이면 시작 거부」라고만 적어, 대소문자를 바꾼 값을 어떻게 다룰지는 정하지 않았습니다.
- xlsx 흐름 보기에는 칸 배경색이 나오지 않습니다. `sheets3.xlsx`의 제목 칸에 채우기 색 `FFDDEBF7`을 줬지만 `flow.css`의 칸 class에는 굵기만 있고, 같은 내용을 LibreOffice로 바꾼 `sheets3.ods`에는 `background:#ddebf7`이 있습니다. xlsx 엔진의 서식 읽기(`src/docengine/engines/xlsx/package.py`의 `_StylesHandler`)가 숫자 서식·글꼴(굵기·기울임)·`cellXfs`만 읽기 때문이며, 120df55에서도 같은 코드여서 18차 변경 때문이 아닙니다.
- Chromium은 `sandbox=""` 틀 안을 클릭할 때마다 「Blocked script execution」을 콘솔에 남깁니다(5.2절). 문서에 스크립트가 없어도 생기므로, 호출하는 서비스가 콘솔 오류 0건을 시험 조건으로 삼는다면 이 메시지를 따로 걸러야 합니다.

### 9.2 확인하지 못한 것

- `sheets3.ods`는 headless LibreOffice가 틀 고정 설정을 쓰지 않아, ods 흐름 보기의 틀 고정은 브라우저에서 확인하지 못했습니다(A8-1은 xlsx 기준이며 xlsx에서는 확인했습니다).
- ods 문서의 그림은 계약상 범위 밖(시트 그림)이라 보지 않았습니다. 그림이 든 ods 공개 표본도 이번에 쓰지 않았습니다.
- 정본 `engine_log`의 `layout_backend` 허용 차이(LibreOffice 쪽 변환이 중간에 실패한 문서)는 실서버로 만들지 못했습니다. 이 경로는 fix18이 가짜 `soffice`로 시험합니다(`test_req_srv_043_c4_1_libreoffice_partial_and_total_render_failure_signatures`, 7.2절 묶음에 포함).
- 6절의 srcdoc 실측은 hwpx 흐름 보기 한 문서(그림 4개)로만 했습니다. 시트 탭 흐름 보기는 5절의 `srcdoc` 방식(부모 출처에서 `flow.css`를 내주는 (1)과 같은 방식)으로만 봤습니다.
- 브라우저는 Chromium 156(headless shell)과 Firefox 157만 썼습니다. Safari(WebKit)와 그보다 오래된 판은 확인하지 못했습니다.
- 전체 pytest와 정적 검사(ruff·mypy·tsc)는 실행하지 않았습니다. 이 노드는 코드를 바꾸지 않았고, 전체 pytest를 생략한 근거는 8절에 있습니다.
