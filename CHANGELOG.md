# 변경 기록

판마다 바뀐 판 종류, 영향받는 형식·요소 종류, 점수판 차이를 적는다(REQ-VER-005).

## 0.1.0 / 스키마 1.2 그대로

- 판: 패키지 판을 0.1.0으로 올렸다. 변환 로직, 정본 스키마(`1.2`), 결과 판, `parse_signature`·`view_signature`는 0.0.9와 같고, 휠 안의 파이썬 파일과 자원 파일도 0.0.9와 바이트까지 같다. 바뀌는 값은 `GET /v1/health`의 `engine_version`(`0.1.0`)이다.
- 배포 예시: `deploy/compose.yaml`의 기본 이미지와 `deploy/k8s-deployment.yaml`의 컨테이너 이미지 태그가 0.0.2에 머물러 있던 것을 `0.1.0`으로 맞췄다.
- 오프라인 묶음: 구성은 0.0.9와 같고, docengine 휠, `requirements.txt`, `bundle.json`, `SHA256SUMS.txt`만 다르다. 상세 설명과 검증 기록은 `docs/release/0.1.0.md`에 있다.

## 0.0.9 / 스키마 1.2 그대로

- 식별 정보 정리: 소스·시험·문서와 오프라인 묶음에서 개인과 회사를 알 수 있는 이름을 지웠다. 저작권자 표기는 `woo`로, 이 저장소와 rea-hwp의 주소는 `<docengine 저장소>`·`<rea-hwp 저장소>`로, 기록 문서의 개발 기계 홈 경로 계정 이름은 `woo`로 바꿨다. 호환 계층을 부르는 사내 서비스는 주석과 문서에서 「호출 서비스」로, 시험 파일·시험 함수 이름에서 `caller`로 적는다(`tests/acceptance/test_req_cmp_005_caller_call_shapes.py`). 지난 git 이력은 고쳐 쓰지 않았다.
- 출력: 변환 로직, 정본 스키마(`1.2`), 결과 판, `parse_signature`·`view_signature`는 그대로다. 7묶음 표본 108건의 서버 패키지 tar가 0.0.8과 바이트까지 같았다(LibreOffice가 변환 시각을 그리는 `customIndexedColors.xlsx` 한 건 제외). 바뀌는 값은 `GET /v1/health`의 `engine_version`(`0.0.9`)과 점검 보고서의 TH-81·TH-83 미측정 사유 문구다.
- 오프라인 묶음: 구성은 0.0.8과 같다. 같은 날 다시 만든 0.0.8 묶음과 비교하면 docengine 휠, `requirements.txt`, `bundle.json`, `SHA256SUMS.txt`만 다르다. 상세 설명과 검증 기록은 `docs/release/0.0.9.md`에 있다.

## 0.0.8 / 스키마 1.2 그대로

- PDF 표: 바깥 세로선이나 일부 세로선이 빠진 표, 양옆이 열린 표, 여러 열 머리글 아래 칸을 나누고, 글자층이 있는 쪽의 그림 속 표(그은 선 표, 그림 넓이의 절반 이상인 선 없는 표)를 그림 요소의 자식 표로 둔다. 공개 평가 묶음 opendataloader-bench 200건의 표 TEDS가 0.862에서 0.948로 올랐다.
- PDF 제목과 읽는 차례: 굵은·색·대문자 제목 줄, 두 크기 표제, 큰 장 번호, 본문 단 먼저 읽기, 단 아래 각주, 위 첨자 차례 등 규칙을 고쳤다. 같은 묶음의 종합이 0.914에서 0.951로, 제목 MHS가 0.830에서 0.914로, 읽는 차례 NID가 0.948에서 0.960으로 올랐다. PDF 쪽 SVG와 그림은 0.0.7과 바이트까지 같고, 바뀌는 것은 정본·markdown·청크와 글 층이다.
- 한국어 이미지: 옆선 없는 서식 표, 겹줄로 나뉜 구역, 한국어 항목 제목을 복원해 parse-gold 한국어 이미지 26쪽의 제목 F1이 0.515에서 0.713으로, 표 칸 일치가 0.439에서 0.616으로 올랐다. 영어 이미지 값은 그대로다.
- hwp5 조판 비용 상한: 아주 큰 행 병합, 한 문단의 컨트롤 수천 개, 아주 큰 글자, 압축비 300배를 넘는 스트림처럼 조판이 입력 크기의 제곱으로 도는 hwp5를 조판 전에 `LIMIT_EXCEEDED`(422)로 끝낸다. 머리말·바탕쪽에 되풀이해 그린 큰 글자는 조판 중에 쪽마다 세어 멈춘다. 공개 h1 548건의 출력은 0.0.7과 바이트까지 같다.
- 처리 시간: 명령줄·파이썬 API는 같은 환경에서 엔진 프로세스를 두 번째로 띄울 때부터 import만 끝낸 템플릿 프로세스에서 fork한다(`DOCENGINE_CHILD_TEMPLATE=0`으로 끔). 변환 서버 작업자는 gc 대상 객체를 고정하고 LibreOffice 첫 시작 프로필을 한 번 만들어 문서마다 복사한다. 출력은 바뀌지 않는다.
- 서버 이미지: 최종 단계 ENV에서 기반 이미지의 표시용 값 `GPG_KEY`·`PYTHON_VERSION`·`PYTHON_SHA256`을 뺐다(반입 정적 검사가 `_KEY` 변수명을 비밀 노출로 막음).

## 0.0.7 / 스키마 1.2 그대로

- hwpx 쪽 보기: hwpx도 hwp5와 같은 내장 한글 조판(`docengine.engines.hwp_layout`)으로 쪽 SVG·글 층·`search.json`을 낸다. HWPX XML을 hwp5 레코드로 옮겨 같은 조판에 넣으며, 같은 문서를 hwp5·hwpx로 저장한 짝 44쌍에서 쪽 수와 글자 위치가 모두 같다. 쪽 보기가 생긴 hwpx 패키지에는 `flow.html`·`flow.css`를 담지 않고 `view_signature`는 `pm1:vo1`이 된다. 정본 요소의 글·제목·표는 0.0.6과 같고, markdown 그림 줄에 그림 주소가 채워지며 청크에 쪽 범위가 생긴다. 조판할 수 없는 hwpx(쪽 정의 없음, 조판 전 크기 기준 초과, 레코드 예산 초과)는 0.0.6과 같은 흐름 보기와 `RENDER_DEGRADED`로 끝난다. hwpx 메모리 상한은 hwp5와 같은 6,144MiB다.
- txt·html·md·csv 쪽 보기: LibreOffice가 있으면 오피스 문서와 같은 경로로 쪽을 낸다. html·md는 스크립트·외부 자원을 걷어 낸 HTML만 LibreOffice에 넘긴다. csv는 인쇄 쪽과 시트 흐름 보기를 함께 담는다(`view_signature` `:fl2:lo<판>`), txt·html·md는 `:lo<판>`이다. LibreOffice가 없거나 꺼져 있으면 0.0.6과 바이트까지 같은 흐름 보기를 경고 없이 낸다. LibreOffice가 있으면 이 네 형식도 조판 시간이 들며, 끄려면 `DOCENGINE_OFFICE_RENDERER=none`을 준다.
- 서버 이미지와 오프라인 묶음: perl을 미리 뺀 기반 이미지로도 빌드할 수 있게, 묶음에 `perl-base` `.deb`를 넣고 한 `RUN` 안에서 설치·LibreOffice 설치·제거를 끝낸 뒤 완성 이미지를 한 층으로 편다(모든 층에 perl 파일 없음). 반입 검사 정책에 맞춰 시스템 `libxml2`를 묶음에서 빼고(LibreOffice는 자체 libxml2를 씀), 체크섬 파일 이름을 `SHA256SUMS.txt`로 바꾸고, LibreOffice tarball 대신 해시를 확인한 `.deb`만 `libreoffice/DEBS/`에 담는다. 묶음 안 확장자 없는 파일은 `Dockerfile` 하나뿐이다. 상세 설명과 검증 기록 경로는 `docs/release/0.0.7.md`에 있다.

## 0.0.6 / 스키마 1.2 그대로

- hwp 읽기·조판 코드 흡수: 외부 git 의존성이던 rea-hwp 0.2.22의 HWP 5.0 읽기 코드를 `docengine.engines.hwp.binary`로, 한글 조판·SVG·수식 코드와 수치 표 8개를 `docengine.engines.hwp_layout`으로 옮겼다. `[hwp]` extra는 PyPI 패키지 `cryptography>=50.0`·`olefile>=0.47`만 받고, `pyproject.toml`·`uv.lock`에 git 주소가 남지 않는다. 옮긴 코드의 출처와 MIT 고지는 `NOTICE`·`THIRD_PARTY.md`에 있다.
- 출력과 판 값: 엔진 판 표기(`engine_log`의 `rea-hwp 0.2.22`, docparse 호환 출력의 `rea_hwp_version`)와 `parse_signature`·`view_signature`는 그대로다. 0.0.5 서버와 바꾼 서버로 받은 `hwp5`·`hwpx` 말뭉치 737건의 패키지 tar가 바이트까지 같았고, h1 점수판 무결 비율도 536/548로 같다. `GET /v1/health`의 `engine_version`만 `0.0.6`으로 바뀐다.
- `[hwp]` extra가 없을 때: 예전처럼 `hwp5`·`hwpx`는 `MISSING_COMPONENT`로 남는다. 판정 기준이 rea-hwp 대신 `olefile`·`cryptography` 누락으로 바뀌었다.
- 점수판 비교 대상 「rea-hwp 단독」(`docengine bench --engine rea-hwp`): rea-hwp를 설치한 외부 가상환경의 python을 `REA_HWP_PYTHON`으로 줘야 돈다. 없거나 빈 값이면 안내와 종료 코드 2로 멈춘다.
- 요청 서명 비밀 값 환경 변수: `docengine serve`가 `DOCENGINE_HMAC_SECRET`을 읽어 `ServerConfig.hmac_secret`에 넣는다(없거나 빈 문자열이면 서명 검사 안 함, 값은 공백을 자르지 않은 UTF-8 바이트). 비밀 값은 로그·`/v1/health`·`/metrics`·오류 응답·`repr`에 나오지 않고 작업자 프로세스 환경에서 빠진다. `X-Docengine-Signature`에 비ASCII 문자가 오면 `500` 대신 `401 UNAUTHORIZED`를 낸다.
- 서버 컨테이너 이미지의 perl-base 제거: `deploy/Dockerfile`이 `.deb` 설치를 마친 뒤 `perl-base`를 지우고, `deploy/verify.sh`는 이미지에 `perl`이 남아 있으면 실패한다. perl을 미리 뺀 기반 이미지로는 LibreOffice `.deb` 설치 스크립트(debconf)가 실패하므로 기반 이미지는 원본 `python:3.12-slim`을 쓴다. 상세 설명과 검증 기록 경로는 `docs/release/0.0.6.md`에 있다.

## 0.0.5 / 스키마 1.2

- 흐름 보기 그림과 `Element.image_ref`: 정본 스키마를 `1.2`로 올리고 `Element`에 선택 필드 `image_ref`(원본 그림 바이트의 64자리 소문자 SHA-256)를 추가했다(결과 판 `document_model 1`·`page_model 1`, 뷰 출력 판 `1`은 유지). `hwpx`(`BinData/*` 래스터 그림 새로 추출)·`docx`·`pptx`·`odt`·`odp` 및 변환 뒤 같은 엔진으로 읽는 `doc`·`ppt`의 `Kind.PICTURE` 요소에 `image_ref`를 채우고, 흐름 보기(`flow.html`)가 그림을 `<figure data-eid="…"><img src="images/<ref>.<ext>" alt="…"></figure>`로 낸다. 패키지에 해당 그림(WebP 축소 규칙 포함)과 `complete.json`의 `flow_images`(흐름 보기가 있는 패키지에만 수록, 쪽 전용 패키지는 생략)를 담으며, 1.0·1.1 정본 JSON을 그대로 읽는다.
- 흐름 보기 스타일시트(`flow.css`)와 시트 탭: 흐름 보기 판 상수 `FLOW_VIEW_VERSION = 2`를 추가했다. 패키지 `flow.html`에서 `<style>` 요소와 인라인 `style` 속성을 없애고 `<link rel="stylesheet" href="flow.css">`로 분리해 `flow.html` 바로 뒤에 결정적 `flow.css`(고정 기본 규칙과 문서별 class, 외부 글꼴·주소 없음, `files`·`entries` 및 gzip·암호화 대상 포함)를 담는다. 시트 격자(`xlsx`·`ods`·`csv`)에서 숨김 시트를 뺀 보이는 시트가 둘 이상이면 JavaScript 없는 CSS 라디오 탭을 내고, `xlsx`·`ods`는 LibreOffice 조판으로 쪽이 생겨도(복사 방지 `raster=True` 제외) 인쇄 쪽과 시트 탭 흐름 보기를 함께 담는다.
- 문서별 `view_signature`, `/v1/health` 조판기 상태, `DOCENGINE_OFFICE_RENDERER`: 변환 서버 `head.json`의 `view_signature`는 기본 `pm1:vo1` 뒤에 `flow.html`이 있으면 `:fl2`, 실제로 LibreOffice 조판으로 쪽을 만들었으면 `:lo<주판>.<부판>`을 차례로 붙인다. `GET /v1/health`는 기존 `view_signature`(`pm1:vo1`)를 유지하면서 `office_renderer`(`libreoffice`·`none`), `libreoffice_version`(문자열 또는 `null`), `flow_view_version`(정수 `2`)을 추가했다. 환경 변수 `DOCENGINE_OFFICE_RENDERER=none`을 주면 시작·`/v1/ready`·변환 전체에서 LibreOffice를 부르지 않고 오피스 문서를 `RENDER_DEGRADED` 흐름 보기로(`doc`·`ppt`·`xls`는 `MISSING_COMPONENT`) 끝내며, 허용 외 값은 서버 시작을 거부한다.
- 기본 뷰어(`viewer/`): 기존 AES-256-GCM 복호화에 더해 `package_encoding=gzip` 압축 해제(`DecompressionStream("gzip")`)를 지원해 `gzip` 및 `gzip`·암호화 패키지를 모두 열고, 스크립트 없는 격리 틀(`sandbox="allow-same-origin"`) 안에서 `flow.css`(`adoptedStyleSheets`)와 `flow_images`(`blob:` URL)를 적용한다. 쪽과 흐름 보기가 함께 있는 `xlsx`·`ods`에서 보기 전환(기본 쪽 보기, 흐름 보기 중 검색 시 쪽 보기 전환)을 제공한다.
- 영향 형식과 하위 호환: 0.0.4 대비 모든 형식에서 정본·`head.json`의 `schema_version`이 `1.2`, `parse_signature`가 `s1.2`로 바뀌며, `hwp5`·`pdf`·이미지 형식의 쪽 SVG·글 층·그림·`search.json`은 0.0.4와 바이트가 같고 `view_signature`는 `pm1:vo1`이다. 상세한 출력 차이, 호출 서비스 뷰어 안내, 검증 기록 경로는 `docs/release/0.0.5.md`에 있다.

## 0.0.4 / 스키마 1.1 그대로

- 변환 서버 OCR 옵션과 두 서명: `POST /v1/convert`와 `POST /v1/jobs`에 선택 불리언 폼 필드 `ocr_images`(기본 `true`), `ocr_furniture_pictures`(기본 `true`, hwp5 적용), `picture_layout`(기본 `false`, hwp5 적용)을 더하고 결과 공유 키에 반영했다. `docengine.model.versions`에 `parse_signature`·`view_signature`를 추가해 `GET /v1/health`와 서버가 내보내는 모든 패키지 `head.json`에 싣고, 릴리스 전 판 올리기 점검 규칙을 `docs/ops/README.md`에 더했다.
- 패키지 동봉 출력과 청크 옵션: `outputs`에 `package`와 `chunks`·`markdown` 조합(`package,chunks`, `package,markdown`, `package,chunks,markdown`)을 허용해 단일 tar에 `chunks.json`과 `markdown.md`를 함께 담는다. `outputs`에 `chunks`가 있을 때 `chunk_ceiling`·`chunk_context_header`·`chunk_table_format`을 받는다.
- 항목별 gzip·WebP 축소·바이트 색인: `outputs`에 `package`가 있을 때 `package_encoding`(`identity`·`gzip`, 서버 `head.json`에 늘 기록), `image_format`(`original`·`webp`)·`image_max_side`·`image_quality`, `include_index`(`complete.json`에 `entries`와 `page_images` 추가)를 지원한다. 정수 폼 값은 파이썬 정수 변환 자릿수 상한(4,300자리)을 넘는 입력도 `400 BAD_REQUEST`로 거절하며, WebP 축소는 주 프로세스 동시 실행 상한(`WEBP_MAX_CONCURRENT = 2`)에서 대기하다 시간 초과·연결 끊김·작업 취소 시 대기를 즉시 빠져나간다. `read_package`·`open_package`가 복호화·gzip 해제·해시·`entries` 오프셋을 함께 검증하며, 기본 뷰어(`viewer/`)는 `identity` 패키지만 연다.
- 영향 형식과 하위 호환: 스키마(`1.1`)·결과 판(`document_model 1`, `page_model 1`)·뷰 출력 판(`1`)과 엔진·docparse 호환 출력은 그대로다. 새 필드를 생략한 서버 요청의 패키지 tar는 `head.json`의 새 키 세 개(`parse_signature`·`view_signature`·`package_encoding`)와 그에 따른 `complete.json`의 `files["head.json"]` 해시, 그리고 원래 `image/webp`였던 그림이 있는 문서에서 그림 파일 이름(`.bin` → `.webp`)·그 그림을 참조하는 쪽 SVG(`pages/NNNN.svg`)의 `href`·`complete.json`의 `files` 키와 해당 SVG 해시가 바뀌는 경우를 빼면 0.0.3과 바이트가 같다. `GET /v1/health` 응답에도 `parse_signature`·`view_signature` 두 키가 추가된다.
- 점수판·검증 차이: 파싱 엔진·정본 스키마·`docparse` 호환 출력은 바뀌지 않아 기존 점수판 수치 변화는 없다. 상세 설명과 검증 기록 경로는 `docs/release/0.0.4.md`에 있다.

## 0.0.3 / 스키마 1.1 그대로

- OCR 모델 출처: RapidOCR의 ModelScope 변환본에서 PaddlePaddle 공식 허깅페이스 저장소(Apache-2.0, revision 커밋 고정)로 바꿨다. 파일은 검출 `PP-OCRv5_mobile_det.onnx`, 인식 `korean_PP-OCRv5_mobile_rec.onnx`, 인식 문자 사전 `korean_PP-OCRv5_mobile_rec.yml` 세 개이고, 바이트는 허깅페이스 원본 그대로다. 공식 ONNX에는 문자 사전 메타데이터가 없어 사전을 `inference.yml`의 `PostProcess.character_dict`에서 읽는다(`image` extras에 pyyaml 추가). 이전 모델 파일 이름으로는 OCR이 켜지지 않으니 `docengine fetch-ocr-models`로 다시 받는다.
- 영향 형식: 이미지와 그림 OCR이 도는 hwp5·pdf. OCR 엔진 판 표시(`EngineInfo.version`)의 해시가 `a4319856+92f0b778`로 바뀐다.
- 점수판 차이: 옛 모델과 같은 그림의 OCR 결과 비교는 `docs/release/0.0.3.md`에 있다.

## 스키마 1.2 / 결과 판 document_model 1, page_model 1

- 스키마: `Element`에 선택 필드 `image_ref`(`Kind.PICTURE` 요소가 가리키는 원본 그림 바이트의 소문자 64자리 SHA-256, 기본 `None`, JSON 직렬화 시 기본값이면 생략)를 더했다. 필드 추가만 있어 1.0·1.1 정본 JSON을 `image_ref=None`으로 그대로 읽고, `needs_reprocess`는 1.0·1.1 정본에 스키마 `RECOMMENDED`를 낸다. 결과 판(`document_model 1`, `page_model 1`)과 뷰 출력 판(`1`)은 그대로다.
- 영향 형식: hwpx(`BinData/*` 래스터 그림 새로 추출)·docx·pptx·odt·odp의 `Kind.PICTURE` 요소에 `image_ref`를 채우고, 흐름 보기(`flow.html`)가 그림을 `<figure><img src="images/<ref>.<ext>">`로 내며 패키지가 그 그림(WebP 규칙 포함)과 `complete.json`의 `flow_images`(흐름 보기가 있는 패키지에만 수록, 쪽 전용 패키지는 생략)를 담는다. hwp5·pdf·이미지·xlsx·ods 정본에는 `image_ref`를 넣지 않는다.
- 점수판 차이: 0.0.4(`120df55`) 사본 서버와 나란히 띄워 LibreOffice·OCR 포함 6개 형식 14건(hwp5·pdf·이미지·docx·pptx·xlsx 각 2건 이상)을 새 필드 없이 비교한 결과, 모든 쪽 SVG·글 층·그림·`search.json`과 tar 헤더의 바이트 차이는 0건이었다(허용 차이인 `schema_version` `1.1→1.2`, `parse_signature` `s1.1→s1.2`, docx·pptx 그림 요소의 `image_ref`, 흐름 격자 xlsx의 `flow_images: []`와 해당 해시만 변경, `docs/mission/image18.md`).

## 스키마 1.1 / 결과 판 document_model 1, page_model 1

- 스키마: 선택 필드 `figures`(문서에 그린 래스터 그림 목록과 그림마다 OCR 결과)와 정의 `figure`·`figure_text`·`ocr_outcome`을 더했다. 나눠 저장한 문서 모델 파일(`document_part`)도 `figures`를 가진다. 필드 추가만 있어 1.0 정본을 `figures` 없이 그대로 읽는다. 결과 판은 그대로다.
- 영향 형식: hwp5(다른 형식은 `figures`가 비어 키가 없다).
- 엔진 선택지: `EngineOptions.picture_layout`(그림 OCR 줄을 제목·문단·표로 나눔, 기본 거짓)과 `ocr_furniture_pictures`(거짓이면 머리말·꼬리말 그림 OCR을 건너뛰고 `furniture_skipped`, 기본 참)를 더했다. 기본값의 출력은 그대로다. 스키마와 결과 판은 바뀌지 않는다.
- docparse 호환 계층: docengine 확장 `docparse.assemble.hwp_views`(정본 하나로 OKF 문서·rea 서식·표 격자를 원본 기록 한 번 읽기로 조립, rea 글 층에 그림 OCR 글)와 `rea_layout`의 `located` 인자를 더했다. `hwp_views`에서는 표 칸 안 그림 OCR 글이 칸 글 끝에 붙고 칸 안 1×1 상자 판정에서 빠진다. `build_document`·`read_table_grid`·`read_hwp_view` 출력은 모델이 있어도 그대로다(`docs/compat/mapping.md` 「칸 안 그림 OCR」·「hwp_views」).
- 점수판 차이: H1 548건 bench의 채점 값·결과 파일 차이 0건(1.0 마지막 코드 대비). `figures`는 채점에 쓰지 않는다. 정본 JSON은 H1 합계 0.85% 늘었다(`docs/mission/figures15.md`).

## 스키마 1.0 / 결과 판 document_model 1, page_model 1

- 스키마: 선택 필드 `fonts`(글꼴 사용 기록, REQ-FONT-004)를 더했다. 필드 추가만 있어 기존 정본을 그대로 읽는다.
- 영향 형식: docx, pptx, odt, odp(조판 백엔드를 쓴 문서만 `fonts`가 있다).
- 점수판 차이: h1 앞 12건에서 기존 값 차이 0건. `backend_comparison`·`font_breakdown` 키를 더했다.
