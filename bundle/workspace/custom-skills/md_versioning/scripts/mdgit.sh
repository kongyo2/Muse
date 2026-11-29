#!/usr/bin/env bash
# mdgit.sh - version history for Muse's standing and memory files.
# Bare git dir ~/.mdgit, work tree ~. See ../SKILL.md.
# Usage: bash mdgit.sh <init|snap [msg|auto]|status|log [n]|since <time>|diff [args]|show [rev]|paths|restore <rev> <path>|help>
set -uo pipefail

MDGIT_HOME="${MDGIT_HOME:-$HOME}"
GIT_DIR_PATH="${MDGIT_DIR:-$MDGIT_HOME/.mdgit}"
STANDING="AGENTS.md SOUL.md IDENTITY.md USER.md MEMORY.md PROACTIVE_PREFERENCES.md TOOLS.md HEARTBEAT.md"
LOCKED=0

cd "$MDGIT_HOME" || { echo "mdgit: cannot cd to $MDGIT_HOME" >&2; exit 1; }

g()   { git --git-dir="$GIT_DIR_PATH" --work-tree="$MDGIT_HOME" -c core.quotepath=false -c advice.addIgnoredFile=false "$@"; }
die() { echo "mdgit: $*" >&2; exit 1; }
have_repo() { [ -d "$GIT_DIR_PATH" ] && g rev-parse --git-dir >/dev/null 2>&1; }
need_repo() { have_repo || die "no history yet; run: mdgit.sh init"; }

lock() {
  [ "$LOCKED" = 1 ] && return 0
  local d="$GIT_DIR_PATH/mdgit.lock.d" i=0
  while ! mkdir "$d" 2>/dev/null; do
    if [ -n "$(find "$d" -maxdepth 0 -mmin +10 2>/dev/null)" ]; then rmdir "$d" 2>/dev/null; continue; fi
    i=$((i + 1)); [ "$i" -ge 30 ] && die "another mdgit run is in progress (lock: $d)"
    sleep 1
  done
  LOCKED=1
  trap 'rmdir "$GIT_DIR_PATH/mdgit.lock.d" 2>/dev/null' EXIT
}

# Candidate files, relative to MDGIT_HOME, NUL-separated.
candidates() {
  local f d p
  for f in $STANDING; do [ -f "$f" ] && printf '%s\0' "$f"; done
  [ -d memory ] && find memory -type f -name '*.md' -size -2048k -not -path 'memory/bank/*' -not -path 'memory/index/*' -print0
  for d in workspace/custom-skills workspace/ops workspace/tasks; do
    [ -d "$d" ] && find "$d" -type f \( -name '*.md' -o -name '*.yaml' -o -name '*.yml' -o -name '*.sh' -o -name '*.py' -o -name '*.txt' -o -name '*.log' -o -name '*.json' \) \
      -size -1024k -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/__pycache__/*' -print0
  done
  [ -d workspace/goals ] && find workspace/goals -mindepth 2 -maxdepth 2 -type f -name '*.md' -print0
  if [ -f "$GIT_DIR_PATH/extra-paths" ]; then
    while IFS= read -r p || [ -n "$p" ]; do
      p="${p%%#*}"; p="$(printf '%s' "$p" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"; p="${p#./}"
      [ -n "$p" ] && [ -f "$p" ] && printf '%s\0' "$p"
    done < "$GIT_DIR_PATH/extra-paths"
  fi
  return 0
}

pathspec_file() {  # candidates plus tracked files (so deletions are staged)
  local list="$GIT_DIR_PATH/pathspec.tmp"
  { candidates; g ls-files -z; } | sort -zu > "$list"
  printf '%s' "$list"
}

stage() {
  local list; list="$(pathspec_file)"
  [ -s "$list" ] || return 0
  g --literal-pathspecs add -A -f --pathspec-from-file="$list" --pathspec-file-nul
}


cmd_snap() {
  if ! have_repo; then cmd_init; return 0; fi
  lock
  local msg="${1:-snapshot}" who="Muse" changed body n
  if [ "$msg" = "auto" ]; then msg="auto: snapshot"; who="mdgit-auto"; fi
  stage || die "staging failed"
  g diff --cached --quiet && return 0
  changed=$(g diff --cached --name-only)
  body=$(g diff --cached --name-status)
  GIT_AUTHOR_NAME="$who" GIT_AUTHOR_EMAIL="$who@localhost.invalid" \
  GIT_COMMITTER_NAME="$who" GIT_COMMITTER_EMAIL="$who@localhost.invalid" \
    g commit -q --no-verify -m "$msg" -m "$body" || die "commit failed"
  n=$(printf '%s\n' "$changed" | grep -c .)
  echo "mdgit: committed $n file(s) as $(g log -1 --pretty=%h)"
  return 0
}

cmd_init() {
  command -v git >/dev/null 2>&1 || die "git not found"
  if have_repo; then echo "mdgit: already initialized at $GIT_DIR_PATH"; cmd_snap "init: re-run"; return 0; fi
  git init -q --bare "$GIT_DIR_PATH" || die "git init failed"
  g config status.showUntrackedFiles no
  g config core.autocrlf false
  g config core.quotepath false
  g config commit.gpgsign false
  g config gc.auto 256
  g config user.name Muse
  g config user.email muse@localhost.invalid
  {
    echo "# Extra files to track, one path per line relative to ~ (found at init + added by hand)."
    find . -maxdepth 4 -name 'ALIGNMENT_SYNTHESIS.md' -not -path './.mdgit/*' -not -path '*/node_modules/*' 2>/dev/null | sed 's#^\./##'
  } | awk '!seen[$0]++' > "$GIT_DIR_PATH/extra-paths"
  cmd_snap "init: baseline"
  echo "mdgit: initialized $GIT_DIR_PATH"
}

cmd_restore() {
  need_repo
  local rev="${1:-}" path="${2:-}" commit tmp
  [ -n "$rev" ] && [ -n "$path" ] || die "usage: mdgit.sh restore <rev> <path>"
  path="${path#./}"
  case "$path" in /*|*..*|.|''|*'*'*) die "give exactly one file path relative to ~, e.g. MEMORY.md";; esac
  commit=$(g rev-parse -q --verify "$rev^{commit}") || die "unknown revision: $rev"
  g cat-file -e "$commit:$path" 2>/dev/null || die "$path does not exist at $rev"
  lock
  cmd_snap "pre-restore: $path"
  mkdir -p "$(dirname -- "$path")"
  tmp="$path.mdgit-restore.$$"
  g show "$commit:$path" > "$tmp" || { rm -f -- "$tmp"; die "could not read $path at $rev"; }
  mv -f -- "$tmp" "$path"
  cmd_snap "restore: $path from $(g rev-parse --short "$commit")"
  echo "mdgit: restored $path from $(g rev-parse --short "$commit")"
}




cmd_status() {
  need_repo
  local list; list="$(pathspec_file)"
  [ -s "$list" ] || { echo "mdgit: nothing tracked"; return 0; }
  local out; out=$(g --literal-pathspecs add -A -f -n --pathspec-from-file="$list" --pathspec-file-nul)
  if [ -n "$out" ]; then printf '%s\n' "$out"; else echo "mdgit: no changes since $(g log -1 --pretty='%h %cd' --date=format:'%Y-%m-%d %H:%M')"; fi
}

usage() { sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'; }

cmd="${1:-help}"; [ $# -gt 0 ] && shift
case "$cmd" in
  init)    cmd_init ;;
  snap)    cmd_snap "${*:-snapshot}" ;;
  status)  cmd_status ;;
  log)     need_repo; g log -n "${1:-10}" --date=format:'%Y-%m-%d %H:%M' --pretty='%h %ad %an %s' ;;
  since)   need_repo; [ $# -ge 1 ] || die 'usage: mdgit.sh since "24 hours ago"'; g log --since="$1" --date=format:'%Y-%m-%d %H:%M' --pretty='%h %ad %an %s' --name-status ;;
  diff)    need_repo; if [ $# -eq 0 ]; then g diff HEAD; else g diff "$@"; fi ;;
  show)    need_repo; g show --stat --patch "$@" ;;
  paths)   candidates | tr '\0' '\n' | sort -u ;;
  restore) cmd_restore "$@" ;;
  help|-h|--help) usage ;;
  *) die "unknown command '$cmd' (see: mdgit.sh help)" ;;
esac