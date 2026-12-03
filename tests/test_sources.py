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
    pinned = set(SPEC["cites"]) | set(SPEC.get("qualia", {}).get("cites", {}))
    assert used <= pinned, used - pinned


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


@pytest.mark.skipif(not (ROOT / "source" / "qualia-docs").exists() and not os.environ.get("QUALIA_SOURCE"),
                    reason="source/qualia-docs not present; see docs/distil-qualia.md to fetch it")
def test_qualia_cites_match_pinned_source():
    root = Path(os.environ.get("QUALIA_SOURCE", ROOT / "source" / "qualia-docs"))
    qualia = SPEC["qualia"]
    for rel, meta in qualia["files"].items():
        raw = (root / rel).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"], rel
    bad = {}
    for k, c in qualia["cites"].items():
        lines = (root / c["file"]).read_text(encoding="utf-8").split("\n")
        if c["phrase"] not in lines[c["line"] - 1]:
            bad[k] = c
    assert bad == {}
