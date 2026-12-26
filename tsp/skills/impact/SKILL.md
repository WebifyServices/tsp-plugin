---
name: impact
description: Reverse-map a file or diff to the TSP nodes that govern it. Triggers on "impact <path>", "/tsp:impact", "what nodes does this change affect", before-refactor or before-review intent.
---

# tsp:impact

First follow [Worker lifecycle](../../docs/application-sessions.md).

Reverse-map code artifacts (files, diffs, symbols) to TSP nodes via
`tsp_impact_map`. Useful before refactors, during review, and before
merging work that might cross semantic boundaries.

Ranking draws on three sources, strongest first:

1. Paths from earlier attempt reports (`recorded_code_ref`,
   `0.90`).
2. Keyword overlap with node text (`keyword_match`, up to `0.60`).
3. One-hop `depends_on` neighbors (`edge_neighbor`, `0.35`).

Cold-start results with no recorded code refs are lower-confidence and
lean on keyword + edge traversal.

## Capability

`impact <path>` — given a file path (or diff, or set of symbols), list
the TSP nodes most likely to govern that code, ranked by confidence,
with the in-scope items that apply and the risks of touching them.

## Inputs

- `path`: the file path, if known.
- `diff`: a unified diff, such as the output of `git diff` (bounded at 40k
  chars). TSP reads the files, definitions and changed lines out of it, so a
  diff alone is enough.
- `symbols`: explicit symbols / function names (optional).
- `mode`: `pre_refactor` / `pre_review` / `general` (default).
- `plan_id`: optional; defaults to session context.

## Required MCP tools

- `tsp_context_get` — resolve session context.
- `tsp_impact_map` — the reverse mapping.
- `tsp_node_execution_context` (optional) — fetch full intent and
  acceptance criteria for the top candidate so the harness can render
  them inline.

## Local filesystem responsibilities

The harness:

1. Reads the file at `path` (or the diff for the current branch) and
   captures a bounded excerpt.
2. Optionally extracts symbols (function / class names) using its own
   parser or simple regex.
3. Sends only bounded content to MCP: 20 artifacts max, 20k content
   chars per artifact, 40k diff chars.

## Tool sequence

```text
1. tsp_context_get
2. (Optional) Local: read the file or capture the diff; extract symbols. Never include credentials, tokens, API keys or .env contents in an excerpt or diff you send; skip those lines.
3. tsp_impact_map(
     plan_id=<plan>,  # optional once tsp_context_set has run
     # One of the two: a diff on its own, or files with their excerpts and symbols.
     artifacts=[CodeArtifactSpec(diff_excerpt=<git diff output>)],
     artifacts=[CodeArtifactSpec(path=..., content_excerpt=..., symbols=...)],
     mode=<pre_refactor|pre_review|general>,
     max_candidates=10,
     include_dependency_neighbors=true,
   )
4. (Optional, top candidate): tsp_node_execution_context(node_id=<top_node_id>)
5. Render the candidate list with rationale, governing scope, and risks.
```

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
