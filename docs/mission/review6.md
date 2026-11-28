# mission-9 review6 노드: 파일별 쪽 보기·파싱 결과 검토 화면

`mission/review6`는 `feat/001-m0-m1-foundation`의 4c3e531에서 갈라진 브랜치다. 지금까지는 운영자가 파일마다 쪽 보기가 원본과 같은지, LLM이 받을 파싱 데이터가 맞는지를 눈으로 나란히 볼 화면이 없어서 측정 숫자로만 품질을 판단했다. 이 노드는 그 화면을 `docengine review <폴더> [--port N]` 명령으로 만들었다.

## 만든 것

- 명령: `docengine review <폴더> [--port N]`(기본 포트 8010). Starlette 앱을 uvicorn으로 띄우고 주소는 `127.0.0.1`로 고정한다. `--host` 인자는 없다. 이 명령은 REQ-API-020의 하위 명령 10개(`cli.SUBCOMMANDS`) 밖의 보조 명령이라 `perf`처럼 그 목록에 넣지 않았다.
- 코드: `src/docengine/review/__init__.py`(서버), `src/docengine/review/static/`(화면 HTML·JS·CSS, 빌드 단계 없음), `src/docengine/cli.py`의 `review` 하위 명령.
- 파일 목록: 폴더를 하위 폴더까지 순회해 `docengine.engines.EXTENSIONS`에 있는 확장자의 파일만 보인다. 이름이 `.`으로 시작하는 파일과 폴더는 뺀다. 링크 파일은 링크를 푼 실제 위치가 검토 폴더 안일 때만 올리고, 폴더를 가리키는 링크는 `os.walk`가 따라 들어가지 않는다. 목록에는 형식, 쪽 수, 변환 시간(초), 실패하면 오류 코드를 보이고, 오류 메시지는 그 행에 마우스를 올리면 보인다.
- 변환: 파일을 고르면 `engines.run(..., finish=...)`로 엔진 프로세스를 한 번 띄운다. 이 프로세스는 다른 명령과 같은 메모리 상한(`RLIMIT_AS`)을 걸고, 정본을 만든 뒤 같은 프로세스 안에서 뷰 패키지(`api.build_package`, 정본 파일 제외), markdown(`api.to_markdown`), OKF 문서와 docparse 청크, 정본 JSON을 함께 만든다. 새 엔진 경로는 없다. 같은 파일을 동시에 두 번 고르면 변환 서버의 `InFlight`가 한 번만 변환하고, 동시 변환 수는 변환 서버의 `Gate`(동시 2, 대기 8)로 묶는다.
- 결과 보관: 결과는 서버 메모리에 파일 id(폴더 기준 상대 경로)별로 둔다. 파일의 (크기, 수정 시각 ns, 상태 변경 시각 ns)가 같으면 보관한 결과를 쓰고, 바뀌면 다시 변환한다. 상태 변경 시각을 넣은 것은 권한만 고친 파일도 다시 변환하게 하려는 것이다. 실패도 보관하므로 목록에 오류 코드가 남는다. 엔진이 낸 `ParseError`는 그 코드로, 읽기 권한이 없는 파일처럼 엔진 밖에서 난 예외는 `engines.worker`가 처리하지 않은 예외를 다루는 방식과 같이 `ENGINE_CRASH`로 남긴다. 이때 메시지에는 서버 쪽 절대 경로가 들어가지 않게 `OSError.strerror`만 쓴다.
- 보관 상한: 결과를 고른 순서로 두고, 개수가 `DOCENGINE_REVIEW_MAX_RESULTS`(기본 16)를 넘거나 보관한 출력의 크기 합(`sys.getsizeof`, 기본 512MiB, `DOCENGINE_REVIEW_MAX_MIB`)이 상한을 넘으면 가장 오래 고르지 않은 결과부터 버린다. 목록 조회는 순서를 바꾸지 않고, 방금 변환한 결과 하나는 크기 상한을 넘어도 남긴다. 기본값 16건·512MiB는 검토 지적의 예시값이고, 이 값으로 메모리를 다시 재지는 않았다. 잘못된 값은 `ValueError`로 거절하고 명령은 종료 코드 2로 끝난다.
- 화면 가운데 열: 서버가 `viewer/dist/app`(기본 뷰어 화면 빌드 산출물)을 그대로 `/app/`에 내주고, 검토 화면이 그것을 iframe으로 띄운다. 뷰 패키지 파일은 `/pkg/<결과 토큰>/` 아래에서 내준다. 쪽 모델이 없는 형식은 기본 뷰어 화면이 흐름 보기(`flow.html`)로 띄운다. 뷰어가 첫 쪽을 그리면(iframe body의 `data-ready`) 검토 화면이 뷰어의 「폭 맞춤」 버튼을 눌러 쪽 전체 폭이 보이게 한다.
- 화면 오른쪽 탭 넷:
  - markdown: `api.to_markdown` 출력(앞머리 포함)이다.
  - 청크: `docparse.chunk_document(OKF 문서)`의 청크 목록이다. 청크마다 순번, 절 경로(`section_path`), 글자 수(`char_count`), 쪽 범위와 글을 보인다. 사내 모듈이 LLM에 넘기는 청크가 이 함수의 출력이라 docengine 자체 `chunk()` 대신 이것을 골랐다.
  - OKF 요소: `docparse.assemble.build_document`와 같은 조립 결과의 요소 목록(종류, 읽는 순서, 제목 수준, 절 경로, 쪽, 표 크기, 글)과 메타데이터다.
  - 정본 JSON: 접힌 나무 모양으로 보인다. 마디는 처음 펼칠 때 자식을 만들어 큰 정본도 바로 열린다.
- 쪽 맞춤 표시: 청크·OKF 탭은 기본으로 「쪽 보기의 현재 쪽만」을 켜 둔다. 검토 화면은 같은 출처인 뷰어 iframe을 직접 읽어 지금 쪽을 정하고, 그 쪽의 요소(`page`가 같은 것)와 청크(`page_start`~`page_end`에 걸친 것)만 보인다. 지금 쪽은 두 가지로 정한다. 뷰어의 쪽 번호 입력(`#page`)은 이동 버튼·쪽 번호 입력·목차·썸네일·방향 키로 쪽을 옮길 때만 바뀌므로, 그 값이 바뀌면 그 쪽을 지금 쪽으로 삼는다. 그 뒤 사용자가 쪽 영역을 스크롤해 위치가 바뀌면 뷰어의 `currentPage`와 같은 규칙(보이는 영역 위 1/3 지점에 걸린 쪽)을 쓴다. 이동이 일으킨 스크롤은 옮긴 쪽을 지킨다. 쪽 영역에 다 들어가는 짧은 문서는 스크롤이 생기지 않고, 쪽이 작으면 1/3 규칙이 처음부터 2쪽을 고르기 때문에 이렇게 나눴다. 체크를 끄면 전부 보인다. 쪽 모델이 없는 형식은 이 체크를 끈다.
- 외부 요청 차단: 라우터가 만든 404·405와 처리 안 된 500을 포함한 모든 응답에 뷰어 인수 시험(`viewer/tests/viewer.test.mjs`)과 같은 엄격한 CSP(`default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'`)를 붙인다. 화면 글꼴은 `system-ui`·`ui-monospace`이고 외부 글꼴·스크립트를 부르지 않는다. CSP·`X-Content-Type-Options: nosniff`·`Cache-Control: no-store`는 바깥 ASGI 미들웨어(`_SecurityHeaders`)가 붙이고, Starlette의 `ServerErrorMiddleware`가 그 바깥에서 보내는 500은 예외 처리기(`_server_error`)가 같은 헤더와 JSON 본문(예외 내용 없음)으로 만든다.
- 접속 제한: `_LocalOnly` 미들웨어가 Host를 검사한다. 이름이 `127.0.0.1`·`localhost`가 아니거나 `docengine review --port` 값과 포트가 다르면 400(`BAD_HOST`)이다. 외부 도메인을 127.0.0.1로 풀리게 해서 다른 웹 페이지가 운영자 브라우저를 거쳐 `/api/files`·`/api/part`를 읽는 공격(DNS 재바인딩)을 막는다. GET·HEAD 밖의 요청은 Origin이 있으면 `http://<Host>`와 같아야 하고, 다르면 403(`BAD_ORIGIN`)이다. 브라우저는 다른 출처로 보내는 POST에 늘 Origin을 붙이므로 Origin이 없는 요청(curl 등)은 받는다. `create_review_app(port=None)`은 시험용으로 루프백 이름의 어느 포트든 받는다.
- 화면의 오류 표시: 변환 응답 본문을 먼저 글로 읽어, JSON이 아니면 「HTTP 상태: 본문 앞 300자」를 오류로 보이고 목록 행을 이전 상태로 되돌린다. 서버 앞에 다른 프록시가 있거나 서버가 처리하지 못한 응답을 보내도 화면이 「변환 중」에 멈추지 않는다.

## 설계 판단

- 뷰어 크기 척도 TH-18(gzip한 `viewer.js`와 기본 뷰어 화면 `app.js`·`app.css`·`index.html`)에 닿지 않게 `viewer/`는 바꾸지 않았다. 검토 화면 파일은 파이썬 패키지 안에 두고 서버가 직접 내준다. 쪽 번호는 뷰어에 메시지 기능을 더하는 대신, 같은 출처라 바깥 화면이 iframe 문서를 직접 읽어 얻는다.
- OKF 요소를 엔진 프로세스 한 번으로 얻으려고 `docparse.assemble.build_document`의 본문을 `document_from_canonical(data, 정본, 그림 표, source)`로 떼어 냈다(e19051a, 구조 변경). `build_document`는 그 함수를 부르므로 두 경로의 출력은 같은 코드에서 나온다. 계약 이름·시그니처·OKF 요소·출력 모양 시험 89건이 그대로 통과했다.
- docparse 0.4.0 호환 계층의 확장자 표(`docparse.extractors.select.source_kind_of`)는 hwp·pdf·pptx·xlsx·이미지만 안다. 그 밖의 형식(hwpx·docx·md 등)도 같은 조립 규칙으로 OKF 요소를 만들어 보이되, 탭 맨 위에 「docparse 0.4.0 확장자 표(source_kind_of)에 없는 형식이다」라는 안내를 붙인다.
- OKF 조립이 예외를 내면 쪽 보기와 다른 출력은 살리고, OKF·청크 탭에 예외 종류와 메시지를 그대로 보인다.

## 화면 캡처

- 표본: 말뭉치(`REA_HWP_CORPUS`)와 프로젝트 `data` 아래 공개 표본에서 형식마다 한 건을 골라 작업 기계의 임시 폴더에 기호 링크로 모았다. 실패 표시를 보려고 ZIP 서명만 있는 가짜 docx 하나를 실제 파일로 더했다.

| 목록 id | 원본 | 형식 | 쪽 | 변환 초 | 결과 |
|---|---|---|---|---|---|
| hwp/kr_156369128_189359172.hwp | 말뭉치 `public/kr_156369128_189359172.hwp` | hwp5 | 3 | 1.314 | 쪽 보기 |
| hwp/multicolumns.hwpx | 말뭉치 `_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/multicolumns.hwpx` | hwpx | 0 | 0.446 | 흐름 보기 |
| office/govuk__TN184.docx | 프로젝트 data `docx-sample/lo-timing-20261101/govuk__TN184.docx` | docx | 2 | 1.946 | 쪽 보기(LibreOffice) |
| office/tdf134862.pptx | 프로젝트 data `pptx-sample/lo-core/tdf134862.pptx` | pptx | 1 | 1.738 | 쪽 보기(LibreOffice) |
| office/FormatKM.xlsx | 프로젝트 data `xlsx-judge/poi/test-data/spreadsheet/FormatKM.xlsx` | xlsx | 0 | 0.461 | 시트 흐름 보기 |
| other/tac-case-002.pdf | 말뭉치 `oss/rhwp/tac-case-002.pdf` | pdf | 1 | 0.444 | 쪽 보기 |
| other/hankom2.png | 말뭉치 `_clones/libhwp/img/hankom2.png` | image | 1 | 0.827 | 쪽 보기(OCR) |
| other/broken.docx | 임시 폴더의 가짜 파일 | - | - | 0.0 | `CORRUPT` |

- 근거 파일: 작업 기계의 이 worktree 안 `data/bench/review6/8c62598/summary.json`(`files` 필드의 `format`·`pages`·`seconds`·`error`)이다. `data/`는 저장소에 올리지 않는 폴더다. 같은 폴더에 캡처 11장(`hwp-markdown.png`·`hwp-chunks.png`·`hwp-okf.png`·`hwp-canonical.png`·`hwpx-okf.png`·`docx-chunks.png`·`pptx-okf.png`·`xlsx-markdown.png`·`pdf-okf.png`·`png-markdown.png`·`error-markdown.png`), 캡처 스크립트 `capture.py`, 서버 로그가 있다.
- 방법: 커밋 8c62598에서 `capture.py`가 `python -m docengine.cli review <폴더> --port 8736`을 띄우고, headless chromium(1680×1000)으로 목록의 파일을 차례로 골라 형식마다 오른쪽 탭 하나(hwp는 탭 넷)를 찍었다. 오피스 쪽 보기는 `DOCENGINE_SOFFICE_COMMAND`에 점수판 기본 틀(`docker run --rm --network none --memory {memory_mib}m ... docengine-lo:26.2.6 ... soffice`)을 주어 그렸고, 이미지 OCR은 `DOCENGINE_OCR_MODEL_DIR`에 OCR 모델 폴더를 주었다.
- 외부 요청: 같은 실행에서 화면과 뷰어 iframe이 보낸 요청 102건이 모두 `http://127.0.0.1:8736/`, `blob:`, `data:` 가운데 하나였고, 콘솔 오류(CSP 위반 포함)와 pageerror는 0건이었다(`summary.json`의 `requests`·`outside_requests`·`console_errors`).
- 쪽 변환 시간은 개발 기계(12코어, 다른 작업자 셋과 공유)에서 한 번 측정한 값이다.

## 시험

- `tests/unit/test_review_server.py`(38건, 매개변수 조합 포함): 하위 폴더까지 읽을 수 있는 파일만 목록에 오르고 숨긴 파일·폴더와 폴더 밖을 가리키는 링크 파일은 빠지는지, 변환 결과에 형식·쪽 수·시간이 있는지, 바뀌지 않은 파일을 다시 골라도 `convert_file`을 한 번만 부르는지, 같은 파일을 동시에 네 번 골라도 한 번만 변환하는지(`InFlight`), 다른 파일 다섯 건을 동시에 골라도 동시에 두 건까지만 변환하는지(`Gate`), 파일을 고치면 다시 변환해 새 markdown이 나오는지, 실패가 목록에 오류 코드로 남는지, 읽기 권한이 없는 파일이 `ENGINE_CRASH`로 목록에 남고 메시지에 서버 경로가 없는지, 권한을 고치면 다시 변환하는지, 네 출력이 나오는지, docparse 확장자 표 밖 형식에 안내가 붙는지, 뷰 패키지 파일을 결과 토큰 아래에서 내주는지, 목록 밖 id를 404로 거절하는지, 정상 응답과 라우터 404·405·처리기 404·처리 안 된 500에 모두 CSP·nosniff가 붙는지, 다른 Host(외부 이름, 루프백 이름을 앞에 붙인 외부 이름, `0.0.0.0`, 빈 값)가 400인지, 루프백 이름은 받는지, 포트를 알면 다른 포트를 400으로 거절하는지, 다른 출처의 변환 POST가 403이고 변환이 일어나지 않는지, 같은 출처는 받는지, 개수 상한을 넘으면 가장 오래 고르지 않은 결과를 버리는지, 크기 상한을 넘으면 오래된 결과를 버리되 방금 것은 남기는지, 잘못된 상한 값을 거절하는지, 실제 `docengine review` 프로세스가 127.0.0.1(`0100007F`)로만 듣고 다른 Host와 다른 포트에 400을 주는지, `--host` 인자가 없는지 본다. Host 검사가 TestClient 기본 Host(`testserver`)를 거절하므로 이 파일의 TestClient는 `base_url="http://127.0.0.1"`로 만든다(3937e47, 단언·기대값은 그대로).
- `tests/unit/test_review_browser.py`(16건, 말뭉치·chromium 필요): 3쪽 hwp의 쪽 보기, markdown 탭, 1쪽 청크, 2쪽으로 스크롤했을 때의 OKF 탭, 1쪽에서 시작해 2쪽까지 걸친 청크가 2쪽에서도 보이는지, 뷰어가 폭 맞춤으로 열리는지(1쪽 폭이 쪽 영역 폭−24px과 2px 안), 가운데 열이 오른쪽 열의 1.25~1.35배인지, 오류 칸이 생겨도 파일 이름이 두 줄 안에 드는지, 정본 탭, 흐름 보기, 실패 행의 오류 코드, 변환 응답이 JSON이 아닐 때 오류를 보이고 행을 되돌리는지, 쪽 영역에 다 들어가는 2쪽 PDF(시험이 pymupdf로 만드는 400×150pt 두 쪽)가 1쪽으로 열리고 뷰어의 이동 버튼과 쪽 번호 입력을 따라 OKF 탭이 바뀌는지, 외부 요청과 콘솔 오류가 없는지 본다. 표본 hwp는 폴더 밖 링크가 목록에서 빠지므로 말뭉치에서 복사해 둔다.
- 변형 시험: 기능마다 그 기능을 없애는 변형을 소스에 하나씩 넣고 review 시험 파일(서버 변형은 서버 시험, 화면 변형은 chromium 시험)을 돌린 뒤 되돌렸다. 커밋 6218b36에서 25개 변형 모두 해당 시험이 실패했다. 23개는 단언 실패였고, 2개는 아래 표의 괄호에 적은 대로 헤더가 없거나 예외가 그대로 올라와 실패했다. 출력은 작업 기계의 worktree `data/bench/review6/6218b36/mutations/<이름>.txt`, 판정은 같은 폴더의 `summary.json`(`state` 필드)에 있다.

| 변형 이름 | 넣은 변형 | 실패한 시험 수 |
|---|---|---|
| `D1-inflight` | `ReviewStore.convert`가 `InFlight` 없이 바로 변환 | 1 |
| `D1-gate` | `Gate.slot()`을 `contextlib.nullcontext()`로 바꿈 | 1 |
| `D1-fit-width` | `fitWhenReady`의 폭 맞춤 버튼 누르기를 아무 일 안 하게 함 | 1 |
| `D1-chunk-page-start` | 청크 쪽 거르기를 `page_start === 지금 쪽`으로 바꿈 | 1 |
| `D1-875d2b8-columns` | 가운데·오른쪽 열 비율 1.3:1을 1:1로 되돌림 | 1 |
| `D1-8c62598-list-columns` | 목록 표의 고정 배치·칸 폭을 8c62598 이전으로 되돌림 | 1 |
| `D3-scroll-only-follow` | 쪽 따라가기를 86ff5ef 이전(스크롤과 1/3 규칙만)으로 되돌림 | 3 |
| `D2-catch-outside-engine` | 엔진 밖 예외를 잡는 `except Exception`을 지움 | 1 |
| `D2-stamp-without-ctime` | 비교 값의 상태 변경 시각을 0으로 고정 | 1 |
| `D2-screen-hangs-on-non-json` | JSON이 아닌 응답에서 오류 대신 끝나지 않는 Promise를 돌려줌 | 1 |
| `D3-no-move-events` | 뷰어 문서의 click·change·keydown 듣기를 지움 | 2 |
| `D3-move-scroll-not-kept` | 이동이 일으킨 스크롤도 1/3 규칙으로 덮어씀 | 3 |
| `D4-no-host-check` | Host 검사를 건너뜀 | 7 |
| `D4-port-ignored` | 포트를 알아도 어느 포트든 받음 | 2 |
| `D4-cli-no-port` | cli가 `create_review_app`에 포트를 넘기지 않음 | 1 |
| `D4-no-origin-check` | Origin 검사를 건너뜀 | 3 |
| `D5-no-header-middleware` | `_SecurityHeaders` 미들웨어를 뺌 | 10(헤더가 없어 KeyError 9건) |
| `D5-no-500-handler` | 500 예외 처리기를 뺌 | 1 |
| `link-outside-listed` | 폴더 밖 링크 거르기를 건너뜀 | 1 |
| `keep-no-count-limit` | 개수 상한 조건을 지움 | 1 |
| `keep-no-size-limit` | 크기 상한 조건을 지움 | 1 |
| `keep-selection-not-recent` | 보관 결과를 다시 골라도 순서를 앞당기지 않음 | 1 |
| `keep-drops-newest-too` | 방금 넣은 결과도 크기 상한으로 버림 | 1 |
| `keep-env-not-validated` | 상한 환경 변수 값 검사를 건너뜀 | 4 |
| `cli-env-error-not-caught` | cli가 `ValueError` 대신 `KeyError`를 잡음 | 1(시험 안에서 ValueError가 그대로 올라옴) |

- 1라운드 검토 전의 13곳 변형(보관 결과 재사용, 크기·시각 비교, 바인딩 주소, 숨긴 파일, CSP 헤더, 목록 밖 id, 변환 실패 담기, 스크롤 따라가기, 외부 그림 요청, 오류 코드 칸, 쪽 거르기, 정본 접기, markdown 탭)은 커밋 8c62598에서 확인한 것이고 이번에 다시 넣지 않았다.
- 고치기 전 실패 출력: D2·D4·D5·기호 링크·보관 상한의 새 시험을 구현 전에 돌린 출력이 `data/bench/review6/red/`에 있다. 크기 상한 시험과 포트 인자 시험은 구현 전에는 속성·인자가 없어 단언 실패가 아니었으므로 위 표의 변형으로 판정했다.

## 1라운드 검토 반영

| 지적 | 고친 것 | 커밋 |
|---|---|---|
| D1 시험 공백 | `InFlight`·`Gate`·폭 맞춤·열 비율·목록 칸 폭·여러 쪽 청크 시험 | a0ed947 |
| D2 엔진 밖 예외 | `ENGINE_CRASH`로 목록에 남김, 상태 변경 시각 비교, 화면의 JSON 아닌 응답 처리 | cf94b96 |
| D3 짧은 문서 쪽 따라가기 | 뷰어 쪽 번호 입력으로 이동을 알고, 사용자 스크롤 뒤에만 1/3 규칙 | 86ff5ef |
| D4 Host·Origin 검사 | `_LocalOnly` 미들웨어, `create_review_app(port=)`, cli가 포트를 넘김 | 3937e47, 5c10f9b, 01bf530 |
| D5 오류 응답의 CSP | `_SecurityHeaders` 미들웨어와 500 처리기, 처리기의 중복 헤더 제거 | 0e3f170, de7141a |
| 관찰 (가) 폴더 밖 링크 | 링크를 푼 위치가 폴더 안인 파일만 목록에 올림 | 287d834 |
| 관찰 (나) 보관 상한 | 개수·크기 상한과 환경 변수, 상한 값 검사 | d291295, 6218b36 |

## 전체 시험 결과

- 전체 pytest(커밋 8c62598, 말뭉치·LibreOffice·계약 JSON·KaTeX 환경 변수를 준 실행, 38분 49초): 2563 통과, 1 실패, 2 건너뜀이었다. 실패는 REQ-NFR-043 시험(`test_req_nfr_043_every_asset_in_package_is_listed_in_third_party`)이었다. 이 시험은 패키지 안의 `.py`가 아닌 파일을 모두 `THIRD_PARTY.md`에 적었는지 보는데, 새 화면 파일 셋이 빠져 있었다. 셋을 적은 뒤 그 시험 모듈을 다시 돌려 통과했다. 건너뜀 2건은 worktree `data/`에 요구사항 정의서 평문(`requirements-rev135.txt`)을 링크하지 않아서였고, 링크한 뒤 `tests/unit/test_trace_requirements.py`와 함께 다시 돌려 두 모듈 61건이 통과했다.
- `ruff check src tests`, `ruff format --check src tests`, `mypy src`가 통과했다.

## 한계와 다음에 볼 것

- 결과는 서버 메모리에만 있다. 보관 상한은 파이썬 객체 크기의 합으로 세므로 프로세스 RSS는 상한보다 크다.
- 서버는 저장소 checkout의 `viewer/dist/app`을 내준다. 설치한 배포물(wheel)에는 뷰어 빌드 산출물이 없으므로, 그 경우 명령은 「기본 뷰어 화면 빌드 산출물이 없다」로 끝난다(종료 코드 2).
- 오피스 형식은 LibreOffice 명령(`DOCENGINE_SOFFICE_COMMAND`)이 없으면 쪽 모델 없이 흐름 보기로 나온다. 목록의 쪽 수는 그때 0이다.
- 쪽 맞춤 표시는 쪽 번호를 아는 항목만 거른다. `page`가 없는 OKF 요소와 쪽 범위가 비어 있는 청크는 체크를 켜면 보이지 않는다. 탭 맨 위 안내의 전체 개수로 빠진 수를 알 수 있다.
- 쪽 보기에서 요소나 청크를 눌러 그 자리를 뷰어에 강조하는 반대 방향 연결은 만들지 않았다.
