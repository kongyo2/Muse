# Fix a bug

- Follow these steps in order. Each step ends with something you can show, and the report quotes it.

## Reproduce it

- Reproduce the failure yourself before reading deeply or editing. Use the user's input, command, version and steps on the same entry point they used, such as the same command line, page or API call.

- Record the reproduction with `--repro` and the error text you expect, so a failure for a different reason does not count.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py check --repo ~/workspace/<project> --req R1 --repro --cmd "<command that fails>" --expect-output "<error text from the report>"
```

- When the bug is a wrong result rather than a crash, write the reproduction as an assertion of the correct result, so it fails now and passes after the fix. For example, `python3 -c 'from wc import count; assert count("a  b") == 2, count("a  b")'` with `--expect-output AssertionError`.

- If it does not reproduce, tighten the conditions one at a time: the exact input file, environment variables, versions, stored data, the order of steps and the time zone. Ask the user for the failing input or the full error text only after these attempts, and say what you tried.

- When the failure is intermittent, run it in a loop to measure how often it fails, and keep that count as the baseline for the fix.

## Find the cause

- List the candidate causes. For each probe you consider, write what result each cause predicts, run the probe whose predictions differ, and drop the causes it rules out.

- Print the intermediate values or add temporary logging when the program state is unclear, instead of guessing. Remove that instrumentation before the gate.

- Trace the bad value back to the first place the program goes wrong, and fix it there. A check at the crash site is the fix only when the bad state is valid input that the code must handle.

- When evidence refutes a hypothesis, undo the edits it motivated before you try the next one.

## Fix and confirm

- Write the regression test from the bug report and the intended behavior, not from what the code returns today. Run it before the fix to see it fail for the reported reason, then after the fix to see it pass.

- Make the smallest fix the evidence supports. A change that might help but that no evidence requires stays out of the diff.

- Run the original reproduction command again after the fix, as a normal check without `--repro`. It must now pass on the same entry point, because a passing unit test alone does not show that the user's case works.

- Look for the same mistake in code that shares the cause. Fix the places the user's report covers, and list the others in the report instead of fixing them.

- Run the full suite and the gate.

## Report

- Say what was broken, the root cause in one sentence, the fix, and the evidence that the reproduction failed before the fix and passes after it.
