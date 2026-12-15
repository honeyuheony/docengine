# mission-13 viewer18 노드: 기본 뷰어 흐름 보기 그림·`flow.css`, `gzip`·암호화 해제, 쪽·시트 전환

이 문서는 mission-13의 `viewer18` 노드(출발 커밋 `develop` `47e5102`, 브랜치 `mission/viewer18`)에서 수행한 기본 뷰어(`viewer/`)의 흐름 보기 `flow.css` 적용, `flow_images` 그림 복원, `package_encoding=gzip` 및 AES-256-GCM 암호화 패키지 해제, 쪽과 흐름 보기가 함께 있는 `xlsx`·`ods`의 보기 전환 UI 구현, 엄격한 콘텐츠 보안 정책(CSP) 아래 스타일·그림 적용 방식의 실측 비교, 그리고 실제 `docengine serve` 서버(포트 18193)와 Chromium·Firefox 브라우저 검증 결과를 정리합니다.

## 1. 배경과 범위

`47e5102`(image18·style18 병합)에서 패키지는 `flow.html`, `flow.css`, 흐름 보기 그림(`images/<sha256>.<확장자>`), `complete.json`의 `flow_images`를 담고, LibreOffice 조판이 있는 `xlsx`·`ods`는 쪽 SVG와 시트 탭 흐름 보기를 함께 담습니다. 그러나 기존 기본 뷰어(`viewer/src/app/app.ts`)에는 세 가지 한계가 있었습니다.

- `showFlow`가 `flow.html`을 `<iframe sandbox="" srcdoc>`에 넣을 때 `<link rel="stylesheet" href="flow.css">`를 걷어 내고 그림 상대 경로를 치환하지 않아 스타일과 그림이 적용되지 않았습니다.
- `fetchFile`이 AES-256-GCM 복호화만 지원하고 `head.json`의 `package_encoding: "gzip"` 항목별 압축 해제를 지원하지 않았습니다.
- `start`가 `page_count === 0 && "flow.html" in complete.files`일 때만 흐름 보기를 열어, 쪽과 `flow.html`이 함께 있는 `xlsx`·`ods`에서는 시트 탭 표로 전환할 수 없었습니다.

- **맡은 범위**: 18차 계약 5절. 허용 수정 파일은 `viewer/`, `tests/unit/test_viewer_flow.py`, `tests/unit/test_review_browser.py`, `tests/unit/test_review_server.py`, `docs/mission/viewer18.md`입니다. 파이썬 소스(`src/`)와 뷰어 CSP 정책(`style-src 'self'`)은 수정하지 않았습니다.
- **범위 밖**: 문서별 `view_signature` 접미사와 `/v1/health` 조판기 필드(`sig18`), 공개 문서 `README.md`의 `identity` 문구 갱신(릴리스 정리 범위).

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 5절 — 기본 뷰어가 흐름 보기에서 `flow.css`와 그림(암호화·gzip 포함)을 적용하고, 쪽·흐름 동봉 `xlsx`·`ods`에서 전환하며, 콘솔 CSP 오류가 없음 | 통과 | `viewer/src/app/{app.ts,index.html,app.css}`, `tests/unit/test_viewer_flow.py`(10건: `47e5102` 10/10 실패 → 현재 10/10 통과), `viewer/tests/viewer.test.mjs`(23/23 통과, Chromium·Firefox), `tests/unit/test_review_browser.py`(hwpx 그림·CSS 포함 통과), `data/mission18/viewer18/live_verify_results.json`(포트 18193 실서버 6종×2브라우저 `all_ok: true`, 콘솔·CSP 오류 0건) |
| `check`: 공통 확인 명령 7개 적합성 시험과 전체 시험·정적 검사 | 통과 | `data/mission18/viewer18/check.out`(`93 passed`), `data/mission18/viewer18/full_pytest.txt`(`3793 passed, 0 skipped`), `npm --prefix viewer run test:acceptance`(`23 passed, 0 failed`), `tsc --noEmit`·`ruff check`·`ruff format --check`(430파일)·`mypy src`(162파일) 오류 0건 |

## 3. 엄격한 CSP 아래 흐름 보기 `flow.css`·그림 적용 방식 실측과 선택 근거

기본 뷰어와 검토 서버(`src/docengine/review/__init__.py`의 `CSP`, `viewer/tests/viewer.test.mjs`)는 아래의 엄격한 CSP와 `X-Content-Type-Options: nosniff`를 모든 응답에 붙입니다.

```text
default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'
```

`srcdoc` 격리 틀은 부모 문서의 CSP를 물려받습니다. 실제 Chromium(headless shell)과 Firefox에서 일곱 가지 조합을 실험해 원자료 `data/mission18/viewer18/csp_experiment_results.json`(스크립트 `data/mission18/viewer18/record_csp_experiment.mjs`)에 기록했습니다.

| 시험 조합(`mode`) | Chromium CSS 적용 | Chromium 그림(`w×h`) | Chromium 오류 | Firefox CSS 적용 | Firefox 그림(`w×h`) | Firefox 오류 |
|---|---|---|---|---|---|---|
| `sandbox=""` + `<link href="blob:...">` | 실패 | `1×1`(`data:`) | `Not allowed to load local resource: blob:...` | 실패 | `1×1`(`data:`) | CSP `style-src 'self'` 위반 |
| `sandbox="allow-same-origin"` + `<link href="blob:...">` | 실패 | `1×1`(`data:`) | CSP `style-src 'self'` 위반 | 실패 | `1×1`(`data:`) | CSP `style-src 'self'` 위반 |
| `sandbox=""` + 인라인 `<style>` | 실패 | `1×1`(`data:`) | CSP `style-src 'self'` 위반 | 실패 | `1×1`(`data:`) | CSP `style-src 'self'` 위반 |
| `sandbox=""` + 같은 출처 `<link href="/flow.css">` | 성공 | `1×1`(`data:`) | 없음 | 성공 | `1×1`(`data:`) | 없음 |
| `sandbox=""` + `<img src="blob:...">` | — | `0×0`(차단) | `Not allowed to load local resource: blob:...` | — | `0×0`(차단) | `Security Error: moz-nullprincipal...` |
| `sandbox=""` + `<img src="data:...">` | — | `1×1`(표시) | 없음 | — | `1×1`(표시) | 없음 |
| `sandbox="allow-same-origin"` + `CSSStyleSheet`·`adoptedStyleSheets` + `<img src="blob:...">` | **성공** | **`1×1`(표시)** | **없음** | **성공** | **`1×1`(표시)** | **없음** |

### 3.1 채택 근거와 보안 불변식

1. **`blob:` 스타일시트와 인라인 `<style>` 불가**: `style-src 'self'`는 `blob:` URL과 인라인 스타일을 Chromium·Firefox 모두에서 차단합니다.
2. **같은 출처 `<link href="/pkg/flow.css">` 불가**: 평문 `identity` 패키지에서만 동작하며, AES-256-GCM 암호화·`package_encoding=gzip`·인증 토큰 헤더(`config.token`) 패키지에서는 브라우저가 직접 복호화·해제할 수 없습니다. 또한 `docengine review` 서버는 `_MEDIA_TYPES`에 `.css`가 없어 `application/octet-stream`과 `nosniff`를 내려 보내므로 `<link>`로 불러올 수 없습니다.
3. **`sandbox=""`에서 `blob:` 그림과 CSSOM 모두 불가**: `sandbox=""`는 불투명 출처(opaque origin, `null`)를 부여하므로 부모가 `URL.createObjectURL`로 만든 `blob:` 그림조차 양 브라우저에서 `naturalWidth=0`으로 차단되며, `frame.contentDocument`가 `null`이어서 CSSOM에도 접근할 수 없습니다.
4. **채택 방식(`sandbox="allow-same-origin"` + `adoptedStyleSheets` + `blob:` 그림)**:
   - `sandbox` 속성은 정확히 단일 토큰 `"allow-same-origin"`만 두고 `allow-scripts`·`allow-top-navigation`·`allow-forms`·`allow-popups`를 일절 넣지 않습니다.
   - `fetchFile`로 `flow.html`·`flow.css`·`flow_images`를 받아 복호화·gzip 해제·SHA-256 검증을 마친 뒤, `flow_images`는 `blob:` URL로 치환해 `srcdoc`에 넣고, 틀의 `load` 뒤 `new frame.contentWindow.CSSStyleSheet()`·`replaceSync(cssText)`·`frame.contentDocument.adoptedStyleSheets = [styleSheet]`로 스타일을 적용합니다.
   - 이 방식은 `src/` 수정과 CSP 완화 없이 평문·`gzip`·AES-256-GCM 암호화·`docengine review` 환경 모두에서 Chromium과 Firefox 양쪽 콘솔 오류 0건으로 동작합니다.
   - **스크립트 없는 격리 불변식 검증(CSP와 `sandbox` 역할 구분)**:
     - 뷰어 CSP(`script-src 'self'`)는 인라인 `<script>`, `<img onerror=...>`, `javascript:` URL을 차단합니다(검토자의 `csp_only_probe.out` 확인대로 `sandbox="allow-same-origin allow-scripts"`로 넓혀도 이 세 가지는 CSP만으로 막힙니다).
     - `sandbox="allow-same-origin"`(`allow-scripts`·`allow-forms`·`allow-popups`·`allow-top-navigation` 부재)은 CSP가 허용하는 같은 출처 `<script src="/evil.js">`, `<meta http-equiv="refresh">`, `<form>` 제출, `target="_blank"`·`window.open` 팝업, `target="_top"` 최상위 창 이동을 차단합니다.
     - `viewer18` 초기 시험(`test_flow_view_blocks_scripts_inline_events_javascript_urls_and_top_navigation`, `viewer.test.mjs`)은 인라인 공격과 `target="_top"`만 다루어 `allow-scripts` 회귀를 토큰 문자열 비교로만 잡는 한계가 있었으며, `fix18` 후속 정리(8절)에서 CSP가 허용하는 위 공격을 모두 추가해 `sandbox` 토큰에 `allow-scripts`·`allow-forms`·`allow-popups`·`allow-top-navigation`을 더하면 Chromium·Firefox 양쪽에서 행동 단언이 실패함을 확인했습니다.

### 3.2 `sandbox="" srcdoc` 외부 클라이언트용 `data:` 그림 실측 근거

호출하는 서비스의 뷰어가 `sandbox=""` 불투명 출처 `srcdoc`을 그대로 유지해야 할 때의 근거로 `sandbox-empty-data-img` 조합을 함께 측정했습니다(`data/mission18/viewer18/csp_experiment_results.json`). `img-src 'self' blob: data:` 정책 아래에서 `sandbox=""` 내부 `<img src="data:image/png;base64,...">`는 Chromium(`naturalWidth: 1, naturalHeight: 1, load_errors: []`)과 Firefox(`naturalWidth: 1, naturalHeight: 1, load_errors: []`) 모두에서 오류 없이 표시됐습니다. 반면 같은 조건의 `<img src="blob:...">`는 양 브라우저 모두 차단(`naturalWidth: 0`)됐으므로, `sandbox=""`을 유지하는 클라이언트는 그림을 `data:` URI로 치환해야 합니다.

## 4. 구현 요약

### 4.1 흐름 보기 `flow.css`·그림·`gzip`·암호화 해제 (`9b7a6fa`)

- `viewer/src/app/app.ts`:
  - `Head`에 선택 필드 `package_encoding?: "identity" | "gzip"`, `Complete`에 선택 필드 `flow_images?: string[]`을 추가했습니다. 알 수 없는 `package_encoding` 값은 `PACKAGE_CORRUPT` 오류로 거절합니다.
  - `fetchFile`에서 AES-256-GCM 복호화(12바이트 nonce 미만 검사 포함) 뒤에 `isGzipEntry(path)`(`head.json`·`complete.json`·`error.json`·`images/*` 제외, 파이썬 `package.is_gzip_entry`와 동일 규칙)가 참이면 브라우저 표준 `DecompressionStream("gzip")`으로 압축을 풀고 `complete.files[path]`의 SHA-256 해시와 대조합니다. 압축 해제 실패·해시 불일치는 모두 `PACKAGE_CORRUPT`로 올립니다.
  - 공용 `imageMime(path)`에 `webp: "image/webp"`를 추가해 흐름 보기와 쪽 SVG(`inlineImages`) 모두 WebP 그림을 올바른 MIME 형식으로 다룹니다.
  - `loadFlow`가 `flow.html`과 `flow.css`(존재 시)를 병렬로 받고, `complete.flow_images` 및 HTML 내 `images/<64자리 16진>.<확장자>`를 `fetchFile`로 받아 `URL.createObjectURL`로 바꿉니다. `prepareFlowHtml`은 `<link href="flow.css">`와 레거시 인라인 `<style>`·`style` 속성을 제거하고 `<img>` 태그의 `src`만 검증된 `blob:` URL로 치환합니다.
  - `frame.setAttribute("sandbox", "allow-same-origin")`으로 격리 틀을 만들고, `load` 이후 `adoptedStyleSheets`에 `flow.css`를 적용하고 `doc.images` 적재 완료를 기다린 뒤 `body[data-flow-ready="true"]`를 설정합니다. 생성한 Object URL은 `pagehide`에서 모두 회수합니다.
  - `ensureFlow`가 예외를 잡아 `#status`에 표시하므로 손상된 `flow.html`·`flow.css`·`gzip` 스트림이 조용히 멈추지 않고 `PACKAGE_CORRUPT`를 알립니다.

### 4.2 쪽·흐름 보기 전환 UI (`1fdc60b`)

- `viewer/src/app/index.html`·`app.css`·`app.ts`:
  - 도구 막대에 `<div id="view-switch" role="group" aria-label="보기 방식" hidden>`과 `#view-pages`(쪽 보기)·`#view-flow`(흐름 보기) 버튼을 추가했습니다.
  - `page_count > 0 && "flow.html" in complete.files`인 패키지(`xlsx`·`ods` 등)에서만 `#view-switch`를 보이고 기본 모드는 쪽 보기(`body[data-view="pages"]`)로 둡니다. 쪽 전용·흐름 전용 패키지에서는 전환 버튼을 숨겨 기존 화면과 같습니다.
  - 흐름 보기로 전환하면 `ensureFlow`로 격리 틀을 한 번만 생성해 캐시하므로 쪽 보기와 흐름 보기를 오가도 선택한 시트 탭 상태가 유지됩니다.
  - 흐름 보기 활성 상태(`body[data-view="flow"]`)에서는 `.page`와 `.side`를 숨기고 `.pages`를 `padding: 0; overflow: hidden`으로 맞춰 `.flow` 틀이 뷰어 높이 전체를 쓰도록 했습니다. 덕분에 스프레드시트 `.de-sheet-scroll` 내부 스크롤과 틀 고정이 이중 스크롤바 없이 동작합니다. 또한 `setZoom`·`fit`·`goTo`·방향 키 처리기가 흐름 보기에서 오류를 내지 않도록 막았습니다.

### 4.3 번들 크기와 런타임 의존(`TH-18`, `REQ-VIEW-041`)

- 런타임 의존 0건(`DecompressionStream`·`CSSStyleSheet` 등 브라우저 표준 API만 사용).
- `viewer/dist/viewer.js` gzip 크기: `1,134 B`(상한 `30 KiB`).
- 기본 뷰어 앱(`app.js`+`app.css`+`index.html`) gzip 크기 합: `7,059 B`(상한 `300 KiB`).

## 5. 실서버(포트 18193) 실표본 Chromium·Firefox 검증 결과

스크립트 `data/mission18/viewer18/live_verify.py`로 실제 `docengine serve --host 127.0.0.1 --port 18193` 서버를 띄워(흐름 보기 표본은 LibreOffice 비활성, `xlsx`·`ods`는 `docengine-lo:26.2.6` 컨테이너 활성화) 변환한 raw tar 패키지를 엄격한 CSP 헤더 아래에서 빌드한 `viewer/dist/app`으로 열어 Chromium과 Firefox 양쪽을 검증했습니다(`data/mission18/viewer18/live_verify_results.json`, `all_ok: true`).

| 표본과 패키지 옵션 | 유형 | 쪽 수 | Chromium 결과 | Firefox 결과 | 콘솔·CSP 오류 / 외부 요청 |
|---|---|---:|---|---|---|
| `noori.hwpx` (평문 `identity`) | 흐름 | 0 | 그림 4/4 `blob:` 표시(`1200×153` 등), `maxWidth: 820px`, `adopted: 1` | 그림 4/4 `blob:` 표시, `maxWidth: 820px`, `adopted: 1` | `0 / 0` |
| `noori.hwpx` (`gzip`+암호화+`webp`) | 흐름 | 0 | WebP 그림 4/4 `blob:` 표시, `maxWidth: 820px`, `adopted: 1` | WebP 그림 4/4 `blob:` 표시, `maxWidth: 820px`, `adopted: 1` | `0 / 0` |
| `poi__VariousPictures.docx` (LO 꺼짐, `gzip`+암호화+`webp`) | 흐름 | 0 | 브라우저 지원 래스터 2/2 표시(`130×92`, `192×176`), `maxWidth: 820px` | 브라우저 지원 래스터 2/2 표시, `maxWidth: 820px` | `0 / 0` |
| `three_sheets.xlsx` (LO+`gzip`+암호화, 3시트+숨김 1) | 쪽+흐름 | 3 | 기본 쪽 보기, 전환 후 3탭(`매출 현황`·`상세 내역`·`요약`), 머리 `rgb(243,245,248)`, 2번 탭 클릭 전환, 쪽 복귀 | 동일 통과 | `0 / 0` |
| `56644.xlsx` (LO 실표본, 2시트) | 쪽+흐름 | 7 | 기본 쪽 보기, 전환 후 2탭(`samplelist`·`lists`), 2번 탭 클릭 전환, 쪽 복귀 | 동일 통과 | `0 / 0` |
| `two_sheets.ods` (LO, 2시트) | 쪽+흐름 | 2 | 기본 쪽 보기, 전환 후 2탭(`첫시트`·`둘째시트`), 2번 탭 클릭 전환, 쪽 복귀 | 동일 통과 | `0 / 0` |

## 6. 시험 결과, RED → GREEN, 바뀐 기존 기대값

- **`47e5102` 대비 RED → GREEN**:
  - `data/mission18/viewer18/red_on_47e5102_final.txt`: 출발 커밋 `47e5102`의 `viewer/dist/app` 빌드에서 `tests/unit/test_viewer_flow.py` 10건 전부 실패(`10 failed`).
  - `data/mission18/viewer18/viewer_unit_final.txt`: 현재 브랜치에서 `tests/unit/test_viewer_flow.py`(10건)·`tests/unit/test_review_browser.py`(18건, 신규 hwpx 그림·CSS 시험 포함)·`tests/unit/test_review_server.py`(37건) 총 `65 passed` (`25.90s`).
- **뷰어 인수 시험(`npm --prefix viewer run test:acceptance`)**: `data/mission18/viewer18/viewer_acceptance_final.txt` — `23 passed, 0 failed` (`9.69s`, 기존 20건 + 신규 3건: Chromium·Firefox `gzip`+암호화 흐름 그림·CSS, 3시트 `xlsx` 쪽/흐름 전환 및 탭 클릭, 스크립트·이벤트·`javascript:`·`target="_top"` 차단).
- **공통 확인 명령(`check`)**: `data/mission18/viewer18/check.out` — `93 passed, 1 warning in 43.19s`.
- **전체 pytest(빌드한 `viewer/dist`로 1회 실행)**: `data/mission18/viewer18/full_pytest.txt` — `3793 passed, 1 warning in 2255.73s` (`0 skipped`).
- **정적 검사**: `npm --prefix viewer run typecheck` 통과, `ruff check src tests tools viewer/tests/make_fixture.py` 통과, `ruff format --check` 430개 파일 통과, `mypy src` 162개 파일 오류 0건.
- **바뀐 기존 기대값 목록**:
  1. `viewer/tests/viewer.test.mjs` 151행: `assert.equal(await frame.getAttribute("sandbox"), "")` → `assert.deepEqual((await frame.getAttribute("sandbox"))?.trim().split(/\s+/), ["allow-same-origin"])` (지휘자 사전 승인 `letter-1237`. 3절 실측대로 `sandbox=""`에서는 `blob:` 그림·스타일과 CSSOM이 모두 차단되어 `allow-scripts` 없는 `allow-same-origin` 단일 토큰으로 갱신하고, 같은 파일 23번 시험과 `tests/unit/test_viewer_flow.py`에서 스크립트·이벤트·`javascript:`·`top` 이동 차단을 직접 단언했습니다).

## 7. 알려진 한계, 범위 밖 문서 영향, 확인하지 못한 것

- **비브라우저 그림 형식(`.bin`)**: `poi__VariousPictures.docx`에 포함된 WMF·EMF·비지원 형식 3건은 `image18.md` 6절과 같이 패키지에 `.bin`으로 담기므로 브라우저가 해독하지 못해 `naturalWidth=0`으로 남습니다. 뷰어는 이 경우에도 콘솔·CSP 오류나 무한 대기 없이 나머지 브라우저 지원 그림(2건)과 본문을 정상 표시합니다.
- **범위 밖 문서 문구**: `README.md` 132행의 「기본 뷰어(`viewer/`)는 `identity` 패키지만 연다」는 이번 노드에서 `gzip` 해제를 지원하게 되어 사실과 달라졌으나, 허용 수정 파일 범위 밖이므로 건드리지 않았습니다. 후속 정리 노드에서 갱신이 필요합니다.
- **브라우저 최소 판**: `DecompressionStream("gzip")`과 `CSSStyleSheet`·`adoptedStyleSheets`는 Chrome 80+·Firefox 113+ 표준 기능이며, `viewer/build.mjs`가 대상으로 삼은 `chrome120`·`firefox115` 이상에서 동작함을 실제 Chromium과 Firefox로 확인했습니다. 그보다 오래된 브라우저에서는 확인하지 못했습니다.
- **병렬 노드 범위**: `sig18`의 문서별 `view_signature` 접미사와 `/v1/health` 조판기 필드는 이 노드의 범위 밖이므로 확인하지 못했습니다.

## 8. fix18 후속 정리

`viewer18` 검토에서 제기된 ordinary 지적 2건을 `mission/fix18` 브랜치(`4bf4dae`, `17a275b`)에서 고치고 검증했습니다.

1. **흐름 보기 중 검색 시 쪽 보기 전환 (`4bf4dae`)**:
   - **원인**: 쪽과 흐름 보기가 함께 있는 패키지에서 흐름 보기 상태(`viewMode === "flow"`)로 검색하면 `runSearch`가 `goTo`를 불렀으나 `goTo`가 흐름 보기에서 바로 돌아가고 `.side`가 `app.css`에서 숨겨져 화면에 변화가 없었습니다.
   - **수정**: `viewer/src/app/app.ts`의 `runSearch`와 검색 결과 버튼 처리기에서 검색 결과가 있고 쪽이 있으면 `setView("pages")`로 전환한 뒤 `goTo`·`.de-found` 강조를 실행하도록 고쳤습니다(검색 결과가 0건이면 `#count`만 `0건`으로 갱신하고 흐름 보기를 유지).
   - **검증**: 수정 전 빌드에서 `tests/unit/test_viewer_flow.py::test_dual_mode_search_from_flow_view_switches_to_pages_and_shows_results`와 `viewer/tests/viewer.test.mjs` 신규 시험이 `flow != pages`로 단언 실패(`data/mission18/fix18/red_search_in_flow.txt`, `red_viewer_search_in_flow.txt`)했고, 수정·빌드 뒤 Chromium·Firefox 양쪽에서 통과했습니다(`data/mission18/fix18/green_search_in_flow.txt`, `green_viewer_search_in_flow.txt`).
2. **격리 틀 악의 시험 보강 및 3.1절 CSP·`sandbox` 구분 정정 (`17a275b`)**:
   - **수정**: `tests/unit/test_viewer_flow.py`, `viewer/tests/make_fixture.py`, `viewer/tests/viewer.test.mjs`의 악의 `flow.html` 시험에 뷰어 CSP가 허용하는 같은 출처 `<script src="/evil.js">`, `<meta http-equiv="refresh" content="0;url=/beacon?meta-refresh">`, `<form action="/beacon">` 제출, `<a target="_blank">` 및 `window.open` 팝업을 추가해 Chromium·Firefox 양쪽에서 차단됨을 검증했습니다. 또한 본 문서 3.1절에 CSP(`script-src 'self'`)가 막는 공격과 `sandbox="allow-same-origin"`이 막는 공격을 사실대로 구분해 고쳤습니다.
   - **실행 중 `sandbox` 덮어쓰기 변이 검증**: `data/mission18/fix18/verify_sandbox_mutations.mjs`(원자료 `sandbox_mutation_results.json`, `sandbox_mutation.out`)로 실행 중 `app.js`의 `"allow-same-origin"`을 `allow-scripts`, `allow-forms`, `allow-popups`, `allow-top-navigation`, `allow-scripts allow-popups` 5종으로 덮어썼을 때, 토큰 문자열 비교 없이 행동 단언만으로도 Chromium·Firefox 2개 브라우저 × 5종 변이(총 10건)가 전부 실패함을 확인했습니다.
3. **시험 결과**:
   - `npm --prefix viewer run test:acceptance`: `24 passed, 0 failed` (`data/mission18/fix18/viewer_acceptance.out`).
   - `tests/unit/test_viewer_flow.py` + `tests/unit/test_review_browser.py`: `28 passed` (`data/mission18/fix18/viewer_pytest.out`).
   - `npm --prefix viewer run typecheck`(`tsc --noEmit`), `ruff check`·`ruff format --check`, `mypy src` 오류 0건, 공통 `check` 93건 통과.
