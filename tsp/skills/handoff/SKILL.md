---
name: handoff
description: Close the loop on a coding session by writing status, touched files, blockers, next steps, and a free-text session note back to TSP. Triggers on "handoff", "/tsp:handoff", "wrap up", "finish session", "I'm done for the day", or any explicit end-of-session signal.
---

# tsp:handoff

For a Build, follow [implement](../implement/SKILL.md). Prepare again and read
the record before writing. Skip accepted reports. Send proof through
`tsp_attempt_progress`. Send `tsp_attempt_report` only for a finished or stuck
leaf or a prepared Complete skip. Leave work in progress open for Resume.
Tell the person what remains. Stop here.

## Hand-run work

Report each node you worked on and leave one handoff note for the session. The
server reads no files, so take the facts from your session, the commits, the
diff and the tests. If the work has moved on to another agent, stop and tell
the person.

## Tool sequence

Load these tools in one lookup. If you have no `agent_id`, send the registration
alone: every other call, the list of plans too, needs the `agent_id` it returns.
Use the plan and the nodes you worked on. Ask once when they are unclear.

```text
tsp_session_register(payload={"name":"Hand off"})
tsp_node_execution_context(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>"})
tsp_workflow_record_result(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>","result_status":"in_progress","summary":"Login works. The wait after five wrong passwords is missing.","touched_files":["app/login.py"],"tests_run":["pytest: 11 passed"],"next_steps":["Add the wait, with a test."],"idempotency_key":"login-1"})
tsp_session_note_create(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_ids":["<node_id>"],"summary":"Login works except for the wait.","next_steps":["Add the wait, with a test."],"local_context":["The schema has no place for failed logins."]})
```

1. Read the criteria of each node unless you have them. Judge each one
   against the code: `satisfied`, `missing`, `unclear` or `contradicted`, by
   meaning rather than vocabulary. A removed diff line is no evidence of
   `satisfied`.
2. In one message, send one result per node: the status from the policy below,
   `acceptance_results` with the `criterion_id` the plan returned, a `status`
   and a `note` for each criterion, and a fresh `idempotency_key`. Reuse a key
   only for an identical retry. Add `blockers` when something holds the work up.
3. In the next message, send one note for all the nodes. Specify `attempt_id`
   if you hold several.
4. If you have finished this work, send `tsp_work_end` with the `attempt_id`
   once the note is saved. Ending the work first refuses the note. Call
   `tsp_session_close` when you are done using TSP.
5. Show the final summary and the next command if someone needs to continue.
   Never say that no question waits for the person: these calls don't show it.

## Report-result policy

| Local state                                            | Result sent                                    |
| ------------------------------------------------------ | ---------------------------------------------- |
| All acceptance criteria satisfied AND tests pass       | `complete`                                     |
| Done, and only waits for a merge, release or approval  | `complete`                                     |
| Work started but AC incomplete, no external blocker    | `in_progress`                                  |
| You are stuck: a missing dependency or decision        | `blocked`                                      |
| No reliable mapping between local state and a TSP node | Skip `record_result`; create session note only |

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
     🚫 <node_id> — stuck
   session note: <note_id>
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

For explicit status changes, `tsp_node_set_status` uses the calling person’s `agents_set_status` work setting (off by default). Where a person lets agents choose, taking a way needs no setting, unless one forbids it. A refusal means a person must allow it in work settings or set the status themselves. Build agents can never complete nodes in their Build lineage, regardless of settings: report and wait for a person.

When joining or resuming work, read the open blockers and unread answers in
the session response. Use `tsp_work_blocker` to hold a blocker that still
prevents progress, or decline it with a reason. Use `tsp_decision_wait` to
wait on a question someone else raised or read its answer.
