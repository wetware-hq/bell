"""JSON over HTTP, laid out like the Kubernetes API."""

from __future__ import annotations

import hmac
import os
from typing import Any

from fastapi import Body, FastAPI, Query, Request
from fastapi.responses import JSONResponse

from .api import ApiError, Server
from .kinds import API_VERSION, KINDS, PLURALS

BASE = f"/apis/{API_VERSION}"


def _kind(plural: str) -> str:
    if plural not in PLURALS:
        raise ApiError("not_found", f"unknown resource {plural}")
    return PLURALS[plural]


def _labels(selector: str | None) -> dict | None:
    if not selector:
        return None
    return dict(p.split("=", 1) for p in selector.split(",") if "=" in p)


def create_app(server: Server | None = None, token: str | None = None) -> FastAPI:
    """Serve `server`. If `token` (or $BELL_TOKEN) is set, every route but /healthz needs `Bearer <token>`."""
    server = server or Server()
    token = token or os.environ.get("BELL_TOKEN")
    app = FastAPI(title="bell", version=API_VERSION)
    app.state.server = server

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        if token and request.url.path != "/healthz":
            scheme, _, cred = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(cred.strip().encode(), token.encode()):
                return JSONResponse(ApiError("unauthorized", "missing or wrong bearer token", 401).status(), status_code=401)
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def _err(_: Request, e: ApiError) -> JSONResponse:
        return JSONResponse(e.status(), status_code=e.code)

    def _list(kind: str, items: list[dict]) -> dict:
        return {"apiVersion": API_VERSION, "kind": f"{kind}List", "items": items}

    def _scoped(obj: dict, kind: str, ns: str | None, name: str | None = None) -> dict:
        if not isinstance(obj, dict):
            raise ApiError("invalid", "body must be a JSON object")
        obj.setdefault("apiVersion", API_VERSION)
        obj.setdefault("kind", kind)
        md = obj.setdefault("metadata", {})
        if obj["kind"] != kind:
            raise ApiError("invalid", f"kind {obj['kind']} posted to {KINDS[kind]['plural']}")
        if ns is not None:
            if md.setdefault("namespace", ns) != ns:
                raise ApiError("invalid", "metadata.namespace does not match the path")
        if name is not None and md.setdefault("name", name) != name:
            raise ApiError("invalid", "metadata.name does not match the path")
        return obj

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    @app.get(BASE)
    def discovery() -> dict:
        return {"kind": "APIResourceList", "groupVersion": API_VERSION, "resources": [
            {"name": m["plural"], "kind": k, "namespaced": m["namespaced"],
             "verbs": ["get", "list", "create", "update", "delete", "watch"]} for k, m in KINDS.items()]}

    @app.get(f"{BASE}/watch")
    def watch(resourceVersion: int = 0) -> dict:
        return {"kind": "WatchList", "items": server.events(resourceVersion)}

    @app.get(BASE + "/{plural}")
    def list_all(plural: str, labelSelector: str | None = Query(None)) -> dict:
        k = _kind(plural)
        return _list(k, server.list(k, None, _labels(labelSelector)))

    @app.post(BASE + "/{plural}", status_code=201)
    def create_cluster(plural: str, obj: Any = Body(...)) -> dict:
        k = _kind(plural)
        return server.create(_scoped(obj, k, None))

    @app.get(BASE + "/{plural}/{name}")
    def get_cluster(plural: str, name: str) -> dict:
        return server.get(_kind(plural), name)

    @app.put(BASE + "/{plural}/{name}")
    def put_cluster(plural: str, name: str, obj: Any = Body(...)) -> dict:
        k = _kind(plural)
        return server.apply(_scoped(obj, k, None, name))

    @app.put(BASE + "/{plural}/{name}/status")
    def status_cluster(plural: str, name: str, obj: Any = Body(...)) -> dict:
        return server.patch_status(_kind(plural), name, None, (obj or {}).get("status", {}))

    @app.delete(BASE + "/{plural}/{name}")
    def delete_cluster(plural: str, name: str) -> dict:
        return server.delete(_kind(plural), name)

    NS = BASE + "/namespaces/{ns}/{plural}"

    @app.get(NS)
    def list_ns(ns: str, plural: str, labelSelector: str | None = Query(None)) -> dict:
        k = _kind(plural)
        return _list(k, server.list(k, ns, _labels(labelSelector)))

    @app.post(NS, status_code=201)
    def create_ns(ns: str, plural: str, obj: Any = Body(...)) -> dict:
        k = _kind(plural)
        return server.create(_scoped(obj, k, ns))

    @app.get(NS + "/{name}")
    def get_ns(ns: str, plural: str, name: str) -> dict:
        return server.get(_kind(plural), name, ns)

    @app.put(NS + "/{name}")
    def put_ns(ns: str, plural: str, name: str, obj: Any = Body(...)) -> dict:
        k = _kind(plural)
        return server.apply(_scoped(obj, k, ns, name))

    @app.put(NS + "/{name}/status")
    def status_ns(ns: str, plural: str, name: str, obj: Any = Body(...)) -> dict:
        return server.patch_status(_kind(plural), name, ns, (obj or {}).get("status", {}))

    @app.delete(NS + "/{name}")
    def delete_ns(ns: str, plural: str, name: str) -> dict:
        return server.delete(_kind(plural), name, ns)

    return app
