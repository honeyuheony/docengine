# mission-5 engproc14 노드: 엔진 자식이 죽어도 부모가 멈추지 않게

docengine은 엔진과 출력 생성을 문서마다 spawn 방식(새 파이썬 인터프리터를 띄우는 방식)의 자식 프로세스에서 돌린다(`src/docengine/engines/worker.py`의 `EngineRun`·`CappedCall`). 시범 운영 안내 노드(pilotdoc14)가 `__main__` 보호가 없는 스크립트나 표준 입력으로 넘긴 스크립트(`python -`)에서 `docparse.build_document`를 부르면, 작은 hwp(17,408바이트)는 1초 만에 `ENGINE_CRASH`로 끝나지만 큰 hwp(269,824바이트)는 부모가 끝나지 않는 것을 찾았다. 이 노드는 부모가 어디서 막히는지 코드와 스택으로 정하고, 자식이 시작하지 못하거나 입력을 받다 죽어도 부모가 정해진 시간 안에 오류로 끝나게 고쳤다. 측정 스크립트와 출력은 worktree의 `data/bench/engproc14`(저장소 밖)에 있다.

출발 커밋은 f606b80이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| f55fc3a | 동작 변경 | 엔진·출력 인자를 시작 뒤 입력 통로로 보내고, 시작하지 못한 자식을 안내 문구가 담긴 `ENGINE_CRASH`로 알린다. 재현 시험 다섯 개와 README 안내 문단 |
| 이 문서를 더한 커밋 | 문서 | 이 기록 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 보호 없는 호출·큰 입력에서 자식이 시작하지 못하거나 중간에 죽어도 부모가 정해진 시간 안에 오류로 끝나며, 그것을 지키는 시험이 고치기 전 코드에서 멈추거나 실패한다 | 충족. 새 시험 다섯 개가 f606b80 코드에서 모두 단언 실패로 끝났고(넷은 30초 안에 끝나지 않음), f55fc3a에서 모두 통과한다. 실제 hwp 네 경우(보호 없음·표준 입력 × 작은·큰 입력)는 고치기 전 큰 입력 둘이 20초 상한까지 끝나지 않았고, 고친 뒤 넷 모두 1초 안에 안내 문구가 담긴 `ENGINE_CRASH`로 끝난다 | 아래 「재현」, 「시험」 |
| c2 정상 경로의 출력(H1 548, parse-gold 369, 오피스 112 결과)과 처리 시간이 f606b80과 같고 전체 pytest·ruff·mypy가 통과한다 | 충족. H1 548건은 채점 값·결과 파일·잉크 값이 모두 같다. parse-gold 369건은 채점 값이 모두 같고 출력 파일은 `seconds` 필드만 다르다. 오피스 112건은 실행 시각을 글로 담는 두 문서만 다르다. 기준·새 커밋을 번갈아 돌린 짝 측정에서 31개 문서의 정본 해시가 같고 처리 시간도 같다. 다만 64MiB 입력은 넘기는 데 65ms 더 걸렸다. 전체 pytest 3,192건이 통과했고(실패·건너뜀 0), ruff·mypy도 통과했다 | 아래 「정상 경로 출력」, 「처리 시간」, 「전체 확인」 |

## 재현

pilotdoc14의 `noguard.py`와 같은 모양(예외를 잡지 않고 `build_document`를 부름)에 20초 뒤 `faulthandler`로 스택을 찍는 줄을 더한 스크립트(`noguard_repro.py`)를 썼다. 예외를 잡는 스크립트는 자식 쪽 `RuntimeError`까지 삼켜 자식이 계속 진행하므로 재현되지 않는다.

| 경우 | 입력 | f606b80 | f55fc3a |
|---|---|---|---|
| `__main__` 보호가 없는 스크립트 | 17,408바이트 hwp | 0.83초, `ENGINE_CRASH: 엔진 프로세스가 종료 코드 1로 끝났다` | 0.92초, 「시작하지 못하고」로 시작하는 `ENGINE_CRASH` |
| 같음 | 269,824바이트 hwp | 20초 상한까지 끝나지 않음 | 0.91초, 같은 오류 |
| 표준 입력 스크립트(`python -`) | 17,408바이트 hwp | 0.82초, `ENGINE_CRASH`(종료 코드 1) | 0.53초, 같은 오류 |
| 같음 | 269,824바이트 hwp | 20초 상한까지 끝나지 않음 | 0.53초, 같은 오류 |

근거는 `before-{noguard,stdin}-{small,large}.log`와 `after-*.log`다. 자식은 두 경우 모두 시작 단계(`spawn.prepare`가 주 모듈을 다시 실행하는 단계)에서 죽는다. 보호가 없으면 다시 실행한 주 모듈이 `build_document`를 또 불러 `_check_not_importing_main`의 `RuntimeError`가 나고, 표준 입력 스크립트는 주 모듈 파일 `<stdin>`이 없어 `FileNotFoundError`가 난다.

멈춘 부모의 스택은 두 큰 입력에서 같다.

```
multiprocessing/popen_spawn_posix.py, line 62 in _launch
multiprocessing/process.py, line 121 in start
src/docengine/engines/worker.py, line 208 in __init__      (EngineRun: self._process.start())
src/docengine/engines/__init__.py, line 62 in run
src/docengine/api.py, line 78 in parse
src/docparse/assemble.py, line 79 in build_document
```

부모는 결과를 받거나 기다리는 단계가 아니라 입력을 보내는 단계에서 막힌다. CPython 3.12의 `popen_spawn_posix.Popen._launch`는 준비 자료와 프로세스 객체를 pickle로 한 덩어리로 만든다. 프로세스 객체에는 `Process` 인자로 넘긴 엔진·문서 바이트·실행 설정이 들어 있다. 이 덩어리를 자식에게 넘긴 파이프(자식은 명령줄의 `pipe_handle`로 받은 읽기 끝 `child_r`에서 읽고, 부모는 쓰기 끝 `parent_w`에 쓴다)에 `f.write`로 쓰는데, 3.12는 이 쓰기가 끝날 때까지 자식 쪽 읽기 끝(`child_r`)을 부모에서도 닫지 않는다. 자식이 준비 자료만 읽고 죽어도 읽기 끝이 부모에 남아 있으므로 쓰기는 EPIPE를 받지 못한다. 덩어리가 파이프 버퍼(리눅스 기본 64KiB)보다 작으면 쓰기가 버퍼에 다 들어가 끝나고, 부모는 결과 통로에서 EOF를 받아 `ENGINE_CRASH`를 올린다. 크면 쓰기가 끝나지 않는다. 작은 입력과 큰 입력의 결과가 갈린 까닭이 이것이다. `EngineRun`의 처리 시간 상한은 `start()`가 돌아온 뒤에야 세기 시작하므로 이 멈춤을 끊지 못했다. 13차 bid13 작업자의 측정 스크립트가 1시간 넘게 멈춘 것도 같은 경로다.

CPython 3.13의 `_launch`는 쓰기 전에 `child_r`를 닫는다. 3.13 가상환경에서 f606b80을 돌리면 큰 입력은 멈추지 않는 대신 처리하지 않은 `BrokenPipeError`가 `start()`에서 올라오고, 자식이 살아 있으면서 입력을 받아 가지 않는 경우는 3.13에서도 끝나지 않았다(`py313-f606b80.log`).

## 고침

`worker.py`에 `_start_child(target, arguments)`를 두고 `EngineRun`과 `CappedCall`이 함께 쓴다.

1. `Process` 인자에는 자식 진입점 `_child_main`, 대상 함수(`_engine_process_main` 또는 `_output_process_main`), 입력 통로, 결과 통로만 둔다. 그래서 `start()`가 쓰는 덩어리는 호출자의 입력 크기와 상관없이 작고, 자식이 죽어도 쓰기가 버퍼에 들어가 바로 돌아온다.
2. 엔진·문서 바이트·실행 설정(`CappedCall`은 출력 함수와 정본 인자)은 부모가 미리 pickle로 만든 뒤 `start()` 다음에 데몬 스레드가 입력 통로로 보낸다. pickle 오류는 지금처럼 호출한 스레드에서 올라간다. 부모는 `start()` 직후 입력 통로의 읽기 끝을 닫는다. 그래서 자식이 죽으면 보내던 스레드는 EPIPE(`OSError`)를 받고 끝나며, 그 실패는 결과 통로의 EOF나 처리 시간 상한으로 호출자에게 올라간다. `close()`는 자식을 정리한 뒤 이 스레드를 `_JOIN_SECONDS` 안에서 기다린다.
3. 자식은 `_child_main`에 들어가자마자 결과 통로로 `("started",)`를 보내고 입력을 받는다. 부모가 `started`보다 EOF를 먼저 받으면 「엔진 프로세스가 시작하지 못하고 종료 코드 N으로 끝났다」에 `if __name__ == "__main__":` 보호와 파일로 저장한 스크립트 실행을 안내하는 문장을 붙인 `ENGINE_CRASH`를 올린다. `started` 뒤의 EOF는 지금과 같은 「엔진 프로세스가 종료 코드 N으로 끝났다」다. 오류 코드는 그대로 `ENGINE_CRASH`라 호출자와 호환 계층의 오류 처리는 바뀌지 않는다.
4. 처리 시간 상한은 `start()`가 돌아온 때부터 세던 그대로다. 이제 `start()`가 입력 크기와 상관없이 바로 돌아오므로, 자식이 입력을 받아 가지 않고 멈춰 있어도 상한에서 `LIMIT_EXCEEDED`로 끝나고 자식은 정리된다.

입력을 임시 파일로 넘기는 방법도 따져 봤다. 그 방법은 입력 크기만큼 디스크를 쓰고 파일을 지우는 책임이 생기며, 출력 생성(`CappedCall`)의 정본 인자처럼 바이트가 아닌 값은 다시 pickle 파일로 만들어야 한다. 통로와 스레드 방식은 기존 pickle 경로를 그대로 쓰고 바뀌는 곳이 `worker.py` 안에 머물러 이쪽을 골랐다.

## 시험

`tests/acceptance/test_req_eng_006_process_crash.py`에 다섯 개를 더했다. 고치기 전 코드에서 pytest 자체가 멈추지 않도록, 시나리오마다 짧은 스크립트를 하위 프로세스로 돌리고 30초 안에 끝나지 않으면 「부모가 30초 안에 끝나지 않았다」를 돌려받아 단언 실패로 끝낸다. 큰 입력은 파이프 버퍼보다 큰 256KiB다.

| 시험 | 시나리오 | f606b80 | f55fc3a |
|---|---|---|---|
| `unguarded_script_small_input_explains_start_failure` | 보호 없는 스크립트, 1KiB 입력 | 실패: 오류 문구에 「시작하지 못하고」와 보호 안내가 없음 | 통과 |
| `unguarded_script_large_input_ends_with_engine_crash` | 보호 없는 스크립트, 256KiB 입력 | 실패: 30초 안에 끝나지 않음 | 통과(0.86초) |
| `stdin_script_large_input_ends_with_engine_crash` | 표준 입력 스크립트, 256KiB 입력 | 실패: 30초 안에 끝나지 않음 | 통과 |
| `child_dying_while_taking_large_input_is_engine_crash` | 보호가 있는 정상 스크립트의 `CappedCall` 인자에 풀리는 순간 `os._exit(9)`하는 객체와 256KiB 바이트 | 실패: 30초 안에 끝나지 않음 | 통과: 「엔진 프로세스가 종료 코드 9로 끝났다」 |
| `time_limit_holds_while_child_does_not_take_input` | 자식이 주 모듈을 다시 읽다 60초 잠들어 입력을 받아 가지 않음, 처리 시간 상한 2초 | 실패: 30초 안에 끝나지 않음 | 통과: `LIMIT_EXCEEDED`, 7초 미만(실측 3.62초) |

RED 출력은 `red-pytest.log`(5 실패, 기존 7 통과, 125.90초), GREEN 출력은 `green-006.log`(12 통과, 10.60초)다. Python 3.13에서도 같은 시험 파일을 돌렸다. f606b80은 5 실패(큰 입력 둘과 입력 중 죽음은 `BrokenPipeError`, 상한 시험은 30초 안에 끝나지 않음), f55fc3a는 12 통과였다(`py313-*.log`).

## 정상 경로 출력

새 커밋은 `git archive f55fc3a src corpus docs/spec tools tests` 사본(`data/bench/src-f55fc3a`)과 `PYTHONPATH`로 together13과 같은 명령으로 측정했다. 기준은 together13의 899083e 결과다. f606b80은 899083e에 문서만 더한 커밋이라 `src`가 같다(`git diff --stat f606b80 899083e -- src` 출력 없음). 비교에는 together13의 `compare_bench.py`(채점 값은 `seconds`·`render_seconds`·결과 파일 이름, 결과 파일은 `render_seconds`·`engine`을 빼고 비교)를 썼다.

| 묶음 | 결과 | 근거 |
|---|---|---|
| H1 548건 | 통과 536/548(실패 12, 검사불가 0)로 같다. `score_diff 0`, `result_diff 0`, `ink_same True` | `h1-compare.out` |
| 오피스 112건 | 통과 89/112로 같다. 채점 값이 다른 문서는 `numfmt.pptx` 하나(글자 원점 7 → 3/90, 글 순서 42 → 43/76)이고, 결과 파일만 다른 문서는 그것과 `customIndexedColors.xlsx`다. TH-10 +1, TH-11 −4, TH-12 pptx·TH-42 차이는 모두 `numfmt.pptx`에서 왔다 | `office-compare.out` |
| parse-gold 369건 | 문서 채점 값이 다른 문서 0, 형식별·묶음별 표가 같다. 출력 파일(`predictions`·`documents` 각 369개)은 `seconds` 필드만 다르다 | `pq-compare.out`, `pq-files-compare.out` |

`numfmt.pptx`는 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라지는 문서로 together11~13 기록에 적혀 있다. `customIndexedColors.xlsx`는 쪽 글 가운데 인쇄 시각 한 곳(06:50:15 → 15:03:53)만 바뀌었고 채점 값은 같다. 둘 다 실행 시각의 차이이며 코드 차이가 아니다.

parse-gold 정답은 together13이 899083e에서 다시 만든 정답 폴더를 링크해 썼다(`fetch_corpus.py --verify --bundle parse-gold`가 일치 369). together7의 정답 폴더는 이미지 정답 하나가 지금 목록과 달라(일치 368, 불일치 1) 쓰지 않았다.

짝 측정(`timing_pair.py`)은 h1·o-office 목록에서 크기 분위로 고른 31개 문서(5,984~16,711,680바이트)를 기준·새 커밋 사본에서 번갈아 세 번씩 `engines.run(...).result()`로 돌렸다. 정본 전체(단계 시간 제외)와 그림 표의 해시가 31개 문서 모두 여섯 번 내내 같았다(`timing-summary.out`의 `digest_same_all_runs 31 / 31`). doc·ppt 여섯 건은 LibreOffice 명령 없이 돌려 엔진 프로세스를 띄우지 않고 `MISSING_COMPONENT`로 끝났으므로 이 비교에서 의미가 없다.

## 처리 시간

bench 전체 시간은 기계 부하가 달라 together13과 맞댈 수 없다. 시작 때 1분 부하가 H1 14.36(together13 1.82), 오피스 7.01(2.73), parse-gold 6.49(1.02)였고, 걸린 시간은 H1 33분 53초(21분 18초), 오피스 20분 1초(17분 11초), parse-gold 11분 34초(10분 24초)였다. H1의 big_file 그리기도 103.4초(79.9초)였다. 그래서 같은 시간대에 기준·새 커밋을 번갈아 돌려 비교했다. 판정 기준은 결과를 보기 전에 「새 커밋 중앙값과 기준 중앙값의 차이가 50ms 이하이거나 기준 실행 사이의 흔들림(최댓값 − 최솟값)보다 작으면 같다」로 정했다(큰 문서·넘기는 비용 측정에 적용).

| 측정 | 결과 | 근거 |
|---|---|---|
| 31개 문서 × 3회 | 문서별 중앙값 합 22.80초 → 23.31초, 문서별 비율의 중앙값 1.0065 | `timing-summary.out` |
| 큰 문서 4개 × 10회 | 342,528바이트 hwp 5.143 → 5.146초, 2,850,304바이트 hwp 2.503 → 2.514초, 13,104,306바이트 docx 0.350 → 0.354초, 16,711,680바이트 hwp 4.979 → 5.002초. 넷 모두 차이가 기준 흔들림(0.034~0.335초)보다 작다. 정본 해시도 넷 모두 같다 | `timing-large-summary.out` |
| 넘기는 비용(입력을 읽지 않는 시험용 엔진) × 10회 | 0MiB 0.314 → 0.315초, 1MiB 0.323 → 0.312초, 16MiB 0.358 → 0.354초, 64MiB 0.408 → 0.473초 | 같은 파일 |

31개 문서 3회 측정에서 16,711,680바이트 hwp가 5.20초에서 5.65초로 벌어졌지만, 같은 문서를 10회 번갈아 잰 값은 4.979초와 5.002초였다. 3회 측정의 차이는 실행 사이의 흔들림이었다. 64MiB 입력은 차이 65ms가 기준 흔들림 69ms보다 작아 미리 정한 기준으로는 같다. 다만 새 커밋의 최솟값(0.453초)이 기준 중앙값보다 커서 실제로 조금 늘었다고 본다. 자식이 입력 통로에서 바이트를 받은 뒤 다시 풀면서 복사가 한 번 더 생기는 것으로 추정하며, 코드로는 확인하지 않았다. 측정한 말뭉치에서 가장 큰 입력(16,711,680바이트)에서는 차이가 보이지 않았다.

## 전체 확인

| 확인 | 결과 | 명령·근거 |
|---|---|---|
| 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음, 작업 폴더 f55fc3a) | 3,192 통과, 실패 0, 건너뜀 0(48분 5초, 시작 부하 9.64). together13의 3,187건에 새 시험 5건을 더한 수다 | `pytest-a.out`, together13 (가)와 같은 명령 |
| ruff check·ruff format --check·mypy | 모두 통과(369 files already formatted, 153 source files) | `lint.out` |
| 뷰어 빌드 | `npm ci && npm run build` 종료 코드 0 | `viewer-build.log` |

처음 고친 뒤 관련 시험 다섯 파일을 한꺼번에 400초 상한으로 돌린 실행은 상한에서 끊겼다(`green-pytest.log`). 메모리 상한 시험의 명령줄 폭탄 시험(매개변수 38개, 시험 하나의 시간 상한 900초)이 원래 느린 것이었고, 같은 매개변수 하나(`docx_grid_after`)를 f606b80 사본과 새 코드로 돌린 시간은 53.49초와 53.86초로 같았다(`hang-004.log`는 그때 찍은 스택). 전체 pytest에서 이 파일은 모두 통과했다.

## 안내

README의 메모리 상한 절 뒤에 한 문단을 더했다. 파이썬 API를 부르는 스크립트는 엔진 호출을 `if __name__ == "__main__":` 아래에 두고 파일로 저장해 실행해야 한다는 것, 보호가 없거나 표준 입력으로 넘기면 자식이 시작하지 못한다는 것, 그때 받는 오류 문구, 그리고 자식이 입력을 받다 죽거나 멈춰도 호출자가 기다리지 않는다는 것을 적었다. pilotdoc14의 `docs/pilot.md`가 합쳐지면 together14가 그 문서의 엔진 프로세스 절(보호 없는 호출의 증상 표)을 이 동작에 맞춰 옮기면 된다. 그 표의 「부모가 끝나지 않았다」 두 줄은 f55fc3a부터 「1초 안에 시작 실패 `ENGINE_CRASH`」로 바뀐다.

## 범위 밖 영향

- 오류 문구: 자식이 대상 함수에 들어가기 전에 끝나면 `ENGINE_CRASH` 문구가 「시작하지 못하고」로 바뀐다. 오류 코드와 HTTP 상태는 그대로다. 변환 서버가 요청을 멈추려고 자식을 끝낼 때 `started` 전이면 이 문구가 나오지만, 서버는 지금처럼 멈춘 이유로 바꿔 올린다(`server/__init__.py`의 `raise_if_stopped`).
- 호환 계층(`src/docparse`)과 엔진 출력은 고치지 않았다. hwp 출력은 H1 결과 파일과 짝 측정의 정본 해시로 그대로임을 확인했다.

## 확인하지 못한 것

- Windows와 macOS에서는 돌리지 않았다. 바꾼 코드는 표준 라이브러리의 `Pipe`·`Process`·`threading`만 써서 운영체제별 분기가 없지만, Windows의 시작 경로(`popen_spawn_win32`)에서 이 멈춤이 생기는지와 고친 뒤 동작은 확인하지 못했다.
- 시작 자료에는 여전히 준비 자료(`sys.path`, `sys.argv` 등)가 들어간다. 이것이 64KiB를 넘을 만큼 큰 호출자에서는 3.12의 같은 멈춤이 남을 수 있다.
- 파이썬은 기본으로 SIGPIPE를 무시해 끊긴 통로 쓰기가 `OSError`가 된다. 호출자가 SIGPIPE를 기본 동작으로 되돌려 두었다면 죽은 자식에게 입력을 보내던 부모가 신호로 끝날 수 있는데, 이 경우는 시험하지 않았다(고치기 전 3.13의 `start()`도 같은 조건이다).
- 「입력을 받다 죽음」 시험은 자식이 입력을 다 읽은 뒤 풀다가 죽는 경우다. 읽는 도중 SIGKILL로 죽는 경우는 시험하지 않았다. 부모가 읽기 끝을 닫아 두었으므로 같은 EPIPE 경로로 끝날 것으로 보지만 추론이다.
- 64MiB 입력에서 늘어난 65ms의 원인은 코드로 확인하지 않았다.
