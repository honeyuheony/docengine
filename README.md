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

hwpx는 읽지 않는다. 파이썬 API, 명령줄, 변환 서버는 hwpx 파일의 형식을 알아보지만 `MISSING_COMPONENT`(서버는 501)로 끝낸다. hwpx 읽기 코드는 저장소에 있으나, 작은 파일 하나로 메모리를 3GiB 가까이 쓰게 하는 입력을 아직 막지 못해 엔진으로 등록하지 않았다.

등록된 형식에도 작게 만든 입력 하나로 문서 하나의 처리가 메모리를 2GiB 넘게 쓰게 하는 길이 남아 있다(docx·odt·pptx·ods·xlsx·md·html에서 측정했고, 1,162바이트 docx 하나는 변환만으로 2GiB를 넘었다). 그러므로 믿을 수 없는 파일을 받는 변환 서버는 컨테이너나 운영체제의 메모리 상한 아래에서 돌려야 한다. 측정한 입력과 막은 길·막지 못한 길의 목록은 [docs/mission/table-guard.md](docs/mission/table-guard.md)에 있다.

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

2026-11-16~17 개발 기계에서 커밋 27f075d로 측정한 값이고, 말뭉치가 없는 기계에서는 재현할 수 없다. 자세한 표와 측정 명령은 [docs/mission/together4.md](docs/mission/together4.md)에, 그 전 측정은 [docs/mission/together3.md](docs/mission/together3.md), [docs/mission/together2.md](docs/mission/together2.md), [docs/mission/together.md](docs/mission/together.md), [docs/mission/baseline.md](docs/mission/baseline.md)에 있다. 표의 값은 together2·together3과 같다. 오피스 pptx의 글자 원점처럼 실행마다 흔들리는 문서가 있는 값은 together3.md·together4.md에 그 사실과 함께 적었다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS / 제목 F1 | 0.896 / 0.752 / 0.676 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 22건 / 27건 |
| pptx 45건: 무결 | 39건 |
| xlsx 인쇄 보기 6건: 무결 | 1건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 0 / 448(약 388만 글자 중) |
| hwp5 547건 청크: 절 경로가 채워진 청크 | 8,098 / 10,248(79.0%) |

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.

hwp 제목은 문단 모양의 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등), 문단 스타일 이름, 문서 제목 조건으로도 고른다. 기본값은 확신이 높은 강한 제목만 올리고, 기호로 시작하는 줄(「□ …」)이나 글자 크기·굵기만으로 고른 줄은 올리지 않는다. 위 표의 79.0%는 경로가 채워진 비율이고 맞는 비율이 아니다. 경로가 맞는지는 규칙을 다듬으며 읽은 표본 84건에서만 확인했다.

변환 서버는 결과 보관·진행 중 요청을 공유하는 키에 비밀번호와 파일 이름을 넣어, 틀린 비밀번호나 다른 파일 이름의 요청이 남의 결과를 받지 않는다. 서명 비밀값을 주면 convert·render·locate 모두 HMAC 서명이 맞지 않는 요청을 거절하고, 요청 크기 상한은 길이를 알리지 않은 본문에도 적용된다.

## 라이선스

MIT. 의존 라이브러리는 배포물에 넣지 않고 설치할 때 따로 받는다. 설치된 패키지 메타데이터에서 확인한 의존 라이브러리의 라이선스와, 확인하지 못한 것(OCR·VLM 모델 가중치 등)은 [THIRD_PARTY.md](THIRD_PARTY.md)에 있다. 고지문은 [NOTICE](NOTICE)에 있다.
