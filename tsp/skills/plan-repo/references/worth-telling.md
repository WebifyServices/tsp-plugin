# What the code lets happen

People who know this project should still learn something from its plan. While you read, keep a list of what the code lets happen to a person, their data or their money that they wouldn't expect.

## Where it hides

- An action that says it worked whatever happened: an error caught and dropped, a result nobody reads, a job marked done in `finally`.
- A check that notices a problem, then goes on.
- A value the client sends that decides money, access or ownership.
- A link, token or key that works for longer, or more often, than its reader thinks.
- One fact kept in two places, with only one of them written.
- Work marked done before it is done, so a crash loses it.
- A way in that leads nowhere: a link to `#`, a button or route nothing answers.
- A feature that does nothing, and says nothing, when a setting is missing.
- A wait or a limit a person runs into.

## Prove it, or drop it

A false sentence about somebody's code is worse than none. For each entry:

1. Open the line that does it.
2. Follow it forward: what the caller does next, and what the person sees.
3. Look for what stops it: an earlier check, middleware, a decorator, a base class, a database constraint, a default setting. Search for each by name. If you find one, drop the entry.
4. If it holds only under a condition, put the condition in the sentence ("With no mail server set, ..."). If it depends on something you can't read here, drop it: a guess goes neither into the plan nor into your answer.

Two proven entries are worth more than five likely ones. When nothing survives, say so.

## Say it

One plain sentence a person could repeat to somebody who has never seen the code. Say who, then what happens to them. Use the present tense, no names from the code, no "may", "might" or "could", no judgment and no advice. "Any", "all", "never" and "always" need their own proof: a service outside the code can set a limit you don't see, so say only what you saw.

## Put it where it is seen

- It is the last sentence of the intent of the lowest node that owns the line. If that node is written already, add it with `tsp_node_update`. Keep at most five in a plan, the ones that cost a person most.
- That node's `rationale` names the file and says in one sentence what the code does there.
- When the code breaks its own promise (a label, a message, a test), leave the node open and add the promise to its acceptance criteria. You can't reopen a node you created as complete, so finish this list for a node before you write it. When the code only does less than one would think, the node can still be complete.
- Never write the fault itself as an acceptance criterion: a criterion says what should hold.
