# Stop Claude Code from running `git add .`

A task is allowed to touch `src/`. The agent also edited `docs/`, there is a `.env` in the folder, and it runs `git add .`. All three files end up in the commit: `src/app.py`, `docs/notes.md` and `.env`.

A prompt that says "never do that" is advice. A PreToolUse hook is a check that runs before the tool call: if it exits with code 2, the call is blocked and the agent reads the reason.

With kingdom-guard and a task limited to `src`:

| Command | Result | Reason the agent sees |
|---|---|---|
| `git add .` | blocked (exit 2) | bulk `git add` stages other people's work and secrets; add each path by name |
| `cat .env` | blocked (exit 2) | `.env` looks like a secrets file |
| `git checkout -b rogue` | blocked (exit 2) | stay on the current branch |
| `git commit -m x -- src/app.py docs/notes.md` | blocked (exit 2) | `docs/notes.md` is outside the task's declared paths (`src`) |
| `git commit -m 'fix app' -- src/app.py` | allowed (exit 0) | in scope; the commit contains only `src/app.py` |

Reproduce it: clone the repo and run `bash demo.sh` (it uses a throwaway repo and touches nothing else). The table above is the output of that script on version 0.1.2.

Install: `/plugin marketplace add Lio2K/kingdom-guard`, then `/plugin install kingdom-guard`.

Limits: the hook inspects the command text. It stops mistakes, not attacks.
