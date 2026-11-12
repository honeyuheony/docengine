import json
from pathlib import Path
from typing import Any

import pytest

from docengine.model import Canonical, from_json

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="session")
def sample_text() -> str:
    return (Path(__file__).parent / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")


@pytest.fixture
def sample(sample_text: str) -> Canonical:
    return from_json(sample_text)
