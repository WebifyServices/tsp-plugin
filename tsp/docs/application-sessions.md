# Worker sessions

Register each independent worker with `tsp_session_register`. Give it a short
task name and include the credentials for any work it already holds. Use the
claim from a Build or Verify prompt when one is supplied. Subagents helping in
the same worker share its session.

Save the private session and recovery handles returned at registration. Send the
session handle with each tool call. Keep handles and work credentials out of
plan fields, notes, logs, commits, and public messages.

## Keep working after a break

Call `tsp_session_renew` by the time given in its response, usually about every
two minutes. Renew before long commands and while waiting for tests or CI.
Other planning calls leave the lease unchanged. Your live cursor goes quiet
when the lease expires and reappears when you recover and make a planning call.

If the session handle expires, use `tsp_session_resume` with the recovery
handle and use the new session handle it returns. To start with a fresh worker,
present your work credentials at registration. You can rejoin once the
earlier worker's lease has expired. If a person has continued the work with
another agent, use the new prompt they provide. If sign-in itself expires,
refresh your sign-in in the harness.

## Choose which work a call belongs to

Use `tsp_context_set` to select a default plan. You can select a different
plan for one call without changing that default. Use `tsp_context_clear` to
remove the default.

Use `tsp_work_begin` to declare what you are working on. Save the attempt ID and
credential it returns. To rejoin that work from a fresh session, pass both to
`tsp_work_begin`. When you already hold a person's claim, a declaration opens
child work within that claim's permissions. If you start writing before
declaring, TSP opens ad hoc work for the plan on the first write. Each renewal
lists the work you started, declared or ad hoc, with its credential; save it to
rejoin that work from a fresh session. When your session holds several
attempts, specify which attempt each write is for. When reviewing work with
Verify, use the Verify attempt ID to read its work reference and attach evidence.

Record progress with `tsp_attempt_progress` and node results with
`tsp_attempt_report` or `tsp_workflow_record_result`. Leave the node list
blank when reporting a milestone for work you have already joined or declared.
Finished work goes to In review for a person to accept. A Build agent cannot
review or complete its own delivered work.

Leave a handoff note and call `tsp_work_end` when you finish one piece of work.
Call `tsp_session_close` when the worker is done using TSP. Closing the session
ends its hold on all of its work.

## Handle blockers and answers

When an agent joins work or renews its session, it can see open blockers it
has yet to respond to and any unread answers. Ask it to hold a blocker that
still prevents progress. If it can proceed, ask it to decline the blocker
and explain why. Open blockers stay with the work when you switch agents.

An agent can wait on a question someone else raised. If the question already
has an answer, it can read the answer and continue. Answers stay with the work
while the agent is away. If you stopped the agent, resume it when you want it
to continue.
