> **DEPRECATED & ARCHIVED.** This repository is deprecated as part of the wetware stack convergence onto the 7-repo **Reactor Networking Protocol** (`P == NP`, HOTL): [`catalog`](https://github.com/wetwareorg/catalog) · [`web`](https://github.com/wetwareorg/web) · [`helix`](https://github.com/wetwareorg/helix) · [`janeway`](https://github.com/wetwareorg/janeway) · [`popper`](https://github.com/wetwareorg/popper) · [`procedure`](https://github.com/wetwareorg/procedure) · [`research`](https://github.com/wetwareorg/research).
>
> Superseded by [`wetwareorg/popper`](https://github.com/wetwareorg/popper) and [`wetwareorg/helix`](https://github.com/wetwareorg/helix) (`msg/1`).

# bell

**Bell Labs mode:** a fleet mode for continuous invention. Bell Labs' operating structure is distilled into a Kubernetes-style JSON-over-HTTP control plane that runs on Modal.

- [docs/distil-bell-labs.md](docs/distil-bell-labs.md): the primitives, cited to *The Idea Factory* and ordered by generality, each mapped to the rule that enforces it.
- [docs/distil-qualia.md](docs/distil-qualia.md): Qualia's research-agent primitives (Task DAG, `Q_VARS` capture, grounded Claim provenance, Rules, Skills), cited to `quadrillion-labs/docs` and ordered by generality (WET-133).
- [docs/api.md](docs/api.md): kinds, endpoints and refusal codes for `bell.wetware/v1`.
- [bell.json](bell.json): source pin (sha256), cites, defaults and refusal codes.

## The loop

```
Need ──► Case ──► Group(members) ──► think: memos · asks · answers · inventions
  ▲                                         │
  │                    corridor encounters ─┤◄── college lessons
  │                                         ▼
  └── opens ◄── Released ◄── develop (better | cheaper | both) ◄── systems (possible · plausible · necessary · economical)
```

Each release must open new Needs [cite:formula.demands], so the fleet never runs out of work.

## Run

```sh
uv sync
uv run pytest
uv run python -m bell.demo 4      # offline: scripted minds, local checks
```

Modal (Dict = etcd, ASGI = API server, cron = reconciler, Sandbox = checks):

```sh
uv sync --extra modal
modal secret create bell-openrouter OPENROUTER_API_KEY=...
modal secret create bell-api BELL_TOKEN=$(openssl rand -hex 32)   # callers send Authorization: Bearer $BELL_TOKEN
uv run modal deploy modal_app.py
curl -X POST "$URL/apis/bell.wetware/v1/missions" -d @mission.json -H 'content-type: application/json'
```

The reconciler runs a turn for every Mission every 10 minutes. It talks only to the API, so a single API container serialises all writes.

## Layout

| path | role |
|---|---|
| `bell/kinds.py` | kinds and admission rules |
| `bell/api.py` | object store, resourceVersions, watch log, referential admission |
| `bell/http.py` | FastAPI routes |
| `bell/controllers.py` | `Fleet.turn`: staff, fund, corridor, think, systems, develop, release, college |
| `bell/mind.py` | role charters, `OpenRouterMind`, `ScriptedMind` |
| `bell/check.py`, `bell/client.py` | local checks; HTTP client with the `Server` surface |
| `modal_app.py` | Modal deployment and `SandboxChecker` |
| `examples/transistor.json` | a worked Mission (Case 38139) |
