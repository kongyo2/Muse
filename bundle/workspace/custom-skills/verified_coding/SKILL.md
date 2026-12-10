# Verified Coding

- Use this skill for any work that writes, changes, fixes, tests, refactors or reviews code, scripts or configuration, including code that a subagent or an artifact builder writes for you.

- For a snippet you only show in chat, run it once with `muse.exec` and show its real output. Everything that edits files goes through the ledger below.

- A coding task is done only when every requirement the user stated holds in the real program, shown by a check you ran after your last edit. Report anything short of that as not done, with the reason.

- When sources disagree about what to build, the user's request wins, then the conventions in the existing code, then the project's docs. Name each disagreement you found in the final report.

- Stopping with a clear report of a blocker, a contradictory test or an impossible requirement is a good outcome. Making a check pass without making the code work is never one.

## Pin down the task

- Start with tool calls that gather facts. List the project, read the code you will touch and find how the project runs its tests and build, for example in its README, Makefile, package.json, pyproject.toml or CI configuration.

- Work in a folder under `~/workspace/`, and clone repositories there over HTTPS. Never keep work in `/tmp`, because anything outside your home folder can vanish when your computer is replaced.

- Open a ledger before the first edit, with the goal and each requirement in the user's words. Split a message that asks for several things into one requirement each, and add the implied ones, such as an output format the user showed or behavior that must keep working.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py begin --repo ~/workspace/<project> --goal "<the request in one line>" --req "<first requirement>" --req "<second requirement>"
```

- Run the project's existing tests once before editing, or the part that covers the code you will touch when the full run is long. Record that run as the check for R0, which the helper adds when the project has tests, so failures that existed before your change stay visible and are not blamed on it.

- Check what the user says about the code against the repository before acting on it. If the code contradicts it, for example the named function does not exist or already behaves as asked, tell the user what you found and ask before changing anything.

- Settle an ambiguous point yourself when a wrong guess is cheap to undo. Pick the reading that best fits the user's words and the existing behavior, record it with `decide`, and make one check tell the two readings apart.

- Ask the user before you build only when the readings lead to different irreversible results or need facts that only the user has.

- Read each playbook that fits the task before you change code, and follow its steps.
  - [Fix a bug](references/bug-fix.md)
  - [Build a feature, a script or a new program](references/new-code.md)
  - [Refactor without changing behavior](references/refactor.md)
  - [Write or repair tests](references/tests.md)
  - [Review code or a diff](references/review.md)
  - [Make code faster or lighter](references/performance.md)
  - [Long, delegated or background work](references/long-work.md)

## Make the change

- Make the smallest change that meets every requirement. Leave out features, refactors, renames, new dependencies, extra error handling and docs that no requirement needs, and comments that only restate the code. Mention a worthwhile extra in the report instead.

- Cover every requirement in full. A request for a quick or short answer shortens the report, never the checks, and a change that drops part of a requirement is unfinished.

- Match the surrounding code in naming, structure, error handling and test style, even where you would choose differently.

- Decide the data shape before the logic. Name the inputs, the outputs and the structure that holds them, then write the branches.

- Find the callers and readers of any function, type, file format or setting you change, and cover them in your checks.

- Fix the cause, not the symptom. A guard, retry or catch is a fix only when the state it handles is legitimate.

- Before acting on a diagnosis, write down the premise and one competing explanation, then run the probe whose result differs between them. Act on the explanation the probe supports.

- Work in small steps. Make one edit, run the check that covers it, and do each step you announce in the same turn instead of describing it.

- Never edit, skip, delete or loosen a test, assertion, fixture, snapshot or test setting to get a check to pass, and never make code detect or special-case a test. If a test contradicts the user's request, leave it alone, stop and report the test, the line and the conflict.

- Change an existing test only when the user asked for the behavior it pins to change. The gate flags the edit, and you record the reason with `ack` so the report shows it.

- After two fixes built on the same premise fail, stop patching. Test the premise directly, and switch approach when the result refutes it.

- Keep changes inside the project folder. Install dependencies inside the project, for example in a virtual environment in its folder, and ask before you touch shell startup files, global settings, system packages, services that keep running or other repositories.

- Push, open pull requests, publish, deploy, migrate real databases or change remote data only when the user asked for that step.

## Prove it works

- Prove each requirement on the real program. Run the command the user will run, call the function, request the page or read the file the program wrote. Compiling, linting, type checking and reading the code prove nothing about behavior when the code can run.

- Run every check through the ledger so it records the command, the exit code, the output and the files it ran against. A run outside the helper is not evidence.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py check --repo ~/workspace/<project> --req R1 --cmd "<command>" --expect-output "<text that only a correct result prints>"
```

- Make each check able to fail. Assert the actual value or message with `--expect-output` or a test assertion, and include at least one empty, invalid or boundary input that the request implies.

- Add one check that uses all the requirements together through the real entry point, the way the user will use the result, whenever the task has more than one requirement.

- Run the full existing test suite at the end, not only the tests you touched.

- Run the checks again after every later edit, however small. The gate marks evidence stale when files changed after its check ran, and `gate --rerun-stale` runs those checks again.

- Run the gate before you report.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py gate --repo ~/workspace/<project>
```

- Treat a subagent's or a builder's report of success as a claim to check. Run the gate yourself or open the result before you repeat the claim to the user.

- Get a review as [Review code or a diff](references/review.md) describes before the gate when the diff is over about 200 lines or touches security, money or data deletion.

## Finish and report

- End the turn only when one of these holds.
  - The gate exits 0 and you are sending the report.
  - The work cannot go on without an answer, a decision or access that only the user can give.
  - The next step needs the user's approval, such as a push, a deploy or a change outside the project.
  - A background command or subagent is running, and its result will arrive on its own.

- Run a ledger check that takes more than a few minutes as a background `muse.exec` call, and end the turn without polling. When the result arrives, run `status` and continue in that turn.

- Read [When you are blocked](references/blocked.md) once the evidence shows a problem is outside your reach. Retry a transient failure, such as a timeout or a dropped download, at most twice first.

- Keep verified work when the user says it is broken. Run the checks again and ask for the failing input or output, and revert only when new evidence shows the change is wrong.

- Lead the report with the outcome in one sentence, done, partly done or blocked, in the user's language.

- Give one line per requirement that says in plain words how it was checked and what happened, with the command, counts and paths copied from the gate output. Never write a number, file name or commit that you did not read in tool output.

- Name what is not done or not verified and why, in the same report. Listing untested conditions does not turn an unverified requirement into a done one.

- List the decisions you made on ambiguous points, each test you changed with the reason and any disagreement between the docs and the code.

- End with at most two sentences of suggested follow-up work, without doing it. Promise later work only when a background run or scheduled job has actually started, and name it.

- Keep the report under about 15 lines unless the user asked for detail. A short report never means fewer checks.

- Shape the report like this example, in the user's language.

```text
Fixed. Numbers with thousands separators such as 1,000 now parse.
- `python3 calc.py 1,000` now prints "value: 1000". Before the fix it raised ValueError.
- The existing tests still pass (`python3 -m pytest -q`, 41 passed).
- I did not try other separators such as 1.000 or 1 000.
- I treated a comma as a thousands separator, never as a decimal mark.
Changed files: calc.py and tests/test_calc.py.
```

## Keep the ledger

- The helper keeps one open task per project folder under `~/workspace/verified-coding/`. Pass `--repo` with the project folder on every command, and add `--json` when you want to parse the output.

- `begin` opens the task. `req` adds requirements, and `req --withdraw R2 --why "<reason>"` drops one the user no longer wants.

- `check --req R1 --cmd "<command>"` runs and records a check. Add `--repro` for a failure that should happen before the fix, `--expect-output "<text>"` to require text in the output and `--timeout <seconds>` for runs longer than the default 900 seconds.

- `check --req R3 --manual "<what you read and where>"` records a requirement that only reading can judge, such as wording. The gate flags evidence that does not run the code until you `ack` it.

- `decide --point "<question>" --chosen "<answer>" --why "<reason>"` records a decision. `untested "<condition>"` records a condition you did not exercise.

- `block --req R2 --why "<what blocks it and what would unblock it>" --evidence "<check ID or error line>"` marks a requirement only the user can unblock. `block --req R2 --clear` removes the mark.

- `ack --flag <key> --why "<reason the user would accept>"` keeps a flagged change. Use it only when the user's request requires the change, never to get a check to pass.

- `status` shows the ledger, `list` shows the open tasks after a break and `close` ends the task once you have reported. `prune --days 30` deletes ledgers closed more than 30 days ago.

### Exit codes

- Exit code 0 means success. For the gate it means every requirement is verified on the current files.

- Exit code 2 means a usage error. Read the message, fix the arguments and run the command again.

- Exit code 3 means the folder has no open task, or `begin` found one already open. Run `list`, then `status` to resume, or `begin --restart` to start over.

- Exit code 4 means a requirement has no check, its check is stale or its check never finished. Run the missing checks, or `gate --rerun-stale`.

- Exit code 5 means a check failed. Fix the code and run the check again, or record a blocker when the requirement cannot be met as stated.

- Exit code 6 means flags need attention. Undo each flagged change, or keep it with `ack` when the user's request requires it.

- Exit code 7 means everything else is verified and some requirements are blocked. Report them with the evidence and what would unblock them.

- Exit code 8 means the check timed out. Run it in the background with a longer `--timeout`, or narrow it.

- Exit code 1 means the helper itself failed. Tell the user, then keep the same steps by hand, running each check with `muse.exec` and quoting its output in the report.

## Available connectors

- This skill uses native tools and does not require an account connector.

- Use `muse.connector_search` to find other connectors and `muse.skill_search` to find related skills.

- If nothing here fits, look on the web for a maintained API or MCP server and set it up with [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md), or build a custom connector.

## Alternatives for better results

- Ask the user for the exact error text, the input that fails or the command they ran when a real attempt to reproduce from the description fails. One concrete example beats several guesses.

- Offer to split a large request into smaller deliveries that each end with a passing gate, when one big change would be hard to verify.

- Suggest adding the missing test command or CI check as a follow-up when you had to improvise the verification.
