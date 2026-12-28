import json
from pathlib import Path

import pytest


@pytest.fixture
def samples():
    data = Path(__file__).resolve().parents[2] / "protocol" / "snapshots.jsonl"
    return [json.loads(line) for line in data.read_bytes().splitlines()]
