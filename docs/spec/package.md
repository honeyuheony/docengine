# 뷰 패키지 v1

뷰 패키지는 정본 하나로 만든 파일 묶음이다. 기본 뷰어 화면은 패키지만 받아 쪽 표시·썸네일·검색·근거 강조·복사를 한다(REQ-SRV-003). 서비스는 원본을 저장하지 않고, 처음 한 번 변환해 만든 패키지를 (필요하면 암호화해) 보관한다. 만드는 코드는 `docengine.package`다.

## 파일과 차례

패키지는 아래 차례로 파일을 담는다. 변환 서버의 응답 차례가 곧 이 표다. 머리 목록과 첫 쪽이 맨 앞에 오므로 뷰어는 앞부분만 받아도 첫 쪽을 그릴 수 있고(REQ-SRV-002), 서버는 문서 변환이 끝나기 전에 쪽을 받는 대로 내보낸다(REQ-SRV-023). 글 층과 검색 색인은 문서 끝에서 얻는 요소 트리가 있어야 만들 수 있으므로 쪽 뒤에 온다.

| 차례 | 파일 | 내용 | 요구사항 |
|---|---|---|---|
| 1 | `head.json` | 패키지 판(`package_version` 1.0), 정본 스키마 판, 결과 판, 뷰 출력 판(`view_output`, REQ-VER-001), 원본 SHA-256, 메타데이터, 방식(`vector`·`raster`), 쪽 크기 목록(pt). 변환 서버가 내보내는 `head.json`에는 요청에 실제로 적용한 옵션 기준의 `parse_signature`와 문서별 `view_signature`(`pm<page>:vo<view>` 뒤에 `flow.html`이 있으면 `:fl<flow>`, 실제 LibreOffice 조판 쪽이 있으면 `:lo<주판>.<부판>` 접미사, REQ-VER-010·REQ-SRV-043), `package_encoding`(`identity`·`gzip`, REQ-SRV-039)을 함께 싣고, 라이브러리 `build_package`는 선택 키워드 인자로 넘길 때만 싣는다. 스트림에서는 첫 쪽 시점의 값만 담으므로 메타데이터는 형식과 원본 SHA-256뿐이고 쪽 크기는 첫 쪽 하나뿐이다. 전체 값은 `complete.json`에 있다 | REQ-SRV-001·007·039·043, REQ-VER-010 |
| 2 | 쪽마다 `pages/NNNN.svg` | 쪽 SVG. 그림은 `../images/…` 상대 URL로 가리킨다. 그 뒤에 3·4번이 이어지고 다음 쪽으로 넘어간다 | REQ-SRV-001, REQ-VIEW-003 |
| 3 | 그 쪽에서 처음 쓰인 `images/<sha256>.<확장자>` | 그림 바이트. 같은 그림은 한 번만 담는다. 확장자는 `png`·`jpg`·`gif`·`bmp`·`svg`·`webp`(모르면 `bin`)이며, 서버에서 `image_format=webp`로 바꾼 그림은 `images/<원래 ref>.webp`로 담는다 | REQ-SRV-008·040 |
| 4 | 쪽마다 `thumbs/NNNN-160.png`, `thumbs/NNNN-320.png` | 썸네일. 래스터 함수를 줄 때만 만든다. 변환 서버의 응답에는 없다 | REQ-VIEW-004 |
| 5 | 모든 쪽의 `text/NNNN.json` | 글 층: `{page, spans}`, 구간마다 `eid`(요소 id), `off`(요소 글 안 시작 글자 번호), `text`, `box`([x0, y0, x1, y1] pt) | REQ-SRV-001, REQ-VIEW-010 |
| 6 | `flow.html`, `flow.css` 및 흐름 보기 전용 `images/<sha256>.<확장자>` (선택) | 쪽 모델이 없는 문서와 `xlsx`·`ods`(쪽 모델이 있어도 함께 담으며, 복사 방지 `raster=True` 패키지는 제외)의 정적 HTML(`flow.html`), 바로 뒤따르는 스타일시트(`flow.css`), 그리고 흐름 보기 안에서 처음 참조한 그림 바이트. `flow.html`에는 `<style>` 요소·`style` 속성 없이 `<link rel="stylesheet" href="flow.css">`만 둔다. 쪽에서 이미 담은 그림은 다시 담지 않으며, `image_format=webp`로 바꾼 그림은 `images/<원래 ref>.webp`로 담고 `flow.html`의 `img src`도 그 이름을 가리킨다 | REQ-ENG-047, REQ-VIEW-006, REQ-SRV-040·041·042 |
| 7 | `search.json` | 문서 안 검색 색인: 쪽마다 글 층 구간 목록. 검색할 때 공백을 빼고 NFKC로 전각·반각을 맞춘다 | REQ-SRV-004 |
| 8 | `canonical.json` | 정본 JSON. 변환마다 달라지는 `engine_log.timings`는 비워 담으므로 같은 문서는 같은 바이트가 된다. `include_canonical=False`로 뺄 수 있다 | REQ-SRV-001 |
| 9 | `chunks.json` (선택) | 변환 서버 요청 `outputs`에 `chunks`를 함께 준 경우에만 담는다. 패키지 JSON과 같은 직렬화(`sort_keys`, 공백 없음)로 `{"schema_version": "1.0", "chunks": [...]}`를 쓴다 | REQ-SRV-038 |
| 10 | `markdown.md` (선택) | 변환 서버 요청 `outputs`에 `markdown`을 함께 준 경우에만 담는다. 단독 `outputs=markdown` 응답 본문과 바이트가 같은 UTF-8 글이다 | REQ-SRV-038 |
| 11 | `complete.json` | 쪽 수, 전체 쪽 크기(`page_sizes`), 전체 메타데이터(`metadata`), 목차(`toc`), 이 파일을 뺀 모든 파일의 원본 바이트 SHA-256(`files`). `flow.html`이 있는 패키지에만 `flow_images`(흐름 보기가 참조하는 그림 파일 이름 목록, 처음 참조한 차례·중복 없음, 그림이 없으면 `[]`)를 더하고 쪽만 있는 패키지에는 키를 생략한다. 서버 요청에 `include_index=true`를 주면 항목별 tar 바이트 색인(`entries`)과 쪽별 그림 목록(`page_images`)을 더한다 | REQ-SRV-001·005·039·041 |

쪽이 없는 정본(조판하지 못한 hwpx, 조판 백엔드가 없거나 실패한 오피스 문서·md·txt·html·csv 등)은 변환이 끝난 뒤 같은 차례로 보내며 2~5번이 없다.

쪽 번호 `NNNN`은 1부터 시작하는 네 자리 수다. JSON 파일은 키를 사전 순으로 정렬하고 공백 없이 쓰므로 같은 정본은 같은 바이트가 된다. 목차(`toc`)는 정본 본문의 제목 요소를 읽는 차례대로 모은 목록이고, 항목은 `eid`(요소 id), `level`(제목 수준), `page`(첫 위치 근거의 쪽 번호), `title`(제목 글)이다. 위치 근거가 없는 제목은 뺀다. hwp5·hwpx는 문단 모양 머리 종류가 개요이고 글이 있는 문단을 개요 수준 + 1 등급(최대 9)의 제목으로 판정한다.

## 한 파일로 옮기기

한 파일이 필요하면 위 차례대로 쌓은 비압축 tar(USTAR)를 쓴다. 파일마다 시각을 0, 권한을 0644로 고정해 같은 패키지는 같은 바이트가 된다. ZIP은 중앙 목록이 파일 끝에 있어 첫 쪽부터 그릴 수 없으므로 쓰지 않는다.

## 응답 도중의 실패

첫 쪽을 보낸 뒤의 오류와 처리 시간 상한 초과는 상태 코드를 바꿀 수 없다. 그 시점까지 보낸 tar에 `{"error": 코드, "message": …}`를 담은 `error.json`을 끝 항목으로 더하고 tar를 닫으며 `complete.json`은 보내지 않는다. 따라서 `complete.json`이 없는 응답은 끝나지 않은 패키지다. `package_encoding=gzip` 요청이어도 `error.json`은 압축하지 않으며, 키를 준 요청이면 `error.json`도 다른 파일과 같은 방식으로 암호화한다.

## 항목별 gzip 인코딩(`package_encoding`, REQ-SRV-039)

변환 서버 요청의 `package_encoding`은 `identity`(기본값) 또는 `gzip`이다. 서버가 내보내는 `head.json`에는 늘 `"package_encoding": "<값>"`을 싣는다.

- `gzip`이면 `head.json`, `complete.json`, `error.json`, `images/` 아래 파일을 뺀 모든 항목(`pages/*.svg`, `text/*.json`, `flow.html`, `flow.css`, `search.json`, `canonical.json`, `chunks.json`, `markdown.md`)을 각각 `gzip.compress(raw, compresslevel=6, mtime=0)`으로 압축한다. 받는 쪽이 스트림을 읽는 도중 `head.json`만 보고 압축 여부를 알 수 있도록 `head.json`은 어떤 경우에도 압축하지 않는다.
- 항목별 처리 순서는 고정이다. (1) 원본 바이트의 SHA-256을 `complete.json`의 `files`에 적는다. (2) 압축 대상이면 gzip으로 압축한다. (3) `key`가 있으면 AES-256-GCM(12바이트 nonce, AAD = 항목 이름)으로 암호화한다. (4) USTAR 항목으로 쓴다.
- docengine 기본 뷰어(`viewer/`)는 `identity`와 `gzip`·암호화 패키지를 모두 연다.

## 그림 WebP 축소(`image_format=webp`, REQ-SRV-040)

변환 서버 요청에 `image_format=webp`를 주면 대상 래스터 그림(`image/png`·`image/jpeg`·`image/bmp`·`image/tiff`)을 요청마다 WebP로 축소한다(GIF·SVG·WebP와 그 밖의 형식은 원본을 둔다).

- 그림마다 다음 여섯 단계를 순서대로 적용한다. (1) Pillow로 연다(픽셀은 풀지 않는다). (2) 가로×세로가 60,000,000 화소를 넘으면 원본을 둔다. (3) EXIF 회전을 먼저 반영한다(`ImageOps.exif_transpose`). (4) 긴 변이 `image_max_side`(256~8192, 기본 2000)보다 크면 비율을 지켜 LANCZOS로 줄인다. (5) 알파 채널이 있으면 RGBA, 없으면 RGB로 바꿔 품질 `image_quality`(1~100, 기본 85)의 WebP로 인코딩한다. (6) 결과가 원본 이상의 바이트이거나 열기·풀기·인코딩에 실패하면 원본을 둔다.
- 바꾼 그림은 `images/<원래 ref>.webp`로 담고 쪽 SVG의 `href`·`page_images`와 흐름 보기(`flow.html`)의 `img src`·`flow_images`도 그 이름을 가리킨다. `complete.json`의 `files` 해시는 WebP 바이트의 SHA-256이며, 정본(`canonical.json`) 안의 그림 ref(`image_ref`·쪽 `Image.ref`, 원본 바이트의 SHA-256)는 바꾸지 않는다.

## 바이트 위치 색인(`include_index=true`, REQ-SRV-039)

변환 서버 요청에 `include_index=true`를 주면 `complete.json`에 두 키를 더한다(`false`이면 넣지 않는다). 응답 헤더로 위치를 알리지 않으며, 수신 측은 스트림 마지막 항목(`complete.json`)의 위치를 직접 기록한다.

- `entries`: `complete.json` 앞의 모든 tar 항목마다 `{"offset", "size", "raw_size", "encoding", "encrypted"}`를 기록한다. `offset`은 tar 스트림 처음부터 센 그 항목 페이로드의 첫 바이트 위치(512바이트 USTAR 헤더 직후)이고, `size`는 tar에 실제로 쓴 페이로드 길이(압축·암호화 뒤), `raw_size`는 원본 바이트 길이, `encoding`은 `"gzip"` 또는 `"identity"`, `encrypted`는 불리언이다. `complete.json` 자신은 `entries`에 들어가지 않는다.
- `page_images`: 쪽 번호 문자열(`"1"`, `"2"`, …)마다 그 쪽 SVG가 참조하는 그림 파일 이름(`"images/<ref>.<ext>"`) 목록이다. 처음 참조한 차례로 중복 없이 적으며 그림이 없는 쪽은 빈 목록(`[]`)이다. 쪽이 없는 문서(흐름 보기)는 `{}`이다.

## 검증

패키지를 읽는 쪽(`read_package`·`open_package`)은 키가 있으면 먼저 복호화한 뒤, `head.json`의 `package_encoding`과 항목별 압축 규칙에 따라 압축 대상을 풀고 `complete.json`의 `files` 해시로 모든 파일을 검증한다. `complete.json`에 `entries`가 있으면 각 항목의 `offset`·`size`·`raw_size`·`encoding`·`encrypted`가 실제 tar 바이트와 맞는지도 함께 검증하며, 하나라도 어긋나면 `PACKAGE_CORRUPT`로 거부한다(REQ-SRV-005·039).

## 암호화

호출자가 32바이트 키를 주면 파일마다 AES-256-GCM으로 암호화한다(REQ-SRV-006). nonce는 파일마다 무작위 96비트이고, 추가 인증 데이터는 패키지 안 경로다. 암호화한 파일은 nonce 12바이트 뒤에 암호문을 붙인 바이트다. 경로가 인증되므로 파일을 다른 자리로 옮기면 풀리지 않는다. `complete.json`의 해시는 암호화 전 바이트로 계산한다. 같은 키를 여러 문서에 쓸 수 있어 결정적 nonce는 쓰지 않으며, 그래서 암호화한 패키지는 만들 때마다 바이트가 다르다. 결정성은 암호화 전 패키지로 판정한다. 키는 어디에도 쓰지 않는다.

## raster 방식

복사를 막아야 하는 문서는 쪽 SVG·글 층·정본 대신 쪽 PNG(`pages/NNNN.png`, 144dpi)만 담는 raster 방식 패키지를 만든다(REQ-SRV-009). 검색 색인에는 글 없이 요소 id·글자 번호·상자만 남는다. 쪽 PNG와 썸네일은 호출자가 넘긴 래스터 함수(SVG 문자열과 폭을 받아 PNG를 돌려줌)로 만든다. 배포물에 넣을 래스터 라이브러리는 아직 정하지 않았다.

## 워터마크

패키지에는 워터마크를 넣지 않는다. 열람자별 워터마크는 기본 뷰어 화면이 겹쳐 그린다(REQ-SRV-010).

## 흐름 보기, 스타일시트와 시트 탭(`flow.html`, `flow.css`, `flow_images`, REQ-SRV-041·042)

쪽 모델이 없는 문서(조판하지 못한 hwpx, 조판 백엔드가 모두 실패하거나 없는 오피스 문서·html·md·txt·csv)와 `xlsx`·`ods`·`csv`(LibreOffice 조판으로 쪽이 생겨도 함께 담으며, 복사 방지 `raster=True` 패키지는 제외)의 패키지는 `search.json` 앞에 `flow.html`, 바로 뒤에 `flow.css`, 그리고 흐름 보기에서 참조하는 그림(`images/<sha256>.<확장자>`)을 담는다. 원문의 스크립트·이벤트 속성·외부 주소·`<style>` 요소·인라인 `style` 속성은 넣지 않으며(REQ-ENG-047, REQ-VIEW-006, REQ-SRV-042), `flow.html`의 `<head>`에는 `<link rel="stylesheet" href="flow.css">`를 둔다.

- `flow.css`는 외부 글꼴·외부 주소 없이 고정 기본 규칙(본문 최대 폭 820px 가운데 정렬, 한글 글꼴 목록, 제목·표·`figure`/`img`·코드 블록·목록 규칙, 긴 단어 줄바꿈 `overflow-wrap:anywhere`)과 문서 안에서 나온 차례대로 결정적으로 매긴 동적 class 규칙(열 너비·행 높이·틀 고정 위치·셀 서식·시트 탭 규칙)으로 이루어진다. 같은 문서는 같은 `flow.html`·`flow.css` 바이트를 낸다. `flow.css`는 `complete.json`의 `files`·`entries`(`include_index=true`일 때)에 들어가며 gzip·암호화 규칙은 다른 글 항목과 같다.
- 시트 격자(`xlsx`·`ods`·`csv`)에서 숨김 시트를 뺀 보이는 시트가 둘 이상이면 JavaScript 없이 동작하는 CSS 라디오 탭(`<input type="radio">`와 `<label>`)으로 시트를 고르게 하며 첫 시트를 기본 선택한다. 보이는 시트가 하나면 탭을 내지 않는다. 열 너비·행 높이·틀 고정과 함께 숫자 칸 오른쪽 정렬, 병합 칸, 머리 행 음영, 가로·세로 스크롤 컨테이너를 제공한다.
- 정본 `Kind.PICTURE` 요소에 유효한 `image_ref`(소문자 64자리 SHA-256)가 있고 해당 그림이 패키지에 있으면 `<figure data-eid="…"><img src="images/<ref>.<ext>" alt="…"></figure>`로 낸다(캡션이 있으면 `<figcaption>` 포함). 없으면 `<p>[그림] …</p>`로 물러난다.
- 흐름 보기가 참조하는 그림은 쪽에서 이미 담은 그림과 겹치지 않게 한 번만 담으며, `complete.json`의 `files`·`entries`(`include_index=true`일 때)와 `flow_images`에 기록한다. `flow_images`는 `flow.html`이 있는 패키지에만 넣고(그림이 없거나 `xlsx`·`ods` 시트 표이면 `[]`), 쪽만 있는 패키지에는 키를 두지 않는다.
- 흐름 보기 출력 판 상수는 `FLOW_VIEW_VERSION = 2`(`docengine.model.types`)이며 `VIEW_OUTPUT_VERSION`은 `1`을 유지한다.

## 문서별 화면 서명(`view_signature`, REQ-VER-010·REQ-SRV-043)

변환 서버가 내보내는 `head.json`의 `view_signature`는 기본 `pm<page_model>:vo<VIEW_OUTPUT_VERSION>` 뒤에 패키지가 `flow.html`을 담으면 `:fl<FLOW_VIEW_VERSION>`을, 문서의 쪽을 LibreOffice 조판으로 실제로 만들었으면 `:lo<주판>.<부판>`을 차례로 붙인다. 흐름 보기 수록 여부는 `docengine.package.includes_flow_view` 한 함수로 판정하며, 조판기 판은 실제로 실행한 LibreOffice의 판에서 주·부 판만 취한다. LibreOffice로 조판했더라도 판 문자열에서 `<주판>.<부판>` 숫자를 읽지 못한 경우(`unknown` 등)에는 `:lo` 접미사를 붙이지 않으므로, 이후 LibreOffice 판을 올려도 서명 비교만으로는 재처리 대상으로 잡히지 않는다.

| 문서·조판 상태 | `flow.html` | LibreOffice 조판 쪽 | `head.json` `view_signature` 예 |
|---|---|---|---|
| `hwp5`·`hwpx`·`pdf`·이미지 | 없음 | 없음 | `pm1:vo1` (`/v1/health`와 같음) |
| LibreOffice로 조판한 `docx`·`pptx`·`odt`·`odp`·`txt`·`html`·`md` 및 변환 뒤 조판한 `doc`·`ppt`·`xls` | 없음 | 있음 | `pm1:vo1:lo26.2` |
| LibreOffice로 인쇄 쪽을 만든 `xlsx`·`ods`·`csv` | 있음 | 있음 | `pm1:vo1:fl2:lo26.2` |
| 조판하지 못한 `hwpx`(쪽 정의 없음, 조판 크기 기준 초과, 조판 실패), 인쇄 영역 없는 `xlsx`·`ods`·`xls`, 시도할 조판 백엔드가 없거나(경고 없음) 조판이 실패한(`RENDER_DEGRADED`) `md`·`txt`·`html`·`csv` | 있음 | 없음 | `pm1:vo1:fl2` |
| 조판기가 없거나 `DOCENGINE_OFFICE_RENDERER=none`으로 내려간 오피스 문서(`doc`·`ppt`·`xls`는 변환 불가로 `MISSING_COMPONENT` 종료), 또는 LibreOffice 변환 뒤 쪽 조판이 실패해 0쪽으로 내려간 오피스 문서(`doc`·`ppt`·`xls` 포함, 변환 자체가 실패하면 오류로 종료) | 있음 | 없음 | `pm1:vo1:fl2` (`:lo` 없음) |
| LibreOffice 조판 뒤 1쪽 이상 내보내고 중간에 실패한 오피스 문서 | `xlsx`·`ods`만 있음 | 있음(일부 쪽) | `pm1:vo1:lo26.2` (`xlsx`·`ods`는 `pm1:vo1:fl2:lo26.2`) |
| LibreOffice로 조판했으나 판을 읽지 못한 경우(`unknown` 등) | 형식별 동일 | 있음 | `:lo` 접미사 없음(`pm1:vo1` 또는 `pm1:vo1:fl2`) |
