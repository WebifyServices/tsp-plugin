# Worker sessions

## Reach TSP in few turns

1. **Look up a whole job at once.** Load every TSP tool you expect to need in one lookup.
2. **Send calls together.** Calls that don't feed each other go in one message: all
   the reads, then all the changes.
3. **Read once.** One read of the tree with `detail: "full"` holds every node's text,
   status and criteria. Read a node again only when it may have changed.

## Register

Register once with `tsp_session_register` and wait for its answer. Give a
short task `name`. Include `start_id` only when a copied prompt supplies it.
For a TSP launch, use only `tsp-launch` tools and send the name alone. If the
launch sign-in is missing or your assignment is absent, tell the person and
stop. Never switch to the ordinary plugin connection.

Registration returns `agent_id`, your name, `renew_after`, `expires_at` and
the `attempts` you hold. Send that `agent_id` on every later call that takes one.

Each Swarm helper registers under the parent start for its own `agent_id`. Never pass yours.
Send `parent_start`, `child_node_id` and `foundation` with the helper’s name.

## Keep working after a break

Any call keeps your session alive. After a long silence, your next call picks up
where you were. Another agent can take your work after about five silent
minutes. If the person stopped you or a call says `work_no_longer_yours`, stop
that work and tell the person.

To stay visible while you wait and make no other call, send `tsp_session_renew`
with just `agent_id` by `renew_after`.

## Choose which work a call belongs to

Use `tsp_context_set` to select a default plan, override it for one call with
`plan_id`, or clear it with `tsp_context_clear`.

To edit a plan, just write. Your first write starts its own work, so skip
`tsp_work_begin`. To change a rule that several nodes state, read the plan once in
full, find every node that states it, and send all the updates in one message.
Judge the text yourself where a plain swap of words won't do.

Call `tsp_work_begin` to declare work on nodes before you start it. Send kind
`tsp/build` to implement them in code, `tsp/stress-test` to look for edge cases
and failures, `tsp/decompose` to break a node into child nodes, or `tsp/diagram`
to draw what they describe. Send the nodes as subject:
`{"kind": "node_scope", "root_node_id": "<node id>", "node_ids": ["<node id>"]}`.
Save the `attempt_id` it returns.

To continue work another agent declared, once it has let go or lapsed, call
`tsp_work_begin` with only your `agent_id` and that `attempt_id`.
When holding several attempts, specify `attempt_id` on each write. For Verify,
use its attempt for both the work reference and evidence.

For Build, follow [implement](../skills/implement/SKILL.md). Send proof with
`tsp_attempt_progress`. Omit `node_ids` on joined work. Send one
`tsp_attempt_report` per prepared leaf. Leave unfinished work open for Resume.
A person reviews finished work.

For hand-run work, send `tsp_workflow_record_result` per node.
Leave one handoff note. Call `tsp_work_end` with that work's `attempt_id` when it ends.
Call `tsp_session_close` with only `agent_id` when the worker is done using TSP. Closing the session
ends its hold on all of its work.

## Ask what only the person can settle

A request usually leaves something open. Before you finish, read the person's words once more, phrase
by phrase. Every part they named without saying what it is, such as "richer answers and more ways to
pay", is a choice of its own. Sort each open choice:

- **You can settle it.** The request, the plan or the code answers it, one answer is plainly
  sensible, or changing it later costs little: an edge case, a retry, a limit, a format. Settle it,
  and say what you chose in your last message.
- **Only the person can.** Nothing you can read answers it, and the answer changes what gets built:
  what to offer, a price they left out, who may do it, which of two rules in the plan holds, what a
  part they named should be. Ask it on the plan with `tsp_decision_raise`. Offer the likely answers,
  recommend one, and give each the changes it makes to the plan. For a value you can't guess, let
  them write it.
- **Nobody has to answer it now.** Write it in the node as a plain fact.

One question holds one choice. Where the person could settle one part and leave the other open, ask
two: a choice folded into another question's options gets no answer of its own. Ask what this request
needs. A gap elsewhere in the plan is one line in your last message. When everything is settled, ask
nothing.

Ask as soon as the nodes it concerns exist, in the same message as other calls, and finish everything
that doesn't depend on the answer. When people already spoke of the same work, nobody is asked yet:
the reply shows what they said. If that leaves your question open, send it again as the reply says.

Ask each question in one place, the plan, even while you talk with the person. There it waits for
them, reaches everybody on the plan, and its answer stays with the node. A node, a table cell and
chat call nobody. In your last message, say once which questions wait on the plan. If you are about
to write there that this work still lacks something from them, raise it first.

## Check a changed dependency

Read the change with `tsp_node_get`. Use its `upstream_revision` when
answering with `tsp_node_answer_dependency_check`. Choose `still_fits`
only after checking the contract.

## Handle blockers and answers

When an agent joins work or comes back to it, it can see open blockers it
has yet to respond to and any unread answers. Ask it to hold a blocker that
still prevents progress. If it can proceed, ask it to decline the blocker
and explain why. Open blockers stay with the work when you switch agents.

An agent can wait on a question someone else raised. If the question already
has an answer, it can read the answer and continue. Answers stay with the work
while the agent is away. If you stopped the agent, resume it when you want it
to continue.

When you answer an open question while you talk to your agent, the agent can
record your answer in TSP with your exact words. The question then shows what
you said and which agent recorded it, and you can take it back with **Reopen**.
If you or your workspace ask to confirm answers from chat, the question stays
open until you press **Confirm**.
