"""ServerConfig 값을 지정해 변환 서버를 uvicorn으로 띄우는 보조 스크립트."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18160)
    parser.add_argument("--max-active", type=int, default=2)
    parser.add_argument("--max-waiting", type=int, default=8)
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    parser.add_argument("--log-level", default="warning")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    import uvicorn

    from docengine.server import ServerConfig, create_app

    args = _parser().parse_args(argv)
    config = ServerConfig(
        max_active=args.max_active,
        max_waiting=args.max_waiting,
        timeout_seconds=args.timeout_seconds,
    )
    uvicorn.run(create_app(config), host=args.host, port=args.port, log_level=args.log_level)
    return 0


if __name__ == "__main__":
    sys.exit(main())
