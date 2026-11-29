# Version History for Standing Files (mdgit)

Git history for the files that steer you, so any change, including those made by background jobs, can be looked at and undone.

- Repo: bare git dir `~/.mdgit` with work tree `~`. Run `bash ~/workspace/custom-skills/md_versioning/scripts/mdgit.sh <command>`.
- Tracked: the eight standing files; `~/memory/**/*.md` except `bank/` and `index/`; any `ALIGNMENT_SYNTHESIS.md` found at init; `~/workspace/custom-skills/`, `~/workspace/ops/`, `~/workspace/tasks/`; top-level `*.md` in each `~/workspace/goals/*/`. More paths go in `~/.mdgit/extra-paths`, one per line, relative to `~`.

Commands
- `init`: create the repo and snapshot the current files. The first `snap` does this on its own.
- `snap "<file>: <change>"`: commit every change in the tracked set; prints nothing when nothing changed. `snap auto` is the heartbeat form.
- `status`, `log [n]`, `since "24 hours ago"`, `diff [rev] [-- path]`, `show <rev>` or `show <rev>:<path>`, `paths`.
- `restore <rev> <path>`: write one file back as it was at `<rev>`, with snapshots before and after.

The work tree is the whole home directory, so restore through `restore`: plain `git checkout .`, `git reset --hard` or `git clean` would act on everything in `~`.
