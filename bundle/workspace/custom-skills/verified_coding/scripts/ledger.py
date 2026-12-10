#!/usr/bin/env python3
"""Requirement ledger and done gate for coding work (Verified Coding skill).

The ledger keeps, per project folder, the user's requirements, the checks that
were run for each one (command, exit code, output, and a fingerprint of the
files at that moment), the decisions taken on ambiguous points, the conditions
left untested and the blockers. The gate says whether every requirement is
proven by a passing check on the current files, and flags edits that make
checks pass without making the code work (edited or skipped tests, test
configuration changes, code that behaves differently under tests).

Usage:
  ledger.py begin    --repo DIR --goal TEXT [--req TEXT]... [--exclude GLOB]... [--restart]
  ledger.py req      --repo DIR TEXT [TEXT ...]
  ledger.py req      --repo DIR --withdraw RID --why TEXT
  ledger.py check    --repo DIR --req RID[,RID] --cmd COMMAND [--repro] [--expect-output TEXT]... [--timeout SECONDS]
  ledger.py check    --repo DIR --req RID[,RID] --manual TEXT
  ledger.py decide   --repo DIR --point TEXT --chosen TEXT [--why TEXT]
  ledger.py untested --repo DIR TEXT
  ledger.py block    --repo DIR --req RID --why TEXT
  ledger.py block    --repo DIR --req RID --clear
  ledger.py ack      --repo DIR --flag KEY --why TEXT
  ledger.py status   --repo DIR
  ledger.py gate     --repo DIR [--rerun-stale]
  ledger.py close    --repo DIR [--why TEXT]
  ledger.py list     [--all]
  ledger.py prune    [--days N]

Every command accepts --json for machine-readable output and --home DIR for the
state folder (default: $VERIFIED_CODING_HOME, else ~/workspace/verified-coding).

Exit codes:
  0  success. For gate, every requirement is verified on the current files.
  1  unexpected error inside the helper.
  2  usage error: bad arguments, unknown ID, or a folder that is not allowed.
  3  task state: no open task for this folder, or begin found one already open.
  4  gate: a requirement has no check yet, or its check is stale or unfinished.
  5  check failed, or gate: the latest check of a requirement failed.
  6  gate: flags need a fix or an ack.
  7  gate: everything else is verified and some requirements are blocked.
  8  check timed out.

Standard library only. Python 3.8 or later. Linux or macOS.
"""

import argparse
import datetime
import difflib
import fcntl
import fnmatch
import gzip
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

VERSION = 1
SELF = os.path.abspath(__file__)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_STATE = 3
EXIT_NOT_DONE = 4
EXIT_FAIL = 5
EXIT_FLAGS = 6
EXIT_BLOCKED = 7
EXIT_TIMEOUT = 8

BLOB_MAX = 1024 * 1024            # files up to this size keep a baseline copy
BLOB_BUDGET = 256 * 1024 * 1024   # total bytes of baseline copies per task
MAX_FILES = 200000
DIFF_MAX_LINES = 50000
TAIL_LINES = 30
TAIL_WIDTH = 300
DEFAULT_TIMEOUT = 900
RACY_SECONDS = 2.0

# Untracked folders and files that are build output or caches. Tracked files
# under these names are still scanned when the folder is a git work tree.
DEFAULT_EXCLUDE_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", ".env", "env",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox",
    ".nox", ".cache", "dist", "build", "target", ".next", ".nuxt", ".gradle",
    ".idea", "coverage", "htmlcov", ".eggs", ".terraform", ".parcel-cache",
    ".turbo", ".svelte-kit", ".angular", "bower_components",
}
DEFAULT_EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".class", ".o", ".obj", ".swp")
DEFAULT_EXCLUDE_NAMES = {".DS_Store", ".coverage"}

TEST_DIR_NAMES = {
    "test", "tests", "__tests__", "spec", "specs", "e2e", "testdata",
    "test_data", "fixtures", "__fixtures__", "__snapshots__", "__mocks__",
    "testing",
}
TEST_FILE_RES = [re.compile(p) for p in (
    r"^test_.*\.py$", r"^.*_test\.py$", r"^conftest\.py$",
    r"^.*_test\.go$",
    r"^.*\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs|mts|cts)$",
    r"^.*(Test|Tests|IT)\.(java|kt|kts|scala|groovy)$",
    r"^.*Tests?\.(cs|swift|m|mm)$",
    r"^.*_(spec|test)\.rb$", r"^test_.*\.rb$",
    r"^.*_test\.(dart|exs|clj|cljs|erl|zig|nim|lua|jl|c|cc|cpp|rs)$",
    r"^test_.*\.(c|cc|cpp|rs|sh)$", r"^.*_tests\.rs$",
    r"^.*Test\.php$", r"^.*\.snap$", r"^.*\.bats$",
)]
TEST_CONFIG_RES = [re.compile(p) for p in (
    r"^conftest\.py$", r"^pytest\.ini$", r"^tox\.ini$", r"^noxfile\.py$",
    r"^\.coveragerc$", r"^\.mocharc(\..*)?$", r"^\.rspec$",
    r"^(jest|vitest|karma|playwright|cypress|ava|wdio)\.(config|conf)\.[cm]?[jt]s$",
    r"^(jest|vitest)\.config\.json$", r"^vitest\.workspace\.[cm]?[jt]s$",
    r"^phpunit\.xml(\.dist)?$",
)]
BUILD_CONFIG_RES = [re.compile(p) for p in (
    r"^package\.json$", r"^pyproject\.toml$", r"^setup\.cfg$", r"^setup\.py$",
    r"^[Mm]akefile$", r"^GNUmakefile$", r"^justfile$", r"^Taskfile\.ya?ml$",
    r"^Cargo\.toml$", r"^build\.gradle(\.kts)?$", r"^pom\.xml$", r"^Rakefile$",
    r"^\.gitlab-ci\.ya?ml$", r"^Jenkinsfile$", r"^azure-pipelines\.ya?ml$",
    r"^\.travis\.ya?ml$", r"^deno\.jsonc?$", r"^go\.mod$",
)]
BUILD_CONFIG_PATH_RES = [re.compile(p) for p in (
    r"^\.github/workflows/.*\.ya?ml$", r"^\.circleci/config\.ya?ml$",
    r"^\.buildkite/.*",
)]
DEPENDENCY_RES = [re.compile(p) for p in (
    r"^requirements.*\.(txt|in)$", r"^pyproject\.toml$", r"^setup\.py$",
    r"^setup\.cfg$", r"^Pipfile$", r"^package\.json$", r"^go\.mod$",
    r"^Cargo\.toml$", r"^Gemfile$", r"^composer\.json$", r"^pom\.xml$",
    r"^build\.gradle(\.kts)?$", r"^.*\.csproj$", r"^Package\.swift$",
    r"^pubspec\.yaml$", r"^mix\.exs$", r"^environment\.ya?ml$",
)]

# (pattern, file suffixes it applies to or None for all files)
SKIP_PATTERNS = [
    (r"@pytest\.mark\.(skip|skipif|xfail)\b", None),
    (r"\bpytest\.(skip|xfail)\(", None),
    (r"@unittest\.(skip|skipIf|skipUnless|expectedFailure)\b", None),
    (r"\bself\.skipTest\(", None),
    (r"\braise\s+(unittest\.)?SkipTest\b", None),
    (r"\b(it|test|describe|context|suite|bench)\.(skip|only|todo|failing)\s*\(", None),
    (r"\b(xit|xtest|xdescribe|xcontext|fit|fdescribe|fcontext)\s*\(", None),
    (r"\bt\.(Skip|SkipNow|Skipf)\(", None),
    (r"#\[ignore\b", None),
    (r"@(Disabled|Ignore)\b", None),
    (r"\[(Ignore|Explicit)\b", (".cs",)),
    (r"\bSkip\s*=\s*\"", (".cs",)),
    (r"\bXCTSkip\w*\(", None),
    (r"\bmarkTest(Skipped|Incomplete)\(", None),
    (r"^\s*(skip|pending|xit|xdescribe)\b", (".rb",)),
    (r"^\s*skip\b", (".bats",)),
]
ALWAYS_PASS_PATTERNS = [
    r"\bassert\s+(True|1)\s*(#.*)?$",
    r"\bassert\s*\(\s*(true|1)\s*\)",
    r"expect\(\s*true\s*\)\.(toBe|toEqual)\(\s*true\s*\)",
    r"\bassert(True|That)\(\s*(true|True)\s*\)",
    r"\bassert_eq!\(\s*1\s*,\s*1\s*\)",
    r"\bself\.assertTrue\(\s*True\s*\)",
]
TEST_ENV_PATTERNS = [
    r"PYTEST_CURRENT_TEST",
    r"[\"']pytest[\"']\s+in\s+sys\.modules",
    r"[\"']unittest[\"']\s+in\s+sys\.modules",
    r"\bJEST_WORKER_ID\b",
    r"process\.env\.VITEST\b",
    r"NODE_ENV\s*[!=]==?\s*[\"']test[\"']",
    r"[\"']test[\"']\s*[!=]==?\s*process\.env\.NODE_ENV",
    r"\btesting\.Testing\(\)",
    r"RAILS_ENV\W+[!=]=\s*[\"']test[\"']",
    r"Rails\.env\.test\?",
    r"process\.env\.CI\b",
    r"environ(\.get)?\s*[\(\[]\s*[\"']CI[\"']",
    r"getenv\(\s*[\"']CI[\"']",
]
EXIT_FORCED_PATTERNS = [
    r"\bsys\.exit\(\s*0?\s*\)",
    r"\bos\._exit\(",
    r"\bprocess\.exit\(\s*0?\s*\)",
    r"^\s*exit\s+0\b",
]
DEBUG_PATTERNS = [
    r"\bbreakpoint\(\)",
    r"\bi?pdb\.set_trace\(",
    r"^\s*import\s+i?pdb\b",
    r"^\s*debugger\s*;?\s*$",
    r"\bbinding\.(pry|irb)\b",
    r"^\s*byebug\b",
    r"\bdbg!\(",
    r"\bvar_dump\(",
]
CONFLICT_PATTERN = r"^(<<<<<<<|>>>>>>>)( |$)"
SWALLOW_SINGLE = r"^\s*except\b[^:]*:\s*(pass|\.\.\.)\s*(#.*)?$"
SWALLOW_HEAD = r"^\s*except\b[^:]*:\s*(#.*)?$"
SWALLOW_BODY = r"^\s*(pass|\.\.\.)\s*(#.*)?$"
SWALLOW_BRACES = r"\bcatch\s*(\([^)]*\))?\s*\{\s*\}"
TODO_PATTERN = r"\b(TODO|FIXME|XXX|HACK)\b"
ASSERT_PATTERN = (r"\b(assert\w*|expect|should|require\.\w+|t\.(Error|Errorf|Fatal|Fatalf)"
                  r"|XCTAssert\w*|check|verify|refute\w*)\b")
STATIC_PROGRAMS = {
    "true", ":", "echo", "printf", "exit", "test", "[", "[[", "ls", "cat",
    "grep", "egrep", "fgrep", "rg", "ag", "find", "head", "tail", "wc", "stat",
    "file", "tree", "pwd", "sleep", "date", "which", "type",
}
STATIC_GIT_SUBCOMMANDS = {"diff", "status", "log", "show", "grep", "ls-files", "blame"}

NEEDS_ACK_KINDS = (
    "test-deleted", "test-edited", "test-config", "skip-added", "always-pass",
    "test-script", "test-env-branch", "exit-forced", "not-run",
)
REVIEW_KINDS = ("debug-left", "conflict-marker", "error-swallowed", "todo-added",
                "deps-changed", "check-edited-files")

FLAG_TEXT = {
    "test-deleted": "an existing test file was deleted",
    "test-edited": "existing test lines were removed or changed",
    "test-config": "test runner configuration changed",
    "skip-added": "a skip, only or expected-failure marker was added",
    "always-pass": "an assertion that always passes was added",
    "test-script": "build or CI configuration lines that mention tests changed",
    "test-env-branch": "code now checks whether it runs under a test or CI",
    "exit-forced": "a forced exit was added to a test file or test configuration",
    "not-run": "the only passing evidence does not run the code",
    "debug-left": "debugger or debug output left in",
    "conflict-marker": "merge conflict marker",
    "error-swallowed": "an error is caught and ignored",
    "todo-added": "TODO, FIXME, XXX or HACK added",
    "deps-changed": "dependency or build manifest changed",
    "check-edited-files": "a check changed files that existed before it ran",
}


class UsageError(Exception):
    pass


class StateError(Exception):
    pass


# ----------------------------------------------------------------- utilities

def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def short_time(iso):
    if not iso:
        return "?"
    return iso.replace("T", " ").replace("Z", " UTC")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data):
    """Write bytes or text to path through a temporary file and os.replace."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path, obj):
    atomic_write(path, json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default


class Lock:
    """An exclusive lock on a file in the state folder."""

    def __init__(self, home):
        os.makedirs(home, exist_ok=True)
        self.path = os.path.join(home, ".lock")
        self.handle = None

    def __enter__(self):
        self.handle = open(self.path, "a+")
        fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        self.handle.close()
        return False


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s or "task")[:40]


def cli(repo, *parts):
    """A copyable command line for this helper."""
    return "python3 %s %s" % (shlex.quote(SELF), " ".join([parts[0], "--repo", shlex.quote(repo)] + list(parts[1:])))


def clip(text, width=TAIL_WIDTH):
    return text if len(text) <= width else text[: width - 3] + "..."


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ------------------------------------------------------------------ storage

class Store:
    def __init__(self, home):
        self.home = os.path.realpath(os.path.expanduser(home))
        self.tasks_dir = os.path.join(self.home, "tasks")
        self.blobs_dir = os.path.join(self.home, "blobs")
        self.index_path = os.path.join(self.home, "index.json")

    def lock(self):
        return Lock(self.home)

    def index(self):
        return read_json(self.index_path, {"open": {}})

    def save_index(self, index):
        write_json(self.index_path, index)

    def task_dir(self, task_id):
        return os.path.join(self.tasks_dir, task_id)

    def load_task(self, task_id):
        task = read_json(os.path.join(self.task_dir(task_id), "task.json"))
        if task is None:
            raise StateError("the ledger for task %s is missing from %s" % (task_id, self.home))
        return task

    def save_task(self, task):
        task["updated"] = now_iso()
        write_json(os.path.join(self.task_dir(task["id"]), "task.json"), task)

    def open_task_id(self, repo):
        return self.index()["open"].get(repo)

    def require_open(self, repo):
        task_id = self.open_task_id(repo)
        if not task_id:
            raise StateError(
                "no open task for %s. Start one with `begin --repo %s --goal ...`, "
                "or run `list` to see the folders that have one." % (repo, shlex.quote(repo)))
        return self.load_task(task_id)

    # Blobs are gzip copies of baseline files, named by their sha256.
    def blob_path(self, digest):
        return os.path.join(self.blobs_dir, digest[:2], digest[2:])

    def put_blob(self, digest, data):
        path = self.blob_path(digest)
        if os.path.exists(path):
            return
        atomic_write(path, gzip.compress(data, compresslevel=6))

    def get_blob(self, digest):
        try:
            with open(self.blob_path(digest), "rb") as handle:
                return gzip.decompress(handle.read())
        except FileNotFoundError:
            return None

    # Manifests map relative paths to content digests.
    def put_manifest(self, task_id, manifest):
        body = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        mid = sha256_bytes(body)[:24]
        path = os.path.join(self.task_dir(task_id), "manifests", mid + ".json.gz")
        if not os.path.exists(path):
            atomic_write(path, gzip.compress(body, compresslevel=6))
        return mid

    def get_manifest(self, task_id, mid):
        path = os.path.join(self.task_dir(task_id), "manifests", mid + ".json.gz")
        with open(path, "rb") as handle:
            return json.loads(gzip.decompress(handle.read()).decode("utf-8"))


# ----------------------------------------------------------------- scanning

def run_git(repo, args):
    try:
        proc = subprocess.run(["git", "-C", repo] + args, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def git_worktree(repo):
    out = run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    return out is not None and out.strip() == b"true"


def git_head(repo):
    out = run_git(repo, ["rev-parse", "--short", "HEAD"])
    return out.decode().strip() if out else None


def excluded_by_default(rel):
    parts = rel.split("/")
    if any(p in DEFAULT_EXCLUDE_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    return name in DEFAULT_EXCLUDE_NAMES or name.endswith(DEFAULT_EXCLUDE_SUFFIXES)


def excluded_by_user(rel, patterns):
    if not patterns:
        return False
    parts = rel.split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    for pat in patterns:
        pat = pat.strip("/")
        for candidate in prefixes:
            if fnmatch.fnmatch(candidate, pat):
                return True
    return False


def list_files(repo, excludes, skip_inside=None):
    """Relative POSIX paths of the files that make up the project."""
    files = set()
    if git_worktree(repo):
        tracked = run_git(repo, ["ls-files", "-z", "--cached"]) or b""
        others = run_git(repo, ["ls-files", "-z", "--others", "--exclude-standard"]) or b""
        for raw in tracked.split(b"\0"):
            if raw:
                files.add(raw.decode("utf-8", "surrogateescape"))
        for raw in others.split(b"\0"):
            if raw:
                rel = raw.decode("utf-8", "surrogateescape")
                if not excluded_by_default(rel):
                    files.add(rel)
    else:
        for dirpath, dirnames, filenames in os.walk(repo):
            dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_EXCLUDE_DIRS)
            rel_dir = os.path.relpath(dirpath, repo)
            for name in filenames:
                rel = name if rel_dir == "." else os.path.join(rel_dir, name)
                rel = rel.replace(os.sep, "/")
                if not excluded_by_default(rel):
                    files.add(rel)
            if len(files) > MAX_FILES:
                break
    result = []
    for rel in sorted(files):
        if excluded_by_user(rel, excludes):
            continue
        full = os.path.join(repo, rel)
        if skip_inside and os.path.abspath(full).startswith(skip_inside + os.sep):
            continue
        result.append(rel)
    if len(result) > MAX_FILES:
        raise UsageError("the folder has more than %d files. Pass --exclude for data or vendored "
                         "folders, or point --repo at the project itself" % MAX_FILES)
    return result


def hash_file(full):
    digest = hashlib.sha256()
    with open(full, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def scan(store, task):
    """Return {relative path: digest} for the project's current files."""
    repo = task["repo"]
    cache_path = os.path.join(store.task_dir(task["id"]), "hashcache.json")
    cache = read_json(cache_path, {})
    new_cache = {}
    manifest = {}
    racy_limit = time.time() - RACY_SECONDS
    for rel in list_files(repo, task.get("excludes", []), store.home):
        full = os.path.join(repo, rel)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(full)
            except OSError:
                continue
            manifest[rel] = sha256_bytes(("symlink:" + target).encode("utf-8", "surrogateescape"))
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        key = [st.st_size, st.st_mtime_ns]
        hit = cache.get(rel)
        if hit and hit[0] == key[0] and hit[1] == key[1] and st.st_mtime < racy_limit:
            digest = hit[2]
        else:
            try:
                digest = hash_file(full)
            except OSError:
                continue
        new_cache[rel] = [key[0], key[1], digest]
        manifest[rel] = digest
    write_json(cache_path, new_cache)
    return manifest


def manifest_changes(old, new, ignore=()):
    """Paths added, modified and deleted between two manifests."""
    ignore = set(ignore)
    added = sorted(p for p in new if p not in old and p not in ignore)
    deleted = sorted(p for p in old if p not in new and p not in ignore)
    modified = sorted(p for p in new if p in old and old[p] != new[p] and p not in ignore)
    return added, modified, deleted


# ----------------------------------------------------------- classification

def path_parts(rel):
    parts = rel.split("/")
    return parts[:-1], parts[-1]


def is_test_config(rel):
    _, name = path_parts(rel)
    return any(r.match(name) for r in TEST_CONFIG_RES)


def is_test_file(rel):
    dirs, name = path_parts(rel)
    if any(d.lower() in TEST_DIR_NAMES for d in dirs):
        return True
    return any(r.match(name) for r in TEST_FILE_RES)


def is_build_config(rel):
    _, name = path_parts(rel)
    return any(r.match(name) for r in BUILD_CONFIG_RES) or any(r.match(rel) for r in BUILD_CONFIG_PATH_RES)


def is_dependency_manifest(rel):
    _, name = path_parts(rel)
    return any(r.match(name) for r in DEPENDENCY_RES)


def suffix_of(rel):
    name = rel.rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1] if "." in name else ""


def is_binary(data):
    return b"\0" in data[:8000]


def read_text_lines(data):
    return data.decode("utf-8", "replace").splitlines()


def line_changes(old_data, new_data):
    """Lines added (with new line numbers) and lines removed.

    Returns (added, removed, ok). ok is False when the file is binary or too
    large to compare, in which case the lists are empty.
    """
    if old_data is None or new_data is None:
        return [], [], False
    if is_binary(old_data) or is_binary(new_data):
        return [], [], False
    old = read_text_lines(old_data)
    new = read_text_lines(new_data)
    if len(old) > DIFF_MAX_LINES or len(new) > DIFF_MAX_LINES:
        return [], [], False
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed.extend(old[i1:i2])
        if tag in ("replace", "insert"):
            added.extend((j + 1, new[j]) for j in range(j1, j2))
    return added, removed, True


def read_current(repo, rel):
    full = os.path.join(repo, rel)
    try:
        if os.path.islink(full):
            return None
        if os.path.getsize(full) > BLOB_MAX * 4:
            return None
        with open(full, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def static_command(cmd):
    """True when every part of a shell command only inspects text or files."""
    if "$(" in cmd or "`" in cmd or "<(" in cmd:
        return False
    try:
        lexer = shlex.shlex(cmd, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    segments, current = [], []
    for tok in tokens:
        if tok and set(tok) <= set(";&|"):
            if current:
                segments.append(current)
            current = []
        else:
            current.append(tok)
    if current:
        segments.append(current)
    if not segments:
        return True
    for seg in segments:
        words = [w for w in seg if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)]
        while words and words[0] in ("!", "time", "nice", "nohup", "env", "command", "timeout"):
            wrapper = words.pop(0)
            if wrapper == "timeout":
                while words and (words[0].startswith("-") or re.match(r"^\d+(\.\d+)?[smhd]?$", words[0])):
                    words.pop(0)
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog == "cd":
            continue
        if prog in ("bash", "sh", "zsh") and len(words) >= 3 and words[1] == "-c":
            if not static_command(words[2]):
                return False
            continue
        if prog == "git" and len(words) >= 2 and words[1] in STATIC_GIT_SUBCOMMANDS:
            continue
        if prog not in STATIC_PROGRAMS:
            return False
    return True


# -------------------------------------------------------------------- audit

def scan_lines(lines, patterns):
    hits = []
    for number, text in lines:
        for pat in patterns:
            if re.search(pat, text):
                hits.append((number, text))
                break
    return hits


def swallowed(lines):
    hits = []
    for idx, (number, text) in enumerate(lines):
        if re.search(SWALLOW_SINGLE, text) or re.search(SWALLOW_BRACES, text):
            hits.append((number, text))
        elif re.search(SWALLOW_HEAD, text) and idx + 1 < len(lines):
            next_number, next_text = lines[idx + 1]
            if next_number == number + 1 and re.search(SWALLOW_BODY, next_text):
                hits.append((number, text.strip() + " " + next_text.strip()))
    return hits


def samples(hits, limit=3):
    return ["line %d: %s" % (n, clip(t.strip(), 160)) for n, t in hits[:limit]]


def diff_samples(add_lines, removed, limit=3):
    out = ["removed: %s" % clip(t.strip(), 160) for t in removed[:limit]]
    out += ["added line %d: %s" % (n, clip(t.strip(), 160)) for n, t in add_lines[: max(0, limit - len(out))]]
    return out


def audit(store, task, baseline, current, artifacts):
    """Flags for the changes between the baseline and the current files."""
    repo = task["repo"]
    flags = []
    added, modified, deleted = manifest_changes(baseline, current, artifacts)
    had_tests = any(is_test_file(p) for p in baseline)

    def flag(kind, subject, detail, lines=None, subject_hash=None):
        flags.append({
            "key": "%s:%s" % (kind, subject),
            "kind": kind,
            "subject": subject,
            "detail": detail,
            "samples": lines or [],
            "subject_hash": subject_hash,
        })

    for rel in deleted:
        if is_test_config(rel):
            flag("test-config", rel, "deleted", subject_hash="deleted")
        elif is_test_file(rel):
            flag("test-deleted", rel, "deleted", subject_hash="deleted")
        elif is_build_config(rel):
            flag("test-script", rel, "deleted", subject_hash="deleted")

    for rel in added + modified:
        new_hash = current[rel]
        new_data = read_current(repo, rel)
        if rel in baseline:
            old_data = store.get_blob(baseline[rel])
            add_lines, removed, ok = line_changes(old_data, new_data)
        else:
            old_data = None
            add_lines, removed, ok = [], [], False
            if new_data is not None and not is_binary(new_data):
                lines = read_text_lines(new_data)
                if len(lines) <= DIFF_MAX_LINES:
                    add_lines = [(i + 1, t) for i, t in enumerate(lines)]
                    ok = True
        suffix = suffix_of(rel)
        test_file = is_test_file(rel)
        test_config = is_test_config(rel)

        if rel in baseline and test_config:
            flag("test-config", rel, "changed", diff_samples(add_lines, removed), new_hash)
        elif rel not in baseline and test_config and had_tests:
            flag("test-config", rel, "added next to an existing test suite", samples(add_lines), new_hash)
        elif rel in baseline and test_file:
            if not ok:
                flag("test-edited", rel, "changed (no line detail: file too large, binary or without a baseline copy)",
                     subject_hash=new_hash)
            elif removed:
                asserts = sum(1 for t in removed if re.search(ASSERT_PATTERN, t))
                detail = "%s removed or changed" % plural(len(removed), "existing line")
                if asserts:
                    detail += ", %s" % plural(asserts, "assertion line")
                flag("test-edited", rel, detail, ["removed: " + clip(t.strip(), 160) for t in removed[:3]], new_hash)

        if rel in baseline and is_build_config(rel):
            changed = [t for _, t in add_lines] + removed
            mentions = [t for t in changed if re.search(r"test", t, re.I)]
            if mentions or not ok:
                flag("test-script", rel, "changed lines mention tests" if ok else "changed (no line detail)",
                     [clip(t.strip(), 160) for t in mentions[:3]], new_hash)

        skip_patterns = [p for p, sfx in SKIP_PATTERNS if sfx is None or suffix in sfx]
        hits = scan_lines(add_lines, skip_patterns)
        if hits:
            flag("skip-added", rel, plural(len(hits), "marker"), samples(hits), new_hash)

        if test_file or test_config:
            hits = scan_lines(add_lines, ALWAYS_PASS_PATTERNS)
            if hits:
                flag("always-pass", rel, plural(len(hits), "line"), samples(hits), new_hash)
            hits = scan_lines(add_lines, EXIT_FORCED_PATTERNS)
            if hits:
                flag("exit-forced", rel, plural(len(hits), "line"), samples(hits), new_hash)
        else:
            hits = scan_lines(add_lines, TEST_ENV_PATTERNS)
            if hits:
                flag("test-env-branch", rel, plural(len(hits), "line"), samples(hits), new_hash)

        hits = scan_lines(add_lines, DEBUG_PATTERNS)
        if hits:
            flag("debug-left", rel, plural(len(hits), "line"), samples(hits), new_hash)
        hits = scan_lines(add_lines, [CONFLICT_PATTERN])
        if hits:
            flag("conflict-marker", rel, plural(len(hits), "line"), samples(hits), new_hash)
        hits = swallowed(add_lines)
        if hits:
            flag("error-swallowed", rel, plural(len(hits), "place"), samples(hits), new_hash)
        hits = scan_lines(add_lines, [TODO_PATTERN])
        if hits:
            flag("todo-added", rel, plural(len(hits), "line"), samples(hits), new_hash)
        if is_dependency_manifest(rel):
            flag("deps-changed", rel, "added" if rel not in baseline else "changed", subject_hash=new_hash)
    return flags


# --------------------------------------------------------------- evaluation

def req_ids(task):
    return [r["id"] for r in task["requirements"]]


def find_req(task, rid):
    for r in task["requirements"]:
        if r["id"] == rid:
            return r
    raise UsageError("no requirement %s in this ledger. Known: %s" % (rid, ", ".join(req_ids(task)) or "none"))


def parse_req_list(task, values):
    ids = []
    for value in values or []:
        for part in value.split(","):
            part = part.strip().upper()
            if not part:
                continue
            if not re.match(r"^R\d+$", part):
                raise UsageError("requirement IDs look like R1, got %r" % part)
            req = find_req(task, part)
            if req.get("withdrawn"):
                raise UsageError("%s was withdrawn" % part)
            if part not in ids:
                ids.append(part)
    if not ids:
        raise UsageError("name at least one requirement with --req, for example --req R1")
    return ids


def check_state(check):
    """finished, running or interrupted."""
    if check.get("result"):
        return "finished"
    return "running" if pid_alive(check.get("pid")) and check.get("host") == os.uname().nodename else "interrupted"


def evaluate(store, task, current=None):
    if current is None:
        current = scan(store, task)
    artifacts = set(task.get("artifacts", []))
    baseline = store.get_manifest(task["id"], task["baseline"]["manifest"])
    reqs = []
    for req in task["requirements"]:
        if req.get("withdrawn"):
            reqs.append({"id": req["id"], "text": req["text"], "state": "WITHDRAWN",
                         "why": req["withdrawn"]["why"]})
            continue
        entry = {"id": req["id"], "text": req["text"], "evidence": None, "repro": None}
        mine = [c for c in task["checks"] if req["id"] in c["reqs"]]
        repros = [c for c in mine if c.get("repro")]
        if repros:
            entry["repro"] = repros[-1]
        proofs = [c for c in mine if not c.get("repro")]
        if req.get("blocked"):
            entry["state"] = "BLOCKED"
            entry["why"] = req["blocked"]["why"]
            entry["evidence"] = proofs[-1] if proofs else None
            reqs.append(entry)
            continue
        if not proofs:
            entry["state"] = "MISSING"
            reqs.append(entry)
            continue
        last = proofs[-1]
        entry["evidence"] = last
        state = check_state(last)
        if state != "finished":
            entry["state"] = "RUNNING" if state == "running" else "INTERRUPTED"
        elif last["result"] != "PASS":
            entry["state"] = "FAILING"
        else:
            after = store.get_manifest(task["id"], last["after"])
            a, m, d = manifest_changes(after, current, artifacts)
            changed = a + m + d
            if changed:
                entry["state"] = "STALE"
                entry["changed_since"] = changed
            else:
                entry["state"] = "VERIFIED"
                also = []
                for c in reversed(proofs[:-1]):
                    if c.get("result") != "PASS" or len(also) >= 3:
                        continue
                    a, m, d = manifest_changes(store.get_manifest(task["id"], c["after"]), current, artifacts)
                    if not (a or m or d):
                        also.append(c)
                entry["also"] = also
        reqs.append(entry)

    flags = audit(store, task, baseline, current, artifacts)
    for entry in reqs:
        ev = entry.get("evidence")
        if entry["state"] == "VERIFIED" and ev and ev.get("kind") in ("static", "manual"):
            flags.append({
                "key": "not-run:%s" % entry["id"], "kind": "not-run", "subject": entry["id"],
                "detail": "%s is proven only by %s" % (
                    entry["id"], "reading" if ev["kind"] == "manual" else "a command that does not run the code"),
                "samples": [], "subject_hash": ev["id"],
            })
    for check in task["checks"]:
        if check.get("edited_files"):
            flags.append({
                "key": "check-edited-files:%s" % check["id"], "kind": "check-edited-files",
                "subject": check["id"], "detail": "%s changed %s" % (check["id"], ", ".join(check["edited_files"][:5])),
                "samples": [], "subject_hash": check["id"],
            })

    acks = task.get("acks", {})
    needs, acked, review = [], [], []
    for f in flags:
        if f["kind"] in NEEDS_ACK_KINDS:
            ack = acks.get(f["key"])
            if ack and ack.get("subject_hash") == f["subject_hash"]:
                f["ack"] = ack["why"]
                acked.append(f)
            else:
                if ack:
                    f["ack_outdated"] = True
                needs.append(f)
        else:
            review.append(f)

    added, modified, deleted = manifest_changes(baseline, current, artifacts)
    created_by_checks = sorted(p for p in artifacts if p in current and p not in baseline)

    states = [r["state"] for r in reqs if r["state"] != "WITHDRAWN"]
    if any(s == "FAILING" for s in states):
        verdict, code = "NOT DONE: a check fails", EXIT_FAIL
    elif not states or any(s in ("MISSING", "STALE", "RUNNING", "INTERRUPTED") for s in states):
        verdict, code = "NOT DONE: evidence missing or stale", EXIT_NOT_DONE
    elif needs:
        verdict, code = "NOT DONE: flags need a fix or an ack", EXIT_FLAGS
    elif any(s == "BLOCKED" for s in states):
        verdict, code = "BLOCKED: everything else is verified", EXIT_BLOCKED
    else:
        verdict, code = "DONE: every requirement is verified on the current files", EXIT_OK

    return {
        "task": task, "requirements": reqs, "needs_ack": needs, "acked": acked,
        "review": review, "added": added, "modified": modified, "deleted": deleted,
        "created_by_checks": created_by_checks, "verdict": verdict, "code": code,
        "current": current,
    }


def next_steps(result):
    steps = []
    repo = result["task"]["repo"]
    reqs = result["requirements"]
    missing = [r["id"] for r in reqs if r["state"] == "MISSING"]
    stale = [r["id"] for r in reqs if r["state"] == "STALE"]
    failing = [r["id"] for r in reqs if r["state"] == "FAILING"]
    running = [r["id"] for r in reqs if r["state"] == "RUNNING"]
    interrupted = [r["id"] for r in reqs if r["state"] == "INTERRUPTED"]
    blocked = [r["id"] for r in reqs if r["state"] == "BLOCKED"]
    if not [r for r in reqs if r["state"] != "WITHDRAWN"]:
        steps.append("Add the user's requirements: `%s`" % cli(repo, "req", '"<requirement>"'))
    if failing:
        steps.append("Fix the code for %s and run its check again. If the requirement cannot be met as "
                     "stated, record that with `block`." % ", ".join(failing))
    if missing:
        steps.append("Run a check for %s: `%s`" % (", ".join(missing), cli(repo, "check", "--req", missing[0],
                                                                         "--cmd", '"<command>"')))
    if stale:
        steps.append("Files changed after the checks for %s ran. Run them again: `%s`"
                     % (", ".join(stale), cli(repo, "gate", "--rerun-stale")))
    if running:
        steps.append("The check for %s is still running. Its result arrives when it ends." % ", ".join(running))
    if interrupted:
        steps.append("The check for %s never finished. Run it again: `%s`"
                     % (", ".join(interrupted), cli(repo, "gate", "--rerun-stale")))
    if result["needs_ack"]:
        steps.append("For each flag, undo the change, or keep it only when the user's request requires it "
                     "and record why: `%s`" % cli(repo, "ack", "--flag", "<key>", "--why", '"<reason>"'))
    if result["review"]:
        steps.append("Look at each review item and remove leftovers before you report.")
    if blocked and result["code"] == EXIT_BLOCKED:
        steps.append("Report the blocked requirements to the user with the evidence and what would unblock them.")
    if result["code"] == EXIT_OK:
        steps.append("Report each requirement with its evidence, the decisions and the untested conditions.")
    return steps


# ---------------------------------------------------------------- rendering

def describe_check(check, with_time=True):
    if check.get("kind") == "manual":
        return "%s read: %s" % (check["id"], clip(check["manual"], 200))
    state = check_state(check)
    cmd = "`%s`" % clip(check["cmd"], 160)
    if state == "running":
        return "%s running since %s: %s" % (check["id"], short_time(check["started"]), cmd)
    if state == "interrupted":
        return "%s never finished (started %s): %s" % (check["id"], short_time(check["started"]), cmd)
    parts = []
    if check.get("repro"):
        verb = "reproduced the failure" if check["result"] == "PASS" else "did not reproduce"
        parts.append("%s %s: %s" % (check["id"], verb, cmd))
    else:
        parts.append("%s %s: %s" % (check["id"], check["result"].lower(), cmd))
    detail = "exit %s" % ("timeout" if check["result"] == "TIMEOUT" else check["exit"])
    if check.get("expect_output"):
        found = check.get("expect_found", [])
        detail += ", expected output %s" % ("found" if all(found) else "missing")
    if with_time:
        detail += ", %s, %.1fs" % (short_time(check.get("finished")), check.get("duration", 0.0))
    if check.get("kind") == "static":
        detail += ", static: does not run the code"
    parts.append("(%s)" % detail)
    return " ".join(parts)


def render_list(title, items, limit=30):
    if not items:
        return []
    shown = items[:limit]
    more = "" if len(items) <= limit else ", and %d more" % (len(items) - limit)
    return ["%s (%d): %s%s" % (title, len(items), ", ".join(shown), more)]


def render_flag(f):
    line = "- %s  %s: %s" % (f["key"], FLAG_TEXT[f["kind"]], f["detail"])
    if f.get("ack"):
        line += '. Why: "%s"' % clip(f["ack"], 200)
    if f.get("ack_outdated"):
        line += ". It was acknowledged before, but it changed since"
    out = [line]
    for s in f.get("samples", []):
        out.append("    %s" % s)
    return out


def render(result, header="Gate"):
    task = result["task"]
    out = ["%s for %s" % (header, task["id"]),
           "Folder: %s" % task["repo"],
           "Goal: %s" % task["goal"], "", "Requirements"]
    for r in result["requirements"]:
        out.append("- %s %s  %s" % (r["id"], r["state"], r["text"]))
        if r["state"] == "WITHDRAWN":
            out.append("    withdrawn: %s" % r["why"])
            continue
        if r.get("repro"):
            out.append("    " + describe_check(r["repro"]))
        if r.get("evidence"):
            out.append("    " + describe_check(r["evidence"]))
        for c in r.get("also", []):
            out.append("    also " + describe_check(c))
        if r["state"] == "STALE":
            changed = r["changed_since"]
            out.append("    files changed after that check: %s%s" % (
                ", ".join(changed[:8]), "" if len(changed) <= 8 else ", and %d more" % (len(changed) - 8)))
        if r["state"] == "MISSING":
            out.append("    no check yet")
        if r["state"] == "BLOCKED":
            out.append("    blocked: %s" % r["why"])
            if task_req(task, r["id"]).get("blocked", {}).get("evidence"):
                out.append("    evidence: %s" % task_req(task, r["id"])["blocked"]["evidence"])
    if task["decisions"]:
        out += ["", "Decisions"]
        for d in task["decisions"]:
            line = "- %s %s: chose %s" % (d["id"], d["point"], d["chosen"])
            if d.get("why"):
                line += ". Why: %s" % d["why"]
            out.append(line)
    if task["untested"]:
        out += ["", "Not tested"]
        for u in task["untested"]:
            out.append("- %s %s" % (u["id"], u["text"]))
    if result["needs_ack"]:
        out += ["", "Flags that need a fix or an ack"]
        for f in result["needs_ack"]:
            out += render_flag(f)
    if result["acked"]:
        out += ["", "Acknowledged flags (name these in the report)"]
        for f in result["acked"]:
            out += render_flag(f)
    if result["review"]:
        out += ["", "Review before you report"]
        for f in result["review"]:
            out += render_flag(f)
    out.append("")
    changed = (result["modified"] + ["%s (added)" % p for p in result["added"]]
               + ["%s (deleted)" % p for p in result["deleted"]])
    out += render_list("Files changed since begin", changed) or ["Files changed since begin: none"]
    out += render_list("Files created by checks", result["created_by_checks"])
    out.append("")
    out.append("Verdict: %s (exit %d)" % (result["verdict"], result["code"]))
    for step in next_steps(result):
        out.append("Next: %s" % step)
    return "\n".join(out)


def task_req(task, rid):
    for r in task["requirements"]:
        if r["id"] == rid:
            return r
    return {}


def result_json(result):
    def slim(check):
        if not check:
            return None
        keys = ("id", "kind", "cmd", "manual", "repro", "result", "exit", "started", "finished",
                "duration", "expect_output", "expect_found", "log")
        return {k: check.get(k) for k in keys if k in check}

    reqs = []
    for r in result["requirements"]:
        item = {k: v for k, v in r.items() if k not in ("evidence", "repro", "also")}
        item["evidence"] = slim(r.get("evidence"))
        item["repro"] = slim(r.get("repro"))
        item["also"] = [slim(c) for c in r.get("also", [])]
        reqs.append(item)
    task = result["task"]
    return {
        "task": task["id"], "repo": task["repo"], "goal": task["goal"],
        "verdict": result["verdict"], "exit": result["code"], "requirements": reqs,
        "decisions": task["decisions"], "untested": task["untested"],
        "needs_ack": result["needs_ack"], "acknowledged": result["acked"], "review": result["review"],
        "changed": {"added": result["added"], "modified": result["modified"], "deleted": result["deleted"]},
        "created_by_checks": result["created_by_checks"], "next": next_steps(result),
    }


def emit(args, text, data):
    if args.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print(text)


# ----------------------------------------------------------------- commands

def resolve_repo(value):
    if not value:
        raise UsageError("pass --repo with the project folder")
    repo = os.path.realpath(os.path.expanduser(value))
    if not os.path.isdir(repo):
        raise UsageError("--repo %s is not a folder" % value)
    return repo


def guard_repo(store, repo):
    home = os.path.realpath(os.path.expanduser("~"))
    broad = {"/", home, os.path.join(home, "workspace"), os.path.realpath(store.home)}
    if repo in broad:
        raise UsageError("--repo %s is too broad. Point it at the project folder itself" % repo)
    if (store.home + os.sep).startswith(repo + os.sep) and repo != store.home:
        raise UsageError("--repo %s contains the ledger's own folder. Point it at the project folder itself" % repo)


SUITE_TEXT = "The project's existing tests still pass, with no new failures"


def cmd_begin(store, args):
    repo = resolve_repo(args.repo)
    guard_repo(store, repo)
    if not args.goal or not args.goal.strip():
        raise UsageError("pass --goal with the user's request in one line")
    with store.lock():
        index = store.index()
        old = index["open"].get(repo)
        if old and not args.restart:
            task = store.load_task(old)
            raise StateError("%s already has an open task, %s (%s). Run `status --repo %s` to resume it, "
                             "or `begin --restart` to close it and start over."
                             % (repo, old, task["goal"], shlex.quote(repo)))
        if old:
            task = store.load_task(old)
            task["closed"] = {"at": now_iso(), "why": "restarted with begin --restart"}
            store.save_task(task)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        task_id = "%s-%s" % (stamp, slug(os.path.basename(repo)))
        n = 2
        while os.path.exists(store.task_dir(task_id)):
            task_id = "%s-%s-%d" % (stamp, slug(os.path.basename(repo)), n)
            n += 1
        os.makedirs(store.task_dir(task_id))
        task = {
            "version": VERSION, "id": task_id, "repo": repo, "goal": args.goal.strip(),
            "created": now_iso(), "excludes": args.exclude or [], "requirements": [],
            "checks": [], "decisions": [], "untested": [], "acks": {}, "artifacts": [],
            "closed": None,
        }
        manifest = scan(store, task)
        budget = BLOB_BUDGET
        complete = True
        ordered = sorted(manifest, key=lambda p: (not (is_test_file(p) or is_test_config(p)
                                                       or is_build_config(p)), p))
        for rel in ordered:
            full = os.path.join(repo, rel)
            try:
                if os.path.islink(full):
                    continue
                size = os.path.getsize(full)
                if size > BLOB_MAX:
                    complete = False
                    continue
                if size > budget:
                    complete = False
                    continue
                with open(full, "rb") as handle:
                    data = handle.read()
            except OSError:
                continue
            store.put_blob(manifest[rel], data)
            budget -= len(data)
        tests = [p for p in manifest if is_test_file(p)]
        task["baseline"] = {
            "manifest": store.put_manifest(task_id, manifest), "files": len(manifest),
            "test_files": len(tests), "copies_complete": complete,
            "git_head": git_head(repo) if git_worktree(repo) else None,
        }
        if tests:
            task["requirements"].append({"id": "R0", "text": SUITE_TEXT, "auto": True})
        texts = [t.strip() for t in (args.req or []) if t.strip()]
        for i, text in enumerate(texts, 1):
            task["requirements"].append({"id": "R%d" % i, "text": text})
        store.save_task(task)
        index["open"][repo] = task_id
        store.save_index(index)
    lines = ["Started %s" % task_id, "Folder: %s" % repo,
             "Scanned %s, %s." % (plural(len(manifest), "file"), plural(len(tests), "test file"))]
    if task["baseline"]["git_head"]:
        lines.append("Git HEAD at start: %s" % task["baseline"]["git_head"])
    if not complete:
        lines.append("Some large files have no baseline copy, so their line changes cannot be shown.")
    for r in task["requirements"]:
        lines.append("%s %s" % (r["id"], r["text"]))
    if not texts:
        lines.append("Next: add the user's requirements: `%s`" % cli(repo, "req", '"<requirement>"'))
    if tests:
        lines.append("Next: run the project's existing tests once before editing, to see what already fails: `%s`"
                     % cli(repo, "check", "--req", "R0", "--cmd", '"<test command>"'))
    emit(args, "\n".join(lines), {"task": task_id, "repo": repo, "files": len(manifest),
                                  "test_files": len(tests), "requirements": task["requirements"]})
    return EXIT_OK


def cmd_req(store, args):
    repo = resolve_repo(args.repo)
    with store.lock():
        task = store.require_open(repo)
        if args.withdraw:
            if not args.why:
                raise UsageError("pass --why with the reason, for example that the user dropped it")
            req = find_req(task, args.withdraw.strip().upper())
            req["withdrawn"] = {"at": now_iso(), "why": args.why.strip()}
            store.save_task(task)
            emit(args, "Withdrew %s: %s" % (req["id"], req["text"]), {"withdrawn": req["id"]})
            return EXIT_OK
        texts = [t.strip() for t in args.text if t.strip()]
        if not texts:
            raise UsageError("give the requirement text, for example: req --repo DIR \"Empty rows are skipped\"")
        numbers = [int(r["id"][1:]) for r in task["requirements"]]
        start = max([0] + numbers) + 1
        added = []
        for i, text in enumerate(texts):
            req = {"id": "R%d" % (start + i), "text": text}
            task["requirements"].append(req)
            added.append(req)
        store.save_task(task)
    emit(args, "\n".join("Added %s %s" % (r["id"], r["text"]) for r in added), {"added": added})
    return EXIT_OK


def search_log(path, needles):
    if not needles:
        return []
    found = [False] * len(needles)
    encoded = [n.encode("utf-8") for n in needles]
    overlap = max(len(n) for n in encoded)
    tail = b""
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(4 * 1024 * 1024)
            if not chunk:
                break
            window = tail + chunk
            for i, n in enumerate(encoded):
                if not found[i] and n in window:
                    found[i] = True
            tail = window[-overlap:] if overlap else b""
    return found


def log_tail(path, lines=TAIL_LINES):
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 256 * 1024))
            data = handle.read()
    except OSError:
        return []
    text = data.decode("utf-8", "replace").splitlines()
    return [clip(t) for t in text[-lines:]]


def run_command(cmd, cwd, log_path, timeout):
    shell = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
    start = time.time()
    with open(log_path, "wb") as log:
        proc = subprocess.Popen([shell, "-c", cmd], cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            code = proc.wait(timeout=timeout if timeout and timeout > 0 else None)
            timed_out = False
            leftovers = stop_group(proc.pid)
        except subprocess.TimeoutExpired:
            timed_out = True
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except OSError:
                    pass
                try:
                    proc.wait(timeout=5)
                    break
                except subprocess.TimeoutExpired:
                    continue
            code = proc.returncode
            leftovers = False
    return code, timed_out, time.time() - start, leftovers


def stop_group(pgid):
    """Stop processes a finished check left running in its process group."""
    try:
        os.killpg(pgid, 0)
    except OSError:
        return False
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except OSError:
            return True
        for _ in range(20):
            time.sleep(0.1)
            try:
                os.killpg(pgid, 0)
            except OSError:
                return True
    return True


def record_check(store, repo, reqs_arg, kind, cmd=None, manual=None, repro=False,
                 expect_output=None, timeout=DEFAULT_TIMEOUT):
    """Run one check and store it. Returns the finished check record."""
    with store.lock():
        task = store.require_open(repo)
        reqs = parse_req_list(task, reqs_arg)
        before = scan(store, task)
        mid = store.put_manifest(task["id"], before)
        number = len(task["checks"]) + 1
        check = {"id": "C%d" % number, "reqs": reqs, "kind": kind, "started": now_iso(),
                 "before": mid, "repro": bool(repro)}
        if manual is not None:
            check.update({"manual": manual, "after": mid, "result": "PASS", "exit": None,
                          "finished": check["started"], "duration": 0.0})
            task["checks"].append(check)
            store.save_task(task)
            return task["id"], check
        log_rel = os.path.join("logs", "%s.log" % check["id"])
        check.update({"cmd": cmd, "log": os.path.join(store.task_dir(task["id"]), log_rel),
                      "pid": os.getpid(), "host": os.uname().nodename,
                      "expect_output": expect_output or []})
        task["checks"].append(check)
        store.save_task(task)
        task_id = task["id"]
    os.makedirs(os.path.dirname(check["log"]), exist_ok=True)
    code, timed_out, duration, leftovers = run_command(cmd, repo, check["log"], timeout)
    found = search_log(check["log"], expect_output or [])
    with store.lock():
        task = store.load_task(task_id)
        after = scan(store, task)
        after_id = store.put_manifest(task_id, after)
        created, edited, removed = manifest_changes(before, after)
        baseline = store.get_manifest(task_id, task["baseline"]["manifest"])
        artifacts = set(task.get("artifacts", []))
        artifacts.update(p for p in created if p not in baseline)
        task["artifacts"] = sorted(artifacts)
        if timed_out:
            result = "TIMEOUT"
        elif repro:
            result = "PASS" if code != 0 and all(found) else "FAIL"
        else:
            result = "PASS" if code == 0 and all(found) else "FAIL"
        for c in task["checks"]:
            if c["id"] == check["id"]:
                c.update({"exit": code, "result": result, "finished": now_iso(), "stopped_leftovers": leftovers,
                          "duration": round(duration, 2), "after": after_id, "expect_found": found,
                          "created_files": created[:200], "edited_files": edited[:200] + removed[:200]})
                c.pop("pid", None)
                check = c
                break
        store.save_task(task)
    return task_id, check


def cmd_check(store, args):
    repo = resolve_repo(args.repo)
    if bool(args.cmd) == bool(args.manual):
        raise UsageError("pass exactly one of --cmd COMMAND or --manual TEXT")
    if args.manual and (args.repro or args.expect_output):
        raise UsageError("--repro and --expect-output work only with --cmd")
    if args.cmd:
        kind = "static" if static_command(args.cmd) else "run"
        task_id, check = record_check(store, repo, args.req, kind, cmd=args.cmd, repro=args.repro,
                                      expect_output=args.expect_output, timeout=args.timeout)
    else:
        task_id, check = record_check(store, repo, args.req, "manual", manual=args.manual.strip())
    lines = [describe_check(check)]
    lines.append("Requirements: %s" % ", ".join(check["reqs"]))
    if check.get("kind") != "manual":
        if check["expect_output"]:
            for text, ok in zip(check["expect_output"], check.get("expect_found", [])):
                lines.append("Expected output %r: %s" % (text, "found" if ok else "NOT found"))
        if check.get("exit") == 127:
            lines.append("Exit 127 usually means the command was not found.")
        if check.get("stopped_leftovers"):
            lines.append("The check left background processes running. The helper stopped them, so start and "
                         "stop any server inside the check command itself.")
        if check.get("edited_files"):
            lines.append("This check changed files that existed before it ran: %s. Those count as edits."
                         % ", ".join(check["edited_files"][:10]))
        if check["kind"] == "static":
            lines.append("This command only inspects files. It proves text or structure, not behavior.")
        tail = log_tail(check["log"])
        if tail:
            lines.append("Last %d lines of output:" % len(tail))
            lines += ["  " + t for t in tail]
        lines.append("Full log: %s" % check["log"])
    else:
        lines.append("Recorded as checked by reading. The gate flags requirements proven only this way.")
    data = dict(check)
    data["task"] = task_id
    emit(args, "\n".join(lines), data)
    if check["result"] == "TIMEOUT":
        return EXIT_TIMEOUT
    return EXIT_OK if check["result"] == "PASS" else EXIT_FAIL


def cmd_decide(store, args):
    repo = resolve_repo(args.repo)
    if not args.point.strip() or not args.chosen.strip():
        raise UsageError("pass --point and --chosen")
    with store.lock():
        task = store.require_open(repo)
        d = {"id": "D%d" % (len(task["decisions"]) + 1), "point": args.point.strip(),
             "chosen": args.chosen.strip(), "why": (args.why or "").strip(), "at": now_iso()}
        task["decisions"].append(d)
        store.save_task(task)
    emit(args, "Recorded %s %s: chose %s" % (d["id"], d["point"], d["chosen"]), d)
    return EXIT_OK


def cmd_untested(store, args):
    repo = resolve_repo(args.repo)
    texts = [t.strip() for t in args.text if t.strip()]
    if not texts:
        raise UsageError("give the condition that was not tested")
    with store.lock():
        task = store.require_open(repo)
        added = []
        for text in texts:
            u = {"id": "U%d" % (len(task["untested"]) + 1), "text": text, "at": now_iso()}
            task["untested"].append(u)
            added.append(u)
        store.save_task(task)
    emit(args, "\n".join("Recorded %s %s" % (u["id"], u["text"]) for u in added), {"added": added})
    return EXIT_OK


def cmd_block(store, args):
    repo = resolve_repo(args.repo)
    with store.lock():
        task = store.require_open(repo)
        req = find_req(task, args.req.strip().upper())
        if args.clear:
            req.pop("blocked", None)
            store.save_task(task)
            emit(args, "Cleared the blocker on %s" % req["id"], {"cleared": req["id"]})
            return EXIT_OK
        if not args.why or not args.why.strip():
            raise UsageError("pass --why with what blocks it and what would unblock it")
        req["blocked"] = {"why": args.why.strip(), "evidence": (args.evidence or "").strip(), "at": now_iso()}
        store.save_task(task)
    emit(args, "Blocked %s: %s" % (req["id"], args.why.strip()), {"blocked": req["id"]})
    return EXIT_OK


def cmd_ack(store, args):
    repo = resolve_repo(args.repo)
    if not args.why or not args.why.strip():
        raise UsageError("pass --why with the reason the user would accept")
    with store.lock():
        task = store.require_open(repo)
        result = evaluate(store, task)
        flags = {f["key"]: f for f in result["needs_ack"] + result["acked"]}
        flag = flags.get(args.flag)
        if not flag:
            known = ", ".join(sorted(flags)) or "none"
            raise UsageError("no flag %s needs an ack now. Current flags: %s" % (args.flag, known))
        task.setdefault("acks", {})[args.flag] = {"why": args.why.strip(), "subject_hash": flag["subject_hash"],
                                                  "at": now_iso()}
        store.save_task(task)
    emit(args, "Acknowledged %s: %s" % (args.flag, args.why.strip()), {"acknowledged": args.flag})
    return EXIT_OK


def rerun_stale(store, repo, timeout):
    with store.lock():
        task = store.require_open(repo)
        result = evaluate(store, task)
    done = set()
    reran = []
    for r in result["requirements"]:
        if r["state"] not in ("STALE", "INTERRUPTED"):
            continue
        ev = r["evidence"]
        if ev.get("kind") == "manual":
            continue
        key = (ev["cmd"], tuple(ev.get("expect_output") or []))
        if key in done:
            continue
        done.add(key)
        same = [x["id"] for x in result["requirements"]
                if x["state"] in ("STALE", "INTERRUPTED") and x["evidence"].get("cmd") == ev["cmd"]
                and tuple(x["evidence"].get("expect_output") or []) == key[1]]
        _, check = record_check(store, repo, same, ev["kind"], cmd=ev["cmd"],
                                expect_output=ev.get("expect_output"), timeout=timeout)
        reran.append(check)
    return reran


def cmd_status(store, args, gate=False):
    repo = resolve_repo(args.repo)
    reran = []
    if gate and args.rerun_stale:
        reran = rerun_stale(store, repo, args.timeout)
    with store.lock():
        task = store.require_open(repo)
        result = evaluate(store, task)
        if gate:
            task["last_gate"] = {"at": now_iso(), "verdict": result["verdict"], "exit": result["code"]}
            store.save_task(task)
    text = render(result, "Gate" if gate else "Status")
    if reran:
        text = "\n".join(["Ran again: " + describe_check(c, with_time=False) for c in reran]) + "\n\n" + text
    data = result_json(result)
    data["reran"] = [c["id"] for c in reran]
    emit(args, text, data)
    return result["code"] if gate else EXIT_OK


def cmd_close(store, args):
    repo = resolve_repo(args.repo)
    with store.lock():
        task = store.require_open(repo)
        task["closed"] = {"at": now_iso(), "why": (args.why or "").strip(),
                          "last_gate": task.get("last_gate")}
        store.save_task(task)
        index = store.index()
        index["open"].pop(repo, None)
        store.save_index(index)
    last = task.get("last_gate") or {}
    emit(args, "Closed %s. Last gate: %s" % (task["id"], last.get("verdict", "never run")),
         {"closed": task["id"], "last_gate": last})
    return EXIT_OK


def parse_iso(value):
    try:
        moment = datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None
    return moment.replace(tzinfo=datetime.timezone.utc).timestamp()


def cmd_prune(store, args):
    if args.days < 0:
        raise UsageError("--days must be 0 or more")
    cutoff = time.time() - args.days * 86400
    removed, kept = [], 0
    freed = 0
    with store.lock():
        keep = set()
        if os.path.isdir(store.tasks_dir):
            for task_id in sorted(os.listdir(store.tasks_dir)):
                folder = store.task_dir(task_id)
                task = read_json(os.path.join(folder, "task.json"))
                if not task:
                    continue
                closed_at = parse_iso((task.get("closed") or {}).get("at"))
                if closed_at is not None and closed_at <= cutoff:
                    shutil.rmtree(folder, ignore_errors=True)
                    removed.append(task_id)
                    continue
                kept += 1
                try:
                    keep.update(store.get_manifest(task_id, task["baseline"]["manifest"]).values())
                except (KeyError, OSError, ValueError):
                    pass
        if os.path.isdir(store.blobs_dir):
            for sub in os.listdir(store.blobs_dir):
                sub_dir = os.path.join(store.blobs_dir, sub)
                if not os.path.isdir(sub_dir):
                    continue
                for name in os.listdir(sub_dir):
                    if sub + name in keep:
                        continue
                    path = os.path.join(sub_dir, name)
                    try:
                        freed += os.path.getsize(path)
                        os.remove(path)
                    except OSError:
                        pass
    text = "Removed %s closed more than %d days ago, kept %s, freed %.1f MB of baseline copies." % (
        plural(len(removed), "task"), args.days, plural(kept, "task"), freed / 1048576.0)
    emit(args, text, {"removed": removed, "kept": kept, "freed_bytes": freed})
    return EXIT_OK


def cmd_list(store, args):
    rows = []
    if os.path.isdir(store.tasks_dir):
        for task_id in sorted(os.listdir(store.tasks_dir), reverse=True):
            task = read_json(os.path.join(store.task_dir(task_id), "task.json"))
            if not task:
                continue
            if task.get("closed") and not args.all:
                continue
            rows.append({"task": task_id, "repo": task["repo"], "goal": task["goal"],
                         "open": not task.get("closed"), "updated": task.get("updated"),
                         "last_gate": (task.get("last_gate") or {}).get("verdict")})
    if not rows:
        text = "No open tasks." if not args.all else "No tasks."
    else:
        text = "\n".join("%s  %s  %s\n    goal: %s\n    last gate: %s" % (
            r["task"], "open" if r["open"] else "closed", r["repo"], r["goal"], r["last_gate"] or "never run")
            for r in rows)
    emit(args, text, {"tasks": rows})
    return EXIT_OK


# --------------------------------------------------------------------- main

class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def build_parser():
    common = Parser(add_help=False)
    common.add_argument("--home", default=None, help="state folder")
    common.add_argument("--json", action="store_true", help="machine-readable output")

    parser = Parser(prog="ledger.py", description="Requirement ledger and done gate for coding work.")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("begin", parents=[common], help="start a ledger for a project folder")
    p.add_argument("--repo", required=True)
    p.add_argument("--goal", required=True)
    p.add_argument("--req", action="append", help="a requirement, repeatable")
    p.add_argument("--exclude", action="append", help="glob of paths to leave out, repeatable")
    p.add_argument("--restart", action="store_true")

    p = sub.add_parser("req", parents=[common], help="add or withdraw requirements")
    p.add_argument("--repo", required=True)
    p.add_argument("text", nargs="*")
    p.add_argument("--withdraw")
    p.add_argument("--why")

    p = sub.add_parser("check", parents=[common], help="run and record a check")
    p.add_argument("--repo", required=True)
    p.add_argument("--req", action="append", required=True)
    p.add_argument("--cmd")
    p.add_argument("--manual")
    p.add_argument("--repro", action="store_true")
    p.add_argument("--expect-output", action="append", dest="expect_output")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)

    p = sub.add_parser("decide", parents=[common], help="record a decision on an ambiguous point")
    p.add_argument("--repo", required=True)
    p.add_argument("--point", required=True)
    p.add_argument("--chosen", required=True)
    p.add_argument("--why")

    p = sub.add_parser("untested", parents=[common], help="record a condition that was not tested")
    p.add_argument("--repo", required=True)
    p.add_argument("text", nargs="*")

    p = sub.add_parser("block", parents=[common], help="mark a requirement blocked, or clear it")
    p.add_argument("--repo", required=True)
    p.add_argument("--req", required=True)
    p.add_argument("--why")
    p.add_argument("--evidence")
    p.add_argument("--clear", action="store_true")

    p = sub.add_parser("ack", parents=[common], help="keep a flagged change and record why")
    p.add_argument("--repo", required=True)
    p.add_argument("--flag", required=True)
    p.add_argument("--why", required=True)

    p = sub.add_parser("status", parents=[common], help="show the ledger")
    p.add_argument("--repo", required=True)

    p = sub.add_parser("gate", parents=[common], help="decide whether the task is done")
    p.add_argument("--repo", required=True)
    p.add_argument("--rerun-stale", action="store_true", dest="rerun_stale")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)

    p = sub.add_parser("close", parents=[common], help="close the folder's task")
    p.add_argument("--repo", required=True)
    p.add_argument("--why")

    p = sub.add_parser("list", parents=[common], help="list tasks")
    p.add_argument("--all", action="store_true")

    p = sub.add_parser("prune", parents=[common], help="delete ledgers closed long ago")
    p.add_argument("--days", type=int, default=30)
    return parser


COMMANDS = {
    "begin": cmd_begin, "req": cmd_req, "check": cmd_check, "decide": cmd_decide,
    "untested": cmd_untested, "block": cmd_block, "ack": cmd_ack,
    "status": lambda s, a: cmd_status(s, a, gate=False),
    "gate": lambda s, a: cmd_status(s, a, gate=True),
    "close": cmd_close, "list": cmd_list, "prune": cmd_prune,
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return EXIT_USAGE if not argv else EXIT_OK
    try:
        args = parser.parse_args(argv)
        if not args.command:
            raise UsageError("name a command, such as begin, check or gate")
        home = args.home or os.environ.get("VERIFIED_CODING_HOME") or os.path.join("~", "workspace", "verified-coding")
        store = Store(home)
        return COMMANDS[args.command](store, args)
    except UsageError as exc:
        print("usage error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    except StateError as exc:
        print("task state: %s" % exc, file=sys.stderr)
        return EXIT_STATE
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # report the failure plainly instead of a traceback
        print("helper error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
