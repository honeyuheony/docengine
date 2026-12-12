#!/usr/bin/env python3
"""컨테이너 HEALTHCHECK: /v1/ready가 HTTP 200을 돌려주는지 확인한다."""

from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request


def check_ready(host: str = "127.0.0.1", port: str | None = None, timeout: float = 4.0) -> int:
    target_port = port if port is not None else os.environ.get("DOCENGINE_PORT", "8000")
    url = f"http://{host}:{target_port}/v1/ready"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 0 if response.status == 200 else 1
    except (urllib.error.URLError, OSError, ValueError):
        return 1


if __name__ == "__main__":
    sys.exit(check_ready())
