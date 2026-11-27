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
- `src/docparse`: 사내 라이브러리 docparse 0.4.0의 import 경로를 그대로 제공하는 호환 계층. 회사에서 docparse 0.4.0으로 뽑은 계약 JSON(2026-11-16) 기준으로 이름 30개의 시그니처·반환 형·예외 `code`·`frozen` 여부가 모두 맞는다. 3차 대조에서 회사가 docparse 소스를 읽고 알려 준 규칙으로 hwp 기본 출력의 선 없는 표 풀기, 머리말 안 표, 각주 줄 묶음, 칸 안 각주, 스타일 이름과 개조식 묶음에 따른 제목 판정, 표 서식(원본 칸·글자 모양 기록 값), `split_note_line`·`release_orphan_cell_pictures`·`Layout`을 맞췄다. 규칙이 정하지 않은 갈래는 추론으로 채웠고 [docs/compat/mapping.md](docs/compat/mapping.md)의 「회사에서 확인할 것」에 모았다. 칸 문단 모양처럼 docengine 정본에 없는 값은 빈 값으로 두고 경고를 남기며, 규칙을 모르는 호출(`HwpExtractor`의 메서드, `runs_for`, hwp 밖 형식의 `extractor_for`·`build_rea_layout` 등)은 경고를 남기고 오류를 낸다. 이 배포물은 최상위 패키지 `docparse`를 함께 설치하므로 실제 docparse와 한 환경에 둘 수 없다. 대조 절차는 [docs/compat/README.md](docs/compat/README.md)에, 이름별 상태는 [docs/compat/mapping.md](docs/compat/mapping.md)에 있다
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

## 시험

```bash
uv run pytest -q
uv run ruff check src
```

시험 가운데 상당수는 평가용 문서 말뭉치와 그 정답 PDF를 읽는다. 말뭉치 위치는 환경 변수 `REA_HWP_CORPUS`로 주며, 주지 않았거나 그 폴더가 없으면 말뭉치를 읽는 시험은 사유를 밝히고 건너뛴다. 실제 LibreOffice로 도는 시험은 `DOCENGINE_TEST_LO_COMMAND`와 `DOCENGINE_TEST_LO_IMAGE`가 있을 때만 돈다. 뷰어 시험은 `npm`과 `viewer/node_modules`(`viewer`에서 `npm ci && npm run build`)가 없으면, 점수판의 브라우저 시험은 playwright chromium이 없으면 건너뛴다. 건너뛰는 조건은 `tests/external_inputs.py`에 모여 있다. `REA_HWP_CORPUS` 경로를 잘못 적어도 말뭉치 시험 400여 건이 실패 없이 건너뛰므로, 말뭉치로 검사할 때는 `pytest -rs`로 건너뜀 수와 사유를 확인한다.

## 지금 수준

2026-11-27 개발 기계(CPU 12개, 메모리 27GB)에서 커밋 f486088로 측정한 값이고, 말뭉치가 없는 기계에서는 재현할 수 없다. 자세한 표와 측정 명령은 [docs/mission/together5.md](docs/mission/together5.md)에, 그 전 측정은 [docs/mission/together4.md](docs/mission/together4.md), [docs/mission/together3.md](docs/mission/together3.md), [docs/mission/together2.md](docs/mission/together2.md), [docs/mission/together.md](docs/mission/together.md), [docs/mission/baseline.md](docs/mission/baseline.md)에 있다. hwp 5.0은 rea-hwp 0.2.22(공개 저장소 커밋 b81523f)로 조판한다. 오피스 pptx의 글자 원점처럼 실행마다 흔들리는 문서가 있는 값은 together4.md·together5.md에 그 사실과 함께 적었다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| hwp5 548건: 가장 큰 문서(16,384쪽)의 그리기 시간 | 80~85초(단독 두 번), 처리 시간 상한 240초 |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS / 제목 F1 | 0.904 / 0.821 / 0.693 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 22건 / 27건 |
| pptx 45건: 무결 | 39건 |
| xlsx 인쇄 보기 6건: 무결 | 1건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 40 / 448(약 388만 글자 중) |
| hwp5 547건 청크: 절 경로가 채워진 청크 | 8,098 / 10,248(79.0%) |

본문 보존의 누락 40글자는 한 문서에서 나눈 표마다 되풀이한 머리글 행 글자다. 측정 스크립트를 이 기계에서 다시 만들면서 청크를 나누는 설정이 바뀌어 생긴 값이고, 같은 스크립트로 잰 18f2f1f(네 번째 묶음)도 40이다. 청크 수와 절 경로가 채워진 청크 수는 네 번째 묶음과 같다.

16,384쪽 문서의 그리기 시간은 18f2f1f에서 같은 기계로 192초였다. 쪽마다 같은 그림을 다시 풀고 해시하던 일을 문서 한 건에 한 번으로 줄였다. 이 문서를 뷰 패키지까지 만드는 엔진 프로세스의 주소 공간 최댓값은 3,664MiB로 hwp5 상한(6,144MiB) 안이다. 다른 무거운 작업과 겹쳐 1분 부하가 5~10일 때는 이 고침을 넣은 코드에서 131초까지 늘어난 적이 있다.

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.

hwp 제목은 문단 모양의 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등), 문단 스타일 이름, 문서 제목 조건으로도 고른다. 기본값은 확신이 높은 강한 제목만 올리고, 기호로 시작하는 줄(「□ …」)이나 글자 크기·굵기만으로 고른 줄은 올리지 않는다. 위 표의 79.0%는 경로가 채워진 비율이고 맞는 비율이 아니다. 경로가 맞는지는 규칙을 다듬으며 읽은 표본 84건에서만 확인했다.

변환 서버는 결과 보관·진행 중 요청을 공유하는 키에 비밀번호와 파일 이름을 넣어, 틀린 비밀번호나 다른 파일 이름의 요청이 남의 결과를 받지 않는다. 진행 중 변환을 기다리던 요청은 변환을 맡은 요청이 정본을 만든 뒤 그 요청의 출력(outputs) 단계에서 실패하면 그 오류를 받지 않고 스스로 다시 변환한다. 그때만 같은 문서를 한 번 더 변환한다. 서명 비밀값을 주면 convert·render·locate 모두 HMAC 서명이 맞지 않는 요청을 거절하고, 요청 크기 상한은 길이를 알리지 않은 본문에도 적용된다.

## 라이선스

MIT. 의존 라이브러리는 배포물에 넣지 않고 설치할 때 따로 받는다. 설치된 패키지 메타데이터에서 확인한 의존 라이브러리의 라이선스와, 확인하지 못한 것(OCR·VLM 모델 가중치 등)은 [THIRD_PARTY.md](THIRD_PARTY.md)에 있다. 고지문은 [NOTICE](NOTICE)에 있다.
