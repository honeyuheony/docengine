# mission-5 bigfile5 노드: 큰 문서 그리기 시간 줄이기

`mission/bigfile5`는 `feat/001-m0-m1-foundation`의 18f2f1f(네 번째 묶음까지 합친 커밋)에서 갈라진 브랜치다. H1 말뭉치의 가장 큰 문서 `h1:oss/hwplib/sample_hwp__big_file`(16,384쪽)은 그리기 시간이 예전 기계에서 234~236초, 이 기계에서 181초였고, 엔진 처리 시간 상한(240초, `src/docengine/engines/limits.py`)까지 여유가 적었다. 이 노드는 출력(정본 JSON, 쪽 SVG·HTML, markdown, 청크, docparse 호환 계층 출력)을 바이트 하나 바꾸지 않고 그 시간을 줄였다.

bench의 「그리기 시간」(`render_seconds`)은 `docengine.bench.docengine_runner`가 문서를 읽기 시작해 엔진 결과 레코드를 다 만들 때까지의 시간이다. hwp 문서에서는 `engines.hwp.convert`(rea-hwp 읽기·조판, 쪽마다 정본 쪽 옮기기, 요소 트리, 깨짐 신호), `bench.canonical_result.result_record`, `bench.phrases.phrase_records`가 이 구간에 든다. bench는 `--svg-dir`를 넘기지 않으므로 쪽 SVG·HTML 쓰기는 이 시간에 들지 않는다.

## 1. 시간이 어디서 쓰였나

### 단계별 시간

big_file 한 건을 프로파일 없이 처리하며, 단계 함수를 감싸 자식 단계 시간을 뺀 배타 시간을 측정했다(측정용 스크립트, 저장소에 넣지 않음). GC 시간은 그때 돌던 단계에 들어간다. 이 기계는 다른 작업자 셋과 같이 쓰므로 두 측정 모두 1분 부하가 높을 때(출발 6.6~6.9, 고친 뒤 6.6~11.5) 했다. 합계는 부하에 따라 흔들리지만 단계 사이의 비율은 그대로 읽을 수 있다. 가상환경은 Python 3.13.18이었다(3.3절의 단독 측정은 3.12.16).

| 단계 | 출발 18f2f1f(초) | 고친 뒤 81ec5ef(초) |
|---|---:|---:|
| rea-hwp 읽기(`HwpDocument.open`) | 1.74 | 1.82 |
| rea-hwp 조판(`render_pages`, 쪽 콜백 제외) | 66.28 | 53.09 |
| docengine 쪽 옮기기(`convert_page`) | **114.11** | 7.27 |
| docengine 요소 트리(쪽 사이에 앞서 만듦) | 14.42 | 9.89 |
| docengine 요소 트리(남은 부분·제목 올리기) | 2.73 | 2.31 |
| docengine 그림 OCR 검사(`PictureReader.read_page`) | 3.55 | 4.55 |
| docengine `anchors_of`·`freeze` | 4.24 | 3.54 |
| docengine 깨짐 신호(`page_signals`) | 13.40 | 10.51 |
| docengine 그 밖(`check_table_grids`·PUA·글 손실률·나머지) | 1.33 | 1.14 |
| bench `result_record` | 6.97 | 6.16 |
| bench `phrase_records`·`document_broken` | 1.95 | 1.73 |
| 합계 | **230.75** | **101.99** |

rea-hwp는 같은 판인데 조판 값이 66초에서 53초로 달라진 것은 부하 차이와, GC 전체 수집이 어느 단계 도중에 도는지가 달라졌기 때문으로 추론한다. 7ee3594는 bench 그리기 구간 밖의 글 층만 바꿨으므로 81ec5ef의 그리기 구간 시간은 7ee3594와 같은 코드의 시간이다.

### 프로파일로 찾은 원인

출발 커밋에서 cProfile로 같은 구간을 측정했다(387초, 프로파일 부담 포함).

| 원인 | 호출 | 시간 | 쪽 수와의 관계 |
|---|---:|---:|---|
| `pages._image_bytes`의 `base64.b64decode`: 쪽마다 같은 그림 data: 주소를 다시 풂 | 16,384 | 48.7초(C 함수) | 쪽마다 그림 크기만큼 |
| `pages._image_items`의 `hashlib.sha256`: 같은 그림 바이트의 해시를 쪽마다 다시 계산 | 16,384 | 27.8초(C 함수) | 쪽마다 그림 크기만큼 |
| `rea_hwp.render.svg.glyph_display`: 글자마다 그릴 글을 다시 고름 | 1,605,632 | 17.6초 | 글자 수 비례 |
| `document._text_runs`·`_same_style`의 `dataclasses.replace` | 3,407,872 | 약 16초 | 글자 모양 구간 수 비례 |
| rea-hwp `list.index`(`render/decor.py:215`, `render/layout.py:942`) | 32,767 | 15.7초 | **쪽 수의 제곱** |

C 함수로 쓴 두 몫(약 76초)은 프로파일 부담이 거의 붙지 않으므로 실제 시간에 가깝다고 추론했다. 이 두 몫이 쪽 옮기기 114초의 대부분이었다. rea-hwp는 그림마다 data: 주소 문자열을 한 번만 만들어(`render/objects.py`의 `image_cache`) 쪽마다 같은 문자열 객체를 넘기므로, docengine 쪽에서 주소별로 한 번만 풀면 된다.

### 쪽 수보다 빨리 느는 반복

- **docengine 글 층(`view/text_layer.py`)**: `text_layer`·`page_spans`·`model_page_text`는 쪽 하나를 부를 때마다 모든 쪽의 글자 조각 색인과 모든 요소의 구간을 다시 계산했다. 모든 쪽을 그리는 호출(docparse `read_hwp_view`, bench `--svg-dir`, 측정용 출력 비교)은 쪽 수의 제곱으로 느렸다. 415쪽 문서에서 출발 코드는 쪽 HTML 하나에 0.47초(앞 50쪽 23.51초)였고, 고친 코드는 415쪽 전부에 3.09초였다. 뷰 패키지(`package._spans_by_page`)는 이미 한 번에 나누고 있었다. bench 그리기 시간에는 들지 않는다.
- **rea-hwp 조판**: `DocumentLayout.next_column`(`render/layout.py:942`)과 `DecorLayout.section_def_of`(`render/decor.py:215`)가 쪽마다 `self.states.index(state)`로 모든 쪽 상태 목록에서 순서를 찾는다. 16,384쪽에서 15.7초(프로파일 기준)였다. 이 노드는 rea-hwp(cb266bb)를 고치지 않는다. 고칠 곳: `PageState`가 만들어질 때 자기 순서를 필드로 들고 다니게 하거나 `id(state)` → 순서 표를 두고, 위 두 곳과 같은 꼴로 순서를 찾는 다음 자리의 `states.index`를 그 값으로 바꾼다: `render/layout.py:785`·`render/layout.py:787`·`render/layout.py:2306`, `render/objects.py:485`·`render/objects.py:747`·`render/objects.py:769`, `render/decor.py:195`. 프로파일에서 15.7초를 차지한 것은 앞의 두 곳이고, 나머지 자리의 몫은 측정하지 않았다.

## 2. 바꾼 것

| 커밋 | 파일 | 내용 |
|---|---|---|
| 46cd174 | `src/docengine/engines/hwp/pages.py`, `engine.py` | 문서 단위 `DocumentCache`를 `convert_page`에 넘긴다. data: 주소 → (SHA-256, (바이트, media type))와 (글자, 글꼴 이름) → 그릴 글을 문서 한 건 동안 재사용한다. 캐시를 넘기지 않으면 쪽마다 새로 계산한다 |
| 81ec5ef | `src/docengine/engines/hwp/document.py` | `_text_runs`가 (서식, 시작, 끝)을 모았다가 `TextRun`을 끝에서 한 번 만든다. 이어 붙이는 조건(처음 서식과 새 서식이 같음)은 바뀌기 전 `_same_style`과 같다 |
| 7ee3594, 4c46778 | `src/docengine/view/text_layer.py` | 쪽 → (요소, 구간) 표를 같은 정본 객체에서 재사용한다. 마지막 정본의 약한 참조와 표를 한 칸에 두는 방식(`docengine.link._LatestIndex`와 같음)이다. view는 link를 import할 수 없어(REQ-NFR-060) 4c46778에서 text_layer 안에 따로 두었다. 구간 차례는 읽는 차례 그대로다 |

그릴 글을 (글자, 글꼴 이름)으로 재사용해도 되는 근거: `pages.py`가 부르는 `glyph_display(item, equation_fallback=True)`가 돌려주는 그릴 글은 수식 글꼴이면 `to_unicode(char)`, 옛 수식 글꼴이면 `char`, 그 밖에는 `display_text(char, font_family).replace("\u00ad", "-")`이고, 모두 `xml_safe`를 거친다. 글리프의 다른 필드는 그릴 글에 쓰이지 않는다.

쓰지 않은 방법:

- **GC 설정**: 고친 뒤에도 GC가 21초(전체 수집 18번에 17.8초)를 썼다. 젊은 세대 수집이 찾은 쓰레기는 48개뿐이었고, 비용은 커지는 힙 전체를 전체 수집이 거듭 순회하는 데서 나왔다. 변환 중에 전체 수집을 미루면(`gc.set_threshold(700, 10, 100000)`) 변환 중 GC가 약 4초로 줄었지만 최대 RSS가 3,383MB에서 3,902MB로 늘었다. TH-61(문서 하나 RSS 2GiB)을 더 나쁘게 만들므로 넣지 않았다.
- 출력이 바뀔 수 있는 최적화(좌표 반올림 방식, 항목 차례)는 시도하지 않았다.

## 3. 측정

### 3.1 출력이 바이트 단위로 같은가: H1 큰 문서

H1에서 쪽 수가 가장 많은 5건과, 쪽당 그리기가 가장 느린 1건(`issue2063_huge_cellbreak_table`, 162쪽)을 출발 커밋 18f2f1f와 7ee3594로 각각 변환해 출력마다 sha256을 비교했다(측정용 스크립트, 저장소에 넣지 않음). 출발 커밋은 `git archive 18f2f1f src`로 푼 폴더를 `PYTHONPATH` 앞에 두어 같은 가상환경(Python 3.13.18)에서 돌렸다. 고친 쪽은 7ee3594로 한 번, 그 전 작업 트리(글 층 표를 4c46778과 같은 방식으로 둔 코드)로 한 번 비교했고 두 번 모두 아래와 같았다.

비교한 출력: 정본 JSON(`api.to_json`에서 `engine_log.timings`만 뺌), markdown(기본값과 `furniture`·`anchors`·`comments`를 켠 것), 청크, docling 문서, 쪽 SVG, 쪽 HTML(글 층 포함), 모델 쪽 글(`model_page_text`), 뷰 패키지의 모든 파일(정본 제외), docparse `build_document`, docparse `read_hwp_view`(rea 서식 dict, 표 격자, 그림 파일).

| 문서 | 쪽 | 비교한 출력 수 | 같음 | 다름 | 한쪽에만 |
|---|---:|---:|---:|---:|---:|
| `sample_hwp__big_file` | 16,384 | 49,214 | 49,214 | 0 | 0 |
| `task2287__1342000_edu_curriculum_map` | 415 | 2,090 | 2,090 | 0 | 0 |
| `2025 행정업무운영 편람(최종)` | 384 | 2,233 | 2,233 | 0 | 0 |
| `task2070__…_2017년기준 시장구조조사` | 315 | 1,598 | 1,598 | 0 | 0 |
| `task1725__text_footnote_tail_overpagination` | 242 | 1,258 | 1,258 | 0 | 0 |
| `issue2063_huge_cellbreak_table` | 162 | 822 | 822 | 0 | 0 |

big_file은 출발 코드가 쪽 HTML 하나마다 문서 전체를 다시 계산해 모든 쪽을 비교할 수 없었다. 그래서 쪽 HTML·모델 쪽 글은 1~5쪽, 1,000의 배수 쪽, 마지막 5쪽(26쪽)만 비교했고, docparse `read_hwp_view`는 비교하지 못했다. 쪽 SVG 16,384쪽과 뷰 패키지 32,772파일(쪽 SVG·쪽 글 층·검색 색인 포함)은 모두 비교했다.

### 3.2 H1 548건

명령: `REA_HWP_CORPUS=<말뭉치 폴더> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-bigfile5-4c46778-py312`(4c46778, Python 3.12.16, 07:15~07:40, 1,492.9초). 같은 명령을 7ee3594와 Python 3.13.18로도 돌렸고(`data/bench/h1-bigfile5-7ee3594`, 1,527.5초) 아래 비교 결과와 임계 판정·잉크 값이 모두 같았다. 두 실행 모두 다른 작업자의 bench와 같은 시간에 돌았다.

| 비교 대상 | 문서별 채점 값 같음 | 다름 | 엔진 결과 파일 같음 | 다름 | 검사불가 |
|---|---:|---:|---:|---:|---:|
| together4 H1 실행(27f075d, 예전 기계) | 548 | 0 | 548 | 0 | 0 |
| 이 기계의 07eacd6(together4 최종 커밋) 재확인 | 548 | 0 | 548 | 0 | 0 |

- 문서별 채점 값은 보고서 `documents`의 문서 기록에서 `render_seconds`와 `seconds`만 빼고 비교했다. 엔진 결과 파일(`results/*.json`, 쪽마다 글자·상자·글 손실 기록)은 `render_seconds`와 `engine.python`(가상환경 경로)만 빼고 비교했다.
- 집계: 548건 중 통과 536, 실패 12, 검사불가 0으로 세 실행이 같다.
- 임계 판정 가운데 TH-14(쪽 SVG와 쪽 HTML의 잉크 F1 차, 브라우저로 그린다)만 07eacd6 재확인(fail 1.289)과 달랐다(pass 0.049518). 잉크 표본 10건만 출발 커밋 18f2f1f로 이 기계에서 다시 채점하니 TH-14가 0.049518로 같았고 잉크 문서별 값도 모두 같았다(`data/bench/ink10-base-18f2f1f-r2`, `data/bench/ink10-bigfile5-7ee3594`). 07eacd6 재확인 뒤 이 기계에 한글 글꼴 42개가 들어온 것이 차이의 원인이고, 이 노드의 변경과는 무관하다.
- 548건 그리기 시간 합계: 522.0초(07eacd6 재확인 585.9초, together4 660.2초). 다른 작업자의 부하가 있던 실행이라 합계 비교는 참고용이다. 이 실행 안에서 big_file 그리기는 91.7초였다.

### 3.3 big_file 단독 그리기 시간

together4와 같은 방식으로 H1 목록에서 big_file 한 줄만 뽑아 `pipeline.run_bench`에 넘겼다(측정용 스크립트, 저장소에 넣지 않음). 실행마다 새 출력 폴더를 썼고, 내 다른 무거운 실행과 겹치지 않게 하나씩 돌렸다. 이 기계는 다른 작업자 셋과 같이 쓰므로, 1분 부하가 3.0 아래로 120초 머문 뒤 시작했다(45분을 기다려도 그런 때가 없으면 그때 시작하고 부하를 적었다). 가상환경은 07eacd6 재확인과 같은 Python 3.12.16이다.

| 실행 | 커밋 | 시작 때 1분 부하 | 그리기(초) | 채점까지(초) | 채점 값 |
|---|---|---:|---:|---:|---|
| 출발 | 18f2f1f | 2.45 | 192.0 | 387.1 | 07eacd6 재확인과 같음 |
| 고친 뒤 1 | 4c46778 | 2.92(45분 기다린 뒤 시작) | 92.3 | 286.9 | 같음 |
| 고친 뒤 2 | 4c46778 | 2.44 | 92.9 | 286.9 | 같음 |
| 고친 뒤 3 | 4c46778 | 2.98 | 99.8 | 297.3 | 같음 |
| 칸 비우기를 더한 뒤 | b3e31b5 | 2.62 | 88.3 | 287.7 | 같음 |

4c46778의 세 번 모두 120초 아래다. 같은 기계, 비슷한 부하(시작 때 2.4~3.0)에서 출발 커밋보다 48~52% 줄었다. 정본이 죽을 때 표의 칸을 비우게 고친 b3e31b5도 한 번 측정했고(1분 부하가 3.0 아래로 120초 머물기까지 286초 기다림), 그리기 시간이 다시 늘지 않았다. 예전 기계 값(234~236초)과 비교하면 60% 안팎 줄었지만, 기계가 달라 이 비율은 참고용이다.

부하가 높을 때(1분 부하 5~10, Python 3.13.18 가상환경, 7ee3594) 같은 방식으로 세 번 측정한 값은 112.8초, 131.4초, 103.7초였다. 한 번은 120초를 넘었다. 같은 코드가 부하에 따라 30초 가까이 흔들리므로, 다른 무거운 작업과 겹치는 서비스 환경에서는 120초를 넘을 수 있다. 처리 시간 상한 240초까지는 두 배 가까운 여유가 있다.

### 3.4 고친 범위 밖에서 달라진 것

- 출력: 3.1절과 3.2절의 비교에서 바뀐 출력은 0건이다. docparse 호환 계층 출력도 3.1절의 6건에서 같다(big_file의 `read_hwp_view`는 비교하지 못함, 3.5절). 칸 비우기를 더한 b3e31b5는 그림이 많은 hwp 3건(`2025 행정업무운영 편람(최종)` 384쪽·그림 301개, `정책연구용역사업 중간진도보고서(…)` 215쪽·82개, `issue7333__aaaaaa` 50쪽·167개)에서 38b7884와 비교했다. 정본 JSON(`engine_log.timings` 제외)과 모든 쪽의 SVG·HTML(글 층 포함) 1,301개가 바이트로 같았다.
- 메모리: 문서 한 건 동안 그림 바이트와 해시를 들고 있는다. 그림 바이트는 원래 정본 그림 표(`images`)가 들고 있던 같은 객체라 늘지 않는다. 그릴 글 표는 (글자, 글꼴) 쌍 수만큼만 는다. 글 층 구간 표(`view/text_layer.py`의 `_latest_split`)는 마지막으로 부른 정본 하나의 표만 들고, 정본은 약한 참조로 가리킨다. 4c46778~38b7884에서는 정본 객체 자체는 해제되었지만, 표 값(요소 `Element`와 구간 `_Segment`)은 강한 참조로 남아 다음 정본을 그릴 때까지 정본만큼의 메모리를 들고 있었다. 같은 프로세스에서 `api.render_page(html)`이나 docparse 호환 계층의 `build_rea_layout`·`read_hwp_view`를 부르는 장기 실행 서비스에서는 문서 하나를 처리한 뒤에도 그 문서의 메모리가 남는다. d15e19f부터는 정본이 죽을 때 약한 참조의 콜백이 그 정본의 칸을 비우므로 표 값도 함께 해제된다. 연결 조회 색인(`link/__init__.py`의 `_LatestIndex`, `_elements`·`_runs`)은 출발 커밋 전부터 같은 문제가 있었고, d9a991a에서 같은 방법으로 고쳤다. 아래 표가 측정 결과다.

big_file을 convert하고 `text_layer(c, 1)`을 부른 뒤(「연결 조회」 줄은 `link._elements(c)`·`link._runs(c)`도 부름) `del c`와 `gc.collect()`를 하고, RSS와 `gc.get_objects()`에 남은 `Element`·`_Segment` 수를 셌다(측정용 스크립트, 저장소에 넣지 않음). 출발 커밋과 38b7884는 `git archive`로 푼 `src`를 `PYTHONPATH` 앞에 두어 같은 가상환경(Python 3.12.16)에서 돌렸다. 출력은 `data/bench/leak-bigfile5`에 있다.

| 커밋 | 부른 것 | 버리기 전 RSS(MB) | 버린 뒤 RSS(MB) | 버린 뒤 `Element` | 버린 뒤 `_Segment` |
|---|---|---:|---:|---:|---:|
| 18f2f1f(출발) | 글 층 | 2,191.3 | 286.0 | 0 | 0 |
| 18f2f1f(출발) | 글 층과 연결 조회 | 2,196.9 | 2,195.7 | 163,841 | 0 |
| 38b7884 | 글 층 | 2,188.9 | 2,188.0 | 131,072 | 458,752 |
| ebd0c93(고친 뒤) | 글 층 | 2,195.5 | 292.6 | 0 | 0 |
| ebd0c93(고친 뒤) | 글 층과 연결 조회 | 2,194.4 | 290.1 | 0 | 0 |

고친 뒤에는 정본을 버리면 RSS가 출발 커밋 수준으로 돌아오고, 두 표의 칸도 비어 있었다(`_latest_split`, `_elements._latest`, `_runs._latest`가 모두 `None`).
- 모든 쪽의 쪽 HTML을 만드는 호출(docparse `read_hwp_view`, bench `--svg-dir`)이 빨라졌다. 415쪽 문서의 쪽 HTML 시간은 1절 「쪽 수보다 빨리 느는 반복」에 적은 대로 줄었다.
- 시험: 전체 pytest는 4절에 적었다.

### 3.5 측정하지 못한 값

- big_file의 쪽 HTML·모델 쪽 글 16,384쪽 전부와 docparse `read_hwp_view`의 출발 커밋 출력: 출발 코드가 쪽마다 문서 전체를 다시 계산해 끝나지 않으므로 표본 26쪽만 비교했다.
- 부하가 1.5 아래인 상태의 단독 측정: 측정한 시간대(06:00~07:15)에 다른 작업자 셋의 실행으로 1분 부하가 그만큼 내려가지 않았다. 그래서 문턱을 3.0으로 두었다.

## 4. 시험

| 시험 | 확인하는 것 |
|---|---|
| `tests/unit/engines/test_hwp_page_cache.py::test_shared_cache_decodes_each_picture_and_glyph_text_once` | 세 쪽에 같은 그림과 같은 글자가 있을 때 그림 풀기와 그릴 글 고르기를 한 번씩만 한다 |
| `tests/unit/engines/test_hwp_page_cache.py::test_shared_cache_gives_the_same_pages_as_fresh_conversion` | 캐시를 나눠 쓴 쪽 모델·그림·뺀 항목이 캐시 없이 옮긴 결과와 같다 |
| `tests/unit/view/test_text_layer_split.py::test_split_is_built_once_per_canonical_object` | 같은 정본 객체에서는 글 층 구간 표를 다시 만들지 않는다 |
| `tests/unit/view/test_text_layer_split.py::test_split_does_not_keep_the_canonical_alive` | 글 층 구간 표가 정본 수명을 늘리지 않는다(약한 참조) |
| `tests/unit/view/test_text_layer_split.py::test_split_is_dropped_with_its_canonical` | 정본을 버리면 구간 표의 칸이 비고, 표에 있던 요소와 구간도 사라진다 |
| `tests/unit/test_link_index_reuse.py::test_index_is_dropped_with_its_canonical` | 정본을 버리면 연결 조회 색인의 칸이 비고, 색인에 있던 요소와 글자 조각도 사라진다 |
| `tests/unit/engines/test_hwp_page_cache.py::test_shared_cache_keeps_pictures_with_a_common_href_prefix_apart` | 앞 40자가 같은 서로 다른 PNG data: 주소 둘을 문서 캐시 하나로 옮겨도 쪽마다 새로 옮긴 결과와 같다 |
| `tests/unit/engines/test_hwp_page_cache.py::test_shared_cache_draws_the_same_char_per_font` | 같은 글자 「a」를 함초롬바탕과 Symbol로 쓴 두 쪽을 문서 캐시 하나로 옮겨도 쪽마다 새로 옮긴 결과와 같다 |
| `tests/unit/view/test_text_layer_split.py::test_sample_page_segments_match_per_page_rescan` | 표본 정본의 쪽 구간이 쪽마다 전체를 다시 계산한 결과(`_selected_segments`)와 같다 |
| `tests/unit/view/test_text_layer_split.py::test_every_page_segments_match_per_page_rescan` | 19쪽 H1 문서의 모든 쪽 구간이 쪽마다 다시 계산한 결과와 같다(말뭉치 필요) |

새 시험은 처음 실행부터 통과했으므로 핵심 로직을 일부러 깨서 실패하는지 보았다. `convert_page`가 받은 캐시를 버리게 하고 글 층 구간 표에서 1글자 구간을 빠뜨리게 하자 세 시험이 실패했다(캐시를 나눠 쓴 결과와 새로 옮긴 결과를 비교하는 시험과 표를 재사용하는지 보는 시험은 이 변경과 무관해 통과). 표의 약한 참조를 강한 참조로 바꾸자 수명 시험이 실패했다. 모두 되돌린 뒤 통과했다. 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.

검토에서 기존 시험이 잡지 못한 변이 둘을 찾아 시험 둘을 더했다. 두 변이를 pytest 플러그인으로 실행 중에 넣어(함수 소스에서 키 부분만 바꿔 같은 모듈에 다시 정의) 새 시험이 실패하는지 확인했다. 그림 캐시 키를 `image.href[:40]`으로 바꾼 변이는 그림 시험만, 그릴 글 캐시 키에서 글꼴을 뺀 변이는 글꼴 시험만 실패시켰다. 같은 쪽 안에서는 캐시 없이 옮기는 쪽도 쪽마다 캐시 하나를 쓰므로, 두 시험은 서로 다른 값을 서로 다른 쪽에 둔다. 정본을 버리는 두 시험은 콜백을 아무 일도 하지 않는 함수로 덮어쓰면(고치기 전 동작) 실패했다.

전체 pytest를 처음 돌린 가상환경은 Python 3.13.18이었고 3건이 실패했다. 1건은 7ee3594가 view에서 link를 import해 구성 요소 import 규칙(REQ-NFR-060)에 걸린 것이라 4c46778에서 고쳤다. 나머지 2건(`test_req_cmp_002_contract_signatures.py`)은 회사 계약 JSON의 형 이름 표기(`pathlib.Path`)와 3.13의 표기(`pathlib._local.Path`)가 달라서였고, 출발 커밋에서도 똑같이 실패했다. 07eacd6 재확인과 같은 Python 3.12.16으로 가상환경을 다시 만들자 통과했다.

칸 비우기와 시험 넷을 더한 b3e31b5에서 같은 Python 3.12.16 가상환경으로 전체 pytest를 다시 돌렸고 2,467건이 통과했다(21분 30초, `data/bench/pytest-leakfix-py312.log`). `uv run ruff check src tests`도 통과했다.
