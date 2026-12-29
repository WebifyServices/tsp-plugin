---
name: next-actionable
description: Recommend the next TSP node to work on, ranked by downstream critical path. Triggers on "next", "/tsp:next-actionable", "what should I work on", "what's the next thing to ship", or queue/todo questions about the plan.
---

# tsp:next-actionable

First follow [Worker lifecycle](../../docs/application-sessions.md).

The queue / todo capability for a TSP plan. Looks at the dependency
DAG, status of each node, and downstream critical-path length, then
recommends what a coding agent should pick up next. Bounded results,
O(V+E) server-side; never returns the whole plan in one shot.

## Capability

`next-actionable` — list the top N leaves a session can start now,
whoever wrote them. Unfinished providers supply contract terms, even if delivery status
reads Blocked. Complete and In review nodes stay out. Rank by downstream
work unlocked and return one recommendation plus alternates.

## Inputs

- `plan_id`: optional; found by the plan’s title.
- `workstream`: optional filter for backend / frontend / etc.
- `include_in_progress`: include nodes currently `in_progress` in
  the candidate set (default false).
- `include_non_atomic`: include parents too (default false).
- `max_results`: top-N cap (default 5, max 25).

## Required MCP tools

- `tsp_session_register` — one agent for the session.
- `tsp_plans_list` — find the plan the person means.
- `tsp_plan_next_actionable` — the recommendation tool.
- `tsp_node_execution_context` — enrich the primary recommendation
  with intent, blockers, and code refs so the user can decide
  immediately.

## Local filesystem responsibilities

None. Recommendations are computed entirely from plan state.

## Tool sequence

Load these four tools in one lookup. Nothing else is needed. Send a filter from
Inputs only when the person asks for one.

```text
1. tsp_session_register(name="What to build next")
2. tsp_plans_list()   # skip it when you know the plan; ask if unclear
3. tsp_plan_next_actionable(plan_id=<plan>)
4. tsp_node_execution_context(plan_id=<plan>, node_id=primary.node.node_id)
5. Render the recommendation.
```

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
