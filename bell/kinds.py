"""Kinds of the bell.wetware/v1 API and their admission rules.

Each kind is a Bell Labs institution reduced to a resource. A validator
returns a list of (reason, message); an empty list admits the object.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

SPEC = json.loads((Path(__file__).resolve().parent.parent / "bell.json").read_text(encoding="utf-8"))
API_VERSION = SPEC["apiVersion"]
DEFAULTS = SPEC["defaults"]
NAME = re.compile(r"^[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?$")

DEPARTMENTS = ("research", "systems", "development")
NEED_SOURCES = ("economic", "operational", "cultural", "defense", "derived")
ROLES = ("staff", "assistant", "instigator", "genius", "systems", "developer")
MODES = ("theory", "experiment", "practice")
MEMO_KINDS = ("idea", "discovery", "lore", "review", "answer", "question")
DIRECTIONS = ("max", "min")
LICENCES = ("royalty-free", "closed")
CURIOSITY = ("low", "medium", "high")
INDEPENDENCE = ("low", "medium", "high", "infinity")
CLAIM_KINDS = ("captured", "synthesized")
CLAIM_SOURCES = ("Memo", "Claim", "Task", "Invention")
RULE_SCOPES = ("always", "manual")
TASK_TERMINAL = ("Completed", "Failed", "Cancelled")

Errors = list[tuple[str, str]]


def _str(spec: dict, key: str, errs: Errors, choices: tuple | None = None, required: bool = True) -> None:
    v = spec.get(key)
    if v is None:
        if required:
            errs.append(("invalid", f"spec.{key} is required"))
        return
    if not isinstance(v, str) or not v:
        errs.append(("invalid", f"spec.{key} must be a non-empty string"))
    elif choices and v not in choices:
        errs.append(("invalid", f"spec.{key} must be one of {list(choices)}"))


def _num(spec: dict, key: str, errs: Errors, lo: float | None = None, hi: float | None = None, required: bool = True) -> None:
    v = spec.get(key)
    if v is None:
        if required:
            errs.append(("invalid", f"spec.{key} is required"))
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errs.append(("invalid", f"spec.{key} must be a number"))
    elif (lo is not None and v < lo) or (hi is not None and v > hi):
        errs.append(("invalid", f"spec.{key} must be in [{lo}, {hi}]"))


def _names(spec: dict, key: str, errs: Errors, required: bool = False) -> None:
    v = spec.get(key, [] if not required else None)
    if v is None or not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        errs.append(("invalid", f"spec.{key} must be a list of names"))
    elif required and not v:
        errs.append(("invalid", f"spec.{key} must not be empty"))


def mission(s: dict) -> Errors:
    e: Errors = []
    _str(s, "statement", e)
    _str(s, "steward", e)
    m = s.get("metric")
    if not isinstance(m, dict):
        e.append(("invalid", "spec.metric must be {name, direction}"))
    else:
        _str(m, "name", e)
        _str(m, "direction", e, DIRECTIONS)
    _num(s, "deltaMin", e, lo=0)
    _num(s, "horizonYears", e, lo=5, hi=20, required=False)
    _str(s, "licence", e, LICENCES, required=False)
    return e


def need(s: dict) -> Errors:
    e: Errors = []
    _str(s, "statement", e)
    _str(s, "source", e, NEED_SOURCES)
    if s.get("source") == "derived":
        _str(s, "from", e)
    _str(s, "user", e, required=False)
    return e


def case(s: dict) -> Errors:
    e: Errors = []
    _str(s, "title", e)
    _str(s, "department", e, DEPARTMENTS)
    b = s.get("budget")
    if not isinstance(b, dict):
        e.append(("invalid", "spec.budget must be {turns, sandboxSeconds}"))
    else:
        _num(b, "turns", e, lo=1)
        _num(b, "sandboxSeconds", e, lo=0)
    _num(s, "horizonTurns", e, lo=1, required=False)
    return e


def group(s: dict) -> Errors:
    e: Errors = []
    _str(s, "case", e)
    ms = s.get("members")
    if not isinstance(ms, list) or not ms:
        return e + [("invalid", "spec.members must be a non-empty list")]
    for m in ms:
        if not isinstance(m, dict):
            e.append(("invalid", "each member must be an object"))
            continue
        _str(m, "name", e)
        if isinstance(m.get("name"), str) and m["name"] and not NAME.match(m["name"]):
            e.append(("invalid", f"member name {m['name']!r} must be a lowercase RFC 1123 name"))
        e += member({**m, "group": s.get("case", "_")})
    if e:
        return e
    disciplines = {m["discipline"] for m in ms}
    modes = {m["mode"] for m in ms}
    if len(disciplines) < 2 or not {"theory", "experiment"} <= modes:
        e.append(("monodisciplinary", "a group needs two or more disciplines and both theory and experiment"))
    return e


def member(s: dict) -> Errors:
    e: Errors = []
    _str(s, "group", e)
    _str(s, "role", e, ROLES)
    _str(s, "discipline", e)
    _str(s, "mode", e, MODES)
    _str(s, "mind", e, required=False)
    _str(s, "curiosity", e, CURIOSITY, required=False)
    _str(s, "independence", e, INDEPENDENCE, required=False)
    _str(s, "parent", e, required=False)
    f = DEFAULTS["freedom"]
    _num(s, "freedom", e, lo=0, hi=1, required=False)
    v = s.get("freedom")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and not e:
        hi = f["genius"] if s.get("role") == "genius" else f["max"]
        if v < f["min"] or v > hi:
            e.append(("too_free", f"freedom for role {s.get('role')} must be in [{f['min']}, {hi}]"))
    return e


def memo(s: dict) -> Errors:
    e: Errors = []
    _str(s, "author", e)
    _str(s, "case", e)
    _str(s, "kind", e, MEMO_KINDS)
    _str(s, "title", e)
    _str(s, "body", e)
    _names(s, "cites", e)
    _names(s, "needs", e)
    return e


def corridor(s: dict) -> Errors:
    e: Errors = []
    _num(s, "encountersPerTurn", e, lo=0, required=False)
    _str(s, "seed", e, required=False)
    return e


def encounter(s: dict) -> Errors:
    e: Errors = []
    _str(s, "a", e)
    _str(s, "b", e)
    _str(s, "reason", e, ("chance", "ask"))
    if s.get("reason") == "ask":
        _str(s, "question", e)
    if s.get("a") and s.get("a") == s.get("b"):
        e.append(("invalid", "an encounter needs two members"))
    return e


def _command(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) for x in v)


def invention(s: dict) -> Errors:
    e: Errors = []
    _str(s, "case", e)
    _str(s, "author", e)
    _str(s, "title", e)
    _str(s, "memo", e)
    _names(s, "needs", e, required=True)
    c = s.get("check")
    if c is not None:
        if not isinstance(c, dict) or not _command(c.get("candidate")) or not _command(c.get("baseline")):
            e.append(("invalid", "spec.check must be {candidate: [argv], baseline: [argv], replicates?, image?}"))
        else:
            _num(c, "replicates", e, lo=2, required=False)
    opens = s.get("opens", [])
    if not isinstance(opens, list) or not all(isinstance(o, dict) for o in opens):
        e.append(("invalid", "spec.opens must be a list of {statement, source}"))
    else:
        for o in opens:
            e += need({**o, "source": o.get("source", "derived"), "from": "_"})
    return e


def course(s: dict) -> Errors:
    e: Errors = []
    _num(s, "period", e, lo=1, required=False)
    _num(s, "lessons", e, lo=1, required=False)
    return e


def task(s: dict) -> Errors:
    e: Errors = []
    _str(s, "case", e)
    _str(s, "title", e)
    _str(s, "objective", e)
    _str(s, "assignee", e, required=False)
    _names(s, "dependsOn", e)
    _names(s, "requires", e)
    _names(s, "needs", e)
    r = s.get("run")
    if r is not None:
        if not isinstance(r, dict) or not _command(r.get("argv")):
            e.append(("invalid", "spec.run must be {argv: [str], image?}"))
        elif r.get("image") is not None and (not isinstance(r["image"], str) or not r["image"]):
            e.append(("invalid", "spec.run.image must be a non-empty string"))
    return e


def claim(s: dict) -> Errors:
    e: Errors = []
    _str(s, "case", e)
    _str(s, "author", e)
    _str(s, "kind", e, CLAIM_KINDS)
    _str(s, "content", e)
    _str(s, "task", e, required=False)
    _str(s, "var", e, required=False)
    hl = s.get("highLevel")
    if hl is not None and not isinstance(hl, bool):
        e.append(("invalid", "spec.highLevel must be a boolean"))
    sources = s.get("sources")
    if not isinstance(sources, list) or not sources:
        e.append(("ungrounded_claim", "a Claim must cite at least one source"))
    else:
        for src in sources:
            if not isinstance(src, dict) or src.get("kind") not in CLAIM_SOURCES or not isinstance(src.get("name"), str) or not src["name"]:
                e.append(("invalid", f"each source must be {{kind: {list(CLAIM_SOURCES)}, name: str}}"))
    return e


def rule(s: dict) -> Errors:
    e: Errors = []
    _str(s, "scope", e, RULE_SCOPES)
    _str(s, "body", e)
    if isinstance(s.get("body"), str) and len(s["body"]) > DEFAULTS["ruleMaxChars"]:
        e.append(("invalid", f"spec.body exceeds {DEFAULTS['ruleMaxChars']} characters"))
    _str(s, "description", e, required=False)
    return e


def skill(s: dict) -> Errors:
    e: Errors = []
    _str(s, "description", e)
    _str(s, "steps", e)
    ai = s.get("autoInvoke")
    if ai is not None and not isinstance(ai, bool):
        e.append(("invalid", "spec.autoInvoke must be a boolean"))
    return e


KINDS: dict[str, dict[str, Any]] = {
    "Mission": {"plural": "missions", "namespaced": False, "validate": mission},
    "Need": {"plural": "needs", "namespaced": True, "validate": need},
    "Case": {"plural": "cases", "namespaced": True, "validate": case},
    "Group": {"plural": "groups", "namespaced": True, "validate": group},
    "Member": {"plural": "members", "namespaced": True, "validate": member},
    "Memo": {"plural": "memos", "namespaced": True, "validate": memo, "immutable": True},
    "Corridor": {"plural": "corridors", "namespaced": True, "validate": corridor},
    "Encounter": {"plural": "encounters", "namespaced": True, "validate": encounter},
    "Invention": {"plural": "inventions", "namespaced": True, "validate": invention},
    "Course": {"plural": "courses", "namespaced": True, "validate": course},
    "Task": {"plural": "tasks", "namespaced": True, "validate": task},
    "Claim": {"plural": "claims", "namespaced": True, "validate": claim, "immutable": True},
    "Rule": {"plural": "rules", "namespaced": True, "validate": rule},
    "Skill": {"plural": "skills", "namespaced": True, "validate": skill},
}
PLURALS: dict[str, str] = {v["plural"]: k for k, v in KINDS.items()}
Validator = Callable[[dict], Errors]
