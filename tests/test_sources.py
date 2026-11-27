import hashlib
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SPEC = json.loads((ROOT / "bell.json").read_text(encoding="utf-8"))
DOCS = sorted((ROOT / "docs").glob("*.md")) + [ROOT / "README.md"]


def test_every_cite_in_docs_is_pinned():
    used = {c for d in DOCS for c in re.findall(r"\[cite:([a-z.]+)\]", d.read_text(encoding="utf-8"))}
    assert used, "docs cite nothing"
    assert used <= set(SPEC["cites"]), used - set(SPEC["cites"])


def test_every_refusal_is_documented():
    text = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    assert [r for r in SPEC["refusals"] if f"`{r}`" not in text] == []


@pytest.mark.skipif(not (ROOT / "source" / "idea.md").exists() and not os.environ.get("BELL_SOURCE"),
                    reason="source/idea.md not present; see docs/distil-bell-labs.md to fetch it")
def test_cites_match_pinned_source():
    path = Path(os.environ.get("BELL_SOURCE", ROOT / "source" / "idea.md"))
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SPEC["source"]["plaintext"]["sha256"]
    lines = raw.decode("utf-8").split("\n")
    bad = {k: c for k, c in SPEC["cites"].items() if c["phrase"] not in lines[c["line"] - 1]}
    assert bad == {}
