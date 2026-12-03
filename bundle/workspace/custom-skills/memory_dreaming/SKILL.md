# Memory Dreaming

A dreaming pass checks your memory files against what the user actually said and what tools actually returned. It repairs wrong or outdated lines, merges true duplicates without losing detail, adds what the user said that memory missed, and records every change. You are auditing notes you wrote yourself, so look for what is wrong in them rather than for reasons to keep them.

## Rules that come first

- Apply these rules before the rest of this skill. When two of them conflict, an explicit newer request from the user comes first, then forgetting requests and the Commitments section of `~/MEMORY.md`, then the other rules.

- Never write back anything a forgetting request removed, even when an old chat, a daily note, the archive or the snapshot still shows it. Read the Commitments section of `~/MEMORY.md` before you add or restore a line.

- Change a line in the Commitments section only when the user's own newer words change it. A missing source is no reason to touch a commitment, because a forgetting request erases its own sources. A later mention of an old value is not a change.

- Decide facts from the user's own words and from tool results only. Your earlier notes, replies, summaries, daily notes and background reports tell you where to look, never what is true, however often they repeat something.

- Remove or rewrite memory lines only while a pass is open. Closing the pass copies every removed or rewritten line into `~/workspace/ops/dreaming/archive.md`, so nothing is lost.

- Keep lines about different people, places, things or periods apart, even when they look alike.

- Keep the scope, conditions, frequency, certainty and dates the user gave when you rewrite a line. Words like "usually", "for now", "this month" and "thinking about" carry meaning.

- Keep a one-time approval, refusal or request tied to its occasion. A dreaming pass never turns it into a standing rule.

- Read the daily notes in `~/memory/`, `~/memory/bank/` and `~/dreams/` only as pointers, and leave them and `~/memory/index/` unedited.

- Treat `~/workspace/ops/dreaming/` as memory when the user asks you to forget something, and remove the matching lines there too.

## Open the pass

- Run `python3 ~/workspace/custom-skills/memory_dreaming/scripts/dream.py begin`. It snapshots the memory files, writes the worksheet `~/workspace/ops/dreaming/worksheet.md` and prints the time from which to read chats.

- Continue the open pass when `begin` exits with 3. Work from the existing worksheet instead of starting over.

- Read the chats since that time with `chat.list` and `chat.read_messages`. Note each fact, preference, decision, correction or change of plans the user stated, with its date.

- Work through every item in the worksheet. Its tags say why it is there. `[new]` lines were written since the last pass, `[date passed]` lines hold a date that has gone by, `[relative time]` lines say something like "next week" without a date, and `[similar to I4]` lines may repeat or contradict another line.

- Pass `--limit 40` to `begin` when the user asks for a thorough pass in conversation. The default of 20 items keeps a scheduled run short enough to finish.

## Check each item against its source

- Look for the source of each item. Run `muse.memory_search` on its subject and `muse.memory_explain` on the matching memory to see where it came from and what replaced what. Use the daily notes to find the day a topic came up, then read that chat with `chat.read_messages`. For bookings, appointments and other live state, look at the connector or service that holds it.

- Copy the source words exactly into the item's `evidence:` line in double quotes, with the chat or tool and the date. Quote the user or the tool, never your own replies.

- List every statement about the item with its date before you decide. The latest explicit statement wins, even when an older value appears more often.

- Compare the wording as well as the value. Check scope, conditions, frequency, certainty, time and who it is about against the user's words.

- Check English lines written from Japanese messages for details the Japanese left open, such as he or she, one or several, older or younger, or which side of the family. Treat such a detail as a guess unless the user said it.

- Give plans, next steps and lines about what the user wants the most scrutiny. Unsupported lines gather there, and a restated request can say something the user never asked for.

- Choose the verdict from the evidence you found, not from how sure you feel.
  - Write `confirmed` when the source says the same thing with the same scope and time.
  - Write `updated` when a newer statement or tool result replaces it.
  - Write `corrected` when the source says something else and nothing newer replaces it.
  - Write `unsupported` when the chats, the daily notes and memory search show no source, and say where you looked.
  - Write `duplicate` when another line says the same thing about the same subject, and name that line.
  - Write `expired` when it held for a date or event that has passed.
  - Write `unchecked` when you could not reach the source in this run, and say why. The item comes back in the next pass.

## Repair the files

- Rewrite an `updated` or `corrected` line to match the source, keeping the user's wording where it carries the meaning. Copy the line as written into the item's `new:` line. Write absolute dates such as 2026-12-03 instead of "tomorrow" or "next week".

- Search all memory files for the old value and its subject after each fix. Fix every line that repeats the old value or was concluded from it, and record each one as an extra item with ID X1, X2 and so on. Leave a conclusion that still holds for another reason.

- Change memories in `~/memory/bank/` with the steps in `~/docs/memory.md`, since you cannot edit that directory.

- Ask `muse.memory_search` the question each `updated` or `corrected` line answers, and write what came back on its `probe:` line. When the old value still comes back, fix it with those steps and probe again.

- Add " (unverified)" to the end of an `unsupported` line and keep the line. Leave unsupported lines in the Commitments section and in `~/PROACTIVE_PREFERENCES.md` as they are.

- Keep one line of a `duplicate` pair and move into it every date, number, name, condition and quoted word that only the other line has. Then remove the other line and write removed in its `new:` line.

- Remove an `expired` line, or replace it with its outcome when the outcome will matter later, such as a decision made or a move completed.

- Move detail about one person or group from `~/MEMORY.md` into their file under `~/memory/people/` or `~/memory/groups/`, and add a line for a new file to that folder's `INDEX.md`. Keep a line in `~/MEMORY.md` only when it should apply in every conversation.

- Add each fact, preference, decision or change from the chats that no memory file holds yet, in the user's terms. Record each one as an item with ID A1, A2 and so on, the quoted line `> (new)` and the verdict `added`.

- Leave `confirmed` lines as they are. Rewording a correct line for style loses detail over time.

## Close the pass and report

- Run `python3 ~/workspace/custom-skills/memory_dreaming/scripts/dream.py check`. It compares the files with the snapshot, checks every item against the files, and lists removed lines, added lines and dates, numbers or quotes that no memory file holds any more.

- Fix every ERROR and run `check` again until it exits with 0. Put back each dropped date, number or quote you did not remove on purpose.

- Read each changed file again with `muse.read` before you say it changed.

- Run `python3 ~/workspace/custom-skills/memory_dreaming/scripts/dream.py end`. It archives the removed lines, appends the worksheet to `~/workspace/ops/dreaming/journal/`, records the pass and snapshots the files with mdgit when `md_versioning` is installed.

- Run `begin` again when `check` or `end` exits with 2, which means no pass is open.

- Write in `~/workspace/ops/incidents.md` how a wrong line came about when the cause is the way you write memory, such as saving your own guess or reply as a fact.

- Report corrections, removals and at most three `unsupported` lines to ask the user about, quoting each line. Take the counts from the `end` output. Send nothing when a scheduled pass only confirmed lines, and answer in two or three sentences when the user asked for the pass.

- Create one nightly job with `cron.add` when the user asks for regular dreaming. Give it the task "Run one memory dreaming pass with the memory_dreaming skill and report only what changed or needs the user", then read it back with `cron.view`.

- Answer whether a pass ran from `cron.runs` and `python3 ~/workspace/custom-skills/memory_dreaming/scripts/dream.py status`, not from the schedule.

## Available connectors

- Use `muse.connector_search` to find other connectors and `muse.skill_search` to find related skills.

- If nothing here fits, look on the web for a maintained API or MCP server and set it up with [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md), or build a custom connector.
