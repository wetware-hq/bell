# Distil: Qualia's research-agent primitives

Source: Quadrillion Labs, [Qualia documentation source](https://github.com/quadrillion-labs/docs) (MIT), pinned in `bell.json#/qualia` by commit sha (`49767ed1390ec0a150ef9dfc7a30da7b6780b3d7`) and per-file SHA-256. Qualia's application binary is closed-source; this distillation uses its public GitHub documentation source (`--use-github-source-code`). Use is cite-only; source files are never vendored.

Every `[cite:qualia.<id>]` resolves to `bell.json#/qualia/cites/<id>`: a file path, a 1-based line number, and a phrase that must appear on that line. `tests/test_sources.py` verifies all file digests and cites against a local checkout:

```sh
git clone https://github.com/quadrillion-labs/docs.git source/qualia-docs
git -C source/qualia-docs checkout "$(jq -r .qualia.commit bell.json)"
uv run pytest tests/test_sources.py
```

## Primitives, most general first

Ordered to minimise loss of generality (WET-133) and anchored in modern algebra and graph theory (WET-94): the top rows are structural invariants (DAGs, grounding, write-once capture) that hold for any multi-agent research fleet; lower rows are agent-policy mechanisms.

| # | Primitive | Mathematical / graph structure | Qualia | Enforced by |
|---|---|---|---|---|
| 1 | **Acyclic task decomposition.** Complex work is a finite DAG of tasks with explicit dependencies; cycles are inadmissible. | Finite DAG \((V, E)\) with reachability check on every edge insert | [cite:qualia.task.dag] | `Task.spec.dependsOn`; admission refuses cycles with `cyclic_dependency`. |
| 2 | **Derived blocking separated from lifecycle.** A task's lifecycle state (`Planned → InProgress → Completed \| Failed \| Cancelled`, `InProgress ↔ Paused`) is orthogonal to whether its upstream dependencies are satisfied. | Monotone predicate \(\text{blocked}(v) \iff \exists (u,v) \in E : \text{phase}(u) \neq \text{Completed}\) | [cite:qualia.task.lifecycle] [cite:qualia.task.blocking] | `schedule` controller recomputes `Task.status.blocked`; starting or completing a blocked task is refused with `task_blocked`. |
| 3 | **Active-work immutability and terminal finality.** Once a task is in progress it cannot be edited or deleted without pausing; terminal tasks cannot be reassigned or mutated. | State-guarded morphism: spec mutations allowed only in `{Planned, Paused}` | [cite:qualia.task.edit] [cite:qualia.task.terminal] | `Server.replace` / `Server.delete` refuse edits to `InProgress` or terminal `Task`s with `task_active`. |
| 4 | **Grounded provenance DAG (Claims).** Knowledge is stored as immutable claims forming an acyclic provenance graph rooted in verifiable evidence (`Task`, `Invention`, `Memo`, or upstream `Claim`s). | Typed DAG of `Claim` nodes; every node has in-degree \(\ge 1\) | [cite:qualia.claim.provenance] [cite:qualia.claim.synthesized] [cite:qualia.claim.dag] | `Claim` kind (immutable); empty/missing sources refused with `ungrounded_claim`, cycles refused with `cyclic_claim`. |
| 5 | **Direct execution capture (no `Q_VARS.set()`).** Quantitative values flow between tasks only by deterministic capture from executed checks/scripts into `captured` claims; minds cannot fabricate captured values. | Write-once partial map \(\text{vars}: \text{Task} \rightharpoonup (K \to V)\) populated solely by the execution controller; read-only along DAG edges | [cite:qualia.qvars.flow] [cite:qualia.qvars.noset] [cite:qualia.qvars.hallucinate] [cite:qualia.qvars.isolation] [cite:qualia.claim.captured] | `schedule` runs `Task.spec.run`, captures `spec.requires` into `status.vars` and creates `kind: captured` `Claim`s; downstream tasks see only declared `dependsOn` vars; mind-created `captured` claims are refused with `fabricated_capture`. |
| 6 | **Completion requires synthesized knowledge.** A task cannot complete silently; it must produce a grounded `synthesized` claim recording what was learned, with all required variables captured. | Completion guard: \(\text{Completed}(v) \implies \text{requires}(v) \subseteq \text{dom}(\text{vars}(v)) \land \exists c \in \text{Claim}_{\text{synth}} : v \in \text{sources}(c)\) | [cite:qualia.claim.completion] | `act` `complete_tasks` refuses with `unclaimed_task` if no synthesized `Claim` cites the task or required vars are missing. |
| 7 | **Topological staleness propagation.** When an upstream source changes or fails, every downstream claim depending on it is marked `Stale` in topological order until revalidated. | Monotone digest hash over `sources` propagated along DAG topological order | [cite:qualia.claim.captured] [cite:qualia.claim.validate] | `validate` controller computes `status.sourceDigest` and propagates `validity: Stale` across the `Claim` DAG. |
| 8 | **High-level knowledge promotion.** Key claims are flagged `highLevel` and injected automatically into every member's context. | Distinguished subset \(H \subseteq \text{Claim}_{\text{Valid}}\) projected into every turn's context | [cite:qualia.claim.highlevel] | `Claim.spec.highLevel`; `Fleet.context` injects all `Valid` high-level claims. |
| 9 | **Invariants vs. procedures (Rules and Skills).** Ongoing constraints (`Rule`: `always \| manual`, stacked, bounded to 20,000 chars) are separate from reusable workflows (`Skill`: `autoInvoke \| manual`). | Partition into stacked context constraints (`Rule`) and named callable procedures (`Skill`) | [cite:qualia.rule.always] [cite:qualia.rule.stack] [cite:qualia.rule.limit] [cite:qualia.skill.auto] [cite:qualia.skill.vs] | `Rule` and `Skill` kinds; `Fleet.context` stacks all `always` rules and surfaces all `autoInvoke` skills. |
| 10 | **Two-axis research style and agent hierarchy.** Agent autonomy separates exploration breadth (`curiosity`) from confirmation autonomy (`independence`), alongside optional parent-child lineage. | Product space \(\text{Curiosity} \times \text{Independence}\) plus optional forest pointer `parent` | [cite:qualia.style.curiosity] [cite:qualia.style.independence] [cite:qualia.agent.hierarchy] [cite:qualia.agent.confirm] | Optional `Member.spec.{curiosity, independence, parent}` validated at admission and exposed to `Mind.think`. |

## Already covered or excluded (generality filter)

- **Parallel agents and agent-to-agent messaging** [cite:qualia.agent.parallel]: already native to `bell` via multi-member `Group`s (`Fleet.think`) and `Encounter` (`ask` / `answer`).
- **IDE presentation and integrations** (Jupyter `.ipynb` cell editing, `.qua` rich-text blocks, tabs, themes, Slack OAuth UI, MCP UI): low-generality surface mechanisms; excluded from the control plane.

## Updated turn loop

```
staff → fund → corridor → schedule → think → systems → develop → release → validate → college → tally
```

`think` remains the only non-deterministic step; `schedule` (task unblocking and `Q_VARS` capture) and `validate` (provenance DAG staleness propagation) are deterministic and idempotent.
