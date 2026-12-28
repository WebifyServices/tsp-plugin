---
name: implement
description: Implement a TSP node and report the result. Use for "implement <node-id>" or "/tsp:implement".
---

# tsp:implement

Follow [Worker lifecycle](../../docs/application-sessions.md). Use the registered agent_id on every call. Resolve plan_id through tsp_context_get if omitted. Ask once if unset. Use tsp_context_set. Select attempt_id when several are bound. For hand-run work use tsp_work_begin, then tsp_workflow_record_result and one handoff note. For Build follow the live brief.

Use the TSP implement skill if installed. These live instructions take precedence. Check the repository against the work reference before editing. Stop on mismatch and confirm an unnamed checkout. Prepare the root with tsp_implement_prepare, then each assigned leaf with include_subtree false. Read its brief and record. Work in queue order. Follow unreported_ids and read any change request before editing. For a prepared Complete skip, report already_complete with outcome “Already complete.” and empty items.
Follow every part of agent_instructions in the work reference. They run widest first; where two conflict, the later, narrower one wins. Follow the brief even without the skill. Test each change. Use tsp_attempt_progress for milestones and proof and tsp_attempt_report once per leaf. Send agent_id, a fresh idempotency_key and the leaf basis on leaf writes. Reuse a key only for an identical retry. Include known locations. Explain any unexpected transition in status_outcomes. Leave review to the person. If only the person can settle something, ask with tsp_decision_raise when offered, finish what doesn’t depend on the answer, then end your turn. Prepare again after a break or refusal. Keep unfinished work open for Resume. Close with tsp_session_close when done.

Renew with tsp_session_renew about every two minutes. Read notices and pending answers. For changes_requested, make the changes and report those nodes again; requested_changes on renewal repeats what still stands. Hold or decline inherited blockers with tsp_work_blocker. Use tsp_decision_wait for an outstanding question. Stop writing if replaced.
For atomic_single_pass build from what the node says and report what you assumed where advisories name something missing. For subtree_sequential_leaves prepare each remaining leaf. Your own In review leaves count as finished. Retry deferred leaves after progress. Stop a pass that advances none. Explain blocked without starting blocked work. Never deliver an out-of-scope parent.
After combining and testing, the Swarm lead sends run_outcome on progress with a test_run for each command it ran on the combined code.
Give one fact per sentence. Record choices a person would notice. Show one actual name or format. State what works, what remains and who acts next. Use finished to request review and stuck when work cannot proceed. Never mark your own Build Complete. Summarize each result and its committed status. End hand-run work with tsp_work_end and its attempt_id.
