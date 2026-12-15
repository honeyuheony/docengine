# mission-12 together17 노드: 0.0.4 릴리스 판·문서·휠·공개 점검

이 문서는 mission-12의 `together17` 노드(출발 커밋 `develop` `822ec67`, 브랜치 `mission/together17`)에서 수행한 `0.0.4` 판 올리기, `CHANGELOG.md`·`docs/release/0.0.4.md`·`README.md` 작성, `wait17` 병합 반영, `0.0.4` 휠 빌드와 검증, 그리고 기준 커밋 `512f031`부터 브랜치 끝까지의 공개 점검 결과를 기록합니다.

## 1. 범위와 배경

`opts17`·`package17`·`fix17`(및 후속 `wait17`)에서 구현한 변환 서버 요청 옵션(OCR·청크·패키지 인코딩·WebP 축소·바이트 색인)과 파싱·뷰 두 서명 기능을 `0.0.4` 릴리스로 묶어 배포할 수 있도록 판 정보, 사용자·클라이언트용 릴리스 문서, 배포 휠, 공개 저장소 적합성 점검을 완료합니다.

- **맡은 범위**: `pyproject.toml`(판만), `uv.lock`(docengine 판 줄만), `CHANGELOG.md`, `README.md`, `docs/release/0.0.4.md`, `docs/mission/together17.md`.
- **범위 밖**: 엔진·서버·패키지 코드, 말뭉치 비교(`docs/mission/corpus17.md`)와 실서버 인수 검증(`docs/mission/accept17.md`)의 수치 작성(릴리스 노트 「검증」 절에서 경로만 안내).

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 판이 0.0.4로 오르고 CHANGELOG.md·docs/release/0.0.4.md·README.md가 새 기능(OCR 옵션, 두 서명, 청크 동봉, gzip·WebP·색인)과 판 올리기 규칙을 설명한다 | 진행 중(`wait17` 병합 후 WebP 대기 설명 대조 예정) | `pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `docs/release/0.0.4.md`, `README.md` |
| `c2`: 휠을 빌드해 크기와 SHA-256을 docs/release/0.0.4.md에 기록했고, 공개 점검(내부 이름 검사와 절대 경로·회사 문장 검사)이 전체 diff에서 0건이다 | 대기(`wait17` 병합 후 3단계 실행 예정) | — |
| `check`: 공통 확인 명령 7개 시험 파일 | 대기(`wait17` 병합 후 3단계 실행 예정) | — |

## 3. 단계별 수행 내역

### 3.1 0.0.4 판 올리기와 `CHANGELOG.md`

- `pyproject.toml`의 `project.version`을 `"0.0.3"`에서 `"0.0.4"`로 올리고 `uv lock`을 실행했습니다. `git diff uv.lock`에서 `docengine` 패키지의 `version` 한 줄(`0.0.3` → `0.0.4`)만 변경됨을 확인했습니다.
- `CHANGELOG.md`에 `0.0.3` 항목과 같은 형식으로 `0.0.4 / 스키마 1.1 그대로` 항목을 추가했습니다. 변환 서버 OCR 옵션·두 서명·판 올리기 점검 규칙, 패키지 동봉(`chunks.json`·`markdown.md`)과 청크 옵션, 항목별 gzip·WebP 축소·바이트 위치 색인, 하위 호환 예외 두 가지, 검증 문서 경로를 정리했습니다.

### 3.2 `docs/release/0.0.4.md`와 `README.md`

- `docs/release/0.0.4.md`를 `docs/release/0.0.3.md`의 구성을 따라 클라이언트가 읽는 순서로 작성했습니다. `src/docengine/server/outputs.py`, `src/docengine/model/versions.py`, `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/ops/README.md`에서 모든 필드명·허용 범위·기본값·규칙을 대조해 적었습니다.
  - 서버 폼 필드 11종 표와 적용 조건·오류 응답(`400 BAD_REQUEST`, Pillow 미설치 `501 MISSING_COMPONENT`).
  - `head.json` 새 키 세 개(`parse_signature`, `view_signature`, `package_encoding`)와 두 서명 형식, `/v1/health` 일치 규약, `docs/ops/README.md` 7.2절의 판 올리기 점검 규칙 안내.
  - tar 끝 파일 차례(`search.json → canonical.json → chunks.json → markdown.md → complete.json`)와 `chunks.json`·`markdown.md` 형식.
  - 항목 처리 순서(원본 SHA-256 → gzip → AES-256-GCM 암호화 → USTAR)와 `read_package`·`open_package` 검증, 기본 뷰어(`viewer/`)의 `identity` 전용 제약.
  - `entries`·`page_images` 의미와 `complete.json` 위치를 수신 측이 기록하는 규약.
  - WebP 6단계 처리와 원본 유지 조건, 주 프로세스 동시 실행 상한.
  - 새 필드 없는 요청에서 0.0.3과 달라지는 두 가지 예외와 검증 문서(`docs/mission/corpus17.md`, `docs/mission/accept17.md`) 경로 안내.
- `README.md`의 현재 판 표시(`0.0.4`), 뷰 패키지 파일 표·압축 설명, 변환 서버 엔드포인트 표·요청 옵션 요약, 오프라인 컨테이너 이미지 태그 예시(`0.0.4`)를 갱신했습니다.

### 3.3 `wait17` 병합, 휠 빌드와 공개 점검

(지휘자의 `wait17` 병합 편지를 받은 뒤 `git merge develop`으로 병합하고, WebP 대기 설명 대조·휠 빌드·공개 점검·공통 확인 명령 결과를 채워 넣을 예정입니다.)

## 4. 확인하지 못한 것

- `wait17` 병합 전 초안 단계이므로 휠 빌드, 공개 점검, 공통 확인 명령은 아직 실행하지 못했습니다.
