"""형식별 퍼징(REQ-QA-043, TH-62): 표본을 표준 라이브러리로 망가뜨려 엔진에 넣고, 정본이나 정상 오류로 끝나는지 센다.

쓰는 법: fuzz_formats.py --seeds <폴더> --state <상태.json> --crashes <폴더> [--formats docx,pptx] [--seconds 600] [--per-format 100000]
ENGINE_CRASH에 해당하는 처리되지 않은 예외와 시간 초과를 결함으로 센다. 상태 파일에 형식별 누적 입력 수를 잇는다.
엔진 프로세스를 띄우지 않고 같은 프로세스에서 parse를 부른다. 조판 백엔드는 부르지 않는다(DOCENGINE_SOFFICE_COMMAND를 없는 명령으로 둔다).
"""

import argparse
import collections
import hashlib
import io
import json
import os
import random
import re
import signal
import sys
import time
import traceback
import zipfile
from pathlib import Path

os.environ["DOCENGINE_SOFFICE_COMMAND"] = "/nonexistent/fuzz-no-render"

from docengine.engines import DEFAULT_LIMITS, REGISTRY
from docengine.engines.base import EngineContext, EngineOptions
from docengine.engines.detect import detect, require_password
from docengine.engines.limits import LimitGuard
from docengine.errors import ParseError

DEFAULT_FORMATS = ("docx", "pptx", "xlsx", "odt", "odp", "ods", "html", "md", "txt", "csv")
ZIP_FORMATS = frozenset({"docx", "pptx", "xlsx", "odt", "odp", "ods"})
#: 한 입력의 상한. 표본이 작아 이 안에 끝나야 한다. 넘으면 결함으로 센다.
ALARM_SECONDS = 60
GUARD_SECONDS = 30.0
_INTERESTING = (
    b"-1",
    b"0",
    b"999999999",
    b"2147483648",
    b"99999999999999999999",
    b"NaN",
    b"",
    b"\xff\xfe",
    b"../../etc/passwd",
    b"http://127.0.0.1:9/x",
)
_ATTRIBUTE_VALUE = re.compile(rb'="[^"]*"')
_TAG = re.compile(rb"<[A-Za-z][^<>]*>")


class _Timeout(Exception):
    pass


def _alarm(_signal: int, _frame: object) -> None:
    raise _Timeout


def mutate_bytes(data: bytes, rng: random.Random) -> bytes:
    if not data:
        return bytes(rng.randrange(256) for _ in range(rng.randrange(32)))
    buffer = bytearray(data)
    for _ in range(rng.choice((1, 1, 2, 4, 16))):
        kind = rng.randrange(7)
        position = rng.randrange(len(buffer) + 1) if buffer else 0
        if kind == 0 and buffer:
            buffer[min(position, len(buffer) - 1)] ^= 1 << rng.randrange(8)
        elif kind == 1:
            del buffer[position : position + rng.randrange(1, 64)]
        elif kind == 2:
            chunk = bytes(buffer[position : position + rng.randrange(1, 256)])
            buffer[position:position] = chunk * rng.choice((1, 2, 8, 64))
        elif kind == 3:
            buffer[position:position] = rng.choice(_INTERESTING)
        elif kind == 4:
            del buffer[position:]
        elif kind == 5 and b"<" in buffer:
            buffer = bytearray(_mutate_attribute(bytes(buffer), rng))
        elif kind == 6 and b"<" in buffer:
            buffer = bytearray(_mutate_tag(bytes(buffer), rng))
    return bytes(buffer)


def _mutate_attribute(data: bytes, rng: random.Random) -> bytes:
    matches = list(_ATTRIBUTE_VALUE.finditer(data))
    if not matches:
        return data
    match = rng.choice(matches)
    return data[: match.start()] + b'="' + rng.choice(_INTERESTING) + b'"' + data[match.end() :]


def _mutate_tag(data: bytes, rng: random.Random) -> bytes:
    """구조를 흔든다. 태그를 지우거나, 겹쳐 쓰거나, 깊게 되풀이한다."""
    matches = list(_TAG.finditer(data))
    if not matches:
        return data
    match = rng.choice(matches)
    kind = rng.randrange(3)
    if kind == 0:
        return data[: match.start()] + data[match.end() :]
    if kind == 1:
        other = rng.choice(matches)
        return data[: match.start()] + other.group() + data[match.end() :]
    return data[: match.start()] + match.group() * rng.choice((2, 16, 300)) + data[match.start() :]


def mutate_zip(data: bytes, rng: random.Random) -> bytes:
    """대부분 XML 부품을 망가뜨려 다시 묶는다. ZIP 자체를 망가뜨리면 앞 단계에서 끝나 안쪽 코드에 닿지 않기 때문이다."""
    if rng.random() < 0.1:
        return mutate_bytes(data, rng)
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        infos = source.infolist()
        contents = {info.filename: source.read(info) for info in infos}
    names = [name for name in contents if name.endswith((".xml", ".rels"))] or list(contents)
    for _ in range(rng.choice((1, 1, 2))):
        name = rng.choice(names)
        contents[name] = mutate_bytes(contents[name], rng)
    if rng.random() < 0.05 and len(names) > 1:
        del contents[rng.choice(names)]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as target:
        for name, content in contents.items():
            target.writestr(name, content)
    return out.getvalue()


def run_one(data: bytes, filename: str) -> str:
    """결과 분류를 돌려준다. ok, 오류 코드, crash:예외 이름, timeout."""
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(ALARM_SECONDS)
    try:
        detection = detect(data, filename)
        require_password(detection, None)
        engine = REGISTRY.main_engine(detection.format)
        limits = DEFAULT_LIMITS[detection.format]
        guard = LimitGuard(type(limits)(limits.max_expanded_bytes, limits.max_records, limits.max_pages, GUARD_SECONDS))
        engine.parse(data, EngineOptions(), EngineContext(detection, guard, lambda _page: None))
    except ParseError as error:
        return str(error.code.value)
    except _Timeout:
        return "timeout"
    except Exception as error:  # noqa: BLE001  # 처리되지 않은 예외가 찾으려는 결함이다
        return f"crash:{type(error).__name__}"
    finally:
        signal.alarm(0)
    return "ok"


def fuzz_format(
    fmt: str, seeds: list[bytes], count: int, start: int, seconds: float, crashes: Path | None
) -> tuple[int, collections.Counter[str], list[str]]:
    outcomes: collections.Counter[str] = collections.Counter()
    defects: list[str] = []
    deadline = time.monotonic() + seconds
    mutate = mutate_zip if fmt in ZIP_FORMATS else mutate_bytes
    done = 0
    while done < count and time.monotonic() < deadline:
        # 입력 번호로 난수를 정해, 끊겨도 같은 입력을 되풀이하지 않고 결함 입력을 다시 만들 수 있다.
        rng = random.Random(f"{fmt}:{start + done}")
        seed = rng.choice(seeds)
        try:
            data = mutate(seed, rng)
        except (zipfile.BadZipFile, ValueError, OSError, EOFError):
            data = mutate_bytes(seed, rng)
        result = run_one(data, f"fuzz.{fmt}")
        outcomes[result] += 1
        done += 1
        if result.startswith("crash") or result == "timeout":
            name = hashlib.sha256(data).hexdigest()[:16]
            defects.append(f"{fmt}:{start + done - 1}:{result}:{name}")
            if crashes is not None:
                crashes.mkdir(parents=True, exist_ok=True)
                (crashes / f"{name}.{fmt}").write_bytes(data)
    return done, outcomes, defects


def _seeds(folder: Path, fmt: str) -> list[bytes]:
    """작은 표본을 이름 차례로 40건까지 쓴다. 폴더 연결도 따라간다."""
    paths = sorted(
        Path(root) / name
        for root, _dirs, names in os.walk(folder, followlinks=True)
        for name in names
        if name.endswith(f".{fmt}")
    )
    return [path.read_bytes() for path in paths if path.stat().st_size < 200_000][:40]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--crashes", type=Path)
    parser.add_argument("--formats", default=",".join(DEFAULT_FORMATS))
    parser.add_argument("--seconds", type=float, default=600.0, help="형식마다 쓸 시간")
    parser.add_argument("--per-format", type=int, default=100_000)
    args = parser.parse_args()
    state = json.loads(args.state.read_text("utf-8")) if args.state.exists() else {}
    for fmt in args.formats.split(","):
        seeds = _seeds(args.seeds, fmt)
        if not seeds:
            print(f"{fmt}: 검사불가, 표본 없음")
            continue
        entry = state.setdefault(fmt, {"inputs": 0, "outcomes": {}, "defects": []})
        remaining = max(args.per_format - entry["inputs"], 0)
        done, outcomes, defects = fuzz_format(fmt, seeds, remaining, entry["inputs"], args.seconds, args.crashes)
        entry["inputs"] += done
        merged = collections.Counter(entry["outcomes"])
        merged.update(outcomes)
        entry["outcomes"] = dict(merged)
        entry["defects"] += defects
        args.state.parent.mkdir(parents=True, exist_ok=True)
        args.state.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
        print(
            f"{fmt}: 표본 {len(seeds)}건, 이번 {done}건, 누적 {entry['inputs']}건, 결함 {len(entry['defects'])}건, 결과 {dict(merged)}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(2)
