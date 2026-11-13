# 검색용 청크

판 1.0. JSON 스키마는 `docs/spec/chunk.schema.json`이다(REQ-PAR-037). `docengine.understand.chunks.chunk(canonical)`이 이 형식의 목록을 돌려준다.

## 나누는 규칙

- 절(제목) 경계에서 나누고, 상한 `ceiling`(기본 1200글자) 안에서 작은 인접 절을 합친다. 한 요소가 상한을 넘으면 줄, 문장 경계 차례로 나눈다(REQ-PAR-030).
- 본문 뒤에 모아 낸 각주·미주 정의는 본문 절과 합치지 않고, 절 경로가 빈 note 청크로 낸다.
- 상한을 넘는 표는 행 단위로 나누고 나눈 청크마다 머리글 행을 다시 넣는다(REQ-PAR-031). GFM 표는 첫 두 줄, HTML 표는 첫 행이 머리글이다.
- 글 앞에 문서 제목과 절 경로를 넣는다. `context_header=False`로 뺀다(REQ-PAR-032). 맥락 머리도 `char_count`와 상한에 들어간다.
- 본문 글은 정확히 한 청크에 들어간다. 겹치는 것은 표 머리글 반복과 맥락 머리뿐이다(REQ-PAR-033).
- 표 직렬화는 `table_format`으로 고른다. `md`(기본)는 md 표, `key_value`는 데이터 칸마다 「머리글 경로: 값」이다(REQ-PAR-035). 병합 칸을 펼치지 않으므로 같은 값을 복사해 늘리지 않는다(REQ-PAR-036).
- 머리말·꼬리말·메모·숨은 글은 넣지 않는다.

## 필드(REQ-PAR-034)

| 필드 | 뜻 |
|---|---|
| `chunk_id` | `문서 id:첫 요소 id`. 한 요소가 여러 청크로 나뉘면 뒤 청크에 `#2`, `#3`을 붙인다 |
| `text` | md 글. 맥락 머리를 포함한다 |
| `source_name` | 호출자가 준 파일 이름. 없으면 빈 글 |
| `source_kind` | 형식 코드 |
| `doc_id` | 원본 SHA-256 |
| `role` | `table`(표만), `note`(각주·미주만), `body`(그 밖) |
| `heading_text` | 첫 블록이 속한 절의 제목. 없으면 빈 글 |
| `section_path` | 위에서 아래로 이어진 제목 목록 |
| `page_start`, `page_end` | 위치 근거의 첫 쪽·끝 쪽. 쪽이 없는 형식은 null |
| `reading_order_start`, `reading_order_end` | 정본 요소 차례의 첫 번호·끝 번호 |
| `char_count` | `text`의 글자 수 |
| `element_ids` | 이 청크 글이 나온 요소 id 목록. `locate`에 넘기면 상자를 얻는다(REQ-LINK-005) |
