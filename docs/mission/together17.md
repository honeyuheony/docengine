# mission-12 together17 노드: 0.0.4 릴리스 판·문서·휠·공개 점검

이 문서는 mission-12의 `together17` 노드(출발 커밋 `develop` `822ec67`, 브랜치 `mission/together17`)에서 수행한 `0.0.4` 판 올리기, `CHANGELOG.md`·`docs/release/0.0.4.md`·`README.md` 작성과 `develop`(`4cc8606`, `wait17`·`accept17` 포함) 병합 반영, `0.0.4` 휠 빌드와 내부 파일 확인, 기준 커밋 `512f031` 대비 공개 점검, 공통 확인 명령 결과를 기록합니다.

## 1. 범위와 배경

`opts17`·`package17`·`fix17`·`wait17`에서 구현한 변환 서버 요청 옵션(OCR·청크·패키지 인코딩·WebP 축소·바이트 색인)과 파싱·뷰 두 서명 기능을 `0.0.4` 릴리스로 배포할 수 있도록 판 정보, 클라이언트용 릴리스 문서, 배포 휠, 공개 저장소 적합성 점검을 마무리합니다.

- **맡은 범위**: `pyproject.toml`(판만), `uv.lock`(docengine 판 줄만), `CHANGELOG.md`, `README.md`, `docs/release/0.0.4.md`, `docs/mission/together17.md`.
- **범위 밖**: 엔진·서버·패키지 코드, 말뭉치 비교(`docs/mission/corpus17.md`)와 실서버 인수 검증(`docs/mission/accept17.md`)의 수치 작성(릴리스 노트 「검증」 절에서 경로만 안내).

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 판이 0.0.4로 오르고 CHANGELOG.md·docs/release/0.0.4.md·README.md가 17차 새 기능(OCR 옵션, 두 서명, 청크 동봉, gzip·WebP·색인)과 판 올리기 규칙을 설명한다 | 통과 | `pyproject.toml`(`version = "0.0.4"`), `uv.lock`(docengine 판 한 줄 갱신), `CHANGELOG.md`, `docs/release/0.0.4.md`, `README.md` |
| `c2`: 휠을 빌드해 크기와 SHA-256을 docs/release/0.0.4.md에 기록했고, 공개 점검(내부 이름 검사와 절대 경로·회사 문장 검사)이 17차 전체 diff에서 0건이다 | 통과 | `docs/release/0.0.4.md` 「휠」 절(`1,470,705`바이트, `7953ca54…cffe7d30`), `data/mission17/together17/public_check_report.json`, `data/mission17/together17/internal_names_report.txt` |
| `check`: 공통 확인 명령 7개 시험 파일 | 통과 | `93 passed, 1 warning in 42.19s` |

## 3. 단계별 수행 내역

### 3.1 0.0.4 판 올리기와 `CHANGELOG.md`

- `pyproject.toml`의 `project.version`을 `"0.0.3"`에서 `"0.0.4"`로 올리고 `uv lock`을 실행했습니다. `git diff uv.lock`에서 `docengine` 패키지의 `version` 한 줄(`0.0.3` → `0.0.4`)만 바뀐 것을 확인했습니다(커밋 `be65235`).
- `CHANGELOG.md`에 `0.0.3` 항목과 같은 형식으로 `0.0.4 / 스키마 1.1 그대로` 항목을 추가했습니다. 변환 서버 OCR 옵션·두 서명·판 올리기 점검 규칙, 패키지 동봉(`chunks.json`·`markdown.md`)과 청크 옵션, 항목별 gzip·WebP 축소·바이트 위치 색인, 4,300자리 초과 정수 폼 값 `400` 처리와 WebP 대기 중단, 하위 호환 예외 두 가지, 검증 문서 경로를 정리했습니다.

### 3.2 `develop` 병합과 `docs/release/0.0.4.md`·`README.md`

- `docs/release/0.0.4.md`를 `docs/release/0.0.3.md`의 구성을 따라 클라이언트가 읽는 순서로 작성했습니다(초안 커밋 `c565673`). `src/docengine/server/outputs.py`, `src/docengine/model/versions.py`, `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/ops/README.md`, `docs/api/README.md`에서 모든 필드명·허용 범위·기본값·규칙을 대조했습니다.
- `git merge develop`(rebase 없이 병합)으로 `develop`(`4cc8606`, `wait17`·`accept17` 포함)을 합친 뒤, `docs/release/0.0.4.md`·`CHANGELOG.md`·`README.md`에 다음 내용을 맞췄습니다(커밋 `b38a3ff`).
  - 정수 폼 값이 파이썬 정수 변환 자릿수 상한(4,300자리)을 넘어도 `400 BAD_REQUEST`로 답한다는 설명.
  - 패키지 조립 단계의 쪽 SVG 직렬화·항목 gzip·AES 암호화와 WebP 변환이 서버 주 프로세스 작업 스레드에서 돌며, WebP 동시 실행 상한(`WEBP_MAX_CONCURRENT = 2`) 대기 중 시간 초과·연결 끊김·비동기 작업 취소가 일어나면 대기를 즉시 빠져나가 그림 변환을 진행하지 않는다는 설명.
  - 「검증」 절에서 `docs/mission/accept17.md`와 아직 `develop`에 없는 `docs/mission/corpus17.md`를 경로로만 가리킴.

### 3.3 0.0.4 휠 빌드와 내용 확인

- 코드와 `README.md`가 확정된 커밋 `b38a3ff`를 `git archive b38a3ff`로 별도 폴더(`data/mission17/together17/wheel-src-b38a3ff`)에 푼 뒤, `uv build --wheel --out-dir`로 `data/release/0.0.4/docengine-0.0.4-py3-none-any.whl`을 빌드했습니다(빌드 백엔드 `uv_build`).
- 빌드 결과는 아래와 같으며, `docs/release/0.0.4.md`의 「휠」 표에 기록했습니다(릴리스 노트는 휠에 포함되지 않으므로 이후 문서 커밋을 더해도 휠 해시는 변하지 않습니다).

| 항목 | 값 | 근거 |
|---|---|---|
| 기준 커밋 | `b38a3ff` | `git archive b38a3ff` |
| 휠 파일 | `docengine-0.0.4-py3-none-any.whl` | `data/release/0.0.4/` |
| 휠 크기 | 1,470,705바이트 | `ls -la data/release/0.0.4/` |
| 휠 SHA-256 | `7953ca54c63f429c1fb3b8ffe8a9f7bcb6e4fd37bbf1f3b2eb981a42cffe7d30` | `sha256sum` 출력 |
| 휠 항목 수 / `src/` 누락 | 211개 항목 / `src/` 177개 파일 중 누락 0건 | `python3 -m zipfile -l`(저장본: `data/mission17/together17/wheel_zipfile_list.txt`) |

- 이 기계에는 `unzip` 명령이 없어 Python 표준 라이브러리 `zipfile` 모듈(`python3 -m zipfile -l`)로 확인했습니다. `512f031..b38a3ff`에서 바뀐 `src/` 모듈 8개(`docengine/api.py`, `docengine/engines/image/models.py`, `docengine/engines/image/ocr.py`, `docengine/model/versions.py`, `docengine/package/__init__.py`, `docengine/server/__init__.py`, `docengine/server/jobs.py`, `docengine/server/outputs.py`)와 `docengine-0.0.4.dist-info/METADATA`가 모두 휠 안에 들어 있습니다.

### 3.4 공개 점검(`512f031..HEAD`)

- 점검 스크립트(`public_check.py`, `internal_names.py`)를 `data/mission17/together17/`에 복사해 `REPO`를 이 worktree로 지정하고, 비교 대상 회사 자료 34개에 내부 요청서 원문·답 두 파일을 더해 총 36개 파일로 기준 커밋 `512f031`부터 브랜치 끝까지 점검했습니다.

| 점검 항목 | 원시 검출 | 실제 유출(판정) | 근거 |
|---|---|---|---|
| `public_check.py`: 절대 경로(`home`) | 0건 | 0건 | `data/mission17/together17/public_check_report.json`(`home`) |
| `public_check.py`: 내부 백엔드 경로(`backend`)·깊은 상대 경로·호환 소스 줄 참조 | 각 0건 | 0건 | `public_check_report.json`(`backend`, `deep_relative`, `docparse_source`) |
| `public_check.py`: 32자 연속 문자열 겹침(`overlaps`) | 92건 | 0건(공개 API·저장소 경로·공개 말뭉치 파일명·SVG 머리글·실행 명령 등 기술 문자열이며, `image_max_side` 표 문구 겹침은 검토 뒤 고쳐 없앰) | `public_check_report.json`(`overlaps` 전수 확인) |
| `public_check.py`: 16진 해시 겹침(`company_hex`) | 12건 | 0건(전부 0.0.3 공개 OCR 모델 SHA-256 앞 8자리 `a4319856`·`92f0b778`) | `public_check_report.json`(`company_hex` 전수 확인) |
| `internal_names.py`: 새로 들어온 회사 자료 식별자 | 13건 | 0건(전부 0.0.4 공개 API·파일명 13개) | `data/mission17/together17/internal_names_report.txt` |
| `internal_names.py`: 새로 들어온 비공개(`_` 시작) 이름 | 0건 | 0건 | `internal_names_report.txt`(회사 자료의 밑줄 시작 이름 59개 대비) |
| `git diff 512f031..HEAD` 및 커밋 메시지 내 절대 경로·사내 서비스 이름·요청서 파일명 | 0건 | 0건 | `git diff`·`git log` 검색 |
| 릴리스 문서(`CHANGELOG.md`, `README.md`, `docs/release/0.0.4.md`) 내 계약 번호·노드 이름 | 0건 | 0건 | 정규식 검색 |

- 참고로 저장소 전체 `git grep`에서는 `512f031` 이전부터 있던 과거 문서·호환 계층 파일에서 절대 경로(21개 파일 72줄)와 사내 서비스 이름(54개 파일 286줄)이 검색되지만, 17차 변경 범위(`512f031..HEAD`)에서 새로 들어온 항목은 0건입니다.

### 3.5 공통 확인 명령(`check`)

- `uv sync --all-extras --python 3.12`로 환경을 맞춘 뒤 `TMPDIR=<worktree>/data/tmp`와 공통 환경 변수를 주고 7개 수용 시험 파일을 실행했습니다.
- 실행 결과: `93 passed, 1 warning in 42.19s`(경고 1건은 Starlette `TestClient`의 `httpx` 지원 중단 안내).

## 4. 확인하지 못한 것

- 전체 `pytest`는 지시 범위 밖이므로 실행하지 않았습니다.
- `docs/mission/corpus17.md`는 아직 `develop`에 병합되지 않았으므로 내용을 확인하지 않았고, `docs/release/0.0.4.md`의 「검증」 절에 경로만 적었습니다.
