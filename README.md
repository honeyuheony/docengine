# docengine

문서 파일 하나를 읽어 두 가지 결과를 함께 만드는 파이썬 엔진이다.

- **파싱 결과**: RAG·LLM 에이전트가 읽을 공통 규격 markdown과 검색용 청크
- **쪽 보기**: 브라우저 뷰어가 원본과 같은 모양으로 그릴 쪽 SVG와 글 층

한글(hwp 5.0·hwpx), 오피스(docx·pptx·xlsx와 옛 doc·ppt·xls, ODF), PDF, 이미지, html·md·txt·csv를 읽는다. 파이썬 라이브러리, 명령줄 도구, 저장하지 않는 HTTP 변환 서버로 쓸 수 있고, 사내 라이브러리 docparse 0.4.0을 코드 수정 없이 갈아 끼우는 호환 계층(`docparse`)이 함께 들어 있다.

지금 판은 0.1.0이고 개발 중이다. 이 문서의 측정값은 개발 기계에서 측정한 값이며 합격 판정이 아니다.

## 목차

1. [처리 흐름](#처리-흐름)
2. [지원 형식](#지원-형식)
3. [출력 네 가지](#출력-네-가지)
4. [설치](#설치)
5. [사용법](#사용법)
6. [변환 서버와 배포](#변환-서버와-배포)
7. [docparse 0.4.0 호환 계층](#docparse-040-호환-계층)
8. [처리 상한과 오류](#처리-상한과-오류)
9. [검토 화면](#검토-화면)
10. [시험](#시험)
11. [지금 수준](#지금-수준)
12. [저장소 구성과 문서](#저장소-구성과-문서)
13. [라이선스](#라이선스)

## 처리 흐름

```text
원본 파일 ─▶ 형식 판별(파일 서명) ─▶ 형식별 엔진 ─▶ canonical(정본 JSON)
                                                          │
                     ┌──────────────┬──────────────┼──────────────┐
                     ▼              ▼              ▼              ▼
                 markdown        chunks         package      docparse 호환 출력
              (LLM이 읽는 글)  (검색용 청크)   (뷰 패키지)   (OkfDocument 등)
```

- 형식은 확장자가 아니라 파일 앞부분의 서명으로 정한다. 확장자와 서명이 다르면 서명을 따르고 경고 `EXTENSION_MISMATCH`를 남긴다.
- 모든 엔진은 정본(canonical) 하나를 만든다. markdown·청크·뷰 패키지는 정본만 입력으로 받으므로, 저장해 둔 정본으로 언제든 다시 만들 수 있다.
- 엔진은 문서마다 따로 띄운 프로세스(서버는 미리 띄운 작업자 프로세스)에서 메모리·처리 시간 상한을 걸고 돈다. 문서 하나가 상한을 넘어도 호출한 프로세스는 죽지 않는다.

## 지원 형식

| 확장자 | 형식 코드 | 문서 구조 읽기 | 쪽 보기 | 글자 인식(OCR) | 필요한 설치·외부 프로그램 |
|---|---|---|---|---|---|
| `.hwp`(한글 5.0) | `hwp5` | 직접 읽음 | 있음(내장 한글 조판 `engines/hwp_layout`으로 조판) | 문서 안 그림 | `hwp` extras |
| `.hwpx` | `hwpx` | 직접 읽음 | 있음(`.hwp`와 같은 내장 한글 조판으로 조판). 쪽 정의가 없거나 글자 환산 크기(글자 수 + 문단 수 × 20)가 300만을 넘는 문서는 흐름 보기만 | 없음 | `hwp` extras |
| `.pdf` | `pdf` | PDFium으로 글자·선을 읽고 규칙으로 제목·표·읽는 차례 복원 | 있음(PDF 자체) | 스캔 쪽과 문서 안 그림 | `pdf` extras |
| `.docx` `.pptx` `.xlsx` | `docx` `pptx` `xlsx` | 직접 읽음. xlsx는 셀 격자도 냄 | LibreOffice로 조판(xlsx는 시트 탭 흐름 보기도 함께 담음) | 없음 | 쪽 보기에 LibreOffice |
| `.doc` `.ppt` `.xls` | `doc` `ppt` `xls` | LibreOffice로 docx·pptx·xlsx로 바꾼 뒤 같은 엔진으로 읽음 | LibreOffice로 조판 | 없음 | LibreOffice 필수 |
| `.odt` `.odp` `.ods` | `odt` `odp` `ods` | 직접 읽음. ods는 셀 격자도 냄 | LibreOffice로 조판(ods는 시트 탭 흐름 보기도 함께 담음) | 없음 | 쪽 보기에 LibreOffice |
| `.png` `.jpg` `.jpeg` `.tif` `.tiff` `.bmp` `.gif` `.webp` | `image` | OCR 결과 줄로 제목·문단·표 복원 | 있음(그림 자체) | 그림 전체 | `image` extras와 OCR 모델 |
| `.html` `.htm` `.txt` | `html` `txt` | 직접 읽음 | LibreOffice로 조판(html은 스크립트·스타일·외부 주소를 뺀 html을 넘김). LibreOffice가 없으면 흐름 보기 | 없음 | 쪽 보기에 LibreOffice |
| `.md` | `md` | 직접 읽음 | markdown을 html로 바꿔 html과 같이 LibreOffice로 조판. LibreOffice가 없으면 흐름 보기 | 없음 | `md` extras, 쪽 보기에 LibreOffice |
| `.csv` | `csv` | 직접 읽음. 셀 격자(`Sheet1`), 값은 원문 그대로 | LibreOffice Calc로 인쇄 쪽 조판(값은 원문 글 그대로, 시트 흐름 보기도 함께 담음). LibreOffice가 없으면 흐름 보기 | 없음 | 쪽 보기에 LibreOffice |

- **한글 3.0(`hwp3`)**: 서명으로 판별은 하지만 변환 엔진이 없어 `MISSING_COMPONENT`로 끝난다.
- **흐름 보기**: 쪽 모델이 없는 문서는 쪽 SVG 대신 정적 HTML(`flow.html`)·스타일시트(`flow.css`)와 흐름 보기 그림(`images/*`)을 담는다. `xlsx`·`ods`·`csv`는 LibreOffice로 쪽을 만들어도 시트 탭 흐름 보기를 함께 담는다(복사 방지 `raster` 제외).
- **LibreOffice가 없거나 끈 경우**: `soffice`가 없거나 `DOCENGINE_OFFICE_RENDERER=none`이면 docx·pptx·odt·odp·xlsx·ods는 변환이 성공하고 문서 구조·markdown·청크는 그대로 나오며, 쪽 보기만 경고 `RENDER_DEGRADED`와 함께 흐름 보기로 바뀐다(인쇄 영역이 없는 xlsx·ods는 경고 없이 흐름 보기). txt·html·md·csv는 흐름 보기가 원본을 잃지 않는 본래 보기이므로, 시도할 조판 백엔드가 하나도 없으면(`soffice` 없음이나 `DOCENGINE_OFFICE_RENDERER=none`, Office 변환 노드·상용 엔진 설정도 없음) 경고 없이 흐름 보기만 내고 정본은 0.0.6과 같다. 백엔드가 있는데 조판이 실패하면 오피스 문서처럼 `RENDER_DEGRADED`를 남기고 흐름 보기를 낸다. LibreOffice가 있으면 txt·html·md·csv도 조판 시간이 들며(160쪽 txt 한 건이 약 7초), 끄려면 `DOCENGINE_OFFICE_RENDERER=none`을 준다. doc·ppt·xls는 `MISSING_COMPONENT`로 끝난다.
- **암호 문서**: 암호가 없거나 틀리면 `ENCRYPTED`로 끝난다. 한글 배포용 문서인지는 메타데이터에 표시한다.

구성 요소가 빠졌을 때의 동작:

| 없는 것 | 영향받는 형식·기능 | 동작 |
|---|---|---|
| LibreOffice 없음(`soffice` 미설치) 또는 `DOCENGINE_OFFICE_RENDERER=none` | docx, pptx, odt, odp, xlsx, ods, txt, html, md, csv의 쪽 보기 | 변환은 성공한다. 오피스 문서는 정본에 `RENDER_DEGRADED` 경고를 남기고 쪽 대신 흐름 보기만 낸다(인쇄 영역이 없는 xlsx·ods는 경고 없이 흐름 보기). txt·html·md·csv는 경고 없이 흐름 보기만 낸다 |
| LibreOffice | doc, ppt, xls | `MISSING_COMPONENT` |
| `pdf`·`md`·`image` extras | pdf, md, 이미지 | 그 형식만 `MISSING_COMPONENT` |
| OCR 모델 폴더(`DOCENGINE_OCR_MODEL_DIR`) | 이미지 | `image` extras가 있어도 `MISSING_COMPONENT` |
| OCR 모델 폴더 또는 `image` extras | hwp 안의 그림 | 변환은 성공하고, 그림 속 글을 읽지 못했다는 `TEXT_LOSS` 경고를 남긴다. 정본 그림 목록(`figures`)의 그림마다 사유 `no_model`이 남는다 |
| 서버의 글꼴 파일 | hwp 쪽 보기 | 글꼴 폴더가 없는 컨테이너에서도 쪽 SVG를 낸다 |

명령줄의 종료 코드 3은 처리 실패 전체이고, 위 표의 실패는 오류 코드 `MISSING_COMPONENT`다.

## 출력 네 가지

| 출력 | 형태 | 쓰는 곳 | 규격 |
|---|---|---|---|
| canonical(정본) | JSON 하나 | 저장·재처리의 원천. 나머지 출력은 모두 이것에서 만든다 | [docs/spec/canonical.md](docs/spec/canonical.md), [canonical.schema.json](docs/spec/canonical.schema.json) |
| markdown | md 글 하나 | LLM이 문서를 읽을 때 | [docs/spec/markdown.md](docs/spec/markdown.md) |
| chunks | JSON 배열 | 검색 색인(RAG) | [docs/spec/chunk.md](docs/spec/chunk.md), [chunk.schema.json](docs/spec/chunk.schema.json) |
| package | 파일 묶음(tar) | 브라우저 뷰어의 쪽 표시·검색·근거 강조 | [docs/spec/package.md](docs/spec/package.md) |

### canonical: 정본

문서 하나를 담은 JSON 하나다(스키마 1.2). 같은 문서는 같은 바이트로 저장된다(실행마다 다른 처리 시간 `engine_log.timings`만 예외).

| 키 | 내용 |
|---|---|
| `metadata` | 제목, 작성자, 만든 날·고친 날, 형식 코드, 형식 판, 쪽 수, 암호·배포용 여부, 원본 SHA-256 |
| `document` | 문서 트리. 요소 종류는 29가지(구역, 제목, 문단, 목록, 표, 표 칸, 그림, 캡션, 글상자, 각주, 미주, 메모, 수식, 슬라이드, 시트, 머리말, 꼬리말 등). 요소마다 id, 글, 원본 주소(`s0/p3` 꼴), 쪽 위치 근거가 있고, 그림 요소는 원본 그림 해시(`image_ref`)를 가질 수 있다 |
| `pages` | 쪽 모델. 쪽마다 그릴 대상 목록이고, 글자 조각은 글자마다 x 좌표·글꼴·크기를 가진다. 그 밖에 선, 면, 그림, 벡터 경로, 잘라내기가 있다. 단위는 pt |
| `grids` | 시트 형식(xlsx·ods·csv)의 셀 격자. 값, 표시 문자열, 서식, 병합, 열 너비, 고정 행·열 |
| `figures` | 문서 안 그림 목록과 그림마다의 OCR 결과(지금은 hwp5만) |
| `warnings` | 경고 목록(확장자 불일치, 글자 손실, 글꼴 대체, OCR 사용, 조판 실패 등) |
| `engine_log` | 쓴 엔진과 판, 처리 시간 |
| `id_stability`, `breakage`, `fonts` | 요소 id가 다시 변환해도 유지되는 정도, 쪽별 깨짐 신호, 글꼴 대체 기록 |

### markdown: LLM이 읽는 글

- 맨 앞에 메타데이터 YAML 머리말을 쓰고, 요소마다 블록 하나를 쓴다. 제목은 `#`, 표는 GFM 표 또는 HTML 표, 각주·수식·슬라이드·시트는 정해진 표기를 따른다.
- 숨은 글은 쓰지 않는다. 머리말·꼬리말·메모는 기본으로 빼고 선택지로 넣는다.
- 선택지: `anchors`(블록마다 `<!-- id:요소id -->`를 달아 원문 위치로 돌아감), `furniture`(머리말·꼬리말), `comments`(메모), `table_style`, `forms`(`kv`면 양식의 키-값을 목록으로).

### chunks: 검색용 청크

- 제목(절) 경계에서 나누고, 상한 `ceiling`(기본 1,200자) 안에서 작은 인접 절을 합친다. 한 요소가 상한을 넘으면 줄, 문장 경계 차례로 나눈다.
- 상한을 넘는 표는 행 단위로 나누고, 나눈 청크마다 머리글 행을 다시 넣는다.
- 청크 글 앞에 「문서 제목 + 절 경로」 맥락 머리를 붙인다(`context_header=False`로 뺀다).
- 본문 글은 정확히 한 청크에만 들어간다. 겹치는 것은 표 머리글 반복과 맥락 머리뿐이다.
- 필드: `chunk_id`, `text`, `source_name`, `source_kind`, `doc_id`, `role`(`body`·`table`·`note`), `heading_text`, `section_path`, `page_start`·`page_end`, `reading_order_start`·`reading_order_end`, `char_count`, `element_ids`.
- `element_ids`를 연결 조회(`locate`)에 넘기면 쪽 위 근거 상자를 얻는다. 검색 결과에서 원문 위치를 강조할 때 쓴다.

### package: 뷰 패키지

뷰어는 원본 없이 이 묶음만 받아 쪽 표시, 썸네일, 검색, 근거 강조, 복사를 한다.

| 차례 | 파일 | 내용 |
|---|---|---|
| 1 | `head.json` | 패키지·스키마 판, 원본 해시, 첫 쪽 크기. 변환 서버 응답은 `parse_signature`·문서별 `view_signature`(`:fl2`·`:lo<판>` 접미사 포함)·`package_encoding`을 함께 싣는다 |
| 2~4 | `pages/NNNN.svg`, `images/<sha256>.<확장자>`, `thumbs/` | 쪽 SVG와 그림(같은 그림은 한 번, `image_format=webp`로 축소 가능), 썸네일(래스터 함수, 곧 쪽을 PNG로 그리는 함수를 줄 때만) |
| 5 | `text/NNNN.json` | 글 층. 글자 구간마다 요소 id와 위치 상자 |
| 6 | `flow.html`, `flow.css`, 흐름 보기 그림 (선택) | 쪽 모델이 없는 문서와 `xlsx`·`ods`·`csv`(쪽이 있어도 동봉, `raster` 제외)의 흐름 보기 HTML·스타일시트·참조 그림. 시트가 둘 이상이면 JavaScript 없는 CSS 라디오 탭을 낸다 |
| 7 | `search.json` | 문서 안 검색 색인 |
| 8 | `canonical.json` | 정본(`include_canonical=False`로 뺀다) |
| 9 | `chunks.json` (선택) | 변환 서버 `outputs`에 `chunks`를 함께 줄 때 담는 청크 JSON |
| 10 | `markdown.md` (선택) | 변환 서버 `outputs`에 `markdown`을 함께 줄 때 담는 공통 규격 markdown |
| 11 | `complete.json` | 쪽 수, 목차, 이 파일을 뺀 모든 파일의 SHA-256. `flow.html`이 있으면 `flow_images`를 싣고, `include_index=true`이면 항목별 tar 바이트 위치(`entries`)와 쪽별 그림 목록(`page_images`)을 더한다 |

- 머리와 첫 쪽이 맨 앞에 와서, 서버는 변환이 끝나기 전에 쪽을 내보내고 뷰어는 첫 쪽부터 그린다.
- 32바이트 키를 주면 파일마다 AES-256-GCM으로 암호화한다. 복사를 막을 문서는 쪽 PNG만 담는 래스터(raster) 방식으로 만든다.
- 변환 서버에서는 `package_encoding=gzip`으로 항목별 gzip 압축(`head.json`·`complete.json`·`error.json`·`images/*` 제외)을 켜고 `open_package`로 복호화·해제·색인 검증을 함께 할 수 있다. 기본 뷰어(`viewer/`)는 `identity`와 `gzip`·암호화 패키지를 모두 열고, 흐름 보기 그림과 `flow.css`를 적용하며, 쪽과 흐름 보기가 함께 있는 `xlsx`·`ods`·`csv`에서 보기 전환을 지원한다.
- 쪽 모델이 없는 문서와 `xlsx`·`ods`·`csv`(비래스터)는 `flow.html`·`flow.css`와 흐름 보기 그림을 담는다.

## 설치

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요하다.

```bash
git clone <docengine 저장소>
cd docengine
uv sync --all-extras
```

### 설치 묶음(extras)

기본 의존성은 없다. 형식과 기능마다 extras를 골라 설치한다.

| extras | 들어가는 것 | 필요한 곳 |
|---|---|---|
| `hwp` | olefile, cryptography | hwp 5.0, hwpx, docparse 호환 계층의 hwp 경로. hwp 읽기·조판 코드는 docengine 안에 있고(rea-hwp 0.2.22에서 옮김) 이 묶음은 그 코드가 쓰는 PyPI 패키지만 받는다 |
| `pdf` | pypdfium2 | pdf |
| `image` | numpy, onnxruntime, pillow, pyyaml | 이미지, 그림 OCR |
| `md` | markdown-it-py | md |
| `server` | starlette, uvicorn, python-multipart, cryptography | 변환 서버, 뷰 패키지 암호화 |
| `bench` | playwright, pymupdf, pyyaml | 점수판 전용(배포물에 넣지 않음) |

docx·pptx·xlsx·ODF·html·txt·csv는 extras 없이 읽는다. 오피스 형식과 txt·html·md·csv의 쪽 보기, doc·ppt·xls에는 LibreOffice가 따로 필요하다.

### OCR 모델 받기

이미지 파일과 hwp 그림 속 글을 읽으려면 OCR 모델 파일 세 개가 있어야 한다. 모델은 저장소와 휠에 들어 있지 않고, 엔진은 실행 중에 모델을 받지 않는다.

| 로컬 파일 | 받는 곳(PaddlePaddle 공식 허깅페이스, revision 커밋 고정) | SHA-256 |
|---|---|---|
| `PP-OCRv5_mobile_det.onnx` | `PaddlePaddle/PP-OCRv5_mobile_det_onnx` @ `e6f4fa85…`의 `inference.onnx` | `a4319856…` |
| `korean_PP-OCRv5_mobile_rec.onnx` | `PaddlePaddle/korean_PP-OCRv5_mobile_rec_onnx` @ `5c6f574b…`의 `inference.onnx` | `92f0b778…` |
| `korean_PP-OCRv5_mobile_rec.yml` | 같은 저장소·같은 revision의 `inference.yml`(인식 문자 사전) | `f757fa1c…` |

전체 URL과 해시는 `src/docengine/engines/image/models.py`에 있다. 설치한 docengine의 명령으로 한 번 받고, 그 폴더를 환경 변수로 준다.

```bash
docengine fetch-ocr-models ocr-models            # checkout에서는 uv run docengine fetch-ocr-models ocr-models
export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"
```

- 받은 파일은 고정한 SHA-256과 대조하고, 해시가 이미 맞는 파일은 다시 받지 않는다.
- 해시가 다르거나 받는 중 연결이 끊기면 받다 만 파일을 남기지 않고 종료 코드 1로 끝난다. 네트워크 문제와 파일 문제를 나눠 무엇을 확인할지 알려 준다.
- 명령 자체는 extras 없이 돌지만, OCR을 돌리려면 `image` extras가 있어야 한다.

### 인터넷 없이 설치

인터넷이 되는 기계의 checkout(저장소를 내려받은 작업 폴더)에서 묶음 폴더를 만들고, 폴더째 설치할 기계로 옮긴다. 묶음은 CPython 3.12, 리눅스 x86_64용이고 모든 버전과 해시는 `uv.lock`을 따른다.

```bash
uv run python tools/build_offline_bundle.py --out docengine-bundle                         # hwp 호환 계층만
uv run python tools/build_offline_bundle.py --out docengine-bundle --extra pdf --extra md  # 선택 extras를 더할 때
uv run python tools/build_offline_bundle.py --out docengine-bundle --ocr-models            # OCR 모델과 image extras를 더할 때
```

| 옵션·항목 | 내용 |
|---|---|
| 늘 넣는 것 | docengine wheel(`--ref` 커밋, 기본 HEAD를 `git archive`로 풀어 빌드하므로 커밋하지 않은 변경은 섞이지 않음)과 `hwp` extras의 PyPI wheel(olefile, cryptography와 그 의존성) |
| `--extra` | `md`, `pdf`, `image`, `server`. 점수판 전용 `bench`는 거절한다 |
| `--ocr-models` | OCR 모델 세 파일을 받아 `ocr-models/`에 넣고 `image` extras를 함께 넣는다. URL과 해시는 `--ref` 커밋의 `models.py` 값을 쓴다 |
| `--glibc`(기본 2.28) | 설치할 기계의 glibc 판. hwp만 넣으면 2.17까지, `image`는 onnxruntime 때문에 2.28 이상 |
| 묶음 구성 | `wheelhouse/`, `requirements.txt`(버전·SHA-256 고정), `SHA256SUMS.txt`, `bundle.json`(만든 커밋·wheel 출처), `INSTALL.md`, `compat_digest.py` |
| 종료 코드 | 0 성공, 1 받기·빌드·해시 대조 실패, 2 잘못된 입력 |

설치할 기계에는 python3.12와 묶음 폴더만 있으면 된다.

```bash
cd docengine-bundle
sha256sum -c SHA256SUMS.txt
python3.12 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt
.venv/bin/python compat_digest.py 문서.hwp
```

`compat_digest.py`는 문서마다 `docparse.build_document`·`read_table_grid`·`chunk_document` 출력의 SHA-256을 낸다. 개발 checkout에서 `uv run python tools/compat_digest.py 문서.hwp`로 낸 값과 같으면 설치한 호환 계층이 같은 출력을 낸다. 묶음을 여러 운영체제 이미지에서 설치해 확인한 기록은 [docs/status.md](docs/status.md) 「인터넷 없이 설치한 묶음의 확인 기록」에, docparse 0.4.0을 쓰는 서비스에 넣고 되돌리는 순서는 [docs/pilot.md](docs/pilot.md)에 있다.

## 사용법

### 파이썬 API

```python
from docengine import api

canonical = api.parse("문서.hwp")                       # 정본. 실패하면 docengine.errors.ParseError
markdown = api.to_markdown(canonical, anchors=True)    # 공통 규격 markdown
chunks = api.chunk(canonical, ceiling=1200)            # 검색용 청크 목록(dict)
files = api.build_package(canonical, images={})        # 뷰 패키지 [(경로, 바이트), …]
api.to_json(canonical)                                  # 정본 JSON 문자열(저장용)
```

- 그림 바이트가 필요하면 `api.parse(path, images=images)`처럼 빈 dict를 넘겨 채워 받는다.
- 그 밖의 공개 함수(형식 판별 `detect`, 쪽 그리기 `render_page`, 연결 조회(요소 id와 쪽 위 위치를 서로 찾기) `locate`·`hit_test`·`find_text`·`locate_cell`, 재처리 판정 `needs_reprocess` 등)와 예제는 [docs/api/README.md](docs/api/README.md)에 있다.

### 명령줄

```bash
uv run docengine md 문서.hwp            # markdown
uv run docengine chunks 문서.hwp        # 청크 JSON
uv run docengine parse 문서.hwp         # 정본 JSON
uv run docengine package 문서.hwp       # 뷰 패키지 tar
uv run docengine --help
```

| 하위 명령 | 하는 일 |
|---|---|
| `parse`, `md`, `chunks`, `package` | 문서를 정본·markdown·청크·뷰 패키지로 |
| `render` | 정본이나 문서의 한 쪽을 쪽 SVG·HTML로 |
| `locate`, `find` | 요소 id·글자 범위의 쪽과 상자, 구절 찾기 |
| `serve` | 변환 서버 |
| `review` | 검토 화면(아래 「검토 화면」) |
| `fetch-ocr-models` | OCR 모델 받기 |
| `bench`, `perf`, `breakage-report` | 점수판, 성능·서버 지표, 깨짐 신호 집계 |

## 변환 서버와 배포

`docengine serve`는 원본과 결과를 디스크에 쓰지 않는 HTTP 변환 서버를 띄운다(`server` extras). HTTP 규격은 [docs/spec/openapi.yaml](docs/spec/openapi.yaml), 옵션과 지표는 [docs/api/README.md](docs/api/README.md) 「변환 서버」에 있다.

| 경로 | 하는 일 |
|---|---|
| `POST /v1/convert` | 문서 변환. `outputs`로 `canonical`·`markdown`·`chunks`·`package`와 `package`에 `chunks`·`markdown`을 함께 담는 조합을 고른다. 패키지는 쪽을 받는 대로 스트리밍한다 |
| `POST /v1/jobs`, `GET /v1/jobs/{id}`, `GET /v1/jobs/{id}/result`, `DELETE /v1/jobs/{id}` | 큰 문서용 비동기 작업. 결과는 정해진 보관 시간·총량 안에서 메모리에만 둔다 |
| `POST /v1/render`, `POST /v1/locate` | 쪽 그림(워터마크 선택), 연결 조회 |
| `GET /v1/health`, `GET /v1/ready` | 살아 있음과 파싱·뷰 서명(`parse_signature`·`view_signature`), 오피스 조판기 상태(`office_renderer`·`libreoffice_version`·`flow_view_version`), 형식별 실제 변환으로 확인한 준비 상태 |
| `GET /metrics` | 운영 지표(Prometheus 텍스트) |

- **요청 옵션(`/v1/convert`·`/v1/jobs`)**: 선택 폼 필드로 그림 OCR(`ocr_images`·`ocr_furniture_pictures`·`picture_layout`), 청크(`chunk_ceiling`·`chunk_context_header`·`chunk_table_format`, `chunks` 요청 시 적용), 패키지(`package_encoding`·`include_index`·`image_format`·`image_max_side`·`image_quality`, `package` 요청 시 적용)를 지정할 수 있다. 허용 범위나 정수 자릿수 상한(4,300자리)을 넘는 값은 `400 BAD_REQUEST`로 거절하며, WebP 축소는 주 프로세스 동시 상한 안에서 대기하다 시간 초과·연결 끊김·작업 취소 시 바로 빠져나간다. 환경 변수 `DOCENGINE_OFFICE_RENDERER=none`으로 서버의 LibreOffice 조판기를 끌 수 있다. 자세한 규칙은 [docs/spec/openapi.yaml](docs/spec/openapi.yaml)과 [docs/release/0.0.4.md](docs/release/0.0.4.md)·[docs/release/0.0.5.md](docs/release/0.0.5.md)·[docs/release/0.0.6.md](docs/release/0.0.6.md)·[docs/release/0.0.7.md](docs/release/0.0.7.md)·[docs/release/0.0.8.md](docs/release/0.0.8.md)·[docs/release/0.0.9.md](docs/release/0.0.9.md)·[docs/release/0.1.0.md](docs/release/0.1.0.md)에 있다.

- **작업자 풀**: `max_active`개의 엔진 작업자를 미리 띄워 두고(OCR 모델 사전 적재), 처리 건수·상한 초과·비정상 종료 뒤에는 새로 바꾼다. 대화형 요청이 비동기 작업보다 먼저 작업자를 받는다.
- **넘침 처리**: 동시 수와 대기 수를 넘는 요청은 `503 BUSY`와 `Retry-After`로 거절한다. 처리 시간 상한을 넘으면 `504 TIMEOUT`이다.
- **보안**: 환경 변수 `DOCENGINE_HMAC_SECRET`으로 서명 비밀값을 주면 본문을 보내는 요청의 HMAC 서명을 확인한다. 비밀값은 로그·응답·작업자 프로세스 환경에 나오지 않는다. 요청 크기 상한은 길이를 알리지 않은 본문에도 걸린다.
- **정상 종료**: SIGTERM을 받으면 새 요청을 503으로 거절하고 진행 중인 변환을 끝까지 보낸 뒤 끝난다.
- **관측**: 오류 코드별 실패 수, 지연 히스토그램, 작업자 교체 수를 지표로 내고, 요청 id가 붙은 JSON 한 줄 로그를 쓴다. 원본 내용·파일 이름·암호는 로그에 남기지 않는다.

```bash
docengine serve --host 127.0.0.1 --port 8000 --max-active 2 --max-waiting 8
curl -F file=@문서.hwp -F outputs=markdown http://127.0.0.1:8000/v1/convert
```

### 오프라인 컨테이너 이미지

인터넷이 막힌 리눅스 기계에서는 묶음 폴더와 기반 이미지(`python:3.12-slim` 또는 perl을 지운 Debian 13 기반 이미지)만으로 서버 이미지를 빌드한다.

```bash
# (가) 준비: 인터넷이 되는 기계
uv run --python 3.12 python tools/build_offline_bundle.py --out docengine-server-bundle --server-image --ocr-models

# (나) 빌드: 인터넷이 막힌 기계(python:3.12-slim 사전 반입)
(cd docengine-server-bundle && sha256sum -c SHA256SUMS.txt)
docker build --network none --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:0.1.0 docengine-server-bundle
# perl을 지운 기반 이미지를 쓰면 --build-arg BASE_IMAGE=<이미지>를 더한다
```

- 묶음에는 wheel, `tini`, `perl-base`(버전과 SHA-256은 `bundle.json`의 `server_image.perl_base`), LibreOffice 26.2.6.3 `.deb`(원본 tarball SHA-256을 대조한 뒤 tarball에서 꺼낸 `.deb`만 담는다), 글꼴 6종, 선택 OCR 모델, `deploy/` 빌드 파일이 들어간다.
- 컨테이너는 비루트로 돌고, PID 1이 `tini`이며, `HEALTHCHECK`는 `/v1/ready`를 쓴다. 읽기 전용 루트(`--read-only` + `/tmp` tmpfs)로도 돈다.
- 기반에 perl이 없으면 묶음의 `perl-base`를 먼저 깔고, `.deb` 설치와 `perl-base` 제거를 한 `RUN` 안에서 끝낸 뒤 최종 단계가 파일 시스템을 한 층으로 편다. 그래서 두 기반 모두 완성 이미지의 최종 파일 시스템과 모든 층에 perl이 없다. 기반 층을 나눠 쓰지 못하므로 이미지마다 기반 층(약 178 MB)을 더 받는다.
- 묶음에는 확장자 없는 파일이 최상위 `Dockerfile` 하나뿐이고(해시 목록은 `SHA256SUMS.txt`), 시스템 `libxml2` `.deb`는 넣지 않는다(LibreOffice는 내장 `libxml2.so.16`을 쓴다). 사내 반입 검사 정책에 맞춘 구성이며 규칙과 근거는 [docs/ops/README.md](docs/ops/README.md) 1.1절에 있다.
- `--server-image` 묶음에는 기반 이미지와 관계없이 `perl-base` `.deb`가 들어간다. 사내 반입 검사가 이 `.deb`를 막으면 같은 묶음은 반입할 수 없으므로 완성 이미지를 반입한다.
- `INCLUDE_LIBREOFFICE=0`으로 빌드하면 LibreOffice·글꼴 층이 빠지고 오피스 쪽 보기가 `RENDER_DEGRADED`로 동작한다. txt·html·md·csv는 경고 없이 흐름 보기만 낸다.
- 한 명령 검증은 `deploy/verify.sh`다(`BASE_IMAGE` 환경 변수로 기반을 바꾸고, `docker save`로 모든 층 tar의 perl-base 파일을 검사한다). 인스턴스당 메모리 산정식, 여러 인스턴스 운영 조건, 경보와 로그, 업그레이드·되돌리기는 [docs/ops/README.md](docs/ops/README.md)에 있다.

## docparse 0.4.0 호환 계층

`src/docparse`는 사내 라이브러리 docparse 0.4.0의 import 경로와 공개 이름 30개를 그대로 제공한다. docparse를 쓰는 서비스는 코드를 고치지 않고 이 계층으로 갈아 끼울 수 있다.

- docparse 0.4.0에서 뽑은 계약 자료와 대조하면 30개 이름의 시그니처, 반환 형, 예외 `code`, `frozen` 여부가 모두 같다(`tools/check_compat.py`).
- 출력(`build_document`의 `OkfDocument`, `read_table_grid`, `read_hwp_view`의 rea 서식, `chunk_document`)은 정본에서 docparse 모양으로 조립한다. 맞춘 규칙과 추론으로 채운 부분, 회사에서 확인할 것은 [docs/compat/mapping.md](docs/compat/mapping.md)에 있다.
- hwp 제목은 기본값에서 docparse처럼 문단 스타일 이름과 개조식 묶음으로만 정한다. 스타일 없이 만든 문서는 제목과 청크 절 경로가 비어 나온다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 docengine 엔진이 제목으로 본 줄을 더한다.
- docengine 확장으로 정본 하나에서 OKF 문서·rea 서식·표 격자를 한 번에 조립하는 `docparse.assemble.hwp_views`가 있다.
- 이 배포물은 최상위 패키지 `docparse`를 함께 설치하므로 실제 docparse와 한 환경에 둘 수 없다. 갈아 끼우고 되돌리는 순서는 [docs/pilot.md](docs/pilot.md), 대조 절차는 [docs/compat/README.md](docs/compat/README.md)에 있다.

## 처리 상한과 오류

| 상한 | 기본값 | 넘으면 |
|---|---|---|
| 변환 프로세스 메모리(주소 공간) | 2,048MiB. hwp5·hwpx 6,144MiB, docx 3,584MiB, 이미지 3,072MiB | `LIMIT_EXCEEDED` |
| 처리 시간 | 엔진 240초, 서버 요청 300초 | `LIMIT_EXCEEDED`, 서버는 `TIMEOUT` |
| 풀린 크기·기록 수·쪽 수 | 형식별 값(`src/docengine/engines/limits.py`) | `LIMIT_EXCEEDED` |
| ZIP 멤버 수·압축비, XML 깊이 | 20,000개, 300배, 384단계 | `LIMIT_EXCEEDED`(중복 멤버 이름과 잘린 zip은 `CORRUPT`) |

- 환경 변수 `DOCENGINE_MEMORY_LIMIT_MIB`를 주면 모든 형식에 그 값을 쓴다. 상한은 리눅스에서만 지켜지고, 동시 처리 수만큼 곱해진다. 여섯 가지 한계와 프로세스 동작은 [docs/api/README.md](docs/api/README.md) 「엔진 프로세스와 메모리 상한」에 있다.
- 오류 코드는 10개다: `UNSUPPORTED_FORMAT`(415), `MISSING_COMPONENT`(501), `ENCRYPTED`(422), `CORRUPT`(422), `LIMIT_EXCEEDED`(422), `PACKAGE_CORRUPT`(422), `TOO_LARGE`(413), `BUSY`(503), `TIMEOUT`(504), `ENGINE_CRASH`(500). 괄호는 서버의 HTTP 상태이고, 명령줄은 모두 종료 코드 3이다.

## 검토 화면

파일마다 쪽 보기가 원본과 같은지와 LLM이 받을 파싱 출력이 맞는지를 나란히 보는 로컬 화면이다. checkout에서 `viewer`를 먼저 빌드한다(`npm ci && npm run build`).

```bash
uv run docengine review 문서폴더 --port 8010     # http://127.0.0.1:8010/
```

- 왼쪽은 파일 목록과 형식·쪽 수·변환 시간·오류 코드, 가운데는 쪽 보기(쪽 모델이 없으면 흐름 보기), 오른쪽은 markdown·청크·OKF 요소·정본 JSON 탭이다.
- 이 기계(127.0.0.1)에서만 열린다. 결과 보관 상한, 기호 링크 규칙, 접속 제한은 [docs/api/README.md](docs/api/README.md) 「검토 화면」에 있다.

## 시험

```bash
uv run pytest -q
uv run ruff check src
```

- 시험 상당수는 평가용 문서 말뭉치를 읽는다. 위치는 `REA_HWP_CORPUS`로 주고, 없으면 그 시험은 사유를 밝히고 건너뛴다. 말뭉치로 검사할 때는 `pytest -rs`로 건너뜀 수를 확인한다.
- 실제 LibreOffice 시험은 `DOCENGINE_TEST_LO_COMMAND`·`DOCENGINE_TEST_LO_IMAGE`가 있을 때만, 뷰어·브라우저 시험은 `viewer` 빌드와 playwright chromium이 있을 때만 돈다.
- 점수판의 비교 대상 「rea-hwp 단독」(`docengine bench --engine rea-hwp`)은 rea-hwp를 설치한 외부 가상환경의 python을 `REA_HWP_PYTHON`으로 줘야 돈다. docengine은 rea-hwp를 설치하지 않는다. 이 변수가 없으면 명령은 안내와 종료 코드 2로 멈추고, 그 경로를 끝까지 도는 시험 3건은 변수를 달라는 단언으로 실패한다.
- 뷰어 인수 시험(`viewer`에서 `REA_HWP_CORPUS=<말뭉치> npm run test:acceptance`)은 건너뛰지 않는다. 자세한 조건은 [docs/api/README.md](docs/api/README.md) 「시험 실행 조건」에 있다.

## 지금 수준

2026-12-10 개발 기계(CPU 12개, 메모리 27GB)에서 커밋 a8b4eb0으로 측정했고, 0.0.2(9ceee08)에서 다시 측정한 값도 같다. 말뭉치가 없는 기계에서는 재현할 수 없다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| hwp5 가장 큰 문서(16,384쪽) 그리기 시간 | 78~79초(처리 시간 상한 240초) |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS(표 구조 유사도) / 제목 F1 | 0.914 / 0.862 / 0.753 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 26건 / 31건 |
| pptx 45건: 무결 | 41건 |
| xlsx 인쇄 보기 6건: 무결 | 3건 |
| hwp5 547건(16,384쪽 문서 제외) markdown 본문 보존: 누락 / 초과 글자 | 40 / 448(약 388만 글자 중) |
| hwp5 547건(16,384쪽 문서 제외) 청크: 절 경로가 채워진 청크 | 8,281 / 10,350(80.0%) |

LLM·RAG용 파싱 품질은 공개 문서 369건으로 만든 정답 묶음 `parse-gold`로 측정한다(`docengine bench --corpus parse-gold`, 척도 정의는 [docs/spec/parse-quality.md](docs/spec/parse-quality.md)). 이미지는 OCR 모델이 있을 때의 값이다.

| 형식(문서 수) | 제목 F1 | 표 칸 일치 | 글자 재현 | 읽는 차례 |
|---|---|---|---|---|
| docx(73) | 0.995 | 1.000 | 0.99999 | 1.000 |
| pptx(73) | 0.952 | 1.000 | 0.942 | 0.996 |
| xlsx(24) | 정답 제목 없음 | 0.971 | 1.000 | 1.000 |
| hwpx(143) | 0.938 | 0.998 | 0.99989 | 1.000 |
| 이미지 영어(30) | 0.737 | 0.793 | 0.967 | 0.972 |
| 이미지 한국어(26) | 0.713 | 0.616 | 0.982 | 0.994 |

변환 서버 안정성(측정 도구 `tools/stress`, 2026-12-12~13, 출발 커밋 76b8d0d 대비):

| 항목 | 76b8d0d | 지금 |
|---|---|---|
| 503이 아닌 오류·서버 중단 | 0 | 0 |
| 2시간 연속 처리 뒤 서버 메모리(30초 유휴) | 742MiB | 163MiB |
| 확장 설정 동시 16의 서버+자손 메모리 최대 | 4,735MiB | 2,089MiB |
| 악성 입력 54건 가운데 통과하던 것 | 11건 | 0건(0.63초 안에 422) |
| 확장 설정 동시 4·8 처리량 / p95(요청 95%가 이 시간 안에 끝남) | 기준 | +11~12% / 같거나 짧음 |

각 값의 해설(제목 규칙, 오피스 조판 보정, 측정 조건, 흔들리는 문서)은 [docs/status.md](docs/status.md)에, 측정 명령과 원자료 위치는 [docs/mission/together16.md](docs/mission/together16.md)와 [docs/mission/together14.md](docs/mission/together14.md)에 있다. 판마다 바뀐 내역은 [CHANGELOG.md](CHANGELOG.md)와 [docs/release](docs/release)에 있다.

## 저장소 구성과 문서

| 경로 | 내용 |
|---|---|
| `src/docengine` | 엔진, 파이썬 API, 명령줄 `docengine`, 변환 서버, 점수판 |
| `src/docparse` | docparse 0.4.0 호환 계층 |
| `viewer` | 브라우저 모듈과 기본 뷰어 화면 |
| `deploy` | 서버 오프라인 컨테이너 이미지(`Dockerfile`, `entrypoint.sh`, `healthcheck.py`, `compose.yaml`, `k8s-deployment.yaml`, `verify.sh`) |
| `tools` | 오프라인 묶음, 호환 대조, 측정 도구(`stress`) |
| `corpus/manifest` | 평가 묶음의 파일 목록. 문서 원본은 저장소에 없다 |

| 문서 | 내용 |
|---|---|
| [docs/api/README.md](docs/api/README.md) | 파이썬 API, 명령줄, 변환 서버 옵션·지표, 엔진 프로세스, 검토 화면, 시험 조건 |
| [docs/spec](docs/spec) | 요구사항 목록, 정본·markdown·청크·뷰 패키지 규격, HTTP API(`openapi.yaml`) |
| [docs/ops/README.md](docs/ops/README.md) | 서버 오프라인 빌드, 메모리 산정, 여러 인스턴스, 관측, 보안, 업그레이드 |
| [docs/compat](docs/compat) | docparse 호환 대조 절차와 이름별 상태 |
| [docs/pilot.md](docs/pilot.md) | docparse를 쓰는 서비스에 넣고 되돌리는 순서, 시범 운영 점검표 |
| [docs/status.md](docs/status.md) | 「지금 수준」 측정 해설 |
| [docs/release](docs/release) | 판마다의 릴리스 노트 |
| [docs/mission](docs/mission) | 작업 묶음별 측정 기록 |

## 라이선스

MIT. 의존 라이브러리는 배포물에 넣지 않고 설치할 때 따로 받는다. 의존 라이브러리와 OCR 모델의 라이선스는 [THIRD_PARTY.md](THIRD_PARTY.md)에, 고지문은 [NOTICE](NOTICE)에 있다.
