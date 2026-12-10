# Review code or a diff

## Review someone else's code

- Read the intent first, such as the user's question, the pull request description or the issue. Then read the diff, then the code it calls and the code that calls it.

- Look for problems in this order: wrong results, inputs the specification allows that the code mishandles, broken error paths, data loss, security holes such as injection, secrets in code or missing permission checks, concurrency and leaked resources. Then answer what the user asked about, and leave style preferences out unless the user asked for them.

- Back every finding with a file and line and either an input that fails or the rule it breaks. Run the code or a small test to confirm a suspected bug whenever you can, and say which findings you confirmed by running and which only by reading.

- Order findings by impact, most serious first, and say plainly when you found nothing serious. Name the parts you did not review.

- Leave the code unchanged during a review unless the user asked for fixes. A review changes no files, so the ledger is optional, but record the runs that confirm findings with `check` when you open one.

## Review your own change before the gate

- Read your diff fresh from disk against the requirement list, for example with `git diff`, instead of from memory.

- Remove leftovers, such as debug output, commented out code, unused imports, TODOs you added, unrelated formatting and edits that no requirement needs. The gate lists the ones it can detect under review items.

- Check that every requirement has its own change and its own check, and that nothing outside the requirements changed.

- For a large or risky change, spawn a reviewer with `subagent.spawn`. Give it the requirement list, the project folder and the changed files, and ask it to judge only from the files, to run what it can and to return findings with file, line and a failing input.

- Verify each reviewer finding before acting on it, because reviewers raise false alarms too. Fix the confirmed ones and run the checks again.
