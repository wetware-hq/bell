"""HTTP client with the same surface as Server, so controllers run remotely."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .api import ApiError
from .kinds import API_VERSION, KINDS


class HttpClient:
    def __init__(self, base: str, timeout: float = 30, token: str | None = None):
        self.base, self.timeout = base.rstrip("/") + f"/apis/{API_VERSION}", timeout
        self.token = token or os.environ.get("BELL_TOKEN")

    def _path(self, kind: str, ns: str | None, name: str | None = None) -> str:
        m = KINDS[kind]
        p = f"/namespaces/{ns}/{m['plural']}" if m["namespaced"] and ns else f"/{m['plural']}"
        return p + (f"/{name}" if name else "")

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"content-type": "application/json"}
        if self.token:
            headers["authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            s = json.loads(e.read() or b"{}")
            raise ApiError(s.get("reason", "invalid"), s.get("message", str(e)), e.code) from None

    def get(self, kind: str, name: str, namespace: str | None = None) -> dict:
        return self._call("GET", self._path(kind, namespace, name))

    def find(self, kind: str, name: str, namespace: str | None = None) -> dict | None:
        try:
            return self.get(kind, name, namespace)
        except ApiError as e:
            if e.code == 404:
                return None
            raise

    def list(self, kind: str, namespace: str | None = None, labels: dict | None = None) -> list[dict]:
        q = "?labelSelector=" + ",".join(f"{k}={v}" for k, v in labels.items()) if labels else ""
        return self._call("GET", self._path(kind, namespace) + q)["items"]

    def create(self, obj: dict) -> dict:
        return self._call("POST", self._path(obj["kind"], obj["metadata"].get("namespace")), obj)

    def apply(self, obj: dict) -> dict:
        md = obj["metadata"]
        return self._call("PUT", self._path(obj["kind"], md.get("namespace"), md["name"]), obj)

    replace = apply

    def patch_status(self, kind: str, name: str, namespace: str | None, status: dict) -> dict:
        return self._call("PUT", self._path(kind, namespace, name) + "/status", {"status": status})

    def delete(self, kind: str, name: str, namespace: str | None = None) -> dict:
        return self._call("DELETE", self._path(kind, namespace, name))
