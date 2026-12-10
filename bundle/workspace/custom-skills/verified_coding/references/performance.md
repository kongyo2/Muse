# Make code faster or lighter

- Measure before changing anything. Fix the command, the input and the machine, run it at least five times and record the median and the spread.

- Find what limits the speed with a profiler or with timing around the main stages, and change that part. Leave code outside the hot path alone.

- Keep results identical. Save the outputs of the original on the same inputs, and compare them after each change in a recorded check.

- Measure after the change with the same command, input and number of runs. Report both numbers exactly as measured, never a target or an estimate.

- Call a gain real only when it is larger than the run to run spread. Otherwise say there is no measurable gain.

- Explain why the number moved, in terms of the limit you found. A gain you cannot explain is unconfirmed, so say so.

- Record each measurement as a check, so the commands and outputs stay in the ledger.
