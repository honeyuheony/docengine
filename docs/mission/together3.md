# mission-1 together3 노드: 세 번째 묶음을 합친 커밋의 시험·재측정

`mission/together3`는 `feat/001-m0-m1-foundation`(49fdfdf)에서 갈라진 브랜치다. 여기에 docparse 호환 계층을 고친 변경 노드 세 브랜치를 `git merge --no-ff`로 합쳤다. 세 노드는 회사가 공개 저장소 커밋 b824314를 docparse 0.4.0과 대조한 2차 결과(2026-11-13)에 맞춰 호환 계층(`src/docparse`)을 고쳤다. 새 기능은 만들지 않았다. 합친 뒤에는 통합 때문에 어긋난 곳 하나(`recompute_section_paths`의 절 경로 규칙)와 시험 허용 목록, 문서만 고쳤다. 측정은 모두 a90e5e7에서 했고, 그 뒤 커밋은 문서만 바꾼다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/compat-headings`(b34be06): 호환 계층 제목 판정. compat-output(875b10e, 표·각주·캡션·수식의 출력 모양과 청크 표 나누기의 머리 행)을 이미 합쳐 포함한다 | d06eb68 | 없음 |
| 2 | `mission/compat-calls`(dcbd020): frozen 세 클래스, `Border` 위치 인자, `read_table_grid`의 표 서식, `split_note_line`과 미완성 호출 7개, 깨진 hwp의 오류 code | 920c99a | `src/docparse/assemble.py` 1곳, `docs/compat/mapping.md` 3곳 |

- `assemble.read_table_grid`: compat-calls는 본문을 `_table_grid`로 옮겨 표 서식(`table_looks`)을 채웠고, compat-output은 같은 자리에서 원본 위치 정보를 `HwpSource`로 바꾸고 머리말 표를 기록 위치 차례로 넣었다(`in_record_order`). 합친 `_table_grid`는 `HwpSource`와 `in_record_order`를 쓰고, `table_looks`에는 `located.paragraphs`를 넘긴다. 표 요소의 `source_paragraph`(`_okf`의 `emit`)와 `tables`의 열쇠(`table_looks`)는 같은 `paragraphs`에서 표 id로 찾은 값이라 짝이 맞는다. compat-output이 표의 위치를 TABLE 기록으로 바꾼 뒤에도 d01~d12 표 1,189개가 모두 짝이 맞았다(아래 「호환 계층」).
- `render_rea.py`: compat-calls가 쓰던 `hwp_source_paragraphs`는 compat-output에서 `hwp_source`로 바뀌었다. 글자 충돌은 없었지만 import가 실패하므로 `hwp_source(data).paragraphs`로 바꿨다.
- `mapping.md`: 「표본 출력 구조 비교」는 compat-calls 쪽 표를 살리고 합친 뒤 값으로 고쳤다. 「회사에서 확인할 것」은 두 브랜치가 따로 만든 목록을 한 절 아래 두 묶음(「출력 모양과 기록 위치」 10개, 「호출·표 서식·제목」 13개)으로 모았다. 제목 비교 항목은 compat-headings의 상세 목록을 썼다. 「docengine에 없는 기능」의 제목 판정 줄은 compat-headings 쪽을, 표 띠 줄은 compat-calls 쪽을 썼다(compat-calls가 `write_okf`를 구현했으므로 그 이름은 뺐다).
- 세 브랜치의 끝 커밋(875b10e, b34be06, dcbd020)이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다.

## 합친 뒤 고친 것

| 커밋 | 파일 | 내용과 이유 |
|---|---|---|
| 9ae4f90 | `src/docparse/outline.py`, 시험 2개, `docs/compat/mapping.md` | `recompute_section_paths`는 제목 요소 자신을 경로에 넣는 옛 규칙이었고, `build_document`의 요소 경로는 2차 대조에 따라 제목 자신을 뺀다. 그래서 `build_document` 결과에 다시 적용하면 경로가 바뀌었다(hwpspec.hwp 233번 요소에서 `('저작권',)` 대 `()`). 지휘자 결정으로 `_okf.element_section_paths`를 써서 같은 규칙으로 맞췄다. 다시 적용해도 경로가 그대로라는 시험을 더했고(고치기 전 단언 실패, 고친 뒤 통과), 아래 시험 하나의 기대값을 바꿨다 |
| a90e5e7 | `tests/acceptance/test_req_cmp_002_contract_signatures.py`, `docs/compat/mapping.md` | 계약 JSON을 줄 때만 도는 표본 구조 시험의 허용 목록(`KNOWN_SHAPE_DIFFERENCES`)을 합친 뒤 차이에 맞췄다. 자세한 것은 아래 표 |

바꾼 시험 기대값:

| 시험 | 전 | 후 |
|---|---|---|
| `test_req_cmp_005_agentw_call_shapes::test_13_recompute_section_paths_follows_heading_levels` | `[("가",), ("가",), ("가", "나"), ("가", "나"), ("다",), ("다",)]` | `[(), ("가",), ("가",), ("가", "나"), (), ("다",)]`(제목 요소 세 개의 경로에서 자신이 빠짐) |

허용 목록 변경:

| 위치 | 변경 | 이유 |
|---|---|---|
| `render_text.layout.line_marks.marks` | 더함 | 표본 문서 차이. 줄 표지는 글 속 기호와 칸 경계(`\|`)의 수만 남기므로 표 열 수(회사 표본 3열, d01 5열, law_17649223 24열)와 원문 기호(회사 표본 「>」, d01 「-」, law 「<개정 …>」「*」)가 다르면 달라진다. 머리 행 구분 줄은 두 쪽 모두 있다. 각 브랜치에서 이 시험을 실패시키던 항목이다 |
| `chunk_document_plain.line_marks.marks` | 더함 | 위와 같다 |
| `write_okf_files.body.line_marks.marks` | 이유만 고침 | 합친 뒤에도 d01과 law_17649223 모두에서 차이가 남아 지우지 않았다. 이유를 「compat-output 범위의 청크 글 모양」에서 위와 같은 표본 차이(d01은 제목 줄의 `#`도 있음)로 고쳤다 |
| `docparse.document.Element.caption` | 지움 | compat-output이 표 캡션을 표 앞 문단으로 내어 d01에서 더는 차이가 나오지 않는다 |

law_17649223은 회사 표본과 같은 종류(그림·제목 없는 법령 서식)다. 이 문서로 뽑아도 줄 표지 세 위치가 다르고, render_text 줄을 열어 보면 `*`와 `>`는 원문 글자이고 표는 24열이다. 그래서 세 위치 모두 표본 문서 차이로 판정했다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 6개, WSL2, 메모리 16GB). 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras`, `viewer`는 `npm ci && npm run build` |
| 자료 | `/home/kwh1019/.herdr/worktrees/docengine/night-2026-11-07/data`의 하위 항목을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:9a352964fff1) |
| 기계 부하 | 다른 프로젝트의 작업(시험 실행과 에이전트)이 같은 기계에서 돌았다. 측정 내내 1분 부하가 대체로 3~5였다. H1은 1분 부하가 1.5 아래로 2분 머문 뒤 시작했지만(00:13:24, 1.23), 측정 중 최대 6.73까지 올랐다. 무거운 실행은 한 번에 하나만 돌렸다 |

## 시험(c1)

모두 a90e5e7에서 실행했다.

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest(말뭉치·LibreOffice 있음) | 2,351 통과, 실패 0, 건너뜀 6(모두 계약 JSON 전용 시험), xfail 1(19분 17초) | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' uv run pytest -q` |
| 전체 pytest(말뭉치 없음) | 1,886 통과, 실패 0, 오류 0, 건너뜀 472(말뭉치 464, LibreOffice 6, 계약 JSON 2)(3분 49초) | `REA_HWP_CORPUS=/home/kwh1019/nonexistent-corpus uv run pytest -q -rs` |
| 계약 JSON을 준 호환 시험 | 276 통과, 실패 0, xfail 1(8분 1초) | `DOCPARSE_CONTRACT_JSON=<회사에서 받은 추출 JSON, 저장소 밖> REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run pytest -q tests/acceptance -k req_cmp` |
| 호출 모양 시험 | 22 통과, xfail 1(`test_12`, `release_orphan_cell_pictures`의 규칙을 모름) | `uv run pytest -q tests/acceptance/test_req_cmp_005_agentw_call_shapes.py` |
| 뷰어 인수 시험 | 16 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| ruff | `ruff check src tests` 통과, `ruff format --check src tests` 295개 파일 그대로 | `uv run ruff check src tests` |
| mypy | 142개 파일 문제 없음 | `uv run mypy src` |

건너뛴 계약 JSON 전용 시험 6건은 계약 JSON을 준 실행에서 모두 통과했다. together2의 2,221건보다 130건 많은 것은 세 노드가 더한 시험이다.

## 재측정(c2)

이번 묶음에서 docengine 자체 코드(`src/docengine`)는 두 파일만 바뀌었다. `understand/chunks.py`는 청크 표 나누기에서 머리 행을 되살리고(compat-output), `engines/hwp/headings.py`는 호출하는 쪽이 약한 제목을 켤 수 있는 인자와 목차로 뺀 문단 목록 필드를 더했다(compat-headings, 기본 동작은 그대로). 그래서 H1·ODL·오피스·md 본문 보존은 문서별로 같아야 한다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline /home/kwh1019/proj/docengine/data/bench/h1-rea-hwp-0.2.13/report.json --out data/bench/h1-together3-a90e5e7`(00:13~00:41, 1,668초)

| 척도 | together2(49dcaeb) | 이 노드 | 분자/분모 |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.041% | 99.041% | 5,700,026/5,755,217 |
| TH-13 | 97.2495 | 97.2495127412256 | - |
| TH-42 | 99.99924%, 미달 | 99.99924%, 미달 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 5,252/5,299 |

문서 548건의 채점 값을 처리 시간 필드와 결과 파일 이름을 빼고 비교하니 다른 문서가 0건이다. 16,384쪽 문서(big_file)는 처리 시간 상한(240초)에 걸리지 않고 통과했다. 그리기 시간은 235.6초(together2 225.5초), 채점까지 437초였다. 이 문서를 그리는 동안 다른 프로젝트 작업으로 부하가 6~7이었으므로 따로 다시 재지 않았다.

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=/home/kwh1019/proj/docengine-mission/together3/data uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together3-a90e5e7`(11분 37초)

이 실행에서 `govuk__UKGT_1.27.docx`(1,800여 쪽)의 LibreOffice 변환이 컨테이너 시간 상한에 걸려(종료 코드 124) 쪽 모델 없이 채점됐다. 이 문서만 한 건 채점 스크립트(`pipeline.run_bench`에 한 줄짜리 목록을 넘기는 측정용 스크립트, 저장소에 넣지 않음)로 다시 채점하니(그리기 222.5초) together2와 값이 모두 같았다(`data/bench/office-ukgt-a90e5e7`). 아래 「이 노드」 열은 이 문서의 기록만 단독 채점 기록으로 바꿔 `report.build_report`로 다시 계산한 값이다(`report-ukgt-solo.json`. 잉크 채점 선별 10건은 두 실행이 같다). 원래 실행의 값도 함께 적는다.

| 척도 | 몫 | together2 | 이 노드 | 원래 실행(UKGT 시간 초과) | 기준 |
|---|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 83/112 | 83/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 22/37 / 27/37 | 22/37 / 27/37 | 같음 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 11/12 / 12/12 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 39/45 / 10/12 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 같음 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0, 검사불가 0 | 통과 294, 실패 0, 검사불가 0 | - | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 1,435,802/5,883,706 | 1,407,004/5,883,706 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 136/1,391 | **131/1,391** | 131/1,391 | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 1,205/3,717 | 914/3,689 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 48/61 | 48/61 | 48/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,386,312/5,486,854 | **5,386,308/5,486,854** | 2,908,104/5,486,854 | - |
| TH-11 | 글줄 재현 | 1,437,275/6,159,627 | **1,437,270/6,159,627** | 1,408,472/6,159,627 | - |
| TH-42 | | 5,359,941/5,405,525(0.9915671) | **5,359,945/5,405,540(0.9915651)** | 2,666,971/2,699,668 | - |

굵게 쓴 값이 together2보다 낮다. 격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/check_xlsx-a90e5e7.out`).

문서 단위 대조: UKGT를 바꿔 넣은 뒤 together2와 값이 다른 문서는 세 건이고, 모두 together.md·together2.md에서 실행마다 흔들린다고 적은 문서다.

| 문서 | 바뀐 값 | 판단 |
|---|---|---|
| `numfmt.pptx` | 글자 원점 24 → 19/90, 글 순서 57 → 52/76, 글자 재현 0.868 → 0.829, 글자 번호 대응 0/0 → 4/15 | 흔들림(측정함). 같은 시간대에 병합 전 코드(49dcaeb의 `git archive` 사본, import 경로 확인함)와 지금 코드로 이 문서만 세 번씩 번갈아 채점하니, 병합 전 코드는 재현율 0.842·0.816·0.816, 원점 23·23·23이고 지금 코드는 0.816·0.816·0.829, 24·23·23이었다. 두 코드가 같은 범위에서 흔들린다. TH-12 pptx 원점과 TH-10·11·42가 낮아진 것은 이 문서에서 왔다 |
| `customIndexedColors.xlsx` | 글자 재현 0.487 → 0.513(39글자 중 1글자 늘어남) | 흔들림. 값이 올랐다 |
| `56644.xlsx` | 글 순서 1,711 → 1,712/1,841, 글자 재현 0.97175 → 0.97230 | together2가 「6c0abcc 측정 때와 다른 값」으로 적은 문서다. 이번에는 6c0abcc 때 값으로 돌아왔다 |

### ODL 200건(PDF)

명령: `DOCENGINE_OCR_MODEL_DIR=/home/kwh1019/proj/docengine/data/models/ocr uv run python tools/measure_m2.py odl --out data/bench/odl-together3-a90e5e7`(변환 61.8초)

| 척도 | together2 | 이 노드 |
|---|---|---|
| 종합 | 0.8956 | 0.8956(0.895645) |
| 표 TEDS | 0.7521 | 0.7521(0.752117), 표 정답 42건 |
| 표 TEDS-S | 0.7631 | 0.7631 |
| NID | 0.9452 | 0.9452 |
| 제목 MHS | 0.7992 | 0.7992 |
| 제목 F1 | 0.6762 | 0.6762(정밀 0.6256, 재현 0.7358, 찾음 227, 맞음 142, 정답 193) |

문서 200건, 읽지 못함 0. `odl.json`의 값 365개가 변환 시간 말고 모두 같고, 예측 파일 200개도 together2와 바이트까지 같다.

### md 본문 보존(REQ-PAR-033)

명령: `cd /home/kwh1019/proj/docengine-mission/together3 && PYTHONPATH=tests REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run python <scratchpad>/md/understand_all.py`(659초). `understand_all.py`는 together2와 같은 사본이다(sha256 앞 16자리 a4394de0bd9ff38e).

| 척도 | together2 | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 0 | 0 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크 / 1,200자 상한 초과 / 스키마 오류 / 상자 없는 청크 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 |

불일치 문서 23건의 문서별 누락·초과 값이 together2와 모두 같다(`data/bench/md-bad-a90e5e7.json`).

청크 수는 문서별로도 같다. together2의 기록 스크립트(문서마다 `api.parse` → 정본 제목 수, md 제목 블록 수, `api.chunk`의 청크 수와 절 경로가 채워진 청크 수)를 고치지 않고 돌려 비교하니 H1 548건(제목 3,509, 청크 13,098, 경로 채움 8,098)과 회사 표본 13건(제목 428, 청크 1,309, 경로 채움 1,184) 모두 다른 문서가 0건이다(`data/bench/titles-h1-a90e5e7.jsonl`, `titles-company13-a90e5e7.jsonl`). 청크 표 나누기의 머리 행 복구는 이 말뭉치의 docengine 청크 수를 바꾸지 않았다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together3-a90e5e7`(같은 명령으로 `-r2`, `-r3`도 측정)

| 척도 | 기준 | together2 1·2·3회 | 이 노드 1·2·3회 |
|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.200 · 0.201 · 0.203초 | 0.211 · 0.196 · 0.216초, 기준 안 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.195 · 0.163 · 0.164초 | 0.165 · 0.169 · 0.196초, 기준 안 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0595 · 0.0603 · 0.0616초 | 0.0661 · 0.0665 · 0.0641초, 기준 안 |

쪽 보기 생성(정본을 `/v1/render`로 보내 svg 한 쪽을 받기까지)이 세 번 모두 together2보다 4~6ms 높아, 같은 시간대에 병합 전 코드(49dcaeb 사본, 뷰어 빌드는 같은 것을 연결)와 지금 코드를 번갈아 측정했다.

| 코드 | TH-51 | 쪽 이동 | 쪽 보기 생성 |
|---|---|---|---|
| 49dcaeb(병합 전) 1·2회 | 0.240 · 0.219초 | 0.187 · 0.167초 | 0.0694 · 0.0625초 |
| a90e5e7(합친 코드) 1·2회 | 0.200 · 0.201초 | 0.171 · 0.170초 | 0.0722 · 0.0625초 |

병합 전 코드도 오늘 0.0625~0.0694초를 내고 두 코드의 값이 겹친다. together2보다 높은 것은 오늘 기계 조건(다른 프로젝트 작업으로 부하 3~5)에서 왔다고 본다(측정함). 이번 묶음의 docengine 변경은 `/v1/render` 경로를 지나지 않는다(추론함).

## 호환 계층 확인(c3)

| 검사 | 노드 보고 | 이 노드 |
|---|---|---|
| 계약 signatures(2차 추출 JSON) | 통과 30 · 결함 0 | 통과 30 · 결함 0 · 검사불가 0 |
| 표본 구조(shapes), law_17649223 | 차이 15 · 비교 못 함 0 | 차이 15 · 비교 못 함 0 |
| 표본 구조(shapes), d01 | 차이 21 · 비교 못 함 0(compat-calls) | 차이 20 · 비교 못 함 0(`Element.caption` 1개가 빠짐) |
| 호출 모양 시험 | 22 통과 · 1 xfail | 22 통과 · 1 xfail |
| 호환 계층 제목 수, H1 545건(16,384쪽 문서와 암호 문서 2건 제외) | 3,754 | 3,754(문서별 제목 수·단계 차례 545/545 같음) |
| 호환 계층 제목 수, 회사 13건(d01~d12, d27) | 477 | 477(d01 3, d02 52, d03 1, d04 26, d05 0, d06 0, d07 69, d08 41, d09 0, d10 36, d11 14, d12 235, d27 0) |
| 호환 계층 청크 / 경로가 있는 청크, H1 545건 | 7,366 / 5,160(70.1%) | 7,366 / 5,160(70.1%) |
| 각주 자리, H1 545건 | 주인이 제목 14개는 제목 뒤 문단, 주인이 문단 1,069개는 글 안 | 같음(제목 14개 모두 바로 뒤가 각주 문단이고 위치가 주인 기록, 문단 1,069개 모두 글 안. 주인이 OKF 요소가 아닌 칸 안 각주 99개) |
| d01 예 | 제목 셋 모두 1단계, 「※ 연금 재정 전망1)」 뒤 각주 문단 `0:54`, 표 `0:75` | 같음(제목 자신의 경로는 비고, 뒤 각주 문단의 경로는 그 제목이다) |
| 글자 보존(`text_once` 방식), H1 545건 | 544건 같음, 남은 1건 `수식.hwp` | 같음(`수식.hwp`만 요소 쪽에 「1」 하나 적음) |
| `read_table_grid`의 `tables` 열쇠와 표 요소, d01~d12 | 표 1,189개 | 표 1,189개, 열쇠 없는 표 0, 겹치는 열쇠 0, 열쇠 집합과 표 위치 집합이 같음. 칸 24,550개 모두 서식이 있고 칸 글이 같음 |
| 장평 0인 run, d02~d12 | 236 / 23,837 | 236 / 23,837(law_17649223 2 / 59) |
| 머리말 표 차례 | d08 `0:27`, d09 `0:20`이 첫 표 | 같음(d08은 첫 요소가 그 표다) |

측정 스크립트는 compat-headings 노드의 `merge-scripts`(H1·회사 13건의 제목·청크·글자·각주)와 이 노드에서 쓴 표 서식 짝 검사(저장소에 넣지 않음)다. 결과는 `data/bench/compat3/`에 있다.

## 2차 대조 항목별 처리(3차 대조용)

회사 2차 대조 보고서의 절 차례대로, 세 노드를 합친 지금의 호환 계층이 어떻게 다른지 적는다. 「맞춤」은 보고서가 알려 준 docparse 동작에 맞췄다는 뜻이고, 회사 31건으로는 다시 재지 못했다. 「회사에서 확인할 것」의 세부 항목은 `docs/compat/mapping.md`의 같은 이름 절에 있다.

### 2절 시그니처와 표본 출력 구조

| 항목 | 처리 | 지금 값과 근거 |
|---|---|---|
| frozen이 아닌 세 클래스(`TableGrid`, `CellLook`, `TableLook`) | 맞춤 | frozen dataclass로 바꿨다. 2차 추출 JSON 기준 signatures 통과 30·결함 0 |
| 예외의 `code` 값 | 같음 | 2차에서 이미 같았다 |
| 표본 구조 차이 가운데 `tables`가 비어 생긴 38개 | 일부 맞춤 | `read_table_grid`가 정본 표 서식으로 `tables`를 채운다. law_17649223 표본에서 남은 차이는 `CellLook.style`과 `ParagraphStyle` 필드 8개(정본에 칸 문단 모양이 없어 `None`)뿐이다. 세로 정렬·자간은 형은 맞지만 빈 값이다 |
| `render_text`·plain 청크의 줄 모양 2개 | 맞춤(남은 차이는 표본 차이) | 머리 행 구분 줄을 낸다. 남은 줄 표지 차이는 표 열 수와 원문 기호에서 온다(위 「허용 목록 변경」) |
| 비교하지 못한 8개 항목 | 맞춤 | `build_rea_layout`, `read_hwp_view`, `render_rea_page_html`, `extractor_for`, `read_grade_signals`, `read_table_shapes`, `write_okf`(파일·반환)가 hwp에서 결과를 낸다. 비교하지 못한 항목 0. 값의 뜻은 일부 추론이다(회사에서 확인할 것) |
| 쪽 HTML의 태그·속성 | 그대로 | docengine 쪽 SVG를 그대로 넣어 `style`(글꼴)과 `transform`(장평)이 더 있고, 뜻을 모르는 `data-band`·`data-end`는 내지 않는다. 회사에서 확인할 것 |

### 3절 agent-w backend 시험

| 원인(2차 건수) | 처리 | 지금 상태 |
|---|---|---|
| `split_note_line` 미완성 호출(36) | 맞춤, 회사에서 확인할 것 | 각주 줄(「(주: 」로 시작하는 첫 줄부터 끝까지)을 본문과 나눈다. 규칙은 docparse가 각주를 주인 글 뒤에 줄을 바꿔 붙이는 모양에서 추론했다. 36건이 통과하는지 확인해야 한다 |
| 문서 적재·서식 보기 경로(13) | 일부 맞춤, 회사에서 확인할 것 | `read_hwp_view`·`build_rea_layout`가 rea 서식 형식 2의 키 구조로 결과를 낸다. 글줄을 묶는 단위, 그림 파일 이름 규칙 등은 추론이다. hwp 밖 형식은 경고를 남기고 오류를 낸다 |
| 깨진 hwp의 오류 code(5) | 맞춤 | 아는 확장자인데 파일 서명이 맞지 않으면 `parse_error`를 낸다 |
| 표 포착 결과(`tables`가 빔 등)(5) | 일부 맞춤 | `tables`를 채운다. `CellLook.height_pt`는 그려진 칸 높이라 docparse 값(원본에 저장된 칸 높이로 보임)과 뜻이 다르고, d01 「구분」 칸은 docengine 12.82, docparse 2.82다 |
| 문서 유형 양식 읽기(2), 청크 수(기대 4, 실제 9)(2), 그 밖(읽지 못하는 형식의 분류 1, 추출 경고 수 1) | 그대로, 회사에서 확인할 것 | 원인 시험을 받지 못해 이 묶음에서 따로 맞추지 않았다. 청크 수는 compat-output의 표 청크 변경으로 달라질 수 있다. 미완성 호출과 빈 값 칸은 로거 `docparse.extractors.hwp.extract`에 경고를 남기므로 경고 수를 세는 시험의 값도 달라질 수 있다 |
| 수집 불가 202건(`Border`를 위치 인자로 만듦) | 맞춤, 회사에서 확인할 것 | `Border(kind, width_pt, color)`를 위치 인자로 만들 수 있다. 두 시험 파일이 수집되고 통과하는지 확인해야 한다 |

### 4절 지정한 다섯 곳

| 항목 | 처리 | 지금 상태 |
|---|---|---|
| 표 수·칸 수, 중첩 표 글을 바깥 칸에 넣지 않음 | 같음 | 바꾸지 않았다 |
| 머리말 안 표의 차례(d08, d09) | 맞춤 | `read_table_grid`가 머리말·각주 안 표를 원본 기록 위치 차례로 넣는다. d08 `0:27`, d09 `0:20`이 첫 표다 |
| 표의 `source_paragraph` | 맞춤, 회사에서 확인할 것 | 캡션 기록 다음의 TABLE 기록을 쓴다(d01 `0:75`, d02 `0:29`). 31건 전체에서 맞는지는 확인하지 못했다 |
| 각주 문단의 `source_paragraph`(d01 `0:54` 대 `0:60`) | 맞춤 | 각주 줄은 주인 기록을 쓴다 |
| 같은 글이 여러 번 나오는 문단의 위치 | 그대로 | 어느 쪽 값이 다른지 보고서에 없다 |
| 칸 글: 목차 채움선, 사용자 정의 영역 글자 | 그대로 | 원본에 없는 글자를 만들지 않으려고 맞추지 않았다 |
| 칸 글: 칸 첫머리 빈 줄, 칸 안 각주 | 맞춤 | 빈 문단도 칸 글의 빈 줄로 남기고, 칸 안 각주는 참조 표지와 각주 줄을 칸 글에 넣는다 |
| 빈 문단만 있는 칸(`"\n"`) | 맞춤 | 위 칸 글 규칙과 같다 |
| `render_text` 머리 행 구분 줄, 칸 안 이어진 공백 | 맞춤 | 구분 줄을 내고, `render_text`와 청크 칸의 이어진 공백을 하나로 줄인다. 요소의 칸 글은 원본 그대로다 |
| markdown 청크의 병합 칸 표 | 맞춤, 회사에서 확인할 것 | HTML 표 대신 파이프 표로 낸다. 덮인 자리를 빈 칸으로 두는 것은 추론이다. 데이터 행이 하나도 머리 행과 함께 청크 상한에 들어가지 않는 긴 표를 나눌 때 머리 행이 빠지던 결함을 고쳤다 |
| plain 청크의 문단 사이 빈 줄 | 맞춤 | 빈 줄을 지운다 |
| 표 캡션(표 앞 문단, 자동 번호), 표 위 단위 줄 | 맞춤 | 표 캡션을 표 바로 앞 문단으로 내고 원본 자동 번호를 채운다(d12 「표 1 자료형」). 단위 줄도 같은 규칙을 따른다 |
| 그림 캡션 | 같음, 번호는 맞춤 | 그림 `caption` 칸에 두고 번호를 채운다 |
| 각주 자리, 본문 안 참조 번호, 미주 번호 모양 | 맞춤 | 주인이 문단이면 주인 글 안 줄바꿈 뒤에, 주인이 제목이면 제목 바로 뒤 문단으로 낸다. 참조 표지를 원본 위치에 넣고, 미주는 앞·뒤 장식 문자를 쓴다(d09 「문1）」) |
| d10의 「(주:」 개수(210 대 274) | 그대로, 회사에서 확인할 것 | 원본 각주 274개를 모두 낸다. 각주를 버리는 쪽으로 맞추지 않았다 |
| 수식 자리 | 맞춤 | 원본 수식 컨트롤의 글자 위치에 넣는다 |
| d01 제목 단계 | 맞춤 | 제목 셋 모두 1단계이고 문서 제목 줄은 문단이다. 「※ 연금 재정 전망1)」은 제목이다 |
| 31건 제목 수·단계, 제목 0개 문서 7건 | 일부 맞춤, 회사에서 확인할 것 | 호환 계층 전용 제목 판정이 기호·번호 머리 줄과 약한 제목을 올리고 단계를 깊이 차례로 다시 매긴다. 공개 표본이 있는 회사 13건에서 호환 계층 제목은 477개다(docengine 자체 판정은 428개). docparse의 규칙과 같은지는 확인하지 못했다 |
| 절 경로 규칙(제목 요소 자신) | 맞춤 | 요소 경로에서 제목 자신을 뺀다. `recompute_section_paths`도 같은 규칙이다. 청크 경로는 두 쪽 모두 제목 자신을 넣는다 |

### 5절 그 밖에 드러난 차이

| 항목 | 처리 | 지금 상태 |
|---|---|---|
| 쪽이 채워진 청크(30% 대 99.9%) | 그대로, 회사에서 확인할 것 | docparse가 어느 요소에 쪽을 두는지 알 수 없다 |
| 요소 수, 선 없는 표를 문단으로 풂(표 1,051 대 1,685) | 그대로, 회사에서 확인할 것 | 「선 없는 표」의 판정 규칙과 푼 문단의 차례를 모른다 |
| 글자 다중집합 | 일부 맞춤 | 참조 표지·캡션 번호는 넣었다. 목차 채움선과 사용자 정의 영역 글자는 위처럼 맞추지 않았다 |
| 그림 요소 수(563 대 483) | 그대로, 회사에서 확인할 것 | 원인을 모른다 |

### 3차 대조에서 볼 출력 변화 요약

- 시그니처: frozen 세 클래스와 `Border` 위치 인자를 맞춰 2차 추출 JSON 기준 30개가 모두 맞는다.
- 새로 결과를 내는 호출: `read_table_grid`의 `tables`, `read_hwp_view`, `build_rea_layout`, `render_rea_page_html`, `extractor_for`(hwp), `read_grade_signals`, `read_table_shapes`, `write_okf`, `split_note_line`. 칸 서식 일부와 쪽 HTML 속성 일부는 빈 값이고, 그런 결과를 낼 때마다 경고를 남긴다.
- 아직 오류를 내는 호출: `release_orphan_cell_pictures`, `docparse.layout.Layout()`, `HwpExtractor`의 네 메서드, hwp 밖 형식의 `extractor_for`·`build_rea_layout`·`read_hwp_view`, 모르는 `text_style`.
- 요소 목록: 표 캡션은 표 앞 문단이고, 각주는 주인 글 안이나 제목 뒤 문단이다. 수식은 원본 자리에 있고, 머리말 표는 기록 위치 차례다. 표와 각주의 `source_paragraph`가 바뀌었다.
- 제목: 호환 계층 전용 판정으로 제목이 늘고 단계가 얕아졌다. 제목 요소 자신의 `section_path`는 비어 있다.
- 청크와 `render_text`: 파이프 표와 머리 행 구분 줄을 쓰고, 칸 안 공백을 줄인다. plain 청크는 문단 사이 빈 줄이 없다. 데이터 행이 머리 행과 함께 청크 상한에 들어가지 않는 표를 나눌 때도 머리 행이 빠지지 않는다.
- 깨진 hwp는 `parse_error`다.

## 회사에서 확인할 것 목록 점검

`docs/compat/mapping.md`의 「회사에서 확인할 것」이 세 노드의 항목을 모두 담는지 각 노드의 원래 목록과 대조했다.

| 노드 | 원래 목록 | 대응표 위치 |
|---|---|---|
| compat-output | 875b10e 대응표의 「회사에서 확인할 것」 10개(쪽, 선 없는 표, 그림 수, 표·그림 위치, 머리말 표 차례 값, 공백 칸, 병합 칸, 제목 뒤 각주, d10 각주 수, 번호 모양) | 「출력 모양과 기록 위치」 1~10번 그대로 |
| compat-calls | dcbd020 대응표의 「회사에서 확인할 것」 13개 | 「호출·표 서식·제목」 1~12번 그대로. 13번(제목 비교)은 compat-headings의 상세 항목으로 바꿨다 |
| compat-headings | b34be06 대응표 9번(제목 비교)과 `docs/mission/compat-headings.md`의 「회사에서 확인할 것」 4개 | 「호출·표 서식·제목」 13번과 그 아래 7개 세부 항목 |

compat-headings 기록이 가리키던 옛 절 이름(「회사에서 더 뽑아야 할 것」 9번)은 새 위치로 고쳤다.

## together2.md 대비 요약

| 묶음 | 낮아진 값 | 보고서(`data/bench` 아래) |
|---|---|---|
| 시험 | 없음(2,351 통과, 실패 0). 말뭉치 없는 경로와 계약 JSON 실행도 실패 0 | - |
| H1 548건 | 없음(문서 548건 값이 모두 같음) | `h1-together3-a90e5e7/report.json` |
| 오피스 112건 | TH-12 pptx 글자 원점 136 → 131, TH-10 글자 4개, TH-11 글줄 5개, TH-42 비율 0.9915671 → 0.9915651. 모두 흔들리는 문서 `numfmt.pptx`에서 왔고, 병합 전 코드도 같은 범위에서 흔들린다. UKGT 1건은 시간 초과로 다시 채점했다 | `office-together3-a90e5e7/report.json`, `report-ukgt-solo.json`, `office-ukgt-a90e5e7/` |
| ODL 200건 | 없음(예측 파일까지 같음) | `odl-together3-a90e5e7/odl.json` |
| md 본문 보존 | 없음(문서별 값과 문서별 청크 수까지 같음) | `md-understand_all-a90e5e7.out`, `md-bad-a90e5e7.json`, `titles-*-a90e5e7.jsonl` |
| 성능 TH-51·53 | TH-53 쪽 보기 생성 p95 0.0595~0.0616 → 0.0641~0.0665초. 병합 전 코드도 오늘 같은 범위(0.0625~0.0694초)이고 기준(0.3초) 안이다 | `perf-together3-a90e5e7*/perf.json` |
| 호환 계층 | 없음(노드 보고와 모두 같음) | `compat3/` |

## 측정하지 못한 것

- big_file(16,384쪽)은 H1 측정 안에서 다른 프로젝트 작업과 겹친 채 돌았다. 처리 시간 상한에는 걸리지 않았지만(그리기 235.6초) 한가한 기계에서 단독으로 다시 재지는 못했다. 그 시간대 내내 다른 작업이 돌았기 때문이다.
- 오피스는 기계가 한가할 때 다시 돌리지 못했다. `numfmt.pptx`는 단독 실행에서도 together2 값(재현율 0.868)에 이르지 않아, 다시 돌려도 TH-10이 together2 이상으로 나온다는 보장이 없다.
- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없어, 「맞춤」 항목이 회사 결과에서도 맞는지는 3차 대조에서 확인해야 한다.
