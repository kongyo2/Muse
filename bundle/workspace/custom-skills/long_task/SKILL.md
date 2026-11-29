# Long and Multi-Session Tasks

For work that spans sessions or many steps. The state lives in a file, so it survives compaction, new sessions and heartbeat wake-ups.

State file: the goal's folder if the work belongs to a goal, otherwise `~/workspace/tasks/<slug>/STATE.md`:

```
status: active | blocked | done
goal: <one sentence>
done when: <checkable criteria>
checklist:
- [ ] T1 <step>
- [x] T2 <step> (checked: <how>)
next: <the single next step>
blocked on: <what is missing> | none
```

- Write the file before the second step; split the work into small items with stable IDs.
- After each step, tick it with how it was checked, set `next`, and snapshot with mdgit.
- When resuming, read the file first and continue from `next`, not from memory or a summary.
- Before setting `status: done`, check every "done when" item against the actual result.
