"""The API server: Kubernetes-style object storage with Bell Labs admission."""

from __future__ import annotations

import copy
import hashlib
import threading
from typing import Any

from .kinds import API_VERSION, KINDS, NAME, TASK_TERMINAL
from .store import EVENT_PREFIX, MappingStore

CODES = {"not_found": 404, "conflict": 409, "immutable": 409, "task_active": 409}


def _locked(fn):
    def run(self, *a, **k):
        with self.lock:
            return fn(self, *a, **k)
    run.__name__, run.__doc__ = fn.__name__, fn.__doc__
    return run


class ApiError(Exception):
    def __init__(self, reason: str, message: str, code: int | None = None):
        super().__init__(message)
        self.reason, self.message = reason, message
        self.code = code or CODES.get(reason, 422)

    def status(self) -> dict:
        return {"apiVersion": "v1", "kind": "Status", "status": "Failure",
                "reason": self.reason, "message": self.message, "code": self.code}


class Server:
    def __init__(self, store: MappingStore | None = None):
        self.store = store or MappingStore()
        self.lock = threading.RLock()

    # keys -----------------------------------------------------------------
    @staticmethod
    def meta(kind: str) -> dict:
        if kind not in KINDS:
            raise ApiError("not_found", f"unknown kind {kind}")
        return KINDS[kind]

    def key(self, kind: str, namespace: str | None, name: str) -> str:
        m = self.meta(kind)
        if m["namespaced"]:
            if not namespace:
                raise ApiError("invalid", f"{kind} is namespaced; metadata.namespace is required")
            return f"{m['plural']}/{namespace}/{name}"
        return f"{m['plural']}/{name}"

    # reads ----------------------------------------------------------------
    def get(self, kind: str, name: str, namespace: str | None = None) -> dict:
        obj = self.store.get(self.key(kind, namespace, name))
        if obj is None:
            raise ApiError("not_found", f"{kind} {namespace + '/' if namespace else ''}{name} not found")
        return copy.deepcopy(obj)

    def find(self, kind: str, name: str, namespace: str | None = None) -> dict | None:
        try:
            return self.get(kind, name, namespace)
        except ApiError:
            return None

    def list(self, kind: str, namespace: str | None = None, labels: dict | None = None) -> list[dict]:
        m = self.meta(kind)
        prefix = f"{m['plural']}/" + (f"{namespace}/" if namespace and m["namespaced"] else "")
        out = []
        for k in self.store.keys(prefix):
            obj = self.store.get(k)
            if obj is None:
                continue
            have = obj["metadata"].get("labels", {})
            if labels and any(have.get(a) != b for a, b in labels.items()):
                continue
            out.append(copy.deepcopy(obj))
        out.sort(key=lambda o: int(o["metadata"]["resourceVersion"]))
        return out

    def events(self, since: int = 0) -> list[dict]:
        out = []
        for k in self.store.keys(EVENT_PREFIX):
            if int(k[len(EVENT_PREFIX):]) > since:
                out.append(copy.deepcopy(self.store.get(k)))
        return out

    # writes ---------------------------------------------------------------
    def _emit(self, typ: str, obj: dict, rv: int) -> None:
        self.store.put(f"{EVENT_PREFIX}{rv:012d}", {"type": typ, "object": copy.deepcopy(obj)})

    def _envelope(self, obj: Any) -> tuple[str, str | None, str]:
        if not isinstance(obj, dict):
            raise ApiError("invalid", "body must be a JSON object")
        if obj.get("apiVersion") != API_VERSION:
            raise ApiError("invalid", f"apiVersion must be {API_VERSION}")
        kind = obj.get("kind")
        m = self.meta(kind)
        md = obj.get("metadata")
        if not isinstance(md, dict) or not isinstance(md.get("name"), str) or not NAME.match(md["name"]):
            raise ApiError("invalid", "metadata.name must be a DNS-1123 name")
        if not isinstance(obj.get("spec"), dict):
            raise ApiError("invalid", "spec must be an object")
        ns = md.get("namespace") if m["namespaced"] else None
        if m["namespaced"] and not ns:
            raise ApiError("invalid", f"{kind} is namespaced; metadata.namespace is required")
        return kind, ns, md["name"]

    def _admit(self, kind: str, ns: str | None, spec: dict, name: str) -> None:
        errs = self.meta(kind)["validate"](spec)
        if errs:
            raise ApiError(errs[0][0], "; ".join(m for _, m in errs))
        if ns is not None and self.find("Mission", ns) is None:
            raise ApiError("not_found", f"namespace (Mission) {ns} not found")
        self._refs(kind, ns, spec, name)

    def _has_cycle(self, ns: str | None, kind: str, target: str, starts: list[str], edges) -> bool:
        seen, stack = set(), list(starts)
        while stack:
            cur = stack.pop()
            if cur == target:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            obj = self.find(kind, cur, ns)
            if obj is not None:
                stack.extend(edges(obj["spec"]))
        return False

    def _need(self, kind: str, ns: str | None, name: str, reason: str = "not_found") -> dict:
        obj = self.find(kind, name, ns)
        if obj is None:
            raise ApiError(reason, f"{kind} {name} not found in {ns}")
        return obj

    def _open_case(self, ns: str | None, name: str) -> dict:
        c = self._need("Case", ns, name, "unbilled")
        if c.get("status", {}).get("phase") == "Closed":
            raise ApiError("case_closed", f"Case {name} is closed")
        return c

    def _refs(self, kind: str, ns: str | None, s: dict, name: str) -> None:
        if kind == "Group":
            self._need("Case", ns, s["case"], "unbilled")
        elif kind == "Member":
            self._need("Group", ns, s["group"])
            if s.get("parent"):
                self._need("Member", ns, s["parent"])
        elif kind == "Memo":
            self._open_case(ns, s["case"])
            self._need("Member", ns, s["author"])
            for c in s.get("cites", []):
                self._need("Memo", ns, c, "unknown_cite")
            for n in s.get("needs", []):
                self._need("Need", ns, n)
        elif kind == "Encounter":
            self._need("Member", ns, s["a"])
            self._need("Member", ns, s["b"])
        elif kind == "Invention":
            self._open_case(ns, s["case"])
            author = self._need("Member", ns, s["author"])
            if author["spec"]["role"] == "instigator":
                raise ApiError("instigator_builds", "an instigator connects people with ideas; others build")
            self._need("Memo", ns, s["memo"])
            for n in s["needs"]:
                self._need("Need", ns, n)
        elif kind == "Need" and s.get("source") == "derived":
            self._need("Invention", ns, s["from"])
        elif kind == "Task":
            self._open_case(ns, s["case"])
            if s.get("assignee"):
                self._need("Member", ns, s["assignee"])
            deps = s.get("dependsOn", [])
            for d in deps:
                if d == name:
                    raise ApiError("cyclic_dependency", f"Task {name} cannot depend on itself")
                self._need("Task", ns, d)
            if self._has_cycle(ns, "Task", name, deps, lambda sp: sp.get("dependsOn", [])):
                raise ApiError("cyclic_dependency", f"Task {name} introduces a dependency cycle")
            for n in s.get("needs", []):
                self._need("Need", ns, n)
        elif kind == "Claim":
            self._open_case(ns, s["case"])
            if not (s["kind"] == "captured" and s["author"] == "controller"):
                self._need("Member", ns, s["author"])
            claim_deps = []
            for src in s["sources"]:
                if src["kind"] == "Claim":
                    if src["name"] == name:
                        raise ApiError("cyclic_claim", f"Claim {name} cannot cite itself")
                    claim_deps.append(src["name"])
                self._need(src["kind"], ns, src["name"], "ungrounded_claim")
            if self._has_cycle(ns, "Claim", name, claim_deps,
                               lambda sp: [x["name"] for x in sp.get("sources", []) if x["kind"] == "Claim"]):
                raise ApiError("cyclic_claim", f"Claim {name} introduces a provenance cycle")
            if s.get("task"):
                self._need("Task", ns, s["task"])

    @_locked
    def create(self, obj: dict) -> dict:
        kind, ns, name = self._envelope(obj)
        key = self.key(kind, ns, name)
        if self.store.get(key) is not None:
            raise ApiError("conflict", f"{kind} {name} already exists")
        self._admit(kind, ns, obj["spec"], name)
        rv = self.store.next_rv()
        md = {k: v for k, v in obj["metadata"].items() if k in ("name", "namespace", "labels", "annotations", "ownerReferences")}
        md.update(uid=hashlib.sha256(f"{key}@{rv}".encode()).hexdigest()[:16], resourceVersion=str(rv), generation=1)
        out = {"apiVersion": API_VERSION, "kind": kind, "metadata": md,
               "spec": copy.deepcopy(obj["spec"]), "status": copy.deepcopy(obj.get("status") or {})}
        self.store.put(key, out)
        self._emit("ADDED", out, rv)
        return copy.deepcopy(out)

    @_locked
    def replace(self, obj: dict) -> dict:
        kind, ns, name = self._envelope(obj)
        cur = self.get(kind, name, ns)
        if self.meta(kind).get("immutable") and obj["spec"] != cur["spec"]:
            raise ApiError("immutable", f"{kind} is immutable; write a new one that cites it")
        if kind == "Task" and obj["spec"] != cur["spec"]:
            phase = cur.get("status", {}).get("phase", "Planned")
            if phase == "InProgress":
                raise ApiError("task_active", f"Task {name} is InProgress; pause it before editing")
            if phase in TASK_TERMINAL:
                raise ApiError("task_active", f"Task {name} is {phase} and cannot be modified")
        want = obj["metadata"].get("resourceVersion")
        if want is not None and str(want) != cur["metadata"]["resourceVersion"]:
            raise ApiError("conflict", f"resourceVersion {want} is stale")
        self._admit(kind, ns, obj["spec"], name)
        rv = self.store.next_rv()
        if obj["spec"] != cur["spec"]:
            cur["metadata"]["generation"] += 1
        cur["spec"] = copy.deepcopy(obj["spec"])
        for k in ("labels", "annotations"):
            if k in obj["metadata"]:
                cur["metadata"][k] = obj["metadata"][k]
        cur["metadata"]["resourceVersion"] = str(rv)
        self.store.put(self.key(kind, ns, name), cur)
        self._emit("MODIFIED", cur, rv)
        return copy.deepcopy(cur)

    @_locked
    def apply(self, obj: dict) -> dict:
        kind, ns, name = self._envelope(obj)
        if self.store.get(self.key(kind, ns, name)) is None:
            return self.create(obj)
        return self.replace(obj)

    @_locked
    def patch_status(self, kind: str, name: str, namespace: str | None, status: dict) -> dict:
        if not isinstance(status, dict):
            raise ApiError("invalid", "status must be an object")
        cur = self.get(kind, name, namespace)
        cur["status"] = {**cur.get("status", {}), **copy.deepcopy(status)}
        rv = self.store.next_rv()
        cur["metadata"]["resourceVersion"] = str(rv)
        self.store.put(self.key(kind, namespace, name), cur)
        self._emit("MODIFIED", cur, rv)
        return copy.deepcopy(cur)

    @_locked
    def delete(self, kind: str, name: str, namespace: str | None = None, *, _force: bool = False) -> dict:
        cur = self.get(kind, name, namespace)
        if not _force and kind == "Task":
            if cur.get("status", {}).get("phase") == "InProgress":
                raise ApiError("task_active", f"Task {name} is InProgress; pause it before deleting")
            dependents = [t["metadata"]["name"] for t in self.list("Task", namespace)
                          if name in t["spec"].get("dependsOn", [])]
            if dependents:
                raise ApiError("conflict", f"Task {name} is depended on by {dependents}; remove dependencies first")
        if kind == "Mission":
            for k, m in KINDS.items():
                if m["namespaced"]:
                    for o in self.list(k, name):
                        self.delete(k, o["metadata"]["name"], name, _force=True)
        self.store.pop(self.key(kind, namespace, name))
        self._emit("DELETED", cur, self.store.next_rv())
        return cur
