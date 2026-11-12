# docparse 호환 계층 대응표

이 문서는 호환 계층 `src/docparse/`가 요구사항 정의서 부록 B의 이름 30개와 로거 1개를 docengine의 어떤 기능에 잇는지 적는다. docparse 0.4.0(develop `80c5683`)과 agent-w(develop `bb014da4`)의 소스는 이 기계에 없다. 그래서 시그니처, 반환 형, 출력 형식은 하나도 대조하지 못했다. 이 표의 「확인하지 못한 것」은 모두 그 때문이다.

- 「동작」은 docengine 기능을 불러 실제로 결과를 낸다는 뜻이다. 다만 시그니처와 출력은 docengine 쪽 모양이며, docparse 0.4.0과 같은지는 확인하지 못했다. 그렇게 정한 부분은 「추측」이라고 적었다. 코드 주석에도 같은 내용을 적었다.
- 「오류」는 이름을 import할 수는 있지만, 부르거나 만들거나 값을 읽으면 `docparse._gap.CompatGapError`(`NotImplementedError`의 하위 클래스)가 난다는 뜻이다. 오류 문구에는 그 이름, 확인하지 못한 것, 확정에 필요한 자료가 들어 있다. 시그니처나 출력 형식을 지어내 맞춘 것처럼 보이게 하지 않으려고 이렇게 했다.
- 「추출 JSON」은 회사 기계에서 `tools/extract_docparse_contract.py`로 뽑은 파일이다(절차: `docs/compat/README.md`). 그 안의 `names`(이름마다 `signature`·`fields`·`members` 등), `constants`, `sample.calls`, `sample.shapes` 항목을 가리킨다.
- 호환 계층에는 엔진 기능을 새로 넣지 않는다(REQ-CMP-008). docengine에 없는 기능이 필요하면 아래 「docengine에 없는 기능」 절에 적는다.

기준일: 2026-11-12. 기준 커밋: `mission/compat-skeleton`.

## 이름별 대응

| 이름 | 대응하는 docengine 기능 | 지금 동작 | 확인하지 못한 것 | 확정에 필요한 자료 |
|---|---|---|---|---|
| `docparse.OUTPUT_VERSION` | `docengine.model.RESULT_VERSION`(document_model·page_model), `VIEW_OUTPUT_VERSION`이 후보다 | 오류: 키 `text`·`view`는 있고(정의서 부록 B), 값을 읽으면 오류가 난다 | 값과 형. agent-w가 이 값을 어디에 저장하고 무엇과 비교하는지. docengine 판을 어떻게 이을지 | docparse `meta.py`, 추출 JSON `constants`, agent-w에서 이 값을 비교하는 코드 |
| `docparse.TableGrid` | 표 요소(`Kind.TABLE`)의 `TableInfo`와 칸 요소의 `CellInfo` | 동작(추측 형): frozen dataclass로 필드는 `table_id`·`rows`·`cols`·`cells`(행×열 글, 병합 칸은 차지한 모든 위치에 반복)다 | 필드 이름과 형, 병합 칸 표기, 칸 위치를 원본 문단과 잇는 필드(REQ-CMP-004의 source_paragraph) | 추출 JSON `names`의 `fields`, `sample.shapes.read_table_grid`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `build_document`·`source_kind_of`가 낸다. `docparse.extractors.select.UnknownFormatError`와 같은 클래스다 | 기반 클래스(`DocumentParseError` 아래라고 추측), 생성자 인자 | 추출 JSON `names`의 `bases` |
| `docparse.build_document` | `docengine.api.parse` | 동작(추측 시그니처): 경로 하나를 받아 docengine 정본을 감싼 `OkfDocument`를 돌려준다. docengine `ParseError`는 `DocumentParseError` 계열로 옮겨 낸다 | 시그니처(옵션, bytes를 받는지), 반환 `OkfDocument`의 필드 | 추출 JSON `names`의 `signature`, `sample.calls.build_document`, `sample.shapes.build_document` |
| `docparse.chunk_document` | `docengine.api.chunk` | 동작: docengine 청크(필드 14개, `CHUNK_FIELDS`)를 그대로 돌려준다 | 시그니처와 옵션, docparse 청크 12칸과의 필드 대응(이름·형), 청크를 나누는 기준 | docparse `docs/chunk-schema.md`, 추출 JSON `sample.shapes.chunk_document` |
| `docparse.extractor_for` | 형식 엔진 고르기(`docengine.engines`의 등록부, 공개 API 아님) | 오류 | 시그니처, 돌려주는 추출기 객체의 형과 메서드 | docparse `extractors/`, 추출 JSON `sample.shapes.extractor_for` |
| `docparse.read_hwp_view` | `docengine.api.parse`와 `render_page`(쪽 보기)가 후보다 | 오류 | 시그니처, 반환 형(rea 서식 JSON인지 쪽 HTML인지 둘 다인지) | agent-w에서 이 이름을 부르는 곳, 추출 JSON `sample.shapes.read_hwp_view` |
| `docparse.read_table_grid` | 정본 표 요소를 격자로 펼친다(호환 계층 안의 변환) | 동작(추측 시그니처): `OkfDocument`를 받아 문서의 모든 표를 읽는 차례대로 `TableGrid` 목록으로 돌려준다 | 입력(문서·경로·표 요소 중 무엇인지), 반환 형(목록인지 하나인지), 표의 차례 | 추출 JSON `sample.calls.read_table_grid`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.write_okf` | `docengine.api.to_json`(정본 JSON이며 OKF 문서 JSON과 구조가 다르다) | 오류 | 시그니처, OKF 문서 JSON 구조 | docparse `docs/data-format.md`, 추출 JSON `sample.shapes.write_okf_file` |
| `docparse.document.Cell` | 칸 요소(`Kind.TABLE_CELL`)와 `CellInfo` | 오류: 만들면 오류가 난다 | 필드 이름과 형 | 추출 JSON `names`의 `fields`, agent-w에서 이 형을 쓰는 곳 |
| `docparse.document.Element` | `docengine.model.Element` | 오류: 만들면 오류가 난다 | 필드 이름과 형 | 추출 JSON `names`의 `fields`, docparse `docs/data-format.md` |
| `docparse.document.ElementKind` | `docengine.model.Kind` | 오류: 구성원이 없는 enum이며, 구성원을 읽으면 `CompatGapAttributeError`, 값으로 찾으면 오류가 난다 | 구성원 이름과 값 | 추출 JSON `names`의 `members` |
| `docparse.document.OkfDocument` | `docengine.model.Canonical` | 부분 동작: `build_document`가 돌려준다. 호환 계층 전용 `canonical` 속성만 있다. 생성자는 오류가 나고, 없는 속성을 읽으면 `AttributeError`를 상속한 `CompatGapAttributeError`가 난다 | 생성자, 필드 이름과 형, 메서드 | 추출 JSON `names`의 `fields`·`methods`, docparse `docs/data-format.md` |
| `docparse.document.Table` | 표 요소(`Kind.TABLE`)와 `TableInfo` | 오류: 만들면 오류가 난다 | 필드 이름과 형 | 추출 JSON `names`의 `fields`, agent-w에서 이 형을 쓰는 곳 |
| `docparse.outline.split_note_line` | 대응 없음(docengine은 각주·미주를 `NoteRef`와 따로 된 요소로 둔다) | 오류 | 시그니처, 반환 형, 주석 줄을 나누는 규칙 | docparse `outline.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.outline.release_orphan_cell_pictures` | 대응 없음 | 오류 | 시그니처, 반환 형, 제자리에서 고치는지 여부, 「주인 없는 칸 그림」의 정의 | docparse `outline.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.outline.recompute_section_paths` | docengine 청크의 `section_path` 계산(`docengine.understand.chunks`, 공개 함수 아님)이 후보다 | 오류 | 시그니처, 반환 형, section path 형식 | docparse `outline.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.layout.CellLook` | `CellInfo.borders`·`CellInfo.background` | 오류: 만들면 오류가 난다 | 필드 이름과 형(선 굵기 단위, 색 표기) | docparse `layout.py`, 추출 JSON `names`의 `fields`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.layout.TableLook` | `TableInfo`와 칸마다의 `CellInfo` | 오류: 만들면 오류가 난다 | 필드 이름과 형 | docparse `layout.py`, 추출 JSON `names`의 `fields`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.layout.cell_look_for` | 칸 요소의 `CellInfo` 조회 | 오류 | 시그니처, 입력(칸·표·쪽 중 무엇인지) | docparse `layout.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.render.render_text` | `docengine.api.to_markdown` | 동작(추측 형식): docengine md를 돌려준다. 머리에 YAML 메타데이터가 붙는다 | 시그니처와 옵션, 출력 형식(평문인지 md인지, 머리 메타데이터를 넣는지) | docparse `render.py`, 추출 JSON `sample.shapes.render_text`(형과 길이만) |
| `docparse.render_rea.build_rea_layout` | 정본 쪽 모델(`Canonical.pages`) | 오류 | 시그니처, rea 서식 JSON 형식 2의 구조 | docparse `render_rea.py`의 `REA_LAYOUT_FORMAT`, 추출 JSON `constants`·`sample.shapes.build_rea_layout` |
| `docparse.render_rea.render_rea_page_html` | `docengine.api.render_page(format="html")` | 동작(추측 시그니처): `build_document` 결과와 1부터 센 쪽 번호를 받아 docengine 쪽 HTML을 돌려준다. 저장된 rea 서식 JSON을 주면 오류가 난다 | 첫 인자의 형, 쪽 번호가 0부터인지 1부터인지, HTML 구조, `data-source-paragraph` 속성 형식(REQ-CMP-004) | 추출 JSON `sample.shapes.render_rea_page_html`(태그·속성 이름, 속성 값 모양) |
| `docparse.errors.DocumentParseError` | `docengine.errors.ParseError` | 동작: 호환 계층이 docengine `ParseError`를 옮겨 낸다. 원래 오류는 `__cause__`에 있다 | 기반 클래스, 생성자 인자, 속성(오류 코드 등) | 추출 JSON `names`의 `bases`·`signature` |
| `docparse.errors.VersionMismatchError` | `docengine.api.needs_reprocess`(오류를 내지 않고 참·거짓을 돌려준다) | 부분 동작: 클래스는 있으나 호환 계층은 이 오류를 내지 않는다 | 어떤 경우에 내는지, 기반 클래스 | docparse `errors.py`와 이 오류를 내는 곳 |
| `docparse.extractors.select.FormatNotInstalledError` | `ErrorCode.MISSING_COMPONENT` | 동작: 형식에 필요한 선택 설치 묶음이 없으면 `build_document`가 낸다 | 기반 클래스, 생성자 인자 | 추출 JSON `names`의 `bases` |
| `docparse.extractors.select.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `docparse.UnknownFormatError`와 같은 클래스다 | 기반 클래스, 생성자 인자 | 추출 JSON `names`의 `bases` |
| `docparse.extractors.select.source_kind_of` | `docengine.api.detect` | 동작(추측 반환): 경로를 받아 docengine `FormatCode` 값(`hwp5`, `hwpx`, `pdf` 등)을 돌려준다 | 시그니처(경로인지 bytes인지), 반환 값 표기(`hwp`인지 `hwp5`인지) | 추출 JSON `sample.shapes.source_kind_of`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.eval.hwp_source.read_grade_signals` | 대응 없음(`docengine.bench` 채점이 비슷한 일을 하지만 공개 API가 아니다) | 오류 | 시그니처, 반환 형, 「grade signal」의 정의 | docparse `eval/hwp_source.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.eval.hwp_source.read_table_shapes` | 표 요소의 `TableInfo`·`CellInfo`가 후보다 | 오류 | 시그니처, 반환 형, 표 모양 값의 구성 | docparse `eval/hwp_source.py`, agent-w에서 이 이름을 쓰는 곳 |
| `docparse.extractors.hwp.extract` | hwp5 엔진 `docengine.engines.hwp`(로거를 쓰지 않는다) | 부분 동작: 로거는 이 이름으로 있으나 아무 기록도 내지 않는다 | docparse가 낸 기록의 수준과 문구, agent-w가 무엇을 걸러 받는지 | docparse `extractors/hwp/extract.py`, agent-w에서 이 이름을 쓰는 곳 |

## 호출할 때 알아 둘 동작

- `OkfDocument`와 `ElementKind`에서 없는 속성을 읽으면 `CompatGapAttributeError`가 난다. 이 오류는 `CompatGapError`이면서 `AttributeError`이므로, agent-w의 `hasattr(document, "x")`는 `False`를, `getattr(document, "x", 기본값)`은 기본값을 돌려준다. 직접 읽으면 무엇을 확인하지 못했는지 알리는 문구가 나온다.
- `build_document`와 `source_kind_of`에 없는 경로를 주면 `DocumentParseError`가 아니라 `FileNotFoundError`가 난다. docparse 0.4.0이 이때 어떤 오류를 냈는지는 확인하지 못했다.

## docengine에 없는 기능

아래 기능은 docengine 공개 API에 없다. 호환 계층에서 새로 만들지 않았다(REQ-CMP-008). 계약을 확인한 뒤 docengine API로 넣을지 정해야 한다.

- OKF 문서 JSON 쓰기와 읽기(`write_okf`, `OkfDocument`의 필드). docengine에는 정본 JSON만 있다.
- rea 서식 JSON 형식 2 만들기(`build_rea_layout`)와, 저장된 형식 2 JSON에서 쪽 HTML 만들기(`render_rea_page_html`).
- docparse 0.4.0과 같은 `source_paragraph` 값(REQ-CMP-004). docengine hwp 요소의 원본 주소는 `s0.p12` 꼴(`docengine.model.address.hwp_paragraph`)이며, docparse 값과 같은 형식인지 확인하지 못했다.
- 개요 후처리 세 함수(`docparse.outline`)와 hwp 원본 평가 두 함수(`docparse.eval.hwp_source`).
- hwp 추출 기록(로거 `docparse.extractors.hwp.extract`). docengine hwp 엔진은 따로 된 작업 프로세스에서 돌고 로거를 쓰지 않는다.

## 확정하는 순서

1. 회사 기계에서 추출 JSON을 받아 `tools/check_compat.py signatures --reference-json <파일>`로 시그니처·필드·enum 구성원 차이를 본다(추출 JSON은 커밋하지 않고 저장소 밖에 둔다).
2. 차이가 난 이름마다 이 표의 「확인하지 못한 것」을 추출 JSON의 값으로 바꾸고, 호환 계층을 그 시그니처와 형식에 맞춘다.
3. 「오류」인 이름은 docparse 소스나 추출 JSON의 `sample.shapes`로 출력 형식을 확인한 뒤에 동작을 정한다.
