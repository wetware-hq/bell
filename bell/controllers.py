"""Controllers: one turn of Bell Labs, reconciled per Mission (namespace).

Order of a turn: staff -> fund -> corridor -> think -> systems -> develop
-> release -> college -> tally. Every controller is idempotent.
"""

from __future__ import annotations

import hashlib
from math import isclose
import random
from statistics import mean
from typing import Any, Protocol

from .api import ApiError
from .kinds import API_VERSION, DEFAULTS, NAME


class Mind(Protocol):
    def think(self, member: dict, context: dict) -> dict: ...


class Checker(Protocol):
    def run(self, argv: list[str], image: str | None = None) -> dict: ...


def _obj(kind: str, ns: str, name: str, spec: dict, labels: dict | None = None) -> dict:
    md: dict[str, Any] = {"name": name, "namespace": ns}
    if labels:
        md["labels"] = labels
    return {"apiVersion": API_VERSION, "kind": kind, "metadata": md, "spec": spec}


def _name(o: dict) -> str:
    return o["metadata"]["name"]


def _phase(o: dict, default: str) -> str:
    return o.get("status", {}).get("phase", default)


class Fleet:
    def __init__(self, api: Any, mind: Mind, checker: Checker):
        self.api, self.mind, self.checker = api, mind, checker

    # helpers --------------------------------------------------------------
    def _case_of(self, ns: str, member: dict) -> dict | None:
        g = self.api.find("Group", member["spec"]["group"], ns)
        return self.api.find("Case", g["spec"]["case"], ns) if g else None

    def _bill(self, ns: str, case: dict, turns: int = 0, seconds: float = 0) -> None:
        spent = dict(case.get("status", {}).get("spent", {"turns": 0, "sandboxSeconds": 0}))
        spent["turns"] = spent.get("turns", 0) + turns
        spent["sandboxSeconds"] = round(spent.get("sandboxSeconds", 0) + seconds, 3)
        case.setdefault("status", {})["spent"] = spent
        self.api.patch_status("Case", _name(case), ns, {"spent": spent})

    def _remaining(self, case: dict) -> tuple[float, float]:
        b, s = case["spec"]["budget"], case.get("status", {}).get("spent", {})
        return b["turns"] - s.get("turns", 0), b["sandboxSeconds"] - s.get("sandboxSeconds", 0)

    # 1. staff: groups declare members; members exist with standing --------
    def staff(self, ns: str) -> None:
        declared = set()
        for g in self.api.list("Group", ns):
            for m in g["spec"]["members"]:
                declared.add(m["name"])
                spec = {k: v for k, v in m.items() if k != "name"} | {"group": _name(g)}
                cur = self.api.find("Member", m["name"], ns)
                if cur is None or cur["spec"] != spec:
                    self.api.apply(_obj("Member", ns, m["name"], spec, {"group": _name(g)}))
                cur = self.api.get("Member", m["name"], ns)
                case = self.api.find("Case", g["spec"]["case"], ns)
                want = "Active" if case and _phase(case, "Open") == "Open" else "Unassigned"
                if _phase(cur, "") != want:
                    st = cur.get("status", {})
                    self.api.patch_status("Member", m["name"], ns, {"phase": want, "standing": st.get("standing", 0)})
        for me in self.api.list("Member", ns):
            if _name(me) not in declared and _phase(me, "") != "Unassigned":
                self.api.patch_status("Member", _name(me), ns, {"phase": "Unassigned"})

    # 2. fund: stable money, finite cases, termination without damnation ---
    def fund(self, ns: str, turn: int) -> None:
        for c in self.api.list("Case", ns):
            st = c.get("status", {})
            if _phase(c, "") == "Closed":
                continue
            if not st.get("phase"):
                self.api.patch_status("Case", _name(c), ns, {"phase": "Open", "openedTurn": turn,
                                                              "spent": {"turns": 0, "sandboxSeconds": 0}})
                continue
            turns_left, seconds_left = self._remaining(c)
            horizon = c["spec"].get("horizonTurns")
            reason = None
            if turns_left <= 0 or seconds_left < 0:
                reason = "budget"
            elif horizon and turn - st.get("openedTurn", turn) >= horizon:
                reason = "horizon"
            if reason:
                self.api.patch_status("Case", _name(c), ns, {"phase": "Closed", "closedReason": reason, "closedTurn": turn})
        self.staff(ns)

    # 3. corridor: chance encounters across groups --------------------------
    def corridor(self, ns: str, turn: int) -> list[dict]:
        cs = self.api.list("Corridor", ns)
        if not cs:
            return []
        c = cs[0]["spec"]
        members = [m for m in self.api.list("Member", ns) if _phase(m, "") == "Active"]
        pairs = [(a, b) for i, a in enumerate(members) for b in members[i + 1:]
                 if a["spec"]["group"] != b["spec"]["group"]]
        seed = hashlib.sha256(f"{c.get('seed', ns)}/{turn}".encode()).hexdigest()
        random.Random(seed).shuffle(pairs)
        out = []
        for i, (a, b) in enumerate(pairs[: int(c.get("encountersPerTurn", DEFAULTS["encountersPerTurn"]))]):
            name = f"t{turn}-chance-{i}"
            if self.api.find("Encounter", name, ns) is None:
                out.append(self.api.create(_obj("Encounter", ns, name, {"a": _name(a), "b": _name(b), "reason": "chance", "turn": turn})))
        return out

    # 4. think: every active member takes one billed turn -------------------
    def context(self, ns: str, me: dict, turn: int) -> dict:
        mission = self.api.get("Mission", ns)
        case = self._case_of(ns, me)
        memos = self.api.list("Memo", ns)
        n = DEFAULTS["memosInContext"]
        met = {e["spec"]["b"] if e["spec"]["a"] == _name(me) else e["spec"]["a"]
               for e in self.api.list("Encounter", ns)
               if e["spec"].get("turn") == turn and _name(me) in (e["spec"]["a"], e["spec"]["b"])}
        lessons = [x for c in self.api.list("Course", ns) for x in c.get("status", {}).get("lessons", [])]
        def brief(m: dict) -> dict:
            return {"name": _name(m)} | {k: m["spec"].get(k, []) for k in ("author", "kind", "title", "body", "cites")}
        return {
            "turn": turn,
            "mission": mission["spec"],
            "me": {"name": _name(me)} | me["spec"] | {"standing": me.get("status", {}).get("standing", 0)},
            "case": {"name": _name(case)} | case["spec"] | {"spent": case.get("status", {}).get("spent")} if case else None,
            "needs": [{"name": _name(x)} | x["spec"] for x in self.api.list("Need", ns) if _phase(x, "Open") == "Open"],
            "memos": [brief(m) for m in memos if case and m["spec"]["case"] == _name(case)][-n:],
            "encountered": [brief(m) for m in memos if m["spec"]["author"] in met][-n:],
            "lessons": [brief(m) for m in memos if _name(m) in lessons],
            "experts": [{"name": _name(x)} | {k: x["spec"][k] for k in ("role", "discipline", "mode")}
                        for x in self.api.list("Member", ns) if _name(x) != _name(me) and _phase(x, "") == "Active"],
            "asked": [{"encounter": _name(e), "from": e["spec"]["a"], "question": e["spec"]["question"]}
                      for e in self.api.list("Encounter", ns)
                      if e["spec"]["reason"] == "ask" and e["spec"]["b"] == _name(me) and not e.get("status", {}).get("answer")],
            "inventions": [{"name": _name(i), "title": i["spec"]["title"], "author": i["spec"]["author"]} | i.get("status", {})
                           for i in self.api.list("Invention", ns)][-n:],
            "lastRefusal": me.get("status", {}).get("lastRefusal"),
        }

    def act(self, ns: str, me: dict, action: dict, turn: int, case: dict) -> list[str]:
        made: list[str] = []
        mine = _name(me)
        names: list[str] = []
        for i, m in enumerate(action.get("memos", []) or []):
            name = f"{mine}-t{turn}-{i}"
            spec = {"author": mine, "case": _name(case), "kind": m.get("kind", "idea"), "title": m.get("title", ""),
                    "body": m.get("body", ""), "cites": m.get("cites", []), "needs": m.get("needs", [])}
            self.api.create(_obj("Memo", ns, name, spec))
            names.append(name)
            made.append(f"Memo/{name}")
        asked = {a["encounter"]: a for a in self.context_asks(ns, mine)}
        for i, a in enumerate(action.get("answers", []) or []):
            e = asked.pop(a.get("encounter"), None)
            if e is None:
                continue
            enc = self.api.get("Encounter", a["encounter"], ns)
            asker = self.api.get("Member", enc["spec"]["a"], ns)
            acase = self._case_of(ns, asker) or case
            if _phase(acase, "Open") != "Open":
                acase = case
            name = f"{mine}-t{turn}-answer-{i}"
            self.api.create(_obj("Memo", ns, name, {"author": mine, "case": _name(acase), "kind": "answer",
                                                    "title": f"Re: {enc['spec']['question'][:80]}", "body": a.get("body", ""),
                                                    "cites": a.get("cites", []), "needs": []}))
            self.api.patch_status("Encounter", a["encounter"], ns, {"answer": name, "answeredTurn": turn})
            made.append(f"Memo/{name}")
        ask, absent = action.get("ask"), None
        expert = ask.get("expert") if ask else None
        if ask and not (isinstance(expert, str) and NAME.match(expert)
                        and _phase(self.api.find("Member", expert, ns) or {}, "") == "Active"):
            absent, ask = ask.get("expert", ""), None
        if ask:
            name = f"t{turn}-ask-{mine}"
            self.api.create(_obj("Encounter", ns, name, {"a": mine, "b": ask.get("expert", ""), "reason": "ask",
                                                         "question": ask.get("question", ""), "turn": turn}))
            made.append(f"Encounter/{name}")
        inv = action.get("invention")
        if inv:
            memo = inv.get("memo", 0)
            if isinstance(memo, int):
                memo = names[memo] if 0 <= memo < len(names) else ""
            name = f"{mine}-t{turn}"
            spec = {"case": _name(case), "author": mine, "title": inv.get("title", ""), "memo": memo,
                    "needs": inv.get("needs", []), "opens": inv.get("opens", [])}
            if inv.get("check") is not None:
                spec["check"] = inv["check"]
            self.api.create(_obj("Invention", ns, name, spec))
            made.append(f"Invention/{name}")
        if asked:
            raise ApiError("turned_away", f"{mine} left questions unanswered: {sorted(asked)}")
        if absent is not None:
            raise ApiError("invalid", f"expert {absent!r} is not an active member")
        return made

    def context_asks(self, ns: str, mine: str) -> list[dict]:
        return [{"encounter": _name(e)} for e in self.api.list("Encounter", ns)
                if e["spec"]["reason"] == "ask" and e["spec"]["b"] == mine and not e.get("status", {}).get("answer")]

    def think(self, ns: str, turn: int, report: dict) -> None:
        for me in self.api.list("Member", ns):
            if _phase(me, "") != "Active" or me.get("status", {}).get("lastTurn") == turn:
                continue
            case = self._case_of(ns, me)
            if case is None or _phase(case, "Open") != "Open" or self._remaining(case)[0] <= 0:
                continue
            action = self.mind.think(me, self.context(ns, me, turn)) or {}
            refusal = None
            try:
                report["made"] += self.act(ns, me, action, turn, case)
            except ApiError as e:
                refusal = {"reason": e.reason, "message": e.message, "turn": turn}
                report["refusals"].append({"member": _name(me)} | refusal)
            self._bill(ns, case, turns=1)
            self.api.patch_status("Member", _name(me), ns, {"lastRefusal": refusal, "lastTurn": turn})

    # 5. systems: possible, plausible, necessary, economical ---------------------------
    def systems(self, ns: str) -> None:
        for inv in self.api.list("Invention", ns):
            if _phase(inv, "Proposed") != "Proposed":
                continue
            s = inv["spec"]
            case = self.api.find("Case", s["case"], ns)
            needs = [self.api.find("Need", n, ns) for n in s["needs"]]
            check = s.get("check")
            gate = {
                "possible": check is not None,
                "plausible": check is not None and check["candidate"] != check["baseline"],
                "necessary": any(n is not None and _phase(n, "Open") == "Open" for n in needs),
                "economical": case is not None and _phase(case, "Open") == "Open" and self._remaining(case)[1] > 0,
            }
            failed = [k for k, v in gate.items() if not v]
            reason = {"possible": "implausible", "plausible": "implausible", "necessary": "unneeded", "economical": "uneconomical"}
            st = {"phase": "Rejected", "reason": reason[failed[0]]} if failed else {"phase": "Accepted"}
            self.api.patch_status("Invention", _name(inv), ns, st | {"gate": gate})

    # 6. develop: replicated, adversarial-to-baseline checks ----------------
    def develop(self, ns: str) -> None:
        mission = self.api.get("Mission", ns)["spec"]
        sign = 1 if mission["metric"]["direction"] == "max" else -1
        for inv in self.api.list("Invention", ns):
            if _phase(inv, "") != "Accepted":
                continue
            c = inv["spec"]["check"]
            case = self.api.get("Case", inv["spec"]["case"], ns)
            reps = int(c.get("replicates", DEFAULTS["replicates"]))
            runs: dict[str, list[dict]] = {"baseline": [], "candidate": []}
            try:
                for _ in range(reps):
                    for arm in ("baseline", "candidate"):
                        if self._remaining(case)[1] <= 0:
                            raise RuntimeError("uneconomical: case sandbox budget exhausted")
                        r = self.checker.run(c[arm], c.get("image"))
                        runs[arm].append(r)
                        self._bill(ns, case, seconds=r.get("seconds", 0))
            except Exception as e:  # noqa: BLE001 - any failure is evidence
                self.api.patch_status("Invention", _name(inv), ns, {"phase": "Inconclusive", "reason": str(e)[:500], "runs": runs})
                continue
            b = [sign * r["metric"] for r in runs["baseline"]]
            x = [sign * r["metric"] for r in runs["candidate"]]
            gap = min(x) - max(b)
            better = gap > 0 and (gap >= mission["deltaMin"] or isclose(gap, mission["deltaMin"]))
            bc, xc = [r.get("cost") for r in runs["baseline"]], [r.get("cost") for r in runs["candidate"]]
            cheaper = None not in bc + xc and max(xc) < min(bc) and mean(x) >= mean(b)
            verdict = "both" if better and cheaper else "better" if better else "cheaper" if cheaper else None
            self.api.patch_status("Invention", _name(inv), ns, {
                "phase": "Developed" if verdict else "Refuted", "verdict": verdict,
                "reason": None if verdict else "neither better nor cheaper",
                "evidence": {"baseline": mean(b) * sign, "candidate": mean(x) * sign, "replicates": reps},
                "runs": runs})

    # 7. release: an invention becomes an innovation and demands new needs --
    def release(self, ns: str, turn: int) -> None:
        licence = self.api.get("Mission", ns)["spec"].get("licence", "royalty-free")
        for inv in self.api.list("Invention", ns):
            if _phase(inv, "") != "Developed":
                continue
            s = inv["spec"]
            if not s.get("opens"):
                self.api.patch_status("Invention", _name(inv), ns, {"reason": "closed_loop"})
                continue
            opened = []
            for i, o in enumerate(s["opens"]):
                name = f"{_name(inv)}-n{i}"
                if self.api.find("Need", name, ns) is None:
                    self.api.create(_obj("Need", ns, name, {"statement": o["statement"], "source": "derived",
                                                            "from": _name(inv)} | ({"user": o["user"]} if o.get("user") else {})))
                opened.append(name)
            for n in s["needs"]:
                if self.api.find("Need", n, ns):
                    self.api.patch_status("Need", n, ns, {"phase": "Met", "metBy": _name(inv)})
            author = self.api.get("Member", s["author"], ns)
            self.api.patch_status("Member", s["author"], ns, {"standing": author.get("status", {}).get("standing", 0) + 1})
            self.api.patch_status("Invention", _name(inv), ns, {"phase": "Released", "reason": None, "licence": licence,
                                                                "releasedTurn": turn, "opened": opened})

    # 8. college: the lab teaches itself ------------------------------------
    def college(self, ns: str, turn: int) -> None:
        memos = [m for m in self.api.list("Memo", ns) if m["spec"]["kind"] in ("lore", "review", "discovery", "answer")]
        for c in self.api.list("Course", ns):
            period = int(c["spec"].get("period", DEFAULTS["coursePeriod"]))
            if turn % period:
                continue
            k = int(c["spec"].get("lessons", DEFAULTS["lessons"]))
            self.api.patch_status("Course", _name(c), ns, {"lessons": [_name(m) for m in memos[-k:]], "heldTurn": turn})

    # a turn ----------------------------------------------------------------
    def turn(self, ns: str) -> dict:
        mission = self.api.get("Mission", ns)
        t = mission.get("status", {}).get("turn", 0)
        report: dict[str, Any] = {"mission": ns, "turn": t, "made": [], "refusals": []}
        self.staff(ns)
        self.fund(ns, t)
        report["encounters"] = [_name(e) for e in self.corridor(ns, t)]
        self.think(ns, t, report)
        self.systems(ns)
        self.develop(ns)
        self.release(ns, t)
        self.college(ns, t)
        phases: dict[str, int] = {}
        for inv in self.api.list("Invention", ns):
            p = _phase(inv, "Proposed")
            phases[p] = phases.get(p, 0) + 1
        needs = self.api.list("Need", ns)
        tally = {"turn": t + 1, "inventions": phases,
                 "openNeeds": sum(_phase(n, "Open") == "Open" for n in needs),
                 "openCases": sum(_phase(c, "Open") == "Open" for c in self.api.list("Case", ns))}
        self.api.patch_status("Mission", ns, None, tally)
        report["tally"] = tally
        return report
