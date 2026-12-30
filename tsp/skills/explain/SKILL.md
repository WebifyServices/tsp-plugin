---
name: explain
description: Explain a topic from a TSP plan, with the nodes that govern it, how they relate and where the gaps are. Triggers on "explain <topic>", "/tsp:explain", "what does the plan say about X", or any plan-orientation request.
---

# tsp:explain

Explain a topic of a TSP plan in one screen: a short answer, the nodes that
govern it, where they sit, how they relate and what the plan leaves open.

## Inputs

- `topic`: the question or topic string (required).
- `plan_id`: optional; found by the plan’s title.
- `max_results`: how many hits to search for (default 5).

## Tool sequence

Load these tools in one lookup. Send the first two one at a time: every later
call needs the `agent_id` and the `plan_id` they return. Skip either when you
have its answer. Ask when the plan is unclear.

```text
tsp_session_register(payload={"name":"Explain a topic"})
tsp_plans_list(payload={"agent_id":"<agent_id>"})
tsp_plan_semantic_search(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","query":"login","max_results":5})
tsp_node_execution_context(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>"})
```

Search for the topic. Then read the context of the best hit by its
`node.node_id`. It holds the ancestors, dependencies and dependents. Read
another hit only when the answer needs it, and send those calls together. Add
`tsp_edges_list` for other relationships. Explain reads no local files.

## Output format

```text
🧭 Explain: <topic>
   plan: <plan_id>

Short answer:
  <one-paragraph synthesis grounded in the top hits>

Governing nodes:
  - <node_id> — <title>  [<score>]
       intent: <intent>
       in-scope: <comma-separated>

Tree context:
  - <ancestor chain or parent>
  - <siblings if relevant>

Semantic relationships:
  - depends_on: <list>
  - relates_to: <list>

Open gaps / low-confidence areas:
  - <gap 1>
  - <gap 2>
```

## Blocking conditions

| Condition               | Skill behavior                                                                                 |
| ----------------------- | ---------------------------------------------------------------------------------------------- |
| No hits                 | Fall back to `tsp_nodes_search` with the same terms. Say no strong match found if still empty. |
| Only coarse parent hits | Explain at the parent level and list its children to inspect next.                             |
| Edges sparse            | Say relationship semantics are under-modeled and lean on tree context (parent + ancestors).    |

## State writes

This skill never writes plan state.
