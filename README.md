# docengine

문서 파일 하나를 읽어 두 가지를 함께 만드는 파이썬 엔진이다. 하나는 RAG·LLM 에이전트가 읽을 파싱 본문(공통 규격 markdown과 검색용 청크)이고, 다른 하나는 브라우저 뷰어가 그릴 쪽 보기다. 이름은 임시다.

개발 중인 저장소다. 아래 값은 개발 기계에서 측정한 것이고 합격 판정이 아니다.

## 읽는 형식

| 형식 | 방식 |
|---|---|
| hwp 5.0, hwpx | [rea-hwp](https://github.com/honeyuheony/rea-hwp)로 조판한다. hwpx는 문서 모델만 읽는다 |
| pdf | PDFium으로 글자와 선을 읽고 규칙으로 제목·표·읽는 차례를 복원한다 |
| docx, pptx, xlsx, doc, ppt, xls, odt, odp, ods | 문서 구조는 직접 읽고, 쪽 보기는 LibreOffice로 조판한다 |
| 이미지 | OCR 모델이 있으면 글을 읽는다 |
| csv, md, txt, html | 직접 읽는다 |

## 구성

- `src/docengine`: 엔진(파이썬 API와 명령줄 도구 `docengine`), 변환 서버, 점수판
- `src/docparse`: 사내 라이브러리 docparse 0.4.0의 import 경로를 그대로 제공하는 호환 계층의 뼈대. 시그니처와 출력 형식은 아직 docparse 0.4.0과 대조하지 못했다. 대조 절차는 [docs/compat/README.md](docs/compat/README.md)에, 이름별 상태는 [docs/compat/mapping.md](docs/compat/mapping.md)에 있다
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

rea-hwp는 GitHub의 고정된 커밋에서 설치된다. 오피스 형식의 쪽 보기에는 LibreOffice가 따로 필요하다.

```bash
uv run docengine --help
uv run docengine md 문서.hwp
```

## 시험

```bash
uv run pytest -q
uv run ruff check src
```

시험 가운데 상당수는 평가용 문서 말뭉치를 읽는다. 말뭉치 위치는 환경 변수 `REA_HWP_CORPUS`로 주며, 주지 않으면 개발 기계의 경로를 기본값으로 쓰므로 다른 기계에서는 그 시험들이 실패하거나 건너뛰어진다. 실제 LibreOffice로 도는 시험은 `DOCENGINE_TEST_LO_COMMAND`와 `DOCENGINE_TEST_LO_IMAGE`가 있을 때만 돈다. 뷰어 시험은 `viewer`에서 `npm ci && npm run build`를 먼저 해야 한다.

## 지금 수준

2026-11-12 개발 기계에서 측정한 값이다. 자세한 표와 측정 명령은 [docs/mission/baseline.md](docs/mission/baseline.md)에 있다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS / 제목 F1 | 0.896 / 0.752 / 0.676 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 22건 / 27건 |
| pptx 45건: 무결 | 39건 |
| xlsx 인쇄 보기 6건: 무결 | 1건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 0 / 448(약 388만 글자 중) |

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.

## 라이선스

MIT. 의존 라이브러리의 라이선스는 [THIRD_PARTY.md](THIRD_PARTY.md)와 [NOTICE](NOTICE)에 있다.
