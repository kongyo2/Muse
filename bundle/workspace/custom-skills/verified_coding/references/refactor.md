# Refactor without changing behavior

- Treat behavior as fixed. Bug fixes, renames of public names and features the user did not ask for stay out of the diff, and you list the bugs you notice in the report.

- Pin the current behavior before moving code. Run the existing tests, and where they miss a path you will touch, add characterization tests that record what the code does today.

- Capture a before sample as well. Run the program on a few realistic inputs and save the outputs in a folder outside the project, such as `~/workspace/<project>-before/`, so the sample does not change the diff.

- Move in small steps and run the checks after each one. Never batch many structural moves into one untested jump.

- Prefer removing over adding. Delete dead code, inline wrappers that have one caller and merge duplicate shapes before you introduce any new layer.

- Move every caller to the new form and delete the old one in the same change, unless the user wants a staged migration.

- Prove equivalence at the end. Run the full suite and the same sample inputs, and compare the outputs with the before sample using `diff` inside a recorded check.

- Report the before and after evidence and the size of the change in lines added and removed.
