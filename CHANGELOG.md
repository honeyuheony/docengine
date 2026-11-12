# 변경 기록

판마다 바뀐 판 종류, 영향받는 형식·요소 종류, 점수판 차이를 적는다(REQ-VER-005).

## 스키마 1.0 / 결과 판 document_model 1, page_model 1

- 스키마: 선택 필드 `fonts`(글꼴 사용 기록, REQ-FONT-004)를 더했다. 필드 추가만 있어 기존 정본을 그대로 읽는다.
- 영향 형식: docx, pptx, odt, odp(조판 백엔드를 쓴 문서만 `fonts`가 있다).
- 점수판 차이: h1 앞 12건에서 기존 값 차이 0건. `backend_comparison`·`font_breakdown` 키를 더했다.
