# bell.wetware/v1

JSON over HTTP, laid out like Kubernetes. Every object has the fields `apiVersion`, `kind`, `metadata` (`name`, `namespace`, `labels`, `uid`, `resourceVersion`, `generation`), `spec` and `status`.
Missions are cluster-scoped and serve as namespaces. All other kinds live in the namespace of a Mission.

## Endpoints

| Method | Path | |
|---|---|---|
| GET | `/healthz` | liveness |
| GET | `/apis/bell.wetware/v1` | discovery (`APIResourceList`) |
| GET | `/apis/bell.wetware/v1/watch?resourceVersion=N` | events after N (`ADDED`, `MODIFIED`, `DELETED`) |
| GET, POST | `/apis/bell.wetware/v1/{plural}` | list across namespaces / create a Mission |
| GET, PUT, DELETE | `/apis/bell.wetware/v1/missions/{name}` | PUT upserts; DELETE cascades through the namespace |
| GET, POST | `/apis/bell.wetware/v1/namespaces/{ns}/{plural}` | `?labelSelector=k=v,...` |
| GET, PUT, DELETE | `/apis/bell.wetware/v1/namespaces/{ns}/{plural}/{name}` | PUT upserts; `metadata.resourceVersion` enables optimistic concurrency |
| PUT | `.../{name}/status` | body `{"status": {...}}`, shallow-merged |

## Kinds

| Kind | Spec | Status |
|---|---|---|
| Mission | `statement`, `steward`, `metric{name,direction:max\|min}`, `deltaMin`, `horizonYears?` (5–20), `licence?` | `turn`, `inventions{phase:n}`, `openNeeds`, `openCases` |
| Need | `statement`, `source: economic\|operational\|cultural\|defense\|derived`, `from` (if derived), `user?` | `phase: Open\|Met\|Withdrawn`, `metBy` |
| Case | `title`, `department: research\|systems\|development`, `budget{turns,sandboxSeconds}`, `horizonTurns?` | `phase: Open\|Closed`, `spent`, `openedTurn`, `closedReason` |
| Group | `case`, `members[{name, role, discipline, mode, freedom?, mind?}]` | |
| Member | `group`, `role: staff\|assistant\|instigator\|genius\|systems\|developer`, `discipline`, `mode: theory\|experiment\|practice`, `freedom?`, `mind?` (model id), `curiosity?: low\|medium\|high`, `independence?: low\|medium\|high\|infinity`, `parent?` | `phase: Active\|Unassigned`, `standing`, `lastRefusal`, `lastTurn` |
| Memo | `author`, `case`, `kind: idea\|discovery\|lore\|review\|answer\|question`, `title`, `body`, `cites[]`, `needs[]` (immutable) | |
| Corridor | `encountersPerTurn?`, `seed?` | |
| Encounter | `a`, `b`, `reason: chance\|ask`, `question` (if ask), `turn` | `answer`, `answeredTurn` |
| Invention | `case`, `author`, `title`, `memo`, `needs[]`, `check{baseline[argv], candidate[argv], image?, replicates?}`, `opens[{statement, user?}]` | `phase: Proposed\|Accepted\|Rejected\|Developed\|Refuted\|Inconclusive\|Released`, `gate`, `verdict: better\|cheaper\|both`, `evidence`, `runs`, `opened`, `licence` |
| Course | `period?`, `lessons?` | `lessons[]`, `heldTurn` |
| Task | `case`, `title`, `objective`, `assignee?`, `dependsOn[]`, `requires[]`, `needs[]`, `run?{argv, image?}` | `phase: Planned\|InProgress\|Completed\|Failed\|Cancelled\|Paused`, `blocked`, `vars`, `claim`, `reason` |
| Claim | `case`, `author`, `kind: captured\|synthesized`, `content`, `sources[{kind, name}]`, `task?`, `var?`, `value?`, `highLevel?` (immutable) | `validity: Valid\|Stale\|Refuted`, `sourceDigest`, `validatedTurn` |
| Rule | `scope: always\|manual`, `body` (max 20,000 chars), `description?` | |
| Skill | `description`, `steps`, `autoInvoke?` | |

Members are written by the `staff` controller from `Group.spec.members`; do not create them directly.
A check prints one JSON line, `{"metric": number, "cost": number}`.

## Refusals

A refusal is a Kubernetes `Status` object: `{"apiVersion":"v1","kind":"Status","status":"Failure","reason":...,"message":...,"code":...}`. When a Member's turn is refused, the refusal is also recorded on `Member.status.lastRefusal` and returned in the turn report.

| reason | code | when |
|---|---|---|
| `invalid` | 422 | malformed envelope or spec |
| `not_found` | 404 | object, kind or namespace missing |
| `unauthorized` | 401 | `BELL_TOKEN` is set and the request lacks `Authorization: Bearer <token>` |
| `conflict` | 409 | already exists, or stale `resourceVersion` |
| `immutable` | 409 | Memo spec changed; write a new memo that cites it |
| `unbilled` | 422 | work names no existing Case |
| `case_closed` | 422 | work billed to a closed Case |
| `over_budget` | 422 | reserved: a Case's budget is exhausted (fund closes it with `closedReason: budget`) |
| `monodisciplinary` | 422 | Group lacks two disciplines or lacks theory plus experiment |
| `too_free` | 422 | `freedom` outside `[0.1, 0.9]` (genius: up to 1.0) |
| `turned_away` | 422 | a member left a question unanswered |
| `instigator_builds` | 422 | an instigator proposed an Invention |
| `unneeded` | status | systems gate: no open Need cited |
| `implausible` | status | systems gate: no check, or candidate equals baseline |
| `uneconomical` | status | systems gate: Case closed or sandbox budget spent |
| `closed_loop` | status | developed invention opens no new Needs, so it is not released |
| `unknown_cite` | 422 | a Memo cites a memo that does not exist |
| `cyclic_dependency` | 422 | Task `dependsOn` introduces a cycle in the Task DAG |
| `task_active` | 409 | spec edit or delete on an `InProgress` or terminal Task |
| `task_blocked` | 422 | attempt to start or complete a Task with incomplete upstream dependencies |
| `unclaimed_task` | 422 | attempt to complete a Task without a synthesized Claim citing it or missing required vars |
| `ungrounded_claim` | 422 | a Claim has no sources or cites a nonexistent object |
| `cyclic_claim` | 422 | Claim provenance edges introduce a cycle |
| `fabricated_capture` | 422 | a mind attempted to create a `captured` Claim (only task execution captures vars) |
