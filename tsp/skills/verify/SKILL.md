---
name: verify
description: Check the work named in a Verify launch and attach evidence for each acceptance criterion.
---

# Verify

1. Redeem the claim in your launch prompt with `tsp.session.register`. If the prompt already gives you a worker handle, use it. Keep that session for the whole review and renew it with `tsp.session.renew` while you work. Never register a second session. If you lose access, stop and tell the person who launched Verify.
2. Read the work reference with `tsp.work_reference.get`. Read each assigned node, its acceptance criteria, and the builder’s report. Check out the reported commit for each repository. If the report gives a branch or pull request, record the commit you actually checked. If you cannot check out the work, say what prevented you from verifying it.
3. Check each criterion against the code. Use `tsp.evidence.attach` on the node to record one verdict per criterion with its original text, the reason, how you checked it and what it rests on. Explain how the behavior works and judge whether each test supports the verdict. Include the commit you checked when known. Add notes, links, and test runs that support your verdicts. Reuse the same key and evidence if you retry a call.

| Kind                | What to include                                                                                                                                                                                                                                                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `criterion_verdict` | Give a reason and cite a test run, link or note by sibling ref or earlier attachment id in rests_on. Use read_code for source inspection, ran_existing_tests for tests already present when Verify began, ran_own_check for a check you wrote during Verify, or used_running_app for behavior you exercised in the running app. |
| `prose`             | Attach a non-empty Markdown observation.                                                                                                                                                                                                                                                                                        |
| `link`              | Attach a labeled HTTP or HTTPS reference.                                                                                                                                                                                                                                                                                       |
| `test_run`          | Attach the command and reported test outcome with the required tests_by field.                                                                                                                                                                                                                                                  |

Leave the code and node status as you found them. The person reviewing the evidence decides whether to accept the work or request changes.
