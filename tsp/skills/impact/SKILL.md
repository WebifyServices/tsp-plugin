---
name: impact
description: Reverse-map a file or diff to the TSP nodes that govern it. Triggers on "impact <path>", "/tsp:impact", "what nodes does this change affect", before-refactor or before-review intent.
---

# tsp:impact

First follow [Worker lifecycle](../../docs/application-sessions.md).

Reverse-map code artifacts (files, diffs, symbols, or changed OpenAPI
operations with a code model receipt) to TSP nodes via `tsp_impact_map`.
Useful before refactors, during review, and before merging work that
might cross semantic boundaries.

Ranking draws on four sources, strongest first:

1. Exact code check bindings (`code_check_binding`, confidence `0.95`)
   match the operation’s `document_path`, `method` and `path` against a
   plan receipt. A check that specifies a repository must also match it.
2. Paths previously recorded by `record_result` (`recorded_code_ref`,
   `0.90`).
3. Keyword overlap with node text (`keyword_match`, up to `0.60`).
4. One-hop `depends_on` neighbors (`edge_neighbor`, `0.35`).

File-only inputs keep the file, keyword, and edge-neighbor ranking
unchanged. Cold-start results with no code checks or recorded code refs
are lower-confidence and lean on keyword + edge traversal.

## Capability

`impact <path>` — given a file path (or diff, or set of symbols), list
the TSP nodes most likely to govern that code, ranked by confidence,
with the in-scope items that apply and the risks of touching them.

## Inputs

- `path`: the file path, if known. For a diff, extract paths, symbols or a changed
  operation to match. A diff excerpt alone produces no matches.
- `diff`: a unified diff (optional; bounded at 40k chars).
- `symbols`: explicit symbols / function names (optional).
- `operation`: optional changed OpenAPI operation (`repository`,
  `document_path`, `method`, `path`, `code_model_id`, `change` in
  `added` / `modified` / `removed`, and `base_code_model_id` for
  removals). Removals resolve against the base receipt where the
  operation was declared.
- `mode`: `pre_refactor` / `pre_review` / `general` (default).
- `plan_id`: optional; defaults to session context.

## Required MCP tools

- `tsp_context_get` — resolve session context.
- `tsp_impact_map` — the reverse mapping.
- `tsp_code_model_prepare_upload` (optional, when extracting a code model
  receipt for a changed OpenAPI operation).
- `tsp_node_execution_context` (optional) — fetch full intent and
  acceptance criteria for the top candidate so the harness can render
  them inline.

## Local filesystem responsibilities

The harness:

1. Reads the file at `path` (or the diff for the current branch) and
   captures a bounded excerpt.
2. When the change adds, modifies, or removes an OpenAPI operation and
   code checks are enabled, identifies `(repository, document_path,
method, path)` and resolves a plan code model receipt for that
   document (using the **base commit's receipt** in `base_code_model_id`
   when an operation is removed, since it is gone from the head spec).
3. Optionally extracts symbols (function / class names) using its own
   parser or simple regex.
4. Sends only bounded content to MCP: 20 artifacts max, 20k content
   chars per artifact, 40k diff chars.

## Tool sequence

```text
1. tsp_context_get
2. (Optional) Local: read the file or capture the diff; extract symbols. Never include credentials, tokens, API keys or .env contents in an excerpt or diff you send; skip those lines.
   For a changed OpenAPI operation, reuse a current plan receipt or follow the Verify extraction and upload steps with --check-kind tsp/openapi-operation@1. If prepare returns upload_required, pass its code_model_id to the helper with --code-model-id and send the same file. For a removal, use the base commit receipt as base_code_model_id.
3. tsp_impact_map(
     plan_id=<plan>,  # optional once tsp_context_set has run
     artifacts=[
       CodeArtifactSpec(
         path=...,
         content_excerpt=...,
         symbols=...,
         operation=ChangedOperationSpec(  # optional, for changed OpenAPI operations
           repository=...,
           document_path="openapi.json",
           method="GET",
           path="/api/v1/...",
           code_model_id=<receipt-id>,
           change="modified",
         ),
       )
     ],
     mode=<pre_refactor|pre_review|general>,
     max_candidates=10,
     include_dependency_neighbors=true,
   )
4. (Optional, top candidate): tsp_node_execution_context(node_id=<top_node_id>)
5. Render the candidate list with rationale (citing the matching declaration and linked criterion ids when present), governing scope, and risks.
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
| No code refs or matching checks    | Explain that keyword and dependency matches have lower confidence and may turn up nothing.                   |
| Artifact exceeds 20k content cap   | Trim to the function bodies and import lines; fall back to symbols-only if still over.                       |
| No candidates                      | Show the warning verbatim and ask the user to identify the governing node manually, then offer to record it. |
| Multiple equally likely candidates | Render all of them in rank order; pick the top one for the optional execution-context enrichment.            |

## State writes

This skill never writes plan state. It surfaces information; the user
or `/tsp:implement` writes status separately.
