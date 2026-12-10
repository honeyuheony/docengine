# mission-5 daemon14 노드: daemon 작업자 안에서도 엔진 프로세스를 띄우게

docengine은 엔진과 출력 생성을 문서마다 따로 띄운 자식 프로세스(엔진 프로세스)에서 돌린다(`src/docengine/engines/worker.py`의 `EngineRun`·`CappedCall`). 시범 운영 전 대조에서, 문서 변환을 자체 작업자 풀에서 돌리는 서비스가 막혔다. 그 작업자는 spawn 방식(새 파이썬 인터프리터를 띄우는 방식)의 `daemon=True` 프로세스이고, 그 안에서 `docparse.build_document`를 부르면 엔진 프로세스를 `multiprocessing.Process`로 띄우려다 `AssertionError: daemonic processes are not allowed to have children`로 실패한다. `multiprocessing`은 daemon 프로세스가 자식을 두지 못하게 막기 때문이다. 서비스 코드는 고치지 않는다는 전제라 docengine 쪽에서 풀었다. 측정 스크립트와 출력은 worktree의 `data/bench/daemon14`(저장소 밖)에 있다.

출발 커밋은 a8b4eb0이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 6eb6fd4 | 구조 변경 | 자식 진입점(`_child_main`)이 대상 함수를 Process 인자가 아니라 입력 통로로 받도록 정리하고, spawn으로 띄우는 부분을 `_start_spawn_child`로 뗐다 |
| abb3d39 | 동작 변경 | POSIX(리눅스·macOS)에서 엔진 프로세스를 `subprocess`로 띄운다. 새 시험 파일 둘과 승인받은 기존 시험 변경 |
| a59d394 | 동작 변경 | 부모 감시 스레드가 잡은 주소 공간을 상한에 더해, 변환이 쓸 수 있는 주소 공간을 a8b4eb0과 같게 맞췄다 |
| f8249e4 | 동작 변경 | 끝난 자식을 50ms 간격 조회가 아니라 sentinel 파이프의 EOF로 곧바로 거둔다 |
| 912423b | 문서 | `docs/pilot.md`, `README.md`, `docs/compat/README.md` |
| 576d907 | 구조 변경 | `worker.py` 주석 한 줄의 용어(코드는 f8249e4와 같다) |
| 3a07cdd | 문서 | 이 기록의 첫 버전, `docs/pilot.md` 용어 세 곳 |
| 786760f | 동작 변경 | 문서 바이트에 `__main__` 글자가 있어도 주 모듈 참조가 실제로 있을 때만 주 모듈을 다시 읽는다(검토 결함 1, 글자 검색 뒤 `__module__` 재순회) |
| 48b4802 | 동작 변경 | 주 모듈 참조를 pickle이 저장하는 전역 이름으로 판별한다(지휘자 letter-494). 시험을 세 경우로 늘림 |
| 5f672c4 | 문서 | 첫 검토 결함을 반영한 이 기록, `docs/pilot.md` 2.5절 수치 두 곳 |
| a2ad1b0 | 동작 변경 | 판별을 pickle 연산이 가리키는 전역 모듈 이름으로 바꿈(두 번째 검토 결함). 시험 셋 더함 |
| dd48bee | 동작 변경 | 보내는 쪽 판별을 지우고, 자식이 입력을 풀며 `find_class`로 주 모듈 전역을 찾을 때만 주 모듈을 읽는다(지휘자 letter-503) |
| 이 버전을 더한 커밋 | 문서 | 두 번째 검토를 반영한 이 기록, `docs/pilot.md`·`README.md` 판별 서술 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 spawn daemon 프로세스와 Pool 작업자 안에서 hwp 변환이 성공하고 상한 초과·자식 죽음이 정해진 오류로 끝나며, 고친 동작마다 a8b4eb0에서 실패하는 시험이 있다 | 충족. daemon 프로세스·Pool 작업자 안에서 hwp 한 건을 `build_document`와 `api.parse`로 읽고, 엔진 죽음은 `ENGINE_CRASH`, 시간·메모리 상한 초과는 `LIMIT_EXCEEDED`로 끝난다. 고친 동작을 지키는 `test_req_eng_006_daemon_caller.py`의 16건은 a8b4eb0에서 단언 실패하고, 감시 스레드 몫을 지키는 시험은 그 몫을 만든 abb3d39에서 실패한다. 거두기 지연은 시험 대신 짝 측정으로 확인했다 | 아래 「시험」 |
| c2 H1 548·parse-gold 369·오피스 112 출력이 a8b4eb0과 같고, 자식 시작 시간과 자식 메모리 측정값이 기록되며, 전체 pytest 세 경로·ruff·mypy가 통과한다 | 충족. H1과 parse-gold는 채점 값·출력 파일이 같고, 오피스는 실행 시각을 글로 담는 두 문서의 시각 숫자만 다르다. 시작 시간과 메모리는 아래 두 절에 있다. 전체 pytest (가) 3,263 통과(실패·건너뜀 0, dd48bee), (나) 2,572 통과·685 건너뜀(912423b), (다) 뷰어 인수 시험 20 통과(912423b), ruff·format·mypy 통과(dd48bee) | 아래 「정상 경로 출력」, 「시작 시간」, 「자식 메모리」, 「전체 확인」 |
| c3 `docs/pilot.md`에 daemon 풀 안 호출, 바뀐 주 모듈 보호 설명, 동시 실행 수 × 상한 메모리와 `DOCENGINE_MEMORY_LIMIT_MIB` 권장값 근거가 반영된다 | 충족 | 아래 「안내」 |


## 재현

지휘자가 받은 재현과 같은 모양(spawn 컨텍스트의 `daemon=True` 프로세스 안에서 공개 hwp 한 건을 `docparse.build_document`로 읽음)을 a8b4eb0 코드에서 scratchpad 스크립트로 돌려 `('error', 'AssertionError', 'daemonic processes are not allowed to have children')`를 받았다. 받은 재현 스크립트와 이 확인 스크립트는 저장소에 넣지 않았고, 저장소에는 처음부터 지은 시험만 넣었다(아래 「시험」).

## 방식 결정

엔진 프로세스를 `multiprocessing.Process` 대신 `subprocess.Popen`으로 띄우는 방식을 모든 호출에 쓰고, daemon일 때만 갈라지지 않게 했다. 지휘자가 권한 방향이고, 따져 본 결과는 다음과 같다.

| 안 | 판단 |
|---|---|
| daemon일 때만 `multiprocessing`의 daemon 표지(`current_process()._config["daemon"]`)를 잠시 지우고 띄운다 | 비공개 상태를 고치는 우회이고, 주 모듈을 다시 읽는 비용과 보호 없는 스크립트의 시작 실패가 그대로 남아 고르지 않았다 |
| daemon일 때만 `subprocess`로 띄운다 | 두 경로가 리눅스에서 함께 살아 시험할 경로가 둘이 된다. 아래처럼 한 방식으로 바꾼 뒤 시험과 측정에서 문제가 없어 물러날 까닭이 없었다 |
| 모든 호출을 `subprocess`로 띄운다(고른 안) | daemon 제약이 없다. 자식은 부모의 주 모듈을 다시 읽지 않으므로, 보호 없는 스크립트의 시작 실패와 무거운 주 모듈을 다시 읽는 시작 비용(아래 「시작 시간」)이 함께 없어진다 |

Windows는 지금의 spawn 경로를 그대로 둔다. `subprocess`로 파이프 fd를 자식에게 물려주는 `pass_fds`가 POSIX에만 있고, Windows에서 같은 일을 하려면 핸들 상속 목록(`STARTUPINFO.lpAttributeList`)과 `PipeConnection`을 새로 짜야 한다. 이 기계에는 Windows가 없어 그 코드를 돌려 볼 수 없으므로, 「지금 되는 것이 안 되게 되지 않는다」를 지키는 가장 확실한 방법은 Windows 경로를 바꾸지 않는 것이다. Windows 경로도 대상 함수를 입력 통로로 받는 같은 자식 진입점을 쓰며, 리눅스에서 그 경로로 바꿔 돌리는 단위 시험 셋(`tests/unit/engines/test_worker_spawn_path.py`)이 지킨다. 그래서 Windows에서는 주 모듈을 늘 다시 읽고, daemon 작업자 안에서는 예전처럼 엔진 프로세스를 띄우지 못한다. 시범 대상 환경은 리눅스다.

## 고침

`src/docengine/engines/worker.py`를 고쳤고, 호출부(`src/docengine/engines/__init__.py`의 `run`, 서버, 명령줄)는 바꾸지 않았다.

1. 부모는 대상 함수와 인자를 한 덩어리로 pickle한다. 리눅스·macOS에서는 파이프 넷(입력, 결과, 생명선, sentinel)을 `os.pipe`로 만들고 `subprocess.Popen([sys.executable, <인터프리터 플래그>, "-c", <부트스트랩>, <자식 쪽 fd 넷>], pass_fds=...)`로 자식을 띄운다. 실행 파일은 `multiprocessing.spawn.get_executable()`이고, 인터프리터 플래그(`-X`·`-W`·`-O` 등)는 spawn과 같은 함수로 만든다. 부모는 자식 쪽 끝을 곧바로 닫는다.
2. 부트스트랩은 표준 라이브러리만 쓴다. 받은 fd로 `multiprocessing.connection.Connection`을 만들고, 입력 통로의 첫 메시지인 spawn 준비 자료(`multiprocessing.spawn.get_preparation_data`가 만드는 `sys.path`·`sys.argv`·작업 폴더 등)를 `multiprocessing.spawn.prepare`로 둔 다음에야 docengine을 import한다. 그래서 자식은 부모의 `sys.path`(시험의 `conftest`가 더한 경로, 실행 중 더한 경로 포함)로 대상 함수를 찾는다. spawn이 넘기던 준비 자료와 같은 몫이다.
3. 주 모듈은 자식이 입력을 풀다가 주 모듈(`__main__`, spawn 작업자 안에서는 `__mp_main__`)의 전역 이름을 처음 찾을 때만 spawn처럼 `__mp_main__`으로 다시 읽는다(dd48bee). 부모는 주 모듈 자리(spawn 준비 자료의 `init_main_from_name`·`init_main_from_path`)를 늘 넘기고, 자식은 입력을 `pickle.Unpickler` 하위 클래스로 풀며 `find_class(module, name)`에서 이 판단을 한다. `find_class`는 pickle이 전역 참조(클래스·함수, `__reduce__`가 문자열을 돌려준 싱글턴 등)를 찾을 때마다 정확히 불리므로, 보내는 쪽에서 pickle의 저장 방식을 흉내 낼 필요가 없다. 다시 읽다 실패하면(보호 없는 주 모듈이 엔진을 또 띄우려다 나는 `RuntimeError`, 표준 입력 스크립트의 `FileNotFoundError` 등) 자식은 오류를 표준 오류에 찍고, 결과 통로로 「시작하지 못하고」와 `if __name__ == "__main__":` 안내가 담긴 `ENGINE_CRASH`를 보낸 뒤 끝난다. 보내는 pickle은 a8b4eb0과 같고, 받는 쪽 비용은 `find_class` 덮어쓰기 때문에 H1에서 가장 큰 파일의 정본(9MiB)을 풀 때 0.102초에서 0.136초로 늘었다. 64MiB 바이트 입력은 0.028초로 같다(`unpickle-alt.out`). 이 판단은 검토를 거치며 세 번 바뀌었다. 처음 버전(abb3d39~3a07cdd)은 pickle 바이트에 두 이름의 글자만 있으면 다시 읽어, 그 글자가 든 문서를 보호 없는 스크립트가 읽으면 시작 실패로 끝났다. 786760f(글자 검색 뒤 `__module__` 속성 재순회), 48b4802(`reducer_override`에서 `pickle.whichmodule`), a2ad1b0(pickle 연산 읽기)는 모두 보내는 쪽에서 pickle을 흉내 내는 방식이었다. 48b4802는 `__reduce__`가 문자열을 돌려주는 주 모듈 싱글턴을 놓치고 `bytes.fromhex` 같은 내장 메서드를 주 모듈로 잘못 보았다(두 번째 검토). 그래서 지휘자 권고(letter-503)대로 받는 쪽 판단으로 바꿨다.
4. 메시지 형식(`started`·`page`·`image`·`parsed`·`finished`·`finished_bytes`·`done`·오류)과 통로 사용은 그대로다. engproc14가 고친 것(인자를 시작 뒤 입력 통로로 보내는 데몬 스레드, 자식이 죽으면 EPIPE로 끝나는 입력 쓰기, `started` 전 EOF의 시작 실패 문구, 메시지 중간 끊김의 `OSError` 처리)도 그대로 쓴다.
5. 자식은 부모만 쓰기 끝을 쥔 생명선 파이프를 데몬 스레드로 읽는다. 부모가 죽으면 읽기가 EOF로 돌아오고 자식은 `os._exit`로 끝난다. 그래서 서비스 프로세스나 작업자 풀의 작업자가 죽어도 엔진 프로세스가 고아로 남지 않는다. 호출이 끝나면 지금처럼 `close()`가 자식을 거두고(살아 있으면 kill) 생명선을 닫는다.
6. 자식은 받은 fd 넷을 다시 상속 불가로 돌린다. `pass_fds`는 그 fd를 자식 안에서 상속 가능으로 만들므로, 엔진이 fd를 닫지 않는 하위 프로세스를 남기면 그 프로세스가 결과 통로를 쥐어 부모가 EOF를 받지 못했다. a8b4eb0의 spawn 경로도 같았다(아래 「시험」의 손자 프로세스 시험이 a8b4eb0에서 30초를 기다림).
7. 감시 스레드는 스택 8MiB와 스레드별 malloc arena 64MiB의 주소 공간을 예약한다. 실제 메모리는 거의 쓰지 않지만 주소 공간 상한(`RLIMIT_AS`)에서는 변환 몫을 줄이므로, 스레드를 띄우기 전후의 VmSize 차이를 측정해 상한에 더한다(a59d394). 그 밖의 시작 크기 보정(평소 시작 크기 128MiB를 넘는 몫을 더함)은 그대로다.
8. 자식을 거둘 때 `Popen.wait(timeout)`을 쓰면 자식 종료를 0.5ms부터 두 배씩 늘려 최대 50ms 간격으로 조회하므로, 일찍 끝난 자식도 63.5ms가 지나야 거뒀다. 자식만 쓰기 끝을 쥐는 sentinel 파이프를 하나 더 두고, `join`은 그 EOF를 `multiprocessing.connection.wait`로 기다린 뒤 거둔다(f8249e4). spawn이 자식 종료를 기다리는 방식과 같다. 자식이 sentinel만 먼저 닫는 경우를 위해 거둘 때도 시간 상한을 둔다.

### 주 모듈의 함수를 넘기는 호출부

저장소 안에서 주 모듈에 정의한 함수를 `CappedCall`이나 엔진 실행에 넘기는 호출부를 찾았다. 명령줄의 `_render`가 넘기는 `docengine.cli._page_bytes`는 `docengine` 명령(콘솔 스크립트)으로 실행하면 `docengine.cli` 모듈의 함수다. `python -m docengine.cli`로 실행하면 `__main__`의 함수가 되지만, 그때는 3번에 따라 `docengine.cli`를 `__mp_main__`으로 다시 읽어 찾는다(그 모듈은 `if __name__ == "__main__":` 보호가 있다). 시험 가운데 주 모듈에 함수를 두는 것은 `test_req_eng_004_memory_limit.py`의 `RESERVING_MAIN`인데, 넘기는 함수(`allocated_size`)는 시험 모듈에서 import한 것이라 해당하지 않는다. bench와 도구(`tools/`)는 엔진을 `docengine.engines.run`이나 호환 계층으로만 부른다. 그래서 고칠 호출부는 없었고, 주 모듈 함수 넘기기는 새 시험 둘(보호 있음·없음)이 지킨다.

## 시험

새 시험은 모두 처음부터 지은 코드다. 고친 동작마다 a8b4eb0에서 실패하는 시험을 두었다. a8b4eb0 실행은 `git archive a8b4eb0`의 `src` 사본에 새 시험 파일을 넣고 `PYTHONPATH`로 그 사본을 앞세워 돌렸다(`data/bench/daemon14/red-daemon-a8b4eb0-r2tests.log`). 문서에 주 모듈 이름 글자가 든 경우의 세 시험은 3a07cdd 사본에서도 단언 실패했다(`red-naming-3a07cdd.log`).

`tests/acceptance/test_req_eng_006_daemon_caller.py`(21건)

| 시험 | 지키는 동작 | a8b4eb0 | 고친 뒤 |
|---|---|---|---|
| `hwp_converts_inside_a_daemon_caller[daemon_process·pool_worker]` | spawn `daemon=True` 프로세스와 `multiprocessing.Pool` 작업자 안에서 H1 hwp 한 건(73,216바이트)을 `docparse.build_document`와 `api.parse`로 읽어, 부모에서 읽은 요소 수·쪽 수(14, 1)와 같다. 말뭉치 표시(`corpus`)가 있어 말뭉치가 없으면 건너뛴다 | 둘 다 실패: `('error', 'AssertionError: daemonic processes are not allowed to have children')` | 통과 |
| `engine_crash_inside_a_daemon_caller[…]` | 같은 두 곳에서 엔진이 `os._exit(70)`하면 「엔진 프로세스가 종료 코드 70로 끝났다」 `ENGINE_CRASH` | 둘 다 실패(같은 `AssertionError`) | 통과 |
| `time_limit_inside_a_daemon_caller[…]` | 같은 두 곳에서 처리 시간 상한 1초를 넘기면 `LIMIT_EXCEEDED` | 둘 다 실패 | 통과 |
| `memory_limit_inside_a_daemon_caller[…]` | 같은 두 곳에서 상한 512MiB 아래 1GiB를 잡으면 「512MiB」가 담긴 `LIMIT_EXCEEDED` | 둘 다 실패 | 통과 |
| `engine_crash_is_reported_while_a_grandchild_lives_on` | 엔진이 fd를 닫지 않는 하위 프로세스(30초 잠)를 남기고 죽어도 10초 안에 「종료 코드 3」 `ENGINE_CRASH` | 실패: 30.2초 걸림(손자가 결과 통로를 쥠) | 통과 |
| `engine_process_ends_after_the_call` | 결과를 받은 뒤 엔진 프로세스가 남지 않는다(엔진이 띄운 non-daemon 스레드의 심장 박동 파일이 10초 안에 멈춘다) | 통과 | 통과 |
| `engine_process_ends_when_its_caller_is_killed` | 호출자 스크립트를 `Popen.kill()`로 끝내면 엔진 프로세스도 10초 안에 끝난다(심장 박동 파일이 멈춘다) | 실패: 10초 뒤에도 박동이 이어짐 | 통과 |
| `engine_process_does_not_reload_the_callers_main_module[plain_text·text_naming_main]` | 보호된 스크립트가 엔진을 한 번 부를 때 주 모듈이 한 번만 실행된다(`__name__` 기록이 `["__main__"]`). 문서가 `__main__`·`__mp_main__` 글자를 담아도 같다 | 둘 다 실패: `['__main__', '__mp_main__']`(글자 든 문서는 3a07cdd에서도 실패) | 통과 |
| `function_from_the_callers_main_module_runs_in_the_engine_process` | 보호가 있는 스크립트의 주 모듈 함수를 `CappedCall`에 넘기면 결과 42를 받는다 | 통과 | 통과 |
| `unguarded_script_reading_text_naming_main_finishes[script_file·stdin_script]` | 보호 없는 스크립트와 표준 입력 스크립트가 `__main__`·`__mp_main__` 글자가 든 txt를 읽어도 끝까지 돈다(출력 `finished`) | 둘 다 실패: 시작 실패 `ENGINE_CRASH`(3a07cdd에서도 같은 실패) | 통과 |
| `singleton_from_the_callers_main_module_reaches_the_engine_process` | 보호된 스크립트가 `__reduce__`로 전역 이름 문자열을 돌려주는 주 모듈 싱글턴을 `CappedCall`에 넘기면 결과(`True`)를 받는다 | 통과(a8b4eb0은 spawn이 늘 주 모듈을 읽음). 5f672c4에서 실패 | 통과 |
| `unguarded_script_passing_a_builtin_method_finishes[bytes.fromhex·datetime.now]` | 보호 없는 스크립트가 다른 모듈의 내장 메서드를 `CappedCall`에 넘겨도 주 모듈을 읽지 않고 끝까지 돈다(결과 형 `bytes`·`datetime`) | 둘 다 실패(시작 실패). 5f672c4에서도 실패 | 통과 |
| `unguarded_main_passing_its_own_function_explains_start_failure[small_input·large_input]` | 보호 없이 주 모듈 함수를 넘기면 1KiB·256KiB 입력 모두 「시작하지 못하고」와 `if __name__ == "__main__":` 안내가 담긴 `ENGINE_CRASH` | 통과 | 통과 |

a8b4eb0에서 통과하는 다섯은 동작을 바꾸지 않은 것(호출 뒤 정리, 주 모듈 함수·싱글턴 넘기기)을 새 방식에서도 지키려고 둔 시험이다. 전체 21건은 a8b4eb0 사본에서 16 실패·5 통과였다(`red-daemon-a8b4eb0-r2tests.log`). 싱글턴·내장 메서드 시험 셋은 5f672c4 사본에서 단언 실패했다(`red-r2-5f672c4.log`). 지휘자는 보호 없이 주 모듈 함수를 넘기는 경우의 안내 문구를 작은·큰 입력 둘 다 새 시험으로 지키라고 했다(letter-471).

`tests/unit/engines/test_worker_spawn_path.py`(3건)는 `_USES_SUBPROCESS`를 거짓으로 바꿔 Windows가 쓰는 spawn 경로를 리눅스에서 돌린다. 결과·`ENGINE_CRASH` 두 건과, 두 경로가 변환에 남기는 주소 공간의 차이가 16MiB 미만인지 보는 한 건이다. 마지막 시험은 a59d394 전(abb3d39)에 subprocess 경로 896MiB, spawn 경로 938MiB로 실패했다.

### 기존 시험의 변경

`tests/acceptance/test_req_eng_006_process_crash.py`의 기대값을 지휘자 승인(letter-471)을 받고 바꿨다. 고친 코드에서 이 파일의 네 건이 실패했고(22 통과, 4 실패), 바꾼 뒤 12건이 모두 통과한다.

| 전 | 후 | 이유 |
|---|---|---|
| `unguarded_script_small_input_explains_start_failure` | `unguarded_script_small_input_finishes` | 보호 없는 스크립트가 엔진 모듈만 넘기면 엔진 프로세스가 주 모듈을 다시 읽지 않아 시작 실패가 없어졌다. 단언을 `ENGINE_CRASH`와 「시작하지 못하고」에서 출력 첫 줄 `finished`로 바꿨다 |
| `unguarded_script_large_input_ends_with_engine_crash` | `unguarded_script_large_input_finishes` | 같음 |
| `stdin_script_large_input_ends_with_engine_crash` | `stdin_script_large_input_finishes` | 같음. 표준 입력 스크립트도 다시 읽을 파일이 필요 없다 |
| `time_limit_holds_while_child_does_not_take_input`의 시나리오에서 자식이 주 모듈을 다시 읽다(`__mp_main__`일 때) 60초 잠듦 | 시나리오 폴더의 `sitecustomize.py`가, 스크립트가 시작한 뒤 정한 환경 변수를 물려받은 엔진 프로세스만 시작할 때 60초 재움 | 엔진 프로세스는 주 모듈을 다시 읽지 않고, 읽더라도 dd48bee부터는 입력을 다 받은 뒤라 「입력을 받아 가지 않는」 상태를 만들 수 없다. 주 모듈 재적재에 기대지 않고 입력을 받기 전에 멈추게 했다(letter-471 승인, 세 번째 검토 결함과 letter-567 승인). 단언(`LIMIT_EXCEEDED`, 7초 미만)과 256KiB 입력은 그대로다. 부모가 입력을 동기로 보내게 바꾼 변이 사본(M7)에서는 「부모가 30초 안에 끝나지 않았다」로 실패한다(`m7-mutant.log`) |

쓰는 곳이 없어진 `assert_start_failure_explained`를 지웠고 `_UNGUARDED` 주석을 바뀐 동작으로 고쳤다.

### 검토자의 판별 표 열다섯 경우

두 번째 검토의 판별 표(주 모듈 인스턴스, 호출 가능 인스턴스, partial, 바운드·클래스·정적 메서드, 람다, 중첩 함수, `MainLimits`, spawn 작업자 안 일반 호출과 `__mp_main__` 함수, Enum·중첩 클래스·dataclass·NamedTuple, 다른 모듈 함수를 내는 `__reduce__`, 싱글턴 `__reduce__` 문자열, 내장 메서드)를 dd48bee에서 보호 있음·없음 스크립트로 다시 돌렸다(`judge/run_judgement.py`, 결과 `judge/new3.jsonl`). 보호 있는 스크립트는 열다섯 경우 모두 검토자 표의 통과 줄과 같은 결과와 주 모듈 실행 기록을 냈고, 결함이던 두 줄은 이제 싱글턴이 결과를 받으며 주 모듈을 한 번 다시 읽고(`['__main__', '__mp_main__']`), 내장 메서드는 주 모듈을 다시 읽지 않고 결과를 받는다(`['__main__']`). 보호 없는 스크립트는 주 모듈 전역을 넘기는 여덟 경우와 싱글턴이 시작 실패 `ENGINE_CRASH`, 람다·중첩 함수는 부모 쪽 pickle 오류, 다른 모듈 함수를 내는 `__reduce__`와 내장 메서드는 성공이다. 보호 없는 spawn 작업자 두 경우는 `multiprocessing.Pool`이 주 모듈을 실행하다 죽은 작업자를 계속 다시 띄워 120초 상한에 걸렸고, docengine과 상관없는 `multiprocessing` 동작이다(검토자 표도 `multiprocessing` 자체 오류로 적음). 시나리오가 모든 예외를 잡으면 자식이 주 모듈을 읽다 나는 `RuntimeError`까지 삼켜 주 모듈 읽기가 끝까지 가므로, 표를 맞추려고 그 예외는 잡지 않게 했다(spawn도 같다).

### 시험으로 두지 않은 것

자식 거두기 지연(8번)은 시간 측정으로만 확인했다. 지연의 크기는 자식이 끝나는 시점이 조회 간격과 어디서 만나는지에 따라 0~50ms로 흔들려, 기계 부하가 있으면 문턱을 안정되게 잡을 수 없었다. 처음 쓴 시험(자식이 끝날 때 35ms 머물게 하고 거두기가 55ms 안인지 봄)은 a8b4eb0에서도 82ms로 실패해 문턱이 틀렸음을 보여 주었고, 넣지 않았다. 아래 「시작 시간」의 짝 측정이 근거다.

Python 3.13.18과 3.14.4 가상환경(`data/venv313`, `data/venv314`, `uv sync --all-extras --frozen`)에서도 엔진 프로세스 시험 네 파일(`test_req_eng_006_daemon_caller.py`, `test_req_eng_006_process_crash.py`, `test_worker_spawn_path.py`, `test_worker_channel.py`)이 dd48bee에서 37건 모두 통과했다(`py313-dd48bee.log`, `py314-dd48bee.log`). 3.14는 리눅스의 기본 시작 방식이 forkserver라 spawn 준비 자료의 시작 방식 값이 다르다.

## 시작 시간

같은 시간대에 a8b4eb0과 f8249e4의 `git archive` 사본을 번갈아 10번씩 돌렸다(`start_once.py`, `start2.jsonl`, 요약 `start2-summary.out`, 11:07~11:10, 시작 1분 부하 2.15). 한 번 돌 때 자식 띄우기 왕복(`CappedCall(len, (b"",), None).result()`, 정리 포함)을 5번, 작은 hwp(`public/law_18453497.hwp`, 22,016바이트) `build_document`를 3번 측정한다. 주 모듈은 아무것도 더 import하지 않는 것(가벼움)과 pymupdf를 import하는 것(무거움, 주소 공간 3,127MiB) 둘이다.

| 주 모듈 | 측정 | a8b4eb0 중앙값(최소~최대) | f8249e4 중앙값(최소~최대) |
|---|---|---|---|
| 가벼움 | 자식 띄우기 왕복 50회 | 0.214초(0.206~0.238) | 0.217초(0.209~0.238) |
| 가벼움 | 작은 hwp `build_document` 30회 | 0.373초(0.361~0.411) | 0.383초(0.360~0.420) |
| 무거움 | 자식 띄우기 왕복 50회 | 0.696초(0.642~0.750) | 0.216초(0.208~0.234) |
| 무거움 | 작은 hwp `build_document` 30회 | 0.833초(0.784~0.904) | 0.373초(0.362~0.405) |

가벼운 주 모듈에서 두 커밋의 차이(3ms, 10ms)는 범위가 겹쳐 같다고 본다. 무거운 주 모듈에서는 a8b4eb0의 자식이 주 모듈을 다시 읽으며 pymupdf를 import하는 0.48초가 없어졌다.

받는 쪽 판별로 바꾼 dd48bee도 같은 방식으로 a8b4eb0과 번갈아 10번씩 측정했다(`start3.jsonl`, `start3-summary.out`, 15:59, 시작 1분 부하 2.73). 가벼운 주 모듈의 왕복은 0.207초(0.203~0.234)와 0.210초(0.206~0.232), 작은 hwp `build_document`는 0.365초와 0.361초로 같고, 무거운 주 모듈에서는 왕복이 0.633초에서 0.208초로, `build_document`가 0.768초에서 0.360초로 줄었다.

거두기 지연은 a59d394에서 먼저 찾았다. 같은 방식의 측정(`start.jsonl`, `start-summary.out`)에서 가벼운 주 모듈의 왕복이 0.227초에서 0.257초로 늘었고, 받기와 정리를 나눠 측정한 `join_probe.py`에서 정리(`close`)가 a8b4eb0 27~51ms, a59d394 늘 64ms, f8249e4 35~66ms였다. 두 커밋의 import 시간 합계는 421ms와 396ms로 비슷해(`importtime-*.log`) import는 원인이 아니었다.

`docs/pilot.md` 5.2절의 표본 두 건(3쪽 보도자료 269,824바이트, 수출입 현황 418,816바이트)도 같은 방식으로 번갈아 10번씩 측정했다(`build_pair.jsonl`, `build-pair-summary.out`). 중앙값은 0.607초와 0.611초, 2.109초와 2.095초로 같다.

## 자식 메모리

H1 hwp 548건의 크기 하위 10%·중앙값·상위 10%·상위 1% 문서, 가장 큰 파일, 16,384쪽 시험 파일(big_file), 작은 hwp 한 건을 문서·커밋·경로마다 새 프로세스로 읽었다(`run_measure.sh`, `memory.jsonl`, 요약 `memory-summary.out`). 경로는 둘이다. docparse 경로는 `build_document` 뒤 `RUSAGE_CHILDREN`의 `ru_maxrss`(엔진 프로세스의 최대 RSS)를 읽는다. finish 경로는 `engines.run(..., finish=peaks)`로 엔진 프로세스 안에서 `/proc/self/status`의 VmHWM(최대 RSS)과 VmPeak(주소 공간 최댓값)를 읽는다. 측정 코드는 a59d394이고, f8249e4는 자식을 거두는 방식만 바꿨으므로 메모리 값에 닿지 않는다.

| 문서 | 크기 | VmHWM a8b4eb0 → a59d394 | VmPeak a8b4eb0 → a59d394 | docparse 경로 RSS a8b4eb0 → a59d394 |
|---|---|---|---|---|
| `oss/rhwp/re-eng-mixed-dotum-empty-hancom.hwp`(하위 10%) | 9,216 | 66 → 65 | 97 → 214 | 65 → 65 |
| `oss/rhwp/issue6037__시가고가저가종가-종가삭제.hwp`(중앙값) | 34,816 | 67 → 67 | 98 → 214 | 67 → 67 |
| `public/law_18453497.hwp` | 22,016 | 69 → 69 | 101 → 214 | 69 → 69 |
| `oss/rhwp/issue6300__trade_report_forced_break_object.hwp`(상위 10%) | 1,023,488 | 232 → 231 | 365 → 436 | 232 → 233 |
| `oss/rhwp/exam_kor.hwp`(상위 1%) | 10,418,688 | 254 → 253 | 343 → 416 | 253 → 254 |
| `public/kr_156489570_196686770.hwp`(가장 큰 파일) | 16,711,680 | 327 → 325 | 462 → 529 | 328 → 325 |
| `oss/hwplib/sample_hwp__big_file.hwp`(16,384쪽) | 10,602,496 | 3,244 → 3,247 | 3,658 → 3,744 | 3,219 → 3,218 |

단위는 바이트와 MiB다. 실제 메모리(VmHWM, docparse 경로 RSS)는 두 커밋이 3MiB 안에서 같다. VmPeak는 감시 스레드 몫만큼 커서, 큰 문서 넷에서 67~86MiB(상주 몫 약 72MiB), 작은 문서 셋에서 113~117MiB 크다. 스레드를 띄우는 순간 malloc이 arena를 정렬된 자리에 놓으려고 잠깐 더 크게 예약하는 몫으로 추정하며, 코드로 확인하지는 않았다. 그 순간은 상한을 걸기 전이고, 걸 때는 띄운 뒤에 남은 몫(약 72MiB)만 상한에 더한다. 감시 스레드를 끈 사본으로 같은 작은 hwp를 읽으면 VmPeak가 100MiB로 a8b4eb0과 같았다. 이 표에서 VmPeak − VmHWM은 a59d394에서 145~497MiB다(law_18453497.hwp를 뺀 `docs/pilot.md` 표에서는 147~497MiB).

서비스 쪽 최대 RSS는 큰 세 문서만 f8249e4 사본으로 측정했다(`parent_rss.py`, `parent-rss.jsonl`). exam_kor 98MiB, 가장 큰 파일 194MiB, big_file 1,421MiB다. `docs/pilot.md` 2.5절의 권장값 순서는 이 측정에서 나왔다. 컨테이너 메모리는 실제 메모리를 세므로 「동시 처리 수 × 엔진 최대 RSS + 서비스 쪽 RSS」로 잡고, `DOCENGINE_MEMORY_LIMIT_MIB`를 낮출 때의 하한은 「1.5 × 엔진 최대 RSS + 256MiB」로 적었다. 이 표의 모든 문서에서 a59d394의 VmPeak가 이 하한보다 작았고, 가장 작은 여유는 하위 10% 문서의 139.5MiB(353.5 − 214)였다. 이 하한식은 이 일곱 문서에서만 확인한 경험식이다. 문서에 넣은 `engine_rss.py`를 그대로 f8249e4 사본으로 돌리면 exam_kor.hwp에서 「엔진 프로세스 254 MiB」「서비스 쪽 98 MiB」를 낸다.

## 정상 경로 출력

f8249e4는 `git archive f8249e4 src corpus docs/spec tools tests` 사본(`data/bench/src-f8249e4`, 그 안에 worktree의 `data`·`viewer`를 기호 링크로 이음)과 `PYTHONPATH`로 together13과 같은 명령을 돌렸다. 기준은 together14가 같은 기계에서 a8b4eb0 사본으로 측정한 결과(`h1-together14-a8b4eb0`, `office-together14-a8b4eb0`, `pq-together14-a8b4eb0`)다. 측정 명령이 사본의 docengine을 부르는지는 같은 `PYTHONPATH`로 `docengine.engines.worker`와 `docengine.cli`의 위치를 찍어 확인했다(`which-src.out`). 비교에는 together14의 `compare_bench.py`(채점 값은 `seconds`·`render_seconds`·결과 파일 이름, 결과 파일은 `render_seconds`·`engine`을 빼고 비교)와, parse-gold 출력 파일을 `seconds` 필드만 빼고 비교하는 `pq_files_compare.py`를 썼다.

| 묶음 | 명령(대기열 `queue2.sh`, `pq-redo3.sh`) | 결과 | 근거 |
|---|---|---|---|
| H1 548건 | `docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서>`, 11:11~11:33(21분 51초, 시작 1분 부하 3.26) | 통과 536/548(실패 12, 검사불가 0)로 같다. `score_diff 0`, `result_diff 0`, `ink_same True` | `h1-compare.out` |
| 오피스 112건 | `docengine bench --corpus o-office --engine docengine --jobs 3`, 11:33~11:49(16분 54초, 시작 부하 2.13) | 통과 91/112로 같다. 채점 값과 결과 파일이 다른 문서는 `customIndexedColors.xlsx`와 `numfmt.pptx` 둘이고, 두 문서 모두 쪽 글 가운데 인쇄 시각·현재 시각 필드의 숫자만 다르다(00:37:05 → 02:43:35, 00:35:33 → 02:42:22). TH-10·11·12의 묶음 값 차이(TH-10 적중 글자 5,407,964 → 5,407,963, TH-11 1,562,463 → 1,562,464 등)도 나머지 110건의 채점 값이 같으므로 이 두 문서에서만 올 수 있다 | `office-compare.out`, `office-time-diff.out` |
| parse-gold 369건 | `docengine bench --corpus parse-gold --engine docengine --jobs 3`(OCR 모델 폴더를 줌), 11:52~12:04(11분 45초, 시작 부하 4.03) | 형식별·묶음별 값이 같고, 문서 채점 값이 다른 문서 0, 출력 파일(`predictions`·`documents` 각 369개)이 `seconds` 필드를 빼고 모두 같다 | `pq-compare.out`, `pq-files-compare.out` |

두 오피스 문서는 engproc14와 together11~13 기록에도 실행 시각이 글로 들어가는 문서로 적혀 있다. 코드 차이가 아니다.

이 측정은 f8249e4 코드다. 그 뒤 786760f·48b4802·a2ad1b0·dd48bee는 엔진 프로세스가 주 모듈을 다시 읽을지 정하는 방법만 바꿨고, 엔진·출력 코드와 넘기는 pickle 바이트는 그대로다(dd48bee는 받는 쪽 풀기만 바꿈). bench를 부르는 주 모듈(`docengine` 콘솔 스크립트)은 `if __name__ == "__main__":` 보호가 있어 다시 읽든 안 읽든 하는 일이 없으므로, 출력은 같다고 보고 bench를 다시 돌리지 않았다(지휘자 letter-494도 같은 판단). dd48bee의 전체 pytest는 아래 「전체 확인」에 있다.

parse-gold 정답은 f8249e4 사본 폴더에서 `tools/parse_gold build --root data`로 다시 만들었다. 사본에서 돌려 작업 폴더의 `corpus/manifest/parse-gold.csv`를 건드리지 않게 했고, 사본이 다시 쓴 목록 파일은 저장소의 파일과 바이트로 같았다. `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었고, 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 together14의 `gold-together14.sha256`과 경로별로 모두 같다(`gold-daemon14.sha256`). 처음 대기열에서는 `data/hwp-corpus` 링크와 정답 입력 폴더 링크(together7 worktree의 `data/bench/parse-gold/inputs`)가 없어 정답 만들기가 실패했고, 그때의 parse-gold 측정(`pq-f8249e4`)은 정답 없이 끝나 쓰지 않았다. 링크를 더한 뒤의 측정이 위 표의 `pq3-f8249e4`다.

## 전체 확인

together13의 명령으로 돌렸다. (가)와 lint는 작업 폴더 코드가 dd48bee일 때(대기열 `queue7.sh`), (나)와 뷰어 인수 시험은 912423b일 때(대기열 `queue3.sh`) 돌렸다. 912423b 뒤의 코드 변경은 엔진 프로세스가 주 모듈을 다시 읽을지 정하는 방법과 새 시험뿐이고, 지휘자는 (가)만 다시 돌리라고 했다(letter-494·503). 786760f와 a2ad1b0에서 시작한 대기열(`queue4.sh`, `queue6.sh`)은 도중에 worker.py를 고쳐 코드가 섞였으므로 멈추고 쓰지 않았다. 모든 시험에 `TMPDIR=<worktree>/data/tmp`를 주었고 `DOCENGINE_CHROMIUM`은 주지 않았다.

| 확인 | 결과 | 근거 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | dd48bee에서 3,263 통과, 실패 0, 건너뜀 0(33분 14초, 시작 1분 부하 0.59). together14의 3,239건에 새 시험 24건을 더한 수다. 경고 1건은 바꾸지 않은 `test_req_srv_023_streaming.py`의 starlette 경고다. 912423b에서는 3,257, 48b4802에서는 3,260 통과였다(`pytest-a.out`, `pytest-a3.out`) | `pytest-a5.out` |
| (나) 전체 pytest(말뭉치 없음, LibreOffice·계약 JSON·KaTeX 변수 없음) | 2,572 통과, 실패 0, 건너뜀 685(말뭉치 670, LibreOffice 11, 계약 JSON 2, KaTeX 1, LibreOffice 이미지 1)(15분 30초). together14의 2,556 통과·683 건너뜀에서 새 시험 16건이 돌고, 말뭉치 표시가 있는 새 시험 2건이 건너뛰었다. 새 건너뛰기 표시는 없다 | `pytest-b.out` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `viewer-acceptance.out` |
| (다) ruff·format·mypy | dd48bee에서 `ruff check src tests tools` 통과, `ruff format --check` 375개 파일 그대로, `mypy src` 154개 파일 문제 없음 | `lint5.out` |
| 엔진 프로세스 시험, Python 3.13·3.14 | dd48bee에서 37 통과 | 위 「시험」 |


## 안내

`docs/pilot.md`를 고쳤다(912423b).

- 2.5절: 확인 표의 엔진 프로세스 줄을 「서비스가 문서를 읽는 방식과 동시에 처리하는 문서 수」로 바꾸고, 처리 방식별 동작 표(daemon 작업자 안 호출, 보호 없는 스크립트와 표준 입력 스크립트, 주 모듈 함수 넘기기, 서비스 프로세스 죽음)와 Windows 경로를 적었다. 예전 문단의 「큰 문서는 멈춘다」는 engproc14 뒤로 맞지 않았고, 「주 모듈 보호가 반드시 필요하다」는 이 노드 뒤로 맞지 않아 둘 다 뺐다.
- 2.5절: 형식별 상한, 동시 처리 수 × 상한과 실제 RSS의 차이, 위 「자식 메모리」의 표, `DOCENGINE_MEMORY_LIMIT_MIB`와 컨테이너 메모리를 정하는 세 단계와 RSS를 측정하는 스크립트(`engine_rss.py`)를 적었다. 예전 문단의 big_file VmPeak 4,174MiB는 정본 JSON·뷰 패키지까지 만든 값(`limits.py` 주석)이라, `build_document` 경로로 다시 측정한 3,744MiB로 바꿨다.
- 5.2절: 처리 시간 참고값은 그대로 두고, 바꾸기 전·후의 짝 측정이 같았다는 것과 무거운 주 모듈의 재적재 비용이 없어진 것을 더했다. 5.5절 요소·청크 출력 스크립트의 보호 안내를 「리눅스에서는 보호 없이도 돌지만 Windows를 위해 둔다」로 바꿨다.
- 앞머리: 2.5절과 5.2절의 값은 f8249e4에서 다시 확인했다고 적고 이 기록으로 이었다.

같은 동작을 설명하는 `README.md` 「읽는 형식」 절의 엔진 프로세스 문단과 셋째 상한 한계, `docs/compat/README.md`의 대조 안내 한 줄도 바뀐 동작에 맞췄다. 문서에 적은 저장소 경로와 절 이름(`src/docengine/engines/worker.py`, `src/docengine/engines/limits.py`, 두 시험 파일, `docs/mission/daemon14.md` 「자식 메모리」「시작 시간」, README 「읽는 형식」)은 모두 있음을 확인했다. 깊은 상대 경로 없음.

## 범위 밖 영향

- 보호 없는 스크립트와 표준 입력 스크립트가 엔진 모듈만 넘기면 이제 끝까지 돈다(예전에는 시작 실패 `ENGINE_CRASH`). 시작 실패 문구는 「원인은 호출자의 표준 오류에 남는다」와, 주 모듈을 다시 읽는 두 경우(주 모듈의 함수·클래스나 그 객체 넘기기, Windows)를 밝히는 문장으로 바뀌었다. 주 모듈을 읽다 실패한 경우는 자식이 `started`를 보낸 뒤이지만 결과 통로로 같은 문구를 보낸다. 오류 코드는 그대로 `ENGINE_CRASH`라 호출자와 호환 계층의 오류 처리는 바뀌지 않는다.
- 측정 스크립트가 주 모듈 최상위에서 docengine 함수를 덮어써 엔진 프로세스에도 적용되기를 기대했다면, 이제 엔진 프로세스는 주 모듈을 다시 읽지 않으므로 그 덮어쓰기가 엔진 프로세스에 닿지 않는다. 환경 변수로 물려받는 `PYTHONPATH`의 `sitecustomize.py`로 덮어쓰는 방법은 그대로 닿는다.
- 엔진 프로세스 하나의 주소 공간 최댓값이 감시 스레드 몫만큼(상주 72MiB) 커졌다. 그 몫은 상한에 더하므로 변환이 쓸 수 있는 몫은 같고(`test_both_paths_leave_the_same_address_space_to_the_conversion`), 실제 메모리는 같다(위 「자식 메모리」).
- 엔진 프로세스의 `multiprocessing.current_process().name`이 spawn이 붙이던 이름에서 `docengine-engine`으로 바뀐다. 엔진 코드는 이 이름을 읽지 않는다.
- 호환 계층(`src/docparse`)과 엔진 출력은 고치지 않았다. 아래 「정상 경로 출력」이 근거다.

## 확인하지 못한 것

- macOS와 Windows에서는 돌리지 않았다. macOS는 리눅스와 같은 POSIX 코드(`os.pipe`, `pass_fds`, fd로 만든 `Connection`, `multiprocessing.connection.wait`)를 타고, 주소 공간 측정(`/proc`)과 상한은 리눅스에서만 쓰도록 이미 갈라져 있다. Windows는 바꾸지 않은 spawn 경로를 타며, 그 경로는 리눅스에서 경로를 바꿔 돌린 단위 시험 셋으로만 확인했다.
- 컨테이너 메모리 상한에 먼저 닿을 때 어느 프로세스가 끝나고 어떤 예외가 나는지 확인하지 못했다(`docs/pilot.md` 2.5절에도 적음).
- `DOCENGINE_MEMORY_LIMIT_MIB` 하한식(1.5 × 엔진 최대 RSS + 256MiB)은 위 일곱 문서에서만 확인했다. 표 칸이 아주 많은 문서처럼 RSS에 비해 주소 공간이 크게 늘어나는 문서가 있을 수 있다.
- 서비스가 엔진 실행 중에 `fork`로 프로세스를 더 띄우면, 그 프로세스가 부모 쪽 파이프 끝(생명선, 결과 통로)을 물려받는다. 그러면 서비스 프로세스가 죽어도 그 프로세스가 살아 있는 동안 엔진 프로세스가 끝나지 않을 수 있다. 예전 spawn 경로의 통로도 같은 조건이었고 시험하지 않았다.
- 엔진 프로세스가 생명선으로 스스로 끝날 때, 엔진이 띄운 외부 프로그램(LibreOffice를 부르는 docker 클라이언트 등)은 함께 끝내지 않는다. 그 프로그램은 자기 처리 시간 상한(`timeout -k 5`)으로 끝난다. hwp는 외부 프로그램을 쓰지 않는다.
- 쓰는 내부 API는 CPython 3.12~3.14에서 확인했다. `subprocess._args_from_interpreter_flags`와 `multiprocessing.current_process()._inheriting`은 비공개 이름이고, spawn이 쓰는 것과 같은 것을 같은 용도로 쓴다.
