---
name: next-actionable
description: Recommend the next TSP node to work on, ranked by downstream critical path and dependency readiness. Triggers on "next", "/tsp:next-actionable", "what should I work on", "what's the next thing to ship", or queue/todo questions about the plan.
---

# tsp:next-actionable

First follow [Worker lifecycle](../../docs/application-sessions.md).

The queue / todo capability for a TSP plan. Looks at the dependency
DAG, status of each node, and downstream critical-path length, then
recommends what a coding agent should pick up next. Bounded results,
O(V+E) server-side; never returns the whole plan in one shot.

## Capability

`next-actionable` — list the top N atomic leaves a session can start
right now (every predecessor satisfies the plan’s dependency gate, and status is
not complete/in_review/blocked),
ranked by how much work they unlock downstream. Returns one primary
recommendation plus alternates. The gate defaults to Complete; a plan set to
`at_in_review` also treats In review predecessors as satisfied.

## Inputs

- `plan_id`: optional; defaults to session context.
- `workstream`: optional filter for backend / frontend / etc.
- `include_in_progress`: include nodes currently `in_progress` in
  the candidate set (default false).
- `include_non_atomic`: include non-atomic nodes (default false).
- `max_results`: top-N cap (default 5, max 25).

## Required MCP tools

- `tsp_context_get` — resolve session-scoped plan.
- `tsp_plan_next_actionable` — the recommendation tool.
- `tsp_node_execution_context` — enrich the primary recommendation
  with intent, blockers, and code refs so the user can decide
  immediately.

## Local filesystem responsibilities

None. Recommendations are computed entirely from plan state.

## Tool sequence

```text
1. tsp_context_get
2. tsp_plan_next_actionable(
     plan_id=<plan>, workstream=<filter or null>,
     include_in_progress=false, include_non_atomic=false,
     max_results=<N>,
   )
   # plan_id may be omitted once tsp_context_set has run — the session
   # default fills it in; an explicit plan_id wins.
3. For the primary recommendation:
   # `primary.node` is a NodeRef; pass its node_id as the flat
   # `node_id` field.
   tsp_node_execution_context(
       plan_id=<plan>,
       node_id=primary.node.node_id,
       include_dependencies=true,
       include_code_refs=true,
   )
4. Render the recommendation.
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
  - non_atomic: <n>
  - has_incomplete_predecessor: <n>
  - workstream_mismatch: <n>
```

## Blocking conditions

| Condition                | Skill behavior                                                                                                                                                                                                                                                                                    |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| No candidates            | Show excluded_counts so the user can see why; recommend relaxing filters or refining the plan.                                                                                                                                                                                                    |
| Dependency cycle warning | Server raises `DEPENDENCY_CYCLE_DETECTED`; render involved node ids and recommend repairing the DAG.                                                                                                                                                                                              |
| Sparse statuses          | `tsp_plan_next_actionable` ranks `ready` candidates ahead of `draft` and may return `draft` entries in the tail when `max_results` exceeds the number of `ready` leaves. Surface the lower-confidence `draft` rows as alternates (not the primary) when the top of the list is a draft candidate. |

## State writes

This skill never writes plan state. It surfaces recommendations; the
user (or `/tsp:implement`) starts work separately, which writes
`Node.status` through `record_start`.
