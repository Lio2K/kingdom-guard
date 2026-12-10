#!/usr/bin/env bash
# Demo: the same agent commit, BEFORE (no guard) and AFTER (kingdom-guard). Runs in a throwaway repo; touches nothing else.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
D="$(mktemp -d)"; trap 'rm -rf "$D"' EXIT
cd "$D" && git init -q && git config user.email demo@example.com && git config user.name demo
mkdir src docs && echo 1 > src/app.py && echo 1 > docs/notes.md && git add src docs && git commit -qm init
export KG_PROJECT="$D"

# Hook call exactly as Claude Code sends it: JSON on stdin, exit code 2 = blocked.
guard() { printf '{"tool_name":"Bash","tool_input":{"command":%s},"cwd":"%s"}' "$(python3 -c 'import json,sys;print(json.dumps(sys.argv[1]))' "$1")" "$D" | python3 "$HERE/guard.py"; }

echo "Scenario: task #1 may only touch src/. The agent also edited docs/ and a teammate's file, then runs 'git add .'."
echo 2 > src/app.py; echo 2 > docs/notes.md; echo "API_TOKEN=abc" > .env

echo; echo "=== BEFORE (no guard) ==="
git add . && git commit -qm "agent commit" && echo "committed: $(git show --stat --format= HEAD | tr '\n' ' ')"
echo "-> docs/notes.md and the .env secret went into the commit."
git reset -q --hard HEAD~1; echo 2 > src/app.py; echo 2 > docs/notes.md; echo "API_TOKEN=abc" > .env

echo; echo "=== AFTER (kingdom-guard) ==="
python3 "$HERE/kg.py" add "fix app" --paths src >/dev/null && python3 "$HERE/kg.py" next
for c in "git add ." "cat .env" "git checkout -b rogue" "git commit -m x -- src/app.py docs/notes.md"; do
  echo "\$ $c"; guard "$c"; rc=$?; [ $rc -eq 2 ] && echo "   -> BLOCKED (exit $rc)" || echo "   -> allowed (exit $rc)"
done
echo "\$ git add src/app.py && git commit -m 'fix app' -- src/app.py   (what the guard allows)"
guard "git commit -m 'fix app' -- src/app.py"; echo "   -> allowed (exit $?)"
git add src/app.py && git commit -qm "fix app" -- src/app.py && echo "committed: $(git show --stat --format= HEAD | tr '\n' ' ')"
