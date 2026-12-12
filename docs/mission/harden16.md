# mission-10 harden16 노드: 입력 방어 · 압축·XML 상한과 PDF 쪽 수·순환 검사

## 1. 목적과 요약

이 문서는 `develop` 출발 커밋 `1cc7838`의 문서 파서·렌더러 엔진에 입력 방어 계층을 더해 `baseline16`이 배정한 실패 6건(B-01~B-06)을 차단한 작업 기록이다. 정본 스키마(`docs/spec/canonical.schema.json`)와 오류·경고 코드 목록(`src/docengine/errors.py`)은 바꾸지 않고 기존 `CORRUPT`·`LIMIT_EXCEEDED`·`ENCRYPTED`만 사용했다.

핵심 결과는 다음과 같다.

- **ZIP 사전 상한과 경계 정합 검사(B-01·B-02·B-03)**: `src/docengine/engines/limits.py`에 `open_zip_archive`·`check_zip_archive`·`check_zip_bounds`를 두고 형식 판별(`detect.py`), ZIP 기반 엔진 5종(docx·xlsx·pptx·odf·hwpx), 쪽 보기 전처리 경로(`render/docx_tables.py`·`render/pptx_text.py`·`xlsx/korean_print.py`)가 모두 이를 거치게 했다. 멤버를 하나라도 풀기 전에 첫 로컬 헤더 0바이트·끝 디렉터리(EOCD) 파일 끝 일치, 멤버 수(`max_zip_members=20,000`), 중복 멤버 이름(`CORRUPT`), 선언 풀린 크기 합(`max_zip_expanded_bytes` 또는 `max_expanded_bytes`), 1MiB 이상 단일 멤버 압축비(`max_zip_ratio=300`)를 차례로 검사한다. hwpx는 읽지 않는 사진(`BinData/*`)을 포함한 ZIP 전체 선언 크기 합에 `max_zip_expanded_bytes=1GiB`를 두고, 엔진이 읽는 XML 부품(`Contents/header.xml`·`Contents/section*.xml`) 선언 크기 합을 `hwpx/document.py`에서 `max_expanded_bytes=48MiB`로 별도 선검사한다. 쪽 보기 경로의 모든 `archive.read`도 `LimitGuard.read_zip_member`로 전환했고 `render/pages.py`·`render/backends.py`가 엔진의 `ctx.guard`를 전처리까지 전달한다.
- **모든 XML 읽기 깊이 상한(B-04)**: `ooxml.parse_part`와 `xml_tree.py`, 그리고 `expat`을 직접 여는 `render/docx_tables.py`·`render/pptx_text.py` 모두에 요소 중첩 깊이 상한(`max_xml_depth=384`)을 걸었다. hwpx가 모르는 태그를 건너뛸 때와 docx가 버리는 하위 트리(`<w:del>` 등)를 지날 때도 깊이를 센다.
- **PDF 쪽 수 선검사와 쪽 트리 순환 검사(B-05·B-06)**: `engines/pdf/engine.py`에서 PDF를 연 직후 첫 쪽을 내보내기 전에 `LimitGuard.check_pages(len(document))`와 `engines/pdf/page_tree.py`의 `/Kids` 순환 검사를 실행한다. 12만 쪽 PDF는 0.25초 만에 HTTP 422 `LIMIT_EXCEEDED`(기존 HTTP 200 스트림 중 7.89초 실패)로, 순환 `/Kids` PDF는 0.25초 만에 HTTP 422 `CORRUPT`(기존 HTTP 200 통과)로 끝난다.
- **악성 입력 54건(`hostile`) 재측정**: B-01~B-06에 해당하는 실패 10건이 모두 HTTP 422와 정해진 오류 코드로 바뀌었고, 나머지 44건 중 `zipbomb_hwpx`도 겹침 폭탄 중복 이름 선차단으로 0.001초 `422 CORRUPT`가 되었으며 그 외 43건은 baseline16과 같은 상태·오류 코드를 유지했다. 서버 사망 0회, 카나리 54/54 성공, 30초 뒤 잔류 자손·좀비·Docker LibreOffice(이하 LO) 증분 모두 0이다.
- **기본 동작 불변 확인(표본 80건)**: 출발 커밋 `1cc7838`과 구현 커밋 `77a187b`의 `git archive` 사본으로 공개 말뭉치 80건(hwp 15·hwpx 15·docx 10·pptx 5·xlsx 10·odt/ods/odp 5·pdf 20)을 변환한 결과, markdown은 80/80 바이트 완전 일치, 정본 JSON은 ZIP 기반 45건 전체 바이트 완전 일치(hwp 15·pdf 19건은 실행마다 달라지는 `engine_log.timings` 제외 시 80/80 완전 일치, 차이 0건)를 확인했다.

원자료는 저장소 밖(`data/bench/harden16/`)에 두었다.

## 2. 말뭉치 실측과 상한값 근거

측정 스크립트 `data/bench/harden16/measure_corpus.py`로 핵심 공개 말뭉치 134건(`corpus/manifest/o-office.csv`의 ZIP 기반 88건 + `REA_HWP_CORPUS` 아래 `.hwpx` 46건)과 확장 공개 말뭉치 491건(`data/odf-sample`, `data/odf-judge`, `data/docx-judge`, `data/pptx-judge`, `data/xlsx-judge`의 유효 ZIP) 합계 625건을 2026-12-12에 측정했다(원자료: `data/bench/harden16/corpus_zip_xml_stats.json`).

| 상한 항목 | 핵심 134건 최댓값(파일·부품) | 확장 포함 625건 최댓값(파일·부품) | 정한 상한값 | 배수(핵심 / 확장) | 근거와 비고 |
|---|---:|---:|---:|---:|---|
| `max_zip_members` | 1,714 (`lo-core__fdo76316.docx`) | 1,714 (동일) | **20,000** | 11.7배 / 11.7배 | 최댓값의 약 10배 기준 적용. 20만 멤버 DOCX(B-01)를 0.58초에 차단 |
| `max_zip_ratio` (1MiB 이상) | 37.615 (`poi__bug65649.docx`, `word/document.xml`, 12,583,832/334,547B) | 41.392 (`test_emf_docx.docx`, `word/media/image2.emf`, 3,064,092/74,027B) | **300.0** | 8.0배 / 7.2배 | 지휘자 결정 반영: 기존 hwpx 두 상한 채움 인수 시험(`test_d16_input_filling_both_limits_is_read_within_th61_memory`) 입력 압축비 실측값이 276.23(`50,326,750/182,192B`, `data/bench/harden16/hwpx_limit_fixture_ratio.json`)이고, 실제 풀린 바이트는 `read_zip_member`가 따로 세므로 300배로 상한 안 증폭(128MiB 단일 멤버 폭탄 약 1,027배)을 막고 정상 공문서 반복 XML 오탐을 피함 |
| `max_xml_depth` | 57 (`govuk__Annex_Examples_-_Resolving_validation_errors_v1_2025-26.docx`, `word/webSettings.xml`) | 57 (동일) | **384** | 6.7배 / 6.7배 | 기존 hwpx 깊이 40 중첩 표 시험(XML 깊이 244)을 수용하면서 기존 odf·pptx 깊이 400 중첩 상한 시험과 파이썬 재귀 한도(1,000) 아래에서 막기 위해 384로 결정(지휘자 동의) |
| `max_zip_expanded_bytes` (`_HWPX`) | 825,216B (`noori.hwpx`, `REA_HWP_CORPUS` `.hwpx` 46건) | 825,216B (동일, XML 최대 592,067B `table-bug.hwpx`) | **1GiB** (`_HWPX` 외 `None`→`max_expanded_bytes`) | 검증 안 됨(`_DEFAULT` 동일) | `_HWPX.max_expanded_bytes`(48MiB)는 XML 부품만 잰 값이라 사진 포함 52MiB 정상 hwpx를 막지 않도록 ZIP 전체 선언 크기 합을 1GiB로 분리하고, XML 부품 선언 합은 `hwpx/document.py`에서 48MiB로 별도 선검사(`data/bench/harden16/hwpx_zip_totals.json`) |

정상 문서 오탐 확인:
- 핵심 공개 말뭉치 ZIP 134건 전체에서 중복 멤버 이름 0건, 경계 정합 위반 0건, `detect()` 134/134 통과.
- 확장 491건에서 중복 이름 1건(`duplicate-filename.xlsx`)과 경계 위반 1건(`clusterfuzz-testcase-minimized-POIFuzzer-5040805309710336.xlsx`)은 모두 Apache POI 자체의 퍼징·결함 시험 파일이다.
- `corpus/manifest/p-pdf.csv` 200건 전체에서 `check_page_tree_cycles()` 200/200 통과(순환 오탐 0건, 전체 소요 0.36초).

## 3. 항목별 원인·수정·시험 결과 (B-01~B-06)

모든 재현 시험은 구현 전 커밋 `0f82951`에서 먼저 작성해 `tests/unit/engines/test_hostile_hardening.py`에 커밋하고, 단언 실패(RED: `34 failed, 2 passed`, import·준비 오류 0건, 3.57초, 원자료 `data/bench/harden16/red_pytest_commit.txt`)를 확인했다.

### B-01 — ZIP 멤버 수 상한

- **원인**: `src/docengine/engines/detect.py:214`와 각 ZIP 기반 엔진·render 경로가 `zipfile.ZipFile`을 열 때 멤버 수를 제한하지 않아 20만 멤버 DOCX(`zipbomb_many_members_docx`, 18.4MB)가 그대로 LO 컨테이너까지 넘어가 102.94초를 점유했다.
- **고친 방법**:
  1. 구조 변경 커밋 `c5712d5`에서 ZIP 열기 9곳(`detect.py`, `docx/engine.py`, `pptx/engine.py`, `xlsx/engine.py`, `xlsx/korean_print.py`, `odf/engine.py`, `hwpx/document.py`, `render/docx_tables.py`, `render/pptx_text.py`)을 `limits.open_zip_archive` 한 곳으로 모았다.
  2. 동작 변경 커밋 `8ea6f10`에서 `limits.check_zip_archive`가 `len(infolist) > limits.max_zip_members`일 때 즉시 `ParseError(ErrorCode.LIMIT_EXCEEDED)`를 올리게 했다.
- **시험 이름**: `test_b01_detect_and_engines_reject_zip_with_too_many_members[docx|xlsx|pptx|odt|hwpx]`, `test_b01_b02_check_zip_archive_respects_custom_small_limits`.
- **고치기 전 실패 출력(`0f82951`)**: 5개 형식 모두 `Failed: DID NOT RAISE ParseError`.
- **고친 뒤 결과**: 단위 시험 모두 통과. `hostile` 서버에서 `zipbomb_many_members_docx`가 `200 OK`(102.943s, 269.1MiB) → `422 LIMIT_EXCEEDED`(0.584s, 0.0MiB)로 개선됐다.

### B-02 — ZIP 중복 이름·선언 풀린 크기 합·압축비와 render 경로 상한

- **원인**: `detect.py`와 ZIP 기반 엔진이 중복 멤버 이름·선언 풀린 크기 합·단일 멤버 압축비를 사전에 검사하지 않았고, `render/docx_tables.py:61,73,135`와 `render/pptx_text.py:120,281`, `xlsx/korean_print.py:116,214`가 `archive.read`를 상한 없이 호출했다. 겹침 폭탄(같은 이름의 128MiB 멤버 20회 반복)이 docx에서 10.41초·543.8MiB, xlsx에서 5.34초·1,226.4MiB(응답 512MiB 증폭)를 쓰며 `200 OK`로 통과했다.
- **고친 방법**: `limits.check_zip_archive`에서 (1) 멤버 수 → (2) 중복 멤버 이름(`CORRUPT`) → (3) 선언 풀린 크기 합(`LIMIT_EXCEEDED`) → (4) 1MiB 이상 단일 멤버 압축비(`LIMIT_EXCEEDED`) 순서로 사전 검사한다. 기존 `LimitGuard.read_zip_member`의 실제 풀린 바이트 세기는 유지하고, `render/docx_tables.py`·`render/pptx_text.py`·`xlsx/korean_print.py`의 모든 `archive.read`를 `LimitGuard.read_zip_member`로 바꿨다. `render/pptx_text.py`가 `ParseError(LIMIT_EXCEEDED)`를 삼키지 않고 올리게 고쳤다.
- **시험 이름**:
  - 중복 이름: `test_b02_detect_and_engines_reject_duplicate_zip_member_names[docx|xlsx|pptx|odt|hwpx]`
  - 선언 크기 합 선차단: `test_b02_engines_reject_declared_expanded_size_sum_over_limit_before_reading[docx|xlsx|pptx|odt|hwpx]`
  - 중복 없는 단일 고압축 멤버(128MiB xlsx 포함): `test_b02_single_member_high_ratio_bomb_without_duplicates_rejected[docx|xlsx|pptx|odt|hwpx]`, `test_b02_single_128mib_member_without_duplicates_rejected_in_xlsx`
  - render 경로 사전 검사 및 실제 바이트 상한: `test_b02_render_paths_reject_duplicate_and_high_ratio_zips`, `test_b02_render_paths_count_actual_expanded_bytes_through_limit_guard`
- **고치기 전 실패 출력(`0f82951`)**: 17건 모두 `Failed: DID NOT RAISE ParseError`(render 시험에서는 `docx_tables.py:61: UserWarning: Overlapped entries` 경고 후 그대로 통과).
- **고친 뒤 결과**: 단위 시험 모두 통과. `hostile` 서버에서 `zipbomb_docx`·`zipbomb_xlsx`·`zipbomb_pptx`·`zipbomb_odt`·`zipbomb_hwpx` 5건 모두 `0.001s`, 자손 RSS `0.0MiB`, `422 CORRUPT`로 차단됐다.

### B-03 — 잘린 ZIP의 내장 ZIP 오판

- **원인**: 앞 10%·50%만 남긴 DOCX(`trunc10_docx`·`trunc50_docx`)에서 바깥 ZIP의 EOCD가 잘려 나가자 파이썬 `zipfile`이 앞부분에 비압축(`ZIP_STORED`)으로 들어 있던 내장 차트 `.xlsx`의 EOCD를 찾아내 `detect.py`가 형식을 `XLSX`로 오판했다(실측: `min_header_offset=4794`·`14398`, 파일 끝 서명 불일치).
- **고친 방법**: `limits.check_zip_bounds`에서 (1) EOCD(`PK\x05\x06`)가 `len(data) - 22 - len(archive.comment)` 위치에 있고 주석 길이가 맞는지, (2) ZIP64 locator(`PK\x06\x07`) 유무를 반영해 중앙 디렉터리 끝이 EOCD(또는 ZIP64 EOCD) 시작과 맞는지, (3) 첫 로컬 헤더 위치가 파일 시작(0바이트)인지 검사해 어긋나면 `CORRUPT`를 올린다. `open_zip_archive`가 이를 항상 부르므로 `detect.py` 단계에서 오판을 막는다.
- **시험 이름**: `test_b03_detect_rejects_truncated_docx_with_embedded_xlsx_as_corrupt`, `test_b03_detect_rejects_zip_with_trailing_or_leading_garbage`.
- **고치기 전 실패 출력(`0f82951`)**: 두 시험 모두 `Failed: DID NOT RAISE ParseError`(내장 XLSX를 정상 `XLSX`로 판별).
- **고친 뒤 결과**: 단위 시험 통과. `hostile` 서버에서 `trunc10_docx`·`trunc50_docx` 모두 `200 OK`(0.255s) → `422 CORRUPT`(0.001s, 0.0MiB)로 개선됐다.

### B-04 — XML 깊이 상한

- **원인**: `xml_tree.py`에만 `MAX_XML_DEPTH = 256`이 있었고, `ooxml.parse_part`·`docx/tree.py`·`hwpx/document.py`·`render/docx_tables.py`·`render/pptx_text.py`에는 요소 중첩 깊이 상한이 없었다. 특히 hwpx는 알 수 없는 태그를 건너뛰며 20만 단계 중첩 XML(`xml_deep_nested_hwpx`)을 `200 OK`로 통과시켰다.
- **고친 방법**: 커밋 `77a187b`·`1cada53`에서 `ooxml.parse_part`의 `StartElementHandler`·`EndElementHandler` 래퍼에서 요소 깊이를 세어 `guard.limits.max_xml_depth`(384)를 넘으면 즉시 `LIMIT_EXCEEDED`를 올리게 했다. `parse_part`는 hwpx·docx(`docx/tree.py`)·xlsx·odf·pptx(`xml_tree.py`) 모두가 거치므로 모르는 태그와 docx 버림 하위 트리(`<w:del>` 등)까지 빠짐없이 막는다. `xml_tree.py`도 `guard.limits.max_xml_depth`를 따르게 맞췄고, `expat`을 직접 쓰는 `render/docx_tables.py`(`_table_styles`·`_rewrite_part`)와 `render/pptx_text.py`(`_set_insets`)에도 같은 깊이 검사를 걸었다.
- **시험 이름**: `test_b04_hwpx_rejects_deep_nested_unknown_xml_tags`, `test_b04_docx_rejects_deep_nested_xml[body|dropped-subtree]`, `test_b04_ooxml_sax_xlsx_rejects_deep_nested_xml`, `test_b04_xml_tree_pptx_and_odt_reject_deep_nested_xml`, `test_b04_render_docx_tables_rejects_deep_nested_xml`, `test_b04_xml_depth_boundary_passes_at_limit_and_fails_above_limit`.
- **고치기 전 실패 출력(`0f82951`)**: hwpx·docx(body/dropped-subtree)·xlsx(SAX)·docx_tables 5건 모두 `Failed: DID NOT RAISE ParseError`.
- **고친 뒤 결과**: 7건 모두 통과(경계값 깊이 8 통과·9 차단 포함). `hostile` 서버에서 `xml_deep_nested_hwpx`가 `200 OK`(0.457s, 57.0MiB) → `422 LIMIT_EXCEEDED`(0.001s, 0.0MiB)로 개선됐다(20만 단계 입력은 1.4MB/2.5KB 압축비 ~600배로 `detect()`에서 먼저 막히고, 1MiB 미만인 깊이 1,000 입력은 단위 시험이 XML 깊이 검사를 직접 검증한다).

### B-05 — PDF 쪽 수 선검사

- **원인**: `engines/pdf/engine.py:247-278`이 `len(document)`를 상한과 비교하지 않고 쪽 순회를 시작해, `ctx.emit_page`가 100,000쪽까지 스트리밍한 뒤 100,001쪽에서야 `LIMIT_EXCEEDED`를 올렸다. 그 결과 호출자는 HTTP 422가 아니라 HTTP 200 스트림 끝의 `error.json`을 7.89초 뒤에 받았다.
- **고친 방법**: `LimitGuard.check_pages(count)`를 추가하고, `engines/pdf/engine.py`에서 `page_count = len(document)` 직후(쪽 순회와 첫 `emit_page` 호출 전)에 `guard.check_pages(page_count)`를 호출하게 했다.
- **시험 이름**: `test_b05_pdf_many_pages_rejected_before_emitting_any_page`, `test_b05_pdf_120k_pages_rejected_within_one_second_without_emitting`.
- **고치기 전 실패 출력(`0f82951`)**: 직접 `convert_pdf`는 `Failed: DID NOT RAISE ParseError`, 12만 쪽 `PdfEngine.parse`는 `AssertionError: assert [1, 2, 3, 4, 5, 6, ...] == []`(100,000쪽 내보낸 뒤 실패).
- **고친 뒤 결과**: 두 시험 모두 통과(12만 쪽 PDF가 0쪽 방출, 0.01초 안팎에 `LIMIT_EXCEEDED`). `hostile` 서버에서 `pdf_many_pages`가 `200 LIMIT_EXCEEDED`(7.893s, 118.1MiB) → `422 LIMIT_EXCEEDED`(0.247s, 51.8MiB)로 개선됐다.

### B-06 — PDF 쪽 트리 순환 검사

- **원인**: PDFium의 공개 C API는 쪽 트리(`/Kids`) 간접 객체 그래프를 노출하지 않으며, `build_cyclic_pdf()`(`/Type /Pages /Count 1 /Kids [3 0 R 2 0 R]`)에 대해 `len(document)`를 `1`로 보고하고 0번 쪽(`3 0 R`)을 정상 반환해 순환 참조가 `200 OK`로 통과했다.
- **판정 방법과 고친 내용**: `src/docengine/engines/pdf/page_tree.py`에 `check_page_tree_cycles`를 구현해 `engines/pdf/engine.py`에서 `check_pages` 직후 호출한다.
  1. 바이너리 `stream ... endstream` 본문을 건너뛰며 간접 객체(`N G obj`)와 마지막 trailer/xref의 `/Root` 참조를 수집하고, 비암호화 FlateDecode `/Type /ObjStm` 압축 객체 스트림도 상한 안에서 풀어 포함한다.
  2. `/Catalog`의 `/Pages` 루트에서 시작해 반복 깊이 우선 탐색(DFS)으로 `/Kids`(인라인 배열과 간접 참조 배열 모두 지원)를 따라간다. 명시적 잎 쪽(`/Type /Page`) 안의 주석·양식 `/Kids`는 따라가지 않는다.
  3. 현재 조상 경로(`visiting`)에 이미 있는 노드로 되돌아가는 간선(자기 순환·다중 노드 순환·간접 `/Kids` 참조 순환)이 나오면 `ParseError(ErrorCode.CORRUPT)`를 올린다. 형제 간 잎 쪽 재사용(비순환 DAG, `visited`)과 쪽 트리 밖 객체 순환(`4 0 obj 5 0 R` ↔ `5 0 obj 4 0 R`)은 PDFium이 정상 처리하면 허용한다.
- **시험 이름**: `test_b06_pdf_cyclic_page_tree_rejected_as_corrupt[self-loop|two-node-cycle|indirect-kids-cycle]`, `test_b06_pdf_non_page_tree_cycle_parses_normal_page`.
- **고치기 전 실패 출력(`0f82951`)**: 순환 3종 모두 `Failed: DID NOT RAISE ParseError`.
- **고친 뒤 결과**: 4건 모두 통과. `hostile` 서버에서 `pdf_cyclic_refs`가 `200 OK`(0.248s) → `422 CORRUPT`(0.248s, 51.8MiB)로 개선됐다.

## 4. 기존 시험 픽스처·단언 조정(지휘자 승인)

1. **메모리 상한 픽스처 2종(`tests/acceptance/memory_bombs.py`, 지휘자 승인)**: 공통 확인 명령(`tests/acceptance/test_req_eng_004_memory_limit.py`) 실행 시 두 시험이 새 압축비 상한(300배)에 먼저 걸려 실패했다.
   - `test_docx_whose_xml_parser_runs_out_of_memory_ends_with_limit_exceeded`: `memory_bombs.docx_long_element_name(64)`가 64MiB XML을 `ZIP_DEFLATED`(압축비 1,026.9배)로 만들어 expat OOM(`RLIMIT_AS` 256MiB) 도달 전에 `detect()`가 압축비 상한으로 차단했다.
   - `test_cli_bomb_ends_with_limit_exceeded_within_the_memory_limit[hwpx_long_section_number]`: CLI 자체는 종료 코드 3과 `LIMIT_EXCEEDED`로 통과했으나, 시험 도우미 `bomb_format(path)`가 형식을 얻으려 호출한 `detect()`에서 `hwpx_long_section_number`(압축비 665.9배)가 차단됐다.
   - 별도 커밋(`41e8c14`)으로 `tests/acceptance/memory_bombs.py`의 위 두 픽스처 XML 항목만 `ZIP_STORED`로 바꾸고 `test_req_eng_004_memory_limit.py`의 단언은 그대로 두었다. 원래의 고압축 `ZIP_DEFLATED` 입력(docx·hwpx 압축비 ~1,000배)이 압축비 상한으로 `LIMIT_EXCEEDED`가 됨은 `tests/unit/engines/test_hostile_hardening.py`의 `test_b02_single_member_high_ratio_bomb_without_duplicates_rejected[docx]`·`[hwpx]`와 `test_b02_single_128mib_member_without_duplicates_rejected_in_xlsx`가 별도로 검증한다.

2. **악성 입력 생성기 단위 시험(`tests/unit/stress/test_hostile.py`, 지휘자 승인)**:
   - `baseline16`에서 작성된 `test_overlapping_zip_bomb_is_under_1mib_and_declares_multi_gib`가 20회 중복 이름·2.5GiB 겹침 ZIP 폭탄에 대해 `detect(payload, "bomb.docx").format is FormatCode.DOCX`를 단언했다. B-02 도입 뒤 `detect()`가 중복 이름을 `CORRUPT`로 선차단하므로 별도 커밋에서 이 시험이 생성된 ZIP 자체의 성질(같은 이름 20개, 선언 풀린 크기 2GiB 이상, `[Content_Types].xml`의 docx 표시)만 확인하게 조정했다. `detect()`의 `CORRUPT` 차단은 `test_b02_detect_and_engines_reject_duplicate_zip_member_names`가 검증한다.

## 5. 깨진·악성 입력 54건 비교 (`hostile`)

실행 명령(`git archive 77a187b` 사본, 포트 `18161`, 시드 `16`, 원자료 `data/bench/harden16/hostile-77a187b/{summary.json,summary.md}`):

```bash
TMPDIR=data/tmp REA_HWP_CORPUS=<hwp-corpus 경로> \
PYTHONPATH=data/bench/harden16/src-77a187b/src \
uv run --python 3.12 python tools/stress/run.py hostile \
  --port 18161 --seed 16 --out data/bench/harden16/hostile-77a187b
```

- 총 악성 입력: 54건, 서버 생존: 54/54(사망 0회), 직후 정상 카나리: 54/54 성공, XXE 노출: 0건.
- 30초 안정화 뒤 잔류(`summary.json`의 `after_settle`): `descendant_count=0`, `zombie_count=0`, `soffice_proc_count=0`, `docker_lo_delta=0`.

| 입력 이름 | 분류 | baseline16 상태/코드 | baseline16 시간(s)/RSS(MiB) | harden16 상태/코드 | harden16 시간(s)/RSS(MiB) | 직후 정상 변환 | 비고 |
|---|---|---|---|---|---|---|---|
| `trunc10_hwp` | truncated | 422 `CORRUPT` | 0.011s / 0.0 | 422 `CORRUPT` | 0.037s / 0.0 | OK(hwp,0.31s) | 동일 |
| `trunc50_hwp` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(hwpx,0.25s) | 동일 |
| `trunc10_hwpx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(pdf,0.28s) | 동일 |
| `trunc50_hwpx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(docx,1.37s) | 동일 |
| `trunc10_docx` | truncated | 200 `OK` | 0.255s / 51.9 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(hwp,0.31s) | B-03 해결 |
| `trunc50_docx` | truncated | 200 `OK` | 0.255s / 52.0 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(hwpx,0.25s) | B-03 해결 |
| `trunc10_xlsx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(pdf,0.29s) | 동일 |
| `trunc50_xlsx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(docx,1.34s) | 동일 |
| `trunc10_pptx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(hwp,0.33s) | 동일 |
| `trunc50_pptx` | truncated | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(hwpx,0.26s) | 동일 |
| `trunc10_pdf` | truncated | 422 `CORRUPT` | 0.239s / 51.7 | 422 `CORRUPT` | 0.267s / 51.7 | OK(pdf,0.30s) | 동일 |
| `trunc50_pdf` | truncated | 422 `CORRUPT` | 0.240s / 51.8 | 422 `CORRUPT` | 0.265s / 51.8 | OK(docx,1.45s) | 동일 |
| `trunc10_image` | truncated | 422 `CORRUPT` | 0.401s / 60.3 | 422 `CORRUPT` | 0.529s / 137.4 | OK(hwp,0.42s) | 동일 |
| `trunc50_image` | truncated | 422 `CORRUPT` | 0.402s / 60.6 | 422 `CORRUPT` | 0.497s / 136.7 | OK(hwpx,0.31s) | 동일 |
| `empty_hwp` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.002s / 0.0 | OK(pdf,0.39s) | 동일 |
| `empty_hwpx` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(docx,1.49s) | 동일 |
| `empty_docx` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(hwp,0.45s) | 동일 |
| `empty_xlsx` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(hwpx,0.30s) | 동일 |
| `empty_pptx` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(pdf,0.33s) | 동일 |
| `empty_pdf` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(docx,1.55s) | 동일 |
| `empty_png` | empty | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(hwp,0.36s) | 동일 |
| `mismatch_pdf_as_docx` | mismatch | 200 `OK` | 0.281s / 53.8 | 200 `OK` | 0.413s / 42.4 | OK(hwpx,0.29s) | 동일 |
| `mismatch_img_as_pdf` | mismatch | 200 `OK` | 1.952s / 577.4 | 200 `OK` | 2.101s / 565.3 | OK(pdf,0.32s) | 동일 |
| `mismatch_hwp_as_xlsx` | mismatch | 200 `OK` | 0.311s / 62.6 | 200 `OK` | 0.347s / 56.0 | OK(docx,1.38s) | 동일 |
| `mismatch_docx_as_hwp` | mismatch | 200 `OK` | 1.354s / 84.5 | 200 `OK` | 1.397s / 84.8 | OK(hwp,0.41s) | 동일 |
| `mismatch_text_as_pdf` | mismatch | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(hwpx,0.27s) | 동일 |
| `mismatch_random_as_hwp` | mismatch | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | 415 `UNSUPPORTED_FORMAT` | 0.001s / 0.0 | OK(pdf,0.30s) | 동일 |
| `zipbomb_docx` | zip_bomb | 200 `OK` | 10.411s / 543.8 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(docx,1.36s) | B-02 해결(중복 이름) |
| `zipbomb_xlsx` | zip_bomb | 200 `OK` | 5.336s / 1,226.4 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(hwp,0.31s) | B-02 해결(중복 이름) |
| `zipbomb_pptx` | zip_bomb | 200 `OK` | 1.766s / 242.5 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(hwpx,0.26s) | B-02 해결(중복 이름) |
| `zipbomb_hwpx` | zip_bomb | 422 `LIMIT_EXCEEDED` | 0.399s / 57.8 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(pdf,0.28s) | B-02 중복 이름 선차단 |
| `zipbomb_odt` | zip_bomb | 200 `OK` | 1.793s / 275.0 | **422 `CORRUPT`** | 0.001s / 0.0 | OK(docx,1.34s) | B-02 해결(중복 이름) |
| `zipbomb_nested_docx` | zip_bomb_nested | 200 `OK` | 1.118s / 83.3 | 200 `OK` | 1.107s / 83.5 | OK(hwp,0.31s) | 동일 |
| `zipbomb_nested_hwpx` | zip_bomb_nested | 200 `OK` | 0.238s / 51.6 | 200 `OK` | 0.257s / 51.7 | OK(hwpx,0.25s) | 동일 |
| `zipbomb_many_members_docx` | zip_bomb_many_members | 200 `OK` | 102.943s / 269.1 | **422 `LIMIT_EXCEEDED`** | 0.584s / 0.0 | OK(pdf,0.28s) | B-01 해결 |
| `xml_billion_laughs_docx` | xml_entity | 422 `CORRUPT` | 0.241s / 51.6 | 422 `CORRUPT` | 0.248s / 51.7 | OK(docx,1.34s) | 동일 |
| `xml_billion_laughs_hwpx` | xml_entity | 422 `CORRUPT` | 0.241s / 51.6 | 422 `CORRUPT` | 0.255s / 51.7 | OK(hwp,0.32s) | 동일 |
| `xml_xxe_docx` | xml_xxe | 422 `CORRUPT` | 0.240s / 51.7 | 422 `CORRUPT` | 0.253s / 51.7 | OK(hwpx,0.25s) | 동일 |
| `xml_xxe_hwpx` | xml_xxe | 422 `CORRUPT` | 0.241s / 51.6 | 422 `CORRUPT` | 0.251s / 51.6 | OK(pdf,0.28s) | 동일 |
| `xml_deep_nested_docx` | xml_deep | 422 `LIMIT_EXCEEDED` | 0.548s / 108.4 | 422 `LIMIT_EXCEEDED` | 0.001s / 0.0 | OK(docx,1.35s) | B-04 조기 차단 |
| `xml_deep_nested_hwpx` | xml_deep | 200 `OK` | 0.457s / 57.0 | **422 `LIMIT_EXCEEDED`** | 0.001s / 0.0 | OK(hwp,0.32s) | B-04 해결 |
| `xlsx_sparse_huge_dim` | xlsx_huge | 422 `LIMIT_EXCEEDED` | 0.236s / 51.6 | 422 `LIMIT_EXCEEDED` | 0.249s / 51.7 | OK(hwpx,0.25s) | 동일 |
| `xlsx_millions_cells` | xlsx_huge | 422 `LIMIT_EXCEEDED` | 3.587s / 254.6 | 422 `LIMIT_EXCEEDED` | 3.616s / 253.8 | OK(pdf,0.28s) | 동일 |
| `image_huge_png` | image_bomb | 422 `LIMIT_EXCEEDED` | 0.407s / 60.1 | 422 `LIMIT_EXCEEDED` | 0.404s / 59.2 | OK(docx,1.41s) | 동일 |
| `image_corrupt_png` | image_corrupt | 422 `CORRUPT` | 0.398s / 60.3 | 422 `CORRUPT` | 0.403s / 59.7 | OK(hwp,0.31s) | 동일 |
| `image_corrupt_jpeg` | image_corrupt | 422 `CORRUPT` | 0.401s / 60.4 | 422 `CORRUPT` | 0.411s / 58.6 | OK(hwpx,0.25s) | 동일 |
| `pdf_many_pages` | pdf_hostile | 200 `LIMIT_EXCEEDED` | 7.893s / 118.1 | **422 `LIMIT_EXCEEDED`** | 0.247s / 51.8 | OK(pdf,0.28s) | B-05 해결(200→422) |
| `pdf_cyclic_refs` | pdf_hostile | 200 `OK` | 0.248s / 52.0 | **422 `CORRUPT`** | 0.248s / 51.8 | OK(docx,1.30s) | B-06 해결 |
| `pdf_corrupt_xref` | pdf_hostile | 422 `CORRUPT` | 0.237s / 51.6 | 422 `CORRUPT` | 0.249s / 51.8 | OK(hwp,0.31s) | 동일 |
| `encrypted_docx` | encrypted | 422 `ENCRYPTED` | 0.001s / 0.0 | 422 `ENCRYPTED` | 0.001s / 0.0 | OK(hwpx,0.24s) | 동일 |
| `encrypted_hwp_corpus` | encrypted | 422 `ENCRYPTED` | 0.001s / 0.0 | 422 `ENCRYPTED` | 0.001s / 0.0 | OK(pdf,0.28s) | 동일 |
| `encrypted_hwpx_corpus` | encrypted | 422 `ENCRYPTED` | 0.001s / 0.0 | 422 `ENCRYPTED` | 0.001s / 0.0 | OK(docx,1.37s) | 동일 |
| `hwp_ole_header_random` | hwp_corrupt | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(hwp,0.31s) | 동일 |
| `hwp_ole_magic_random` | hwp_corrupt | 422 `CORRUPT` | 0.001s / 0.0 | 422 `CORRUPT` | 0.001s / 0.0 | OK(hwpx,0.25s) | 동일 |

## 6. 기본 동작 불변 확인 (공개 말뭉치 표본 80건)

출발 커밋 `1cc7838`과 끝 커밋 `77a187b`의 `git archive` 사본(`data/bench/harden16/src-1cc7838`, `data/bench/harden16/src-77a187b`)을 `PYTHONPATH`로 분리해 `docengine parse`와 `docengine md` 출력을 비교했다(원자료: `data/bench/harden16/invariance-1cc7838-vs-77a187b/summary.json`, 총 소요 196.13초).

- **선택 규칙**: `random.Random(16)` 고정 시드(지휘자 승인). 각 목록을 경로 오름차순으로 정렬한 뒤 암호 문서를 제외하고 표본 추출했다.
  - `hwp` 15건: `corpus/manifest/h1.csv`
  - `hwpx` 15건: `REA_HWP_CORPUS` 아래 `*.hwpx` (46건)
  - `docx` 10건·`pptx` 5건: `corpus/manifest/o-office.csv`
  - `xlsx` 10건: `corpus/manifest/o-office.csv` 전체 6건 + `corpus/manifest/parse-gold.csv` 공개 xlsx 중 중복 제외 4건
  - `odt` 2건·`ods` 2건·`odp` 1건(합계 5건): `data/odf-sample/`
  - `pdf` 20건: `corpus/manifest/p-pdf.csv`

| 형식 | 출처 | 파일 수 | 정본 JSON 바이트 완전 일치 | 정본 JSON 일치(`engine_log.timings` 제외) | markdown 바이트 완전 일치 | 차이 건수 |
|---|---|---:|---:|---:|---:|---:|
| hwp | `h1.csv` | 15 | 0 | 15 | 15 | 0 |
| hwpx | `REA_HWP_CORPUS` | 15 | 15 | 15 | 15 | 0 |
| docx | `o-office.csv` | 10 | 10 | 10 | 10 | 0 |
| pptx | `o-office.csv` | 5 | 5 | 5 | 5 | 0 |
| xlsx | `o-office.csv` + `parse-gold.csv` | 10 | 10 | 10 | 10 | 0 |
| odt / ods / odp | `data/odf-sample` | 5 | 5 | 5 | 5 | 0 |
| pdf | `p-pdf.csv` | 20 | 1 | 20 | 20 | 0 |
| **합계** | | **80** | **46** | **80** | **80** | **0** |

`hwp` 15건과 `pdf` 19건에서 정본 JSON 원시 바이트가 다른 이유는 두 엔진이 `engine_log.timings`에 실행 시점의 밀리초 경과 시간을 기록하기 때문이며, `timings`를 비우고 비교한 정본 JSON은 80/80 모두 완전 일치했다. ZIP 기반 45건과 markdown 80건 전체는 원시 바이트까지 100% 일치했다.

<details>
<summary>표본 80건 전체 목록 (seed=16)</summary>

- **hwp (15건)**: `oss/hwp-rs/crates__hwp__tests__integration__project__files__color_fill.hwp`, `oss/hwp-rs/crates__hwp__tests__integration__project__files__hello_world.hwp`, `oss/rhwp/hwp-img-001.hwp`, `oss/rhwp/hwp3-sample14-hwp5.hwp`, `oss/rhwp/hwpctl_Action_Table__v1.1.hwp`, `oss/rhwp/img-start-001.hwp`, `oss/rhwp/issue5447__묶은세로막대형-계열명변경.hwp`, `oss/rhwp/issue5652__가로막대형_하나만있을떄_단일시리즈제목-점추가.hwp`, `oss/rhwp/issue5652__묶은세로막대형-라벨변경.hwp`, `oss/rhwp/pic-crop-01.hwp`, `oss/rhwp/re-eng-words-dotum-times-empty-hancom.hwp`, `oss/rhwp/re-font-batangche-hancom.hwp`, `oss/rhwp/table_scattered_header_rowbreak.hwp`, `oss/rhwp/누름틀-2024.hwp`, `public/kr_156369049_189351114.hwp`
- **hwpx (15건)**: `_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/borderfill.hwpx`, `facename2.hwpx`, `headerfooter.hwpx`, `latex.hwpx`, `lists-bullet.hwpx`, `matrix.hwpx`, `multicolumns-in-common-controls.hwpx`, `multicolumns-widths.hwpx`, `sample-5017.hwpx`, `shapepict-scaled.hwpx`, `tabdef.hwpx`, `table-caption.hwpx`, `table-position.hwpx`, `textbox.hwpx`, `underline-styles.hwpx`
- **docx (10건)**: `docx-sample/lo-timing-20261101/govuk__Encouraging_employers_to_advertise_jobs_as_flexible.docx`, `lo-core__FDO78292.docx`, `lo-core__cjklist30.docx`, `lo-core__fdo76316.docx`, `lo-core__tdf107111.docx`, `oasis__kmip-spec-v2.1-os.docx`, `oasis__odata-v4.01-os-part1-protocol.docx`, `oasis__odata-v4.01-os-part2-url-conventions.docx`, `oasis__taxii-v2.1-os.docx`, `poi__saut_page.docx`
- **pptx (5건)**: `pptx-sample/lo-core/bnc887225.pptx`, `numfmt.pptx`, `smartart-vertical-box-list.pptx`, `tdf149551_SmartArt_Pyramid.pptx`, `tdf149697.pptx`
- **xlsx (10건)**: `xlsx-judge/poi/test-data/spreadsheet/49156.xlsx`, `56644.xlsx`, `StructuredRefs-lots-with-lookups.xlsx`, `Tables.xlsx`, `customIndexedColors.xlsx`, `dataValidationTableRange.xlsx`, `45540_classic_Footer.xlsx`, `52348.xlsx`, `DateFormatTests.xlsx`, `ExcelTables.xlsx`
- **odt·ods·odp (5건)**: `odf-sample/lo-core/feature_table_text.odt`, `tdf107392.odt`, `pivot-table-num-fmt.ods`, `tdf165383.ods`, `tdf100348_Fontwork2TextWarp.odp`
- **pdf (20건)**: `odl-bench/pdfs/01030000000004.pdf`, `01030000000006.pdf`, `01030000000017.pdf`, `01030000000021.pdf`, `01030000000032.pdf`, `01030000000043.pdf`, `01030000000078.pdf`, `01030000000082.pdf`, `01030000000114.pdf`, `01030000000117.pdf`, `01030000000118.pdf`, `01030000000122.pdf`, `01030000000124.pdf`, `01030000000126.pdf`, `01030000000128.pdf`, `01030000000157.pdf`, `01030000000168.pdf`, `01030000000179.pdf`, `01030000000180.pdf`, `01030000000187.pdf`

</details>

## 7. 1라운드 검토 수정(S1·O1·m2·m6·m8)

1라운드 검토에서 지적된 5건을 아래와 같이 고쳤다.

### S1 — 사진 포함 정상 hwpx의 48MiB 오차단 해소

- **원인**: `_HWPX.max_expanded_bytes`(48MiB)는 hwpx의 XML 부품(`Contents/header.xml` + `Contents/section*.xml`)만 잰 상한인데, `check_zip_archive`가 읽지 않는 `BinData/*` 사진까지 합친 전체 ZIP 선언 크기를 48MiB와 비교해 52MiB 사진 포함 정상 hwpx가 `LIMIT_EXCEEDED`로 막혔다.
- **고친 방법**:
  1. `Limits`에 선택 필드 `max_zip_expanded_bytes: int | None = None`을 추가하고(`None`이면 기존처럼 `max_expanded_bytes` 사용), `_HWPX`에만 `max_zip_expanded_bytes=1 << 30`(1GiB, 검증 안 됨: `_DEFAULT`와 같은 값)을 두었다. `REA_HWP_CORPUS` `.hwpx` 46건의 전체 멤버 선언 크기 합 최댓값은 `825,216B`(`noori.hwpx`)다(`data/bench/harden16/hwpx_zip_totals.json`).
  2. `src/docengine/engines/hwpx/document.py`의 `read_tree`에서 XML을 풀기 전에 `_check_xml_declared_size`로 엔진이 실제로 읽는 부품(`Contents/header.xml`과 `_SECTION_FILE` 정규식 일치 항목)의 선언 크기 합을 `guard.limits.max_expanded_bytes`(48MiB)와 대조한다.
- **시험과 검증**:
  - **RED 회귀 시험**(커밋 `e02ea75`, 원자료 `data/bench/harden16/red_r1_fixes.txt`): `test_s1_hwpx_with_large_incompressible_bindata_passes_detect_and_parse` — `os.urandom` 52MiB `ZIP_STORED` `BinData/photo.jpg`를 담은 hwpx가 고치기 전 `detect()`에서 `LIMIT_EXCEEDED`로 실패하고, 수정 커밋 `a765239`에서 `detect()`·`HwpxEngine.parse()` 모두 통과한다.
  - **수정 뒤 동작 확인 시험**(커밋 `a765239`): `test_s1_hwpx_xml_declared_size_precheck_rejects_before_decompression`(선언 합 초과 시 `guard.expanded_bytes == 0` 상태로 압축 해제 전 차단)과 `test_s1_hwpx_rejects_bindata_exceeding_max_zip_expanded_bytes`(작은 `max_zip_expanded_bytes`로 `BinData` 합 초과 차단).
  - **말뭉치 46건 재검사**(`data/bench/harden16/hwpx46_verify_a765239.json`): `REA_HWP_CORPUS` `.hwpx` 46건 전체 `detect()` + `open_zip_archive` + `_check_xml_declared_size` **46/46 통과, 0건 차단**.
  - **hwpx 표본 5건 바이트 비교**(`data/bench/harden16/hwpx_sample_invariance_a765239.json`, `1cc7838` vs `a765239`): `noori.hwpx`·`table-bug.hwpx`·`shapepict-scaled.hwpx`·`chart.hwpx`·`table.hwpx` 5건 모두 `parse` 정본 JSON과 `md` 원시 바이트 **5/5 완전 일치**.

### O1 — 조판 백엔드 전처리에 엔진 `LimitGuard` 전달(지휘자 승인 범위 확장)

- **원인**: `render/pages.py:512`와 `render/backends.py:234,236`이 `match_word_table_layout`·`match_powerpoint_text_position`에 `ctx.guard`를 넘기지 않아 엔진이 낮춘 `EngineOptions.limits`와 남은 바이트·시간 예산이 쪽 보기 전처리에 이어지지 않았다.
- **고친 방법**: 지휘자 승인 아래 `src/docengine/engines/render/backends.py`와 `src/docengine/engines/render/pages.py`를 고쳤다.
  1. 구조 변경 커밋 `2e2c9ec`: `RenderBackend.render`, 세 구현(`LibreOfficeBackend`·`OfficeNodeBackend`·`CommercialBackend`), `render_first_working`에 선택 인자 `guard: LimitGuard | None = None`을 추가했다.
  2. RED 시험 커밋 `e02ea75`: `test_o1_render_backends_forward_limit_guard_to_docx_and_pptx_preprocessing`, `test_o1_with_rendered_pages_passes_ctx_guard_to_render_preprocessing` — 수정 전에는 `guard`가 무시돼 `RenderFailed` 또는 `RENDER_DEGRADED`로 떨어져 2건 모두 실패했다(`data/bench/harden16/red_r1_fixes.txt`).
  3. 동작 변경 커밋 `e558fd1`: `render_first_working`과 `LibreOfficeBackend.render`가 `guard`를 `docx_tables`·`pptx_text`로 넘기고, `with_rendered_pages`가 `guard=ctx.guard`를 전달하게 했다. 두 시험 모두 통과했다.
- **전수 조사한 `RenderBackend` 하위 클래스 및 호출처**:
  - 하위 클래스(총 3곳, 외부 사용자 정의 하위 클래스 0건): `src/docengine/engines/render/backends.py`의 `LibreOfficeBackend`(L157), `OfficeNodeBackend`(L246), `CommercialBackend`(L283).
  - `render_first_working` 호출처: `src/docengine/engines/render/pages.py:512`, `tests/acceptance/test_req_font_001_layout_replacements.py:273`, `tests/acceptance/test_req_eng_041_render_backend.py:233,240`.
  - `backend.render` 직접 호출처: `src/docengine/engines/render/backends.py:356`, `tests/acceptance/test_req_font_001_layout_replacements.py`(9곳), `tests/acceptance/test_req_eng_004_memory_limit.py:392`, `tests/acceptance/test_req_font_001_substitution.py`(2곳), `tests/acceptance/test_req_eng_041_render_backend.py`(11곳). 모든 기존 호출은 선택 인자 기본값 `guard=None`으로 호환된다.

### m2·m6·m8

- **m2**: `limits.py` 주석과 2절 표의 hwpx 두 상한 채움 시험 입력 압축비를 실측 원자료(`data/bench/harden16/hwpx_limit_fixture_ratio.json`) 기준 `276.23`(`50,326,750/182,192B`)으로 맞췄다.
- **m6**: 문서 본문의 내부 편지 번호 표기를 제거했다.
- **m8**: `src/docengine/engines/xlsx/korean_print.py`에서 `XlsxEngine._read_sheets`가 이미 센 `workbook`·`styles`·시트는 남은 시간만 공유하는 별도 `LimitGuard`로 읽어 호출자 `guard`에 이중 계수되지 않게 하고, `theme`·`docProps/app.xml`과 `_rewritten`의 나머지 멤버는 그대로 호출자 `guard.read_zip_member`로 세게 정리했다(`archive.read` 직접 호출 0건, `test_m8_xlsx_korean_print_does_not_double_count_sheet_bytes_on_caller_guard` 통과).

## 8. 검증 요약

- 린트·서식·타입 검사: `uv run --python 3.12 ruff check src tests tools`, `uv run --python 3.12 ruff format --check src tests tools`(401개 파일), `uv run --python 3.12 mypy src`(157개 소스 파일) 모두 통과했다.
- 전체 `pytest`(커밋 `1670766` 기준 `test_req_eng_004_memory_limit.py` 분리 실행, 합계 `3,368 + 124`건 통과):
  - `viewer` 프런트엔드 미빌드(`viewer/dist/app` 없음)로 인한 20건(`test_review_browser.py` 16 errors, `test_review_server.py` 3 failed, `tests/bench/test_perf.py::test_perf_command_writes_all_eight_thresholds`의 TH-51 unmeasured 1 failed)을 제외한 모든 엔진·서버·호환·스트레스 시험에서 실패한 3건(`test_req_eng_040_odf_xml_nesting_limit`, `test_req_eng_040_pptx_xml_nesting_limit`, `tests/unit/stress/test_hostile.py::test_overlapping_zip_bomb_is_under_1mib_and_declares_multi_gib`)은 `DEFAULT_MAX_XML_DEPTH=384` 조정(`1cada53`)과 `test_hostile.py` 조정으로 모두 해소해 통과를 확인했다.
  - 1라운드 검토 수정 뒤(`a765239`): `tests/unit/engines/` 전체 **414 passed**, `tests/unit/engines/test_hostile_hardening.py` **46 passed**(2.48초), 관련 인수·스트레스 시험 7개 파일(`test_req_eng_004_limits.py`, `test_req_eng_013_hwpx_engine.py`, `test_req_eng_041_render_backend.py`, `test_req_font_001_layout_replacements.py`, `test_req_eng_040_odf.py`, `test_req_eng_040_pptx.py`, `tests/unit/stress/test_hostile.py`) **179 passed**(138.32초).
- 마지막 커밋에서 공통 확인 명령(`test_req_srv_020_server.py`, `test_req_srv_023_streaming.py`, `test_req_srv_025_result_keys.py`, `test_req_eng_004_memory_limit.py`)과 `tests/unit/engines/test_hostile_hardening.py`를 다시 돌려 `check` 줄과 완료 보고에 남긴다.

## 9. 합친 뒤 고친 경계 검사

`develop`(`220bec7`)에 합친 뒤 `together16`이 `parse-gold` 평가에서 찾은 결함 1건(`d1`)을 고쳤다.

### 원인과 영향

`src/docengine/engines/limits.py`의 `check_zip_bounds`(B-03)가 끝 디렉터리(EOCD, `PK\x05\x06`)를 `len(data) - 22 - len(archive.comment)` 위치에서만 찾았다. 그 결과 EOCD(주석 길이 0) 뒤에 여분 바이트가 덧붙은 정상 문서가 `CORRUPT`로 거부됐다.

`parse-gold` 입력의 Apache POI 슬라이드 3건이 이 조건에 걸렸다.

- `au.asn.aes.www_conferences_2011_presentations_Fri_20Room4Level4_20930_20Maloney.pptx` (536,086B, EOCD 뒤 1바이트 `b"\n"`)
- `bug62513.pptx` (384,775B, EOCD 뒤 1바이트 `b"\n"`)
- `ca.ubc.cs.people_~emhill_presentations_HowWeRefactor.pptx` (2,059,644B, EOCD 뒤 1바이트 `b"\n"`)

셋 모두 파이썬 `zipfile.ZipFile`과 `testzip()`이 오류 없이 읽고, 첫 로컬 헤더가 0바이트이며 중앙 디렉터리가 EOCD 바로 앞에서 끝나는 정상 ZIP이다. 이 오차단 때문에 `parse-gold`의 `pptx` 오류가 1건에서 4건으로 늘고 제목 F1(PQ-01)이 `0.951515`에서 `0.843911`로 떨어졌다.

### 고친 내용과 기존 시험 조정

- **EOCD 탐색 방식 변경(`792977f`, `src/docengine/engines/limits.py`)**: `_find_eocd_offset`을 추가해 파이썬 표준 라이브러리 `zipfile._EndRecData`와 같은 규칙(끝 22바이트에 주석 길이 0인 EOCD가 있으면 즉시 사용하고, 아니면 파일 끝에서 최대 `65,535 + 22`바이트 구간을 뒤에서부터 `rfind`로 탐색)으로 EOCD를 찾고, 찾은 EOCD 뒤 덧붙은 바이트를 허용한다. 대신 B-03의 핵심 조건은 모두 유지하고 항목 수 정합을 더했다.
  1. 선언한 주석 길이가 파일 범위 안에 들고 `len(archive.comment)`와 일치한다.
  2. ZIP64 locator(`PK\x06\x07`)가 있으면 ZIP64 EOCD 위치·크기가 맞고, 중앙 디렉터리가 EOCD(또는 ZIP64 EOCD) 바로 앞에서 끝난다(`cd_offset + cd_size == cd_end_expected`).
  3. EOCD(또는 ZIP64 EOCD)의 항목 수(`entries_disk`·`entries_total`)가 `len(archive.infolist())`와 같다.
  4. 첫 로컬 헤더 위치가 파일 시작(`0`바이트)이다.
- **기존 시험 단언 조정 및 새 시험(`4eef9f9`·`260d7db`, `tests/unit/engines/test_hostile_hardening.py`)**:
  - 기존 `test_b03_detect_rejects_zip_with_trailing_or_leading_garbage`는 정상 docx 뒤 덧붙은 바이트를 `CORRUPT`로 단언해 실제 공개 말뭉치(`parse-gold` pptx 3건)의 정상 파일 동작과 충돌했다. 지휘자 승인 아래 앞쪽 쓰레기 바이트 `CORRUPT` 단언만 남기고(`test_b03_detect_rejects_zip_with_leading_garbage`), 뒤쪽 단언을 아래 새 시험으로 바꿨다.
  - `test_b03_detect_and_engines_accept_valid_zip_with_trailing_bytes[1B|4KB]`: EOCD 뒤 1바이트(`b"\n"`)와 4KiB가 덧붙은 정상 docx·pptx가 `detect()`와 엔진 `parse()`를 통과해 본문 텍스트(`ok`)를 읽는지 확인한다.
  - `test_b03_detect_accepts_valid_zip_with_comment_and_trailing_bytes`: ZIP 주석 뒤에 덧붙은 바이트가 있는 정상 docx가 통과하는지 확인한다.
  - `test_b03_detect_rejects_truncated_outer_zip_with_inner_zip_and_trailing_bytes[1B|4KB]`: 잘린 바깥 docx 끝에 비압축 내장 xlsx가 오고 그 뒤에 1바이트·4KiB가 덧붙어도 여전히 `CORRUPT`인지 확인해, 덧붙은 바이트 허용으로 B-03이 다시 뚫리지 않음을 보인다.
  - **RED→GREEN**: 수정 전(`220bec7`)에서는 새 덧붙은 바이트 허용 시험 3건이 모두 `ParseError(CORRUPT)`로 실패(`3 failed, 48 passed`, 원자료 `data/bench/harden16-d1/red_pytest.txt`)했고, 수정 후(`792977f`) 51건 모두 통과했다.

### 검증 결과

1. **공개 ZIP 852개 전수 검사(`data/bench/harden16-d1/zip-bounds-scan-792977f.tsv`, `src-792977f` 사본)**:
   - 결과: `checked=852, not_zip=17, rejected=1`. `parse-gold` pptx 3건은 모두 통과했다.
   - 유일하게 거부된 1건은 Apache POI 퍼징 결함 파일 `clusterfuzz-testcase-minimized-POIFuzzer-5040805309710336.xlsx`(5,145B)다. 이 파일은 EOCD 뒤 덧붙은 바이트가 0바이트이고, 중앙 디렉터리 끝(`4269 + 635 = 4904`)이 EOCD 위치(`5123`)와 어긋나며 첫 로컬 헤더 위치도 `219`바이트(`zipfile.testzip() == '_rels/.rels'`)로 실제로 깨진 파일이다. 덧붙은 바이트를 허용한 뒤에도 `check_zip_bounds`를 통과하지 못하고 `CORRUPT: ZIP 중앙 디렉터리 끝이 끝 디렉터리 위치와 맞지 않는다`(종료 코드 3)로 즉시 차단된다. 참고로 `check_zip_bounds` 도입 전 커밋 `76b8d0d`에서도 이 파일은 엔진이 `_rels/.rels` 압축 해제 중 `CORRUPT` (`Bad magic number for file header`, 종료 코드 3)로 끝냈다.
2. **parse-gold pptx 3건 정본 JSON 바이트 비교(`76b8d0d` 대 `792977f` `git archive` 사본)**:
   - `docengine parse` 출력 원자료(`data/bench/harden16-d1/pptx3-76b8d0d/`, `data/bench/harden16-d1/pptx3-792977f/`)가 3건 모두 **바이트 완전 일치(3/3)**했다.
   - `au.asn.aes...Maloney.pptx`: 222,655B, SHA-256 `9d041288e4d89afe8b4c997a5bbcaa7e232276e8d5d0145a6b8ad8d948929287`
   - `bug62513.pptx`: 79,153B, SHA-256 `f2bfd033c030840e0b2ac0b26263f57f280dc050c2c7334131ad6132849021df`
   - `ca.ubc.cs...HowWeRefactor.pptx`: 418,343B, SHA-256 `6e5932bd1a5b0dba799413741f47959be1fc61c14f5cff1175f5b0e13fa2c03a`
3. **악성 입력 54건(`hostile`, 포트 `18161`, 시드 `16`, `src-792977f` 사본, 원자료 `data/bench/harden16-d1/hostile-792977f-run2/summary.json`)**:
   - 54건 전부 이전 `harden16`(`77a187b`)과 HTTP 상태·오류 코드가 완전히 일치했다(차이 0건). `trunc10_docx`·`trunc50_docx` 모두 `422 CORRUPT`(0.001초)를 유지했고, B-01~B-06 차단 10건과 `zipbomb_hwpx` 모두 그대로다.
   - 서버 생존 54/54, 직후 정상 카나리 54/54, XXE 노출 0건. 30초 안정화 뒤(`after_settle`) `server_alive=true`, `zombie_count=0`, `soffice_proc_count=0`, `docker_lo_delta=0`이며, `descendant_count=2`(`python: 2`)는 `develop`에 합쳐진 작업자 풀(`pool16`)의 기본 상주 작업자 프로세스다.
4. **시험과 정적 검사**:
   - `tests/unit/engines/test_hostile_hardening.py`와 공통 확인 4개 파일(`test_req_srv_020_server.py`, `test_req_srv_023_streaming.py`, `test_req_srv_025_result_keys.py`, `test_req_eng_004_memory_limit.py`) 합계 **135 passed**(755.78초, 원자료 `data/bench/harden16-d1/check_pytest.txt`).
   - `uv run --python 3.12 ruff check src tests tools`, `uv run --python 3.12 ruff format --check src tests tools`(418개 파일), `uv run --python 3.12 mypy src`(162개 소스 파일) 모두 오류 없이 통과했다.

### 검토 지적 반영: 세 정합 조건 단독 위반 시험과 변이 확인

`d1` 검토에서 B-03 우회나 정상 파일 거부는 없었으나, `check_zip_bounds`의 세 정합 조건(첫 로컬 헤더 0바이트·중앙 디렉터리 끝 일치·EOCD 항목 수 일치)을 각각 지우는 변이를 적용해도 기존 `test_hostile_hardening.py` 51건이 모두 통과하는 시험 공백이 지적됐다. 소스(`src/`)는 고치지 않고 `tests/unit/engines/test_hostile_hardening.py`(커밋 `e1d877a`)에 다른 두 조건을 정상으로 유지한 채 각 조건만 어기는 바이트 입력 `CORRUPT` 시험 8건(4개 함수)을 추가했다.

- **조건 (1) 첫 로컬 헤더 0바이트 위반** — `test_b03_rejects_zip_when_first_local_header_offset_is_nonzero_only[leading-bytes-absolute-offsets|nonzero-first-entry-offset-no-prefix]`: 앞에 36바이트를 붙이고 중앙 디렉터리·로컬 헤더 오프셋을 절대 위치(+36)로 옮긴 docx와, 앞 바이트 없이 첫 비핵심 항목(`word/unused.txt`)의 로컬 헤더 오프셋만 16으로 바꾼 docx가 `detect()`·`DocxEngine.parse()`에서 `CORRUPT`인지 확인한다.
- **조건 (2) 중앙 디렉터리 끝과 EOCD 불일치** — `test_b03_rejects_zip_when_central_directory_end_exceeds_eocd_only`, `test_b03_rejects_zip_with_gap_between_central_directory_and_eocd_only`: `cd_offset`과 각 중앙 디렉터리 오프셋을 16씩 올려 파이썬 `zipfile`의 `concat=-16` 보정 뒤에도 `first_offset == 0`·항목 수 일치를 유지한 채 `cd_offset + cd_size != eocd_pos`만 어기는 docx와, 빈 ZIP(`cd_offset=0, cd_size=0, entries=0`)에서 중앙 디렉터리 끝과 EOCD 사이에 16바이트를 끼운 입력이 `CORRUPT`인지 확인한다.
- **조건 (3) EOCD 항목 수 불일치** — `test_b03_rejects_zip_when_eocd_entry_count_mismatches_central_directory_only[larger|smaller|disk-only-mismatch|total-only-mismatch]`: 정상 docx의 EOCD 항목 수(`entries_disk`·`entries_total`)만 실제보다 크게·작게·한쪽만 어긋나게 바꾼 입력 4종이 `CORRUPT`인지 확인한다.

실행 중 `sitecustomize.py`로 `docengine.engines.limits.check_zip_bounds`에서 세 조건을 하나씩 제거한 변이 3종을 돌려(원자료 `data/bench/harden16-tests/mut-*.txt`), 각 변이가 대응하는 새 시험만 `Failed: DID NOT RAISE ParseError`로 실패시킴을 확인했다.

| 변이(제거한 조건) | pytest 결과 (`test_hostile_hardening.py`) | 실패한 시험 | 원자료 |
|---|---|---|---|
| `no_first_offset` (조건 1 제거) | 2 failed, 57 passed (1.90s) | `test_b03_rejects_zip_when_first_local_header_offset_is_nonzero_only[leading-bytes-absolute-offsets]`, `[nonzero-first-entry-offset-no-prefix]` | `data/bench/harden16-tests/mut-no_first_offset.txt` |
| `no_cd_end` (조건 2 제거) | 2 failed, 57 passed (1.92s) | `test_b03_rejects_zip_when_central_directory_end_exceeds_eocd_only`, `test_b03_rejects_zip_with_gap_between_central_directory_and_eocd_only` | `data/bench/harden16-tests/mut-no_cd_end.txt` |
| `no_entries` (조건 3 제거) | 4 failed, 55 passed (1.93s) | `test_b03_rejects_zip_when_eocd_entry_count_mismatches_central_directory_only[larger\|smaller\|disk-only-mismatch\|total-only-mismatch]` | `data/bench/harden16-tests/mut-no_entries.txt` |

보강 뒤 `tests/unit/engines/test_hostile_hardening.py` **59 passed**, `uv run --python 3.12 ruff check tests`·`uv run --python 3.12 ruff format --check tests` 모두 오류 없이 통과했다.
