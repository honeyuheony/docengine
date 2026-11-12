# 공통 규격 md

판 1.0. 정본에서 만드는 md의 표기를 요소 종류마다 정한다(REQ-PAR-001). 각 절의 입력·출력 예는 `tests/acceptance/test_req_par_001_markdown_spec.py`가 그대로 실행한다.

## 공통

- 맨 앞에 메타데이터 YAML 머리말을 쓴다(REQ-PAR-008). 값이 없는 키는 쓰지 않는다.
- 블록 사이는 빈 줄 하나다. `anchors=true`는 블록마다 `<!-- id:<요소 id> -->`를 단다(REQ-PAR-009).
- 숨은 글은 쓰지 않는다(REQ-PAR-010).
- `forms=kv`는 정본의 키-값 짝을 문서 앞에 「- 키: 값」 목록으로 쓴다(REQ-PAR-011).
- pdf에서 온 글은 셋 이상 벌어진 낱글자 한글(「신 청 서」)을 붙인다(REQ-PAR-013의 균등 배분 부분). 쪽 모델은 그대로다. 띄어쓰기 복원은 아직 하지 않는다.
- 입력 JSON의 `id`·`source_address`·`method`·`anchors`를 생략하면 시험이 채운다.

## 요소 종류별 표기

### `section`

구역은 표기가 없고 안쪽 요소만 쓴다.

입력:

```json
{"body": [{"kind": "section", "children": [{"kind": "paragraph", "text": "안쪽 글"}]}]}
```

출력:

```text
안쪽 글
```

### `heading`

등급에 따라 `#`~`######`를 쓴다. 문서에 없는 중간 등급은 압축한다(REQ-PAR-002). 압축 뒤 7등급 이상은 굵은 문단이다. 자동 번호는 글 앞에 붙인다.

입력:

```json
{"body": [{"kind": "heading", "text": "첫 제목", "heading": {"level": 1, "source": "outline_level"}}, {"kind": "heading", "text": "둘째 제목", "heading": {"level": 4, "source": "outline_level"}, "numbering": {"marker": "1.1.", "scheme": "decimal_dotted", "depth": 1}}]}
```

출력:

```text
# 첫 제목

## 1.1. 둘째 제목
```

### `paragraph`

글을 그대로 쓰고 md 특수 문자는 `\`로 이스케이프한다. 글자 서식은 쓰지 않는다. 번호 체계·목록 표지가 있는 문단은 목록 줄이다(REQ-PAR-003).

입력:

```json
{"body": [{"kind": "paragraph", "text": "별*표와 [괄호]"}, {"kind": "paragraph", "text": "제1조 목적", "numbering": {"marker": "제1조", "scheme": "article", "depth": 0}}, {"kind": "paragraph", "text": "① 항", "numbering": {"marker": "①", "scheme": "circled", "depth": 1}}]}
```

출력:

```text
별\*표와 \[괄호\]

- 제1조 목적
  - ① 항
```

### `list`

목록은 표기가 없고 항목만 쓴다.

입력:

```json
{"body": [{"kind": "list", "children": [{"kind": "list_item", "text": "항목", "list_item": {"marker": "-", "depth": 0, "marker_type": "bullet"}}]}]}
```

출력:

```text
- 항목
```

### `list_item`

`- ` 뒤에 원본 표지와 글을 쓴다. 표지 `-`는 다시 쓰지 않는다. 깊이마다 두 칸 들여 쓴다. 부연 표지는 앞 항목의 한 단계 아래에 둔다(REQ-MOD-010).

입력:

```json
{"body": [{"kind": "list_item", "text": "하나", "list_item": {"marker": "1.", "depth": 0, "marker_type": "number"}}, {"kind": "list_item", "text": "안쪽", "list_item": {"marker": "가.", "depth": 1, "marker_type": "number"}}, {"kind": "list_item", "text": "참고", "list_item": {"marker": "※", "depth": 0, "marker_type": "annotation"}}]}
```

출력:

```text
- 1\. 하나
  - 가. 안쪽
    - ※ 참고
```

### `table`

병합과 칸 안 블록이 없으면 GFM 표, 있으면 HTML 표다(REQ-PAR-004). `table_style=flatten`은 병합을 펼친 GFM 표다. 배치용 표는 본문으로 쓴다(REQ-PAR-005).

입력:

```json
{"body": [{"kind": "table", "table": {"rows": 2, "cols": 2}, "children": [{"kind": "table_cell", "text": "이름", "cell": {"row": 0, "col": 0, "row_span": 1, "col_span": 1, "header": true, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}, {"kind": "table_cell", "text": "값", "cell": {"row": 0, "col": 1, "row_span": 1, "col_span": 1, "header": true, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}, {"kind": "table_cell", "text": "가", "cell": {"row": 1, "col": 0, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}, {"kind": "table_cell", "text": "1", "cell": {"row": 1, "col": 1, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}]}, {"kind": "table", "table": {"rows": 2, "cols": 2}, "children": [{"kind": "table_cell", "text": "병합", "cell": {"row": 0, "col": 0, "row_span": 1, "col_span": 2, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}, {"kind": "table_cell", "text": "다", "cell": {"row": 1, "col": 0, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}, {"kind": "table_cell", "text": "라", "cell": {"row": 1, "col": 1, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}]}, {"kind": "table", "table": {"rows": 1, "cols": 1, "layout_table": true}, "children": [{"kind": "table_cell", "text": "배치용 표의 글", "cell": {"row": 0, "col": 0, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}]}]}
```

출력:

```text
| 이름 | 값 |
| --- | --- |
| 가 | 1 |

<table><tr><td colspan="2">병합</td></tr><tr><td>다</td><td>라</td></tr></table>

배치용 표의 글
```

### `table_cell`

표 안에서만 쓴다. 표 밖에 있으면 글만 쓴다.

입력:

```json
{"body": [{"kind": "table_cell", "text": "칸 글", "cell": {"row": 0, "col": 0, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}]}
```

출력:

```text
칸 글
```

### `picture`

`![캡션](파일 경로)`다. 캡션이 없으면 대체 글을 쓴다(REQ-PAR-006). 쪽 모델에 그림이 없으면 경로가 비어 있다. `describe_picture`를 주면 대체 글이 없는 그림에 결과를 넣고 `<!-- method:vlm -->`을 단다(REQ-PAR-012).

입력:

```json
{"body": [{"kind": "picture", "text": "대체 글"}, {"kind": "caption", "text": "그림 1"}]}
```

출력:

```text
![그림 1]()
```

### `caption`

그림 바로 뒤의 캡션은 그림 표기에 들어간다. 그 밖의 캡션은 문단이다.

입력:

```json
{"body": [{"kind": "caption", "text": "표 1. 현황"}]}
```

출력:

```text
표 1. 현황
```

### `text_box`

표기가 없고 안쪽 글을 읽는 차례에 쓴다(REQ-PAR-014).

입력:

```json
{"body": [{"kind": "text_box", "children": [{"kind": "paragraph", "text": "글상자 글"}]}]}
```

출력:

```text
글상자 글
```

### `footnote`

참조 자리에 `[^번호]`, 본문 뒤에 정의 문단을 쓴다(REQ-PAR-007). 참조 위치가 없는 정본(hwp5)은 요소 id로 찾은 문단 끝에 단다.

입력:

```json
{"body": [{"kind": "paragraph", "id": "s0.p1", "text": "본문"}], "notes": [{"kind": "footnote", "id": "s0.p1.c0", "children": [{"kind": "paragraph", "text": "각주 글"}]}]}
```

출력:

```text
본문[^1]

[^1]: 각주 글
```

### `endnote`

각주와 같은 표기, 같은 번호 차례다.

입력:

```json
{"body": [{"kind": "paragraph", "id": "s0.p2", "text": "본문"}], "notes": [{"kind": "endnote", "id": "s0.p2.c0", "children": [{"kind": "paragraph", "text": "미주 글"}]}]}
```

출력:

```text
본문[^1]

[^1]: 미주 글
```

### `comment`

기본으로 뺀다. `comments=true`는 문서 끝 `## Comments` 절에 쓴다(REQ-PAR-010).

입력:

```json
{"options": {"comments": true}, "body": [{"kind": "comment", "text": "메모"}]}
```

출력:

```text
## Comments

메모
```

### `formula`

`$$` 블록 LaTeX다. LaTeX가 없으면 원본 스크립트를 쓴다(REQ-PAR-007).

입력:

```json
{"body": [{"kind": "formula", "text": "a over b", "latex": "\\frac{a}{b}"}]}
```

출력:

```text
$$
\frac{a}{b}
$$
```

### `field`

문단처럼 글을 쓴다.

입력:

```json
{"body": [{"kind": "field", "text": "필드 글"}]}
```

출력:

```text
필드 글
```

### `link`

부모 글 안이면 그 자리를 `[글](주소)`로 바꾼다. 부모가 없으면 그 표기만 쓴다(REQ-PAR-007).

입력:

```json
{"body": [{"kind": "paragraph", "text": "여기 링크 있음", "children": [{"kind": "link", "text": "링크", "href": "https://example.com/a"}]}, {"kind": "link", "text": "홀로", "href": "https://example.com/b"}]}
```

출력:

```text
여기 [링크](https://example.com/a) 있음

[홀로](https://example.com/b)
```

### `slide`

둘째 슬라이드부터 앞에 `---`를 쓰고 안쪽 글을 쓴다.

입력:

```json
{"body": [{"kind": "slide", "children": [{"kind": "paragraph", "text": "첫 슬라이드"}]}, {"kind": "slide", "children": [{"kind": "paragraph", "text": "둘째"}]}]}
```

출력:

```text
첫 슬라이드

---

둘째
```

### `notes`

슬라이드 노트는 인용 블록이다.

입력:

```json
{"body": [{"kind": "notes", "children": [{"kind": "paragraph", "text": "노트 글"}]}]}
```

출력:

```text
> 노트 글
```

### `sheet`

`## 시트 이름` 뒤에 안쪽 표를 쓴다.

입력:

```json
{"body": [{"kind": "sheet", "id": "Sheet1", "children": [{"kind": "paragraph", "text": "시트 글"}]}]}
```

출력:

```text
## Sheet1

시트 글
```

### `page_break`

`---`다.

입력:

```json
{"body": [{"kind": "page_break"}]}
```

출력:

```text
---
```

### `header`

기본으로 뺀다. `furniture=true`는 본문 뒤에 안쪽 글을 쓴다(REQ-PAR-008).

입력:

```json
{"options": {"furniture": true}, "furniture": [{"kind": "header", "children": [{"kind": "paragraph", "text": "머리말 글"}]}], "body": []}
```

출력:

```text
머리말 글
```

### `footer`

머리말과 같다.

입력:

```json
{"options": {"furniture": true}, "furniture": [{"kind": "footer", "children": [{"kind": "paragraph", "text": "꼬리말 글"}]}], "body": []}
```

출력:

```text
꼬리말 글
```

### `page_number`

머리말과 같다. 본문 트리에 있어도 기본으로 뺀다.

입력:

```json
{"body": [{"kind": "page_number", "text": "3"}, {"kind": "paragraph", "text": "본문"}]}
```

출력:

```text
본문
```

### `master_page`

머리말과 같다.

입력:

```json
{"options": {"furniture": true}, "furniture": [{"kind": "master_page", "text": "바탕쪽 글"}], "body": []}
```

출력:

```text
바탕쪽 글
```

### `chart`

그림과 같은 표기다. 안쪽에 데이터 표가 있으면 그 뒤에 쓴다(REQ-PAR-014).

입력:

```json
{"body": [{"kind": "chart", "text": "매출 차트", "children": [{"kind": "table", "table": {"rows": 1, "cols": 1}, "children": [{"kind": "table_cell", "text": "값", "cell": {"row": 0, "col": 0, "row_span": 1, "col_span": 1, "header": false, "borders": {"top": {"style": "none", "width": 0.0, "color": "#000000"}, "right": {"style": "none", "width": 0.0, "color": "#000000"}, "bottom": {"style": "none", "width": 0.0, "color": "#000000"}, "left": {"style": "none", "width": 0.0, "color": "#000000"}}}}]}]}]}
```

출력:

```text
![매출 차트]()

| 값 |
| --- |
```

### `shape`

표기가 없고 안쪽 글을 쓴다.

입력:

```json
{"body": [{"kind": "shape", "children": [{"kind": "paragraph", "text": "도형 글"}]}]}
```

출력:

```text
도형 글
```

### `embedded_object`

글을 코드 울타리에 넣는다. md 안의 HTML도 여기로 오며 실행되지 않는다.

입력:

```json
{"body": [{"kind": "embedded_object", "text": "<div>원문</div>"}]}
```

출력:

````text
```
<div>원문</div>
```
````

### `code_block`

코드 울타리다. 글에 울타리가 있으면 더 길게 쓴다.

입력:

```json
{"body": [{"kind": "code_block", "text": "print(1)"}]}
```

출력:

````text
```
print(1)
```
````

### `quote`

`> `를 붙인다.

입력:

```json
{"body": [{"kind": "quote", "children": [{"kind": "paragraph", "text": "인용 글"}]}]}
```

출력:

```text
> 인용 글
```
