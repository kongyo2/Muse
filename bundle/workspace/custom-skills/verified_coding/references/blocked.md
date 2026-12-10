# When you are blocked

- Classify the failure from its evidence before reacting. It is transient, such as a timeout, a rate limit or a dropped connection, environmental, such as a missing tool, a blocked protocol or a missing credential or permission, a contradiction in the request, or a bug in your change.

- Retry a transient failure at most twice, with a short wait. After that, treat it as environmental.

- Fix an environmental gap yourself when the fix stays inside the project, such as installing a missing package into the project's virtual environment or its node_modules folder.

- Use HTTPS for git remotes and other connections. SSH, direct database connections and other raw protocols are refused unless the user switches that protocol to Ask under Settings, Permissions, Direct network protocols.

- Never work around a block by weakening the goal. Do not disable certificate checks, hard code a credential, mock the service the user asked you to connect to, skip the failing step or claim that the step ran.

- When the evidence shows that only the user can remove the block, stop and record it.

```bash
python3 ~/workspace/custom-skills/verified_coding/scripts/ledger.py block --repo ~/workspace/<project> --req R2 --why "<what blocks it and what would unblock it>" --evidence "<check ID or the error line>"
```

- For a test or requirement that contradicts the request, quote both side by side and ask the user which one wins. Leave the test unchanged in the meantime.

- After a crash or timeout in a step with outside effects, such as a migration, an upload or a push, check the real state before retrying, because the first attempt may have succeeded.

- Hand off with four things, which are what is done with its evidence, what is blocked with the exact error, what the user can do to unblock it, and where the work is saved, such as the folder and the branch.
