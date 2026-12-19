import json
from pathlib import Path

import pytest

from driftown import approved as approved_mod
from driftown import audit, drift_reader

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def items():
    plan = json.loads((FIX / "plan_drift.json").read_text(encoding="utf-8"))
    return {i.name: i for i in drift_reader.read_drift(plan)}


@pytest.fixture(scope="session")
def events():
    return audit.load_file(str(FIX / "audit.jsonl"))


@pytest.fixture(scope="session")
def approved():
    return approved_mod.load()


@pytest.fixture(scope="session")
def objects():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (FIX / "objects").glob("*.json")}
