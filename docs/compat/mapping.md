# docparse 호환 계층 대응표

이 문서는 호환 계층 `src/docparse/`가 요구사항 정의서 부록 B의 이름 30개와 로거 1개를 docengine의 어떤 기능에 잇는지 적는다. 사내 서비스 agent-w가 의존 판만 바꿔 docengine으로 넘어가는 것이 목표다. 기준 자료는 2026-11-12에 회사 기계에서 대조한 결과다.

- 추출 JSON: 회사 기계에서 `tools/extract_docparse_contract.py`로 docparse 0.4.0에서 뽑은 계약(시그니처, 데이터 클래스 필드, enum 구성원, 예외의 상위 클래스, 상수, `module_all`, 표본 출력 구조). 공개 저장소이므로 커밋하지 않는다. 계약을 기준으로 한 시험은 환경 변수 `DOCPARSE_CONTRACT_JSON`으로 파일 경로를 받고, 없으면 건너뛴다.
- 회사 보고서: 이름별 시그니처 차이, agent-w 시험 결과, 같은 hwp 31건의 출력 비교와 필드 대응표, 심층 리뷰. 이 문서에는 그 결론만 옮긴다.
- 근거 수준은 세 가지로 적는다. 「계약」은 추출 JSON의 `names`·`constants`에서 가져온 것, 「실측」은 회사 출력 비교나 이 저장소에서 실행해 확인한 것, 「추론」은 근거에서 짐작한 것이다. 추론한 동작은 코드 주석에도 같은 내용을 적었다.
- 호환 계층에는 엔진 기능을 새로 넣지 않는다(REQ-CMP-008). docengine에 없는 기능이 필요하면 아래 「docengine에 없는 기능」 절에 적는다.

기준일: 2026-11-12. 기준 branch: `mission/compat-contract`.

## 이름별 대응

「미완성」은 이름과 시그니처는 계약대로 있지만, 부르면 로거 `docparse.extractors.hwp.extract`에 WARNING을 남긴 뒤 `docparse._gap.CompatGapError`(`NotImplementedError`의 하위 클래스)를 낸다는 뜻이다. 오류 문구에는 그 이름, 확인하지 못한 것, 확정에 필요한 자료가 들어 있다.

| 이름 | 대응하는 docengine 기능 | 지금 동작 | 근거 | 확인하지 못한 것 |
|---|---|---|---|---|
| `docparse.OUTPUT_VERSION` | 없음(docengine 결과 판과 잇지 않았다) | 동작: `{"text": "0.3.4", "view": "0.3.5"}` | 계약(constants) | agent-w가 이 값과 docengine 결과 판을 함께 저장해야 하는지 |
| `docparse.TableGrid` | 표 요소의 `TableInfo`·`CellInfo` | 동작: dataclass `(elements: tuple[Element, ...], tables: dict[str, TableLook])`. 정의 모듈은 계약대로 `docparse.assemble`이다 | 계약 | 없음 |
| `docparse.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `UnsupportedFormatError → DocumentParseError → ValueError` 하위다. `docparse.extractors.select.UnknownFormatError`와 같은 클래스다 | 계약(bases) | 생성자 인자 |
| `docparse.build_document` | `docengine.api.parse`와 호환 계층의 OKF 변환기(`docparse._okf`) | 동작: `(path, role=Role.BODY, *, doc_id=None, image_dir=None)`. 요소 목록을 가진 `OkfDocument`를 돌려주고, `image_dir`를 주면 그림 파일을 그 폴더에 쓴다 | 계약(시그니처), 변환 규칙은 아래 절 | bytes를 받는지, 그림 파일 이름 규칙 |
| `docparse.chunk_document` | `docengine.api.chunk` | 동작: `(document, *, ceiling=1200, text_style="markdown")`이 `list[Chunk]`를 돌려준다. 청크 규칙은 아래 절 | 계약(시그니처), 청크 12칸은 표본 출력 | docparse가 청크를 나누는 기준, `text_style="plain"`의 실제 모양 |
| `docparse.extractor_for` | 없음 | 미완성: 시그니처 `(path, *, image_dir=None) -> Extractor`는 계약대로다 | 계약 | 돌려줄 `HwpExtractor`의 `strict`·`visible_tables` 값, 메서드 출력 |
| `docparse.read_hwp_view` | 없음(docengine 쪽 모델은 rea 서식 JSON 형식 2가 아니다) | 미완성: 시그니처 `(path, image_dir) -> tuple[dict, TableGrid]`는 계약대로다 | 계약 | 돌려주는 dict(rea 서식 JSON 형식 2)의 구조 |
| `docparse.read_table_grid` | `docengine.api.parse`와 OKF 변환기 | 부분 동작: `(path) -> TableGrid`. `elements`는 본문 요소 전체(표 칸 안의 중첩 표 포함)와 머리말·각주 안의 표다. 표는 표 띠로 나누지 않는다. `tables`는 비워 두고 WARNING을 남긴다 | 계약. 표 수·칸 수가 정본 전체와 같다는 것은 회사 실측이며, 이 branch에서도 d01~d12로 확인했다(아래) | `TableLook`을 채울 값 일부가 docengine에 없다(「docengine에 없는 기능」) |
| `docparse.write_okf` | 없음 | 미완성: 시그니처 `(chunks, out_dir, *, generated_at=None) -> list[Path]`는 계약대로다 | 계약 | 청크마다 쓰는 파일의 이름 규칙과 머리말 값 |
| `docparse.document.Cell` | 칸 요소(`Kind.TABLE_CELL`)와 `CellInfo` | 동작: dataclass `(text, start_row, start_col, row_span=1, col_span=1, emphasized=False)` | 계약 | `emphasized`를 정하는 규칙(호환 계층은 언제나 `False`) |
| `docparse.document.Element` | 정본 요소 트리를 평평하게 편 것 | 동작: dataclass 16칸. 값은 아래 변환 규칙 | 계약 | frozen 여부(계약 JSON에 없다. 호환 계층은 frozen이 아니다) |
| `docparse.document.ElementKind` | `docengine.model.Kind` 중 네 종류 | 동작: StrEnum `HEADING`·`PARAGRAPH`·`TABLE`·`IMAGE` | 계약 | 없음 |
| `docparse.document.OkfDocument` | `docengine.model.Canonical`에서 계산 | 동작: dataclass 7칸 `(source, source_kind, role, doc_id, elements, title, metadata)`. `dataclasses.replace`가 된다. `title`은 언제나 `None`이다 | 계약(필드, 표본 출력의 title은 NoneType) | frozen 여부, docparse가 `title`을 채우는 경우 |
| `docparse.document.Table` | 표 요소와 `TableInfo` | 동작: dataclass `(num_rows, num_cols, cells, ruled=None)` | 계약 | `ruled`를 정하는 규칙(호환 계층은 언제나 `None`) |
| `docparse.outline.split_note_line` | 없음 | 미완성: 시그니처 `(text: str) -> tuple[str, str]`는 계약대로다 | 계약 | 주석 줄을 어디서 둘로 나누는지 |
| `docparse.outline.release_orphan_cell_pictures` | 없음 | 미완성: 시그니처 `(elements) -> list[Element]`는 계약대로다 | 계약 | 「주인 없는 칸 그림」의 판정 |
| `docparse.outline.recompute_section_paths` | docengine 청크의 절 경로 규칙 | 동작: 받은 목록은 고치지 않고 `section_path`를 다시 계산한 새 목록을 돌려준다 | 계약(시그니처), 규칙은 추론 | docparse가 제목 자신을 경로에 넣는지 |
| `docparse.layout.CellLook` | `CellInfo.borders`·`background`, 칸 요소의 `anchors`·`runs` | 동작: dataclass 11칸. 호환 계층은 이 값을 만들지 않는다(`read_table_grid` 참고) | 계약 | 없음 |
| `docparse.layout.TableLook` | `TableInfo`와 칸마다의 `CellInfo` | 동작: dataclass `(cells: dict[tuple[int, int], CellLook])`. 열쇠는 칸의 (시작 행, 시작 열)이다 | 계약, 열쇠 뜻은 실측 | 없음 |
| `docparse.layout.cell_look_for` | 없음 | 동작: `(look, row, col, text)`로 `look.cells[(row, col)]`을 찾고 없으면 `None`을 돌려준다 | 계약(시그니처), 동작은 추론 | `text` 인자를 어디에 쓰는지(호환 계층은 쓰지 않는다) |
| `docparse.render.render_text` | 없음(docengine md는 YAML 머리와 이스케이프가 붙어 쓰지 않는다) | 동작: `(blocks: list[Element]) -> str`. 요소마다 한 줄, 표는 행마다 「\| 칸 \| 칸 \|」 한 줄이다. 문서를 그대로 주면 `TypeError`다 | 계약(시그니처), 줄 모양은 회사 출력 예에서 추론 | 병합 칸 표기, 그림 요소를 어떻게 쓰는지 |
| `docparse.render_rea.build_rea_layout` | 없음 | 미완성: 시그니처 `(source, image_dir, *, password=None) -> dict`는 계약대로다. `REA_LAYOUT_FORMAT`은 2다 | 계약 | rea 서식 JSON 형식 2의 구조 |
| `docparse.render_rea.render_rea_page_html` | 없음(`docengine.api.render_page`는 정본을 받는다) | 미완성: 시그니처 `(layout: dict, *, image_url=None) -> list[str]`는 계약대로다 | 계약 | 형식 2 dict를 읽는 방법, 쪽 HTML 구조, `image_url`이 받는 값 |
| `docparse.errors.DocumentParseError` | `docengine.errors.ParseError` | 동작: `ValueError` 하위, 클래스 속성 `code = "parse_error"`. 원래 오류는 `__cause__`에 있다 | 계약(bases), code는 회사 리뷰 | 생성자 인자 |
| `docparse.errors.VersionMismatchError` | 없음(`docengine.api.needs_reprocess`는 참·거짓을 돌려준다) | 부분 동작: `ValueError` 하위(`DocumentParseError` 아님), `__init__(found, minimum)`. 호환 계층은 이 오류를 내지 않는다 | 계약 | 어떤 경우에 내는지, code 값(호환 계층은 `version_mismatch`로 추론) |
| `docparse.extractors.select.FormatNotInstalledError` | `ErrorCode.MISSING_COMPONENT` | 동작: `UnknownFormatError` 하위다 | 계약(bases) | 생성자 인자 |
| `docparse.extractors.select.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `docparse.UnknownFormatError`와 같은 클래스다 | 계약(bases) | 생성자 인자 |
| `docparse.extractors.select.source_kind_of` | 없음(docengine `detect`는 파일 바이트를 읽는다) | 동작: 파일을 열지 않고 확장자만 보고 `hwp`·`pdf`·`pptx`·`xlsx`·`image`를 돌려준다. 모르는 확장자는 `UnknownFormatError`다 | 계약(시그니처), 값의 종류는 회사 리뷰, 확장자 목록은 추론 | `KNOWN_EXTENSIONS`의 실제 목록, hwpx·docx를 어떻게 다루는지 |
| `docparse.eval.hwp_source.read_grade_signals` | 없음 | 미완성: 시그니처 `(path) -> GradeSignals`는 계약대로다 | 계약, 반환 필드는 표본 출력 | 수식·중첩 표·글상자를 세는 범위 |
| `docparse.eval.hwp_source.read_table_shapes` | 없음 | 미완성: 시그니처 `(path) -> list[TableShape]`는 계약대로다 | 계약, 반환 필드는 표본 출력 | `merged_cells`를 세는 방법, `readable` 판정 |
| `docparse.extractors.hwp.extract` | 없음(docengine hwp 엔진은 따로 된 작업 프로세스에서 돌고 로거를 쓰지 않는다) | 부분 동작: 로거가 있고, 호환 계층의 미완성 호출과 `read_table_grid`의 빈 `tables`를 WARNING으로 남긴다. docparse 추출 경고는 내지 않는다 | 계약(loggers) | docparse가 남긴 기록의 수준과 문구 |

## 시그니처 대조 결과

회사 추출 JSON을 기준으로 `uv run python tools/check_compat.py signatures --reference-json <파일>`을 돌리면 이 branch에서 「통과 30, 결함 0, 검사불가 0」이 나온다(고치기 전에는 통과 5, 결함 25). 그래서 맞출 수 없어 남긴 결함은 없다.

- check_compat signatures는 종류·매개변수·반환 형·필드·enum 구성원 이름 말고도 상위 클래스(`bases`), 정의 모듈(`defined_in`), 매개변수 기본값의 값(`defaults`), enum 구성원의 값(`member_values`), 공개 메서드(`methods`), 예외의 `code` 속성, 데이터 클래스의 `frozen` 여부를 비교한다. 기준 JSON에 그 부분이 있을 때만 비교한다. 회사에서 받은 첫 추출 JSON(형식 `docparse-contract-2`)에는 `code`와 `frozen`이 없으므로, 그 둘은 다음 추출에서야 대조된다. 나머지는 첫 추출 JSON으로도 비교되며 차이가 없다.
- `check_compat.py shapes --reference-json <회사 JSON> --actual-json <호환 계층 JSON>`은 두 추출 JSON의 표본 출력 구조(`sample.shapes`)를 「데이터 클래스.필드」 위치마다 비교한다. 두 쪽 호출이 모두 성공한 항목만 비교하고, 실제 쪽에 기준에 없던 형이 나오거나 한쪽에만 있는 위치를 차이로 낸다. 회사 계약 JSON과, 호환 계층에서 d01을 표본으로 뽑은 JSON의 차이는 아래 「표본 출력 구조 비교」에 적었다.
- 계약에 있는 형 이름이 맞도록 정의 모듈도 계약을 따랐다. `TableGrid`는 `docparse.assemble`, `Chunk`는 `docparse.chunk.model`, `GradeSignals`는 `docparse.eval.grade`, `TableShape`는 `docparse.eval.tables`, `Extractor`는 `docparse.extractors`에 있다.
- 계약이 형 주석을 두지 않은 매개변수(`build_document`의 `path`·`image_dir` 등)는 호환 계층에서도 형 주석을 두지 않았다.

## 정본 → OKF 요소 변환

`build_document`는 docengine 정본 트리(요소 29종)를 docparse 요소 네 종류의 평평한 목록으로 바꾼다. 규칙은 회사 출력 비교의 필드 대응표를 따랐다.

| 칸 | 규칙 | 근거 |
|---|---|---|
| 요소 `kind` | 제목(`HEADING`)은 heading, 글이 있는 문단·목록 항목·인용·코드 블록·주인 없는 캡션은 paragraph, 표는 table, 그림은 image다. 글상자·도형은 안의 문단을 제자리에 펼친다. 글이 없는 문단은 내지 않는다 | 회사 필드 대응표(table_cell·text_box·caption은 docparse에서 칸 글·문단 글·caption으로 녹아 있다) |
| 요소 `reading_order` | 1부터 빈틈 없이 센다 | 회사 필드 대응표(docparse는 1부터 센다. 빈틈은 docparse 정규화에서 생긴다) |
| 요소 `section_path` | 제목은 자기 등급 이상의 열린 제목을 닫고 자신을 경로에 넣는다. docengine 청크와 같은 규칙이다 | 추론. hwp 제목은 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등)·문단 스타일 이름·뒷붙이 이름·문서 제목 조건으로도 판정하므로(기본값은 확신이 높은 강한 제목만, 개요 제목이 있는 문서는 개요만) 대부분의 hwp 문서에서 경로가 채워진다. 그래서 회사 d01의 「1. 중산층 이상 연금 줄어」도 docparse처럼 heading이 된다. 다만 등급은 docengine 2, docparse 1로 다르다 |
| 요소 `text` | 정본 요소 글 그대로다. 자동 번호 표지는 글에 넣지 않는다 | 실측(회사 d01: docparse도 자동 번호를 되살리지 않는다) |
| 요소 `level` | 제목 요소의 `heading.level` | 회사 필드 대응표 |
| 요소 `list_marker`·`list_level` | 목록 항목 정보의 `marker`, `depth + 1` | 회사 필드 대응표(list_level은 1부터, depth는 0부터). 자동 번호 표지까지 넣는지는 추론이다 |
| 요소 `table` | 행·열 수는 `TableInfo`, 칸은 `CellInfo`의 시작 위치·병합 범위와 칸 안 글(문단마다 줄바꿈)이다. 표 띠로 나누지 않는다. 칸 안의 중첩 표도 table 요소로 내며, 바깥 표의 칸 차례대로 바깥 표 뒤에 둔다. 중첩 표의 글과 표·그림에 붙은 캡션은 바깥 칸 글에 넣지 않아, 글자 하나는 요소 목록에 한 번만 나온다 | 표·칸 수는 회사 실측(read_table_grid의 표·칸 수가 docengine 정본 전체와 31건 모두 같았다). 같은 글을 두 번 넣지 않는 것도 회사 실측이다(중첩 표가 있는 문서를 포함한 23건에서 docparse 글자가 정본과 같았다). 중첩 표의 글을 바깥 칸이 아니라 중첩 표 요소 쪽에 두는 것과 중첩 표의 차례는 추론이다 |
| 요소 `page` | 요소 위치 근거의 가장 앞 쪽(1부터) | 회사 필드 대응표(docparse는 시작 쪽만 쓴다) |
| 요소 `caption` | 표·그림 바로 아래 캡션 요소의 글 | 회사 필드 대응표 |
| 요소 `image_path`·`image_error` | `image_dir`를 주면 그림 바이트를 `<그 폴더>/<그림 ref><확장자>`에 쓰고 경로를 적는다. 바이트를 찾지 못하면 `image_error`를 적는다 | 추론(파일 이름 규칙 미확인) |
| 요소 `table_cell` | 표 칸 안 그림의 (행, 열). 그림 요소는 표 바로 뒤에 둔다 | 회사 필드 대응표 |
| 요소 `unplaced`·`in_metadata` | 언제나 `False` | 회사 실측에서 31건 모두 0개였다(docparse 후처리에서 생긴다) |
| 요소 `source_paragraph` | rea-hwp `record_id`, 곧 「구역:BodyText 기록 순번」이다. 문단은 PARA_HEADER 기록, 표·그림은 그 컨트롤의 가장 앞 기록이다 | 문단은 실측(회사 d01의 `0:38`, `0:16`과 같다), 표·그림은 추론. 표 띠 번호(`:띠 첫 행`)는 표를 나누지 않으므로 붙지 않는다 |
| 수식 | `$` 한글 수식 문법 `$`로 감싸 주인 문단 글 끝에 붙인다. 칸·각주 안 수식도 같다 | 회사 출력 비교(docparse는 수식을 `$…$`로 글에 넣는다). docparse는 글 가운데 제자리에 넣지만 docengine 정본에는 그 위치가 없다 |
| 각주·미주 | 주인 문단 바로 뒤에 「(주: 번호) 글)」 문단으로 넣는다. 번호는 docengine md와 같이 문서 안 차례다. 본문 안 참조 번호는 넣지 않는다 | 회사 출력 비교(d01·d10의 docparse 글). 미주의 사용자 번호 모양(예: 문1））은 재현하지 못한다 |
| 머리말·꼬리말 | 요소로 내지 않고 `metadata`의 `머리말`·`꼬리말`에 글을 넣는다 | `머리말`은 실측(회사 d01의 docparse 값 「상공신문」과 같다), `꼬리말` 키는 추론 |
| 문서 `title`·`source`·`source_kind` | `None`, 받은 경로 문자열, hwp5는 `hwp`(나머지 형식은 docengine 형식 값) | `title`은 계약 표본 출력(NoneType). 회사 출력 비교의 「원본 이름 줄기」는 JSON 내보내기(document_to_json)의 값이라 객체 속성의 근거가 아니다. 나머지는 추론 |

source_paragraph는 docengine 공개 API에 없는 원본 기록 위치가 필요하다. 그래서 hwp5 문서는 호환 계층이 docengine hwp 엔진의 `TreeBuilder`(공개 API가 아님)로 요소 트리를 한 번 더 만들어 그 원본 위치 대응을 뒤집는다. 엔진 코드는 고치지 않았다. docengine에 원본 기록 위치를 내는 공개 API가 생기면 그것으로 바꾼다.

### 이 branch에서 측정한 값

2026-11-12에 공개 hwp 말뭉치 416건(`REA_HWP_CORPUS`의 `oss/rhwp` 361건, `public` 55건)을 한 건씩 `docengine.api.parse`와 `docparse.build_document`로 읽어 비교했다. 측정 스크립트는 저장소 밖에 두었고, 글자 비교는 시험 `tests/acceptance/test_req_cmp_004_text_once.py`와 같은 함수를 썼다. 정본 글자는 본문·각주의 숨지 않은 요소 글이고, OKF 글자는 요소 글·칸 글·캡션이다(머리말·꼬리말은 metadata로 가므로 양쪽에서 뺀다).

| 척도 | 값 |
|---|---|
| 읽은 문서 | 415/416. 실패 1건은 암호가 걸린 문서이며 docengine 자체가 `ENCRYPTED`를 낸다(호환 계층은 `EncryptedDocumentError`로 옮긴다) |
| 정본 글자 가운데 OKF에 없는 글자 | 0/4,093,265(공백 제외, 글자 다중집합 비교) |
| OKF에만 있는 글자 | 66,249. 근거 있는 표기의 개수와 정확히 같아 설명되지 않는 글자는 0이다: 각주·미주 1,171개의 「(주: 번호) …)」 표지 8,143자, 글이 있는 수식 29,053개(본문 9,896, 각주 19,157)를 감싼 `$` 58,106자 |
| 불변식을 어긴 문서 | 0/415 |
| table 요소 | 6,176(중첩 표 769 포함) |
| 청크(plain) | 9,015개, 1,200자 초과 0 |

`build_document` 시간은 `parse`의 합계 1.140배, 문서별 중앙값 1.039배였다(중첩 표를 낸 뒤 한 번 잰 값, 다른 작업이 함께 돌아 1분 부하가 5~8이던 때의 참고값).

이전 코드와 비교하면 다음과 같다. 096bd2f(중첩 표를 내지 않던 코드)는 OKF에만 있는 글자가 28,820자, 청크가 8,886개였다. 그때는 각주 안 수식에 `$`를 씌우지 않았고, 칸 안 그림의 캡션이 칸 글과 caption 칸에 두 번 들어갔다(그 캡션 글자 981자). fde9650(중첩 표를 내면서 그 글을 바깥 칸 글에도 넣던 코드)은 159,565자, 청크 9,165개였다. 지금은 중복이 없고, 096bd2f보다 청크가 129개 많은 것은 중첩 표가 따로 된 표 요소가 되었기 때문이다.

늘어난 시간은 hwp 엔진 요소 트리를 한 번 더 만드는 데(source_paragraph)와 변환에 든다. 이 측정은 정본 글을 잃지 않는지와 채움률을 본 것이고, docparse 출력과 같은지는 보지 않았다(docparse가 이 기계에 없다).

표 수와 칸 수는 회사 출력 비교에 쓴 공개 rhwp 표본 d01~d12에서 `read_table_grid`가 docengine 정본 전체(본문·머리말·각주, 중첩 표 포함)와 같다는 것을 시험(`tests/acceptance/test_req_cmp_004_table_grid.py`)으로 확인한다. 같은 시험이 병합 칸이 격자를 겹침 없이 덮는지도 본다. 중첩 표를 내지 않던 코드에서는 d02(52 대 55), d07(96 대 112), d08(17 대 19), d11(323 대 388)이 달랐다.

### 표본 출력 구조 비교

호환 계층에서 d01을 표본으로 뽑은 추출 JSON과 회사 추출 JSON을 `check_compat.py shapes`로 비교했다. 두 쪽 호출이 모두 성공한 항목만 비교되며, 차이는 다음과 같다. 이 밖의 차이가 나오면 `DOCPARSE_CONTRACT_JSON`을 준 시험이 실패한다.

| 위치 | 차이 | 이유 |
|---|---|---|
| `docparse.document.Element.caption`의 형 | 기준 NoneType / 호환 NoneType·str | 표본 문서 차이(d01 표에는 캡션이 있고 회사 표본에는 없었다) |
| `docparse.document.OkfDocument.metadata`의 값 | 기준에 없음 / 호환 str | 표본 문서 차이(d01에는 머리말이 있다) |
| `docparse.assemble.TableGrid.tables`와 그 아래 `docparse.layout`의 `TableLook`·`CellLook`·`Border`·`Run`·`ParagraphStyle` 필드(37개 위치) | 기준 있음 / 호환에 없음 | 미완성: `read_table_grid`가 `tables`를 비워 둔다 |

한쪽 호출이 실패해 비교하지 못한 항목은 `build_rea_layout`, `read_hwp_view`, `render_text`, `write_okf`(회사 쪽 후보 인자가 시그니처와 달랐음), `extractor_for`, `read_grade_signals`, `read_table_shapes`(호환 계층 미완성), `chunk_document_plain`(회사 JSON에 없는 새 항목)이다. 앞서 결함이었던 `OkfDocument.title`(기준 NoneType / 호환 str)은 이 비교로 드러난다.

## 청크

- `chunk_document`는 정본이 아니라 `document.elements`에서 청크를 만든다. OKF 요소를 docengine 요소로 되돌려 docengine `chunk`(맥락 머리 없이)를 부르고, 청크에 든 요소의 OKF 값으로 나머지 칸을 채운다. 그래서 agent-w가 `dataclasses.replace`로 고친 요소와 손으로 만든 문서도 그대로 나뉜다.
- 칸 대응: `source_name`은 `source`의 파일 이름, `source_kind`·`doc_id`는 문서 값, `role`은 문서 역할(`body` 등)이다. `heading_text`는 절 경로 끝이고 없으면 `None`, `section_path`는 tuple이다. `page_start`·`page_end`는 청크 요소 가운데 쪽을 모르는 요소가 하나라도 있으면 `None`(docparse 규칙, 회사 필드 대응표)이고, `reading_order_start`·`_end`는 요소 `reading_order`의 최솟값·최댓값이다.
- 그림은 캡션 글만 청크에 들어간다. docparse 청크가 그림을 어떻게 쓰는지 확인하지 못했다.
- `text_style="plain"`(agent-w가 임베딩용 글에 쓰는 값)은 docengine md에서 표기를 걷어 낸 글이다. 제목 표지(`#`)와 강조 표지(`**`), 백슬래시 이스케이프를 지우고, 표는 GFM 구분 줄을 빼고 HTML 표도 행마다 「\| 칸 \| 칸 \|」 한 줄로 바꾼다. docparse의 실제 plain 모양은 확인하지 못했고 이 규칙은 추론이다. 추출 스크립트가 다음 대조에서 `chunk_document(document, text_style="plain")`의 줄 구조(줄 수와 줄마다의 표지 문자만)를 뽑는다.
- `markdown`·`plain` 밖의 `text_style`은 미완성 호출로 처리한다.
- 확인하지 못한 docparse 청크 규칙: 하한 80자, `unplaced` 요소 처리, 청크를 나누는 기준.

## agent-w 호출 모양

회사 심층 리뷰 2.4절 표의 「agent-w가 부르는 모양」을 `tests/acceptance/test_req_cmp_005_agentw_call_shapes.py`의 시험 23개로 옮겼다(agent-w 코드와 파일 경로는 옮기지 않았다). 회사가 쓴 호출 스크립트는 받지 못해 23개의 묶음은 표에서 다시 짰다. 시험은 「docparse 0.4.0과 같은 결과인지」를 보므로, 고치기 전 코드는 이 시험에서 0개가 통과했다(회사 스크립트는 「호출이 끝났는지」를 세어 5개였다). 지금은 17개가 통과하고, 남은 6개는 이유를 단 strict xfail이다.

| 시험 | 남은 이유 |
|---|---|
| 07 표 서식을 `source_paragraph`로 찾는다 | `TableLook`을 채울 세로 정렬·자간·장평·문단 모양이 docengine 정본에 없다 |
| 08 `read_hwp_view(path, image_dir)` | rea 서식 JSON 형식 2의 구조를 모른다 |
| 11 `split_note_line(text)` | 주석 줄을 나누는 규칙을 모른다 |
| 12 `release_orphan_cell_pictures(elements)` | 주인 없는 칸 그림의 판정 규칙을 모른다 |
| 17 `build_rea_layout(path, image_dir)` | rea 서식 JSON 형식 2의 구조를 모른다 |
| 18 `"".join(render_rea_page_html(layout, image_url=…))` | rea 서식 JSON 형식 2의 구조를 모른다 |

`test_02`의 기대값은 docparse 0.4.0과 다르다. docparse는 `"0.4.0"`을 내지만 호환 계층은 아래 판 규칙을 따른다.

## 미완성 호출과 로그

agent-w는 서식 보기와 표 구조를 넓은 `except Exception`으로 받아 경고만 남기고 넘어간다(회사 리뷰의 D19). 그래서 미완성 호출은 오류를 내기 전에 로거 `docparse.extractors.hwp.extract`에 WARNING 「docparse 호환 계층의 미완성 호출: 이름(확인하지 못한 것: …)」을 남긴다. agent-w가 이 로거의 경고 수를 `parser_warnings`로 저장하므로, 미완성 호출이 불렸다는 사실이 저장된 값에도 남는다.

- 로그를 남기고 오류를 내는 호출: `extractor_for`, `read_hwp_view`, `write_okf`, `build_rea_layout`, `render_rea_page_html`, `split_note_line`, `release_orphan_cell_pictures`, `read_grade_signals`, `read_table_shapes`, `docparse.layout.Layout()`, `HwpExtractor`의 네 메서드, `chunk_document`의 모르는 `text_style`.
- 로그만 남기고 결과를 내는 호출: `read_table_grid`(표가 하나라도 있으면 `tables`를 비워 둔다는 WARNING).

## 30개 밖의 이름

| 이름 | 지금 동작 | 근거와 남은 일 |
|---|---|---|
| `importlib.metadata.version("docparse")` | `import docparse` 때 `docparse` 배포물 메타데이터를 등록해 `1.0.0.dev0+docengine.<docengine 판>`을 돌려준다. 진짜 docparse 배포물이 설치되어 있으면 등록하지 않는다 | 요구사항 정의서 본문 13절 첫 문단(「호환 계층은 docparse 이름의 1.x 판 패키지로 배포하고, agent-w는 의존 판만 바꿔 엔진으로 넘어간다」). 이 문장은 저장소 밖 정의서에 있고 `docs/spec/requirements.yaml`에는 없어, 지휘자가 전달한 것을 근거로 삼았다. 이 방식은 임시 수단이다. `docparse`를 import하기 전에는 답하지 않고 `pip show docparse`에도 나오지 않는다. agent-w는 이 값을 `parser_version`으로 저장하는데, 판을 비교하는 코드가 있는지는 확인하지 못했다 |
| `HwpExtractor`(`docparse.extractors.hwp`) | 키워드 전용 dataclass `(image_dir, strict, visible_tables)`. 네 메서드(`extract`, `extract_with_layout`, `header_footer`, `signals`)는 미완성이다 | 필드 이름과 메서드 시그니처는 표본 출력. 필드 순서·기본값과 메서드 출력은 확인하지 못했다. agent-w 시험이 `extract_with_layout`을 바꿔 끼우지만 호환 계층의 `read_table_grid`는 이 메서드를 쓰지 않는다 |
| `Border`(`docparse.layout`) | 키워드 전용 dataclass `(kind, width_pt, color)` | 필드 이름과 형은 표본 출력. 순서와 기본값은 확인하지 못했다 |
| `Run`·`ParagraphStyle`(`docparse.layout`) | 키워드 전용 dataclass(표본 출력의 필드 12칸·8칸) | 같다 |
| `Layout`(`docparse.layout`) | 만들면 미완성 호출이 된다 | 필드를 모른다 |
| `docparse.errors`의 `UnsupportedFormatError` | `DocumentParseError` 하위, `code = "unsupported_format"` | 상위 클래스는 계약(UnknownFormatError의 bases), code 짝은 추론 |
| `docparse.errors`의 `EncryptedDocumentError`·`DistributionDocumentError`·`DrmDocumentError`·`TextLossError` | `DocumentParseError` 하위, code는 `encrypted`·`distribution`·`drm`·`text_loss`. docengine `ENCRYPTED`만 `EncryptedDocumentError`로 옮긴다 | 이름은 계약(module_all), code 값은 회사 리뷰. 상위 클래스와 code 짝은 추론이다 |
| `Role`(`docparse.document`) | StrEnum `BODY="body"`, `ATTACHMENT="attachment"` | `BODY`는 계약(기본값), `attachment` 값은 회사 청크 대응표, 구성원 이름 `ATTACHMENT`는 추론 |
| `Chunk`(`docparse.chunk.model`) | 키워드 전용 dataclass(표본 출력의 12칸) | 필드 순서와 기본값은 확인하지 못했다 |
| `docparse.eval.grade.GradeSignals`·`docparse.eval.tables.TableShape` | 키워드 전용 dataclass(표본 출력의 필드) | 같다 |
| `NOTE_OPEN`·`NOTE_CLOSE`(`docparse.outline`) | `"(주: "`, `")"` | 추론(회사 출력 예의 각주 줄 모양) |

## 회사에서 더 뽑아야 할 것

`tools/extract_docparse_contract.py`를 이 branch 판으로 바꿔 `--sample`과 함께 다시 돌리면 아래 가운데 앞의 여섯은 JSON에 들어온다. 출력은 키 이름과 형, 줄의 표지 문자만 남고 글은 남지 않는다.

1. 예외 클래스의 `code` 속성(허용 모양 그대로). 클래스와 code 값의 짝을 확정한다.
2. 데이터 클래스의 `frozen` 여부.
3. `read_hwp_view(path, image_dir)`와 `build_rea_layout(path, image_dir)`가 돌려주는 rea 서식 JSON 형식 2의 키 구조(글줄의 `paragraph` 값은 모양만).
4. `render_rea_page_html(layout, image_url=…)`의 쪽 수와 태그·속성 이름, `data-source-paragraph` 값 모양.
5. `write_okf(chunks, out_dir)`가 쓴 파일 수, 확장자, 머리말 키, 본문 줄 구조.
6. `render_text(document.elements)`와 `chunk_document(document, text_style="plain")`의 줄 구조(줄 수, 표가 어떤 구분자로 나오는지).
7. 스크립트가 아직 뽑지 않는 것: `module_all`에 이름만 있는 `docparse.layout`의 `Gradient`·`ImageLook`·`runs_for`, `docparse.outline`의 `flatten_grid`·`flatten_layout_text`·`gather_text`·`normalize`·`resolve_heading_levels`·`structure_lists`, `docparse.render`의 `KEY_LINE`·`MERGE_NOTE`·`TEXT_BETWEEN`·`render_md`, `docparse.render_rea`의 `ReaPage`·`render_rea_pages`, `docparse.extractors.select.KNOWN_EXTENSIONS`, `docparse.layout.Layout`의 필드. 이 이름들은 호환 계층에 만들지 않았다.
8. 확인할 규칙: docparse가 `OkfDocument.title`을 채우는 경우, 중첩 표의 차례와 중첩 표 글을 어느 쪽(바깥 칸·중첩 표)에 두는지, `split_note_line`·`release_orphan_cell_pictures`의 규칙, `HwpExtractor`의 `strict`·`visible_tables` 기본값, docparse 청크의 하한 80자와 `unplaced` 처리, 표의 `source_paragraph`가 어느 기록인지.
9. 제목 비교: docparse가 문서마다 내는 제목 수와 등급, 청크의 절 경로를 docengine의 같은 값과 문서별로 비교한다. docengine은 확신이 낮은 제목(기호 줄 「□ …」, 글자 크기·굵기만으로 고른 줄)을 기본값에서 올리지 않으므로 docparse보다 제목이 적을 수 있다. 회사 d01처럼 같은 줄을 제목으로 내면서 등급이 다른 경우도 센다.

## docengine에 없는 기능

아래 기능은 docengine에 없다. 호환 계층에서 새로 만들지 않았다(REQ-CMP-008).

- `TableLook`·`CellLook`을 채울 칸 서식 가운데 세로 정렬, 글자 run의 자간·장평(docengine은 쪽 모델의 글자 조각에만 있다), 칸 문단 모양(`ParagraphStyle`). 선·채움·크기는 `CellInfo`와 요소 위치 근거에 있다.
- rea 서식 JSON 형식 2 만들기와, 저장된 형식 2 JSON에서 쪽 HTML 만들기.
- 원본 기록 위치(rea-hwp `record_id`)를 내는 공개 API. 지금은 엔진 내부 `TreeBuilder`를 다시 돌린다.
- docparse와 같은 hwp 제목 판정. docengine은 개요 수준 외에 번호 체계·문단 스타일 이름 등으로 자기 규칙을 두어 제목을 고르지만(`src/docengine/engines/hwp/headings.py`), docparse의 규칙과 같은지는 확인하지 못했다. 기호 체계 줄(「□」「■」 등)은 기본값에서 제목으로 올리지 않는다.
- 칸 선 기준으로 표를 나누는 동작(docparse 기본 출력의 표 띠, `Table.ruled`)과 OKF 개념 파일 쓰기(`write_okf`).
- 평문 청크. 호환 계층은 md에서 표기를 걷어 내는 추론 규칙으로 대신한다.

## 남은 일

- `docparse`라는 별도 배포물(1.x 판, docengine에 의존)을 만든다. 그러면 `import docparse` 전에도 `importlib.metadata.version("docparse")`가 답하고 설치 도구에도 보인다. 이 branch에서 고칠 수 있는 파일만으로는 두 번째 배포물을 만들 수 없어 남겼다.
- agent-w가 저장한 `parser_version`과 이 판이 어떻게 비교되는지 agent-w 쪽에서 확인한다.
- 위 「회사에서 더 뽑아야 할 것」을 받은 뒤 미완성 이름의 동작을 정한다.
