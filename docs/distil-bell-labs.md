# Distil: the Bell Labs operating structure

Source: Jon Gertner, *The Idea Factory* (2012), pinned in `bell.json` by URL and sha256. Use is cite-only; the book is never vendored.
Every `[cite:<id>]` resolves to `bell.json#/cites/id`: a chapter, a 1-based line in the markitdown plaintext, and a phrase that must appear on that line. `tests/test_sources.py` checks this against the pinned plaintext.

```sh
mkdir -p source && curl -L -o source/idea.pdf "$(jq -r .source.url bell.json)"
sha256sum source/idea.pdf                         # == .source.sha256
uvx --from 'markitdown[pdf]==0.1.9' markitdown source/idea.pdf > source/idea.md
sha256sum source/idea.md                          # == .source.plaintext.sha256
uv run pytest tests/test_sources.py
```

## Primitives, most general first

The order minimises loss of generality (WET-133): the top rows hold for any invention fleet; the lower rows are Bell-specific mechanisms.
"Enforced by" names the kind, controller or refusal code that makes the principle a rule instead of advice.

| # | Primitive | Bell Labs | Enforced by |
|---|-----------|-----------|-------------|
| 1 | **Invention is not innovation.** An invention becomes an innovation only after a long transformation into something in widespread use, and that takes many groups, not one person. | [cite:magic.innovation] [cite:magic.many] [cite:intro.things] | `Invention` phases `Proposed → Accepted → Developed → Released`; each phase is a different controller. |
| 2 | **Three departments in series.** Research is the reservoir of new knowledge; systems engineering decides what to integrate; development builds it. | [cite:formula.reservoir] [cite:formula.chain] | `Case.spec.department`; `systems` then `develop` then `release`. |
| 3 | **Begin from a definite need.** Needs are economic, operational, cultural or military. | [cite:formula.need] [cite:formula.economic] [cite:formula.operational] [cite:formula.cultural] [cite:formula.military] | `Need.spec.source`; an invention must cite an open Need (`unneeded`). |
| 4 | **Every innovation demands more inventions.** | [cite:formula.demands] | An invention releases only if `spec.opens` creates new derived Needs (`closed_loop`). This keeps the loop running. |
| 5 | **The systems gate.** Is it possible, plausible, necessary and economical? | [cite:formula.gates] | `systems` controller: `status.gate`; refusals `implausible`, `unneeded`, `uneconomical`. |
| 6 | **Kelly's rule: better, or cheaper, or both.** | [cite:silicon.rule] | `develop`: every candidate replicate beats every baseline replicate on the metric by `Mission.spec.deltaMin` (better), or costs strictly less without being worse on average (cheaper). Otherwise the invention is `Refuted`. |
| 7 | **Development demands perfection.** | [cite:silicon.mistakes] | Replicated checks in a network-blocked sandbox. A crash makes the invention `Inconclusive`, and terminal phases are never retried in place. |
| 8 | **Circumscribed freedom.** Research roams freely within a directed mission; too much freedom is horrible; applied work focuses the mind. | [cite:echoes.circumscribed] [cite:formula.roam] [cite:instigator.freedom] [cite:formula.focus] [cite:formula.markets] | `Mission` is the namespace; `Member.spec.freedom` must lie in `[0.1, 0.9]`, and only `genius` may go to 1.0 (`too_free`). |
| 9 | **Interdisciplinary groups on a common case.** | [cite:solid.groups] [cite:solid.case] | `Group` admission needs two or more disciplines and both theory and experiment (`monodisciplinary`). All work is billed to a `Case` (`unbilled`, `case_closed`). |
| 10 | **Stable money, long horizons, termination without damnation.** Researchers do not raise funds; work runs for years; a project can end without harming the researcher. | [cite:formula.money] [cite:formula.horizon] [cite:echoes.funds] [cite:echoes.years] [cite:echoes.terminate] | `Case.spec.budget` is granted up front. `fund` closes cases on budget or horizon; members become `Unassigned` and keep their `standing`. |
| 11 | **Proximity and corridors.** Long halls, modular rooms and chance encounters across groups. | [cite:formula.proximity] [cite:solid.corridor] [cite:solid.modules] [cite:formula.organism] | `Corridor` pairs Active members from different groups each turn, using a seeded, deterministic shuffle. Each pair sees the other's memos. |
| 12 | **Ask the person who wrote the book; experts may not turn you away.** | [cite:formula.book] [cite:formula.noturn] | `ask` creates an `Encounter`. The expert must answer next turn, or the turn is refused with `turned_away` and the question stays open. |
| 13 | **Instigators connect people with ideas; others build.** | [cite:instigator.role] [cite:instigator.should] | Role `instigator` may write memos and ask, but `Invention` creation is refused with `instigator_builds`. |
| 14 | **Technical assistants keep practical lore.** | [cite:formula.tas] | Role `assistant`, mode `practice`, and `lore` memos that the college teaches. |
| 15 | **The lab teaches itself (Kelly College).** | [cite:formula.college] | `Course` refreshes `status.lessons` every `period` turns. Lessons go into every member's context. |
| 16 | **Technically competent management.** | [cite:echoes.management] | `Mission.spec.steward` names an accountable human. This is not automated. |
| 17 | **Ask users about the whole experience, not the feature.** | [cite:futures.asked] | `Need.spec.user` names whose experience the need is about, and derived needs carry it forward. |
| 18 | **Insulate researchers from the business, but stay part of it.** | [cite:system.isolate] [cite:intro.ict] | Minds see the mission, needs and memos, never ops. The reconciler alone talks to the API. |
| 19 | **Diffuse what you make.** The 1956 consent decree made existing patents royalty-free. This was imposed on AT&T, not chosen. | [cite:empire.licence] | `Mission.spec.licence` defaults to `royalty-free` and is stamped on each release. |
| 20 | **Do not face the future with eyes on the past.** | [cite:instigator.past] | Derived needs come from what was just released, not from the original backlog. |

Not enforced: **critical mass** [cite:formula.mass]. Group size and the number of Missions are deployment choices, so the API does not police them.

## One turn

```
staff → fund → corridor → think (every Active member, billed) → systems → develop → release → college → tally
```

`think` is the only step that calls a model. Every other step is deterministic, so a turn can be replayed from the watch log, given the minds' outputs.
