# mission-13 image18 노드: 흐름 보기 그림, 정본 스키마 1.2 `image_ref`, hwpx 그림 추출

이 문서는 mission-13의 `image18` 노드(출발 커밋 `develop` `120df55`(0.0.4), 브랜치 `mission/image18`)에서 수행한 정본 스키마 1.2(`Element.image_ref`) 추가, hwpx `BinData/*` 래스터 그림 추출, docx·pptx·odt·odp 엔진의 그림 연결, 흐름 보기(`flow.html`) `<img>` 렌더링과 패키지 그림·WebP·`flow_images` 처리, 규격·변경 기록 갱신, 그리고 기준 커밋 `120df55` 사본 서버와 나란히 띄운 실제 변환 서버 바이트 비교 결과를 정리합니다.

## 1. 배경과 범위

0.0.4(`120df55`)에서 쪽 모델이 없는 문서(hwpx, html·md·txt·csv, LibreOffice 조판 없이 내려간 오피스 문서)는 패키지에 `flow.html`을 담지만, 그림 요소(`Kind.PICTURE`) 자리에 `[그림]` 글자만 출력하고 해당 그림 바이트를 패키지에 담지 않았습니다. 또한 정본 `Element`에는 `Kind.PICTURE` 요소가 `images` 사전의 어떤 그림 바이트를 가리키는지 연결하는 필드가 없었고, `HwpxEngine`은 `BinData/*` 그림 바이트를 추출하지 않았습니다.

- **맡은 범위**: 18차 계약 2절(C2-1~C2-3), 1절 공통 원칙 및 허용 차이 확인(C0-1~C0-4), 인수 조건 A4-1~A4-3.
  - 정본 스키마 1.2와 `Element.image_ref` 선택 필드, 1.0·1.1 정본 JSON 읽기 호환 및 `needs_reprocess` 판정.
  - hwpx `BinData/*` 래스터 그림 추출과 `image_ref` 연결, docx·pptx·odt·odp 엔진의 `image_ref` 연결(hwp5·pdf·이미지·xlsx·ods 제외).
  - 흐름 보기(`flow.html`)의 `<figure data-eid="…"><img src="images/<ref>.<ext>" alt="…"></figure>`(캡션 시 `<figcaption>`) 마크업, 패키지 그림 수록(WebP 축소 규칙·중복 저장 방지 포함), `complete.json`의 `flow_images`(흐름 보기 패키지에만 수록, 쪽 전용 패키지는 생략).
  - `docs/spec/` 규격 5종(`canonical.schema.json`, `canonical.md`, `package.md`, `openapi.yaml`, `requirements.yaml`)과 요구사항 수 추적 3곳, 지휘자 승인 범위의 `CHANGELOG.md` 스키마 1.2 절 및 `tests/acceptance/test_req_mod_002_canonical_input.py`의 `RAW_INPUTS` 갱신.
- **범위 밖**: `flow.css`와 시트 탭(`style18`), 문서별 `view_signature` 접미사와 `/v1/health` 조판기 필드(`sig18`), 기본 뷰어(`viewer18`)는 다른 노드의 범위입니다. 이 노드에서는 `flow.html`의 기존 `<style>`을 그대로 유지하고 그림 마크업만 변경했습니다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C2-1·C2-2(스키마 1.2 `image_ref`, hwpx·docx·pptx·odt·odp 추출·연결, 1.0·1.1 읽기 호환, `120df55` 실패 → 현재 통과) | 통과 | `src/docengine/model/types.py`, `src/docengine/engines/{hwpx,docx,pptx,odf}/`, `tests/unit/model/test_image_ref_serialize.py`(8건), `tests/unit/engines/test_hwpx_images.py`(10건), `tests/unit/engines/test_office_image_refs.py`(3건), `tests/acceptance/test_req_srv_041_flow_images.py`(18건). `120df55`에서 39건 중 35건 실패(적합성 18/18·hwpx 10/10 실패) → 현재 브랜치에서 39건 전부 통과 |
| `c2`: 계약 C2-3·A4-1·A4-2(흐름 보기 `<img>`, 패키지 그림·WebP 규칙·중복 방지, `flow_images` 조건) | 통과 | `src/docengine/view/flow.py`, `src/docengine/package/__init__.py`, `src/docengine/server/{outputs,__init__,jobs}.py`, `tests/acceptance/test_req_srv_041_flow_images.py`(18건 통과), `data/mission18/image18/byte_compare_result.json`(`all_flow_ok: true`, 5개 형식 8건 실서버 통과) |
| `c3`: 계약 C0-2·C0-3·A4-3(실제 서버 `120df55` 대비 hwp5·pdf·이미지·오피스 바이트·헤더 일치 및 `view_signature` `pm1:vo1`) | 통과 | `data/mission18/image18/compare_120df55.py`, `data/mission18/image18/byte_compare_result.json`(`all_paged_ok: true`, 6개 형식 14건 `header_mismatches: []`, `byte_mismatches: []`, `head_unexpected: []`, `canonical_unexpected: []`, `complete_unexpected: []`, hwp5·pdf·이미지 `head_view_signature: "pm1:vo1"`) |
| `check`: 공통 확인 명령 7개 적합성 시험과 전체 시험·정적 검사 | 통과 | `data/mission18/image18/check.out`(`93 passed` in `41.17s`), `data/mission18/image18/full_pytest.txt`(`3743 passed, 22 skipped`), `ruff check`·`ruff format --check`(427개 파일)·`mypy src`(162개 파일) 오류 0건 |

## 3. 구현 요약

### 3.1 정본 스키마 1.2와 `Element.image_ref` (`9811d5a`)

- `src/docengine/model/types.py`: `SCHEMA_VERSION`을 `"1.2"`로 올리고(`RESULT_VERSION = ResultVersion(1, 1)`과 `VIEW_OUTPUT_VERSION = 1`은 유지), `Element`에 선택 필드 `image_ref: str | None = None`을 추가했습니다.
- 직렬화(`src/docengine/model/serialize.py`)는 데이터클래스 기본값과 같은 필드를 생략하므로 `image_ref=None`인 요소의 JSON 출력은 바뀌지 않으며, `1.0`·`1.1` 정본 JSON을 읽으면 모든 요소가 `image_ref=None`으로 복원됩니다. `needs_reprocess`는 `1.0`과 `1.1` 정본에 대해 스키마 `Reprocess.RECOMMENDED`를, `1.2`에 대해 `Reprocess.NONE`을 돌려줍니다.
- `docs/spec/canonical.schema.json`의 `$defs.element.properties`에 64자리 소문자 16진수 패턴(`^[0-9a-f]{64}$`)으로 `image_ref`를 추가하고 `docs/spec/canonical.md`를 함께 갱신했습니다.

### 3.2 hwpx `BinData/*` 래스터 그림 추출 (`1497098`)

- `src/docengine/engines/hwpx/document.py`와 `src/docengine/engines/hwpx/engine.py`:
  - `Contents/content.hpf`의 `<opf:manifest>` 항목을 읽어 `id → (href, media_type, external)` 사전을 만듭니다.
  - `_bindata_part`는 외부 URL(`http:`·`https:`·`file:`·`data:` 등), 선행 `/`, `\`, `..`, `BinData/` 밖의 경로를 모두 거부합니다.
  - `_PictureStore.resolve`는 `<hp:pic>` 내부의 `binaryItemIDRef`로 매니페스트 항목을 찾아 XML 48MiB 상한(`guard.expanded_bytes`)과 분리된 별도 그림 예산(`min(max_zip_expanded_bytes, 256MiB)`) 안에서 읽습니다(`07635a7`). 풀기 전에 `info.file_size`를 남은 그림 예산과 먼저 대조하고, 사전 할당한 `bytearray`에 64KiB 청크로 스트리밍하며 `guard.check_time()`과 실제 풀린 바이트를 누적합니다. 그림 예산을 넘거나 `ZIP_READ_ERRORS`(손상된 압축 스트림·CRC 오류 등)가 나면 문서 전체 변환을 실패시키지 않고 해당 그림만 생략하며, 시간 초과 `ParseError`와 XML 48MiB 상한(`LIMIT_EXCEEDED`)은 그대로 유지합니다.
  - `_MAX_PICTURE_BYTES = 256MiB` 실측 근거(`data/mission18/image18/hwpx_budget_vmpeak.json`): 압축 가능한 유효 RGB BMP 10장(업로드 `1.33MiB`, 풀린 그림 합계 `247.94MiB`)을 실제 `docengine serve` 서버에 `outputs=package,chunks`·`image_format=webp`로 요청했을 때 `HTTP 200`(`3.89s`, `flow_images_count: 10`, `webp_count: 10`, `has_chunks: true`)으로 끝나며, 엔진 작업자 프로세스의 `VmPeak`는 `835.49MiB`(`VmHWM 603.48MiB`), 서버 본체의 `VmPeak`는 `570.92MiB`(`VmHWM 413.82MiB`)로 `hwpx` 작업자 `RLIMIT_AS`(2,048MiB)의 절반 이하를 유지했습니다. 또한 10MB JPEG 6장(60MB) 합성 `hwpx`는 `120df55`에서 정상(`images 0`), 1라운드 `ebb2a8a`에서 `LIMIT_EXCEEDED(50,331,648B)`로 실패했으나, 수정(`07635a7`) 뒤 `schema 1.2`·`images 6`으로 정상 통과함을 확인했습니다(`data/mission18/image18/big_hwpx_compare.txt`, `data/mission18/image18/red_big_hwpx_on_ebb2a8a.txt`).
  - `_raster_media_type`은 바이트 매직 헤더로 PNG·JPEG·GIF·BMP·TIFF·WebP를 직접 판별합니다. 한컴 HWPX 매니페스트의 비표준 `image/jpg` 표기를 `image/jpeg`로 정규화하고, WMF·EMF 같은 비래스터나 손상된 바이트는 외부 라이브러리(Pillow) 없이도 안전하게 건너뜁니다.
  - 유효한 래스터 바이트는 SHA-256을 계산해 `ctx.emit_image(sha256, raw, media_type)`로 중복 없이 한 번만 내보내고, `Kind.PICTURE` 요소의 `image_ref`에 그 SHA-256을 기록합니다.
- 공개 HWPX 말뭉치 46건(암호화 1건 제외 45건 파싱 성공)을 모두 점검한 결과, 그림이 든 6건(`latex.hwpx` 1장, `noori.hwpx` 4장(두 경로), `sample-5017.hwpx` 2장, `sample-5017-pics.hwpx` 11요소/고유 1장, `shapepict-scaled.hwpx` 2요소/고유 1장)의 `Kind.PICTURE` 요소 24개가 모두 `images` 키와 일치하는 `image_ref`를 가졌습니다. 참고로 `corpus/manifest/parse-gold.csv`의 `hwpx` 항목 143건 가운데 로컬 말뭉치에 파일이 존재하는 40건은 위 46건에 모두 포함되며, 나머지 103건(퍼징 코퍼스 경로)은 로컬 디스크에 존재하지 않습니다.

### 3.3 docx·pptx·odt·odp 엔진의 `image_ref` 연결 (`6030b0f`)

- `src/docengine/engines/docx/blocks.py`, `src/docengine/engines/pptx/shapes.py`·`engine.py`, `src/docengine/engines/odf/blocks.py`·`engine.py`:
  - 이미 내보낸 이미지 부품을 추적하는 `_emitted_images`·`emitted_images`를 `set[str]`에서 `dict[str, str]`(부품 경로 → SHA-256)로 바꾸었습니다. 덕분에 같은 그림을 여러 문단·슬라이드에서 반복 참조해도 ZIP 부품을 다시 읽지 않으면서 모든 `Kind.PICTURE` 요소에 같은 `image_ref`를 채웁니다.
  - 외부 관계(`TargetMode="External"`, `http://`·`https://` 등)나 누락·비래스터 그림은 `None`을 돌려주어 `image_ref`를 비워 둡니다.
  - `odf/blocks.py`의 `BlockReader`에 `attach_image_ref: bool = True`를 두고 `odf/engine.py`에서 `FormatCode.ODS`일 때만 `attach_image_ref=False`를 넘겨 계약 C2-1대로 `ods`에는 `image_ref`를 넣지 않도록 제한했습니다.

### 3.4 흐름 보기 `<img>`, 패키지 그림 수록, `flow_images`, WebP (`eb38353`, `8d02682`, `34bd508`)

- `src/docengine/view/flow.py`:
  - 기존 `_STYLE` 문자열은 1바이트도 바꾸지 않았습니다.
  - `flow_html(canonical, images=None, image_href=None)`와 내부 도우미 `_flow_html_with_refs`를 추가했습니다. `images`가 주어지지 않으면(단독 렌더링 `api.render_page`·`/v1/render` 등) 기존처럼 `<p>[그림] …</p>`를 유지합니다.
  - `element.image_ref`가 소문자 64자리 16진수이고 `images`에 존재하며 해석된 경로가 `^images/[0-9a-f]{64}\.[a-z0-9]+$` 패턴을 통과할 때만 `<figure data-eid="…"><img src="images/<ref>.<ext>" alt="…"></figure>`를 출력합니다(보안 규칙 C0-4). 악성 URL이나 누락 그림은 `<p>[그림] …</p>`로 물러납니다.
  - `Kind.PICTURE`의 자식 `Kind.CAPTION`과 직후 형제 `Kind.CAPTION`을 모아 `<figcaption>` 안에 `data-eid`·`data-off` `<span>`을 유지한 채 넣습니다. `alt` 속성은 `&`, `<`, `>`, `"`를 이스케이프합니다.
- `src/docengine/package/__init__.py`:
  - `build_package`, `stream_files`, `tail_files`가 흐름 보기에서 참조된 그림을 `search.json` 앞에 `images/<ref>.<ext>`로 담습니다. 쪽 모델에서 이미 담은 그림(`ref in stored`)은 다시 담지 않습니다.
  - `complete.json`은 `flow.html`이 포함된 패키지에만 `"flow_images": [...]`(처음 참조한 차례, 중복 없음, 그림이 없으면 `[]`)를 기록하며, 쪽만 있는 패키지에는 키를 생략합니다.
- `src/docengine/server/outputs.py`·`__init__.py`·`jobs.py`:
  - 작업자 프로세스는 원본 이미지 바이트 대신 `{ref: media_type}` 표만으로 `flow.html`과 `flow_refs`를 조립합니다(`package_output_of`, `package_tail_and_meta`).
  - 주 프로세스의 `stream_pooled_package_files`는 `image_format=webp`일 때 쪽 그림과 같은 `transcode_image_to_webp`(6,000만 화소 상한·EXIF 회전·LANCZOS·RGBA/RGB·크기 증가 및 오류 시 원본 유지·`_WEBP_SEMAPHORE` 동시 상한·`check_stop`)와 공유 `prepared`·`stored` 사전을 사용해 흐름 보기 그림을 변환합니다. WebP로 확장자가 바뀌면 `flow.html` 안의 `<img src="images/<ref>.<원래확장자>"` 바이트만 새 이름으로 치환하고 `flow_images`와 `files`·`entries` 해시를 일치시킵니다.
  - `retained`·`InFlight` 공유 캐시에는 원본 `(canonical, images)`를 유지하므로 같은 문서에 `original`과 `webp` 요청이 섞여도 독립적으로 응답합니다. `/v1/convert`와 `/v1/jobs`가 같은 `package_tar_chunks`를 공유해 tar 바이트가 일치합니다.
- 규격·추적·변경 기록: `docs/spec/package.md`, `docs/spec/openapi.yaml`을 갱신(`8d02682`)하고, `docs/spec/requirements.yaml`에 `REQ-SRV-041`을 등록해 요구사항 수 3곳(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`)을 250건에서 251건(rev135 이후 11건→12건)으로 별도 커밋(`34bd508`)했습니다. 이어 지휘자 승인 범위대로 `CHANGELOG.md`의 스키마 1.1 절 바로 위에 스키마 1.2 절을 별도 커밋(`f04cb89`)했습니다.

## 4. `120df55` 대비 실제 서버 바이트 비교와 흐름 보기 실서버 검증

비교 스크립트는 `data/mission18/image18/compare_120df55.py`에 두고, 결과 원자료는 `data/mission18/image18/byte_compare_result.json`에 저장했습니다. 기준 커밋 `120df55` 사본(`data/mission18/image18/base-120df55`)과 현재 브랜치(`mission/image18`)의 실제 `docengine serve` 서버를 포트 2개(기준 임시 포트, 현재 `18190`)로 나란히 띄웠습니다.

### 4.1 1부: LibreOffice·OCR 포함 6개 형식 14건 나란히 비교(새 필드 없음)

두 서버 모두 `DOCENGINE_SOFFICE_COMMAND`(`docengine-lo:26.2.6` 컨테이너)와 `DOCENGINE_OCR_MODEL_DIR`을 같게 주고 `outputs=package`로 요청했습니다.

- `/v1/health`(`base_health` → `head_health`): `schema_version` `"1.1"` → `"1.2"`, `parse_signature` `"s1.1:dm1:ocra4319856+92f0b778"` → `"s1.2:dm1:ocra4319856+92f0b778"`, `view_signature` `"pm1:vo1"` 그대로 일치.
- 비교 결과(`byte_compare_result.json`의 `paged_comparison`, `all_paged_ok: true`): 14건 전부 `header_mismatches: []`, `byte_mismatches: []`, `head_unexpected: []`, `canonical_unexpected: []`, `complete_unexpected: []`.

| 형식 | 표본(`sample`) | 쪽(`counts.pages`) | 글 층(`counts.text`) | 그림(`counts.images`) | 추가 `image_ref`(`allowed_image_refs`) | `head_view_signature` | 허용 외 차이 | 판정(`ok`) |
|---|---|---:|---:|---:|---:|---|---|---|
| hwp5 | `latex.hwp` | 1 | 1 | 1 | 0 | `pm1:vo1` | 0건 | 통과 |
| hwp5 | `143E433F503322BD33.hwp` | 1 | 1 | 4 | 0 | `pm1:vo1` | 0건 | 통과 |
| pdf | `01030000000001.pdf` | 1 | 1 | 0 | 0 | `pm1:vo1` | 0건 | 통과 |
| pdf | `01030000000005.pdf` | 1 | 1 | 2 | 0 | `pm1:vo1` | 0건 | 통과 |
| image | `show_pdf_types_1.png` | 1 | 1 | 1 | 0 | `pm1:vo1` | 0건 | 통과 |
| image | `show_pdf_types_2.jpg` | 1 | 1 | 1 | 0 | `pm1:vo1` | 0건 | 통과 |
| docx | `poi__VariousPictures.docx` | 1 | 1 | 2 | 5 | `pm1:vo1` | 0건 | 통과 |
| docx | `govuk__02_Industrial_5G.docx` | 13 | 13 | 1 | 1 | `pm1:vo1` | 0건 | 통과 |
| pptx | `ShapePlusImage.pptx` | 1 | 1 | 1 | 1 | `pm1:vo1` | 0건 | 통과 |
| pptx | `tdf130058.pptx` | 1 | 1 | 2 | 1 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `49156.xlsx` (인쇄 영역 있음) | 2 | 2 | 0 | 0 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `56644.xlsx` (인쇄 영역 있음) | 7 | 7 | 0 | 0 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `FormatKM.xlsx` (인쇄 영역 없음) | 0 | 0 | 0 | 0 | `pm1:vo1` | 0건(`flow_images: []`) | 통과 |
| xlsx | `DataTableCities.xlsx` (인쇄 영역 없음) | 0 | 0 | 0 | 0 | `pm1:vo1` | 0건(`flow_images: []`) | 통과 |

쪽 모델이 있는 12건(`hwp5`·`pdf`·`image`·`docx`·`pptx`·인쇄 영역 있는 `xlsx`)은 모두 `complete.json`에 `flow_images` 키가 없으며, 모든 `pages/*.svg`·`text/*.json`·`images/*`·`search.json`의 바이트와 USTAR 헤더가 `120df55`와 1바이트도 다르지 않았습니다. 인쇄 영역이 없는 `xlsx` 2건도 `flow.html`과 `search.json`이 바이트까지 같았고, `complete.json`에 허용 차이인 `"flow_images": []`만 추가됐습니다.

### 4.2 2부: LibreOffice 없는 실서버 흐름 보기 검증(5개 형식 8건)

`DOCENGINE_SOFFICE_COMMAND`를 비운 현재 브랜치 서버(포트 `18190`)에서 `outputs=package,chunks`(원본)와 `outputs=package,chunks` + `image_format=webp` + `include_index=true` + `package_encoding=gzip` + `key`(AES-256) 조합을 모두 확인했습니다(`byte_compare_result.json`의 `flow_live_check`, `all_flow_ok: true`).

| 형식 | 표본(`sample`) | `flow_images` 수 | WebP 변환 수(`webp_count`) | `[그림]` 잔존(`placeholder_in_orig`) | 판정(`ok`) |
|---|---|---:|---:|---|---|
| hwpx | `noori.hwpx` | 4 | 4 | `false` | 통과 |
| hwpx | `sample-5017.hwpx` | 2 | 2 | `false` | 통과 |
| docx | `poi__VariousPictures.docx` | 5 | 1 | `false` | 통과 |
| pptx | `ShapePlusImage.pptx` | 1 | 1 | `false` | 통과 |
| odt | `tdf107392.odt` | 2 | 1 | `false` | 통과 |
| odt | `tdf128737.odt` | 1 | 1 | `false` | 통과 |
| odp | `document_with_two_images.odp` | 2 | 2 | `false` | 통과 |
| odp | `tdf68759.odp` | 1 | 0 | `false` | 통과 |

(`poi__VariousPictures.docx`의 나머지 4장은 비래스터/TIFF·WMF 등 WebP 비대상 또는 크기 기준 유지, `tdf107392.odt`의 1장은 SVG, `tdf68759.odp`의 1장은 작은 PNG라 WebP가 원본보다 커 원본 유지 규칙이 정상 적용됐습니다.)

## 5. 시험 결과와 바뀐 기존 기대값

- **기준 커밋 `120df55` 대비 RED → GREEN**:
  - 신규 시험 4개 파일(`tests/acceptance/test_req_srv_041_flow_images.py`, `tests/unit/model/test_image_ref_serialize.py`, `tests/unit/engines/test_hwpx_images.py`, `tests/unit/engines/test_office_image_refs.py`, 총 38건)을 `PYTHONPATH`로 `120df55` 사본에 대해 돌렸을 때 34건 실패(적합성 18건 전부 실패, `data/mission18/image18/red_on_120df55.txt`), 현재 브랜치에서 38건 전부 통과(`data/mission18/image18/green_on_head.txt`).
- **전체 시험(노드 끝 1회)**: `data/mission18/image18/full_pytest.txt` — `3743 passed, 22 skipped, 1 warning in 2157.54s`.
- **공통 확인 명령(`check`)**: `data/mission18/image18/check.out` — `93 passed, 1 warning in 41.17s`.
- **정적 검사**: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 427개 파일 통과, `mypy src` 162개 파일 오류 0건.
- **검토 라운드 1 보강 검증**:
  - `build_package`·`stream_files`의 쪽 전용 `flow_images` 생략 시험(`a15614c`): `_complete_file`이 `flow_images`를 항상 넣도록 덮어쓴 `m05` 변형 실행에서 `pdf`·`hwp5` 두 시험이 모두 실패로 포착했습니다(`data/mission18/image18/m05_mutation.txt`, `2 failed`).
  - `hwpx` 60MB JPEG·예산 초과 생략 시험(`07635a7`): 1라운드 `ebb2a8a`에서 `2 failed`(`data/mission18/image18/red_big_hwpx_on_ebb2a8a.txt`), `120df55`에서 `test_hwpx_images.py` `10 failed`(`data/mission18/image18/red_hwpx_on_120df55.txt`), 현재 브랜치에서 `10 passed`.
  - `stream_files`의 기본 `tail=tail_files` 공개 시그니처는 유지하면서 분기 사유 주석과 사용자 지정 `tail`의 `flow.html` 그림 추출을 정리했습니다(`5edd52d`, `686e24e`).
- **바뀐 기존 기대값 목록**:
  1. `tests/acceptance/test_req_mod_081_versions.py`: 스키마 판 `"1.1"` → `"1.2"`(C0-2).
  2. `tests/acceptance/test_req_srv_020_server.py`: `/v1/health` `schema_version` `"1.1"` → `"1.2"`(C0-2).
  3. `tests/acceptance/test_req_ver_010_signatures.py`: `parse_signature` 접두사 `"s1.1:"` → `"s1.2:"`(C0-2).
  4. `tests/acceptance/test_req_mod_002_canonical_input.py`: `RAW_INPUTS`에 `("flow_html", "images")`와 `("tail_files", "images")` 추가(지휘자 사전 승인).
  5. `tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`: `REQ-SRV-041` 추가로 요구사항 수 `250 → 251`, rev135 이후 추가 수 `11 → 12`(브리프 사전 승인, 별도 커밋 `34bd508`).

## 6. 범위 밖 영향, 알려진 한계, 확인하지 못한 것

- **알려진 한계(비브라우저 형식 `.bin` 확장자)**: `src/docengine/package/__init__.py`의 `_EXTENSIONS`에는 `image/tiff`, `image/emf`, `image/wmf`, `application/pdf`가 없어 `image_format=original`일 때 해당 바이트가 `images/<ref>.bin`으로 담기고 `flow.html`이 `<img src="images/<ref>.bin">`을 냅니다(예: hwpx TIFF, docx·pptx의 EMF·WMF, ODF 틀에 PDF가 먼저 오는 경우). `_EXTENSIONS`를 바꾸면 0.0.4 HWP5·PDF 쪽 그림 이름(C0-3 바이트 불변)에 영향이 생길 수 있고, `flow.py`에서 `image/tiff`를 건너뛰면 `image_format=webp` 경로의 TIFF→WebP 변환이 막히므로 이번 노드에서는 계약 C2-2·C2-3 문구대로 유지했습니다(`image_format=webp` 요청 시 TIFF는 `images/<ref>.webp`로 정상 변환됩니다).
- **범위 밖 문서의 스키마 판 표기**: `README.md` 87행(`스키마 1.1`)과 `docs/ops/README.md` 361행(`SCHEMA_VERSION = "1.1"`)은 이 노드의 허용 파일 범위 밖이어서 수정하지 않았습니다(`docs/ops/README.md`는 `sig18` 범위, `README.md`는 릴리스 정리 범위).
- **퍼징 HWPX 코퍼스 103건 미보유**: `corpus/manifest/parse-gold.csv`의 `hwpx` 항목 143건 가운데 로컬 디스크에 있는 40건(및 HWPX 코퍼스 전체 46건)은 확인했으나, 나머지 103건은 로컬 말뭉치에 파일이 없어 실행하지 못했습니다.
- **후속 노드 연동**: `flow.css`와 시트 탭(`style18`), 문서별 `view_signature` 접미사(`sig18`), 기본 뷰어의 흐름 보기 그림·CSS 표시(`viewer18`), 말뭉치 전체 규모 비교는 후속 노드 범위이므로 이 노드에서 확인하지 않았습니다.
