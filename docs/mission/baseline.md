# mission-1 기준선(통합 커밋 b69d795)

`mission/integrate`는 night/2026-11-07(d63b957) 위에 night7/m1(974f963)·m2(927f3ef)·m3(b5ba08e)을 차례로 `--no-ff`로 합친 branch다. 세 병합 모두 충돌이 없었고, 합치면서 고친 코드는 없다. 아래 값은 모두 병합 커밋 `b69d795`에서 2026-11-11 23:57부터 측정했다. office·pdf-structure·md-fidelity 노드는 이 표를 기준선으로 쓴다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 6개, WSL2, 메모리 16GB). 기준 장비가 아니다 |
| Python | 3.14.7(`uv sync --all-extras`로 만든 `.venv`) |
| rea-hwp | 0.2.21, 커밋 cb266bb. `pyproject.toml`이 가리키는 `/home/kwh1019/.herdr/worktrees/rea-hwp/feat-docengine-anchors`가 2026-11-11 23:53에 지워져, 측정은 그 전에 `.venv`에 설치한 사본(편집 가능 설치가 아님)으로 했다. 사본의 `rea_hwp` 폴더는 `/home/kwh1019/proj/rea-hwp`(cb266bb)의 `src/rea_hwp`와 내용이 같다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:9a352964fff1) |
| 정답·말뭉치 | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus`(H1). 오피스·ODL 자료는 `/home/kwh1019/.herdr/worktrees/docengine/night-2026-11-07/data`의 하위 폴더를 이 worktree의 `data/`에 연결해 읽었다 |
| 뷰어 | `viewer/dist`를 `npm ci && npm run build`로 먼저 빌드했다 |
| 기계 부하 | 측정 시작 전에 다른 worktree의 pytest·bench가 없고 1분 부하가 1.5 아래로 2분 동안 머무는지 확인했다. 23:57부터 00:55까지 30초마다 117번 기록한 결과, 다른 worktree의 pytest·bench는 한 번도 잡히지 않았다. ODL과 md 측정 중에는 이 노드의 확인 작업(numfmt.pptx 한 건 채점, `check_xlsx.py`)을 함께 돌렸고, 1분 부하는 최대 6.08이었다. ODL·md 값은 시간 상한에 걸리지 않는 측정이다 |

그 경로가 지워진 뒤로는 `uv run`이 환경을 다시 맞추려다 `Distribution not found` 오류로 멈췄다. 그래서 아래 명령의 `uv run --no-sync`는 다시 맞추지 않고 설치된 환경을 그대로 쓰게 하려고 붙였다. 측정 뒤 커밋 86624a0에서 rea-hwp 출처를 공개 저장소 커밋(`https://github.com/honeyuheony/rea-hwp`, rev cb266bb02cbb, 같은 0.2.21)으로 바꿨으므로, 지금은 `--no-sync` 없이 `uv sync --all-extras`와 `uv run`을 쓰면 된다.

## 시험

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest | 1,831 통과, 실패 0, 건너뜀 0(7분 7초) | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' uv run pytest -q` |
| 노드 검사 명령 | 1,827 통과, 건너뜀 4, ruff 통과 | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run pytest -q && uv run ruff check src`. 건너뛴 4건은 위 두 환경 변수가 있을 때만 실제 LibreOffice로 도는 시험이다 |
| ruff | 통과, `ruff format --check src tests` 239개 파일 그대로 | `uv run ruff check src` |
| mypy | 113개 파일 문제 없음 | `uv run mypy src` |
| 뷰어 인수 시험 | 16건 통과 | `cd viewer && npm run test:acceptance` |

## H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run --no-sync docengine bench --corpus h1 --engine docengine --jobs 1 --baseline /home/kwh1019/proj/docengine/data/bench/h1-rea-hwp-0.2.13/report.json --out data/bench/h1-mission-b69d795`

보고서: `/home/kwh1019/proj/docengine-mission/integrate/data/bench/h1-mission-b69d795/report.json`(23:57~00:24, 1,585초). 비교 대상은 `/home/kwh1019/proj/docengine/data/bench/h1-night7-d749e80/report.json`이다.

| 척도 | d749e80 | b69d795 | 분자/분모(b69d795) |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.041% | 99.041% | 5,700,026/5,755,217 |
| TH-13 | 97.2495 | 97.2495 | - |
| TH-42 | 99.99924%, 미달 | 99.99924%, 미달 | 5,401,268/5,401,309(미대응 41글자) |
| TH-44 | 99.113% | 99.113% | 5,252/5,299 |
| TH-17 | 0.25, 미달 | 0.25, 미달 | - |
| TH-82 | 1.0 | 1.0 | 525/525 |
| TH-18 | 1,135·5,678바이트 | 1,135·5,827바이트 | 기본 뷰어 화면 gzip이 149바이트 늘었다(기준 300KB 안) |

여섯 척도(TH-01·10·11·13·42·44)는 d749e80과 소수점 끝자리까지 같다.

## 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=/home/kwh1019/proj/docengine-mission/integrate/data uv run --no-sync docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-mission-b69d795`

보고서: `/home/kwh1019/proj/docengine-mission/integrate/data/bench/office-mission-b69d795/report.json`(00:24~00:44, 1,189초). d749e80에서는 오피스 정답이 점수판에 없어 이 값을 재지 않았다. 그래서 비교 대상은 office-truth-scoring 명세의 최종 보고서 `/home/kwh1019/.herdr/worktrees/docengine/night-2026-11-07/data/bench/office-truth-final/report.json`(2026-11-10 03:01)이다.

| 척도 | 몫 | office-truth-final | b69d795 | 기준 |
|---|---|---|---|---|
| 문서 통과 | 전체 | 81/112 | 81/112 | - |
| TH-05 | docx 무결 | 20/37 = 54.05% | 20/37 = 54.05% | ≥ 95% |
| TH-05 | docx 쪽 수 일치 | 25/37 = 67.57% | 25/37 = 67.57% | ≥ 95% |
| TH-05 | doc 무결 | 11/12 = 91.67% | 11/12 = 91.67% | ≥ 90%(B등급) |
| TH-05 | doc 쪽 수 일치 | 12/12 = 100% | 12/12 = 100% | ≥ 90%(B등급) |
| TH-06 | pptx 무결 | 39/45 = 86.67% | 39/45 = 86.67% | ≥ 95% |
| TH-06 | ppt 무결 | 10/12 = 83.33% | 10/12 = 83.33% | ≥ 90%(B등급) |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 = 16.67% | 1/6 = 16.67% | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 99.9061%(m3 lane) | 6,382/6,388 = 99.9061% | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,326,560/5,883,706 = 22.55% | 1,326,560/5,883,706 = 22.55% | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 138/1,391 = 9.92% | 127/1,391 = 9.13% | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,126/3,726 = 30.22% | 1,126/3,726 = 30.22% | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 47/61 = 77.05% | 48/61 = 78.69% | ≥ 90% |

격자 보기 몫은 점수판이 재지 않으므로 `uv run --no-sync python docs/specs/night-d04/check_xlsx.py`로 측정했다(통과 294, 실패 0, 검사불가 0).

TH-12 pptx 글자 원점 일치가 11글자 낮은 것은 이번 병합의 회귀가 아니라 문서 한 건의 실행마다 흔들리는 값이다. 두 보고서에서 문서별 값이 다른 pptx는 `numfmt.pptx` 하나이고(26/90 → 15/90), 이 문서만 따로 채점하면 같은 커밋에서도 값이 흔들린다.

| 코드 | 실행 | numfmt.pptx 원점 일치 | 쪽 나눔 |
|---|---|---|---|
| b69d795 | 전체 채점 1회 | 15/90 | 3 |
| b69d795 | 한 건 채점 4회 | 17, 18, 17, 17 /90 | 3, 3, 3, 3 |
| d63b957(병합 전) | 한 건 채점 3회 | 18, 16, 18 /90 | 3, 3, 3 |
| 11-10 office-truth-final | 전체 채점 1회 | 26/90 | 2 |

병합 전 커밋도 오늘 환경에서 16~18을 내므로 병합이 값을 낮췄다는 근거는 없다. 흔들림의 출처와, 11-10의 26/90이 오늘 기반 커밋에서도 재현되지 않는 이유는 확인하지 못했다. 한 건 채점은 `PYTHONPATH=<커밋의 src> uv run --no-sync python score_one.py numfmt.pptx <출력 폴더>`로 했다(`score_one.py`는 `pipeline.run_bench`에 한 줄짜리 목록을 넘기는 측정용 스크립트이고 저장소에 넣지 않았다). 같은 비교에서 docx `oasis__stix-v2.1-os.docx`의 글자 번호 대응은 437,174/443,922에서 442,675/444,117로 올랐다.

## ODL 200건(PDF)

명령: `DOCENGINE_OCR_MODEL_DIR=/home/kwh1019/proj/docengine/data/models/ocr uv run --no-sync python tools/measure_m2.py odl --out data/bench/odl-mission-b69d795`

결과: `/home/kwh1019/proj/docengine-mission/integrate/data/bench/odl-mission-b69d795/odl.json`(변환 58.4초). 비교 대상은 m2 lane의 최종 측정(df4bbe7, 같은 명령)이다. 평가기는 `/home/kwh1019/proj/docengine/data/odl-bench`(opendataloader-bench 7af1d8f)이다.

| 척도 | df4bbe7 | b69d795 | 기준 |
|---|---|---|---|
| 종합 | 0.8778 | 0.8778(0.877756) | ≥ 0.95 |
| 표 TEDS | 0.7084 | 0.7084(0.708441), 표 정답 42건 | ≥ 0.93 |
| 표 TEDS-S | 0.7216 | 0.7216 | - |
| NID | 0.9389 | 0.9389 | - |
| 제목 MHS | 0.7573 | 0.7573 | - |
| 제목 F1 | 0.622 | 0.6222(정밀 0.5447, 재현 0.7254, 찾음 257, 맞음 140, 정답 193) | ≥ 0.80 |

문서 200건, 읽지 못함 0. 제목은 글이 완전히 같을 때만 맞음으로 센다.

## md 본문 보존(REQ-PAR-033)

명령: `cd /home/kwh1019/proj/docengine-mission/integrate && uv run --no-sync python understand_all.py`. `understand_all.py`는 m1 lane이 79359be를 측정할 때 쓴 스크립트다(원본은 `/tmp/claude-1000/-home-kwh1019--herdr-worktrees-docengine-night7-m1/7f938436-b5e3-449f-a50a-e661747b64c5/scratchpad/understand_all.py`이며, 고치지 않고 복사해 실행했다). H1 문서 가운데 16,384쪽 문서를 뺀 547건을 각각 `api.chunk`로 청크로 나누고, 청크 글을 markdown-it으로 다시 읽어 세운 글자 수를 문서 모델의 본문 글자 수와 비교한다. 자동 번호와 반복되는 표 머리글은 허용 글자로 뺀다. 판정 도우미 함수는 `tests/acceptance/test_req_par_030_chunks.py`의 것을 그대로 쓴다.

00:44~00:55(649초)에 측정했다. 비교 대상은 m1 lane의 79359be 측정이다.

| 척도 | 79359be | b69d795 | 인수 조건 |
|---|---|---|---|
| 비교한 글자 | 3,877,603 | 3,877,603 | - |
| 누락 | 46 | 46 | 0 |
| 초과(중복) | 516 | 516 | 0 |
| 불일치 문서 | 30 | 30 | 0 |
| 청크 / 1,200자 상한 초과 / 스키마 오류 / 상자 없는 청크 | 9,643 / 0 / 0 / 0 | 9,643 / 0 / 0 / 0 | - |

누락이 큰 문서는 `aift`(22)와 `kr_156369056_189351613`(20), 간장 기증자 보고서(4)이고, 초과가 큰 문서는 `2017년기준 시장구조조사`(181, 잘린 긴 행의 HTML 태그 글자), `3-09월_교육_통합_2023`(162, 수식 글자), `footnote_tail_overpagination`(37, `-`와 역슬래시)이다. 누락 원인은 확인하지 못했다.

## 비교 대상 요약

| 묶음 | 비교 대상 | 낮아진 값 |
|---|---|---|
| H1 548건 | d749e80 | 없음 |
| 오피스 112건 | office-truth-final(11-10) | TH-12 pptx 원점 일치 138 → 127. 문서 한 건의 실행 간 흔들림이며 병합 전 커밋에서도 같은 폭이다 |
| ODL 200건 | df4bbe7 | 없음 |
| md 본문 보존 | 79359be | 없음 |
