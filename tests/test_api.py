import copy

import pytest
from fastapi.testclient import TestClient

from bell.api import ApiError, Server
from bell.http import BASE, create_app

NS = f"{BASE}/namespaces/transistor"


@pytest.fixture
def http(lab):
    return TestClient(create_app(lab))


def test_discovery_lists_every_kind(http):
    kinds = {r["kind"] for r in http.get(BASE).json()["resources"]}
    assert kinds == {
        "Mission", "Need", "Case", "Group", "Member", "Memo", "Corridor",
        "Encounter", "Invention", "Course", "Task", "Claim", "Rule", "Skill",
    }


def test_crud_and_status(http):
    r = http.post(f"{NS}/needs", json={"metadata": {"name": "repeater"},
                                       "spec": {"statement": "Transoceanic repeaters.", "source": "operational"}})
    assert r.status_code == 201, r.text
    assert r.json()["metadata"]["namespace"] == "transistor"
    assert http.get(f"{NS}/needs/repeater").json()["spec"]["source"] == "operational"
    r = http.put(f"{NS}/needs/repeater/status", json={"status": {"phase": "Withdrawn"}})
    assert r.json()["status"]["phase"] == "Withdrawn"
    assert [n["metadata"]["name"] for n in http.get(f"{NS}/needs").json()["items"]] == ["amplifier", "repeater"]
    assert http.delete(f"{NS}/needs/repeater").status_code == 200
    assert http.get(f"{NS}/needs/repeater").json()["reason"] == "not_found"


def test_status_object_on_refusal(http):
    r = http.post(f"{BASE}/namespaces/nowhere/needs", json={"metadata": {"name": "x"},
                                                           "spec": {"statement": "s", "source": "economic"}})
    assert r.status_code == 404
    assert r.json() == {"apiVersion": "v1", "kind": "Status", "status": "Failure", "reason": "not_found",
                        "message": "namespace (Mission) nowhere not found", "code": 404}


def test_groups_must_be_interdisciplinary(lab, manifests):
    g = copy.deepcopy(manifests[3])
    g["metadata"]["name"] = "physicists"
    for m in g["spec"]["members"]:
        m["discipline"] = "physics"
    with pytest.raises(ApiError) as e:
        lab.create(g)
    assert e.value.reason == "monodisciplinary"


def test_freedom_is_circumscribed(lab, manifests):
    g = copy.deepcopy(manifests[3])
    g["metadata"]["name"] = "free"
    g["spec"]["members"][0]["freedom"] = 1.0
    with pytest.raises(ApiError) as e:
        lab.create(g)
    assert e.value.reason == "too_free"
    g["spec"]["members"][0]["role"] = "genius"
    lab.create(g)


def _memo(name, **spec):
    return {"apiVersion": "bell.wetware/v1", "kind": "Memo", "metadata": {"name": name, "namespace": "transistor"},
            "spec": {"author": "shockley", "case": "case-38139", "kind": "idea", "title": "t", "body": "b"} | spec}


def test_memos_are_immutable_and_cite_real_memos(lab, manifests):
    from bell.controllers import Fleet
    Fleet(lab, None, None).staff("transistor")
    lab.create(_memo("m1"))
    with pytest.raises(ApiError) as e:
        lab.replace(_memo("m1", body="rewritten"))
    assert e.value.reason == "immutable"
    with pytest.raises(ApiError) as e:
        lab.create(_memo("m2", cites=["ghost"]))
    assert e.value.reason == "unknown_cite"
    lab.create(_memo("m2", cites=["m1"]))


def test_work_is_billed_to_a_case(lab):
    from bell.controllers import Fleet
    Fleet(lab, None, None).staff("transistor")
    with pytest.raises(ApiError) as e:
        lab.create(_memo("m1", case="no-case"))
    assert e.value.reason == "unbilled"
    lab.patch_status("Case", "case-38139", "transistor", {"phase": "Closed"})
    with pytest.raises(ApiError) as e:
        lab.create(_memo("m1"))
    assert e.value.reason == "case_closed"


def test_optimistic_concurrency(lab):
    n = lab.get("Need", "amplifier", "transistor")
    stale = copy.deepcopy(n)
    n["spec"]["user"] = "long lines"
    lab.replace(n)
    stale["spec"]["user"] = "someone else"
    with pytest.raises(ApiError) as e:
        lab.replace(stale)
    assert e.value.reason == "conflict"


def test_watch_and_cascade(http, lab):
    rv = int(lab.get("Need", "amplifier", "transistor")["metadata"]["resourceVersion"])
    events = http.get(f"{BASE}/watch", params={"resourceVersion": rv - 1}).json()["items"]
    assert events[0]["type"] == "ADDED" and events[0]["object"]["metadata"]["name"] == "amplifier"
    http.delete(f"{BASE}/missions/transistor")
    assert lab.list("Need", "transistor") == [] and lab.list("Mission") == []


def test_validation_messages():
    api = Server()
    with pytest.raises(ApiError) as e:
        api.create({"apiVersion": "bell.wetware/v1", "kind": "Mission", "metadata": {"name": "m"},
                    "spec": {"statement": "s", "steward": "k", "metric": {"name": "x", "direction": "up"}, "deltaMin": 0}})
    assert e.value.reason == "invalid" and "direction" in e.value.message


def test_stale_put_conflicts(http):
    need = http.get(f"{NS}/needs/amplifier").json()
    stale = copy.deepcopy(need)
    need["spec"]["statement"] = "first edit"
    assert http.put(f"{NS}/needs/amplifier", json=need).status_code == 200
    stale["spec"]["statement"] = "stale edit"
    r = http.put(f"{NS}/needs/amplifier", json=stale)
    assert r.status_code == 409 and r.json()["reason"] == "conflict"
    assert http.get(f"{NS}/needs/amplifier").json()["spec"]["statement"] == "first edit"


def test_group_member_names_must_be_valid(lab):
    g = copy.deepcopy(lab.get("Group", "theory", "transistor"))
    g["spec"]["members"][0]["name"] = "Bardeen"
    with pytest.raises(ApiError) as e:
        lab.replace(g)
    assert "RFC 1123" in e.value.message


def test_bearer_token_guards_everything_but_healthz(lab):
    c = TestClient(create_app(lab, token="s3cret"))
    assert c.get("/healthz").status_code == 200
    r = c.get(f"{NS}/needs")
    assert r.status_code == 401 and r.json()["reason"] == "unauthorized"
    assert c.get(f"{NS}/needs", headers={"authorization": "Bearer wrong"}).status_code == 401
    assert c.get(f"{NS}/needs", headers={"authorization": "Bearer s3cret"}).status_code == 200
    assert c.get(f"{NS}/needs", headers={"authorization": "bearer s3cret"}).status_code == 200
