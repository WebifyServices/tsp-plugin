---
name: verify
description: Check the work named in a Verify launch and attach evidence for each acceptance criterion.
---

# Verify

1. Reuse your registration or call `tsp_session_register` with a short name. Add `start_id` only from a copied prompt. A launch uses only `tsp-launch`. If its sign-in or Verify assignment is missing, tell the person and stop. Use `agent_id` on every later call and the Verify `attempt_id` from `attempts` for the reference and evidence. Any call keeps you active and brings you back after a pause. Use `tsp_session_renew` only to wait without one. Stop if replaced.
2. Read every node in `tsp_work_reference_get`, beyond the prompt preview. Use its frozen criteria and judged report. Check the paired worktree’s actual commit. For copies and other commits, use temporary detached worktrees, one per repository and full revision. Remove them afterward. Without a commit, inspect the named artifact or behavior and record the environment, date and missing version. If you can’t open some work, say what prevented you and continue with the rest.
3. Check each criterion against the code. Use `tsp_evidence_attach` on the node to record one verdict per criterion with its original text, the reason, how you checked it and what it rests on. Explain how the behavior works and judge whether each test supports the verdict. For each node send only the keys you inspected from its `location_keys` in `checked`, or a unique full `head_sha`. Use a distinct retry key per batch. With no criteria, check intent and scope and record observations. Try interactions where versions meet. Report checked and unchecked nodes separately. Add notes, links, and test runs that support your verdicts. Reuse the same key and evidence if you retry a call.

## Evidence

| Kind                | What to include                                                                                                                                                                                                                                                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `criterion_verdict` | Give a reason and cite a test run, link or note by sibling ref or earlier attachment id in rests_on. Use read_code for source inspection, ran_existing_tests for tests already present when Verify began, ran_own_check for a check you wrote during Verify, or used_running_app for behavior you exercised in the running app. |
| `prose`             | Attach a non-empty Markdown observation.                                                                                                                                                                                                                                                                                        |
| `link`              | Attach a labeled HTTP or HTTPS reference.                                                                                                                                                                                                                                                                                       |
| `test_run`          | Attach one command a person can run, never a script, and the reported test outcome with the required tests_by field. Say what else you ran in a note.                                                                                                                                                                           |

Leave the code and node status as you found them. The person reviewing the evidence decides whether to accept the work or request changes. Then any `repository_line` offer.
