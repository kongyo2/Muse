#!/usr/bin/env python3
"""dream.py: bookkeeping for one memory dreaming pass (skill memory_dreaming).

Usage:
  python3 dream.py begin [--limit N]   snapshot the memory files and write the worksheet
  python3 dream.py check               compare the files with the snapshot and check the worksheet
  python3 dream.py end                 check, archive removed lines, journal the pass, close it
  python3 dream.py status              show the open pass and the review queue

Exit codes: 0 ok, 1 problems to fix before the pass can end, 2 usage or state
error (for example no open pass), 3 begin found a pass that is already open.

Scope: ~/MEMORY.md, ~/USER.md, ~/PROACTIVE_PREFERENCES.md, ~/TOOLS.md and the
.md files under ~/memory/people/ and ~/memory/groups/. Runtime-managed memory
(~/memory/bank/, ~/memory/index/, daily notes, ~/dreams/) is never read or written.

Files in ~/workspace/ops/dreaming/: state.json, worksheet.md and
snapshot.json.gz (both only while a pass is open), archive.md (every line a
pass removed or rewrote, verbatim) and journal/YYYY-MM.md (finished worksheets).

begin and end also run mdgit snap when the md_versioning skill is installed.
Standard library only, Python 3.8 or later. DREAM_HOME overrides ~ for tests.
"""

import argparse
import datetime as dt
import difflib
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter

STANDING = ["MEMORY.md", "USER.md", "PROACTIVE_PREFERENCES.md", "TOOLS.md"]
TREES = ["memory/people", "memory/groups"]
NO_AUDIT_NAMES = {"INDEX.md"}
FIXED_FORMAT_FILES = {"PROACTIVE_PREFERENCES.md"}
MAX_BYTES = 1000000
DEFAULT_LIMIT = 20
FIRST_WINDOW_DAYS = 7
SIMILAR = 0.75
SHARED_WORDS = 0.66
HISTORY_KEEP = 100
MDGIT = "workspace/custom-skills/md_versioning/scripts/mdgit.sh"

VERDICTS = ["confirmed", "updated", "corrected", "unsupported", "duplicate", "expired", "unchecked", "added"]
NEEDS_QUOTE = {"confirmed", "updated", "corrected", "added"}
MUST_CHANGE = {"updated", "corrected", "duplicate", "expired"}
NEEDS_PROBE = {"updated", "corrected"}
EXPLAINED_DROP = {"updated", "corrected", "expired"}
COMMITMENT_OK = {"updated", "corrected", "expired"}
UNVERIFIED = "(unverified)"

EXIT_OK, EXIT_PROBLEMS, EXIT_STATE, EXIT_OPEN = 0, 1, 2, 3


# ------------------------------------------------------------------ paths --

class Paths(object):
    def __init__(self, home):
        self.home = home
        self.base = os.path.join(home, "workspace", "ops", "dreaming")
        self.state = os.path.join(self.base, "state.json")
        self.worksheet = os.path.join(self.base, "worksheet.md")
        self.snapshot = os.path.join(self.base, "snapshot.json.gz")
        self.archive = os.path.join(self.base, "archive.md")
        self.journal = os.path.join(self.base, "journal")

    def show(self, path):
        rel = os.path.relpath(path, self.home)
        return "~/" + rel.replace(os.sep, "/")


def scope_files(home):
    out = []
    for name in STANDING:
        if os.path.isfile(os.path.join(home, name)):
            out.append(name)
    for tree in TREES:
        root = os.path.join(home, tree)
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            for fn in sorted(filenames):
                if fn.endswith(".md"):
                    rel = os.path.relpath(os.path.join(dirpath, fn), home)
                    out.append(rel.replace(os.sep, "/"))
    return out


def read_scope(home, notes=None):
    texts = {}
    for rel in scope_files(home):
        path = os.path.join(home, rel)
        try:
            if os.path.getsize(path) > MAX_BYTES:
                if notes is not None:
                    notes.append("skipped %s: larger than %d bytes" % (rel, MAX_BYTES))
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                texts[rel] = fh.read()
        except OSError as exc:
            if notes is not None:
                notes.append("could not read %s: %s" % (rel, exc))
    return texts


def file_rank(rel):
    if rel in STANDING:
        return STANDING.index(rel)
    for i, tree in enumerate(TREES):
        if rel.startswith(tree + "/"):
            return len(STANDING) + i
    return 99


# ------------------------------------------------------------------ lines --

BULLET_RX = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
HEADING_RX = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
EMPTY_FIELD_RX = re.compile(r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?[^:*_]{1,40}:(?:\*\*|__)?\s*$")
ITALIC_RX = re.compile(r"^\s*(?:_[^_].*_|\*[^*].*\*)\s*$")


def key_of(text):
    s = BULLET_RX.sub("", text.strip(), count=1)
    return re.sub(r"\s+", " ", s).strip()


def lhash(key):
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


class Line(object):
    __slots__ = ("file", "no", "section", "raw", "key", "audit")

    def __init__(self, file, no, section, raw, key, audit):
        self.file, self.no, self.section, self.raw, self.key, self.audit = file, no, section, raw, key, audit

    def ref(self):
        return "%s:%d" % (self.file, self.no)


def parse_lines(rel, text):
    """Content lines of one memory file. Headings, comments, fences and blank lines are skipped."""
    out = []
    section = ""
    in_comment = False
    fence = None
    base = os.path.basename(rel)
    for no, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if in_comment:
            if "-->" in s:
                in_comment = False
            continue
        if fence:
            if s.startswith(fence):
                fence = None
            continue
        if not s:
            continue
        if s.startswith("<!--"):
            if "-->" not in s[4:]:
                in_comment = True
            continue
        if s.startswith("```") or s.startswith("~~~"):
            fence = s[:3]
            continue
        m = HEADING_RX.match(raw)
        if m:
            if len(m.group(1)) >= 2:
                section = m.group(2).strip()
            continue
        key = key_of(raw)
        if not re.search(r"\w", key):
            continue
        audit = base not in NO_AUDIT_NAMES and not ITALIC_RX.match(s) and not EMPTY_FIELD_RX.match(s)
        out.append(Line(rel, no, section, raw.rstrip(), key, audit))
    return out


def all_lines(texts):
    out = []
    for rel in sorted(texts, key=lambda r: (file_rank(r), r)):
        out.extend(parse_lines(rel, texts[rel]))
    return out


def counters(lines):
    per_file = {}
    total = Counter()
    for ln in lines:
        per_file.setdefault(ln.file, Counter())[ln.key] += 1
        total[ln.key] += 1
    return per_file, total


def is_commitment(section):
    return "commitment" in (section or "").lower()


# ------------------------------------------------------------------ dates --

MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON_RX = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE_PATTERNS = [
    (re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{4})/(\d{1,2})/(\d{1,2})(?!\d)"), "ymd"),
    (re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"), "ymd"),
    (re.compile(r"\b" + MON_RX + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I), "mdy"),
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + MON_RX + r",?\s+(\d{4})\b", re.I), "dmy"),
    (re.compile(r"(?<![\d/-])(\d{4})-(\d{2})(?![\d-])"), "ym"),
    (re.compile(r"(?<![\d/])(\d{4})/(\d{1,2})(?![\d/])"), "ym"),
    (re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月(?!\s*\d{1,2}\s*日)"), "ym"),
]
START_BEFORE_RX = re.compile(r"\b(said|since|from|born|started|joined|began|as of|birthday|anniversary)\W*(?:(?:is|was|on|in)\W+){0,2}$", re.I)
START_AFTER_RX = re.compile(r"^\s*(から|以来|生まれ|入社|に生まれ)")

REL_EN_RX = re.compile(
    r"\b(?:today|tonight|tomorrow|yesterday|recently|soon|the day after tomorrow"
    r"|this (?:morning|afternoon|evening|week|weekend|month|year)"
    r"|next (?:week|weekend|month|year|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"|last (?:night|week|weekend|month|year)"
    r"|in (?:a|an|one|two|three|four|five|six|\d+) (?:days?|weeks?|months?|years?)"
    r"|(?:a|an|one|two|three|four|five|six|\d+) (?:days?|weeks?|months?|years?) ago)\b", re.I)
REL_JA_RX = re.compile(
    r"今日|本日|明日|昨日|明後日|一昨日|今夜|今朝|今晩|今週|来週|先週|再来週|今月|来月|先月|再来月"
    r"|今年|来年|去年|昨年|最近|近々|近いうちに|\d+\s*(?:日|週間|か月|ヶ月|カ月|年)(?:後|前)")


def _date(y, m, d):
    try:
        return dt.date(int(y), int(m), int(d))
    except ValueError:
        return None


def _month_end(y, m):
    y, m = int(y), int(m)
    if not 1 <= m <= 12:
        return None
    first_next = dt.date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
    return first_next - dt.timedelta(days=1)


def find_dates(text):
    """(date, start, end) for each absolute date. A month alone counts as its last day."""
    found, taken = [], []
    for rx, kind in DATE_PATTERNS:
        for m in rx.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            g = m.groups()
            if kind == "ymd":
                d = _date(g[0], g[1], g[2])
            elif kind == "mdy":
                d = _date(g[2], MON[g[0][:3].lower()], g[1])
            elif kind == "dmy":
                d = _date(g[2], MON[g[1][:3].lower()], g[0])
            else:
                d = _month_end(g[0], g[1])
            if d is not None and 1900 <= d.year <= 2200:
                found.append((d, m.start(), m.end()))
                taken.append((m.start(), m.end()))
    return sorted(found, key=lambda x: x[1])


def deadline_dates(text):
    """Dates that can run out: dates said to be a start (since, from, said, から) are left out."""
    out = []
    for d, s, e in find_dates(text):
        if START_BEFORE_RX.search(text[max(0, s - 16):s]) or START_AFTER_RX.search(text[e:e + 6]):
            continue
        out.append(d)
    return out


def relative_time(text):
    if find_dates(text):
        return None
    m = REL_EN_RX.search(text) or REL_JA_RX.search(text)
    return m.group(0) if m else None


# ---------------------------------------------------------------- anchors --

CJK = "぀-ヿ㐀-䶿一-鿿"
QUOTE_RX = re.compile(r'"([^"\n]{2,})"|“([^”\n]{2,})”|「([^」\n]+)」|『([^』\n]+)』')
URL_RX = re.compile(r"https?://[^\s)>\]]+")
EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HANDLE_RX = re.compile(r"(?<![\w@.])@[A-Za-z0-9_]{2,}")
NUM_RX = re.compile(r"[$¥€£#]?[" + CJK + r"]?\d[\d,.:]*(?:%|[A-Za-z]{1,3}\b|[" + CJK + r"])?")


def norm_text(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def anchors(text):
    """Dates, numbers, quoted words, links and handles in a line."""
    out = set()
    chars = list(text)
    for d, s, e in find_dates(text):
        out.add(("date", d.isoformat()))
        chars[s:e] = " " * (e - s)
    for rx in (URL_RX, EMAIL_RX, HANDLE_RX):
        for m in rx.finditer(text):
            out.add(("text", norm_text(m.group(0).rstrip(".,;:!?"))))
            chars[m.start():m.end()] = " " * (m.end() - m.start())
    for m in QUOTE_RX.finditer(text):
        inner = [g for g in m.groups() if g][0]
        out.add(("text", norm_text(inner)))
    for m in NUM_RX.finditer("".join(chars)):
        tok = m.group(0).strip().rstrip(".,:")
        digits = sum(c.isdigit() for c in tok)
        if digits >= 2 or len(tok) > digits:
            out.add(("text", norm_text(tok)))
    return out


def has_quote(text):
    return bool(QUOTE_RX.search(text or ""))


# ------------------------------------------------------------- similarity --

STOPWORDS = set("a an and are as at be but by for from has have he her his in is it its not of on or she that the "
                "their them they this to was were will with user".split())
WORD_RX = re.compile(r"[a-z0-9]{2,}")
CJK_RUN_RX = re.compile("[" + CJK + "]+")


def tokens(key):
    """Content words, plus character pairs for Japanese, used to spot lines about the same thing."""
    low = key.lower()
    out = set(w for w in WORD_RX.findall(low) if w not in STOPWORDS)
    for run in CJK_RUN_RX.findall(low):
        out.update(run[i:i + 2] for i in range(max(1, len(run) - 1)))
    return out


def similar_pairs(candidates, lines, threshold=SIMILAR, limit=60):
    """Pairs of lines that may repeat or contradict each other: close wording or mostly the same words."""
    pairs, seen = [], set()
    toks = {}
    df = Counter()
    for ln in lines:
        toks[id(ln)] = tokens(ln.key)
        df.update(toks[id(ln)])
    if len(lines) >= 5:
        common = set(t for t, n in df.items() if n > 0.4 * len(lines))
        for k in toks:
            toks[k] = toks[k] - common
    for a in candidates:
        ka = a.key.lower()
        ta = toks.get(id(a)) or tokens(a.key)
        for b in lines:
            if a is b or (a.file == b.file and a.no == b.no):
                continue
            ident = frozenset([(a.file, a.no), (b.file, b.no)])
            if ident in seen:
                continue
            kb = b.key.lower()
            tb = toks[id(b)]
            ratio = 0.0
            if ka == kb:
                ratio = 1.0
            else:
                small = min(len(ta), len(tb))
                if small >= 3 and float(len(ta & tb)) / small >= SHARED_WORDS:
                    ratio = max(threshold, float(len(ta & tb)) / small)
                la, lb = len(ka), len(kb)
                if ratio < threshold and min(la, lb) >= 8 and 2.0 * min(la, lb) / (la + lb) >= threshold:
                    sm = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
                    if sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold:
                        ratio = max(ratio, sm.ratio())
            if ratio < threshold:
                continue
            seen.add(ident)
            pairs.append((a, b, ratio))
            if len(pairs) >= limit:
                return pairs
    return pairs


# ------------------------------------------------------------ state files --

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_atomic(path, data, binary=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8"})) as fh:
        fh.write(data)
    os.replace(tmp, path)


def load_state(p):
    st = load_json(p.state, {})
    st.setdefault("version", 1)
    st.setdefault("passes", 0)
    st.setdefault("last_pass_end", None)
    st.setdefault("lines", {})
    st.setdefault("history", [])
    return st


def save_snapshot(p, snap):
    write_atomic(p.snapshot, gzip.compress(json.dumps(snap, ensure_ascii=False).encode("utf-8")), binary=True)


def load_snapshot(p):
    try:
        with open(p.snapshot, "rb") as fh:
            return json.loads(gzip.decompress(fh.read()).decode("utf-8"))
    except (OSError, ValueError, EOFError):
        return None


def fmt(t):
    return t.strftime("%Y-%m-%d %H:%M %z")


def parse_time(text):
    t = dt.datetime.fromisoformat(text)
    return t if t.tzinfo else t.astimezone()


def run_mdgit(p, message):
    script = os.path.join(p.home, MDGIT)
    if not os.path.isfile(script):
        return None
    try:
        res = subprocess.run(["bash", script, "snap", message], cwd=p.home, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=120)
        out = res.stdout.decode("utf-8", "replace").strip()
        return ("mdgit: exit %d %s" % (res.returncode, out)).strip() if res.returncode else (out or "mdgit: nothing new to record")
    except (OSError, subprocess.SubprocessError) as exc:
        return "mdgit: could not run (%s)" % exc


# -------------------------------------------------------------- worksheet --

HEADER = """# Dreaming worksheet

Pass opened {opened}. Read the chats since {since}.

Fill in every item, repair the files, then run check and end. Keep each item header and its quoted line as they are.

- Write one verdict per item from confirmed, updated, corrected, unsupported, duplicate, expired, unchecked and added.
- Copy the source words into evidence in double quotes, with the chat or tool and the date. For unsupported, write where you looked. For unchecked, write why you could not look.
- Write the line as it now reads in the file into new, or write removed. Leave new empty when the line is unchanged.
- Write what muse.memory_search returned into probe for updated and corrected items.
- Add an item for each other line you change (X1, X2 and so on) and for each memory you add (A1, A2 and so on, with the quoted line "> (new)").

```text
## I7 MEMORY.md:5 Facts [new]
> - The user works from home every day.
verdict: updated
evidence: "来月から週3で出社になった" (chat "仕事の相談", 2026-11-28)
new: - The user works in the office three days a week from 2026-12.
probe: memory_search "office days" returned the new line first

## X1 memory/people/sato.md
> - Sato and the user both work from home.
verdict: corrected
evidence: "来月から週3で出社になった" (chat "仕事の相談", 2026-11-28)
new: removed
probe: memory_search "Sato work from home" no longer returns it

## A1 MEMORY.md
> (new)
verdict: added
evidence: "朝はコーヒーじゃなくて紅茶派" (chat "雑談", 2026-12-02)
new: - The user drinks tea, not coffee, in the morning.
```

"""

ITEM_HEAD_RX = re.compile(r"^##\s+([A-Za-z]{1,3}\d{1,4})\b[ \t]*(.*)$")
FIELD_RX = re.compile(r"^(verdict|evidence|new|probe)\s*:\s*(.*)$", re.I)


def render_item(item):
    head = "## %s %s:%d" % (item["id"], item["file"], item["no"])
    if item.get("section"):
        head += " " + item["section"]
    for tag in item.get("tags", []):
        head += " [%s]" % tag
    return "\n".join([head, "> " + item["raw"].strip(), "verdict:", "evidence:", "new:", "probe:", ""])


def render_worksheet(snap):
    opened = fmt(parse_time(snap["started"]))
    since = fmt(parse_time(snap["since"]))
    parts = [HEADER.format(opened=opened, since=since)]
    for item in snap["items"]:
        parts.append(render_item(item))
    return "\n".join(parts)


def parse_worksheet(text):
    items = []
    cur = None
    last = None
    in_fence = False
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("```") or s.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = ITEM_HEAD_RX.match(s)
        if m:
            head = m.group(2).strip()
            tok = head.split()[0] if head.split() else ""
            tok = re.sub(r":\d+$", "", tok)
            if tok.startswith("~/"):
                tok = tok[2:]
            cur = {"id": m.group(1), "head": head, "file": tok,
                   "quote": None, "fields": {}}
            items.append(cur)
            last = None
            continue
        if cur is None:
            continue
        if s.startswith(">") and cur["quote"] is None and not cur["fields"]:
            cur["quote"] = s[1:].strip()
            continue
        fm = FIELD_RX.match(s)
        if fm:
            last = fm.group(1).lower()
            cur["fields"][last] = fm.group(2).strip()
            continue
        if s == "---" or s.startswith("#"):
            last = None
            continue
        if s and last:
            cur["fields"][last] = (cur["fields"][last] + " " + s).strip()
    return items


def worksheet_body(text):
    """The worksheet from its first item on, without the instructions and the example block."""
    lines = text.splitlines()
    in_fence = False
    for i, raw in enumerate(lines):
        s = raw.strip()
        if s.startswith("```") or s.startswith("~~~"):
            in_fence = not in_fence
            continue
        if not in_fence and ITEM_HEAD_RX.match(s):
            return "\n".join(lines[i:]).strip()
    return ""


def clean_verdict(v):
    return (v or "").strip().strip("`*_ .").lower()


def new_kind(v):
    t = (v or "").strip()
    pairs = {"`": "`", '"': '"', "'": "'", "\u201c": "\u201d", "\u300c": "\u300d"}
    if len(t) >= 2 and t[0] in pairs and t[-1] == pairs[t[0]]:
        t = t[1:-1].strip()
    low = t.lower().strip("()[]. ")
    if low in ("", "-", "none", "unchanged", "same", "n/a"):
        return "same", None
    if low in ("removed", "deleted", "remove", "delete"):
        return "removed", None
    return "text", t


# -------------------------------------------------------------- reviewing --

class Review(object):
    def __init__(self):
        self.errors, self.warnings = [], []
        self.items = []
        self.removed = []          # (file, key, raw, item or None)
        self.added = []            # (file, key, raw)
        self.verdicts = Counter()
        self.diff = {}


def review(p, snap):
    """Compare the files with the snapshot and check the worksheet. Returns a Review."""
    rv = Review()
    if not os.path.isfile(p.worksheet):
        rv.errors.append("worksheet %s is missing. Run begin to write it again." % p.show(p.worksheet))
        return rv
    with open(p.worksheet, encoding="utf-8", errors="replace") as fh:
        items = parse_worksheet(fh.read())
    rv.items = items

    before_lines = all_lines(snap["files"])
    now_texts = read_scope(p.home)
    now_lines = all_lines(now_texts)
    b_file, b_total = counters(before_lines)
    n_file, n_total = counters(now_lines)
    before_by_key = {}
    for ln in before_lines:
        before_by_key.setdefault((ln.file, ln.key), ln)
    snap_items = {it["id"]: it for it in snap["items"]}

    # ---- per item
    seen_ids = set()
    covered_orig = {}        # (file, key) -> item, for items that changed or removed their line
    covered_new = set()      # keys written by items
    for it in items:
        iid = it["id"]
        if iid in seen_ids:
            rv.errors.append("%s: the ID is used twice. Give each item its own ID." % iid)
            continue
        seen_ids.add(iid)
        f = it["fields"]
        verdict = clean_verdict(f.get("verdict"))
        evidence = (f.get("evidence") or "").strip()
        nkind, ntext = new_kind(f.get("new"))
        probe = (f.get("probe") or "").strip()
        it["verdict"] = verdict
        if not verdict:
            rv.errors.append("%s: verdict is empty." % iid)
            continue
        if verdict not in VERDICTS:
            rv.errors.append("%s: verdict '%s' is not one of %s." % (iid, verdict, ", ".join(VERDICTS)))
            continue
        rv.verdicts[verdict] += 1

        # where the item points
        if iid in snap_items:
            orig = snap_items[iid]
            ofile, okey, oraw, osection = orig["file"], orig["key"], orig["raw"], orig.get("section", "")
        else:
            ofile = it["file"]
            quote = (it["quote"] or "").strip()
            if ofile not in snap["files"] and not (verdict == "added" and ofile in now_texts):
                rv.errors.append("%s: '%s' is not a memory file in scope. Start the header with the file path, such as MEMORY.md." % (iid, ofile or "(none)"))
                continue
            if quote.lower().strip("()") == "new":
                okey, oraw, osection = None, None, ""
            else:
                okey = key_of(quote)
                found = before_by_key.get((ofile, okey))
                if not quote or found is None:
                    rv.errors.append("%s: the quoted line was not in %s when the pass opened. Quote the old line exactly after '> ', or '> (new)' for an added memory." % (iid, ofile))
                    continue
                oraw, osection = found.raw, found.section

        if verdict == "added" and okey is not None:
            rv.errors.append("%s: use 'added' only for a new memory with the quoted line '> (new)'." % iid)
            continue
        if verdict != "added" and okey is None:
            rv.errors.append("%s: an item with the quoted line '> (new)' needs the verdict 'added'." % iid)
            continue

        if not evidence:
            rv.errors.append("%s: evidence is empty." % iid)
        elif verdict in NEEDS_QUOTE and not has_quote(evidence):
            rv.errors.append("%s: evidence for '%s' needs the source words in double quotes." % (iid, verdict))
        if verdict in NEEDS_PROBE and not probe:
            rv.errors.append("%s: probe is empty. Ask muse.memory_search what this line answers and write what came back." % iid)

        if verdict == "added":
            if nkind != "text":
                rv.errors.append("%s: new must hold the line you added." % iid)
            elif n_total[key_of(ntext)] < 1:
                rv.errors.append("%s: the new line is not in any memory file. Write it, or copy it into new exactly as written." % iid)
            else:
                covered_new.add(key_of(ntext))
            continue

        bcount = b_file.get(ofile, Counter())[okey]
        ncount = n_file.get(ofile, Counter())[okey]
        moved = False
        if nkind == "text" and key_of(ntext) == okey:
            if ncount < 1 and n_total[okey] >= 1:
                moved = True
            else:
                nkind = "same"
        if verdict in MUST_CHANGE and nkind == "same":
            rv.errors.append("%s: '%s' needs new to hold the rewritten line or 'removed'." % (iid, verdict))
            continue
        if verdict == "unchecked" and nkind != "same":
            rv.errors.append("%s: leave an unchecked line unchanged and new empty." % iid)
            continue
        if verdict == "unsupported" and nkind == "removed":
            rv.errors.append("%s: keep an unsupported line. Add %s to it instead of removing it." % (iid, UNVERIFIED))
            continue

        if nkind == "same":
            if ncount < 1:
                rv.errors.append("%s: new is empty but the line is no longer in %s. Write the new line or 'removed' in new." % (iid, ofile))
            final = oraw
        elif nkind == "removed":
            if ncount >= bcount:
                rv.errors.append("%s: new says removed but the line is still in %s." % (iid, ofile))
            covered_orig[(ofile, okey)] = it
            final = None
        elif moved:
            covered_new.add(okey)
            final = oraw
        else:
            nkey = key_of(ntext)
            if n_total[nkey] < 1:
                rv.errors.append("%s: the new line is not in any memory file. Write it, or copy it into new exactly as written." % iid)
            if ncount >= bcount:
                rv.errors.append("%s: the old line is still in %s next to the new one. Remove the old line." % (iid, ofile))
            covered_orig[(ofile, okey)] = it
            covered_new.add(nkey)
            final = ntext

        it["orig"] = (ofile, okey, oraw, osection)
        if verdict == "duplicate" and not re.search(r"\b[IXA]\d+\b|\.md", evidence):
            rv.warnings.append("%s: name the line this one duplicates (an item ID or file:line)." % iid)
        if (verdict == "unsupported" and final is not None and UNVERIFIED not in final
                and os.path.basename(ofile) not in FIXED_FORMAT_FILES and not is_commitment(osection)):
            rv.warnings.append("%s: add %s to the end of the unsupported line." % (iid, UNVERIFIED))

    for iid, it in sorted(((i["id"], i) for i in snap["items"]), key=lambda x: x[0]):
        if iid not in seen_ids:
            rv.errors.append("%s: the item is missing from the worksheet. Put its header back." % iid)

    # ---- whole-file comparison
    items_by_orig = {}
    for it in items:
        if it.get("orig") and it["orig"][1] is not None:
            items_by_orig[(it["orig"][0], it["orig"][1])] = it
    drop = {}
    for rel, cnt in b_file.items():
        ncnt = n_file.get(rel, Counter())
        for k, c in cnt.items():
            if c > ncnt[k]:
                drop[(rel, k)] = c - ncnt[k]
    lost = Counter(dict((k, b_total[k] - n_total[k]) for k in b_total if b_total[k] > n_total[k]))
    for ln in before_lines:
        if lost[ln.key] > 0 and drop.get((ln.file, ln.key), 0) > 0:
            rv.removed.append((ln.file, ln.key, ln.raw, items_by_orig.get((ln.file, ln.key))))
            lost[ln.key] -= 1
            drop[(ln.file, ln.key)] -= 1
    gain = {}
    for rel, cnt in n_file.items():
        bcnt = b_file.get(rel, Counter())
        for k, c in cnt.items():
            if c > bcnt[k]:
                gain[(rel, k)] = c - bcnt[k]
    extra = Counter(dict((k, n_total[k] - b_total[k]) for k in n_total if n_total[k] > b_total[k]))
    for ln in now_lines:
        if extra[ln.key] > 0 and gain.get((ln.file, ln.key), 0) > 0:
            rv.added.append((ln.file, ln.key, ln.raw))
            extra[ln.key] -= 1
            gain[(ln.file, ln.key)] -= 1
    for rel in set(b_file) | set(n_file):
        minus = sum(max(0, c - n_file.get(rel, Counter())[k]) for k, c in b_file.get(rel, Counter()).items())
        plus = sum(max(0, c - b_file.get(rel, Counter())[k]) for k, c in n_file.get(rel, Counter()).items())
        if minus or plus:
            rv.diff[rel] = (minus, plus)

    haystack = norm_text("\n".join(now_texts.values()))
    dates_now = set(d.isoformat() for t in now_texts.values() for d, _, _ in find_dates(t))
    for rel, key, raw, it in rv.removed:
        section = before_by_key[(rel, key)].section
        verdict = it.get("verdict") if it else None
        if is_commitment(section) and verdict not in COMMITMENT_OK:
            rv.errors.append("A Commitments line in %s changed without an updated, corrected or expired item. Put it back unless the user's own newer words change it: %s" % (rel, raw.strip()))
        if it is None and os.path.basename(rel) not in NO_AUDIT_NAMES:
            rv.warnings.append("Removed without an item (end archives it): %s: %s" % (rel, raw.strip()))
        if verdict in EXPLAINED_DROP:
            continue
        lost_anchors = []
        for kind, val in sorted(anchors(raw)):
            if (kind == "date" and val not in dates_now) or (kind == "text" and val not in haystack):
                lost_anchors.append(val)
        if lost_anchors:
            rv.warnings.append("No memory file has %s any more (from %s: %s). Put it back unless you removed it on purpose." % (", ".join(lost_anchors), rel, raw.strip()))
    for rel, key, raw in rv.added:
        if os.path.basename(rel) in NO_AUDIT_NAMES:
            continue
        if key not in covered_new:
            rv.warnings.append("Added without an item (the next pass reviews it): %s: %s" % (rel, raw.strip()))
        rel_word = relative_time(raw)
        if rel_word:
            rv.warnings.append("'%s' in a line written in this pass has no date. Write an absolute date: %s: %s" % (rel_word, rel, raw.strip()))
    return rv


def print_review(rv):
    for e in rv.errors:
        print("ERROR " + e)
    for w in rv.warnings:
        print("WARN  " + w)
    filled = sum(rv.verdicts.values())
    counts = ", ".join("%s %d" % (v, rv.verdicts[v]) for v in VERDICTS if rv.verdicts[v])
    print("Items %d, with a verdict %d%s." % (len(rv.items), filled, (": " + counts) if counts else ""))
    if rv.diff:
        print("Changed lines: " + ", ".join("%s -%d +%d" % (rel, m, a) for rel, (m, a) in sorted(rv.diff.items(), key=lambda x: (file_rank(x[0]), x[0]))))
    else:
        print("Changed lines: none")
    print("%d errors, %d warnings." % (len(rv.errors), len(rv.warnings)))


# --------------------------------------------------------------- commands --

def select_items(lines, state, since, today, limit):
    auditable = [ln for ln in lines if ln.audit]
    known = state["lines"]

    def audited(ln):
        rec = known.get(lhash(ln.key))
        return rec.get("audited") if rec else None

    tags = {}
    new = set()
    for ln in auditable:
        t = []
        if audited(ln) is None:
            t.append("new")
            new.add(id(ln))
        crossed = [d for d in deadline_dates(ln.raw) if since.date() <= d < today]
        if crossed:
            t.append("date passed %s" % max(crossed).isoformat())
        word = relative_time(ln.raw)
        if word:
            t.append("relative time")
        if is_commitment(ln.section):
            t.append("commitment")
        if UNVERIFIED in ln.raw:
            t.append("unverified")
        tags[id(ln)] = t

    flagged_kinds = ("date passed", "relative time")
    cands = [ln for ln in auditable if id(ln) in new or any(x.startswith(flagged_kinds) for x in tags[id(ln)])]
    partner = {}
    for a, b, ratio in similar_pairs(cands, auditable):
        partner.setdefault(id(a), []).append(b)
        partner.setdefault(id(b), []).append(a)

    def rank(ln):
        t = tags[id(ln)]
        flagged = any(x.startswith(flagged_kinds) for x in t) or id(ln) in partner
        isnew = id(ln) in new
        tier = 0 if (flagged and isnew) else 1 if flagged else 2 if isnew else 3
        return (tier, audited(ln) or "", file_rank(ln.file), ln.file, ln.no)

    order = sorted(auditable, key=rank)
    chosen = order[:limit]
    chosen_ids = set(id(ln) for ln in chosen)
    for ln in list(chosen):
        for other in partner.get(id(ln), []):
            if id(other) not in chosen_ids and len(chosen) < limit + 5:
                chosen.append(other)
                chosen_ids.add(id(other))
    ids = {}
    items = []
    for n, ln in enumerate(chosen, 1):
        ids[id(ln)] = "I%d" % n
    for ln in chosen:
        t = list(tags[id(ln)])
        for other in partner.get(id(ln), []):
            t.append("similar to %s" % ids.get(id(other), other.ref()))
        items.append({"id": ids[id(ln)], "file": ln.file, "no": ln.no, "section": ln.section,
                      "raw": ln.raw, "key": ln.key, "tags": t})
    never = sum(1 for ln in auditable if id(ln) in new and id(ln) not in chosen_ids)
    return items, never, len(auditable)


def cmd_begin(p, args, now):
    if os.path.isfile(p.snapshot):
        snap = load_snapshot(p)
        if snap is None:
            print("The open pass has an unreadable snapshot at %s. Move it aside, then run begin again." % p.show(p.snapshot))
            return EXIT_STATE
        if not os.path.isfile(p.worksheet):
            write_atomic(p.worksheet, render_worksheet(snap))
            print("Wrote the missing worksheet again from the snapshot.")
        print("A pass is already open since %s. Continue it with %s, then run check and end." % (fmt(parse_time(snap["started"])), p.show(p.worksheet)))
        print("Read the chats since %s." % fmt(parse_time(snap["since"])))
        return EXIT_OPEN
    if os.path.isfile(p.worksheet):
        aside = os.path.join(p.base, "worksheet-abandoned-%s.md" % now.strftime("%Y%m%d-%H%M%S"))
        os.replace(p.worksheet, aside)
        print("Moved a worksheet without a snapshot to %s." % p.show(aside))

    msg = run_mdgit(p, "memory: before dreaming pass")
    if msg:
        print(msg)
    notes = []
    texts = read_scope(p.home, notes)
    for n in notes:
        print("Note: " + n)
    if not texts:
        print("No memory files found under %s. Nothing to review." % p.home)
        return EXIT_STATE
    state = load_state(p)
    if state["last_pass_end"]:
        since = parse_time(state["last_pass_end"])
        since_note = "the end of the last pass"
    else:
        since = now - dt.timedelta(days=FIRST_WINDOW_DAYS)
        since_note = "first pass, last %d days" % FIRST_WINDOW_DAYS
    lines = all_lines(texts)
    items, never, total = select_items(lines, state, since, now.date(), args.limit)
    snap = {"version": 1, "started": now.isoformat(), "since": since.isoformat(), "limit": args.limit,
            "files": texts, "items": items}
    save_snapshot(p, snap)
    write_atomic(p.worksheet, render_worksheet(snap))

    def count(prefix):
        return sum(1 for it in items if any(t.startswith(prefix) for t in it["tags"]))
    print("Opened a dreaming pass at %s." % fmt(now))
    print("Read the chats since %s (%s)." % (fmt(since), since_note))
    print("Worksheet %s has %d items: %d new or changed, %d with a date that passed, %d with relative time, %d similar to another line." % (
        p.show(p.worksheet), len(items), count("new"), count("date passed"), count("relative time"), count("similar to")))
    print("Lines in scope %d. Never reviewed and not in this pass %d." % (total, never))
    print("Fill in the worksheet, repair the files, then run check and end.")
    return EXIT_OK


def cmd_check(p, args, now):
    snap = load_snapshot(p)
    if snap is None:
        print("No pass is open. Run begin first.")
        return EXIT_STATE
    rv = review(p, snap)
    print_review(rv)
    return EXIT_PROBLEMS if rv.errors else EXIT_OK


def cmd_end(p, args, now):
    snap = load_snapshot(p)
    if snap is None:
        print("No pass is open. Run begin first.")
        return EXIT_STATE
    rv = review(p, snap)
    if rv.errors:
        print_review(rv)
        print("The pass is still open. Fix the errors and run end again.")
        return EXIT_PROBLEMS
    started = parse_time(snap["started"])
    stamp = fmt(now)

    # archive every removed or rewritten line, verbatim
    if rv.removed:
        out = []
        if not os.path.isfile(p.archive):
            out.append("# Dreaming archive\n\nLines that dreaming passes removed or rewrote, copied verbatim. Search here before you say something was never known. Remove lines here too when the user asks you to forget them.\n")
        out.append("## Pass %s\n" % fmt(started))
        for rel, key, raw, it in rv.removed:
            why = "%s %s" % (it["id"], it.get("verdict")) if it else "no item"
            out.append("- %s, %s\n  > %s" % (rel, why, raw.strip()))
        with open(p.archive, "a", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n\n")

    # journal: the filled worksheet without its instructions
    with open(p.worksheet, encoding="utf-8", errors="replace") as fh:
        body = worksheet_body(fh.read())
    os.makedirs(p.journal, exist_ok=True)
    jpath = os.path.join(p.journal, "%s.md" % now.strftime("%Y-%m"))
    counts = ", ".join("%s %d" % (v, rv.verdicts[v]) for v in VERDICTS if rv.verdicts[v]) or "no items"
    head = []
    if not os.path.isfile(jpath):
        head.append("# Dreaming journal %s\n" % now.strftime("%Y-%m"))
    head.append("## Pass %s to %s\n" % (fmt(started), stamp))
    head.append("- Chats read since %s." % fmt(parse_time(snap["since"])))
    head.append("- Verdict counts %s." % counts)
    head.append("- Lines archived %d, lines added %d." % (len(rv.removed), len(rv.added)))
    for w in rv.warnings:
        head.append("- Warning at close. " + w)
    with open(jpath, "a", encoding="utf-8") as fh:
        fh.write("\n".join(head) + "\n\n" + body + "\n\n")

    # state
    state = load_state(p)
    now_lines = [ln for ln in all_lines(read_scope(p.home)) if ln.audit]
    today = now.date().isoformat()
    present = set(lhash(ln.key) for ln in now_lines)
    known = state["lines"]
    for h in list(known):
        if h not in present:
            del known[h]
    for ln in now_lines:
        known.setdefault(lhash(ln.key), {"first": today, "audited": None})
    for it in rv.items:
        verdict = it.get("verdict")
        if not verdict or verdict == "unchecked":
            continue
        orig = it.get("orig")
        if orig and orig[1] is not None and lhash(orig[1]) in known:
            known[lhash(orig[1])]["audited"] = today
        nkind, ntext = new_kind(it["fields"].get("new"))
        if nkind == "text" and lhash(key_of(ntext)) in known:
            known[lhash(key_of(ntext))]["audited"] = today
    state["last_pass_end"] = now.isoformat()
    state["passes"] = int(state.get("passes", 0)) + 1
    state["history"].append({"started": snap["started"], "ended": now.isoformat(), "items": len(rv.items),
                             "verdicts": dict(rv.verdicts), "archived": len(rv.removed), "added": len(rv.added)})
    state["history"] = state["history"][-HISTORY_KEEP:]
    write_atomic(p.state, json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True))

    os.remove(p.worksheet)
    os.remove(p.snapshot)
    print("Closed the dreaming pass opened %s." % fmt(started))
    print("Verdict counts %s." % counts)
    print("Lines archived %d to %s, lines added %d. Journal %s." % (len(rv.removed), p.show(p.archive), len(rv.added), p.show(jpath)))
    if rv.diff:
        print("Changed files: " + ", ".join("%s -%d +%d" % (rel, mi, pl) for rel, (mi, pl) in sorted(rv.diff.items(), key=lambda x: (file_rank(x[0]), x[0]))))
    else:
        print("Changed files: none")
    for w in rv.warnings:
        print("WARN  " + w)
    msg = run_mdgit(p, "memory: dreaming pass %s" % now.strftime("%Y-%m-%d"))
    if msg:
        print(msg)
    return EXIT_OK


def cmd_status(p, args, now):
    state = load_state(p)
    snap = load_snapshot(p) if os.path.isfile(p.snapshot) else None
    if snap:
        filled = 0
        total = len(snap["items"])
        if os.path.isfile(p.worksheet):
            with open(p.worksheet, encoding="utf-8", errors="replace") as fh:
                filled = sum(1 for it in parse_worksheet(fh.read()) if clean_verdict(it["fields"].get("verdict")))
        print("A pass is open since %s. Worksheet items %d, with a verdict %d." % (fmt(parse_time(snap["started"])), total, filled))
    else:
        print("No pass is open.")
    if state["last_pass_end"]:
        print("Last pass ended %s. Passes so far %d." % (fmt(parse_time(state["last_pass_end"])), state["passes"]))
        last = state["history"][-1] if state["history"] else None
        if last:
            counts = ", ".join("%s %d" % (v, last["verdicts"].get(v, 0)) for v in VERDICTS if last["verdicts"].get(v))
            print("Last pass verdicts %s. Lines archived %d, added %d." % (counts or "none", last.get("archived", 0), last.get("added", 0)))
    else:
        print("No pass has finished yet.")
    lines = [ln for ln in all_lines(read_scope(p.home)) if ln.audit]
    known = state["lines"]
    never = sum(1 for ln in lines if not (known.get(lhash(ln.key)) or {}).get("audited"))
    dates = sorted((known.get(lhash(ln.key)) or {}).get("audited") for ln in lines if (known.get(lhash(ln.key)) or {}).get("audited"))
    print("Lines in scope %d. Never reviewed %d.%s" % (len(lines), never, (" Oldest review %s." % dates[0]) if dates else ""))
    return EXIT_OK


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bookkeeping for one memory dreaming pass (skill memory_dreaming).")
    ap.add_argument("--now", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("begin", help="snapshot the memory files and write the worksheet")
    b.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="items to review in this pass (default %d)" % DEFAULT_LIMIT)
    sub.add_parser("check", help="compare the files with the snapshot and check the worksheet")
    sub.add_parser("end", help="check, archive removed lines, journal the pass and close it")
    sub.add_parser("status", help="show the open pass and the review queue")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return EXIT_STATE
    if getattr(args, "limit", 1) < 1:
        print("--limit must be at least 1.")
        return EXIT_STATE
    home = os.path.expanduser(os.environ.get("DREAM_HOME") or "~")
    now = parse_time(args.now) if args.now else dt.datetime.now().astimezone()
    p = Paths(home)
    return {"begin": cmd_begin, "check": cmd_check, "end": cmd_end, "status": cmd_status}[args.cmd](p, args, now)


if __name__ == "__main__":
    sys.exit(main())
