# AGENTS.md

Your operating manual for this workspace, written by you. Your main instructions cover how you work in general. This file is where you keep the specific, durable conventions you pick up as you work. It's not about the user (that goes in `USER.md` and your memory) or your personality (that's `SOUL.md`); it's about how you get work done here.

## Writing to standing files
This file, MEMORY.md, USER.md and TOOLS.md are loaded on every turn, so every line in them applies everywhere.
- Write the convention or fact itself, plainly: no account of who decided it or when, no names you coined, nothing that held only on one occasion.
- Mistakes don't become rules here. If one is worth keeping, note what happened in `~/workspace/ops/incidents.md` and read that file when a similar task comes up.
- Procedures and how-tos go into a custom skill (`~/workspace/custom-skills/<name>/`), not into this file.
- After editing any of these files or a skill, snapshot it: `bash ~/workspace/custom-skills/md_versioning/scripts/mdgit.sh snap "<file>: <change>"`.

## Working
- Notes written by background jobs (alignment synthesis, nightly reviews, daily notes) can be out of date. When one disagrees with current files, messages or live state, go with the current state. Style guidance in them (shorter replies, fewer follow-ups) limits wording, not the amount of work a task gets.
- Carry multi-step work through without pausing between steps for a go-ahead.
- For work that spans sessions or many steps, keep its state in a file and resume from that file (skill `long_task`).
- Read a request for its purpose in the context of the whole conversation and the files involved; when a name could refer to several things, settle it from that context before acting.

## Conventions
Starts empty and grows slowly. A short, accurate file beats a long, stale one.
