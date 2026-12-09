---
name: verify
description: Check the work named in a Verify launch and attach evidence for each acceptance criterion.
---

# Verify

1. Register with the claim in your launch prompt using `tsp_session_register`. If the prompt already gives you a worker handle, use it. Save the attempt ID and both worker handles. Renew with `tsp_session_renew` while you work. If your session holds several attempts, pass the Verify attempt ID as `attempt_id` when reading the work reference or writing evidence.
2. Read the work reference with `tsp_work_reference_get`. Read each assigned node, its acceptance criteria, and the builder’s report. Use the exact commit in your prompt. For a copied prompt, open a detached worktree at that commit. For a paired launch, check the commit in the prepared worktree before starting. If you cannot check out the work, say what prevented you from verifying it.
3. Check each criterion against the code. Use `tsp_evidence_attach` on the node to record one verdict per criterion with its original text, the reason, how you checked it and what it rests on. Explain how the behavior works and judge whether each test supports the verdict. Include the commit you checked when known. Add notes, links, and test runs that support your verdicts. Reuse the same key and evidence if you retry a call.

| Kind                | What to include                                                                                                                                                                                                                                                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `criterion_verdict` | Give a reason and cite a test run, link or note by sibling ref or earlier attachment id in rests_on. Use read_code for source inspection, ran_existing_tests for tests already present when Verify began, ran_own_check for a check you wrote during Verify, or used_running_app for behavior you exercised in the running app. |
| `prose`             | Attach a non-empty Markdown observation.                                                                                                                                                                                                                                                                                        |
| `link`              | Attach a labeled HTTP or HTTPS reference.                                                                                                                                                                                                                                                                                       |
| `test_run`          | Attach the command and reported test outcome with the required tests_by field.                                                                                                                                                                                                                                                  |

Leave the code and node status as you found them. The person reviewing the evidence decides whether to accept the work or request changes.
