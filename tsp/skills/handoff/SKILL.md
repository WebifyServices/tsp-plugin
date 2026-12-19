---
name: handoff
description: Close the loop on a coding session by writing status, touched files, blockers, next steps, and a free-text session note back to TSP. Triggers on "handoff", "/tsp:handoff", "wrap up", "finish session", "I'm done for the day", or any explicit end-of-session signal.
---

# tsp:handoff

First follow [Worker lifecycle](../../docs/application-sessions.md).

For a Build, follow [implement](../implement/SKILL.md). Prepare again and read
the record before writing. Skip accepted reports. Send proof through
`tsp_attempt_progress`. Send `tsp_attempt_report` only for a finished or stuck
leaf or a prepared Complete skip. Leave work in progress open for Resume.
Tell the person what remains. Stop here.

## Hand-run work

Summarize the session and leave one handoff note. Judge each active node
locally. Use the steps below only for non-Build work.

## Inputs

Collected from session state (the skill asks once when ambiguous):

- `agent_id`: the agent ID returned by registration.
- `plan_id`: from `tsp_context_get`.
- Active node IDs from the work that still needs a result. If the work has
  moved on to another agent, stop and tell the person.
- A free-text summary, optional `next_steps`, `blockers`, and
  `local_context`.

## Required MCP tools

- `tsp_context_get` — resolve session-scoped plan.
- `tsp_node_execution_context` (optional) — re-fetch a node's
  acceptance criteria when they aren't already in session context.
- `tsp_workflow_record_result` — result claim and node-status projection per active node.
- `tsp_session_note_create` — one free-text record covering the
  whole session and the affected node ids.

## Local filesystem responsibilities

The MCP server has no filesystem access. The harness:

1. Reads its own session log / commit history / git diff to compose
   the summary, files-changed list, and tests-run list.
2. Judges each active node's acceptance criteria against those
   artifacts locally: `satisfied` / `missing` / `unclear` /
   `contradicted` per criterion, bound by meaning rather than
   vocabulary, with removed diff lines never counting as evidence
   of `satisfied`.

## Tool sequence

1. `tsp_context_get` (ask once if the plan is unset).
2. Compose the local-state summary: touched files, tests run, diff
   state, active node ids, unresolved blockers and next steps.
3. For each active node: judge its acceptance criteria locally, then
   `tsp_workflow_record_result` with the status from the policy below,
   the criterion IDs returned by the plan and a fresh `idempotency_key`.
   Reuse the key only for an identical retry. Send your agent ID.
   Specify the attempt if you hold several.
4. Call `tsp_session_note_create` once for the nodes you worked on. Specify the
   attempt if you hold several.
5. Call `tsp_work_end` if you have finished this work. Close the worker session
   when you are done using TSP.
6. Show the final summary and the next command if someone needs to continue.

## Report-result policy

| Local state                                             | Result sent                                    |
| ------------------------------------------------------- | ---------------------------------------------- |
| All acceptance criteria satisfied AND tests pass        | `complete`                                     |
| Work started but AC incomplete, no external blocker     | `in_progress`                                  |
| Work cannot continue due to missing dependency/decision | `blocked`                                      |
| No reliable mapping between local state and a TSP node  | Skip `record_result`; create session note only |

The "no reliable mapping" row matters: if the agent worked on
something not governed by a node in its attempt scope, do NOT
update an unrelated node's status to fake loop closure. Create a
session note that explains the mismatch so the next session resolves
it.

## Output format

```text
🤝 Handoff complete
   plan: <plan_id>
   agent: <agent_id>
   nodes recorded:
     🔎 <node_id> — in_review
     🟡 <node_id> — in_progress
     🚫 <node_id> — blocked
   session note: <note_id> (tsp://...)
   next: <one-line next-recommended-action or "—">
```

When errors occurred during the loop, append:

```text
⚠️  <count> issue(s):
     - <node_id>: record_result failed: <reason>
```

## State writes

A `complete` result reports finished work and puts a leaf In review for a person to accept. No agent report writes Complete; reports preserve existing Complete nodes. Use the returned committed status in your summary.

For hand-run work, write each active node's `status` and workflow
state through `tsp_workflow_record_result`, and one session note
through `tsp_session_note_create`. The canvas reflects the session's
results as soon as they land.

The skill never creates, deletes, or restructures nodes.

For explicit status changes, `tsp_node_set_status` (also accepted as `tsp.node.set_status` over MCP) uses the calling person’s `agents_set_status` work setting (off by default). A refusal means a person must allow it in work settings or set the status themselves. Build agents can never complete nodes in their Build lineage, regardless of settings: report and wait for a person.

When joining or resuming work, read the open blockers and unread answers in
the session response. Use `tsp_work_blocker` to hold a blocker that still
prevents progress, or decline it with a reason. Use `tsp_decision_wait` to
wait on a question someone else raised or read its answer.
