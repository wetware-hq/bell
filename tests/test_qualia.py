import copy
import json
import sys

import pytest

from bell.api import ApiError
from bell.check import LocalChecker
from bell.controllers import Fleet
from bell.mind import ScriptedMind

NS = "transistor"


def _emit_vars(data: dict) -> list[str]:
    return [sys.executable, "-c", f"import json; print(json.dumps({{'vars': {json.dumps(data)}}}))"]


def _task(name: str, **spec) -> dict:
    base = {"case": "case-38139", "title": name, "objective": f"do {name}", "dependsOn": [], "requires": [], "needs": []}
    return {"apiVersion": "bell.wetware/v1", "kind": "Task", "metadata": {"name": name, "namespace": NS}, "spec": base | spec}


def _claim(name: str, **spec) -> dict:
    base = {"case": "case-38139", "author": "brattain", "kind": "synthesized", "content": "finding",
            "sources": [{"kind": "Task", "name": "t1"}]}
    return {"apiVersion": "bell.wetware/v1", "kind": "Claim", "metadata": {"name": name, "namespace": NS}, "spec": base | spec}


def test_task_dag_refuses_cycles(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1"))
    lab.create(_task("t2", dependsOn=["t1"]))
    lab.create(_task("t3", dependsOn=["t2"]))
    with pytest.raises(ApiError) as e:
        lab.create(_task("self-loop", dependsOn=["self-loop"]))
    assert e.value.reason == "cyclic_dependency"
    t1 = lab.get("Task", "t1", NS)
    t1["spec"]["dependsOn"] = ["t3"]
    with pytest.raises(ApiError) as e:
        lab.replace(t1)
    assert e.value.reason == "cyclic_dependency"


def test_task_active_and_terminal_edit_guards(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1"))
    lab.patch_status("Task", "t1", NS, {"phase": "InProgress"})
    t1 = lab.get("Task", "t1", NS)
    t1["spec"]["title"] = "changed"
    with pytest.raises(ApiError) as e:
        lab.replace(t1)
    assert e.value.reason == "task_active"
    with pytest.raises(ApiError) as e:
        lab.delete("Task", "t1", NS)
    assert e.value.reason == "task_active"
    # Pausing allows editing
    lab.patch_status("Task", "t1", NS, {"phase": "Paused"})
    t1 = lab.get("Task", "t1", NS)
    t1["spec"]["title"] = "changed while paused"
    lab.replace(t1)
    # Terminal task cannot be modified
    lab.patch_status("Task", "t1", NS, {"phase": "Completed"})
    t1 = lab.get("Task", "t1", NS)
    t1["spec"]["title"] = "too late"
    with pytest.raises(ApiError) as e:
        lab.replace(t1)
    assert e.value.reason == "task_active"


def test_schedule_unblocks_captures_qvars_and_isolates_downstream(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1", assignee="brattain", requires=["gain"], run={"argv": _emit_vars({"gain": 18.5, "extra": 1})}))
    lab.create(_task("t2", assignee="bardeen", dependsOn=["t1"]))
    lab.create(_task("t3", assignee="bardeen"))  # does NOT depend on t1

    seen_contexts: dict[tuple[str, int], dict] = {}

    def mind(member, ctx):
        me, turn = member["metadata"]["name"], ctx["turn"]
        seen_contexts[(me, turn)] = ctx
        if me == "brattain" and turn == 0:
            return {
                "claims": [{"name": "c-t1", "content": "Germanium gain is 18.5",
                            "sources": [{"kind": "Task", "name": "t1"}, {"kind": "Claim", "name": "t1-var-gain"}],
                            "task": "t1", "highLevel": True}],
                "complete_tasks": [{"task": "t1", "claim": "c-t1"}],
            }
        return {}

    fleet = Fleet(lab, ScriptedMind(mind), LocalChecker())
    r0 = fleet.turn(NS)
    assert r0["refusals"] == []

    # t1 captured gain into status.vars and auto-created a captured Claim
    t1 = lab.get("Task", "t1", NS)
    assert t1["status"]["vars"] == {"gain": 18.5}
    assert t1["status"]["phase"] == "Completed"
    cap = lab.get("Claim", "t1-var-gain", NS)
    assert cap["spec"]["kind"] == "captured" and cap["spec"]["value"] == 18.5
    assert cap["status"]["validity"] == "Valid"

    # Turn 0: t2 was blocked before t1 completed; Turn 1: t2 unblocks and sees t1's vars, t3 does NOT
    t2_t0 = next(x for x in seen_contexts[("bardeen", 0)]["tasks"] if x["name"] == "t2")
    assert t2_t0["blocked"] is True

    r1 = fleet.turn(NS)
    assert r1["refusals"] == []
    t2_t1 = next(x for x in seen_contexts[("bardeen", 1)]["tasks"] if x["name"] == "t2")
    t3_t1 = next(x for x in seen_contexts[("bardeen", 1)]["tasks"] if x["name"] == "t3")
    assert t2_t1["blocked"] is False
    assert t2_t1["upstreamVars"] == {"t1": {"gain": 18.5}}
    assert t3_t1["upstreamVars"] == {}

    # High-level claim c-t1 is automatically injected into bardeen's context
    assert any(c["name"] == "c-t1" and c["highLevel"] for c in seen_contexts[("bardeen", 1)]["claims"])


def test_minds_cannot_fabricate_captured_claims(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1", assignee="brattain"))

    def cheater(member, ctx):
        if member["metadata"]["name"] == "brattain":
            return {"claims": [{"kind": "captured", "content": "gain = 999", "sources": [{"kind": "Task", "name": "t1"}]}]}
        return {}

    r = Fleet(lab, ScriptedMind(cheater), LocalChecker()).turn(NS)
    assert [x["reason"] for x in r["refusals"]] == ["fabricated_capture"]


def test_task_completion_guards_blocked_and_unclaimed(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1", assignee="brattain"))
    lab.create(_task("t2", assignee="bardeen", dependsOn=["t1"]))

    def sloppy(member, ctx):
        if member["metadata"]["name"] == "brattain":
            return {"complete_tasks": [{"task": "t1", "claim": "missing"}]}
        if member["metadata"]["name"] == "bardeen":
            return {"complete_tasks": [{"task": "t2", "claim": "missing"}]}
        return {}

    r = Fleet(lab, ScriptedMind(sloppy), LocalChecker()).turn(NS)
    by_member = {x["member"]: x["reason"] for x in r["refusals"]}
    assert by_member["brattain"] == "unclaimed_task"
    assert by_member["bardeen"] == "task_blocked"


def test_claim_grounding_cycles_and_topological_staleness(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1", assignee="brattain"))
    with pytest.raises(ApiError) as e:
        lab.create(_claim("empty", sources=[]))
    assert e.value.reason == "ungrounded_claim"
    with pytest.raises(ApiError) as e:
        lab.create(_claim("ghost", sources=[{"kind": "Task", "name": "nope"}]))
    assert e.value.reason == "ungrounded_claim"
    with pytest.raises(ApiError) as e:
        lab.create(_claim("self", sources=[{"kind": "Claim", "name": "self"}]))
    assert e.value.reason == "cyclic_claim"

    lab.create(_claim("c1", sources=[{"kind": "Task", "name": "t1"}]))
    lab.create(_claim("c2", sources=[{"kind": "Claim", "name": "c1"}]))
    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.validate(NS, 0)
    assert lab.get("Claim", "c1", NS)["status"]["validity"] == "Valid"
    assert lab.get("Claim", "c2", NS)["status"]["validity"] == "Valid"

    # Upstream task changes vars -> both c1 and downstream c2 become Stale in one pass
    lab.patch_status("Task", "t1", NS, {"vars": {"gain": 42.0}})
    fleet.validate(NS, 1)
    assert lab.get("Claim", "c1", NS)["status"]["validity"] == "Stale"
    assert lab.get("Claim", "c2", NS)["status"]["validity"] == "Stale"


def test_rules_skills_and_member_research_style(lab, manifests):
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Rule", "metadata": {"name": "si-units", "namespace": NS},
                "spec": {"scope": "always", "body": "Use SI units."}})
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Rule", "metadata": {"name": "manual-only", "namespace": NS},
                "spec": {"scope": "manual", "body": "Only when asked."}})
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Skill", "metadata": {"name": "bench", "namespace": NS},
                "spec": {"description": "Run benchmark", "steps": "1. Measure.", "autoInvoke": True}})
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Skill", "metadata": {"name": "deploy", "namespace": NS},
                "spec": {"description": "Deploy", "steps": "1. Ship.", "autoInvoke": False}})

    with pytest.raises(ApiError) as e:
        lab.create({"apiVersion": "bell.wetware/v1", "kind": "Rule", "metadata": {"name": "huge", "namespace": NS},
                    "spec": {"scope": "always", "body": "x" * 20001}})
    assert e.value.reason == "invalid"

    # Member curiosity + independence validated
    g = copy.deepcopy(lab.get("Group", "theory", NS))
    g["spec"]["members"][0]["curiosity"] = "high"
    g["spec"]["members"][0]["independence"] = "infinity"
    lab.replace(g)

    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.staff(NS)
    me = lab.get("Member", "bardeen", NS)
    assert me["spec"]["curiosity"] == "high" and me["spec"]["independence"] == "infinity"
    ctx = fleet.context(NS, me, 0)
    assert [r["name"] for r in ctx["rules"]] == ["si-units"]
    assert [s["name"] for s in ctx["skills"]] == ["bench"]


def test_schedule_and_validate_are_idempotent(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1", assignee="brattain", requires=["x"], run={"argv": _emit_vars({"x": 7})}))
    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.staff(NS)
    fleet.fund(NS, 0)
    fleet.schedule(NS, 0)
    fleet.schedule(NS, 0)
    assert len(lab.list("Claim", NS)) == 1
    fleet.validate(NS, 0)
    rv = lab.get("Claim", "t1-var-x", NS)["metadata"]["resourceVersion"]
    fleet.validate(NS, 0)
    assert lab.get("Claim", "t1-var-x", NS)["metadata"]["resourceVersion"] == rv


def test_develop_marks_vars_only_invention_check_inconclusive(lab):
    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.staff(NS)
    fleet.fund(NS, 0)
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Memo", "metadata": {"name": "m1", "namespace": NS},
                "spec": {"case": "case-38139", "author": "brattain", "kind": "idea", "title": "t", "body": "idea"}})
    need = lab.list("Need", NS)[0]["metadata"]["name"]
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Invention", "metadata": {"name": "inv1", "namespace": NS},
                "spec": {"case": "case-38139", "author": "brattain", "memo": "m1", "needs": [need],
                         "title": "vars only", "opens": [{"statement": "next"}],
                         "check": {"baseline": _emit_vars({"x": 1}), "candidate": _emit_vars({"x": 2}), "replicates": 2}}})
    lab.patch_status("Invention", "inv1", NS, {"phase": "Accepted"})
    fleet.develop(NS)
    inv = lab.get("Invention", "inv1", NS)
    assert inv["status"]["phase"] == "Inconclusive"
    assert "numeric metric" in inv["status"]["reason"]


def test_staff_orders_child_members_after_parents(lab):
    lab.create({"apiVersion": "bell.wetware/v1", "kind": "Group",
                "metadata": {"name": "lineage", "namespace": NS},
                "spec": {"case": "case-38139", "members": [
                    {"name": "apprentice", "role": "staff", "discipline": "chemistry", "mode": "experiment", "parent": "mentor"},
                    {"name": "mentor", "role": "staff", "discipline": "physics", "mode": "theory"},
                ]}})
    Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker()).staff(NS)
    assert lab.get("Member", "apprentice", NS)["spec"]["parent"] == "mentor"
    assert lab.get("Member", "mentor", NS)["status"]["phase"] == "Active"


def test_schedule_disambiguates_colliding_variable_claim_names(lab):
    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.staff(NS)
    fleet.fund(NS, 0)
    lab.create(_task("t1", assignee="brattain", requires=["peak_gain", "peak-gain"],
                     run={"argv": _emit_vars({"peak_gain": 12.0, "peak-gain": 15.0})}))
    fleet.schedule(NS, 0)
    claims = {c["spec"]["var"]: c["spec"]["value"] for c in lab.list("Claim", NS)}
    assert claims == {"peak_gain": 12.0, "peak-gain": 15.0}


def test_delete_refuses_task_with_dependents(lab):
    Fleet(lab, None, None).staff(NS)
    lab.create(_task("t1"))
    lab.create(_task("t2", dependsOn=["t1"]))
    lab.patch_status("Task", "t1", NS, {"phase": "Completed"})
    with pytest.raises(ApiError) as e:
        lab.delete("Task", "t1", NS)
    assert e.value.reason == "conflict"
    # Deleting the dependent first allows deleting the prerequisite
    lab.delete("Task", "t2", NS)
    lab.delete("Task", "t1", NS)


def test_schedule_caps_long_captured_claim_names(lab):
    fleet = Fleet(lab, ScriptedMind(lambda m, c: {}), LocalChecker())
    fleet.staff(NS)
    fleet.fund(NS, 0)
    long_var = "Peak_" + "a" * 245
    lab.create(_task("t1", assignee="brattain", requires=[long_var],
                     run={"argv": _emit_vars({long_var: 3.14})}))
    fleet.schedule(NS, 0)
    assert lab.get("Task", "t1", NS)["status"]["phase"] == "InProgress"
    claims = lab.list("Claim", NS)
    assert len(claims) == 1
    assert len(claims[0]["metadata"]["name"]) <= 253
    assert claims[0]["spec"]["var"] == long_var
