# 포함한 자산의 출처와 라이선스

배포물에 넣은 모델 가중치·글꼴·데이터를 적는다(REQ-NFR-043). 모델 가중치는 저장소와 휠에 넣지 않는다. 글꼴 파일은 재배포가 허용된 OFL 글꼴을 고친 조판용 파생 글꼴만 넣는다(REQ-FONT-002). 아래 파생 글꼴 여덟 파일(`.ttf`)은 합계 1,430,400바이트이고, 휠은 487,618바이트(4c3e531)에서 1,298,266바이트(fffece7)로 커졌다(`uv build --wheel`로 만든 휠 파일 크기). hwp 조판 자료 여덟 파일(`src/docengine/engines/hwp_layout/data/*.json.gz`)은 합계 452,595바이트이고, 이 자료를 아래 「포함한 코드」의 rea-hwp 코드와 함께 옮기자 휠은 1,482,163바이트(0af07f3)에서 2,286,438바이트(dd5cb44)로 커졌다.

| 파일 | 내용 | 출처 | 라이선스 |
|---|---|---|---|
| src/docengine/fonts/substitution.json | 글꼴 이름과 대체 글꼴 이름의 대응표. 글꼴 자체는 없다 | 이 저장소에서 작성 | MIT |
| src/docengine/review/static/index.html | `docengine review` 검토 화면의 HTML | 이 저장소에서 작성 | MIT |
| src/docengine/review/static/review.js | `docengine review` 검토 화면의 스크립트. 외부 라이브러리 없음 | 이 저장소에서 작성 | MIT |
| src/docengine/review/static/review.css | `docengine review` 검토 화면의 스타일. 외부 글꼴 없음 | 이 저장소에서 작성 | MIT |
| src/docengine/fonts/layout/DocengineTallSans-Regular.ttf, src/docengine/fonts/layout/DocengineTallSans-Bold.ttf, src/docengine/fonts/layout/DocengineTallSans-Italic.ttf, src/docengine/fonts/layout/DocengineTallSans-BoldItalic.ttf | Docengine Tall Sans. 원본에서 hhea·typo 값을 1069/-293/0에서 1621/-1030/0으로, usWin 값을 1124/395에서 1621/1030으로 바꾸고(1000 단위) 글자 범위를 줄이고 힌팅을 빼고 이름을 바꿨다. 이유: 정답 PC의 Word는 없는 Humnst777 Lt BT를 Sans Serif Collection으로 그리는데, 그 글꼴은 라틴 글자 폭이 Noto Sans와 같고 줄 높이가 2.651em이다. LibreOffice 조판에서 Humnst777 Lt BT 자리에 쓴다 | Noto Sans 2.015(Copyright 2022 The Noto Project Authors, https://github.com/notofonts/latin-greek-cyrillic). LibreOffice 26.2.6.3 배포본의 파일에서 `tools/make_layout_fonts.py`로 만든다. 예약 이름(Reserved Font Name)은 없고, Noto가 Google의 상표라서 이름을 바꿨다 | SIL OFL 1.1(`src/docengine/fonts/layout/OFL.txt`, 바꾼 내용은 같은 폴더의 `FONTLOG.txt`) |
| src/docengine/fonts/layout/DocengineNarrowMono-Regular.ttf, src/docengine/fonts/layout/DocengineNarrowMono-Bold.ttf, src/docengine/fonts/layout/DocengineNarrowMono-Italic.ttf, src/docengine/fonts/layout/DocengineNarrowMono-BoldItalic.ttf | Docengine Narrow Mono. 원본의 모든 글자 모양과 폭을 가로로 1126/1229배 줄이고(폭 1229 → 1126, 2048 단위), hhea 값을 1705/-615/0에서 1521/-527/350으로, usWin 값을 1705/615에서 1884/514로 바꾸고, 줄인 글자와 맞지 않는 GPOS 표를 빼고 글자 범위를 줄이고 이름을 바꿨다. 이유: 정답 PC에 있는 Consolas는 모든 글자 폭이 1126이고 세로 값이 위와 같은데, LibreOffice에는 그 폭의 글꼴이 없어 비례 폭 Noto Sans로 그렸다. LibreOffice 조판에서 Consolas 자리에 쓴다 | Liberation Mono 2.1.5(Digitized data copyright (c) 2010 Google Corporation with Reserved Font Arimo, Tinos and Cousine. Copyright (c) 2012 Red Hat, Inc. with Reserved Font Name Liberation. https://github.com/liberationfonts/liberation-fonts). LibreOffice 26.2.6.3 배포본의 파일에서 `tools/make_layout_fonts.py`로 만든다. 새 이름은 예약 이름 넷(Liberation, Arimo, Tinos, Cousine)을 쓰지 않는다 | SIL OFL 1.1(`src/docengine/fonts/layout/OFL.txt`, 바꾼 내용은 같은 폴더의 `FONTLOG.txt`) |
| src/docengine/fonts/layout/OFL.txt, src/docengine/fonts/layout/FONTLOG.txt | 위 파생 글꼴의 SIL OFL 1.1 전문과 원본 저작권·예약 이름 문구(OFL.txt), 원본 판·출처 주소·바꾼 값·이유(FONTLOG.txt) | OFL 본문은 SIL Open Font License 1.1, 나머지는 이 저장소에서 작성 | SIL OFL 1.1 |
| src/docengine/engines/hwp_layout/data/font_metrics.json.gz | hwp 조판의 글꼴 이름별 글자 폭 표와 글꼴 별칭 규칙 | rhwp(Copyright (c) 2025-2026 Edward Kim)의 `font_metrics_data.rs`를 rea-hwp `tools/export_rhwp_metrics.py`로 옮긴 것 | MIT(NOTICE의 rhwp 항목) |
| src/docengine/engines/hwp_layout/data/font_metrics_pdf.json.gz | 위 폭 표의 보충: 한글 2022로 만든 정답 PDF에 내장된 글꼴 폭과 한글의 글꼴 대체 | rea-hwp `tools/build_pdf_font_metrics.py`가 정답 PDF에서 읽어 만든 수치. PDF 파일은 넣지 않는다 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/font_metrics_pdf_fill.json.gz | 정답 PDF 내장 글꼴 폭(`/Widths`·`/W`)으로 채운 빈 글자 폭과 HFT 글꼴(Type3로 찍힌 글자)의 폭 | rea-hwp `tools/build_pdf_fill_metrics.py`가 만든 수치 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/font_metrics_ttf.json.gz | 위 두 표에 없는 글자의 폭을 설치된 TrueType 글꼴의 전진폭으로 채운 보충 | rea-hwp `tools/build_ttf_font_metrics.py`가 글꼴 파일에서 측정한 수치. 글꼴 파일은 넣지 않는다 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/eq_glyph_metrics.json.gz | 한글 수식 엔진 글꼴(HYHWPEQ·HancomEQN·HBATANG)의 (가로 ppem, 세로 ppem)별 전진 폭 | rea-hwp `tools/build_eq_glyph_metrics.py`가 Windows GDI로 측정한 수치. 글꼴 파일은 넣지 않는다 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/legacy_eq_metrics.json.gz | 옛 수식 엔진의 HFT 글꼴 폭 표, 언어별 글꼴 대체 사슬, 바탕 글꼴 폭, 유니코드 → 한글 3.0 코드 대응표 | rea-hwp `tools/build_legacy_eq_metrics.py`가 한/글 설치 폴더의 HFT 글꼴과 바탕 글꼴에서 만든 수치. 글꼴 파일은 넣지 않는다 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/pua_hangul.json.gz | 옛한글 PUA → 첫가끝 자모 대응표와 기호 영역(U+F000~F0FF) 글자의 대체 글꼴 목록 | rea-hwp `tools/build_pua_hangul.py`가 한/글 설치 폴더의 기본 글꼴 목록과 Windows 글꼴에서 만든 표. 글꼴 파일은 넣지 않는다 | MIT(rea-hwp) |
| src/docengine/engines/hwp_layout/data/symbol_unicode.json.gz | 기호 글꼴(Wingdings·Wingdings 2·Wingdings 3·Webdings·Symbol) 글자 코드 → 유니코드 표 | rea-hwp `tools/build_symbol_unicode.py`가 WG2 N4384 7절 source reference와 Unicode가 공개한 Adobe `symbol.txt` 대응표에서 만든 표 | MIT(rea-hwp) |

## 포함한 코드

배포물(wheel)에 넣은 다른 프로젝트 유래 코드다. 저작권과 허가 문구 전문은 `NOTICE`에 있다.

| 코드 | 위치 | 출처 | 라이선스 |
|---|---|---|---|
| hwp5 읽기(OLE 컨테이너·레코드·복호화·문서 모델)와 한글 쪽 조판(장면·SVG·HTML·표·수식·기호) | `src/docengine/engines/hwp/binary/`, `src/docengine/engines/hwp_layout/`(원본 시험은 `tests/hwp_core/`에 두고 휠에는 넣지 않는다) | 같은 저자(김우헌)의 rea-hwp 0.2.22, 커밋 b81523f. `cli.py`는 옮기지 않았다 | MIT |
| 열기 암호 키 유도, 글꼴 폭 표, 글자 폭 측정·문단 배치·표·쪽 배치·테두리·번호 매기기·각주 구분선 계산 | `binary`의 `crypto.py`·`models/controls.py`·`models/docinfo.py`, `hwp_layout`의 `borders.py`·`common.py`·`decor.py`·`forms.py`·`heads.py`·`layout.py`·`metrics.py`·`notes.py`·`objects.py`·`reflow.py`·`tables.py`(rea-hwp가 rhwp에서 옮기거나 따라 다시 쓴 부분) | rhwp(https://github.com/edwardkim/rhwp, Copyright (c) 2025-2026 Edward Kim) | MIT |
| 한글 기본 금칙 문자 표, 줄 나눔 흉내, 제목 셀 속성 읽기 | `binary`의 `models/controls.py`, `hwp_layout`의 `reflow.py`·`metrics.py`(rea-hwp가 kordoc에서 옮긴 부분) | kordoc(https://github.com/chrisryugj/kordoc, Copyright (c) 2026 chrisryugj) | MIT |

## 의존 라이브러리

docengine 배포물(wheel)은 아래 라이브러리를 담지 않는다. 사용자가 설치 묶음(`docengine[hwp]` 등)을 고르면 pip·uv가 따로 받는다. 기본 설치(`dependencies`)에는 의존이 없다.

아래 표는 2026-11-12에 `uv sync --all-extras`로 설치한 환경에서 `importlib.metadata`로 읽은 값이다. 설치 묶음별 요구와 그 전이 의존을 모두 따라갔다. 라이선스 열은 패키지 메타데이터의 `License-Expression`, 없으면 `License`, 그것도 없으면 라이선스 분류자(`Classifier: License ::`)를 그대로 옮겼다. 이 저장소가 각 라이선스 본문을 따로 검토하지는 않았다.

| 패키지 | 설치된 판 | 설치 묶음 | 라이선스 | 출처 항목 |
|---|---|---|---|---|
| anyio | 4.16.0 | server | MIT | License-Expression |
| cffi | 2.1.1 | hwp, server | MIT-0 | License-Expression |
| click | 8.5.0 | server | BSD-3-Clause | License-Expression |
| cryptography | 50.0.2 | hwp, server | Apache-2.0 OR BSD-3-Clause | License-Expression |
| flatbuffers | 25.12.19 | bench, image | Apache 2.0 | License |
| greenlet | 3.5.6 | bench | MIT AND PSF-2.0 | License-Expression |
| h11 | 0.16.0 | server | MIT | License |
| idna | 3.20 | server | BSD-3-Clause | License-Expression |
| markdown-it-py | 4.2.0 | md | MIT License | 분류자 |
| mdurl | 0.1.2 | md | MIT License | 분류자 |
| networkx | 3.7 | bench | BSD-3-Clause | License-Expression |
| numpy | 2.5.4 | bench, image | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | License-Expression |
| olefile | 0.47 | hwp | BSD | License |
| onnxruntime | 1.31.1 | bench, image | MIT License | License |
| packaging | 26.3 | bench, image | Apache-2.0 OR BSD-2-Clause | License-Expression |
| pillow | 13.0.0 | image | MIT-CMU | License-Expression |
| playwright | 1.64.1 | bench | Apache-2.0 | License-Expression |
| protobuf | 7.36.2 | bench, image | 3-Clause BSD License | License |
| psutil | 7.2.2 | bench | BSD-3-Clause | License |
| pycparser | 3.12 | hwp, server | BSD-3-Clause | License-Expression |
| pyee | 14.0.0 | bench | MIT | License |
| pymupdf | 2.0 | bench | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | License |
| pymupdf-layout | 2.0 | bench | 확인하지 못함 | 메타데이터에 라이선스 항목이 없음 |
| pymupdf4llm | 2.0 | bench | 확인하지 못함 | 메타데이터에 라이선스 항목이 없음 |
| pypdfium2 | 5.14.0 | pdf | BSD-3-Clause, Apache-2.0, dependency licenses | License |
| python-multipart | 0.0.33 | server | Apache-2.0 | License-Expression |
| pyyaml | 6.0.3 | bench | MIT | License |
| starlette | 1.10.0 | server | BSD-3-Clause | License-Expression |
| tabulate | 0.10.0 | bench | MIT | License-Expression |
| typing-extensions | 4.16.0 | bench, server | PSF-2.0 | License-Expression |
| uvicorn | 0.54.0 | server | BSD-3-Clause | License-Expression |

- rea-hwp는 19차부터 의존 라이브러리가 아니다. 그 코드는 docengine 안에 옮겨 넣었고 위 「포함한 코드」에 적었다. `hwp` 묶음은 그 코드가 쓰는 olefile·cryptography(와 cryptography의 cffi·pycparser)만 받는다.
- `bench` 묶음은 점수판 전용이고 배포 대상이 아니다(REQ-NFR-045). pymupdf는 AGPL-3.0과 상용 이중 라이선스다. pymupdf-layout과 pymupdf4llm은 메타데이터에 라이선스 항목이 없어 확인하지 못했다.
- 개발 도구(`dev` 묶음의 pytest·ruff·mypy·jsonschema·httpx)는 배포물과 설치 묶음에 들어가지 않아 표에서 뺐다.
- `viewer`의 npm 의존은 개발 의존(`devDependencies`)뿐이다(typescript 5.9.3 Apache-2.0, esbuild 0.25.12 MIT, playwright-core 1.64.1 Apache-2.0, 각 `node_modules/<이름>/package.json`의 `license` 값). 빌드한 `viewer.js`는 실행 의존이 없다(REQ-VIEW-041).

## 오프라인 서버 컨테이너 이미지 구성 요소(`deploy/Dockerfile`)

오프라인 서버 컨테이너 이미지(`deploy/Dockerfile`, 준비 도구 `tools/build_offline_bundle.py --server-image`)는 `python:3.12-slim`(Debian 13 trixie, glibc 2.41) 위에 아래 구성 요소를 선택 또는 기본으로 넣는다. 라이선스 열은 2026-12-12에 빌드한 이미지(`docengine-server:dev-bc83c1c`) 안의 `/opt/libreoffice26.2/LICENSE`·`NOTICE`와 Debian 13 `/usr/share/doc/<패키지>/copyright` 파일에서 직접 읽은 값이다. 각 패키지의 원본 `copyright`·`LICENSE`·`NOTICE` 파일은 이미지 안에 그대로 둔다.

| 구성 요소 | 판(Debian 13 / TDF) | 포함 조건 | 라이선스(확인한 범위) | 출처 |
|---|---|---|---|---|
| `python:3.12-slim` | CPython 3.12.16, Debian 13.8(trixie) | 필수(기반 이미지) | CPython은 PSF-2.0, 기반 Debian 패키지 전체는 개별 검토하지 못함 | Docker Official Image `python:3.12-slim` |
| `tini` | `0.19.0-3+b8` | 필수(PID 1 init) | Expat(MIT) | Debian 13 `/usr/share/doc/tini/copyright` |
| LibreOffice(42개 deb: `libreoffice26.2*`·`libobasis26.2*`, 원본 tarball에서 꺼내 `libreoffice/DEBS/`에 담음) | `26.2.6.3` (원본 tarball SHA-256 `fd0e8f8f...303e0bc`) | 선택(`INCLUDE_LIBREOFFICE=1`) | 주 라이선스 MPL-2.0. 포함 서드파티 라이브러리·확장·글꼴·사전에 LGPL-3.0·LGPL-2.1·GPL-2.0·GPL-3.0·Apache-2.0·SIL OFL-1.1 등 혼재(`/opt/libreoffice26.2/LICENSE`·`NOTICE`). 개별 항목 본문은 모두 검토하지 못함 | TDF 공식 보관소 `downloadarchive.documentfoundation.org` |
| `fonts-noto-cjk` | `1:20240730+repack1-1` | 선택(`INCLUDE_LIBREOFFICE=1`) | SIL OFL 1.1 (Debian 패키징 GPL-3+) | Debian 13 `/usr/share/doc/fonts-noto-cjk/copyright` |
| `fonts-nanum` | `20200506-1` | 선택(`INCLUDE_LIBREOFFICE=1`) | SIL OFL 1.1 (Debian 패키징 GPL-3+, CC0-1.0) | Debian 13 `/usr/share/doc/fonts-nanum/copyright` |
| `fonts-liberation2` / `fonts-liberation` | `1:2.1.5-3` | 선택(`INCLUDE_LIBREOFFICE=1`) | SIL OFL 1.1 (Debian 패키징 GPL-2+) | Debian 13 `/usr/share/doc/fonts-liberation2/copyright` |
| `fonts-crosextra-carlito` | `20230309-2` | 선택(`INCLUDE_LIBREOFFICE=1`) | SIL OFL 1.1 (Debian 패키징 GPL-2+) | Debian 13 `/usr/share/doc/fonts-crosextra-carlito/copyright` |
| `fonts-crosextra-caladea` | `20200211-2` | 선택(`INCLUDE_LIBREOFFICE=1`) | SIL OFL 1.1 (Debian 패키징 Apache-2.0) | Debian 13 `/usr/share/doc/fonts-crosextra-caladea/copyright` |
| `fonts-dejavu-core` / `fonts-dejavu-mono` | `2.37-8` | 선택(`INCLUDE_LIBREOFFICE=1`) | Bitstream Vera / Arev (Debian 패키징 GPL-2+) | Debian 13 `/usr/share/doc/fonts-dejavu-core/copyright` |
| LibreOffice 런타임 공유 라이브러리(직접 지정 12개: `fontconfig`, `libxinerama1`, `libdbus-1-3`, `libcairo2`, `libcups2t64`, `libsm6`, `libice6`, `libxrender1`, `libxext6`, `libx11-xcb1`, `libnss3`, `libglib2.0-0t64`) | Debian 13 trixie (`apt/libreoffice/`) | 선택(`INCLUDE_LIBREOFFICE=1`) | `fontconfig`·X11 계열(`libxinerama1`·`libsm6`·`libice6`·`libxrender1`·`libxext6`·`libx11-xcb1`) MIT/X11, `libcairo2` LGPL-2.1/MPL-1.1, `libdbus-1-3` AFL-2.1 OR GPL-2+, `libcups2t64` Apache-2.0(GPL2/LGPL2 예외), `libnss3` MPL-2.0, `libglib2.0-0t64` LGPL-2.1+ | 각 패키지 Debian 13 `/usr/share/doc/<패키지>/copyright` |
| 위 공유 라이브러리의 전이 의존 Debian 패키지 31개(`libgnutls30t64`, `libkrb5-3`, `libfreetype6` 등) | Debian 13 trixie (`apt/libreoffice/`) | 선택(`INCLUDE_LIBREOFFICE=1`) | 확인하지 못함(이미지 안 `/usr/share/doc/<패키지>/copyright`에 원본 유지) | Debian 13 저장소 |

- `INCLUDE_LIBREOFFICE=0`으로 빌드하면 위 표의 LibreOffice 42개 deb와 글꼴·런타임 공유 라이브러리 51개 deb가 이미지에 들어가지 않는다.
- `INCLUDE_OCR_MODELS=1`로 빌드하면 PP-OCRv5 ONNX 두 파일과 인식 문자 사전이 `/opt/docengine/ocr-models/`에 들어가며, 라이선스는 아래 OCR 모델 가중치 항목과 같다.

## 확인하지 못한 것

- OCR 모델 가중치: `docengine fetch-ocr-models`(저장소의 `tools/fetch_ocr_models.py`도 같은 명령을 부른다)와 오프라인 묶음의 `--ocr-models`가 PaddlePaddle 공식 허깅페이스 저장소 `PaddlePaddle/PP-OCRv5_mobile_det_onnx`·`PaddlePaddle/korean_PP-OCRv5_mobile_rec_onnx`(커밋 고정 revision)에서 ONNX 두 개와 인식 문자 사전 `inference.yml`을 받는다(`src/docengine/engines/image/models.py`). 두 저장소의 라이선스 표시는 Apache-2.0이다. 저장소와 휠에는 넣지 않는다(오프라인 묶음은 `--ocr-models`를 줄 때만, 서버 컨테이너 이미지는 `INCLUDE_OCR_MODELS=1`일 때만 넣는다).
- VLM 모델 가중치: `src/docengine/engines/image/vlm.py`의 허용 모델별 라이선스 값은 정의서 후보 목록을 옮긴 것이고 모델 카드를 직접 확인하지 않았다. 모델은 사용자가 띄운 외부 서버에서 돌고 이 저장소는 가중치를 받지 않는다.
- LibreOffice 및 컨테이너 기반·전이 패키지: 서버 컨테이너 이미지에 넣는 TDF LibreOffice 26.2.6.3의 주 라이선스(MPL-2.0)와 `NOTICE`, 직접 지정한 Debian 13 글꼴·런타임 라이브러리·`tini`의 `copyright`는 위 표 범위까지 확인했다. 다만 LibreOffice 배포본 내부에 포함된 수많은 서드파티 라이브러리·사전·글꼴의 개별 본문, `python:3.12-slim` 기반 이미지 기본 패키지 전체, 전이 의존 Debian 패키지 31개의 개별 본문, 그리고 측정 전용 이미지(`docengine-lo:26.2.6`)의 나머지 구성 요소 라이선스는 일일이 검토하지 못했다.
- hwp 조판 자료의 측정 원본: `src/docengine/engines/hwp_layout/data/`의 수치 표는 rea-hwp 도구가 한/글 설치 글꼴·Windows 글꼴·정답 PDF를 측정하거나 WG2 N4384·Adobe `symbol.txt`를 변환해 만들었다. 측정 대상 글꼴·PDF와 변환 원본 파일은 넣지 않았고, 그 원본들의 이용 조건이 수치 표에 미치는지는 검토하지 못했다.
- 사용자 환경 글꼴: 쪽 보기는 위 표의 파생 글꼴과 컨테이너 내장 글꼴 6종 말고는 사용자 기계나 `DOCENGINE_FONT_DIR`의 글꼴을 쓴다. 그 글꼴의 라이선스는 사용자 환경에 따른다.
