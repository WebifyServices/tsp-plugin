---
name: align
description: Detect drift between code and a TSP node's intent, scope, and acceptance criteria. Triggers on "align <node-id>", "/tsp:align", "check alignment", "is this code aligned with the plan", or any drift-detection request.
---

# tsp:align

First follow [Worker lifecycle](../../docs/application-sessions.md).

Judge each criterion against local code. Read files in your agent.
Use MCP reads for context. Never invoke a metered operation. The
`tsp_alignment_assess` keyword check cannot establish semantic alignment.

## Inputs

- `node_id`: the TSP node to align against (required).
- `plan_id`: optional; defaults to session context.
- `strictness`: `low` / `normal` / `high` (default `normal`). Higher
  strictness means reading more candidate files and always including
  the diff in what you weigh.

## Required MCP tools

- `tsp_context_get` — resolve session context.
- `tsp_node_execution_context` — fetch the node's intent, scope,
  acceptance criteria (with each criterion's stable `id`) and
  `code_refs` (the files the plan already knows about).
- `tsp_workflow_record_result` (optional, only when the user explicitly
  asks to record a non-Build verdict) — record acceptance evidence.

## Judging procedure

1. `tsp_context_get` (and optionally `tsp_context_set` if missing).
2. `tsp_node_execution_context(node_id=<node>, include_code_refs=true)`.
   Read every criterion's returned stable `id` from
   `node.metadata.acceptance_criteria[].id` (for example `ac-3f9a2c1e`).
   Never invent positional ids (`ac-1`, `ac-2`). Links by stable id
   survive reordering.
3. Read the `code_refs` files. If `code_refs` is sparse, keyword-search
   the repo using terms from the node's title, intent, and scope.
4. Read the current diff when relevant (`git diff main...HEAD` or the
   unstaged diff). Never include credentials, tokens, API keys or .env contents in an excerpt or diff you send; skip those lines.
5. Rule every acceptance criterion, referenced by its exact returned
   `criterion_id` from `node.metadata.acceptance_criteria[].id` (never
   re-numbered by position), with exactly one status:
    - `satisfied` — the code observably produces the outcome the
      criterion describes; cite `path:line` evidence.
    - `missing` — nothing implements it.
    - `unclear` — partial or ambiguous implementation.
    - `contradicted` — the code actively conflicts with it.

    Bind criteria to code **by meaning, not vocabulary**: read the
    criterion as an outcome and the code as the mechanism, even when
    they share no words. In a diff, removed (`-`) lines are never
    evidence a criterion is satisfied — a removal may instead support
    `contradicted`.

6. Surface scope findings: code implementing an `out_of_scope` item is
   a `warning`; code conflicting with the node's `intent` is
   `blocking`.
7. Choose a verdict — `aligned` (criteria satisfied, no blocking
   findings), `needs_review` (unclear rulings or warnings), `drifted`
   (missing/contradicted criteria or blocking findings) — plus your
   confidence (0.0–1.0).
8. Render the drift report (format below).
9. Optionally record the verdict (next section) when the user wants to
   close the loop.

## Recording the verdict

Only record a verdict when asked. For a Build, return findings to the
builder. The builder cites progress evidence in a `criterion_judgment`
on the prepared leaf’s `tsp_attempt_report`. An alignment check alone
does not deliver a leaf.

For non-Build work, use `tsp_workflow_record_result`. Copy the exact
criterion IDs from `tsp_node_execution_context`. Use `complete` for
finished work and `in_progress` for work underway. Show the committed status.

## Drift report rendering

Render the assessment as a section-structured summary the user can
scan in one screen. Lead with verdict + confidence; then per-finding
detail; then per-criterion status.

```text
🧭 Alignment: <verdict> (confidence <0.0-1.0>)
   plan: <plan_id>
   node: <node_id> — <title>

Findings:
   ⚠️  warning  out_of_scope   <path> implements out-of-scope item '<...>'.
       evidence: <path>:<line range>
       recommendation: <if any>

Acceptance criteria:
   ✅ satisfied      [<criterion_id>] <criterion>
   ❓ unclear        [<criterion_id>] <criterion>
   ❌ missing        [<criterion_id>] <criterion>
   🚫 contradicted   [<criterion_id>] <criterion>
```

For drifted verdicts, append a recommendation:

```text
Next: run /tsp:implement <node-id> to bring the code back in line, or
edit the plan to update the affected scope/acceptance criteria.
```

## Blocking conditions

| Condition                               | Skill behavior                                                                                           |
| --------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Missing acceptance criteria on the node | Say alignment can only compare intent/scope; confidence is low; recommend plan refinement.               |
| No likely files found                   | Ask the user for the relevant files, or fall back to repo keyword search using node title + scope terms. |
| Very large surface (many files)         | Prioritize `code_refs` and diff-touched files; say which files you did not read.                         |

## State writes

This skill never writes plan state on its own. It only writes via
`tsp_workflow_record_result` when the user explicitly asks to record
the alignment verdict as session evidence outside a Build.

For explicit status changes, use `tsp_node_set_status` when the calling person’s `agents_set_status` work setting allows it (off by default). A person can allow it in work settings or set the status themselves. Build agents can never complete their own lineage’s work: report and wait for a person.
