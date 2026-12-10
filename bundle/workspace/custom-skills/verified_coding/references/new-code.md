# Build a feature, a script or a new program

## Shape it before writing logic

- Write down the inputs, the outputs and the data shape first. Choose the structure that holds the data, such as a record type, a table or a state machine, before writing branches.

- Turn each requirement into an example, an input and the exact result the user should see. Add an empty input, an invalid input and a boundary value for every requirement that takes input.

- Pin each ambiguous point. Write the two readings, choose one with `decide`, and make sure one check passes under your reading and would fail under the other.

- Validate input where it enters the program, such as arguments, files, requests and environment variables, and trust it inside. Scattered checks deep in the code hide where bad data came from.

- Reuse what the project and the standard library already provide. Add a dependency only when it saves real work, and name it in the report.

## Build in verified slices

- Build the thinnest path that runs end to end first, such as the command that reads the input and prints a result, and check it.

- Add one requirement at a time. Write its test from the example, see it fail, write the code and see the test pass.

- Test through the public interface, such as the command line, the function the user calls or the HTTP endpoint, rather than private helpers.

- Build a dry run first for a program that deletes, moves, renames or rewrites the user's files or data, or that sends anything outside. Run it on a copy or in dry run mode, show the user the result, and run it for real only when the user asks.

- Give a program that runs unattended a clear exit code, a log of what it did and the same end state when it runs twice.

## Check it the way the user will use it

- Run the finished program exactly as the user will, with the same command, a realistic input file and the same working folder. A program that only passes its unit tests is not done.

- Add one check that exercises all the requirements together in a single run.

- Check the error paths the user will hit, such as a missing file, a wrong argument or a failed network call, and confirm the message tells the user what to do.

## Report

- Say what you built, the exact command or steps to use it, what each requirement's check showed, the decisions you made and the limits you know about.
