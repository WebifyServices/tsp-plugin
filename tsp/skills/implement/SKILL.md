---
name: implement
description: Implement a TSP node and report the result. Use for "implement <node-id>" or "/tsp:implement".
---

# tsp:implement

First follow [Worker lifecycle](../../docs/application-sessions.md).

TSP is the source of truth. Stop on `blocked` or `needs_refinement`.

## Inputs

- `node_id`: required TSP node.
- `plan_id`: defaults to the plan set with `tsp_context_set`.
- `agent_id`: use the ID from registration on every call.

## Required MCP tools

- `tsp_context_get` — resolve session-scoped plan default.
- `tsp_implement_prepare` — build the brief and routing decision.
- `tsp_attempt_progress` — record a short milestone with a fresh idempotency key.
- `tsp_workflow_record_result` — record each node's result on the caller's attempt,
  including its summary, touched files, checks, tests, `git_branch`,
  `commit_sha` and `pull_request_url`. It also updates the node-status projection.
- `tsp_attempt_report` — report several repositories using `locations`, each with
  `repository` (`host/owner/name` or remote URL), `branch`, `head_sha` and/or `pr_url`.
- `tsp_session_renew` — renew every ~2 minutes while coding or testing
  ([worker sessions](../../docs/application-sessions.md#keep-working-after-a-break)).
- `tsp_session_note_create` — exactly one per implementation session,
  after the last `record_result`, written as `handoff` writes it.

## Tool sequence

```text
1. tsp_context_get
   - If no plan_id passed and no context set, ask the user once and
     call tsp_context_set so subsequent reads use it.
2. tsp_implement_prepare(node_id=<node>, include_subtree=true)
3. For a bound Build, report every completed_leaf_ids entry on the same
   attempt before acting on routing. Call tsp_workflow_record_result with
   node_id, agent_id, result_status="complete", and
   summary="Already complete." Omit files, checks, and tests. Use a stable
   key for that leaf on this attempt. Hand-run sessions use the IDs to summarize.
4. Branch on routing:
   - already_complete   -> tell the person the selected work was already done.
                           Finish the Build worker lifecycle and stop.
   - blocked            -> show blockers and stop.
   - needs_refinement   -> show missing prerequisites and stop.
   - atomic_single_pass -> run the atomic flow.
   - subtree_sequential_leaves -> run the non-atomic flow.
```

For each leaf, follow the code check guidance in its `tsp_implement_prepare` brief when present.

### Atomic flow

```text
1. Keep the brief in context.
   Report milestones with tsp_attempt_progress(milestone=<short line>,
                                               idempotency_key=<fresh key>).
   Pass node_ids only as State writes says.
2. Read referenced files; make edits using harness tools.
3. Run tests covering the change.
4. tsp_workflow_record_result(
     node_id=<node>, agent_id=<agent>,
     result_status="complete" if AC satisfied and tests pass else
                   "in_progress" or "blocked",
     summary=<one-paragraph summary>,
     touched_files=<edited paths>,
     acceptance_results=[{criterion_id: <returned_id>, status: ...}, ...],
     tests_run=<test ids or commands>,
     blockers=<external blockers>,
     next_steps=<follow-ups for the next session>,
   )
   # Use returned criterion IDs, never criterion text or positions.
   # Read the committed status in new_status and the explanation in transition_note.
   # Use this call to report work you already did.
5. tsp_session_note_create(agent_id=<agent>, node_ids=<every
   node recorded>, ...) once, after record_result: the note `handoff`
   step 4 defines (../handoff/SKILL.md, ../../docs/skill-behavior-spec.md):
   what was done, decisions taken with the person, what is next.
```

### Non-atomic flow

```text
For each leaf in leaf_queue (in order):
  1. tsp_implement_prepare(node_id=<leaf>, include_subtree=false).
  2. If the leaf is now Complete, skip its implementation and, for a
     bound Build, report it as above. Continue to the next leaf.
     Otherwise, if it routes to blocked / needs_refinement, stop and
     surface why.
  3. Report each milestone with tsp_attempt_progress(
       milestone=<short line>, idempotency_key=<fresh key>).
     Pass node_ids only as State writes says.
  4. Implement the leaf locally; run leaf-relevant tests.
  5. tsp_workflow_record_result(node_id=<leaf>, agent_id=<agent>, ...).

After the last leaf, rerun `tsp_implement_prepare` on the parent. For a bound
Build, report any newly completed leaves still unreported. Report on the parent
only when it is inside your scope. Otherwise summarize leaf results and leave the rollup to TSP.
For an in-scope parent, decide:
  - If parent acceptance criteria are now satisfied:
      tsp_workflow_record_result(node_id=<parent>, result_status="complete", ...).
  - Otherwise:
      tsp_workflow_record_result(node_id=<parent>, result_status="in_progress", ...)
      and call out unfinished AC.
Then step 5 of the atomic flow, once for the whole run.
```

## Blocking conditions

- Routing `blocked`: render the blockers (ids, titles, statuses) and stop; start nothing.
- `incomplete_dependencies`: follow the brief's Incomplete Dependencies section.
- Routing `needs_refinement`: show the missing prerequisites; recommend plan-side refinement first.
- Work through `leaf_queue` in order. On Continue, check which leaves still need reports.
- Atomic node with sparse code refs: proceed, flag lower confidence, and search the repo for likely files.
- Without acceptance criteria, build from its intent and scope, send `acceptance_results` empty, and say in the summary how you judged it done.

## Output format

```text
✅ atomic_single_pass reported — In review
   node: <node_id> — <title>
   touched: <count> files
   tests: <count> run, <count> passed
   AC: <satisfied>/<total>
   next: <one-line summary or "—">
```

Summarize each leaf and the parent status for non-atomic work.
For blocked/needs_refinement, show the brief and missing prerequisites.

## State writes

Use the Build attempt in `attempts`. If starting work yourself, declare it
with `tsp_work_begin` and save the returned `attempt_id`. The first write opens ad hoc work when you
have yet to declare or join work. If your session holds several attempts,
specify which attempt each progress call, report, and session note belongs to.
Leave the node list blank on milestone calls for work you have already joined
or declared.

Record finished work for a person to accept in In review. Reports preserve
Complete. Use the returned status and reuse the same key if you retry a report.
A Build agent reports its own work and leaves judgment and completion to a
person or an independent agent.

Read the dependency diff before calling `tsp.node.answer_dependency_check`.
Prefer `updated` with an edit. A person decides the proposal.

When joining or resuming work, read the open blockers and unread answers in
the session response. Use `tsp_work_blocker` to hold a blocker that still
prevents progress, or decline it with a reason. Use `tsp_decision_wait` to
wait on a question someone else raised or read its answer.

Attempts overlap without locking nodes. Continue fences the old agent. Finish
with one session note. Use `tsp_work_end` when that work is done and
`tsp_session_close` when the worker shuts down.
