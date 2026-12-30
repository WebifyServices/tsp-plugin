---
name: next-actionable
description: Recommend the next TSP node to work on, ranked by downstream critical path. Triggers on "next", "/tsp:next-actionable", "what should I work on", "what's the next thing to ship", or queue/todo questions about the plan.
---

# tsp:next-actionable

Recommend the leaf to build next, with alternates. The server ranks the leaves
a session can start now by the downstream work they unlock, whoever wrote them.
A leaf whose providers are unfinished still counts, even if its delivery status
reads Blocked: their contracts supply the terms. Complete and In review nodes
stay out.

## Inputs

- `plan_id`: optional; found by the plan’s title.
- `workstream`: optional filter for backend / frontend / etc.
- `include_in_progress`: include nodes currently `in_progress` in
  the candidate set (default false).
- `include_non_atomic`: include parents too (default false).
- `max_results`: top-N cap (default 5, max 25).

## Tool sequence

Load these tools in one lookup. Send the first two one at a time: every later
call needs the `agent_id` and the `plan_id` they return. Skip either when you
have its answer. Ask when the plan is unclear.

```text
tsp_session_register(payload={"name":"What to build next"})
tsp_plans_list(payload={"agent_id":"<agent_id>"})
tsp_plan_next_actionable(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>"})
tsp_node_execution_context(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>"})
```

Send a filter from Inputs only when the person asks for one. Read the context
of `primary.node.node_id`. If there is no primary, skip it and say why. Nothing
else is needed. Never say that no question waits for the person: these calls
don't show it.

## Output format

```text
📋 Next actionable
   plan: <plan_id>

▶ Primary:
  <node_id> — <title>
     critical path: <length>
     status: <status>
     intent: <intent>
     in-scope: <comma-separated>
     recommended: /tsp:implement <node_id>

Alternates:
  2. <node_id> — <title>  [cpl=<n>, status=<s>]
  3. <node_id> — <title>  [cpl=<n>, status=<s>]
  ...

Excluded counts:
  - complete: <n>
  - in_review: <n>
  - in_progress: <n>
  - parent: <n>
  - undecided: <n>
  - workstream_mismatch: <n>
```

## Blocking conditions

| Condition                | Skill behavior                                                                                                                                                                                                                                                                      |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| No candidates            | Show excluded_counts so the user can see why; recommend relaxing filters or accepting what the AI proposed.                                                                                                                                                                         |
| Dependency cycle warning | Server raises `DEPENDENCY_CYCLE_DETECTED`; render involved node ids and recommend repairing the DAG.                                                                                                                                                                                |
| Sparse statuses          | `tsp_plan_next_actionable` ranks by critical path. Status only breaks a tie, `ready` before `draft`, so a `draft` leaf that unlocks more work comes first. Surface the lower-confidence `draft` rows as alternates (not the primary) when the top of the list is a draft candidate. |

## State writes

This skill never writes plan state. It surfaces recommendations; the
user (or `/tsp:implement`) starts work separately.
