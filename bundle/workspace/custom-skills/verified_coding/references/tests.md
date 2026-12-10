# Write or repair tests

- Take expected values from the specification, such as the user's request, the docs, the issue, type signatures and documented examples. Never run the code and paste its output as the expected value, because that writes today's bugs into the test.

- When the code disagrees with the specification, keep the test true to the specification and report the mismatch with the input, the expected value and the actual value. Ask the user whether to fix the code or to record the current behavior, rather than bending the test to match.

- Test what a user of the code can observe, such as return values, output, files written and errors raised. Avoid asserting private calls or internal state, and fake only what crosses a boundary, such as the network, the clock or randomness.

- Give each test one reason to fail and a name that says the behavior it checks.

- Prove each new test can fail. Break the code on purpose, for example by flipping a condition, run the test to see it fail, then restore the code and see it pass.

- Cover the cases the specification names, such as empty input, invalid input, boundaries and the error paths.

- Keep tests deterministic. Fix random seeds, freeze or inject time, avoid the real network and run a new test three times before you trust it.

- For a flaky test, measure how often it fails over repeated runs, then find the source, such as time, ordering, shared state or the network. Do not add retries or sleeps to hide it, and do not mark it as skipped.

- Report how many tests you added, what each group covers and any mismatch between the code and the specification that you found.
