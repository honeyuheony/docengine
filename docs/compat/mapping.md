# docparse 호환 계층 대응표

이 문서는 호환 계층 `src/docparse/`가 요구사항 정의서 부록 B의 이름 30개와 로거 1개를 docengine의 어떤 기능에 잇는지 적는다. 사내 서비스 agent-w가 의존 판만 바꿔 docengine으로 넘어가는 것이 목표다. 기준 자료는 2026-11-12(1차)와 2026-11-13(2차)에 회사 기계에서 대조한 결과다.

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
| `docparse.TableGrid` | 표 요소의 `TableInfo`·`CellInfo` | 동작: frozen dataclass `(elements: tuple[Element, ...], tables: dict[str, TableLook])`. 정의 모듈은 계약대로 `docparse.assemble`이다 | 계약(필드, frozen) | 없음 |
| `docparse.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `UnsupportedFormatError → DocumentParseError → ValueError` 하위다. `docparse.extractors.select.UnknownFormatError`와 같은 클래스다 | 계약(bases) | 생성자 인자 |
| `docparse.build_document` | `docengine.api.parse`와 호환 계층의 OKF 변환기(`docparse._okf`) | 동작: `(path, role=Role.BODY, *, doc_id=None, image_dir=None)`. 요소 목록을 가진 `OkfDocument`를 돌려주고, `image_dir`를 주면 그림 파일을 그 폴더에 쓴다. 확장자가 아는 형식인데 내용의 서명이 맞지 않으면(빈 파일·임의 바이트인 `.hwp` 등) `DocumentParseError`(`parse_error`)이고, 모르는 확장자는 `UnknownFormatError`(`unsupported_format`)다 | 계약(시그니처), 변환 규칙은 아래 절. 깨진 hwp의 code는 2차 회사 대조(agent-w 시험 5건), 다른 아는 확장자는 추론 | bytes를 받는지, 그림 파일 이름 규칙, hwp 밖 아는 확장자의 깨진 파일에 docparse가 내는 code |
| `docparse.chunk_document` | `docengine.api.chunk` | 동작: `(document, *, ceiling=1200, text_style="markdown")`이 `list[Chunk]`를 돌려준다. 청크 규칙은 아래 절 | 계약(시그니처), 청크 12칸은 표본 출력 | docparse가 청크를 나누는 기준, `text_style="plain"`의 실제 모양 |
| `docparse.extractor_for` | 없음 | 부분 동작: hwp 이름이면 `HwpExtractor(image_dir=image_dir, strict=False, visible_tables=False)`를 돌려주고, 빈 값 칸 WARNING을 남긴다. 모르는 확장자는 `UnknownFormatError`, hwp 밖 아는 형식은 미완성이다. `HwpExtractor`의 메서드도 미완성이다 | 계약, 반환 필드와 형은 2차 표본 출력 | `strict`·`visible_tables`의 뜻과 값, hwp 밖 형식의 추출기, 메서드 출력 |
| `docparse.read_hwp_view` | `docengine.api.parse`, 쪽 모델(`docengine.view`), OKF 변환기 | 동작: 파일을 한 번 읽어 `(build_rea_layout과 같은 dict, read_table_grid와 같은 TableGrid)`를 돌려준다 | 계약, dict 구조는 2차 표본 출력 | 아래 「rea 서식 형식 2」의 확인하지 못한 것 |
| `docparse.read_table_grid` | `docengine.api.parse`와 OKF 변환기, 표 서식은 `docparse._table_look` | 동작: `(path) -> TableGrid`. `elements`는 본문 요소 전체(표 칸 안의 중첩 표 포함)와 머리말·각주 안의 표다. 표는 표 띠로 나누지 않는다. `tables`는 표 요소의 `source_paragraph` → `TableLook`이고, 값은 아래 「표 서식(TableLook)」이다. `source_paragraph`가 없는 표(hwp 밖 형식)는 `tables`에 넣지 못해 WARNING을 남긴다 | 계약. 표 수·칸 수가 정본 전체와 같다는 것은 회사 실측이며, 이 branch에서도 d01~d12로 확인했다(아래) | 세로 정렬·자간·문단 모양과 저장된 칸 높이가 docengine에 없다(「docengine에 없는 기능」) |
| `docparse.write_okf` | 없음 | 동작: 청크마다 머리말이 붙은 `.md` 파일 하나를 `out_dir`에 쓰고 경로 목록을 돌려준다. 머리말 키 10개는 2차 표본 출력 그대로이고, 본문은 청크 글이다. 아래 「OKF 파일」 참고 | 계약, 머리말 키는 2차 표본 출력 | 파일 이름 규칙, `type`·`description`·`tags`의 값, 본문 줄 구조(docparse 본문은 표본에서 50줄 가운데 빈 줄 24줄) |
| `docparse.document.Cell` | 칸 요소(`Kind.TABLE_CELL`)와 `CellInfo` | 동작: dataclass `(text, start_row, start_col, row_span=1, col_span=1, emphasized=False)` | 계약 | `emphasized`를 정하는 규칙(호환 계층은 언제나 `False`) |
| `docparse.document.Element` | 정본 요소 트리를 평평하게 편 것 | 동작: dataclass 16칸. 값은 아래 변환 규칙 | 계약 | frozen 여부(계약 JSON에 없다. 호환 계층은 frozen이 아니다) |
| `docparse.document.ElementKind` | `docengine.model.Kind` 중 네 종류 | 동작: StrEnum `HEADING`·`PARAGRAPH`·`TABLE`·`IMAGE` | 계약 | 없음 |
| `docparse.document.OkfDocument` | `docengine.model.Canonical`에서 계산 | 동작: dataclass 7칸 `(source, source_kind, role, doc_id, elements, title, metadata)`. `dataclasses.replace`가 된다. `title`은 언제나 `None`이다 | 계약(필드, 표본 출력의 title은 NoneType) | frozen 여부, docparse가 `title`을 채우는 경우 |
| `docparse.document.Table` | 표 요소와 `TableInfo` | 동작: dataclass `(num_rows, num_cols, cells, ruled=None)`. `build_document`(hwp5)는 칸 선으로 판정한 표와 표 조각에 `True`, 1행 배치용 틀에 `False`, 판정하지 못한 표에 `None`을 둔다. `read_table_grid`는 언제나 `None`이다 | 계약, `ruled` 값의 뜻은 3차 대조 | 아래 「선 없는 표」의 추론한 곳 |
| `docparse.outline.split_note_line` | 없음 | 동작: `(text) -> (앞, 각주 줄)`. 글의 마지막 줄 하나만 본다. 마지막 줄바꿈 뒤의 줄이 `NOTE_OPEN`(「(주: 」)으로 시작하고 `NOTE_CLOSE`(「)」)로 끝나면 (그 앞 전체, 그 줄)이고, 아니면 줄바꿈이 없는 글을 포함해 `(text, "")`다 | 계약(시그니처), 규칙은 3차 대조 4절(docparse 0.4.0 소스). 보고서의 입력 4가지와 같은 규칙으로 값이 정해지는 입력 7가지를 `tests/acceptance/test_req_cmp_005_outline_rules.py`가 본다 | 없음 |
| `docparse.outline.release_orphan_cell_pictures` | 없음 | 동작: 그림을 차례로 보며 앞선 그림들을 건너뛴 바로 앞 요소가 표가 아니면(또는 없으면) 그 그림의 `table_cell`을 비운 새 목록을 돌려준다. 받은 요소는 고치지 않는다. hwp5의 `build_document`는 docparse처럼 공용 정리 단계 끝(배치용 틀과 1열 표를 문단으로 편 뒤, 빈 문단을 빼기 직전)에 이 함수를 부른다(아래 「정리 단계의 차례」) | 계약(시그니처), 규칙과 부르는 자리는 3차 대조 부록 A 2.12 | docparse가 받은 요소를 고치는지(호환 계층은 새 목록) |
| `docparse.outline.recompute_section_paths` | `build_document` 요소와 같은 절 경로 규칙(아래 「요소 `section_path`」 행) | 동작: 받은 목록은 고치지 않고 `section_path`를 다시 계산한 새 목록을 돌려준다. 제목 요소 자신은 자기 경로에 넣지 않으므로 `build_document` 결과에 다시 적용해도 경로가 그대로다 | 계약(시그니처), 제목 자신을 빼는 규칙은 2차 대조 보고서 4절(docparse 요소 경로) | docparse의 이 함수가 요소 경로와 같은 규칙을 쓰는지 |
| `docparse.layout.CellLook` | 원본 칸·글자 모양 기록(rea-hwp), `CellInfo.background`, 칸 요소의 `runs` | 동작: frozen dataclass 11칸. `read_table_grid`가 채운다(아래 「표 서식(TableLook)」) | 계약(필드, frozen) | 없음 |
| `docparse.layout.TableLook` | `TableInfo`와 칸마다의 `CellInfo` | 동작: frozen dataclass `(cells: dict[tuple[int, int], CellLook])`. 열쇠는 칸의 (시작 행, 시작 열)이다 | 계약(필드, frozen), 열쇠 뜻은 실측 | 없음 |
| `docparse.layout.cell_look_for` | 없음 | 동작: `(look, row, col, text)`로 `look.cells[(row, col)]`을 찾고 없으면 `None`을 돌려준다 | 계약(시그니처), 동작은 추론 | `text` 인자를 어디에 쓰는지(호환 계층은 쓰지 않는다) |
| `docparse.render.render_text` | 없음(docengine md는 YAML 머리와 이스케이프가 붙어 쓰지 않는다) | 동작: `(blocks: list[Element]) -> str`. 요소마다 한 줄, 표는 행마다 「\| 칸 \| 칸 \|」 한 줄이다. 문서를 그대로 주면 `TypeError`다 | 계약(시그니처), 줄 모양은 회사 출력 예에서 추론 | 병합 칸 표기, 그림 요소를 어떻게 쓰는지 |
| `docparse.render_rea.build_rea_layout` | `docengine.api.parse`와 쪽 모델(`docengine.view.svg.page_svg`, `docengine.view.text_layer.text_layer`, 글자 조각) | 동작: hwp(hwp5)에서 rea 서식 형식 2 dict를 만든다(아래 「rea 서식 형식 2」). 그림은 `image_dir`에 파일로 쓴다. hwp 밖 형식은 미완성이다. `REA_LAYOUT_FORMAT`은 2다 | 계약, 키 구조는 2차 표본 출력 | 아래 「rea 서식 형식 2」 |
| `docparse.render_rea.render_rea_page_html` | 저장된 형식 2 dict(정본을 다시 읽지 않는다) | 동작: 쪽마다 HTML 한 개. 쪽 SVG 위에 투명 글줄 층(`<text data-source-paragraph=…>`)을 얹는다. `image_url`을 주면 쪽 SVG의 그림 `href`(그림 파일 이름)를 HTML 해제해 `image_url(이름)`에 넘기고 돌려받은 값으로 바꾼다. `data-band`·`data-end`는 내지 않고 빈 값 칸 WARNING을 남긴다 | 계약, 태그·속성 이름은 2차 표본 출력, `image_url` 규칙은 3차 대조 부록 A 2.3 | `data-band`·`data-end`의 뜻 |
| `docparse.errors.DocumentParseError` | `docengine.errors.ParseError` | 동작: `ValueError` 하위, 클래스 속성 `code = "parse_error"`. 원래 오류는 `__cause__`에 있다 | 계약(bases), code는 회사 리뷰 | 생성자 인자 |
| `docparse.errors.VersionMismatchError` | 없음(`docengine.api.needs_reprocess`는 참·거짓을 돌려준다) | 부분 동작: `ValueError` 하위(`DocumentParseError` 아님), `__init__(found, minimum)`. 호환 계층은 이 오류를 내지 않는다 | 계약 | 어떤 경우에 내는지, code 값(호환 계층은 `version_mismatch`로 추론) |
| `docparse.extractors.select.FormatNotInstalledError` | `ErrorCode.MISSING_COMPONENT` | 동작: `UnknownFormatError` 하위다 | 계약(bases) | 생성자 인자 |
| `docparse.extractors.select.UnknownFormatError` | `ErrorCode.UNSUPPORTED_FORMAT` | 동작: `docparse.UnknownFormatError`와 같은 클래스다 | 계약(bases) | 생성자 인자 |
| `docparse.extractors.select.source_kind_of` | 없음(docengine `detect`는 파일 바이트를 읽는다) | 동작: 파일을 열지 않고 확장자만 보고 `hwp`·`pdf`·`pptx`·`xlsx`·`image`를 돌려준다. 모르는 확장자는 `UnknownFormatError`다 | 계약(시그니처), 값의 종류는 회사 리뷰, 확장자 목록은 추론 | `KNOWN_EXTENSIONS`의 실제 목록, hwpx·docx를 어떻게 다루는지 |
| `docparse.eval.hwp_source.read_grade_signals` | 정본 요소 트리 | 동작: 본문·머리말·꼬리말·각주에서 숨지 않은 수식(`FORMULA`), 표 안의 표, 글상자(`TEXT_BOX`)를 센다 | 계약, 반환 필드는 표본 출력, 세는 범위는 추론 | docparse가 머리말·각주를 세는지, 중첩 표의 뜻(표 안 어디든인지, 칸 바로 아래만인지) |
| `docparse.eval.hwp_source.read_table_shapes` | `read_table_grid`의 표 요소 | 동작: `read_table_grid`의 표 차례대로 `TableShape(rows, cols, merged_cells, readable=False)`. `merged_cells`는 행이나 열을 둘 이상 덮는 칸 수다. 빈 값 칸 WARNING을 남긴다 | 계약, 반환 필드는 표본 출력, `merged_cells` 규칙은 추론 | `merged_cells`를 세는 방법, `readable`의 판정 규칙 |
| `docparse.extractors.hwp.extract` | 없음(docengine hwp 엔진은 따로 된 작업 프로세스에서 돌고 로거를 쓰지 않는다) | 부분 동작: 로거가 있고, 호환 계층의 미완성 호출과 빈 값 칸(아래 「빈 값으로 둔 칸」)을 WARNING으로 남긴다. docparse 추출 경고는 내지 않는다 | 계약(loggers) | docparse가 남긴 기록의 수준과 문구 |

## 시그니처 대조 결과

회사 2차 추출 JSON(2026-11-13, 형식 `docparse-contract-2`, 예외의 `code`와 데이터 클래스의 `frozen` 포함)을 기준으로 `uv run python tools/check_compat.py signatures --reference-json <파일>`을 돌리면 이 branch에서 「통과 30, 결함 0, 검사불가 0」이 나온다. 고치기 전에는 「통과 27, 결함 3」이었고, 결함 3건은 `TableGrid`·`CellLook`·`TableLook`이 frozen이 아니었던 것이다. 그래서 맞출 수 없어 남긴 결함은 없다.

- check_compat signatures는 종류·매개변수·반환 형·필드·enum 구성원 이름 말고도 상위 클래스(`bases`), 정의 모듈(`defined_in`), 매개변수 기본값의 값(`defaults`), enum 구성원의 값(`member_values`), 공개 메서드(`methods`), 예외의 `code` 속성, 데이터 클래스의 `frozen` 여부를 비교한다. 기준 JSON에 그 부분이 있을 때만 비교한다. 2차 JSON으로 예외의 code는 `DocumentParseError`가 `parse_error`, `UnknownFormatError`·`FormatNotInstalledError`가 `unsupported_format`, `VersionMismatchError`가 `version_mismatch`로 확정됐고 호환 계층과 같다.
- `check_compat.py shapes --reference-json <회사 JSON> --actual-json <호환 계층 JSON>`은 두 추출 JSON의 표본 출력 구조(`sample.shapes`)를 「데이터 클래스.필드」 위치마다 비교한다. 두 쪽 호출이 모두 성공한 항목만 비교하고, 실제 쪽에 기준에 없던 형이 나오거나 한쪽에만 있는 위치를 차이로 낸다. 결과는 아래 「표본 출력 구조 비교」에 적었다.
- 계약에 있는 형 이름이 맞도록 정의 모듈도 계약을 따랐다. `TableGrid`는 `docparse.assemble`, `Chunk`는 `docparse.chunk.model`, `GradeSignals`는 `docparse.eval.grade`, `TableShape`는 `docparse.eval.tables`, `Extractor`는 `docparse.extractors`에 있다.
- 계약이 형 주석을 두지 않은 매개변수(`build_document`의 `path`·`image_dir` 등)는 호환 계층에서도 형 주석을 두지 않았다.

## 정본 → OKF 요소 변환

`build_document`는 docengine 정본 트리(요소 29종)를 docparse 요소 네 종류의 평평한 목록으로 바꾼다. 규칙은 회사 출력 비교의 필드 대응표를 따랐다.

| 칸 | 규칙 | 근거 |
|---|---|---|
| 요소 `kind` | 제목(`HEADING`)은 heading, 글이 있는 문단·목록 항목·인용·코드 블록·주인 없는 캡션과 표 캡션은 paragraph, 표는 table, 그림은 image다. 글상자·도형은 안의 문단을 제자리에 펼친다. 글이 없는 문단은 내지 않는다 | 회사 필드 대응표(table_cell·text_box·caption은 docparse에서 칸 글·문단 글·caption으로 녹아 있다). 표 캡션을 문단으로 내는 것은 2차 대조 |
| 요소 `reading_order` | 1부터 빈틈 없이 센다 | 회사 필드 대응표(docparse는 1부터 센다. 빈틈은 docparse 정규화에서 생긴다) |
| 요소 `section_path` | 제목은 자기 등급 이상의 열린 제목을 닫는다. 제목 요소 자신의 경로에는 자신을 넣지 않고, 그 뒤 요소의 경로에는 넣는다. 청크의 `section_path`는 제목 자신을 포함한다 | 2차 대조(d12 「개요」의 docparse 경로는 [I. …파일 구조]). 호환 계층이 기호·번호 머리 줄에서 올린 제목에도 같은 규칙을 쓴다(d01 「※ 연금 재정 전망1)」 자신의 경로는 비어 있고, 바로 뒤 각주 문단의 경로는 그 제목이다). `docparse.outline.recompute_section_paths`는 아직 제목 자신을 넣는 옛 규칙(`section_paths`)이다 |
| 요소 `text` | 정본 요소 글에, 원본 hwp 기록에서 센 자리마다 표·그림·수식 캡션의 자동 번호(「표 1」), 수식 `$…$`, 각주·미주 참조 표지(「국가4)」 「문1）」)를 끼운다. 문단 자동 번호 표지는 글에 넣지 않는다 | 실측(회사 d01: docparse도 문단 자동 번호를 되살리지 않는다). 캡션 번호·참조 표지·수식 자리는 2차 대조. 자리는 hwp5만 센다 |
| 요소 `kind`·`level`(hwp 제목) | hwp5 문서는 호환 계층 전용 판정(`src/docparse/_headings.py`)으로 제목과 단계를 정한다. 제목은 두 갈래다. 첫째, 문단 스타일 이름: `개요 N`·`heading N`·`outline N`은 N단계, `Title`은 1단계, 이름에 「제목」이 든 그 밖의 스타일은 제목이되 `부제목`·`표 제목`·`그림 제목`·`차례 제목`은 아니며, 「첫번째」가 들면 1단계, 「두번째」가 들면 2단계다. 문단이 놓인 자리는 보지 않아 글상자 안도 같고, 표 칸 안 문단은 제목이 아니다. 둘째, 개조식 번호·기호 줄의 형제 묶음: 과반이 제목처럼 읽히고(40글자 이하, 쌍점 없음, 마침표·「다」「음」「함」「임」으로 끝나지 않음), 항목 과반에 딸린 내용이 있으며, 부모 묶음이 제목으로 올라가 있으면 묶음 전체를 올린다. 「※」와 * 계열 줄은 묶음 항목이 아니므로 「※」 줄은 스타일이 제목일 때만 제목이다. 기본값에서는 엔진의 제목 판정(약한 제목·겉모양)을 쓰지 않는다(켜는 방법은 아래 「엔진 제목 선택지」). 보고서에 없는 갈래(스타일 제목 40글자 상한, 단계 없는 스타일 제목은 1단계, 묶음·부모를 정하는 방법, 번호 다시 시작, 기호 차례, 목차 줄을 알아보는 방법)는 추론이고 근거와 측정은 docs/mission/compat-headings.md에 있다. 스타일 제목은 요소를 내기 전에 정하고 개조식 묶음은 완성된 요소 목록에서 올린다(원본 기록 위치가 없는 문단도 대상). 그래서 각주 자리(「각주·미주」 행)는 스타일 제목이면 제목 뒤 문단이고, 올린 묶음 제목이면 끝의 각주 줄을 떼어 같은 기록 위치의 바로 뒤 문단으로 둔다. hwp가 아닌 문서는 정본의 `heading.level` 그대로다. docengine 자체 출력(정본·md·청크)은 바뀌지 않는다 | 3차 대조(docparse 0.4.0의 스타일 이름 규칙, 개조식 묶음 승격 조건, 「※」 줄 규칙, d01·d03·d04·d09·d10·d11·d27의 예). 줄마다의 근거·추론 구분과 회사 13건 측정은 docs/mission/compat-headings.md |
| 요소 `list_marker`·`list_level` | 목록 항목 정보의 `marker`, `depth + 1` | 회사 필드 대응표(list_level은 1부터, depth는 0부터). 자동 번호 표지까지 넣는지는 추론이다 |
| 요소 `table` | 행·열 수는 `TableInfo`, 칸은 `CellInfo`의 시작 위치·병합 범위와 칸 안 글이다. 칸 글은 칸 문단마다 한 줄이고, 빈 문단과 공백 글자뿐인 문단은 빈 줄로 남긴다(빈 문단 둘만 있는 칸은 `"\n"`, 문단 하나뿐인 빈 칸은 `""`). 칸 안 각주는 「(주: …)」 줄을 만들지 않고, 참조 문단 줄 뒤에 각주 안 문단 글을 표지 없이 한 줄씩 넣는다(글이 빈 각주 문단은 넣지 않는다). 참조 문단 줄의 본문 참조 표지는 남긴다. 칸 안의 중첩 표도 table 요소로 낸다. 중첩 표의 글과 표·그림 캡션은 바깥 칸 글에 넣지 않아, 글자 하나는 요소 목록에 한 번만 나온다. hwp5의 `build_document`는 칸 선으로 표를 나누고 선 없는 행을 문단으로 풀며, 칸 안 1×1 상자의 글을 바깥 칸 글로 넣는다(아래 「선 없는 표」). `read_table_grid`는 파일 격자 그대로이고 중첩 표를 바깥 표의 칸 차례대로 바깥 표 뒤에 둔다 | 표·칸 수와 중첩 표 글의 자리는 회사 실측(1·2차). 빈 문단 줄은 2차 대조, 칸 안 각주 글은 3차 대조 부록 A 1.9. 기본 출력의 표 나누기와 중첩 차례는 3차 대조. 칸 글에 본문 참조 표지를 남기는 것은 추론이다 |
| 요소 `page` | 요소 위치 근거의 가장 앞 쪽(1부터) | 회사 필드 대응표(docparse는 시작 쪽만 쓴다) |
| 요소 `caption` | 그림 캡션의 글(자동 번호를 채운다). 표는 언제나 `None`이고, 표 캡션(표 위 단위 줄 포함)은 표 바로 앞 paragraph 요소다 | 2차 대조(docparse는 캡션이 있는 표 0개, d12 「표 1 자료형」 「그림 43 레코드 구조」) |
| 요소 `image_path`·`image_error` | `image_dir`를 주면 그림 바이트를 `<그 폴더>/<그림 ref><확장자>`에 쓰고 경로를 적는다. 바이트를 찾지 못하면 `image_error`를 적는다 | 추론(파일 이름 규칙 미확인) |
| 요소 `table_cell` | 표 칸 안 그림의 (행, 열). 그림 요소는 표 바로 뒤에 둔다. 표 조각의 그림은 조각 안 행 번호이고, 배치용 틀의 그림은 틀 안 자리(행 0)다. 공용 정리 단계 끝의 `release_orphan_cell_pictures`가 앞선 그림을 건너뛴 바로 앞 요소가 표가 아닌 그림(틀이나 1열 표가 문단으로 펴진 뒤의 그림)의 칸 자리를 비운다. 칸 하나뿐인 선 없는 행에서 칸 안 차례대로 푼 그림은 처음부터 `None`이다 | 회사 필드 대응표, 비우는 규칙과 자리는 3차 대조 부록 A 2.12. 조각·틀 안 행 번호와 1칸 행 그림의 `None`은 추론(아래 「선 없는 표」) |
| 요소 `unplaced`·`in_metadata` | 언제나 `False` | 회사 실측에서 31건 모두 0개였다(docparse 후처리에서 생긴다) |
| 요소 `source_paragraph` | rea-hwp `record_id`, 곧 「구역:BodyText 기록 순번」이다. 문단은 PARA_HEADER 기록, 표는 캡션 기록 다음의 TABLE 기록, 그림은 그 컨트롤의 가장 앞 기록이다. 주인 문단 밖에 따로 낸 각주 문단은 주인 문단의 기록이다 | 문단은 실측(회사 d01의 `0:38`, `0:16`). 표는 2차 대조 값과 같다(d01 `0:75`, d02 `0:29`, 머리말 표 d08 `0:27`, d09 `0:20`). 각주 문단은 d01 `0:54`와 같다. 그림은 추론. `build_document`의 표 조각은 표 번호에 「:원래 첫 행」을 붙이고, 선 없는 행에서 푼 문단과 배치용 틀은 `None`, 공용 정리 단계가 편 표의 문단은 원래 표(조각)의 번호다 | 표 조각·풀린 문단의 번호는 3차 대조 |
| 수식 | `$` 한글 수식 문법 `$`로 감싸 주인 문단 글의 제자리에 넣는다. 칸·각주 안 수식도 같다. 원본 기록에서 다시 이은 문단 글이 정본 글과 다르면 자리를 믿지 않고 지금까지처럼 글 끝에 붙인다 | 2차 대조(d09 「함수 $f(x)=…$에 대하여」). 자리는 rea-hwp 확장 컨트롤 문자의 글자 위치에서 센다 |
| 각주·미주 | 주인 문단 글의 제자리에 참조 표지를 넣고, 글 끝에 줄바꿈 뒤 「(주: 표지 글)」을 붙인다. 표지는 원본 각주 컨트롤의 앞 장식 문자·번호·뒤 장식 문자다(각주 「4)」, d09 미주 「문1）」). 주인이 호환 계층이 낸 제목이면(정본 문단에서 올린 「※」·번호 머리 줄 포함) 제목 글에는 표지만 넣고 각주는 제목 바로 뒤 따로 된 문단으로 낸다. 정본 제목이 호환 계층에서 문단이 되면 다른 문단처럼 각주를 글 안에 붙인다. 표 밖에서는 주인 하나(문단·제목)의 각주를 모두 각주 줄 하나 「(주: 1) 가; 2) 나)」로 묶고, 칸 안에서는 각주 줄 없이 각주 글만 칸 글의 줄이 된다(위 요소 `table`). 원본 번호 모양 코드가 0(아라비아 숫자)이 아니면 번호를 지어내지 않고 표지를 비워 본문 참조 자리가 비고 각주 줄은 「(주: 글)」이 된다. 표·그림·수식 캡션의 자동 번호도 같다. hwp5가 아닌 문서는 문서 안 차례 번호와 「)」를 쓰고, 참조 위치(`note_refs`)가 있으면 그 자리에 표지를 넣는다 | 2차 대조(「…국가4)⏎(주: 3) 알바니아, …)」, 제목 「1. Global1)」 「※ 연금 재정 전망1)」), 묶음과 번호 모양은 3차 대조 부록 A 1.8~1.10. 각주 컨트롤의 번호 모양은 rea-hwp가 u32로 읽은 값의 아래 8비트를 코드로 본다(추론: 공개 말뭉치 각주 1,171개의 아래 8비트가 모두 0이고 27개는 위 비트가 차 있다). 아라비아 숫자가 아닌 모양은 공개 말뭉치에 없어 실물로는 확인하지 못했다 |
| 머리말·꼬리말 | 표 밖 문단 글은 요소로 내지 않고 `metadata`의 `머리말`·`꼬리말`에 넣는다. hwp5의 `build_document`는 머리말·꼬리말 안 표를 그 표 기록 위치(머리말 제어가 놓인 자리)에서 본문 표 요소로 내고, 그 칸 글은 `metadata`에 넣지 않는다. 표는 본문 표와 같은 규칙으로 나누고 풀며, 칸 그림과 겹 표가 표 바로 뒤에 온다. 머리말이 쪽마다 되풀이되어도 제어 하나에 한 번만 낸다. 각주 안 표는 내지 않는다. `read_table_grid`는 지금처럼 머리말·각주 안 표를 모두 기록 위치에 둔다 | `머리말` 키는 실측(회사 d01의 docparse 값 「상공신문」과 같다), `꼬리말` 키는 추론. 머리말 표의 자리와 칸 글을 빼는 것은 3차 대조 부록 A 1.5(d09 `0:20`은 docparse에서 reading_order 2·쪽 1, 칸 그림은 reading_order 3이고 호환 계층도 같다). d08 `0:27`은 꼬리말 안 1×1 표인데, 칸이 비고 행에 세로선이 없어 선 없는 행으로 풀리고 글이 없어 요소가 남지 않는다. 3차 대조가 「31건에서 머리말·꼬리말 안 표는 d09의 하나뿐」이라고 한 것과 맞는다(추론). 각주 안 표는 31건에서 확인하지 못했다 |
| 문서 `title`·`source`·`source_kind` | `None`, 받은 경로 문자열, hwp5는 `hwp`(나머지 형식은 docengine 형식 값) | `title`은 계약 표본 출력(NoneType). 회사 출력 비교의 「원본 이름 줄기」는 JSON 내보내기(document_to_json)의 값이라 객체 속성의 근거가 아니다. 나머지는 추론 |

source_paragraph는 docengine 공개 API에 없는 원본 기록 위치가 필요하다. 그래서 hwp5 문서는 호환 계층이 docengine hwp 엔진의 `TreeBuilder`(공개 API가 아님)로 요소 트리를 한 번 더 만들어 그 원본 위치 대응을 뒤집는다. 엔진 코드는 고치지 않았다. docengine에 원본 기록 위치를 내는 공개 API가 생기면 그것으로 바꾼다.

### 정리 단계의 차례

hwp5의 `build_document`는 요소를 docparse 0.4.0과 같은 차례로 다듬는다(`src/docparse/_okf.py`의 `_Flattener.run`). 근거는 3차 대조 부록 A 1.5(머리말 안 표는 추출 단계에서 본문 표 요소로 나옴)·2.12(`release_orphan_cell_pictures`는 정리 단계 끝, 빈 문단을 빼기 직전)와 4절(개조식 묶음 승격은 공용 층)이다.

1. 요소 내기: 본문을 차례대로 내며 선 없는 행을 풀고 표를 칸 선으로 나눈다. 남은 각주를 주인 기록 자리 뒤에 내고, 머리말·꼬리말 안 표를 기록 위치에 끼운다.
2. 공용 정리 단계: 1열 표, `ruled=False` 틀, 빈 칸이 많은 `ruled=None` 표를 문단으로 편다(`_unfold.normalize`).
3. `release_orphan_cell_pictures`: 바로 앞(앞선 그림 건너뜀)이 표가 아닌 그림의 칸 자리를 비운다.
4. 빈 문단 빼기: 호환 계층은 글이 빈 문단을 1·2단계에서 처음부터 내지 않으므로 따로 걸러 낼 것이 없다.
5. 개조식 묶음 승격(`_headings.raise_list_headings`): 완성된 목록에서 한 번 돌므로 풀린 문단과 펴진 문단도 대상이다.
6. 차례 번호와 절 경로를 센다.

아래 「엔진 제목 선택지」를 켜면 5단계와 6단계 사이에서 남은 문단 가운데 엔진 제목을 제목으로 바꾼다.

### 엔진 제목 선택지(`DOCPARSE_ENGINE_HEADINGS`)

호환 계층은 docparse 0.4.0과 같은 출력을 내려고 hwp5 제목을 문단 스타일 이름과 개조식 묶음으로만 정한다. 그래서 스타일 없이 만든 공문서·보도자료는 제목이 하나도 없고 모든 청크의 절 경로가 빈다. 공개 말뭉치의 `kr_156369128_189359172.hwp`는 스타일이 `바탕글` 55개와 `기본GEN` 1개뿐이고, 1쪽 큰 상자 안의 「문화재보호법 시행령 일부개정 공포‧시행」이 문단으로 나온다. docengine 엔진은 이 줄을 글씨 크기로 1단계 제목으로 본다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 호환 계층도 엔진이 제목으로 본 줄을 제목으로 쓴다. 근거 수준은 추론이다. docparse에는 이 선택지가 없고, 아래 규칙은 RAG 청크의 절 경로를 채운다는 목적에 맞춰 정했다.

- 값: 변수가 없거나 `0`이면 끈다. 이것이 기본값이고 docparse 0.4.0과 같은 출력이다. `1`이면 켜고, 그 밖의 값이면 `ValueError`를 낸다. 값은 호출할 때마다 읽는다.
- 닿는 호출: `build_document`, `read_table_grid`, `read_hwp_view`가 돌려주는 표 격자, 검토 화면의 OKF·청크 탭이다. 검토 화면은 `docengine review`를 띄울 때 준 값을 따르고, 화면 안에서 켬·끔을 바꾸는 버튼은 없다. 계약 밖 함수 `docparse.assemble.document_from_canonical`과 `docparse._okf.okf_elements`는 키워드 인자 `engine_headings`로도 받는다.
- 환경 변수로 받는 이유: `tools/check_compat.py signatures`는 `build_document`의 매개변수 목록(이름, 종류, 기본값 유무, 형)을 계약 JSON과 그대로 비교한다. 키워드 인자를 더하면 계약 시험이 깨지고 docparse 0.4.0과 시그니처가 달라진다. agent-w는 `build_document(path)`로 부르므로, 환경 변수로 받으면 agent-w 코드를 고치지 않고 배포 설정만으로 켤 수 있다.
- 규칙: docparse 규칙(스타일 제목과 개조식 묶음 승격)을 모두 마친 뒤, 남은 문단 가운데 정본에서 `HEADING`이던 것을 제목으로 바꾼다. 단계는 엔진 단계(`HeadingInfo.level`)를 1~9로 자른 값이다. docparse 규칙이 이미 정한 제목은 단계까지 그대로 둔다. 스타일 제목은 스타일 단계, 올린 묶음은 묶음 단계를 지킨다. 그래서 켰을 때의 제목은 끈 출력의 제목에 엔진 제목을 더한 것이다. 대상이 되는 줄은 스타일이 제목이 아니어서 docparse 규칙으로 문단이 된 엔진 제목(예: d01 글상자 안의 기사 제목 「국민연금법 당정 합의안 시행되면」)이다.
- 각주: 바꾼 제목 끝의 각주 줄 「(주: …)」은 묶음 승격과 같은 방법으로 떼어, 같은 기록 위치·쪽의 바로 뒤 문단으로 둔다. 선 없는 행이나 상자에서 풀린 칸 문단의 각주는 칸 글 규칙(표지 없는 각주 글 줄)이라 각주 줄로 알아보지 못하고 제목 글에 남는다.
- 표 칸 안 문단: 칸 글로 남는 문단(선 있는 표의 칸)은 OKF 요소가 아니라서 바꾸지 않는다. 선 없는 행이나 상자에서 풀려 문단이 된 칸 문단은 바꾼다. 위 보도자료의 상자 안 큰 제목이 이 경우다. 1열 표나 배치용 틀처럼 공용 정리 단계에서 칸 글이 펴진 문단은 정본 요소와 이어지지 않아 바꾸지 않는다. `read_table_grid`는 파일 격자 그대로라 상자 표가 풀리지 않으므로, 같은 보도자료에서도 상자 안 제목이 칸 글로 남아 켬·끔 출력이 같다.
- 형식: hwp5 밖 형식은 지금도 엔진 제목을 그대로 쓰므로 켬·끔 출력이 같다.
- 글자 보존: 문단을 제목으로 바꾸고 각주 줄을 떼어 낼 뿐 글을 더하거나 빼지 않는다. 공개 13건에서 켬·끔의 글자 다중집합이 같다는 것을 시험(`tests/acceptance/test_req_cmp_004_engine_headings.py`)이 확인한다.
- 측정(H1 545건의 제목 수, 절 경로가 있는 청크 비율, 글자 보존)과 끈 출력이 3eac41b와 같다는 확인은 `docs/mission/headopt7.md`에 있다.

d01~d12에서 3단계로 칸 자리를 잃은 그림은 34개다(합치기 직전의 칸 자리 있음 87 → 53, 2026-11-16 측정. 내역은 docs/mission/together4.md).

### 선 없는 표(3차 대조)

hwp5 문서의 `build_document`는 docparse 0.4.0 기본 출력(`HwpExtractor.visible_tables=True`)처럼 칸 선으로 표 행을 나눈다. `read_table_grid`·`read_hwp_view`와 hwp가 아닌 문서는 지금처럼 파일 격자 그대로다. 판정과 공용 정리 단계는 `src/docparse/_unfold.py`에, 표를 내는 차례는 `src/docparse/_okf.py`의 `add_visible_table`에 있다. 칸 선은 정본 `CellInfo.borders`이고, `read_table_grid`의 표 서식(`CellLook`의 선)과 같은 값이다.

docparse 0.4.0의 규칙(3차 대조로 받음)은 다음과 같다.

- 행 판정: 행 안에 보이는 세로 단위 변(표 바깥 좌우 변 포함)이 하나라도 있으면 표 행이다. 세로 변이 없어도 그 행을 덮는 칸이 둘 이상이고 행 위아래 가로선이 표 온 폭에 보이면 표 행이다. 칸이 격자 밖에 놓이면 표를 나누지 않는다.
- 묶음: 이어진 표 행 묶음 하나가 표 조각 하나다. 묶음이 하나뿐이고 표 전체를 덮으면 표를 통째로 낸다.
- 선 없는 행: 칸이 하나면 칸 안 문단·그림·겹 표를 칸 안 차례대로 낸다. 칸이 둘 이상이면 1행짜리 배치용 틀(`ruled=False` 표)로 내고, 공용 정리 단계가 칸 글을 띄어쓰기로 이은 문단으로 편다. 그 행 칸의 그림과 겹 표는 그 문단 뒤에 온다. 표 조각과 풀린 문단은 원래 표 자리에서 행 순서대로 섞인다.
- 중첩 차례: 표(또는 조각) 하나 뒤에 그 칸들의 그림을 모두 내고, 그다음 겹 표를 기록 차례대로 낸다. 겹 표도 같은 규칙으로 나눈다.
- 칸 안 1×1 상자: 그림·표 없이 글만 담은 1×1 표가 칸 안에 있으면 그 글을 바깥 칸 글에 넣고 표 요소를 내지 않는다.
- 공용 정리 단계: 남은 표 가운데 열이 하나인 표, `ruled=False` 표, 칸 선을 판정하지 못한 표(`ruled=None`) 가운데 빈 칸이 절반을 넘고 글이 찬 머리 행이 없는 표를 문단으로 편다. 편 문단은 원래 표(조각)의 `source_paragraph`와 쪽을 지닌다.
- 번호: 표 조각은 표 기록 번호에 「:원래 첫 행」을 붙인다. 선 없는 행에서 만든 문단과 배치용 틀은 번호가 없다(`None`).

docparse 규칙이 정하지 않아 호환 계층이 고른 것은 다음과 같다.

| 자리 | 호환 계층 | 근거 |
|---|---|---|
| 테두리 정의를 모르는 칸 | 선이 없는 칸으로 본다. docparse는 정의를 아는 칸이 하나도 없으면 나누지 않는다 | 정본은 모르는 정의와 선 없음을 같은 값(`none`)으로 둔다. 공개 rhwp 표본(`_clones/rhwp/samples`)에서 정의를 모르는 칸은 146,758칸 가운데 6칸이었다(측정함) |
| 행 걸침 칸이 덮는 행 | 같은 칸이 덮는 행들을 한 묶음으로 보고, 그 가운데 표 행이 있으면 표 행 묶음이다 | 조각이 칸 하나를 둘로 자르지 않게 하려는 추론 |
| 표 조각의 행 번호 | 조각 안에서 0부터 다시 센다. 조각 칸의 그림 `table_cell`도 조각 안 행이다 | 추론 |
| 펴는 단위 | 행마다 문단 하나다. 칸 글의 빈 줄은 빼고 줄바꿈은 남긴다 | 추론. 칸 줄마다 문단을 나누면 d10의 칸 안 각주 22개가 「(주:」로 시작하는 따로 된 문단이 되어, 2차 대조의 d10 모양(제목 뒤 각주 문단 9개)과 어긋났다 |
| 글이 찬 머리 행 | 첫 행을 덮는 칸이 모두 글을 지닌 경우 | 추론 |
| 풀린 행의 그림 `table_cell` | 칸이 둘 이상인 행(배치용 틀)의 그림은 틀 안 자리 (0, 열)를 지니고, 틀이 문단으로 펴지면 `release_orphan_cell_pictures`가 비운다. 틀 글이 비어 문단이 남지 않고 바로 앞이 표 조각이면 칸 자리가 남는다(d08 `1:1059`의 (0, 5)). 칸 하나뿐인 행에서 칸 안 차례대로 푼 그림은 표 밖 요소처럼 `None`이다 | 비우는 규칙과 자리는 3차 대조 부록 A 2.12. 틀 그림이 칸 자리를 지니는 것과 그 행 번호, 1칸 행 그림의 `None`은 추론 |
| 겹친 칸 | 두 칸이 같은 격자 자리를 덮거나 칸이 격자 밖에 놓이면 표를 나누지 않고 통째로 낸다(`ruled=None`) | docparse 규칙은 「칸이 격자 밖에 놓이면 나누지 않는다」만 말한다. 겹친 칸은 어느 칸의 선으로 판정할지 정할 수 없어 같은 갈래로 묶었다(추론) |
| 풀린 문단의 각주 | 칸 하나뿐인 선 없는 행에서 푼 문단도 칸 글 규칙을 따른다. 「(주: …)」 줄 대신 각주의 문단 글을 표지 없이 한 줄씩 그 문단 글 뒤에 붙인다. 그 칸의 제목이 거느린 각주는 같은 줄만 든 번호 없는 문단으로 뒤에 낸다. 배치용 틀과 1열 표는 칸 글을 그대로 펴므로 원래 칸 글 규칙이다 | 3차 대조 1.9: docparse d10의 「(주:」는 요소·청크 모두 210이고 이것은 파일 격자 기준 표 밖 각주가 걸린 문단 수(210)와 같다. 표 칸 안 각주 50개 가운데 4개가 칸 하나뿐인 선 없는 행에 있고(측정함), 그 문단이 각주 줄을 만들면 「(주:」가 214가 된다. 그래서 풀린 문단은 「(주: …)」 줄 규칙이 아니라 칸 글 규칙이 남는다. 풀린 칸의 제목이 거느린 각주는 13건에 없어 추론이다 |
| 첫 칸 앞 개체 | 표 캡션 문단을 표 조각과 풀린 문단보다 먼저 낸다(이전과 같음) | rhwp 표본에서 표 기록과 첫 칸 사이에 놓인 기록은 캡션 문단뿐이었다(측정함, 표 956개) |
| 1×1 상자를 담은 빈 줄 | 칸에 상자 말고 글·그림이 없으면 상자를 담은 빈 줄 자리를 상자 글로 바꾼다. 다른 글이 있으면 빈 줄을 남기고 상자 글 줄을 덧붙인다. 상자 안 빈 줄은 넣지 않는다 | docparse 규칙(상자만 담은 칸의 빈 줄을 바꿈, 깊은 개체 문단은 글이 있을 때만)에서 나머지 경우를 추론 |
| 풀린 문단의 제목 판정 | 스타일 이름 규칙(요소를 낼 때)은 칸 안 문단을 보지 않으므로 풀린 문단에 쓰지 않는다. 개조식 묶음 승격은 완성된 요소 목록에서 돌므로 풀린 문단과 펴진 문단도 제목으로 올라갈 수 있다. 개요 수준 문서에서 정본 제목이면 제목이다 | 묶음 승격이 공용 층이라는 것은 3차 대조 4절. 스타일 규칙이 풀린 칸 문단에 쓰이지 않는다는 것은 추론 |
| 들여쓰기 열 버리기 | 열을 버리지 않는다. 조각의 열 수는 원래 표와 같다 | docparse는 선이 닿지 않는 들여쓰기 칸을 버리고 조각을 접는 경우가 있다고 했으나 규칙을 받지 못했다 |

측정(2026-11-16, 고치기 전 e14c68b와 고친 뒤 5f3edba). 회사 대조 31건 가운데 공개 말뭉치에 있는 13건(d01~d12, d27)이다. 31건의 docparse 값(표 1,051 대 호환 1,685, 요소 10,664 대 9,347)과는 문서가 달라 방향만 비교한다.

| 값(13건 합계) | 고치기 전 | 고친 뒤 | docparse 쪽 방향 |
|---|---|---|---|
| 표 요소 | 1,188 | 878 | 줄어듦(맞음) |
| 요소 | 7,844 | 8,374 | 늘어남(맞음) |
| 문단 요소 / 그 가운데 번호 없는 문단 | 5,928 / 0 | 6,768 / 713 | 번호 없는 문단이 생김(맞음) |
| 제목·그림 요소 | 477 · 251 | 477 · 251 | 바뀌지 않음 |
| 청크 / 절 경로가 있는 청크 | 1,051 / 979(93.2%) | 1,012 / 942(93.1%) | 청크가 줄어 docparse(청크가 더 많음)와 반대 |
| `read_table_grid` 출력(요소와 `tables`의 repr 해시) | - | 13건 모두 전과 같음 | - |

문서별 표 요소는 d02 55→39, d04 32→27, d05 11→3, d06 6→3, d07 112→97, d08 18→19, d10 102→38, d11 388→191, d12 459→452, d27 1→5이고 d01·d03·d09는 그대로다. 3차 대조 1.2절과 같은 방법(격자 표 번호 K마다 기본 출력에서 번호가 K이거나 「K:」로 시작하는 요소를 찾음)으로 격자 표 1,190개를 나누면 통째로 남음 713, 조각 112, 섞임 0, 문단으로 폄 98, 흔적 없음 267이다. 흔적 없음 가운데 2개(d08 `0:27`, d09 `0:20`)는 그때 기본 출력에 내지 않던 머리말·꼬리말 안 표다. together4에서 머리말 안 표를 넣은 뒤 d09 `0:20`은 통째로 남음으로 옮겨 갔고, d08 `0:27`(꼬리말 안 빈 1×1 표)은 풀려 흔적이 없다. d11은 흔적 없음 189(docparse 189), 조각 101(docparse 105)이다. 기본 출력의 표 878개 가운데 통째인 713개는 번호가 그대로 `read_table_grid`의 `tables` 열쇠이고, 조각 165개는 번호에서 「:첫 행」을 떼면 모두 `tables` 열쇠이며 조각 칸의 원래 위치도 모두 그 서식에 있다.

H1 545건(공개 hwp 말뭉치, 암호 문서 2건 제외)에서는 다음과 같다.

| 값(545건 합계) | 고치기 전 | 고친 뒤 |
|---|---|---|
| 표 요소 / 요소 / 문단 요소 | 6,463 / 45,524 / 33,476 | 4,162 / 49,483 / 39,736 |
| 번호 없는 문단 | 0 | 5,100 |
| 제목 / 그림 요소 | 3,754 / 1,831 | 3,754 / 1,831 |
| 청크 / 절 경로가 있는 청크 | 7,366 / 5,160(70.05%) | 7,271 / 5,094(70.06%) |
| 글자 보존(`text_once` 방식) | 544건 같음, `수식.hwp`만 「1」 하나 적음 | 문서마다 전과 같음 |
| `read_table_grid` 출력 해시 | - | 545건 모두 전과 같음 |

요소가 바뀐 문서는 197건, 청크 수가 바뀐 문서는 52건(줄어듦 45, 늘어남 7)이다. 가장 크게 준 문서는 d11(306→276)이고, 가장 크게 는 문서는 task2287(606→626)이고, 는 까닭은 문서별로 따라가 확인하지 않았다. 글자 보존은 칸 글이 문단·편 문단으로 옮겨 가도 요소 글 전체(문단·캡션·칸 글)를 세므로 허용 글자 계산이 달라지지 않는다. 1×1 상자 글은 표 요소 대신 바깥 칸 글로 한 번만 들어가고, 펴는 단계는 칸 글의 빈 줄과 앞뒤 공백만 뺀다.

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

### 출력 모양을 맞춘 전후(2026-11-13)

위 값은 출력 모양을 docparse에 맞추기 전 코드의 값이다. compat-output 노드가 맞춘 전후를 같은 말뭉치 416건에서 비교했다. 전은 커밋 49fdfdf, 후는 커밋 d79a2f0이다. 문서마다 `build_document`·`render_text`·`chunk_document`(markdown·plain) 출력을 뽑아 저장소 밖에서 비교했다. 암호가 걸린 1건은 두 쪽 모두 `EncryptedDocumentError`이고, 1건(`group-box.hwp`)은 후 측정 한 번에서 엔진 프로세스가 종료 코드 1로 끝나 다시 뽑았다(다시 뽑은 세 번 모두 정상, 그 실행 때 1분 부하 6~7).

| 척도 | 전 | 후 |
|---|---|---|
| 비교한 문서 | 415 | 415 |
| 요소 글자(공백 제외) | 4,159,514 | 4,165,349 |
| 늘어난 글자 가운데 원본 컨트롤로 설명되지 않는 문서 | - | 0/415(문서마다 「후 − 전」 글자 다중집합이 원본 각주 컨트롤 표지 두 번과 캡션 자동 번호에서 옛 「(주:」+차례 번호 표지를 뺀 값과 같다) |
| 요소 | 43,610 | 43,022 |
| 표 요소 / 그림 요소 / 제목 요소 | 6,176 / 1,520 / 2,316 | 6,176 / 1,520 / 2,316 |
| caption이 있는 요소(그 가운데 표) | 641(550) | 91(0) |
| 「(주:」로 시작하는 따로 된 문단 | 1,171 | 13(13개 모두 주인이 제목이고 `source_paragraph`가 그 제목과 같다) |
| 요소·칸 글 안에 붙은 각주 줄 | 0 | 1,158 |
| 자신이 경로 끝에 든 제목 요소 | 2,316 | 1(부모 제목의 글이 같은 경우) |
| 칸 / 바뀐 칸 글(공백·줄바꿈만 다름, 글자가 다름) | 273,525 / - | 273,525 / 30,783(30,660, 123) |
| 빈 문단만 있어 줄바꿈만 든 칸 | 0 | 29,277 |
| markdown 청크 / plain 청크 | 9,218 / 9,218 | 7,069 / 7,062 |
| HTML 표가 든 markdown 청크 | 6,100 | 0 |
| plain 청크의 빈 줄 / 구분 줄 | 37,640 / 0 | 0 / 8,004 |
| 1,200자를 넘는 청크 | 0 | 0 |

- 청크가 2,149개 줄었다. HTML 표가 파이프 표가 되어 같은 표의 글이 짧아졌고, 그만큼 한 청크에 더 많은 요소가 들어간다. 청크 수와 나눔 위치가 달라지므로 agent-w가 청크 수를 기대하는 시험(회사 2차 대조의 「청크 수가 다름(기대 4, 실제 9)」)의 값도 달라질 수 있다.
- 글자가 달라진 칸 123개 가운데 69개는 칸 안 각주(참조 표지와 각주 줄)가 들어온 것이고, 54개는 칸 안 수식 자리가 바뀐 것이다.
- 문단 글 안 컨트롤 자리를 원본 기록에서 다시 이은 글로 센다. 다시 이은 글이 정본 글과 다른 문단은 자리를 쓰지 못하고 수식을 끝에, 참조 표지를 글 끝에 붙인다. 말뭉치 415건에서 컨트롤(수식·각주·자동 번호)이 든 문단 20,403개 모두 다시 이은 글이 정본 글과 같아, 끝에 붙인 문단은 0개였다.

### 공백 글자뿐인 칸 문단(2026-11-14)

d01~d12의 `read_table_grid` 칸 24,550개를 세 시점에서 셌다. 49fdfdf는 출력 모양을 맞추기 전, 4179ea7은 빈 문단을 빈 줄로 남기면서 공백 글자뿐인 문단은 그 공백을 그대로 내던 코드, 「고친 뒤」는 공백 글자뿐인 문단도 빈 줄로 내는 지금 코드다. 「공백 글자가 든 칸」은 비어 있지 않고 공백뿐이며 줄바꿈 말고 공백 글자(전각 공백 포함)가 든 칸이다.

| 칸 | 49fdfdf | 4179ea7 | 고친 뒤 |
|---|---|---|---|
| 빈 문자열 칸 | 5,761 | 5,713 | 5,743 |
| 줄바꿈만 든 칸 | 0 | 16 | 18 |
| 공백 글자가 든 칸 | 0 | 32(d11 20, d08 7, d10 2, d02·d06·d07 각 1) | 0 |

### 청크를 줄 경계에서 나눈 전후(2026-11-14)

공개 rhwp 표본(`_clones/rhwp/samples`)에서 이름 차례로 앞 160건과 d01~d12를 합친 164건을 골랐고, 그 가운데 145건을 읽었다(19건은 `build_document`가 오류로 끝나 세지 않았다). 문서마다 docengine 청크 기록(상한 1,200자)을 만들고, 같은 기록을 전(docengine `_hard_cut`)과 후(`_line_cut`)로 나눠 비교했다. 기록은 4,797개다.

| 척도 | markdown 전 | markdown 후 | plain 전 | plain 후 |
|---|---|---|---|---|
| 청크 | 4,827 | 4,827 | 4,823 | 4,823 |
| 1,200자를 넘는 청크 | 0 | 0 | 0 | 0 |
| 줄 가운데에서 잘린 곳 | 30 | 30 | 26 | 26 |
| 그 가운데 1,200자 이하인 줄 | 2 | 1 | 1 | 1 |
| 그 가운데 구분 줄 | 2 | 0 | 1 | 0 |
| 공백·`\|`·`-`뿐인 청크 | 3 | 1 | 12 | 11 |
| 그 가운데 나누기 전 기록에 내용이 있던 것 | 2 | 0 | 1 | 0 |

- 상한보다 긴 구분 줄은 0개였다. 남은 「줄 가운데에서 잘린 곳」은 상한보다 긴 줄 안에서 자른 곳이고, 1,200자 이하인 줄 1곳은 위 「청크」 절의 d11 1,202자 기록이다.
- 남은 내용 없는 청크는 나누기 전 기록부터 내용이 없다. d11에서 확인한 plain 4건은 docengine이 이미 잘라 낸 표 행 조각(끝 `|`가 없는 행)에서 `plain_text`가 마지막 칸 글을 버린 것이다. 나머지 기록의 원인은 확인하지 못했다. 이 표의 plain 값은 이 결함을 고치기 전 코드로 측정했고, 고친 전후는 다음 절에 있다.

### plain 표 행 조각의 마지막 칸(2026-11-14)

docengine은 머리 행·구분 줄과 함께 상한에 들어가지 않는 표 행을 글 조각으로 나누고, 그 첫 조각은 끝 `|` 없이 칸 글 가운데에서 끝난다. 고치기 전 `plain_text`는 행의 마지막 `|` 뒤를 칸으로 보지 않아 이 조각의 마지막 칸 글을 버렸다. 지금은 끝 `|`가 없는 행의 마지막 칸 글도 남긴다. 위 절과 같은 공개 rhwp 표본 145건(164건 가운데 19건은 읽지 못함)과 청크 기록 4,797개에서, 고치기 전 코드와 지금 코드의 호환 계층 출력을 비교했다.

| 척도 | 전 | 후 |
|---|---|---|
| plain 청크 | 4,823 | 4,823 |
| 바뀐 plain 청크(문서 수) | - | 44(9) |
| 바뀐 plain 줄 | - | 84 |
| 그 가운데 마지막 칸 글이 돌아온 줄 / 그 밖의 변화 | - | 84 / 0 |
| 돌아온 글자(공백 제외) | - | 15,983 |
| 나누기 전부터 내용이 없는 plain 기록 | 11 | 2 |
| markdown 청크 / 바뀐 markdown 청크 | 4,827 / - | 4,827 / 0 |

- 「마지막 칸 글이 돌아온 줄」은 지금 줄에서 마지막 `|` 뒤의 글을 떼고 `|`로 닫으면 고치기 전 줄과 같은 줄이다(한 칸뿐인 조각은 고치기 전 `|  |`).
- docengine에는 plain 청크가 없고 이번 수정은 `src/docengine`을 건드리지 않았으므로, docengine 정본과 청크(md)는 그대로다. 남은 plain 기록 2개가 왜 내용이 없는지는 확인하지 못했다.

### 머리 행 유실과 plain `<br>`을 고친 전후(2026-11-14)

두 결함을 고쳤다. 첫째, docengine `_split_gfm_table`은 표의 데이터 행이 하나도 머리 행·구분 줄과 함께 상한에 들어가지 않으면 머리 행을 어느 조각에도 넣지 않았다. 호환 계층은 병합 칸 표도 파이프 표로 내므로 이 경로를 docengine 자체 청크보다 자주 탄다. 둘째, plain에서 docengine이 긴 표 행을 나눈 둘째 조각부터는 표 행으로 보지 않아 칸 줄바꿈 `<br>`이 남았다. 고친 내용은 아래 「청크」 절에 있다.

공개 rhwp 표본(`_clones/rhwp/samples`)의 `.hwp`를 이름 차례로 앞 160건 골라 d01~d12와 합쳤고(161건), 그 가운데 136건을 읽었다. 25건은 `build_document`가 오류로 끝나 세지 않았다(`FormatNotInstalledError` 24건, `EncryptedDocumentError` 1건). 「전」은 커밋 22c4402의 코드이고, 「후」는 두 결함을 고친 지금 코드다. 상한은 1,200자다.

| 척도 | 전 | 후 |
|---|---|---|
| docengine 자체 청크(`api.chunk`, 맥락 머리 있음) | 7,222 | 7,222(바뀐 청크 0) |
| 호환 계층 markdown 청크 / plain 청크 | 5,466 / 5,462 | 5,466 / 5,462 |
| 상한을 넘는 청크 | 0 | 0 |
| 나눈 파이프 표(md 표 글이 상한보다 긴 표) | 194 | 194 |
| 머리 행이 빠진 표(md·plain 같음, 문서 수) | 6(5) | 0(0) |
| 빠진 머리 행 글자(공백 제외) | 356 | 0 |
| md 청크 글에 없는 칸 글(문서 수) | 2(2) | 0(0) |
| plain 청크에서 `<br>`이 든 줄(문서 수) | 126(10) | 1(1) |
| plain과 md의 글자 다중집합이 같은 문서 | 136 | 136 |

- 「머리 행이 빠진 표」는 표 조각이 든 청크 기록(md와 plain)을 이어 공백을 뺀 글에 그 표의 머리 행(공백 제외)이 없는 표다. 다른 표의 머리 행이 같은 기록에 같은 글로 있으면 빠졌어도 세지 못한다. 빠진 표는 76076·80168·86712_regulatory_analysis(86712는 2개), hcar-001, hwpx_sample2에 있었다.
- 「md 청크 글에 없는 칸 글」은 칸 글(공백 제외)이 md 청크를 이은 글(칸 줄바꿈 `<br>`과 공백을 빼고 이스케이프를 푼 글)에 들어 있지 않은 칸이다. 같은 글자가 한 번 이상 있는지만 보고 횟수는 보지 않는다. 전의 2건은 hcar-001과 hwpx_sample2에서 빠졌던 머리 행 칸(두 표 모두 2행 1열 표의 0행 칸)이다. 다른 3건의 빠진 머리 행은 같은 글의 머리 행이 다른 표에 있어 이 척도에는 잡히지 않았다.
- docengine 자체 청크는 이 표본에서 바뀐 청크가 없었다. docengine은 병합 칸이 있는 표를 HTML 표로 내어 `_split_html_table`이 나누므로 이 경로를 덜 타는 것으로 본다(추론).
- 남은 `<br>` 줄 1개는 hwp3-sample19-hwp5.hwp의 본문 문단에 글자로 든 `document.write("이름:"+navigator.appName+"<br>">`(원문 그대로)이다. md에서 `\<br>`로 이스케이프되어 칸 줄바꿈과 구분된다.
- 고치기 전 코드는 칸에 글자로 든 `<br>`도 칸 줄바꿈으로 보아 지웠고(`\` 하나가 남았다), 지금은 이스케이프된 `<br>`을 글자로 남긴다. 이 표본에서 칸 글에 `<br>`이 든 칸은 없었다.
- md 본문 보존(H1 548건 가운데 big_file을 뺀 547건, together2 측정 스크립트를 고치지 않은 사본)도 전과 후가 같다. 비교한 글자 3,877,643, 누락 0, 초과(중복) 448, 청크 10,248, 불일치 문서 23건이고 문서별 값까지 같다.
- 머리 행 유실을 처음 고친 코드(1f3bdee)는 첫 데이터 행만 길고 뒤 행은 머리 행과 함께 들어가는 표에도 머리 행을 따로 내어 머리 행이 한 번 더 나왔고, 긴 머리 행을 자른 끝 조각이 닫는 `|`나 빈 칸뿐인 조각을 만들었다. 지금 코드는 아래 「청크」 절의 조건으로 둘을 고쳤다. 공개 표본 237건(rhwp hwp 116, odl-bench pdf 25, docx 36, xlsx 30, pptx 30. 25건은 읽지 못함)에서 표마다 22c4402의 `_split_gfm_table`과 맞댄 결과는 다음과 같다. 머리 행이 이미 있던 표는 네 경로(docengine 상한 1,200·300, 호환 계층 상한 1,200·300) 모두 22c4402와 글자까지 같고, 머리 행이 없던 표에 머리 행이 생긴 표는 1·4·6·71개이며, 내용 없는 표 조각 수는 22c4402와 같다. 호환 계층 상한 300의 청크 단위로는 내용 없는 청크가 508개에서 511개로 늘었는데, 22c4402에도 있던 빈 칸뿐인 긴 행 조각들이 새 머리 행 조각에 밀려 따로 묶인 것이다.

### 표본 출력 구조 비교

회사 2차 추출 JSON의 표본 출력 구조와, 호환 계층에서 뽑은 추출 JSON을 `check_compat.py shapes`로 비교했다. 회사 표본은 그림·제목이 없는 법령 서식 한 건(표 1개, 칸 29개)이다. 호환 계층 표본은 같은 종류인 공개 말뭉치 `public/law_17649223.hwp`와, 회사 출력 비교의 d01 두 가지로 뽑았다. 고치기 전 코드로 law_17649223을 뽑으면 회사 결과와 같은 수가 나온다.

| 호환 계층 표본 | 고치기 전 차이 | 고치기 전 비교하지 못함 | compat-calls 뒤 차이 | 세 노드를 합친 뒤 차이 | 합친 뒤 비교하지 못함 |
|---|---|---|---|---|---|
| law_17649223 | 40 | 8 | 15 | 15 | 0 |
| d01 | 46 | 8 | 21 | 20 | 0 |

합친 뒤 d01에서 줄어든 1개는 `Element.caption`이다. compat-output 노드가 표 캡션을 표 앞 문단으로 내어 d01의 `caption`이 NoneType뿐이 됐다.

세 노드를 합친 뒤 남은 차이와 이유는 다음과 같다. 「표본 차이」는 두 표본 문서가 달라 생기는 것, 「구현 차이」는 호환 계층이 docparse와 다르게 만드는 것이다.

| 위치 | 차이 | 나오는 표본 | 이유 |
|---|---|---|---|
| `docparse.layout.CellLook.style`의 형 | 기준 ParagraphStyle / 실제 None | 둘 다 | 구현 차이: docengine 정본에 칸 문단 모양이 없어 계약 기본값 `None`을 둔다 |
| `docparse.layout.ParagraphStyle`의 8개 필드(`align`, `indent_pt`, `line_spacing`, `line_spacing_kind`, `margin_left_pt`, `margin_right_pt`, `space_after_pt`, `space_before_pt`) | 기준 있음 / 실제에 없음 | 둘 다 | 구현 차이: `style`이 `None`이라 이 위치가 나오지 않는다 |
| `docparse.layout.CellLook.fill`의 형 | 기준 None / 실제 None·str | 둘 다 | 표본 차이: 회사 표본 표의 칸 29개는 모두 채움이 없고, law_17649223은 칸 54개 가운데 14개(#BBBBBB 9, #FFFFFF 5), d01은 첫 행에 채움이 있다 |
| `render_rea_page_html.tags`의 태그 이름 | 실제에 `style` 더 있음, d01은 `image`도 | 둘 다 | 구현 차이(`style`): docengine 쪽 SVG가 글꼴을 `@font-face`로 넣는다. 표본 차이(`image`): d01 그림. law_17649223에서는 `image`가 나오지 않는다는 것을 시험이 확인한다 |
| `render_rea_page_html.attributes`의 속성 이름 | 실제에 `transform` 더 있음, d01은 `href`·`preserveAspectRatio`도 | 둘 다 | 구현 차이(`transform`): docengine이 장평을 글자 변환으로 그린다. 기준의 `data-band`·`data-end`는 뜻을 몰라 내지 않는다(빠진 것은 차이로 세지 않는다). 표본 차이(`href`·`preserveAspectRatio`): d01 그림 |
| `render_text.layout.line_marks.marks`, `chunk_document_plain.line_marks.marks` | 줄 표지가 다름 | 둘 다 | 표본 차이: 줄 표지는 글 속 기호와 칸 경계(`\|`)의 수만 남긴다. 표 열 수가 회사 표본 3열, d01 5열, law_17649223 24열이고, 원문 기호가 회사 표본 「>」, d01 「-」, law 「<개정 …>」「*」로 다르다. 머리 행 구분 줄(`\|---\|…`)은 두 쪽 모두 있다 |
| `write_okf_files.body.line_marks.marks`의 줄 표지 | 줄 표지가 다름 | 둘 다 | 표본 차이: 위 행과 같은 표 열 수·원문 기호에 더해 d01은 제목 줄의 `#`이 있다. OKF 본문은 청크 글 그대로다 |
| `docparse.chunk.model.Chunk.heading_text`·`section_path[]`, `docparse.document.Element.level`·`section_path[]` | 기준 None·빈 tuple / 실제 str·int | d01 | 표본 차이: d01에는 제목이 있고 회사 표본에는 없다 |
| `docparse.document.OkfDocument.metadata.<키 생략>` | 기준에 없음 / 실제 str | d01 | 표본 차이: d01에는 머리말이 있다 |

`DOCPARSE_CONTRACT_JSON`을 주면 `tests/acceptance/test_req_cmp_002_contract_signatures.py`가 d01 표본에서 이 표 밖의 차이가 없는지 본다(허용 목록 `KNOWN_SHAPE_DIFFERENCES`가 이 표와 같다).

### 표 서식(TableLook)

`read_table_grid`는 정본 표마다 hwp 기록 위치(`source_paragraph`, TABLE 기록)를 열쇠로 `TableLook`을 만든다. 3차 회사 대조가 docparse 0.4.0 소스에서 읽어 준 규칙대로, 칸 크기·세로 정렬·테두리와 run의 장평·자간·밑줄은 정본이 아니라 원본 hwp 기록에서 읽는다. `docparse._table_look.HwpRecords`가 `read_table_grid` 한 번에 원본을 rea-hwp로 한 번 열고(이미 읽은 바이트를 받는다), 표 TABLE 기록 뒤 같은 수준의 칸 기록(LIST_HEADER)을 (행, 열)로 찾는다.

| 칸 | 계산 | 근거 |
|---|---|---|
| `text` 칸 | 표 요소 `Cell.text` | 1·2차 대조 |
| `left`·`right`·`top`·`bottom` | 칸 기록의 테두리·배경 번호로 찾은 BORDER_FILL의 네 변. 선 종류 코드 0은 `None`, 1~17은 HWPX 이름표(`NONE`, `SOLID`, `DOT`, `DASH`, `DASH_DOT`, `DASH_DOT_DOT`, `LONG_DASH`, `CIRCLE`, `DOUBLE_SLIM`, `SLIM_THICK`, `THICK_SLIM`, `SLIM_THICK_SLIM`, `WAVE`, `DOUBLE_WAVE`, `THICK_3D`, `THICK_3D_LIFTED`, `3D`, `3D_LIFTED`)의 이름, 표 밖 코드는 `SOLID`다. 굵기는 굵기 번호의 mm 값 × 72/25.4를 줄이지 않고 쓴다(0.12mm는 0.3401…pt). 색은 `#RRGGBB` 대문자다 | 3차 대조 부록 A 2.1과 4절. 표 밖 굵기 번호는 docengine 엔진처럼 0.1mm로 둔다(추론, 공개 표본에서 보지 못했다) |
| `fill` 칸 | `CellInfo.background`를 대문자로 | 3차 대조: 일곱 문서 3,664칸 모두 같다 |
| `width_pt`·`height_pt` | 칸 기록에 저장된 폭·높이(HWPUNIT)를 100으로 나눈 값. 그려진 칸 크기가 아니다 | 3차 대조 4절(d01 「구분」 칸 docparse 2.82) |
| `vertical_align` 칸 | 칸 기록 속성 5~6번 비트 0·1·2를 `TOP`·`CENTER`·`BOTTOM`으로. 3은 빈 글 | 3차 대조 4절. 3은 명세에 없어 빈 글로 둔다(추론, 공개 표본에서 보지 못했다) |
| `runs` 칸 | 칸 문단(중첩 표 안은 뺌)의 정본 `TextRun`마다 `Run`. run 경계와 글꼴·크기·굵게·기울임·취소선·위·아래 첨자·색(대문자)은 정본 값이다 | 3차 대조: run 수가 같은 칸의 run 2,883개에서 이 값은 모두 같았다 |
| `runs[].ratio`·`spacing` | run 첫 글자에 걸린 원본 글자 모양(CHAR_SHAPE)의 한글 장평(%)과 한글 자간(부호 있는 %) | 값의 출처는 3차 대조 4절·부록 A 2.1. run의 첫 글자를 보는 것은 추론이다(아래 「회사에서 확인할 것」) |
| `runs[].underline` | run 첫 글자에 걸린 원본 글자 모양의 밑줄 종류가 1(글자 아래)일 때만 참. 0(없음), 3(글자 위), 명세에 없는 2는 거짓 | 추론. 3차 대조는 docparse가 거짓인 run에서 호환 계층이 참이었다는 것(775/2,883만 같음)만 밝혔다. d04 칸에는 밑줄 종류 2(모양 15)인 글자 모양 구간이 2,511개 있다 |
| `style` 칸 | `None`(계약 기본값) | 정본에 문단 모양이 없다 |

원본 칸 기록이나 글자 모양을 찾지 못한 칸·run은 폭·높이 0.0, 세로 정렬 빈 글, 테두리 `None`, 장평·자간 0, 밑줄 거짓이 되고, 그 수를 빈 값 칸 WARNING으로 따로 남긴다. d01~d04와 d11에서 그런 칸·run은 0개였다.

고치기 전후를 공개 표본 d01~d04(보고서의 일곱 문서 대조 가운데 이 기계에 있는 넷)에서 칸마다 맞대 본 결과는 다음과 같다(2026-11-16, 3차 대조 보고서와 같은 항목).

| 값 | d01 | d02 | d03 | d04 |
|---|---|---|---|---|
| 칸 / run | 30 / 25 | 766 / 923 | 441 / 240 | 2,208 / 2,245 |
| `text`·`fill`·`width_pt`, run의 글·글꼴·크기·굵게·기울임·색·취소선, run 수 | 모두 같음 | 모두 같음 | 모두 같음 | 모두 같음 |
| `height_pt`가 바뀐 칸(모두 작아짐) | 30 | 72 | 0 | 33 |
| `vertical_align`(전에는 모두 빈 글) | `CENTER` 30 | `CENTER` 731, `TOP` 35 | `CENTER` 441 | `CENTER` 2,204, `TOP` 2, `BOTTOM` 2 |
| 선 종류 `DOT` → `DASH`인 변 | 0 | 70 | 0 | 1,237 |
| 선 굵기 | `None`이 아닌 변은 모두 줄이지 않은 값으로 바뀜, `None` 여부는 모두 같음 | 같음 | 같음 | 같음 |
| `ratio`가 바뀐 run | 0 | 22(공백만 든 run 0 → 100 14개·0 → 90 6개, 89 → 90 2개) | 0 | 3(0 → 100, 70 → 60, 100 → 102) |
| `spacing`이 0에서 바뀐 run | 0 | 455 | 0 | 436 |
| `underline` 참인 run(전 → 후) | 0 → 0 | 3 → 3 | 0 → 0 | 2,245 → 3 |

89 → 90, 70 → 60, 100 → 102는 모두 run 하나에 장평이 다른 글자 모양이 섞인 경우다. 바뀌기 전 값과 바뀐 뒤 값이 모두 원본에 저장된 값이고, 전에는 글자가 많은 쪽 값을 냈으며 지금은 추론 규칙(run 첫 글자의 글자 모양)에 따라 첫 글자의 저장 값을 낸다. d02 0:2312 (1,0)·0:3818 (1,0)의 「◆ 쓰기능력 진단척도 개발」은 「◆ 」 2글자가 90, 나머지 12글자가 89다. d04 0:689 (2,1)의 「1.4」는 「1」이 60, 「.4」가 70이고, d04 0:4716 (0,0)의 「: 45억 6천만 달러 」는 앞의 「:」 쪽이 102, 나머지가 100이다.

d01~d12의 `build_document` 요소 목록과 `read_table_grid` 요소는 고치기 전과 같았다. d11에서 정본 파싱을 뺀 표 서식 단계는 3회 평균 3.34초에서 3.91초가 됐고, 파싱을 포함한 `read_table_grid`(약 20초)에서는 측정 흔들림 안이었다. d04는 0.44초에서 0.71초다(다른 작업과 기계를 함께 썼다).

### rea 서식 형식 2

`build_rea_layout`·`read_hwp_view`가 돌려주는 dict다. 키와 형은 2차 표본 출력 그대로이고, 값은 다음과 같다.

| 키 | 값 | 근거 |
|---|---|---|
| `format` 키 | 2 | 계약(REA_LAYOUT_FORMAT) |
| `docparse_version` 키 | `importlib.metadata.version("docparse")`와 같은 호환 계층 판 | 추론 |
| `rea_hwp_version` 키 | 정본 엔진 기록의 rea-hwp 판 | 추론 |
| `pages[]` | 정본 쪽마다 하나 | 표본 출력(쪽 1개 문서에서 1개) |
| `pages[].width_pt`·`height_pt` | 쪽 크기 | 추론 |
| `pages[].svg` | `docengine.view.svg.page_svg`. 그림은 `<image href="파일 이름">`으로 `image_dir`에 쓴 파일을 이름만으로 가리킨다. 그림 바이트의 SHA-256 16진 값에서 첫 16글자를 따고 확장자(`.png`·`.jpg`·`.gif`·`.svg`·`.bmp`, 모르는 형식은 `.bin`)를 붙여 파일 이름으로 삼는다. 같은 그림은 파일 하나다 | 3차 대조 부록 A 2.2. docparse는 BMP를 PNG로 바꿀 수 있으면 `.png`로 쓰지만 호환 계층은 바꾸지 않는다 |
| `pages[].text_layer` | `docengine.view.text_layer.text_layer`(투명 글 층 HTML 조각) | 추론. docparse 값의 모양은 모른다 |
| `pages[].text_lines[]` | 같은 요소·같은 기준선의 글자 조각을 묶은 글줄. `text`는 요소 글에서 그 줄이 덮는 범위(띄어쓰기 포함, 개요 번호처럼 요소 글에 없는 글자는 빠짐), `x_pt`·`baseline_pt`·`size_pt`·`width_pt`는 글자 조각 위치, `paragraph`는 그 요소의 hwp 기록 위치(`구역:순번`). 요소에 속하지 않은 장식 글자는 넣지 않는다 | 키와 `paragraph` 모양(`9:99`)은 표본 출력, 묶는 단위는 추론 |

`render_rea_page_html`은 쪽마다 `<div class="page" data-page=…>` 안에 쪽 SVG와 투명 글줄 SVG(`<text data-source-paragraph=…>`)를 넣는다. `image_url`을 주면 쪽 SVG의 그림마다 `href`의 파일 이름을 HTML 해제해 `image_url`에 넘기고, 돌려받은 값(agent-w는 그림 폴더의 파일 이름 → data: URI 사전을 넘긴다)으로 `href`를 바꾼다.

### OKF 파일

`write_okf`는 청크마다 `<원본 이름 줄기>-<4자리 차례>.md`를 쓴다. 머리말은 `---` 사이에 키 10개를 JSON 표기 값으로 쓰고(YAML로도 읽힌다), 본문은 청크 글이다.

| 머리말 키 | 값 | 근거 |
|---|---|---|
| `type`·`description` | 빈 문자열 | 뜻을 모른다 |
| `tags` 키 | 빈 목록 | 뜻을 모른다 |
| `title` 키 | 청크 절 제목, 없으면 원본 이름 줄기 | 추론 |
| `sources` 키 | `[원본 이름]` | 추론 |
| `generated` 키 | `generated_at`(없으면 지금 시각, UTC)의 ISO 표기 | 추론 |
| `docparse_chunk_index`·`docparse_section_path`·`docparse_page_start`·`docparse_page_end` | 청크 차례, 절 경로, 쪽 범위 | 키 이름에서 추론 |

### 빈 값으로 둔 칸

뜻을 모르거나 정본에 없어 계약의 형에 맞는 빈 값을 둔 칸과, 값은 있지만 근거로 삼은 docparse 값과 뜻이 다른 칸이다. agent-w는 서식 보기·표 구조를 넓은 `except Exception`으로 받아 넘어가므로, 빈 값이 조용히 쓰이지 않도록 이 칸이 든 결과를 낼 때마다 로거 `docparse.extractors.hwp.extract`에 WARNING 「docparse 호환 계층의 빈 값 칸: 이름(칸)」을 한 번 남긴다. 고치기 전에도 이 호출들은 미완성 호출이나 빈 `tables` WARNING을 한 번씩 남겼으므로 호출당 경고 수는 같다.

| 호출 | 빈 값 칸 |
|---|---|
| `extractor_for(path)`(hwp) | `HwpExtractor.strict`·`visible_tables`(`False`) |
| `read_table_grid(path)`, `read_hwp_view(path, image_dir)` | `CellLook.style`(`None`). 원본 칸·글자 모양 기록을 찾지 못한 칸·run이 있으면 그 수를 적은 WARNING이 하나 더 남는다 |
| `read_table_shapes(path)` | `TableShape.readable`(`False`) |
| `write_okf(chunks, out_dir)` | 머리말 `type`·`description`(`""`), `tags`(`[]`) |
| `render_rea_page_html(layout)` | `data-band`·`data-end` 속성(내지 않음) |

## 청크

- `chunk_document`는 정본이 아니라 `document.elements`에서 청크를 만든다. OKF 요소를 docengine 요소로 되돌려 docengine `chunk`(맥락 머리 없이)를 부르고, 청크에 든 요소의 OKF 값으로 나머지 칸을 채운다. 그래서 agent-w가 `dataclasses.replace`로 고친 요소와 손으로 만든 문서도 그대로 나뉜다.
- 칸 대응: `source_name`은 `source`의 파일 이름, `source_kind`·`doc_id`는 문서 값, `role`은 문서 역할(`body` 등)이다. `heading_text`는 절 경로 끝이고 없으면 `None`, `section_path`는 tuple이다. `page_start`·`page_end`는 청크 요소 가운데 쪽을 모르는 요소가 하나라도 있으면 `None`(docparse 규칙, 회사 필드 대응표)이고, `reading_order_start`·`_end`는 요소 `reading_order`의 최솟값·최댓값이다.
- 그림은 캡션 글만 청크에 들어간다. docparse 청크가 그림을 어떻게 쓰는지 확인하지 못했다.
- 표는 병합 칸이 있어도 파이프 표로 낸다. 칸마다 줄바꿈을 `<br>`로 잇고 칸 안의 이어진 공백은 하나로 줄이며, 병합으로 덮인 자리는 빈 칸이다. 근거는 2차 대조(docparse markdown 청크는 병합 칸 표도 파이프 표와 `<br>`)이고, 덮인 자리를 비우는 것은 추론이다. md 칸에서는 빈 줄을 뺀다.
- `text_style="plain"`(agent-w가 임베딩용 글에 쓰는 값)은 docengine md에서 표기를 걷어 낸 글이다. 제목 표지(`#`)와 강조 표지(`**`), 백슬래시 이스케이프, 빈 줄을 지운다. 표는 `render_text`처럼 행마다 「\| 칸 \| 칸 \|」 한 줄이고 머리 행 다음에 구분 줄이 있으며, 칸 안 `<br>`과 이어진 공백은 공백 하나다. 근거는 2차 대조 계약 JSON의 줄 모양이다(plain 청크와 `render_text`가 모두 빈 줄 0, 표 행과 구분 줄 하나). docengine이 상한보다 긴 행을 글 조각으로 나눈 첫 조각처럼 끝 `|`가 없는 행은 마지막 칸 글까지 남기고 닫는 `|`를 붙이지 않는다. 둘째 조각부터는 「| 」로 시작하지 않아 표 행 모양으로 바꾸지 않지만, 그 안의 칸 줄바꿈 `<br>`도 공백 하나로 바꾼다.
- plain에서 칸 줄바꿈 `<br>`과 글자로 쓴 `<br>`은 이스케이프로 가른다. docengine md는 문단과 칸 글에 든 「<」(영문자 앞)를 「\<」로 이스케이프하므로, 이스케이프되지 않은 `<br>`은 칸 줄바꿈뿐이다. 그래서 문단이나 칸에 글자로 든 `<br>`은 plain에서도 `<br>`로 남는다. 한계: 상한 안에 공백이 없어 docengine이 상한 위치에서 자른 조각이 칸 줄바꿈 `<br>` 가운데에서 갈리면 `<b`와 `r>`가 다른 줄이 되어 공백으로 바꾸지 못한다. 위 「머리 행 유실과 plain `<br>`을 고친 전후」의 136건에서는 이런 곳이 없었다.
- 상한(`ceiling`)보다 긴 청크 글은 상한 안의 마지막 줄 경계에서 나눈다. 한 줄이 상한보다 길 때만 그 줄 안의 마지막 공백에서 자르고, 구분 줄(`| --- | … |`)은 가운데를 자르지 않는다. 어느 위치든 앞뒤 조각 모두에 공백·`|`·`-` 밖의 글자가 남는 곳만 쓰고, 그런 곳이 없으면 상한에서 자른다. 나눈 조각을 이으면 원래 글과 같다. docengine 청크 나누기가 데이터 행이 없는 파이프 표(머리 행과 구분 줄뿐)는 상한보다 길어도 자르지 않고 내기 때문에 둔 단계이고, 나눈 청크들은 같은 요소 범위(`reading_order_start`·`_end`)를 가진다.
- 위 규칙끼리 부딪치는 경우가 있다. d11에는 데이터 행 없이 머리 행 1,194자와 구분 줄 7자로 된 1,202자 기록이 있는데, 줄 경계에서 자르면 구분 줄만 든 청크가 남는다. 이때는 내용 없는 청크를 만들지 않는 쪽을 골라 머리 행 안에서 자른다.
- docengine 청크 나누기(`_split_gfm_table`)는 먼저 표의 모든 데이터 행을 보고, 머리 행·구분 줄과 함께 상한에 들어가는 행이 하나도 없을 때만 표 첫머리(첫 행의 조각 앞)에 머리 행과 구분 줄을 따로 조각으로 낸다. 들어가는 행이 하나라도 있으면 그 행의 묶음에 머리 행이 붙으므로 따로 내지 않는다. 머리 행이 빈 칸뿐이면(xlsx 표에 있다) 따로 내도 내용 없는 조각만 되므로 내지 않는다. 머리 행과 구분 줄이 함께 상한을 넘으면 머리 행만 공백에서 나누고 구분 줄은 마지막 조각에 붙인다. 그 마지막 조각에 공백·`|`·`-`·`:` 밖의 글자가 없으면(닫는 `|`나 빈 칸뿐이면) 앞 조각을 마지막 내용 단어 앞에서 다시 잘라 구분 줄과 함께 내므로, 내용 없는 조각을 만들지 않는다. 한계: 머리 행 끝의 빈 칸들만으로 구분 줄을 뺀 몫을 넘는 표와 구분 줄 하나가 상한보다 긴 표(상한 1,200자면 200칸 안팎)는 그대로 자르므로 내용 없는 조각이 남을 수 있다. 머리 행을 넣을 자리가 있는 조각마다 머리 행을 되풀이하는 동작은 그대로다. 고치기 전에는 이런 표의 머리 행이 어느 청크에도 들어가지 않았다(위 「머리 행 유실과 plain `<br>`을 고친 전후」).
- `markdown`·`plain` 밖의 `text_style`은 미완성 호출로 처리한다.
- 확인하지 못한 docparse 청크 규칙: 하한 80자, `unplaced` 요소 처리, 청크를 나누는 기준.

## 2차 대조 4·5절의 차이별 처리

2026-11-13에 받은 2차 대조(공개 저장소 develop의 커밋 b824314를 docparse 0.4.0과 대조) 보고서 4·5절의 차이마다 호환 계층에서 맞췄는지와 그 이유를 적는다. 「맞춤」의 근거 값은 공개 rhwp 표본으로 이 저장소에서 확인했다. docengine 자체 출력(공통 규격 md, 청크, 정본)은 바꾸지 않았고 호환 계층의 변환·렌더 단계에서만 맞췄다.

| 보고서 위치 | 차이 | 처리 | 이유와 근거 |
|---|---|---|---|
| 4절 중첩 표 | 표 수·칸 수 | 같음 | 31건 모두 같았다 |
| 4절 중첩 표 | 중첩 표 글을 바깥 칸에 넣지 않음 | 같음 | 두 쪽 모두 넣지 않는다 |
| 4절 중첩 표 | 머리말 안 표의 차례(d08, d09) | 맞춤 | `read_table_grid`가 머리말·각주 안 표를 원본 기록 위치 차례로 본문 요소 사이에 넣는다. d08 `0:27`, d09 `0:20`이 첫 표다. `build_document`도 3차 대조 부록 A 1.5에 따라 머리말·꼬리말 안 표를 기록 위치에서 본문 표 요소로 낸다(d09 `0:20`은 reading_order 2, docparse와 같음. 위 「머리말·꼬리말」 행) |
| 4절 중첩 표 | 표 `source_paragraph`가 대부분 1, 캡션이 있으면 더 차이 남 | 맞춤 | 표는 컨트롤 기록이 아니라 캡션 기록 다음의 TABLE 기록이다. d01 `0:75`, d02 `0:29`가 보고서의 docparse 값과 같다. 31건 전체가 같은지는 회사에서 확인한다 |
| 4절 중첩 표 | 각주 문단의 `source_paragraph`(d01 0:54 대 0:60) | 맞춤 | 각주가 주인 문단에 붙으면 그 요소의 기록이 곧 주인 기록이고, 제목 뒤 따로 된 각주 문단도 주인 기록을 쓴다 |
| 4절 중첩 표 | 같은 글이 여러 번 나오는 문단의 `source_paragraph` | 맞추지 않음 | 같은 글끼리 짝을 지은 비교에서 생긴 차이로 보이며, 어느 쪽 값이 다른지 보고서에 없다 |
| 4절 중첩 표 | 칸 글: 목차 줄의 채움선(docparse `……1`, 호환 탭) | 맞추지 않음 | 채움선 점은 원본 글자가 아니라 탭의 그리기 모양이다. 점을 넣으면 원본에 없는 글자를 지어낸다 |
| 4절 중첩 표 | 칸 글: 칸 첫머리 빈 줄 | 맞춤 | 칸 글은 칸 문단마다 한 줄이고 빈 문단도 빈 줄이다. 공백 글자만 바뀌고 글자는 그대로다 |
| 4절 중첩 표 | 칸 글: 칸 안 각주 | 맞춤(3차 대조 뒤, 참조 표지는 추론) | 참조 문단 줄 뒤에 각주 안 문단 글을 표지 없이 한 줄씩 넣는다(부록 A 1.9). 참조 문단 줄의 「국가4)」 같은 본문 참조 표지는 남긴다. 근거는 둘이다. 부록 A 1.10에서 참조 표지는 각주 컨트롤이 문단 글 제자리에 내는 번호 글이고 칸 안·밖을 가르지 않으며, 1.9가 칸 안에서 빼는 것은 주석 줄과 그 줄 머리의 표지다. 또 3차 대조 5절은 칸 글이 다른 88개의 원인으로 「칸 안 각주 뒤 줄바꿈」을 들었을 뿐 참조 표지 유무를 들지 않았다 |
| 4절 중첩 표 | 칸 글: 사용자 정의 영역 글자(docparse는 그대로, 호환은 옛한글·기호로 바꿈) | 맞추지 않음 | 정본이 바꾼 글을 사용자 정의 영역 글자로 되돌리려면 원래 글자가 필요하고, 그 글자는 글꼴 없이는 보이지 않아 검색 글에서 사라진다(1차 대조 d12의 「글 3.0」) |
| 4절 빈 칸 표기 | 빈 문단만 있는 칸(docparse `"\n"`, 호환 `""`) | 맞춤 | 위 칸 글 규칙과 같다. 공백 글자뿐인 문단도 빈 문단으로 다뤄 줄바꿈만 남기고 공백 글자는 내지 않으며, 문단 하나뿐인 공백 칸은 `""`이다. 근거: 보고서의 두 쪽 빈 칸 수 차이(8,939 대 8,961)와 줄바꿈 칸 수(21)를 맞대면 docparse에서 공백 글자가 든 칸은 31건 전체에서 1개 안팎이다. d01~d12의 칸 수는 「공백 글자뿐인 칸 문단」 |
| 4절 빈 칸 표기 | `render_text`의 빈 칸 `\|  \|` | 같음 | 두 쪽 모두 같다 |
| 4절 표 줄 모양 | `render_text` 머리 행 다음 구분 줄 | 맞춤 | `\| --- \| --- \|`를 머리 행 다음에 낸다 |
| 4절 표 줄 모양 | 칸 안의 이어진 공백 | 맞춤 | `render_text`와 md·plain 청크의 칸에서 이어진 공백(줄바꿈 포함)을 공백 하나로 줄인다. 요소의 칸 글(`Cell.text`)은 원본 그대로다 |
| 4절 표 줄 모양 | markdown 청크의 병합 칸 표(docparse 파이프 표와 `<br>`, 호환 HTML 표) | 맞춤 | 파이프 표로 낸다. 덮인 자리를 빈 칸으로 두는 것은 추론이다 |
| 4절 표 줄 모양 | plain 청크의 문단 사이 빈 줄 | 맞춤 | 빈 줄을 지운다. 계약 JSON의 plain 줄 모양에 구분 줄이 있어 plain에서도 구분 줄을 남긴다 |
| 4절 캡션 | 표 캡션이 표 앞 문단이고 번호가 채워짐 | 맞춤 | 표 캡션은 표 바로 앞 paragraph이고 표 `caption`은 `None`이다. 자동 번호는 원본 자동 번호 컨트롤의 번호를 그 자리에 넣는다(d12 「표 1 자료형」) |
| 4절 캡션 | 그림 캡션 | 같음, 번호는 맞춤 | 그림 `caption` 칸에 두고 번호를 채운다(d12 「그림 43 레코드 구조」) |
| 4절 캡션 | 표 위의 단위 줄(d15 「(단위: 천 명, %)」) | 맞춤 | 한글은 단위 줄을 표 캡션으로 저장하므로 표 캡션 규칙대로 표 앞 문단이 된다(d01 「(단위: 조 원)」). d15는 공개 표본 대응이 없어 그 문서로는 확인하지 못했다 |
| 4절 캡션 | caption이 있는 요소 수(49 대 537) | 맞춤(보고서 값과는 비교하지 않음) | 표 캡션을 표 앞 문단으로 옮겨, 공개 말뭉치 415건에서 caption이 있는 요소가 641개에서 그림 91개로 줄었다(「출력 모양을 맞춘 전후」). 이 근거는 공개 말뭉치의 전후 수이고, 보고서 31건의 docparse 값 49와 같은 문서로 비교한 값이 아니다. 31건에서 수가 맞는지는 회사에서 확인한다 |
| 4절 각주 | 각주 자리(따로 된 문단 대 주인 문단 글 안) | 맞춤 | 주인 문단 글 끝에 줄바꿈 뒤로 붙인다. 주인이 호환 계층의 제목이면 제목 바로 뒤 따로 된 문단이다(d10 「1. Global1)」 뒤 9개, 정본 문단에서 올린 d01 「※ 연금 재정 전망1)」 뒤 1개) |
| 4절 각주 | 본문 안 참조 번호 | 맞춤 | 원본 각주 컨트롤의 글자 위치에 표지를 넣는다 |
| 4절 각주 | 미주의 사용자 번호 모양(d09 「문1）」) | 맞춤 | 각주 컨트롤의 앞·뒤 장식 문자를 쓴다. 번호 모양 값은 아라비아 숫자만 낸다(공개 말뭉치에 다른 모양이 없다) |
| 4절 각주 | d10의 「(주:」 개수(210 대 274) | 맞춤(3차 대조 뒤) | 3차 대조 부록 A 1.9가 원인을 밝혔다. 표 밖 각주 224개가 문단 210개에 걸려 문단마다 한 줄로 묶이고, 칸 안 각주 50개는 칸 글에 든다. 호환 계층도 표 밖은 묶어 d10 요소 글의 「(주:」가 210개, 각주 머리가 224개(둘 이상 묶인 줄 10개)다. 칸 안 50개는 「(주: …)」 줄 없이 각주 글만 칸 글의 줄로 담아, render_text와 plain 청크의 「(주:」도 210개다. 각주는 하나도 버리지 않는다 |
| 4절 각주 | 수식을 문단 끝에 모음 | 맞춤 | 원본 수식 컨트롤의 글자 위치에 넣는다. 다시 이은 글이 정본과 다른 문단만 끝에 붙이며, 공개 말뭉치에서 그런 문단은 0개였다(「출력 모양을 맞춘 전후」) |
| 4절 제목 단계 | d01·31건의 제목 단계, 제목 수 961 대 454, 제목 0개 문서 7건 | 일부 맞춤 | 3차 대조가 밝힌 docparse 규칙(스타일 이름, 개조식 묶음 승격, 「※」 줄)으로 바꿨다(headings4 노드). 공개된 회사 13건에서 d01·d03·d09·d12·d27의 제목 수와 단계, d04 문서 제목 줄, d10 「※」 제목 3개, d11의 장·간지 제목과 「제1절」 문단이 docparse 예와 같다. d10(138 대 148)과 d11(427 대 279)은 수가 다르다. 제목 0개 문서 7건은 공개 말뭉치에 없어 확인하지 못했다. 규칙과 측정은 docs/mission/compat-headings.md |
| 4절 제목 단계 | 제목 요소 자신의 `section_path` | 맞춤 | 제목 요소 경로에서 자신을 뺀다. 청크 경로는 제목 자신을 포함한다(두 쪽 같음) |
| 5절 | 쪽이 채워진 청크(30% 대 99.9%) | 맞추지 않음 | docparse가 어느 요소에 쪽을 두는지 보고서와 계약 JSON에서 알 수 없다. 아래 「회사에서 확인할 것」 |
| 5절 | 요소 수와 선 없는 표를 문단으로 풂(표 1,051 대 1,685) | 맞춤(3차 대조) | 위 「선 없는 표」. 공개 표본 13건(d01~d12, d27)에서 표 1,188→878, 요소 7,844→8,374로 docparse 쪽으로 옮겼다. 31건 값은 회사에서 다시 측정한다 |
| 5절 | 글자 다중집합(호환에만 6,974자, docparse에만 1,480자) | 일부 맞춤 | 호환에만 있는 글자는 목차 채움선·사용자 정의 영역 글자 변환에서 나오며 위 두 행처럼 맞추지 않는다. docparse에만 있는 글자 가운데 참조 번호·캡션 번호는 이번에 넣었다 |
| 5절 | 그림 요소 수(563 대 483) | 맞추지 않음 | 원인을 보고서도 확인하지 못했다. 아래 「회사에서 확인할 것」 |

## 회사에서 확인할 것

2차 추출 JSON으로 예외의 `code`, 데이터 클래스의 `frozen`, 서식 보기·OKF·평가 호출과 `render_text`·plain 청크의 출력 구조가 들어왔다. 다음 대조에서 확인할 것은 아래와 같다. 추출 스크립트로 뽑는 값은 키 이름과 형, 줄의 표지 문자만 남고 글은 남지 않는다.

### 출력 모양과 기록 위치

compat-output 노드가 보고서와 계약 JSON으로 정하지 못한 것이다.

1. 쪽: docparse가 `page`를 두는 요소와 두지 않는 요소의 규칙(청크 30%만 쪽이 채워짐). 요소 종류별(문단·제목·표·그림)로 쪽이 있는 비율을 센다.
2. 선 없는 표(3차 대조로 규칙을 받아 호환 계층에 넣었다): 31건에서 호환 계층 `build_document`의 표 수·요소 수와 3차 대조 1.2절 분류(통째로 남음·조각·섞임·문단으로 폄·흔적 없음)를 docparse와 문서별로 맞댄다. 위 「선 없는 표」의 추론한 곳 가운데 펴는 단위(행마다 문단 하나인지), 조각의 행 번호를 0부터 다시 세는지, 들여쓰기 열을 버리는 규칙, 풀린 행 그림의 `table_cell`(배치용 틀의 그림이 칸 자리를 지니고 나왔다가 비워지는지, 1칸 행 그림이 처음부터 비는지)을 docparse 출력에서 확인한다. 공개 표본 d11은 「흔적 없음」이 docparse와 같은 189이고 「조각」은 101(docparse 105)이다.
   - 행 걸침 칸: 호환 계층은 같은 칸이 덮는 행들을 한 묶음으로 보고 그 가운데 표 행이 하나라도 있으면 표 행 묶음으로 둔다(추론). 행마다 따로 판정하는 해석이면 d11 「조각」이 101에서 103이 되어 docparse 105에 가까워진다. docparse가 행 걸침 칸을 어떻게 다루는지 확인한다.
3. 그림 수 차이(563 대 483): docparse에만 있는 그림 요소의 위치(`source_paragraph`)와 종류.
4. 표 `source_paragraph`가 TABLE 기록이라는 규칙이 31건 전체에서 맞는지, 그림의 `source_paragraph`가 어느 기록인지.
5. 머리말 표의 `reading_order` 값. 3차 대조 부록 A 1.5가 답했고 호환 계층에 넣었다(d09 `0:20`이 reading_order 2). 꼬리말 안 표와 구역마다 다른 머리말은 31건에 없어 확인하지 못했다.
6. 공백 글자만 있는 칸 문단을 docparse가 칸 글에 그대로 두는지, 칸 끝의 빈 문단을 남기는지.
7. markdown 청크에서 병합으로 덮인 자리를 docparse가 빈 칸으로 두는지, 칸 안 빈 줄을 `<br>`로 남기는지.
8. 주인이 제목인 각주를 docparse가 언제나 제목 뒤 따로 된 문단으로 내는지(d01·d10 밖의 문서).
9. d10의 「(주:」 개수 차이(210 대 274)의 원인. 3차 대조 1.9가 답했다. 칸 안 각주 50개의 글이 칸 글에 실제로 든 것은 docparse가 하나씩 대조하지 못했으므로, 호환 계층이 풀린 문단 줄로 낸 26개(칸 글 24개)의 자리가 docparse와 같은지 다음 대조에서 본다.
10. 각주·미주 번호 모양이 아라비아 숫자가 아닌 문서에서 docparse가 내는 표지.

### 호출·표 서식·제목

compat-calls 노드가 고친 호출과 표 서식, compat-headings·headings4 노드가 고친 제목 판정에서 확인할 것이다.

1. 표 서식: docparse `CellLook.height_pt`가 원본에 저장된 칸 높이인지(d01 「구분」 칸 docparse 2.82, docengine 12.82), `vertical_align`·`ParagraphStyle` 값을 agent-w가 쓰는지, `SOLID` 밖 선 종류 이름(예: `DOUBLE_SLIM`), `Run.spacing`이 hwp 자간 값인지, `Run.ratio`가 원본 글자 모양의 장평인지(docengine은 그려진 장평 가운데 가장 많은 글자를 그린 값을 쓴다), 흰색 채움(#FFFFFF)도 `fill`로 내는지.
2. rea 서식 형식 2: `text_lines`를 묶는 단위(줄인지 글자 조각인지), `text`에 개요 번호가 드는지, `text_layer` 값의 모양, 그림 파일 이름 규칙과 `svg`가 그림을 가리키는 방법, `docparse_version`·`rea_hwp_version` 값.
3. 쪽 HTML: agent-w가 쪽 HTML의 `style`(@font-face)과 `transform`(장평)을 그대로 받아 쓰는지, `data-band`·`data-end`를 읽는 곳이 있는지, `image_url`에 넘기는 dict의 키.
4. `split_note_line`의 실제 규칙과 두 값의 뜻. 이 호출로 실패하던 agent-w 시험 36건이 이 규칙으로 통과하는지.
5. `HwpExtractor`의 `strict`·`visible_tables` 뜻과 기본값, 메서드 출력, hwp 밖 형식에 `extractor_for`가 돌려주는 추출기.
6. `read_grade_signals`가 세는 범위(머리말·각주를 넣는지, 중첩 표의 뜻), `read_table_shapes`의 `merged_cells` 규칙과 `readable` 판정.
7. `write_okf`의 파일 이름 규칙, `type`·`description`·`tags`·`title`·`sources` 값, 본문 줄 구조(표본에서 50줄 가운데 빈 줄 24줄).
8. 깨진 파일의 code: 깨진 hwp에 parse_error를 기대하던 agent-w 시험 5건이 통과하는지, hwp 밖 아는 확장자(.pdf·.pptx·.xlsx·그림)의 깨진 파일에도 docparse가 `parse_error`를 내는지.
9. `Border`를 위치 인자로 만들다 import 단계에서 막혔던 agent-w 시험 파일 2개(202건)가 수집되고 통과하는지, `Border`가 frozen인지.
10. render_text·plain 청크의 줄 구조(2차 표본에서 받았다). 표 줄 모양의 차이는 위 「표본 출력 구조 비교」에 있다.
11. 스크립트가 아직 뽑지 않는 것: `module_all`에 이름만 있는 `docparse.layout`의 `Gradient`·`ImageLook`·`runs_for`, `docparse.outline`의 `flatten_grid`·`flatten_layout_text`·`gather_text`·`normalize`·`resolve_heading_levels`·`structure_lists`, `docparse.render`의 `KEY_LINE`·`MERGE_NOTE`·`TEXT_BETWEEN`·`render_md`, `docparse.render_rea`의 `ReaPage`·`render_rea_pages`, `docparse.extractors.select.KNOWN_EXTENSIONS`, `docparse.layout.Layout`의 필드. 이 이름들은 호환 계층에 만들지 않았다.
12. 확인할 규칙: docparse가 `OkfDocument.title`을 채우는 경우, 중첩 표의 차례와 중첩 표 글을 어느 쪽(바깥 칸·중첩 표)에 두는지, `release_orphan_cell_pictures`의 규칙, docparse 청크의 하한 80자와 `unplaced` 처리, 표의 `source_paragraph`가 어느 기록인지.
13. 제목 비교: 3차 대조가 docparse의 제목 규칙을 알려 주었고 호환 계층을 그 규칙으로 바꿨다(headings4 노드). 2차에 물은 다섯 가지(표 밖·글상자 안 문서 제목 줄, 글상자 안 장·절 제목, 시험지 과목 상자, 「※」 줄, d09·d27이 제목 0개 목록에 없는 까닭)는 3차 보고서 4절이 답했다. 다음 대조에서 확인할 것은 보고서에 없어 추론으로 정한 갈래다.
   - 스타일이 제목이어도 글이 길면 제목이 아닌지와 그 상한. 호환 계층은 40글자를 넘는 스타일 제목 줄을 문단으로 낸다. 상한을 빼면 공개 13건의 `개요 N` 스타일 제목만 309개가 되어, 보고서가 준 31건 전체의 `개요 1`~`개요 7` 293개를 넘기 때문에 넣었다(넣으면 283개). 상한 값은 보고서의 다른 사실로도 좁혀진다(hwphead6): 31건 docparse에서 「※」로 시작하는 제목은 4개이고 그 가운데 d10의 3개가 `개요 4` 스타일이다. 호환 계층의 d10 `개요 N` 스타일 「※」 줄은 길이가 26·35·37·55·62·63·69·79·126글자이므로, 상한이 37 이상 55 미만이어야 d10의 「※」 제목이 3개가 된다. 40은 이 범위 안이다. 상한을 55 이상으로 올리면 d10 제목 수는 docparse 148에 가까워지지만(상한 80에서 146) 「※」 제목이 4개 이상이 되고, 상한 80부터는 13건의 `개요 N` 제목만 295개가 되어 31건 합 293개를 넘는다. 상한이 정확히 몇 글자인지는 확인하지 못했다.
   - 스타일 이름에 단계가 없는 제목(「소제목」「표제목」「장-제목」「++간지제목」 등)의 단계를 정하는 공용 규칙(`resolve_heading_levels`). 호환 계층은 모두 1단계로 둔다.
   - 개조식 묶음과 부모를 정하는 방법: 같은 표지 줄이 번호 1로 다시 시작하면 새 묶음인지, 기호 사이의 차례(□·■ > ○ > - > ·), 항목 하나뿐인 묶음을 올리는지, 「제N장·절·조」 줄을 다른 번호 줄처럼 묶음 표지로 보는지(호환 계층은 본다), 스타일 제목이 열린 묶음을 닫는지와 올린 묶음의 단계(스타일 제목 단계 + 묶음 깊이).
   - 「딸린 내용」에 표·그림과 하위 항목이 드는지, 각주 줄이 붙은 항목을 「제목처럼 읽힘」에서 어떻게 보는지. 각주 줄을 붙인 글로 판정한다고 보면 d10 제목이 110개가 되어 docparse 148과 더 멀어져 넣지 않았다.
   - 목차 줄이 묶음 판정에서 빠지는지. 호환 계층은 목차 줄을 묶음에도 내용에도 넣지 않고, 목차 줄을 만나면 딸린 내용이 없는 맨 위 항목을 닫는다(hwphead6, 추론). 쪽 번호 없는 목차의 장 줄 아래에 뒤의 본문 묶음이 자식으로 들어가지 않게 하려는 규칙이다. 내용을 이미 가진 항목은 닫지 않는다. 목차 줄 꼴(끝의 「……」)인 본문 예시 줄이 d11 편람에 있어, 목차 줄마다 열린 항목을 모두 닫으면 d11 제목이 311개에서 331개로 늘어 docparse 279에서 멀어지기 때문이다.
   - 시험지 답지 줄(「① … ② … ③」)을 docparse가 어떻게 내는지. 호환 계층은 답지 줄을 따로 다루지 않아, 원 번호 묶음 조건을 채우면 제목으로 올린다(H1에서는 시험지 10건의 답지 줄 29개). d09(같은 연작, docparse 제목 0개)에는 같은 꼴의 답지 줄 58개가 본문 문단으로 있지만, 「①」 줄과 「④」 줄 사이에 아무것도 없어 「과반이 딸린 내용」 조건을 채우지 못하므로 지금 규칙에서도 제목이 되지 않는다.
   - d10·d11의 docparse 제목 목록(글, 단계, 머리 종류). 호환 계층은 d10 138개(docparse 148), d11 323개(279)를 낸다. d11은 「제N장·절·조」 제외 규칙을 지우기 전 427개였고, 그때 넘친 제목 표본 50개가 모두 짧은 번호 줄이어서 규칙 해석의 잘못을 찾지 못했다. d10의 제목 뒤 각주 문단은 호환 계층 34개, docparse 21개다.
   - 선 없는 표를 문단으로 푼 요소가 묶음 판정에 드는지와 d11 docparse 제목 가운데 풀린 표 행이 몇 개인지. 호환 계층은 묶음 승격을 완성된 요소 목록에서 돌려 풀린 문단과 펴진 문단도 대상으로 삼는다(together4에서 선 없는 행 풀기와 합쳤다. 합친 뒤 값은 docs/mission/together4.md).
   - 목차 표를 풀었을 때 목차의 장 줄을 어떻게 다루는지. d07은 목차가 표 안에 있어, 풀린 뒤 쪽 번호가 없는 장 줄(「Ⅰ. 사업개요」~「Ⅴ. 사업자 선정 방안」)이 목차 줄로 빠지지 않고 로마 숫자 묶음이 된다. 그 묶음이 본문 「1. 사업일반」 묶음의 부모가 되는데 딸린 내용 과반 조건을 채우지 못해, 호환 계층 제목이 61개에서 14개로 준다. docparse가 이 장 줄을 지우는지, 묶음을 장 줄에서 끊는지 확인한다. hwphead6이 위 목차 줄 규칙을 넣어 d07은 61개로 돌아갔다(headings4의 61개와 글·단계가 같다). d07은 docparse 값이 없는 문서라 이 규칙이 맞는지는 31건 가운데 목차 표가 있는 문서에서 본다.
   - 쪽 번호가 없는 차례 상자가 풀린 경우. H1의 `kr_156369238_189360878`은 부록 앞 차례 상자가 풀려 「1. 기업특성별 무역통계 작성 개요」·「2. 주요 용어 설명」·「3. 기업규모 분류 기준」이 번호 묶음이 되고, 딸린 내용이 「3.」에만 있어 묶음이 올라가지 않는다. 그 아래 □ 묶음 등 24개가 함께 문단으로 남는다(headings4 62개, 지금 38개). 목차 줄이 없어 위 목차 줄 규칙이 닿지 않고, 차례 상자를 알아볼 근거가 없어 호환 계층은 그대로 둔다(hwphead6). 31건에 같은 꼴의 문서가 있으면 docparse가 이 상자의 줄을 어떻게 내는지 본다.
   - 첫 번호(1, 가, ① 등)로 시작하고 모든 줄이 번호로 시작하는 여러 줄 문단(1열 표나 선 없는 칸에서 펴진 번호 목록)을 묶음 항목으로 보는지. 호환 계층은 항목이 아니라 앞 항목에 딸린 내용으로 센다(hwphead6, 추론). d10에서 「1. 이식 사례의 종류」로 시작하는 8줄 문단이 첫 번호 「1」로 바깥 번호 묶음을 끊고 1단계 제목이 되며 「가.~다.」 묶음을 둘로 나눴기 때문이다. 이 규칙으로 d10은 136개에서 138개가 된다(docparse 148). 첫 번호 조건을 빼면 시험지의 「③ …」「④ …」(답지 두 개를 한 문단에 담은 줄)와 d08의 「라. …」「마. 하도급」(한 문단 안의 두 줄)처럼 앞 항목에 이어지는 문단까지 내용이 되어, H1 시험지 9건에서 답지 줄 54개가 제목이 되고 d08이 40개에서 45개가 된다. 줄바꿈이 든 문단을 모두 내용으로 보는 넓은 해석은 d11을 311개에서 326개로 늘려 docparse 279에서 멀어지므로 넣지 않았다. docparse가 펴진 문단의 줄을 무엇으로 잇는지(줄바꿈인지 빈칸인지)와 그 문단의 첫 번호를 표지로 읽는지 확인한다.

### 3차 대조 뒤 남은 호출·표 서식 항목

3차 대조(2026-11-16)가 위 「출력 모양과 기록 위치」 8~10과 「호출·표 서식·제목」 1·3·4·9·11, 12의 `release_orphan_cell_pictures` 규칙에 답했다. 그 답으로 고친 뒤 남은 것과 새로 생긴 것은 다음과 같다.

1. 밑줄: docparse가 `Run.underline`을 글자 모양 밑줄 종류의 어떤 값에서 참으로 두는지. 호환 계층은 1(글자 아래)만 참으로 둔다(추론). 명세에 없는 종류 2(d02 칸에 모양 0인 구간 5개, d04 칸에 모양 15인 구간 2,511개)와 3(글자 위)에서 docparse 값을 본다.
2. run과 글자 모양: docparse run 하나가 글자 모양 구간 하나인지, 서식이 같은 이웃 구간을 합치는지. 호환 계층은 정본 run(글꼴·굵게 등이 같으면 합친다)의 첫 글자에 걸린 글자 모양에서 장평·자간·밑줄을 읽는다(추론). 3차 대조에서 run 수가 다른 칸이 3,664칸 가운데 806칸이었다.
3. 각주 번호 모양: 각주·미주 컨트롤의 번호 모양 코드를 docparse가 어느 바이트에서 읽는지. rea-hwp는 u32로 읽고 d09 미주 일부는 위 비트가 차 있어(예: 0x200000), 호환 계층은 아래 8비트만 본다(추론).
4. 칸 안 각주의 참조 표지: 호환 계층은 칸 글의 참조 문단 줄에도 「국가4)」 같은 본문 참조 표지를 남긴다(추론, 위 「4절 중첩 표」 줄). docparse 칸 글에도 표지가 남는지, 각주 글 줄이 참조 문단 줄 바로 뒤에 오는지.
5. `release_orphan_cell_pictures`를 `build_document` 안에서 부르게 된 뒤(together4) 31건에서 `table_cell`을 잃는 그림 수. 공개 13건 가운데 d01~d12에서는 34개가 잃었다. 배치용 틀의 그림이 틀 안 자리 (0, 열)를 지니는지도 함께 본다.
13. 그림의 `source_paragraph`: 3차 대조 부록 A 1.4는 그림 구성 요소 기록(그리기 개체 제어 머리가 아님)이라고 답했다. 호환 계층은 아직 컨트롤의 가장 앞 기록을 쓴다(d09 머리말 표 칸 그림이 호환 계층 `0:39`, docparse `0:41`). 이번 묶음에서 고치지 않았다.
6. agent-w가 쓰는 비공개 이름 `outline._LIST_BREAK`의 값과 형. 호환 계층에는 없다. agent-w 양식 읽기 시험 5건이 이 이름이나 `split_note_line`·`release_orphan_cell_pictures`의 새 동작으로 달라지는지 다시 돌려 본다.
7. 서식 보기 경로 실패 7건: 쪽 HTML의 그림 data URI는 `image_url` 규칙으로 고쳤다. d01에서 docparse는 `image_url`을 서로 다른 이름으로 4번 불렀고(부록 A 2.3), 호환 계층도 `build_rea_layout` 쪽 SVG의 그림 4개(png 1, jpg 1, svg 2)에 서로 다른 이름으로 4번 부른다(2026-11-16 측정, 원본 BIN_DATA는 3개). 네 이름이 docparse와 같은 그림을 가리키는지는 확인하지 못했다. 남은 「쪽 수 0 대 9」, 「다른 형식의 서식을 409로 거절하지 않음」, 「옛 판 서식 제공」, `KeyError: 'items'` 2건, 색인 오류 1건의 근원 예외와 시험이 기대하는 값. 판·형식 거절은 `docparse_version`(호환 계층은 `1.0.0.dev0+docengine.<판>`)과 `format`을 비교하는 경로로 짐작하지만 확인하지 못했다.
8. 표 격자 시험 3건: 칸 글의 줄바꿈 위치는 4번의 칸 안 각주 처리나 공백만 다른 칸 3,812개와, 기본 출력에서 풀리는 틀 수(5 대 1)는 선 없는 행 풀기와 관계가 있어 보인다(추정). 문맥 수(15 대 14)는 원인을 모른다.
9. 그 밖 3건: 파일을 찾지 못한 2건은 시험이 추출기 메서드를 갈아 끼우는데 호환 계층의 `read_table_grid`는 `HwpExtractor.extract_with_layout`을 거치지 않아서 생긴 것으로 보인다(추정). 그 메서드가 돌려줄 `Layout`을 채우는 규칙을 모른다. 읽지 못하는 형식의 분류 1건은 원인을 모른다.
10. `parser_version`·`docparse_version`: agent-w가 이 값을 문자열로 비교하는지, 판 비교(`packaging.version`)로 비교하는지. 저장된 서식의 판 비교가 7번의 「옛 판 서식 제공」「409 거절」 실패와 이어지는지.
11. `runs_for`의 규칙. agent-w는 쓰지 않는다.
12. 표 서식의 드문 값: 굵기 번호가 표 밖(16 이상)일 때와 세로 정렬 비트 값이 3일 때의 docparse 값, BMP 그림을 PNG로 바꾸는 조건.

## agent-w 호출 모양

회사 심층 리뷰 2.4절 표의 「agent-w가 부르는 모양」을 `tests/acceptance/test_req_cmp_005_agentw_call_shapes.py`의 시험 23개로 옮겼다(agent-w 코드와 파일 경로는 옮기지 않았다). 회사가 쓴 호출 스크립트는 받지 못해 23개의 묶음은 표에서 다시 짰다. 시험은 「docparse 0.4.0과 같은 결과인지」를 보므로, 고치기 전 코드는 이 시험에서 0개가 통과했다(회사 스크립트는 「호출이 끝났는지」를 세어 5개였다). `release_orphan_cell_pictures`가 3차 대조의 규칙으로 동작하게 된 뒤 23개가 모두 통과한다.

`test_02`의 기대값은 docparse 0.4.0과 다르다. docparse는 `"0.4.0"`을 내지만 호환 계층은 아래 판 규칙을 따른다.

## 미완성 호출과 로그

agent-w는 서식 보기와 표 구조를 넓은 `except Exception`으로 받아 경고만 남기고 넘어간다(회사 리뷰의 D19). 그래서 미완성 호출은 오류를 내기 전에 로거 `docparse.extractors.hwp.extract`에 WARNING 「docparse 호환 계층의 미완성 호출: 이름(확인하지 못한 것: …)」을 남긴다. agent-w가 이 로거의 경고 수를 `parser_warnings`로 저장하므로, 미완성 호출이 불렸다는 사실이 저장된 값에도 남는다.

- 로그를 남기고 오류를 내는 호출: `extractor_for`(hwp 밖 아는 형식), `build_rea_layout`·`read_hwp_view`(hwp 밖 형식), `docparse.layout.runs_for`, `HwpExtractor`의 네 메서드, `chunk_document`의 모르는 `text_style`.
- 로그만 남기고 결과를 내는 호출: `read_table_grid`·`read_hwp_view`(`source_paragraph`가 없는 표가 있을 때), 그리고 위 「빈 값으로 둔 칸」의 호출. 빈 값 칸 WARNING의 문구는 「docparse 호환 계층의 빈 값 칸: 이름(칸)」이다.

## 30개 밖의 이름

| 이름 | 지금 동작 | 근거와 남은 일 |
|---|---|---|
| `importlib.metadata.version("docparse")` | `import docparse` 때 `docparse` 배포물 메타데이터를 등록해 `1.0.0.dev0+docengine.<docengine 판>`을 돌려준다. 진짜 docparse 배포물이 설치되어 있으면 등록하지 않는다 | 요구사항 정의서 본문 13절 첫 문단(「호환 계층은 docparse 이름의 1.x 판 패키지로 배포하고, agent-w는 의존 판만 바꿔 엔진으로 넘어간다」). 이 문장은 저장소 밖 정의서에 있고 `docs/spec/requirements.yaml`에는 없어, 지휘자가 전달한 것을 근거로 삼았다. 이 방식은 임시 수단이다. `docparse`를 import하기 전에는 답하지 않고 `pip show docparse`에도 나오지 않는다. agent-w는 이 값을 `parser_version`으로 저장하는데, 판을 비교하는 코드가 있는지는 확인하지 못했다 |
| `HwpExtractor`(`docparse.extractors.hwp`) | 키워드 전용 dataclass `(image_dir, strict, visible_tables)`. `extractor_for`가 hwp에 `strict=False`, `visible_tables=False`로 만든다. 네 메서드(`extract`, `extract_with_layout`, `header_footer`, `signals`)는 미완성이다 | 필드 이름·형과 메서드 시그니처는 2차 표본 출력. 필드 순서·기본값·뜻과 메서드 출력은 확인하지 못했다. agent-w 시험이 `extract_with_layout`을 바꿔 끼우지만 호환 계층의 `read_table_grid`는 이 메서드를 쓰지 않는다 |
| `Border`(`docparse.layout`) | frozen dataclass `(kind, width_pt, color)`. 기본값이 없고 위치 인자로 만들 수 있다 | 필드 이름과 형은 표본 출력, 필드 순서·frozen·기본값 없음은 3차 대조 부록 A 2.9 |
| `Run`·`ParagraphStyle`(`docparse.layout`) | 키워드 전용 frozen dataclass(표본 출력의 필드 12칸·8칸). frozen은 3차 대조 부록 A 2.9 | 필드 이름과 형은 표본 출력. d01 repr에서 앞뒤 필드 순서(`Run(text, font, size_pt, bold, …, color, spacing, ratio)`, `ParagraphStyle(align, …, line_spacing_kind, line_spacing)`)만 보이고 가운데는 생략되어 있다. 가운데 필드는 같은 형(bool·float)이 이어져 순서가 틀리면 값이 조용히 바뀌므로 위치 인자를 열지 않았다 |
| `Layout`(`docparse.layout`) | frozen이 아닌 dataclass `(tables: dict[str, TableLook], images: dict[str, ImageLook])`, 둘 다 빈 dict 기본값(인스턴스마다 새 dict) | 3차 대조 부록 A 2.11. 열쇠의 뜻(표·그림의 `source_paragraph`로 보인다)은 확인하지 못했다. 호환 계층에서 `Layout`을 채우는 곳(`extract_with_layout`)은 아직 미완성이다 |
| `Gradient`·`ImageLook`(`docparse.layout`) | frozen dataclass `Gradient(kind: str, angle: int, center_x: int, center_y: int, colors: tuple[str, ...])`, `ImageLook(width_pt: float, height_pt: float)` | 3차 대조 부록 A 2.11. 호환 계층은 값을 채우는 곳이 없다 |
| `runs_for`(`docparse.layout`) | 미완성 호출: 시그니처 `(runs, text) -> tuple[Run, ...] \| None`만 맞추고 부르면 로그를 남긴 뒤 `CompatGapError`를 낸다 | 시그니처는 3차 대조 부록 A 2.11. run을 고르는 규칙은 모른다. agent-w는 이 이름을 쓰지 않는다(같은 절) |
| `docparse.errors`의 `UnsupportedFormatError` | `DocumentParseError` 하위, `code = "unsupported_format"` | 상위 클래스는 계약(UnknownFormatError의 bases), code는 2차 계약(이를 상속하는 `UnknownFormatError`·`FormatNotInstalledError`의 code) |
| `docparse.errors`의 `EncryptedDocumentError`·`DistributionDocumentError`·`DrmDocumentError`·`TextLossError` | `DocumentParseError` 하위, code는 `encrypted`·`distribution`·`drm`·`text_loss`. docengine `ENCRYPTED`만 `EncryptedDocumentError`로 옮긴다 | 이름은 계약(module_all), code 값은 회사 리뷰. 상위 클래스와 code 짝은 추론이다 |
| `Role`(`docparse.document`) | StrEnum `BODY="body"`, `ATTACHMENT="attachment"` | `BODY`는 계약(기본값), `attachment` 값은 회사 청크 대응표, 구성원 이름 `ATTACHMENT`는 추론 |
| `Chunk`(`docparse.chunk.model`) | 키워드 전용 dataclass(표본 출력의 12칸) | 필드 순서와 기본값은 확인하지 못했다 |
| `docparse.eval.grade.GradeSignals`·`docparse.eval.tables.TableShape` | 키워드 전용 dataclass(표본 출력의 필드) | 같다 |
| `NOTE_OPEN`·`NOTE_CLOSE`(`docparse.outline`) | `"(주: "`, `")"` | 추론(회사 출력 예의 각주 줄 모양) |

## docengine에 없는 기능

아래 기능은 docengine에 없다. 호환 계층에서 새로 만들지 않았다(REQ-CMP-008).

- `TableLook`·`CellLook`을 채울 칸 서식 가운데 원본에 저장된 칸 폭·높이, 세로 정렬, 선 종류 코드, 글자 모양의 장평·자간·밑줄 종류, 칸 문단 모양(`ParagraphStyle`). 호환 계층은 문단 모양을 뺀 나머지를 rea-hwp로 원본 기록에서 직접 읽는다(위 「표 서식(TableLook)」). 채움은 `CellInfo.background`를 쓴다.
- rea 서식 JSON 형식 2를 내는 공개 API. 호환 계층은 쪽 SVG·글 층·글자 조각(`docengine.view`)으로 같은 키 구조를 채운다.
- 원본 기록 위치(rea-hwp `record_id`)를 내는 공개 API. 지금은 엔진 내부 `TreeBuilder`를 다시 돌린다.
- 문단 스타일 이름. 정본에는 문단 스타일 이름이 없어, 호환 계층은 엔진 내부 `TreeBuilder`를 다시 돌린 트리의 스타일 이름을 요소 id로 찾는다(`HwpSource.styles`). docengine 엔진의 제목 판정은 docparse와 규칙이 다르다(`src/docengine/engines/hwp/headings.py`).
- 칸 선 기준으로 표를 나누는 동작(docparse 기본 출력의 표 조각, `Table.ruled`). 호환 계층이 정본 칸 선으로 판정한다(위 「선 없는 표」).
- 평문 청크. 호환 계층은 md에서 표기를 걷어 내는 추론 규칙으로 대신한다.

## 남은 일

- `docparse`라는 별도 배포물(1.x 판, docengine에 의존)을 만든다. 그러면 `import docparse` 전에도 `importlib.metadata.version("docparse")`가 답하고 설치 도구에도 보인다. 이 branch에서 고칠 수 있는 파일만으로는 두 번째 배포물을 만들 수 없어 남겼다.
- agent-w가 저장한 `parser_version`과 이 판이 어떻게 비교되는지 agent-w 쪽에서 확인한다. 3차 대조에서 agent-w 시험 1건이 이 값으로 `0.4.0`을 기대했다. 지휘자는 요구사항 정의서 13절(docparse 이름의 1.x 판)을 따라 지금 값을 유지하기로 했고, `0.4.0+docengine.<판>`이나 `0.4.0`으로 바꿀지는 운영자가 정한다. 그 시험 1건은 남은 실패다.
- 위 「회사에서 확인할 것」의 결과를 받은 뒤 빈 값으로 둔 칸과 미완성 이름의 동작을 정한다.
