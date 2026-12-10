# Long, delegated or background work

## Keep the thread across breaks

- Treat the ledger as the record of progress. After a break, a compacted conversation or a new session, run `list` and then `status` before anything else, and continue from the first requirement that is not verified.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py list
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py status --repo ~/workspace/<project>
```

- Keep work the ledger shows as verified unless new evidence says it is wrong. Redoing it wastes the run, and undoing it can break what the user already accepted.

- Split large work into units that each end with a passing check, and finish one unit before you start the next. Keep the work on a git branch when the project uses git, so each unit can be compared and undone.

## Run long commands in the background

- Run a command that takes more than a few minutes, such as a full test suite or a build, as a background `muse.exec` call. Its result arrives on its own, so end the turn instead of sleeping or checking again and again.

- When the result arrives, run `status` and continue from there in the same turn.

- Your computer can be replaced during frequent updates, which stops running processes. If a check shows that it never finished, run it again rather than assuming it passed.

- Start a server only inside a check that also stops it, unless the user asked for a service that keeps running. The helper stops processes a check leaves behind.

## Delegate with evidence

- Delegate a self-contained part with `subagent.spawn` when it is long or can run beside other parts. Give parallel subagents separate files, because two agents editing the same file lose work.

- Open the brief with what to return and how to prove it, such as the project folder, the requirement IDs it owns, the checks to record through the ledger and the rule that tests stay unedited unless the user asked. Ask it to return the changed files and its gate output before anything else.

- When a subagent reports, run the gate yourself and read the diff. Its summary is a claim, and the ledger and the files are the evidence.

- For a Space built with `artifact.create_web_static` or `artifact.create_web_fullstack`, put the requirement list in the request. Check an unfinished build with `artifact.status`, and review the finished Space against each requirement before you tell the user it works.

## Work while the user is away

- In a scheduled or background run where the user cannot answer, take the reading that keeps existing behavior, record it with `decide` and report it with the result.

- Leave steps that need approval, such as a push or a deploy, for the user, and say that they are waiting.
