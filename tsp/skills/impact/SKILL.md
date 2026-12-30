---
name: impact
description: Reverse-map a file or diff to the TSP nodes that govern it. Triggers on "impact <path>", "/tsp:impact", "what nodes does this change affect", before-refactor or before-review intent.
---

# tsp:impact

List the TSP nodes that likely govern a file or a diff, with the scope that
applies and the risks of touching it. Use it before a refactor, a review or a
merge.

Ranking draws on three sources, strongest first:

1. Paths from earlier attempt reports (`recorded_code_ref`, `0.90`).
2. Keyword overlap with node text (`keyword_match`, up to `0.60`).
3. One-hop `depends_on` neighbors (`edge_neighbor`, `0.35`).

With no recorded paths, say that confidence is lower.

## Inputs

- `path`: the file path, if known.
- `diff`: a unified diff, such as the output of `git diff` (bounded at 40k
  chars). TSP reads the files, definitions and changed lines out of it, so a
  diff alone is enough.
- `symbols`: explicit symbols / function names (optional).
- `mode`: `pre_refactor` / `pre_review` / `general` (default).
- `plan_id`: optional; found by the plan’s title.

## Tool sequence

Load these tools in one lookup. Send the first two one at a time: every later
call needs the `agent_id` and the `plan_id` they return. Skip either when you
have its answer. Ask when the plan is unclear.

```text
tsp_session_register(payload={"name":"Check a change"})
tsp_plans_list(payload={"agent_id":"<agent_id>"})
tsp_impact_map(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","artifacts":[{"diff_excerpt":"<git diff output>"}]})
tsp_node_execution_context(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>"})
```

Send a diff on its own. For a file, send
`{"path":"app/login.py","content_excerpt":"def login(): ...","symbols":["login"]}`
instead. The limits are 20 artifacts, 20k characters of content each and 40k
of diff. Leave out credentials, tokens, API keys and .env contents. Add `mode`
for a refactor or a review. Read the context of the top candidate when its
criteria help. When the change breaks a rule the plan states, search for that
rule with `tsp_nodes_search`, since other nodes may state it too. Then render the candidates with rationale, scope and risks.

## Output format

```text
🎯 Impact map for <path or "current diff">
   plan: <plan_id>

Candidates (top <N>):
  1. <node_id> — <title>  [<relation>, confidence <0.0-1.0>]
       rationale: <one-line rationale>
       in-scope: <comma-separated scope items or "—">
       risks: <comma-separated risks or "—">
  ...

Dependency neighbors:
  - <edge_id>: <from> -> <to> (<type>)

Suggested checks:
  - /tsp:align <node-id>
  - /tsp:impact current diff
```

For empty results, the skill surfaces the warning verbatim and
recommends a `tsp_nodes_search` query built from the artifact's path
and symbol terms.

## Blocking conditions

| Condition                          | Skill behavior                                                                                               |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| No code refs recorded anywhere     | Explain that keyword and dependency matches have lower confidence and may turn up nothing.                   |
| Artifact exceeds 20k content cap   | Trim to the function bodies and import lines; fall back to symbols-only if still over.                       |
| No candidates                      | Show the warning verbatim and ask the user to identify the governing node manually, then offer to record it. |
| Multiple equally likely candidates | Render all of them in rank order; pick the top one for the optional execution-context enrichment.            |

## State writes

This skill never writes plan state. It surfaces information; the user
or `/tsp:implement` writes status separately.
