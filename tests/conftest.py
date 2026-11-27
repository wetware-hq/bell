import json
from pathlib import Path

import pytest

from bell.api import Server

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def manifests():
    return json.loads((ROOT / "examples" / "transistor.json").read_text())


@pytest.fixture
def lab(manifests):
    api = Server()
    for obj in manifests:
        api.create(obj)
    return api
