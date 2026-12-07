# docengine

문서 파일 하나를 읽어 두 가지를 함께 만드는 파이썬 엔진이다. 하나는 RAG·LLM 에이전트가 읽을 파싱 본문(공통 규격 markdown과 검색용 청크)이고, 다른 하나는 브라우저 뷰어가 그릴 쪽 보기다. 이름은 임시다.

개발 중인 저장소다. 아래 값은 개발 기계에서 측정한 것이고 합격 판정이 아니다.

## 읽는 형식

| 형식 | 방식 |
|---|---|
| hwp 5.0 | [rea-hwp](https://github.com/honeyuheony/rea-hwp)로 조판한다 |
| pdf | PDFium으로 글자와 선을 읽고 규칙으로 제목·표·읽는 차례를 복원한다 |
| docx, pptx, xlsx, doc, ppt, xls, odt, odp, ods | 문서 구조는 직접 읽고, 쪽 보기는 LibreOffice로 조판한다 |
| 이미지 | OCR 모델이 있으면 글을 읽는다 |
| csv, md, txt, html | 직접 읽는다 |
| hwpx | 문서 구조를 직접 읽는다. 조판 엔진이 없어 쪽 보기 대신 흐름 보기만 낸다. hwp 5.0과 같은 `[hwp]` 설치 묶음이 있어야 한다 |

변환 메모리는 프로세스마다 운영체제 상한으로 묶는다. 엔진은 문서마다 따로 띄운 프로세스에서 돌고, 그 프로세스가 시작할 때 주소 공간 상한(`RLIMIT_AS`)을 건다. 명령줄과 변환 서버는 정본 JSON·markdown·청크·뷰 패키지 끝 파일도 그 프로세스 안에서(보관해 둔 결과나 다른 요청이 진행 중이던 공유 결과를 쓸 때는 같은 상한을 건 별도 프로세스에서) 만든다. 상한을 넘으면 그 프로세스만 끝나고 호출자는 `LIMIT_EXCEEDED`(서버는 422, 첫 쪽을 보낸 뒤면 패키지 끝 `error.json`)를 받는다. 기본 상한은 2,048MiB이고, 정상 문서가 그보다 많이 쓰는 hwp5는 6,144MiB, docx는 3,584MiB, 이미지는 3,072MiB다. 환경 변수 `DOCENGINE_MEMORY_LIMIT_MIB`(MiB 단위 양의 정수)를 주면 모든 형식에 그 값을 쓴다. 엔진이 직접 띄운 LibreOffice(`soffice`)는 그 프로세스의 상한을 물려받는다. docker 컨테이너는 `RLIMIT_AS`를 물려받지 않으므로, LibreOffice 명령 틀(`DOCENGINE_SOFFICE_COMMAND`)에 `--memory {memory_mib}m --memory-swap {memory_mib}m`을 적어 그리는 파일 형식의 상한을 컨테이너 메모리 상한으로 넘긴다. 점수판의 기본 틀은 이렇게 적혀 있다. 컨테이너가 상한을 넘으면 docker가 soffice를 끝내고, 문서 모델은 그대로 둔 채 쪽 보기만 `RENDER_DEGRADED`로 남는다. 엔진과 출력 생성 프로세스는 numpy를 처음 import할 때 OpenBLAS가 코어 수만큼 버퍼를 잡다 상한에 걸리지 않게 `OPENBLAS_NUM_THREADS=1`로 시작한다. 운영자가 `OPENBLAS_NUM_THREADS`·`GOTO_NUM_THREADS`·`OMP_NUM_THREADS` 가운데 하나를 정했으면 그 값을 쓴다. 작게 만든 입력 하나로 2GiB 넘게 쓰던 9가지(docx·odt·pptx·ods·xlsx·md 두 가지·html·hwpx)는 명령줄과 서버에서 모두 이 상한 안에서 `LIMIT_EXCEEDED`로 끝난다. 측정한 값과 상한을 정한 근거는 [docs/mission/guard5.md](docs/mission/guard5.md)에 있다.

이 상한에는 여섯 가지 한계가 있다. 첫째, 리눅스에서만 지켜진다. macOS는 `RLIMIT_AS`를 지키지 않고 Windows에는 없으므로 그 운영체제에서는 컨테이너 메모리 상한을 따로 걸어야 한다. 둘째, 파이썬 API는 엔진만 묶는다. `api.parse`가 돌려준 정본으로 `api.to_json`·`api.chunk`를 부르면 그 일은 호출자 프로세스에서 상한 없이 돈다. 셋째, 호출자의 주 모듈이 import하며 미리 잡은 주소 공간(spawn 자식의 평소 시작 크기 128MiB를 넘는 몫)은 상한에 더해 주므로, 그 공간을 변환이 실제로 쓰면 그만큼 상한을 넘는다. 넷째, 서버는 결과 보관을 위해 변환에 성공한 정본을 서버 프로세스로 받으므로, 상한 아래에서 큰 정본을 만드는 문서는 서버 프로세스 메모리를 그만큼 쓴다. 다섯째, docker 명령 틀에 `{memory_mib}`를 넘기지 않으면 컨테이너 안 soffice는 묶이지 않는다. 컨테이너 상한은 주소 공간이 아니라 cgroup 메모리(RSS와 페이지 캐시)를 세고, 엔진 프로세스와 따로 걸리므로 LibreOffice를 쓰는 변환 하나는 상한의 두 배까지 쓸 수 있다. 여섯째, 상한을 수백 MiB로 낮추면 docker 클라이언트, glibc, OpenBLAS 같은 네이티브 코드가 할당에 실패해 `LIMIT_EXCEEDED`가 아니라 `ENGINE_CRASH`나 `RENDER_DEGRADED`로 끝날 수 있다. 예를 들어 기본보다 훨씬 낮은 상한(측정: 180·200MiB의 hwp 한 문서)에서는 OpenBLAS가 버퍼를 잡지 못하고 exit(1)해 `ENGINE_CRASH`로 끝난다. 기본 상한에서는 나지 않는다. 상한은 프로세스 하나에 걸리므로 동시 요청 수만큼 곱해진다.

## 구성

- `src/docengine`: 엔진(파이썬 API와 명령줄 도구 `docengine`), 변환 서버, 점수판
- `src/docparse`: 사내 라이브러리 docparse 0.4.0의 import 경로를 그대로 제공하는 호환 계층. 회사에서 docparse 0.4.0으로 뽑은 계약 JSON(2026-11-16) 기준으로 이름 30개의 시그니처·반환 형·예외 `code`·`frozen` 여부가 모두 맞는다. 3차 대조에서 회사가 docparse 소스를 읽고 알려 준 규칙으로 hwp 기본 출력의 선 없는 표 풀기, 머리말 안 표, 각주 줄 묶음, 칸 안 각주, 스타일 이름과 개조식 묶음에 따른 제목 판정, 표 서식(원본 칸·글자 모양 기록 값), `split_note_line`·`release_orphan_cell_pictures`·`Layout`을 맞췄다. 규칙이 정하지 않은 갈래는 추론으로 채웠고 [docs/compat/mapping.md](docs/compat/mapping.md)의 「회사에서 확인할 것」에 모았다. hwp 제목은 기본값에서 docparse처럼 스타일 이름과 개조식 묶음으로만 정하므로, 스타일 없이 만든 문서는 제목과 청크 절 경로가 비어 나온다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 docparse 규칙으로 정한 제목은 그대로 두고 docengine 엔진이 제목으로 본 줄을 제목으로 더한다([docs/compat/mapping.md](docs/compat/mapping.md)의 「엔진 제목 선택지」). 칸 문단 모양처럼 docengine 정본에 없는 값은 빈 값으로 두고 경고를 남기며, 규칙을 모르는 호출(`HwpExtractor`의 메서드, `runs_for`, hwp 밖 형식의 `extractor_for`·`build_rea_layout` 등)은 경고를 남기고 오류를 낸다. 이 배포물은 최상위 패키지 `docparse`를 함께 설치하므로 실제 docparse와 한 환경에 둘 수 없다. 대조 절차는 [docs/compat/README.md](docs/compat/README.md)에, 이름별 상태는 [docs/compat/mapping.md](docs/compat/mapping.md)에 있다
- `viewer`: 브라우저 모듈과 기본 뷰어 화면
- `docs/spec`: 요구사항 목록, 정본·청크·markdown·뷰 패키지 규격, HTTP API
- `docs/api`: 파이썬 API와 명령줄 설명
- `docs/mission`: 2026-11-12 기준선과 측정 기록
- `corpus/manifest`: 평가 묶음의 파일 목록. 문서 원본은 저장소에 없다

## 설치

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요하다.

```bash
git clone https://github.com/honeyuheony/docengine
cd docengine
uv sync --all-extras
```

rea-hwp는 패키지 색인에 없고 GitHub의 고정된 커밋에서 설치된다. 인터넷이 막힌 환경에서는 rea-hwp wheel을 따로 만들어 가져가야 한다. 오피스 형식의 쪽 보기에는 LibreOffice가 따로 필요하다.

```bash
uv run docengine --help
uv run docengine md 문서.hwp
```

## 검토 화면

파일마다 쪽 보기가 원본과 같은지와 LLM이 받을 파싱 출력이 맞는지를 나란히 보는 로컬 화면이다. 저장소를 내려받은 작업 폴더(checkout)에서 `viewer`를 먼저 빌드한다(`npm ci && npm run build`).

```bash
uv run docengine review 문서폴더 --port 8010
```

화면은 `http://127.0.0.1:8010/`에서 열리고 이 기계 밖에서는 열리지 않는다. 왼쪽 목록은 하위 폴더까지 읽을 수 있는 확장자의 파일을 보이고, 고른 파일의 형식·쪽 수·변환 시간·오류 코드를 채운다. 가운데는 기본 뷰어 화면이 그린 쪽 보기다. 쪽 모델이 없는 형식(hwpx, LibreOffice가 없을 때의 오피스 형식 등)은 흐름 보기로 나온다. 오른쪽 탭은 markdown(`to_markdown`), 청크(`docparse.chunk_document`의 절 경로·글자 수·쪽), OKF 요소(docparse 0.4.0 호환 계층이 내는 문서 요소 형식, `docparse.build_document`와 같은 조립), 접어서 여는 정본 JSON이다. 청크·OKF 탭은 화면을 띄울 때 준 `DOCPARSE_ENGINE_HEADINGS` 값을 따르므로, 엔진 제목을 더한 출력을 보려면 `DOCPARSE_ENGINE_HEADINGS=1 docengine review <폴더>`로 띄운다. 청크·OKF 탭은 기본으로 쪽 보기에서 지금 보는 쪽의 항목만 보인다. 변환은 다른 명령처럼 메모리 상한을 건 엔진 프로세스에서 파일마다 한 번 하고, 결과는 서버 메모리에 둔다. 같은 파일을 다시 고르면 보관한 결과를 쓰고, 파일의 크기·수정 시각·상태 변경 시각(권한만 고쳐도 바뀐다)이 바뀌면 다시 변환한다. 변환에 실패한 파일은 오류 코드와 함께 목록에 남는다. 읽기 권한이 없는 파일처럼 엔진 밖에서 실패한 경우는 `ENGINE_CRASH`로 표시한다. 오피스 형식의 쪽 보기를 보려면 `DOCENGINE_SOFFICE_COMMAND`로 LibreOffice 명령을 준다.

- 결과 보관 상한: 서버는 최근에 고른 결과부터 16건, 합계 512MiB(보관한 파이썬 객체 크기의 합, 프로세스 메모리는 이보다 크다)까지 두고, 넘으면 가장 오래 고르지 않은 결과부터 버린다. 방금 변환한 결과 하나는 크기 상한을 넘어도 남긴다. 상한은 `DOCENGINE_REVIEW_MAX_RESULTS`(1 이상의 정수)와 `DOCENGINE_REVIEW_MAX_MIB`(0보다 큰 수)로 바꾸며, 값이 잘못되면 명령이 종료 코드 2로 끝난다. 버린 파일은 목록에서 처음 상태로 돌아가고, 다시 고르면 다시 변환한다.
- 기호 링크: 폴더 안의 링크 파일은 링크를 푼 실제 위치가 그 폴더 안일 때만 목록에 오른다. 폴더 밖을 가리키는 링크 파일은 목록에서 빠지고, 폴더를 가리키는 링크는 따라 들어가지 않는다. 폴더 밖 문서를 함께 보려면 링크 대신 복사한다.
- 접속 제한: 서버는 요청의 Host가 `127.0.0.1` 또는 `localhost`이고 포트가 `--port` 값일 때만 응답하고, 그 밖의 Host에는 400(`BAD_HOST`)을 돌려준다. 외부 도메인 이름을 127.0.0.1로 풀리게 해서 다른 웹 페이지가 이 화면의 문서를 읽는 방식(DNS 재바인딩)을 막으려는 것이다. 변환 요청(POST)에 다른 출처의 Origin이 붙어 있으면 403(`BAD_ORIGIN`)으로 거절한다. 오류 응답을 포함한 모든 응답에 엄격한 CSP(브라우저가 불러올 수 있는 출처를 정하는 응답 헤더, Content-Security-Policy)와 `X-Content-Type-Options: nosniff`를 붙인다.

## 시험

```bash
uv run pytest -q
uv run ruff check src
```

시험 가운데 상당수는 평가용 문서 말뭉치와 그 정답 PDF를 읽는다. 말뭉치 위치는 환경 변수 `REA_HWP_CORPUS`로 주며, 주지 않았거나 그 폴더가 없으면 말뭉치를 읽는 시험은 사유를 밝히고 건너뛴다. 실제 LibreOffice로 도는 시험은 `DOCENGINE_TEST_LO_COMMAND`와 `DOCENGINE_TEST_LO_IMAGE`가 있을 때만 돈다. 뷰어 시험은 `npm`과 `viewer/node_modules`(`viewer`에서 `npm ci && npm run build`)가 없으면, 점수판의 브라우저 시험은 playwright chromium이 없으면 건너뛴다. 건너뛰는 조건은 `tests/external_inputs.py`에 모여 있다. `REA_HWP_CORPUS` 경로를 잘못 적어도 말뭉치 시험 400여 건이 실패 없이 건너뛰므로, 말뭉치로 검사할 때는 `pytest -rs`로 건너뜀 수와 사유를 확인한다. 뷰어 인수 시험(`viewer`에서 `npm run test:acceptance`)은 건너뛰지 않는다. 시험 패키지를 말뭉치 문서로 만들므로 `REA_HWP_CORPUS`가 없으면 `tests/make_fixture.py`가 그 변수를 달라는 메시지를 내고 멈추며, 시험 20건이 모두 실패한다. 이 시험은 `REA_HWP_CORPUS=<말뭉치 폴더> npm run test:acceptance`로 돌린다.

## 지금 수준

2026-12-07~08 개발 기계(CPU 12개, 메모리 27GB)에서 커밋 59eacdc로 측정한 값이고, 말뭉치가 없는 기계에서는 재현할 수 없다. 자세한 표와 측정 명령은 [docs/mission/together11.md](docs/mission/together11.md)에, 그 전 측정은 [docs/mission/together10.md](docs/mission/together10.md), [docs/mission/together9.md](docs/mission/together9.md), [docs/mission/together8.md](docs/mission/together8.md), [docs/mission/together7.md](docs/mission/together7.md), [docs/mission/together6.md](docs/mission/together6.md), [docs/mission/together5.md](docs/mission/together5.md), [docs/mission/together4.md](docs/mission/together4.md), [docs/mission/together3.md](docs/mission/together3.md), [docs/mission/together2.md](docs/mission/together2.md), [docs/mission/together.md](docs/mission/together.md), [docs/mission/baseline.md](docs/mission/baseline.md)에 있다. hwp 5.0은 rea-hwp 0.2.22(공개 저장소 커밋 b81523f)로 조판한다. 오피스 pptx의 글자 원점처럼 실행마다 흔들리는 문서가 있는 값은 together4.md·together5.md·together6.md·together7.md·together8.md·together9.md·together10.md에 그 사실과 함께 적었다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| hwp5 548건: 가장 큰 문서(16,384쪽)의 그리기 시간 | 78~79초(단독 두 번), 처리 시간 상한 240초 |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS / 제목 F1 | 0.904 / 0.821 / 0.693 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 24건 / 29건 |
| pptx 45건: 무결 | 39건 |
| xlsx 인쇄 보기 6건: 무결 | 1건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 40 / 448(약 388만 글자 중) |
| hwp5 547건 청크: 절 경로가 채워진 청크 | 8,279 / 10,349(80.0%) |

LLM·RAG용 파싱 출력의 품질은 공개 문서 369건으로 만든 정답 묶음 `parse-gold`로 측정한다(`docengine bench --corpus parse-gold`, 척도 정의는 [docs/spec/parse-quality.md](docs/spec/parse-quality.md), 정답 입력 자료는 저장소에 넣지 않고 [corpus/manifest/parse-gold.csv](corpus/manifest/parse-gold.csv)에 출처와 라이선스만 적었다). 정답은 원본에 적힌 구조(개요 수준, 표 병합 표시)에서 docengine과 따로 만든 것이라, docx·xlsx의 값이 1.0에 가깝다는 것은 원본 구조를 잃지 않는다는 뜻이고 서식만으로 만든 제목이나 선 없는 표를 찾는다는 뜻은 아니다. hwpx는 개요 제목이 없는 문서 136건 가운데 34건에 사람이 화면에서 표시한 겉모양 제목(글자 크기·굵기로 제목 구실을 하는 줄)을 정답에 더했다. 이미지는 OCR 모델이 있을 때의 값이고, 영어 30건(opendataloader-bench PDF를 그린 그림과 그 정답 markdown)과 한국어 26건(한글 문서를 한글 2022로 변환한 PDF 한 쪽을 그린 그림과 그 PDF의 책갈피·글 층·선에서 만든 정답)을 따로 적는다.

| 형식(문서 수) | 제목 F1 | 표 칸 일치 | 글자 재현 | 읽는 차례 |
|---|---|---|---|---|
| docx(73) | 0.995 | 1.000 | 0.99999 | 1.000 |
| pptx(73, 매크로 포함 파일 1건 거부) | 0.952 | 1.000 | 0.942 | 0.996 |
| xlsx(24) | 정답 제목 없음 | 0.971 | 1.000 | 1.000 |
| hwpx(143) | 0.878 | 0.998 | 0.99989 | 1.000 |
| 이미지 영어(30) | 0.737 | 0.717 | 0.966 | 0.972 |
| 이미지 한국어(26) | 0.348 | 0.304 | 0.972 | 0.993 |

파일마다 쪽 보기와 이 파싱 출력을 눈으로 대조하려면 위 「검토 화면」의 `docengine review <폴더>`를 쓴다. 합친 커밋에서 hwp·hwpx·docx·pptx·xlsx·pdf·이미지 파일과 깨진 파일을 차례로 열어, 외부 요청과 화면 오류 없이 쪽 보기(쪽 모델이 없는 형식은 흐름 보기)와 markdown·청크·OKF·정본 탭이 나오는 것을 확인했다.

본문 보존의 누락 40글자는 한 문서에서 나눈 표마다 되풀이한 머리글 행 글자다. 측정 스크립트를 이 기계에서 다시 만들면서 청크를 나누는 설정이 바뀌어 생긴 값이고, 같은 스크립트로 잰 18f2f1f(네 번째 묶음)도 40이다. 청크 수와 절 경로가 채워진 청크 수는 아래 약한 제목 규칙이 제목을 더한 39건에서 바뀌었다(together7의 10,249 / 8,100에서 10,349 / 8,279).

16,384쪽 문서의 그리기 시간은 18f2f1f에서 같은 기계로 192초였다. 쪽마다 같은 그림을 다시 풀고 해시하던 일을 문서 한 건에 한 번으로 줄였다. 이 문서를 뷰 패키지까지 만드는 엔진 프로세스의 주소 공간 최댓값은 3,664MiB로 hwp5 상한(6,144MiB) 안이다. 다른 무거운 작업과 겹쳐 1분 부하가 5~10일 때는 이 고침을 넣은 코드에서 131초까지 늘어난 적이 있다.

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 그래서 LibreOffice로 조판할 때마다 저장소에 든 OFL 파생 글꼴 두 가지(Docengine Tall Sans, Docengine Narrow Mono)를 문서마다 만드는 임시 프로필에 넣고, 정답 PC에 없는 Humnst777 Lt BT와 LibreOffice에 같은 폭의 글꼴이 없는 Consolas를 이 글꼴로 바꿔 그린다. 이 바꾸기는 docx만이 아니라 LibreOffice를 거치는 모든 형식(pptx, 인쇄 영역이 있는 xlsx, odt·odp·ods, OOXML로 바꾼 doc·ppt·xls)에 똑같이 들어간다. `DOCENGINE_FONT_DIR`로 원본 글꼴 폴더를 주면 바꾸기 표와 파생 글꼴을 모두 쓰지 않는다. 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.

hwp 제목은 문단 모양의 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등), 문단 스타일 이름, 문서 제목 조건으로도 고른다. 기본값은 확신이 높은 강한 제목을 올리고, 본문과 같은 크기라도 굵게 쓴 번호 줄(「가. 과업목적」)은 같은 꼴이 둘 이상이면 올린다. 기호로 시작하는 줄(「□ …」)은 같은 기호·자리·단계에서 아래에 본문이 딸린 줄이 둘 이상일 때만 약한 제목으로 올리고, 글자 크기·굵기만으로 고른 번호 없는 줄은 올리지 않는다. 규제영향분석서처럼 같은 서식을 되풀이하는 문서에서는 같은 글로 되풀이되는 굵은 괄호 머리(「< 규제 개요 >」) 가운데 바로 뒤에 본문이 있고 다음 번호 제목이 1로 다시 시작하는 줄도 올려, 앞 서식의 번호 절을 거기서 닫는다. 새 번호 절이 상위 절 머리를 못 고르는 문서에서는 뒤 내용을 덮는다. 원본에서 그 위 절 머리가 새로 시작하는데 엔진이 그 머리(번호 없는 큰 줄, 굵지 않은 서식 머리, 「6 경고 및 표시」처럼 번호 체계로 읽지 못하는 줄, 목차로 잘못 본 별첨 상자 등)를 고르지 못하면 새 절이 다음 제목 앞까지 이어진다. 표가 문단에 붙은 번호 절(「② 이해관계자 의견수렴」)은 본문 없는 목록 줄로 보고 지우므로, 앞 절(「① 대안의 비교」)이 그 표까지 덮는다. H1에서 제목이 바뀐 58건의 경로가 바뀐 청크 1,469개 가운데 136개는 1c41354에서 맞던 경로 대신 이렇게 틀린 조상을 받는다([docs/mission/weakhead8.md](docs/mission/weakhead8.md) 4.4절). 위 표의 80.0%는 경로가 채워진 비율이고 맞는 비율이 아니다. 경로가 맞는지는 규칙을 다듬으며 읽은 표본 84건에서만 확인했다. docparse 0.4.0 호환 계층은 기본값에서 docparse처럼 스타일 이름과 개조식 묶음으로만 제목을 정한다. 개조식 묶음에서는 유니코드 로마 숫자 장 줄을 표지로 보지 않고, 「o」 뒤에 공백이 오면 ○처럼 기호 머리로 보며, 제목이 하나도 없는 문서는 맨 바깥 단독 항목도 제목으로 올린다([docs/mission/head10.md](docs/mission/head10.md)). 그런 문서에서는 제목처럼 읽히는 「1.」 줄이 첫머리 요약 문장 기호 줄(◇ 등)의 항목도 닫는다. 또 문서의 다른 제목 유무와 관계없이 올라간 항목 아래 하나뿐인 「o」·「ㅇ」 줄은 묶음 조건을 채우면 제목이 된다([docs/mission/head11.md](docs/mission/head11.md)). hwp 5.0 문단·제목 글은 docparse처럼 공백 묶음을 빈칸 하나로 접고, 낱자를 띄운 말을 붙이며, 가로줄 글자만 있는 장식 줄을 내지 않는다([docs/mission/text10.md](docs/mission/text10.md)). 표 칸 글도 낱자를 띄운 말을 붙이고, 표 격자는 장식 줄을 문단으로 남기며, 묶음 승격으로 올린 제목은 줄 머리 표지 글자를 `list_marker`로 남긴다([docs/mission/form11.md](docs/mission/form11.md)). 호환 계층 청크도 docparse처럼 그 제목으로 나눈 절마다 끊고, 80자 미만 절만 이웃 절에 붙이며, 양식 머리말로 표시한 요소(`in_metadata`)를 넣지 않는다([docs/mission/chunk10.md](docs/mission/chunk10.md)). 상한을 넘는 절은 제목처럼 읽히는 「1.」·「가.」 번호 줄마다 하위 절로 나누고, 80자 미만 하위 절만 이웃 하위 절에 붙인다. 이 규칙은 6차 대조 입찰 공고의 docparse 청크 경계에서 추론했다([docs/mission/chunk11.md](docs/mission/chunk11.md)). H1 545건(암호 문서 2건 제외)의 호환 계층 청크 가운데 절 경로가 채워진 청크는 7,923 / 9,839(80.53%)다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 docparse 제목은 그대로 두고 엔진이 제목으로 본 줄을 주변 docparse 제목에 단계를 맞춰 더한다. 40자를 넘는 줄은 문장 끝이 없고 빼면 내용이 앞 형제 제목 아래로 넘어갈 때만 더한다. 켬에서는 제목이 5,846개에서 6,777개로 늘고, 절 경로가 채워진 청크가 8,740 / 10,106(86.48%)가 된다. 더한 제목의 단계가 바로 뒤 docparse 제목보다 깊어 범위가 비는 경우는 0건이다. 단계 맞춤으로 더한 제목을 50개씩 두 번 뽑아 읽었을 때 틀린 제목은 2개와 3개였다([docs/mission/headopt8.md](docs/mission/headopt8.md)). 이 변수를 주지 않은 출력은 약한 제목 규칙을 넣은 뒤(ee367f3)까지 변수를 더하기 전 커밋(3eac41b)과 545건 모두 같았다(문서·청크·표 격자 출력 repr의 SHA-256으로 비교). 0·1 밖의 값을 주면 경고를 남기고 주지 않은 것과 같이 동작한다. 그 뒤 표 칸 줄마다 빈칸·U+00A0·U+3000 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷게 해(docparse가 칸 줄을 다듬는 규칙, 회사 3차 대조), 끔·켬 모두 202건에서 칸 글과 그 글에서 나온 문단 글·제목 글·절 경로·청크 경계가 바뀌었다. 바뀐 값은 빈칸만 다르고, 공백을 걷어 비교하면 문서와 표 격자 출력이 545건 모두 같다. 호환 계층은 `importlib.metadata.version("docparse")`와 rea 서식의 `docparse_version`으로 docparse와 같은 `0.4.0`을 내고, docengine 판은 `docparse.engine_version()`으로 얻는다. `read_table_grid`는 `HwpExtractor(visible_tables=False).extract_with_layout`을 거쳐 표 격자를 만들고, 표 서식의 빈 `style`에 경고를 남기지 않는다([docs/mission/table10.md](docs/mission/table10.md)). `read_hwp_view`는 파일을 한 번 읽어 같은 추출기 메서드로 표 격자를 만들고, rea 서식은 쪽마다 docparse 모양 글 층(`<svg class="text-layer"`)을 담는다([docs/mission/view11.md](docs/mission/view11.md)).

변환 서버는 결과 보관·진행 중 요청을 공유하는 키에 비밀번호와 파일 이름을 넣어, 틀린 비밀번호나 다른 파일 이름의 요청이 남의 결과를 받지 않는다. 진행 중 변환을 기다리던 요청은 변환을 맡은 요청이 정본을 만든 뒤 그 요청의 출력(outputs) 단계에서 실패하면 그 오류를 받지 않고 스스로 다시 변환한다. 그때만 같은 문서를 한 번 더 변환한다. 서명 비밀값을 주면 convert·render·locate 모두 HMAC 서명이 맞지 않는 요청을 거절하고, 요청 크기 상한은 길이를 알리지 않은 본문에도 적용된다.

## 라이선스

MIT. 의존 라이브러리는 배포물에 넣지 않고 설치할 때 따로 받는다. 설치된 패키지 메타데이터에서 확인한 의존 라이브러리의 라이선스와, 확인하지 못한 것(OCR·VLM 모델 가중치 등)은 [THIRD_PARTY.md](THIRD_PARTY.md)에 있다. 고지문은 [NOTICE](NOTICE)에 있다.
