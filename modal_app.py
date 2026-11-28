"""bell on Modal: Dict as etcd, an ASGI API server, a cron reconciler, Sandboxes for checks.

    modal secret create bell-openrouter OPENROUTER_API_KEY=...   # inference key
    modal secret create bell-api BELL_TOKEN=$(openssl rand -hex 32)  # API bearer token
    modal deploy modal_app.py
"""

from __future__ import annotations

import time

import modal

from bell.check import parse

APP = "bell"
app = modal.App(APP)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("fastapi>=0.110")
    .add_local_file("bell.json", "/root/bell.json")
    .add_local_python_source("bell")
)
check_image = modal.Image.debian_slim(python_version="3.12")
store = modal.Dict.from_name("bell-store", create_if_missing=True)


@app.function(image=image, max_containers=1, secrets=[modal.Secret.from_name("bell-api")])
@modal.concurrent(max_inputs=32)
@modal.asgi_app()
def api():
    import os

    from bell.api import Server
    from bell.http import create_app
    from bell.store import MappingStore

    token = os.environ.get("BELL_TOKEN", "").strip()
    if not token:
        raise RuntimeError("the bell-api secret must set a non-empty BELL_TOKEN; refusing to serve unauthenticated")
    return create_app(Server(MappingStore(store)), token=token)


class SandboxChecker:
    """Runs each check in a fresh, network-blocked Modal Sandbox."""

    def __init__(self, timeout: int = 600):
        self.app = modal.App.lookup(APP, create_if_missing=True)
        self.timeout = timeout

    def run(self, argv: list[str], image: str | None = None) -> dict:
        img = modal.Image.from_registry(image) if image else check_image
        t0 = time.monotonic()
        sb = modal.Sandbox.create(*argv, image=img, app=self.app, timeout=self.timeout, block_network=True)
        sb.wait()
        out, err = sb.stdout.read(), sb.stderr.read()
        if sb.returncode:
            raise RuntimeError(f"check exited {sb.returncode}: {err[-300:]}")
        return parse(out) | {"seconds": round(time.monotonic() - t0, 3)}


@app.function(image=image, schedule=modal.Period(minutes=10), timeout=3000,
              secrets=[modal.Secret.from_name("bell-openrouter"), modal.Secret.from_name("bell-api")])
def reconcile() -> list[dict]:
    from bell.client import HttpClient
    from bell.controllers import Fleet
    from bell.mind import OpenRouterMind

    client = HttpClient(api.get_web_url())
    fleet = Fleet(client, OpenRouterMind(), SandboxChecker())
    reports = []
    for m in client.list("Mission"):
        reports.append(fleet.turn(m["metadata"]["name"]))
        print(reports[-1]["tally"], reports[-1]["refusals"])
    return reports
