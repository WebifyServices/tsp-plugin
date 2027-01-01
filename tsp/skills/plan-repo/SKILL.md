---
name: plan-repo
description: Author a faithful TSP plan of an existing repository from its code - nodes from its units and modules, edges from its real dependencies. Triggers on "plan this repo", "map this codebase in TSP", "import my repository into TSP", or "/tsp:plan-repo".
argument-hint: "[path] [overview | full] [ask first]"
allowed-tools: Bash(grep *) Read(/${CLAUDE_PLUGIN_ROOT}/**) mcp__plugin_tsp_tsp__tsp_session_* mcp__plugin_tsp_tsp__tsp_context_* mcp__plugin_tsp_tsp__tsp_plans_list mcp__plugin_tsp_tsp__tsp_plan_create mcp__plugin_tsp_tsp__tsp_nodes_* mcp__plugin_tsp_tsp__tsp_node_get mcp__plugin_tsp_tsp__tsp_node_update mcp__plugin_tsp_tsp__tsp_edge* mcp__plugin_tsp_tsp__tsp_tree_summary mcp__plugin_tsp_tsp__tsp_subtree_get mcp__plugin_tsp_tsp__tsp_decision_raise mcp__plugin_tsp_tsp__tsp_work_end
---

# tsp:plan-repo

First follow [Worker lifecycle](../../docs/application-sessions.md).

Plan the repository as built, one owning node per part. Read code locally; send only the plan to
TSP. Before step 6, follow [plan-author](../plan-author/SKILL.md)'s "Node contract" and
"Edges are exceptional" sections.

**Nothing comes from a name.** Ground every title, intent, scope phrase, criterion and edge note
in a body, caller, test or README you opened. Where evidence is thin, describe only observable
behavior and leave the node open.

**Only read, and never stop for a permission.** Use your own search and read tools. In a shell,
send one command or pipe per call, at the code's root: `git ls-files`, `grep`, `cat`, `sort`,
`uniq`, `wc`, every path and glob in single quotes. All else waits for the person: `git grep`, `cd`,
`awk`, `sed`, `echo`, `;`, loops, variables, `{a,b}`, backticks. Run none of its code, install
nothing, write no file or script. Tell helpers the same.

## How far

Plan the whole repository and ask nothing on the way: the person may have left. They can add:

- a path: only what is under it.
- `overview`: the first level only.
- `full`: down to the grain below, past step 4's budget.
- `ask first`: wait at step 5.

## What becomes what

- **Root**: the system and its top-level source folders. Exclude vendored and generated code,
  fixtures and unread code by whole path or glob (`src/**/*.generated.ts`).
- **First level**: one node per declared unit (workspace package, deployed app or service,
  published library, CLI). Examples, demos and templates share one node. A single unit is the
  root, and so is one that holds nearly all the code: its parts go here, beside the small units.
- **Below**: one node per cohesive module or folder group. Classes and functions are never nodes.
  Name the public ones in their owner's in-scope.
- **Atomic**: a node whose only possible children are HOWs (single functions, one file per endpoint
  of the same kind). Mark it `atomic: true`.
- **Not nodes**: tests, CI, build scripts, docs, third-party libraries and services. The adapter
  that wraps a service is the node; name the service in its scope.

Edges: [typed-edges](references/typed-edges.md) says which type is which.

## Steps

```text
1. Scope. tsp_context_get. Planning a path under an existing plan: find the node that owns it and plan beneath it
  (skip tsp_plan_create).
2. Survey. List the tracked source files, counted per folder. Read every manifest, workspace file, deploy config
  and README. Then write the root at once (step 7). Until step 6, keep the list references/worth-telling.md asks
  for.
3. Dependencies. Grep the import statements of each unit and top folder. Tabulate cross-folder imports: importer,
  imported, count (once per module, never per name), and the main symbols that cross. Follow
  references/typed-edges.md: list each typed edge with file and line.
4. Tree. Level 1 = the declared units. With only one, or one that holds nearly all the code, its parts and the
  others, never the unit itself. A unit's node owns its whole folder, not a list of files. For each node you
  decompose, name the candidate axes (feature, layer, data domain, the folder layout), count from step 3 the
  imports that would cross between siblings under each, and pick the fewest; on a tie, the folder layout, or
  features where that is mixed. One axis per level. Stop at the grain above. When you would group the parts of
  level 1 to explain them to somebody, those groups are level 1. Budget 30 nodes, root included: one person reads
  the whole plan, and you read the code of every node you write. Spend them where the project does its own work;
  storage, shared helpers and deployment get one each. Where the budget ends, leave the node non-atomic with a
  full contract, and note it as a place you stopped. If the units alone exceed it, stop at the folders that hold
  them.
5. With `ask first`, show levels 1 and 2, paths and split axes, and wait for a yes. Then write level 1 at once,
  before you read deeper or send helpers: the person watches the plan grow. Only a leaf you have not read waits
  for a later batch.
6. Contracts, from the code you read. Write each subtree once its nodes have:
  - intent: what this part does, 1-2 sentences, then what your list proved about it. A module nothing imports says
    so.
  - in_scope: noun phrases ending in their paths in backticks, e.g. "Request parsing (`src/parser/`)". A folder
    ends in "/" and claims all under it: never "except", "other than" or `{a,b}`; name each path or glob.
  - out_of_scope: never empty; each entry is the exact title of the node that owns what a reader would wrongly
    assume is here.
  - acceptance_criteria: behavior the code provides today, each traceable to a test or entry point you read.
  - rationale on parents: the axis chosen and the runner-up.
  - kind, workstream; atomic on leaves. No issue or ticket numbers.
7. Writing. tsp_plan_create with the root. Set its rationale and acceptance criteria with tsp_node_update after
  step 4. tsp_nodes_create takes one subtree per batch (up to 20 nodes), without edges. Send each before you read
  on. A refused batch writes nothing: only then send validate_only=true. Set status to complete at creation, never
  later, for leaves that work as far as you read them (root.status for a leaf root), or they read as work to do.
  Omit it for stubs, broken, unfinished or inferred code, and parents: they roll up. An open leaf's rationale says
  why; having skimmed it is no reason.
8. Edges, in one message (tsp_edge_create). From the step 3 table, at the grain of the finished tree, apply
  plan-author's gates: cross-branch only, never to an ancestor, one per node pair, no transitive echoes, at the
  most specific level where it holds. Each note names an importing file by path and the module it imports or
  endpoint it calls. Rank the node pairs by imports crossing either way: the heaviest tenth each get an edge, even
  into a shared helper or where another path implies it. Every typed edge from step 3 gets one too. Pick well
  fewer edges than nodes before writing. Mutual imports: re-cut the tree first; else one edge, the dominant way.
9. Check: one full tsp_subtree_get. An out_of_scope entry that is no exact title in this plan (root excepted), a
  parent with a lone child and an edge that step 8 rules out are bugs.
10. Coverage, locally. Every source file not excluded, a unit's config included, falls under one node's paths, and
  under two only where one is the other's ancestor. Every path you wrote exists.
11. Fix these in one message: tsp_node_update with code_must_change=false, tsp_edge_delete.
12. Report, in under 150 words, without a table. First the three strongest your list proved, each the plain
  sentence, then its file and line, opened again now; the rest stand in the plan. No guesses. Then the plan's
  link, level 1 in one sentence, which leaves are open, what you only skimmed, and where you stopped, with the
  path to run this on next.
13. Then any `repository_line` offer.
```

## Blocking conditions

- No code to read: say so; create nothing.
- Plan, node cap or tier error: show it; narrow the path, never the contracts.
- A batch fails validation: fix every listed error; never drop nodes to pass.
- Never `tsp_node_generate`.
