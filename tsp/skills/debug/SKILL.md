---
name: debug
description: Identify which TSP nodes likely govern a failing path from a stack trace, error message, or test failure. Triggers on "debug <stack-trace>", "/tsp:debug", "which node owns this failure", or any incident-investigation request.
---

# tsp:debug

Find the TSP nodes that likely govern a failing path, with debug steps the
person can take next. The server reads no files, so send it the error and its
frames. It matches their paths and symbols against node text, recorded code
references and relationships. When no frame parses, it searches the plan for
the words of the error.

## Inputs

- `error_text`: the error message or test failure (required).
- `stack_frames`: a list of stack-frame strings (optional but
  recommended).
- `related_artifacts`: file excerpts the harness already has open
  that may relate to the failure (optional).
- `plan_id`: optional; found by the plan’s title.

## Local files

Copy the error, up to 40k characters, and each stack frame's line as printed: a
frame in other words may not be matched. You may add excerpts of files the
frames name, 20 at most. Leave out credentials, tokens, API keys and .env
contents.

## Tool sequence

Load these tools in one lookup. Send the first two one at a time: every later
call needs the `agent_id` and the `plan_id` they return. Skip either when you
have its answer. Ask when the plan is unclear.

```text
tsp_session_register(payload={"name":"Find a failure"})
tsp_plans_list(payload={"agent_id":"<agent_id>"})
tsp_debug_map(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","error_text":"KeyError: 'email'","stack_frames":["File \"app/login.py\", line 12, in login"],"related_artifacts":[{"path":"app/login.py","content_excerpt":"email = body['email']"}]})
tsp_node_execution_context(payload={"agent_id":"<agent_id>","plan_id":"<plan_id>","node_id":"<node_id>"})
```

Read the context of the top candidate when its criteria help. Then render the
candidates with rationale, likely failure mode and debug steps.

## Output format

```text
🐞 Debug map for: <one-line error summary>
   plan: <plan_id>

Candidates (top <N>):
  1. <node_id> — <title>  [confidence <0.0-1.0>]
       rationale: <one-line>
       likely failure mode: <hint or "—">
       suggested debug steps:
         - <step 1>
         - <step 2>
  ...

Related contracts:
  - <edge_id>: <from> -> <to> (<type>)

Suggested commands:
  - /tsp:align <node-id>
  - /tsp:impact <path>
```

## Blocking conditions

| Condition                      | Skill behavior                                                        |
| ------------------------------ | --------------------------------------------------------------------- |
| No stack frames                | Search over the error text via keyword matching against node text.    |
| No code refs                   | Use path terms and node titles via keyword.                           |
| Frames present but unparseable | Service warns; falls back to error-text keyword search automatically. |
| Multiple equally likely nodes  | Return read order based on dependency direction and edge types.       |

## State writes

This skill never writes plan state. It surfaces information; the user
or `/tsp:implement` writes status separately.
