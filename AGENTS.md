# AGENTS

- `uv sync && uv run pytest` before every commit. CI runs the same.
- `bell.json` is the source of truth for cites, defaults and refusal codes. If you add a `[cite:id]` to docs, add the id to `bell.json` with its chapter, line and phrase, then run `tests/test_sources.py` against `source/idea.md` (see docs/distil-bell-labs.md). `source/` is gitignored; never commit the book.
- New refusal codes go in `bell.json#/refusals` and in the table in `docs/api.md`.
- Controllers must stay idempotent and deterministic. Only `Mind.think` may be non-deterministic.
