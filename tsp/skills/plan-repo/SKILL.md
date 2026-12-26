---
name: plan-repo
description: Author a faithful TSP plan of an existing repository from its code - nodes from its units and modules, edges from its real dependencies. Triggers on "plan this repo", "map this codebase in TSP", "import my repository into TSP", or "/tsp:plan-repo".
argument-hint: "[path inside the repository]"
---

# tsp:plan-repo

First follow [Worker lifecycle](../../docs/application-sessions.md).

Plan the repository as built, with one owning node per part. Read code locally and send only the
plan to TSP. Before step 6, follow [plan-author](../plan-author/SKILL.md)'s "Node contract" and
"Edges are exceptional" sections.

**Nothing comes from a name.** Ground every title, intent, scope phrase, criterion and edge note
in a body, caller, test or README you opened. Where evidence is thin, describe only observable
behavior and list the node as "inferred".

## Required MCP tools

`tsp_context_get/set`, `tsp_plan_create`, `tsp_nodes_create`, `tsp_node_update`,
`tsp_edge_create/delete`, `tsp_edges_list`, `tsp_tree_summary`. Never `tsp_node_generate`.

## What becomes what

- **Root**: the system and its top-level source folders. Exclude vendored and generated code,
  fixtures and unread code by whole path or glob (`src/**/*.generated.ts`).
- **First level**: one node per declared unit (workspace package, deployed app or service,
  published library, CLI). For a single unit, the root is that unit and its parts go here.
- **Below**: one node per cohesive module or folder group. Classes and functions are never nodes.
  Name the public ones in their owner's in-scope.
- **Atomic**: a node whose only possible children are HOWs (single functions, one file per endpoint
  of the same kind). Mark it `atomic: true` and stop.
- **Not nodes**: tests, CI, build scripts, docs, third-party libraries and services. Tests ground
  acceptance criteria. The adapter that wraps a service is the node; name the service in its scope.

Edges, from what the code does:

- A imports or calls B's public surface, in another branch: `uses` A to B; the note names the
  module, function, endpoint, event or type.
- A implements an interface, protocol, abstract base or port B defines: `implements` A to B; the
  note names the interface.
- A is built from B's output (generated client, codegen, compiled schema): `depends_on` A to B; the
  note names the artifact.
- Code or docs mark A deprecated in favor of B, both present: `supersedes` B to A.
- No edge for imports inside one node or between parent and child, standard library, third party,
  tests, or a module's own re-exports.

Runtime use is `uses`, never `depends_on`. Never author `relates_to` or `conflicts_with`. If the
server refuses a `depends_on` as a cycle, it was a `uses`.

## Steps

```text
1. Scope. The target is the repository root, or the path the person gave.
   tsp_context_get. Planning a path under an existing plan: find the node
   that owns it and plan beneath it (skip tsp_plan_create in step 7).
2. Survey, read-only. List the tracked source files and their folders.
   Read every manifest (package.json, workspace files, pyproject.toml,
   go.mod, Cargo.toml, deploy config) and the READMEs.
   Record declared units, exclusions, and source-file counts per folder.
3. Dependencies. Grep the import statements of each unit and top
   folder. Tabulate cross-folder imports: importer folder, imported
   folder, count (a statement counts once per module it imports,
   never per name), and the main symbols that cross.
   Follow references/typed-edges.md. List each typed edge with its file and line.
4. Tree. Level 1 = the declared units, or with only one unit, its
   parts. A unit's node owns its whole folder (`packages/client/`),
   never a list of its files; the root's exclusions remove generated
   code. For each node you decompose,
   name the candidate axes (feature, layer, data domain, the folder
   layout), count from step 3 the imports that would cross between
   siblings under each, and pick the fewest; on a tie, the folder
   layout. One axis per level. Stop at the grain above. Budget about
   150 nodes: past it, stop at the units, leave them non-atomic with
   full contracts, and note which to deepen in a later run.
5. Show the person levels 1 and 2, paths and split axes.
   Write only after they approve or waive review.
6. Contracts, from the code you read, for every node:
   - intent: what this part does, 1-2 sentences. A module nothing
     imports says so.
   - in_scope: noun phrases ending in their paths in backticks, e.g.
     "Request parsing (`src/parser/`)". A folder ends in "/" and claims
     all under it: never "except" or "other than"; list the remaining
     folders and files instead. Every path must exist.
   - out_of_scope: never empty; each entry is the exact title of the
     node that owns what a reader would wrongly assume is here.
   - acceptance_criteria: behavior the code provides today, each
     traceable to a test or an entry point you read.
   - rationale on parents: the axis chosen and the runner-up, in words.
   - kind, workstream; atomic on leaves. No issue or ticket numbers.
7. Write the tree. tsp_plan_create with the root, then
   tsp_context_set. tsp_plan_create takes no acceptance criteria: set the
   root's with tsp_node_update. Use tsp_nodes_create for one subtree
   per batch (at most 100 nodes). A refused batch writes nothing: only
   then send validate_only=true to read all errors.
   No edges in these batches.
   Set status to complete at creation for leaves whose contracts describe
   verified, working code (use root.status for a leaf root). Omit status
   for stubs, unfinished or inferred code, and parents, even if children
   come in a later batch. Parents roll up from children and dependencies.
8. Edges. From the step 3 table, at the grain of the finished tree,
   apply the table above and plan-author's gates: cross-branch only,
   never to an ancestor, one per node pair, no transitive echoes,
   attached at the most specific level where it holds. Each note names
   the importing file and the module it imports, or the endpoint it
   calls (`POST /api/events`). Rank the
   node pairs by imports crossing either way, summed: the heaviest
   tenth each get an edge, even into a shared helper node and even when
   another path implies it.
   Every typed edge from step 3 gets its edge too, at the most specific node pair, outside that ranking.
   Mutual imports between two nodes: re-cut the tree first; if the cut
   is right, one edge in the dominant direction. Create each survivor
   with tsp_edge_create.
9. Boundary pass. Read every node's out_of_scope. An entry that is not
   an exact title in this plan (root excepted) is a bug: fix it with
   tsp_node_update.
10. Coverage pass. Every source folder from step 2 that is not excluded
   falls under some node's paths, every file in a unit's folder
   (config included) falls under that unit's node, and no file falls under two nodes
   unless one is the other's ancestor. Check every path you wrote
   exists. Fix with tsp_node_update.
11. Self-review. tsp_tree_summary: edges well below nodes, no parent
   with a lone child. tsp_edges_list: every edge passes step 8.
   Delete what fails with tsp_edge_delete.
12. Report to the person the plan title and ID, node and edge counts,
    which leaves were marked built from code evidence, and which were
    left to compute because their code was stubbed, unfinished, or
    inferred. Explain that parents roll up. List inferred nodes and subtrees to deepen.
```

## Blocking conditions

- No readable source, or the path holds no code: say so; create nothing.
- Two axes tie and the layout is mixed: ask the person which to use before writing.
- Plan, node cap or tier error: show the server's error; narrow the path, never the contract quality.
- A batch fails validation: fix every listed error and validate again; never drop nodes to pass.

## State writes

Write plans, nodes, and edges with initial status stated by the agent where specified in step 7.
Later changes require `tsp_node_set_status` and the person's "agents set status"
setting. Skip later status and attempt writes.
