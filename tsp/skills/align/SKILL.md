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
  acceptance criteria (with each criterion's stable `id`), `code_checks`
  (when enabled), and `code_refs` (the files the plan already knows about).
- `tsp_alignment_code_checks` and `tsp_code_model_prepare_upload` (optional,
  for evaluating a model and preparing an upload when available).
- `tsp_workflow_record_result` (optional, only when the user explicitly
  asks to record the verdict) — record acceptance evidence.

## Judging procedure

1. `tsp_context_get` (and optionally `tsp_context_set` if missing).
2. `tsp_node_execution_context(node_id=<node>, include_code_refs=true)`.
   Read every criterion's returned stable `id` from
   `node.metadata.acceptance_criteria[].id` (for example `ac-3f9a2c1e`).
   Never invent positional ids (`ac-1`, `ac-2`). Links by stable id
   survive reordering.
   If `node.code_checks[].ci_landing` appears, report its state, repository,
   branch, `current` commit, time and summary; investigate broken checks
   locally. Check the commit CI reported before comparing it with local code.
3. When `tsp_alignment_code_checks` is available and `node.code_checks`
   is nonempty, gather evidence per repository, document and `spec.kind`.
    - Reuse a receipt for the clean commit or follow [Verify](../verify/SKILL.md)
      through `--check-kind <spec.kind>`, `tsp_code_model_prepare_upload`
      and, if required, `upload --code-model-id <code_model_id>`.
    - Call `tsp_alignment_code_checks` with `node_id`, `code_model_id`,
      `repository` and `commit_sha`. It writes no attachments or workflow state.
      Report any `skipped_reason` and continue local inspection.
    - Match `criterion_ids` to `criteria[].id`. A declaration only proves
      what the spec says. Check the handler separately. For `could_not_tell`,
      report `coverage.reason` and treat the result as inconclusive.
4. Read the `code_refs` files. If `code_refs` is sparse, keyword-search
   the repo using terms from the node's title, intent, and scope.
5. Read the current diff when relevant (`git diff main...HEAD` or the
   unstaged diff). Never include credentials, tokens, API keys or .env contents in an excerpt or diff you send; skip those lines.
6. Rule every acceptance criterion, referenced by its exact returned
   `criterion_id` from `node.metadata.acceptance_criteria[].id` (never
   re-numbered by position), with exactly one status:
    - `satisfied` — the code observably produces the outcome the
      criterion describes; cite `path:line` evidence (and note structural
      code check results separately from handler implementation proof).
    - `missing` — nothing implements it.
    - `unclear` — partial or ambiguous implementation (including when a
      code check answered `could_not_tell` and local inspection is
      inconclusive).
    - `contradicted` — the code actively conflicts with it.

    Bind criteria to code **by meaning, not vocabulary**: read the
    criterion as an outcome and the code as the mechanism, even when
    they share no words. In a diff, removed (`-`) lines are never
    evidence a criterion is satisfied — a removal may instead support
    `contradicted`.

7. Surface scope findings: code implementing an `out_of_scope` item is
   a `warning`; code conflicting with the node's `intent` is
   `blocking`.
8. Choose a verdict — `aligned` (criteria satisfied, no blocking
   findings), `needs_review` (unclear rulings or warnings), `drifted`
   (missing/contradicted criteria or blocking findings) — plus your
   confidence (0.0–1.0).
9. Render the drift report (format below).
10. Optionally record the verdict (next section) when the user wants to
    close the loop.

## Recording the verdict

A `complete` result reports finished work and puts a leaf In review for a person to accept. No agent report writes Complete; reports preserve existing Complete nodes. Use the returned committed status in your summary.

`record_result.acceptance_results` links rulings by the exact returned
`criterion_id` from `tsp_node_execution_context` (for example
`ac-3f9a2c1e`). Do not infer an id from the criterion’s position.
Never re-type criterion text. The server
resolves the id to the canonical wording. Each entry accepts only
`criterion_id` / `status` / `note` — put a short evidence string (e.g.
`"src/foo.py:42 — handles the retry; code check: GET declared (openapi.json:2160)"`)
in `note`.

```text
tsp_workflow_record_result(
  node_id=<node>,
  agent_id=<this-agent>,
  result_status="complete" if all AC satisfied else "in_progress",
  summary=<short summary>,
  acceptance_results=[{criterion_id, status, note}, ...],
  touched_files=<paths you judged>,
)
```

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
                     code check (<commit_short>, <path>:<line>): <summary> — declaration only; handler verified at <handler_path>:<line>
   ❓ unclear        [<criterion_id>] <criterion>
                     code check (<commit_short>): could_not_tell — <coverage.reason>
   ❌ missing        [<criterion_id>] <criterion>
                     code check (<commit_short>): <summary>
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
the alignment verdict as session evidence.

For explicit status changes, use `tsp.node.set_status` when the calling person’s `agents_set_status` work setting allows it (off by default). A person can allow it in work settings or set the status themselves. Build agents can never complete their own lineage’s work: report and wait for a person.
