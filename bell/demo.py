"""An offline Bell Labs turn loop over examples/transistor.json with a scripted mind."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .api import Server
from .check import LocalChecker
from .controllers import Fleet
from .mind import ScriptedMind

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "transistor.json"


def _print(metric: float, cost: float) -> list[str]:
    return [sys.executable, "-c", f"import json; print(json.dumps({{'metric': {metric}, 'cost': {cost}}}))"]


def script(member: dict, ctx: dict) -> dict:
    me, t = ctx["me"], ctx["turn"]
    out: dict = {"memos": [], "answers": [{"encounter": a["encounter"], "body": f"{me['name']} answers: start from the surface states."}
                                         for a in ctx["asked"]]}
    if me["role"] == "assistant":
        out["memos"].append({"kind": "lore", "title": f"Bench note t{t}", "body": "Etch germanium before contacts; humidity drifts readings."})
    elif me["role"] == "instigator":
        out["memos"].append({"kind": "idea", "title": f"Connection t{t}", "body": "Surface states and point contacts are the same problem."})
        if t == 0:
            out["ask"] = {"expert": "shockley", "question": "Why does the field effect fail on germanium?"}
    elif me["name"] == "brattain" and t == 1 and ctx["needs"]:
        out["memos"].append({"kind": "discovery", "title": "Point-contact amplification",
                             "body": "Two gold contacts on germanium amplify.", "needs": [ctx["needs"][0]["name"]]})
        out["invention"] = {"title": "Point-contact transistor", "memo": 0, "needs": [ctx["needs"][0]["name"]],
                            "check": {"baseline": _print(1.0, 2.0), "candidate": _print(18.0, 1.0)},
                            "opens": [{"statement": "Manufacture transistors reliably at volume.", "user": "Western Electric"},
                                      {"statement": "A transistor that is not mechanically fragile."}]}
    else:
        out["memos"].append({"kind": "idea", "title": f"{me['name']} t{t}", "body": "Notes on surface states."})
    return out


def main(turns: int = 4) -> list[dict]:
    api = Server()
    for obj in json.loads(EXAMPLE.read_text()):
        api.create(obj)
    fleet = Fleet(api, ScriptedMind(script), LocalChecker())
    return [fleet.turn("transistor") for _ in range(turns)]


if __name__ == "__main__":
    for r in main(int(sys.argv[1]) if len(sys.argv) > 1 else 4):
        print(json.dumps({k: r[k] for k in ("turn", "encounters", "refusals", "tally")}))
