import copy
import sys
import threading

import pytest

from bell.check import LocalChecker
from bell.controllers import Fleet
from bell.demo import _print, script
from bell.mind import ScriptedMind

NS = "transistor"


def run(lab, fn=script, turns=2):
    fleet = Fleet(lab, ScriptedMind(fn), LocalChecker())
    return [fleet.turn(NS) for _ in range(turns)]


def test_loop_releases_and_opens_new_needs(lab):
    reports = run(lab, turns=3)
    inv = lab.get("Invention", "brattain-t1", NS)
    assert inv["status"]["phase"] == "Released"
    assert inv["status"]["verdict"] == "both"
    assert inv["status"]["gate"] == {"possible": True, "plausible": True, "necessary": True, "economical": True}
    assert inv["status"]["licence"] == "royalty-free"
    assert lab.get("Need", "amplifier", NS)["status"] == {"phase": "Met", "metBy": "brattain-t1"}
    opened = [n for n in lab.list("Need", NS) if n["spec"]["source"] == "derived"]
    assert [n["metadata"]["name"] for n in opened] == ["brattain-t1-n0", "brattain-t1-n1"]
    assert reports[-1]["tally"]["openNeeds"] == 2
    assert lab.get("Member", "brattain", NS)["status"]["standing"] == 1
    assert all(r["refusals"] == [] for r in reports)


def test_experts_answer_and_corridors_mix_groups(lab):
    run(lab, turns=2)
    ask = lab.get("Encounter", "t0-ask-pierce", NS)
    assert ask["status"]["answer"] == "shockley-t1-answer-0"
    answer = lab.get("Memo", ask["status"]["answer"], NS)
    assert answer["spec"]["kind"] == "answer"
    for e in lab.list("Encounter", NS):
        if e["spec"]["reason"] == "chance":
            a, b = (lab.get("Member", e["spec"][k], NS) for k in ("a", "b"))
            assert a["spec"]["group"] != b["spec"]["group"]


def test_corridor_is_deterministic(lab, manifests):
    from bell.api import Server
    run(lab, turns=1)
    other = Server()
    for obj in manifests:
        other.create(obj)
    run(other, turns=1)
    key = lambda api: [(e["spec"]["a"], e["spec"]["b"]) for e in api.list("Encounter", NS)]
    assert key(lab) == key(other)


def test_experts_cannot_turn_people_away(lab):
    def rude(member, ctx):
        out = script(member, ctx)
        if member["metadata"]["name"] == "shockley":
            out["answers"] = []
        return out
    r = run(lab, rude, turns=2)[1]
    assert {"member": "shockley", "reason": "turned_away"}.items() <= r["refusals"][0].items()
    assert lab.get("Member", "shockley", NS)["status"]["lastRefusal"]["reason"] == "turned_away"


def test_instigators_do_not_build(lab):
    def builder(member, ctx):
        out = script(member, ctx)
        if member["metadata"]["name"] == "pierce":
            out["invention"] = {"title": "Satellite", "memo": 0, "needs": ["amplifier"],
                                "check": {"baseline": _print(1, 1), "candidate": _print(2, 1)}, "opens": []}
        return out
    r = run(lab, builder, turns=1)[0]
    assert [x["reason"] for x in r["refusals"]] == ["instigator_builds"]
    assert lab.find("Invention", "pierce-t0", NS) is None


def _invent(metric, cost, opens=True, baseline=(1.0, 2.0)):
    def fn(member, ctx):
        out = script(member, ctx)
        if member["metadata"]["name"] == "brattain" and ctx["turn"] == 1:
            out["invention"]["check"]["candidate"] = _print(metric, cost)
            out["invention"]["check"]["baseline"] = _print(*baseline)
            if not opens:
                out["invention"]["opens"] = []
        return out
    return fn


@pytest.mark.parametrize("metric,cost,phase,verdict", [
    (18.0, 1.0, "Released", "both"),
    (18.0, 3.0, "Released", "better"),
    (1.0, 1.0, "Released", "cheaper"),
    (1.2, 3.0, "Refuted", None),
    (0.5, 1.0, "Refuted", None),
])
def test_kellys_rule(lab, metric, cost, phase, verdict):
    run(lab, _invent(metric, cost))
    st = lab.get("Invention", "brattain-t1", NS)["status"]
    assert (st["phase"], st.get("verdict")) == (phase, verdict)


def test_identical_candidate_is_implausible(lab):
    run(lab, _invent(1.0, 2.0))
    st = lab.get("Invention", "brattain-t1", NS)["status"]
    assert (st["phase"], st["reason"], st["gate"]["plausible"]) == ("Rejected", "implausible", False)


def test_crashing_check_is_inconclusive(lab):
    def fn(member, ctx):
        out = _invent(18.0, 1.0)(member, ctx)
        if out.get("invention"):
            out["invention"]["check"]["candidate"] = [sys.executable, "-c", "raise SystemExit(3)"]
        return out
    run(lab, fn)
    assert lab.get("Invention", "brattain-t1", NS)["status"]["phase"] == "Inconclusive"


def test_no_release_without_new_needs(lab):
    run(lab, _invent(18.0, 1.0, opens=False))
    st = lab.get("Invention", "brattain-t1", NS)["status"]
    assert (st["phase"], st["reason"]) == ("Developed", "closed_loop")
    assert lab.get("Need", "amplifier", NS).get("status", {}).get("phase") is None


def test_unneeded_inventions_are_rejected(lab):
    run(lab, turns=1)
    lab.patch_status("Need", "amplifier", NS, {"phase": "Withdrawn"})
    def fn(member, ctx):
        out = script(member, ctx)
        if member["metadata"]["name"] == "brattain":
            out["invention"] = {"title": "x", "memo": 0, "needs": ["amplifier"],
                                "check": {"baseline": _print(1, 2), "candidate": _print(9, 1)}, "opens": [{"statement": "y"}]}
        return out
    Fleet(lab, ScriptedMind(fn), LocalChecker()).turn(NS)
    st = lab.get("Invention", "brattain-t1", NS)["status"]
    assert (st["phase"], st["reason"]) == ("Rejected", "unneeded")


def test_cases_close_without_damning_researchers(lab, manifests):
    c = copy.deepcopy(manifests[2])
    c["spec"]["budget"]["turns"] = 7
    lab.replace(c)
    run(lab, turns=3)
    case = lab.get("Case", "case-38139", NS)
    assert (case["status"]["phase"], case["status"]["closedReason"]) == ("Closed", "budget")
    brattain = lab.get("Member", "brattain", NS)["status"]
    assert brattain["phase"] == "Unassigned" and brattain["standing"] == 0


def test_college_teaches_lore(lab):
    run(lab, turns=3)
    course = lab.get("Course", "kelly-college", NS)["status"]
    assert course["heldTurn"] == 2 and course["lessons"]
    me = lab.get("Member", "bardeen", NS)
    ctx = Fleet(lab, None, None).context(NS, me, 3)
    assert {m["kind"] for m in ctx["lessons"]} <= {"lore", "review", "discovery", "answer"} and ctx["lessons"]


def test_fleet_runs_over_http(lab):
    import uvicorn

    from bell.client import HttpClient
    from bell.http import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(lab), host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        pass
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        client = HttpClient(f"http://127.0.0.1:{port}")
        fleet = Fleet(client, ScriptedMind(script), LocalChecker())
        fleet.turn(NS)
        fleet.turn(NS)
        assert client.get("Invention", "brattain-t1", NS)["status"]["phase"] == "Released"
        assert client.find("Invention", "nothing", NS) is None
    finally:
        server.should_exit = True
        t.join(5)


def test_uncited_memo_does_not_halt_turn(lab):
    run(lab, turns=1)
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Memo", "metadata": {"name": "uncited", "namespace": NS},
                "spec": {"author": "bardeen", "case": "case-38139", "kind": "idea", "title": "t", "body": "b"}})
    assert run(lab, turns=1)[0]["refusals"] == []


class SeqChecker:
    """Returns queued metrics per arm, tagged by argv[0]."""

    def __init__(self, **arms):
        self.arms, self.calls = {k: list(v) for k, v in arms.items()}, 0

    def run(self, argv, image=None):
        self.calls += 1
        return {"metric": self.arms[argv[0]].pop(0), "cost": 1.0, "seconds": 1.0}


def seq_script(member, ctx):
    out = script(member, ctx)
    if "invention" in out:
        out["invention"]["check"] = {"baseline": ["b"], "candidate": ["c"]}
    return out


def test_weakest_replicate_must_clear_delta(lab):
    fleet = Fleet(lab, ScriptedMind(seq_script), SeqChecker(b=[1.0] * 3, c=[1.2, 9.0, 9.0]))
    for _ in range(2):
        fleet.turn(NS)
    inv = lab.get("Invention", "brattain-t1", NS)
    assert inv["status"]["phase"] == "Refuted"


def test_develop_stops_when_sandbox_budget_runs_out(lab):
    case = lab.get("Case", "case-38139", NS)
    case["spec"]["budget"]["sandboxSeconds"] = 1.5
    lab.replace(case)
    checker = SeqChecker(b=[1.0] * 3, c=[9.0] * 3)
    fleet = Fleet(lab, ScriptedMind(seq_script), checker)
    for _ in range(2):
        fleet.turn(NS)
    assert checker.calls == 2
    inv = lab.get("Invention", "brattain-t1", NS)
    assert inv["status"]["phase"] == "Inconclusive"
    assert "budget" in inv["status"]["reason"]


def test_members_removed_from_roster_stop_thinking(lab):
    run(lab, turns=1)
    g = lab.get("Group", "semiconductors", NS)
    g["spec"]["members"] = [m for m in g["spec"]["members"] if m["name"] != "pfann"]
    lab.replace(g)
    run(lab, turns=1)
    pfann = lab.get("Member", "pfann", NS)
    assert pfann["status"]["phase"] == "Unassigned"
    assert pfann["status"]["lastTurn"] == 0


def test_retried_turn_does_not_rebill_members(lab):
    fleet = Fleet(lab, ScriptedMind(script), LocalChecker())
    fleet.staff(NS)
    fleet.fund(NS, 0)
    for _ in range(2):
        report = {"made": [], "refusals": []}
        fleet.think(NS, 0, report)
    active = sum(m["status"]["phase"] == "Active" for m in lab.list("Member", NS))
    assert lab.get("Case", "case-38139", NS)["status"]["spent"]["turns"] == active
    assert report == {"made": [], "refusals": []}


def test_inactive_experts_are_not_offered_or_asked(lab):
    run(lab, turns=1)
    g = lab.get("Group", "semiconductors", NS)
    g["spec"]["members"] = [m for m in g["spec"]["members"] if m["name"] != "pfann"]
    lab.replace(g)
    seen = {}

    def ask_pfann(member, ctx):
        seen[member["metadata"]["name"]] = [x["name"] for x in ctx["experts"]]
        return {"ask": {"expert": "pfann", "question": "?"}} if member["metadata"]["name"] == "bardeen" else {}
    reports = run(lab, fn=ask_pfann, turns=1)
    assert all("pfann" not in xs for xs in seen.values())
    assert [r["member"] for r in reports[0]["refusals"] if r["reason"] == "invalid"] == ["bardeen"]
    assert lab.find("Encounter", "t1-ask-bardeen", NS) is None


def test_exact_delta_counts_as_better(lab):
    fleet = Fleet(lab, ScriptedMind(seq_script), SeqChecker(b=[0.9] * 3, c=[1.4] * 3))
    for _ in range(2):
        fleet.turn(NS)
    assert lab.get("Invention", "brattain-t1", NS)["status"]["verdict"] == "better"


@pytest.mark.parametrize("expert", ["Mr Pierce", "a/b", 7])
def test_malformed_expert_names_are_refused(lab, expert):
    def ask(member, ctx):
        return {"ask": {"expert": expert, "question": "?"}} if member["metadata"]["name"] == "bardeen" else {}
    reports = run(lab, fn=ask, turns=1)
    assert [r["member"] for r in reports[0]["refusals"] if r["reason"] == "invalid"] == ["bardeen"]
