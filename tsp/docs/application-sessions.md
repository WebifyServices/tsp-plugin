# Worker sessions

Register once with `tsp_session_register`. Give a short task `name`. Include
`start_id` only when a copied prompt supplies it. For a TSP launch, use only
`tsp-launch` tools and send the name alone. If the launch sign-in is missing
or your assignment is absent, tell the person and stop. Never switch to the
ordinary plugin connection.

Registration returns `agent_id`, your name, `renew_after`, `expires_at` and
the `attempts` you hold. Send that `agent_id` on every later call. Helpers on
the same task share it. Independent agents register separately.

## Keep working after a break

Call `tsp_session_renew` with just `agent_id` by `renew_after`, including
during tests and waits. Other calls leave the deadline unchanged. After a
lapse, renew the same way to recover your default plan and remaining work.
Check the returned name, deadlines and `attempts` again. If the person stopped
or replaced you, stop work and tell them. Renewal cannot take it back.

## Choose which work a call belongs to

Use `tsp_context_set` to select a default plan, override it for one call with
`plan_id`, or clear it with `tsp_context_clear`.

For work you start yourself, call `tsp_work_begin` with kind and subject.
Save its `attempt_id`. A first write without a declaration opens ad hoc work.
To continue work another agent declared, once it has let go or lapsed, call
`tsp_work_begin` with only your `agent_id` and that `attempt_id`.
When holding several attempts, specify `attempt_id` on each write. For Verify,
use its attempt for both the work reference and evidence.

Record progress with `tsp_attempt_progress` and node results with
`tsp_attempt_report` or `tsp_workflow_record_result`. Leave the node list
blank when reporting a milestone for work you have already joined or declared.
Finished work goes to In review for a person to accept. A Build agent cannot
review or complete its own delivered work.

Leave a handoff note and call `tsp_work_end` when you finish one piece of work.
Call `tsp_session_close` with only `agent_id` when the worker is done using TSP. Closing the session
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
