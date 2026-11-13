# 포함한 자산의 출처와 라이선스

배포물에 넣은 모델 가중치·글꼴·데이터를 적는다(REQ-NFR-043). 글꼴 파일과 모델 가중치는 저장소와 휠에 넣지 않는다.

| 파일 | 내용 | 출처 | 라이선스 |
|---|---|---|---|
| src/docengine/fonts/substitution.json | 글꼴 이름과 대체 글꼴 이름의 대응표. 글꼴 자체는 없다 | 이 저장소에서 작성 | MIT |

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
| rea-hwp | 0.2.21 | hwp | MIT | License-Expression |
| starlette | 1.10.0 | server | BSD-3-Clause | License-Expression |
| tabulate | 0.10.0 | bench | MIT | License-Expression |
| typing-extensions | 4.16.0 | bench, server | PSF-2.0 | License-Expression |
| uvicorn | 0.54.0 | server | BSD-3-Clause | License-Expression |

- `bench` 묶음은 점수판 전용이고 배포 대상이 아니다(REQ-NFR-045). pymupdf는 AGPL-3.0과 상용 이중 라이선스다. pymupdf-layout과 pymupdf4llm은 메타데이터에 라이선스 항목이 없어 확인하지 못했다.
- 개발 도구(`dev` 묶음의 pytest·ruff·mypy·jsonschema·httpx)는 배포물과 설치 묶음에 들어가지 않아 표에서 뺐다.
- `viewer`의 npm 의존은 개발 의존(`devDependencies`)뿐이다(typescript 5.9.3 Apache-2.0, esbuild 0.25.12 MIT, playwright-core 1.64.1 Apache-2.0, 각 `node_modules/<이름>/package.json`의 `license` 값). 빌드한 `viewer.js`는 실행 의존이 없다(REQ-VIEW-041).

## 확인하지 못한 것

- OCR 모델 가중치: `tools/fetch_ocr_models.py`가 RapidOCR 모델 저장소(modelscope.cn RapidAI/RapidOCR v3.10.0)에서 PP-OCRv5 ONNX 파일 두 개를 받는다(`src/docengine/engines/image/models.py`). 저장소와 휠에는 넣지 않으며, 가중치의 라이선스는 확인하지 못했다.
- VLM 모델 가중치: `src/docengine/engines/image/vlm.py`의 허용 모델별 라이선스 값은 정의서 후보 목록을 옮긴 것이고 모델 카드를 직접 확인하지 않았다. 모델은 사용자가 띄운 외부 서버에서 돌고 이 저장소는 가중치를 받지 않는다.
- LibreOffice: 오피스 형식의 쪽 보기에 쓰는 외부 프로그램이다. 저장소와 휠에 넣지 않으며, 측정에 쓴 Docker 이미지(`docengine-lo:26.2.6`)에 든 구성 요소의 라이선스는 확인하지 못했다.
- 글꼴: 쪽 보기는 사용자 기계나 `DOCENGINE_FONT_DIR`의 글꼴을 쓴다. 글꼴 파일은 넣지 않으며 그 라이선스는 사용자 환경에 따른다.
