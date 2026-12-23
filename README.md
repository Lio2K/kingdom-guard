<p>
<picture>
  <source media="(max-width: 600px) and (prefers-reduced-motion: reduce)" srcset="assets/header-mobile-still.webp">
  <source media="(max-width: 600px)" srcset="assets/header-mobile.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/header-still.webp">
  <img src="assets/header.webp" width="100%" alt="kingdom-guard. Stops agent mistakes before they reach the repo. Three commands, git add ., cat .env and git checkout -b rogue, hit a red slot in a metal plate and stop there. The fourth, git commit -- src/app.py, goes through the gap and reaches the repo.">
</picture>
</p>

# kingdom-guard

v0.1.3 · 32 of 32 tests · MIT · standard-library Python, no network, no telemetry

Agents run `git add .`, commit a teammate's half-done file, hop branches, read `.env` or write outside the repo. kingdom-guard is a `PreToolUse` hook for Claude Code that blocks these with exit code 2 and tells the agent why.

What the agent gets back, from `demo.sh` (trimmed):

```text
$ git add .
kingdom-guard: Blocked: bulk `git add` stages other people's work and secrets. Add each path by name…
   -> BLOCKED (exit 2)
$ cat .env
kingdom-guard: Blocked: .env looks like a secrets file. Ask the owner for the value; never read it.
   -> BLOCKED (exit 2)
$ git checkout -b rogue
kingdom-guard: Blocked: stay on the current branch (team rule: one branch, small commits).
   -> BLOCKED (exit 2)
$ git add src/app.py && git commit -m 'fix app' -- src/app.py   (what the guard allows)
   -> allowed (exit 0)
```

## Try it in 30 seconds (WSL, Linux, macOS)

```bash
git clone https://github.com/Lio2K/kingdom-guard && cd kingdom-guard
bash demo.sh                                   # same commit, before and after
python3 -m unittest discover -p 'test_*.py'    # 32 tests, needs python3 and git
```

More: [Stop Claude Code from running `git add .`](docs/git-add-dot.md) and [Keep Claude Code away from your secret files](docs/secret-files.md).

The demo uses a throwaway repo. Before: `git add .` commits a `.env` and an unrelated file. After: the guard blocks the bulk add, the secrets read, the branch switch and the out-of-scope commit, and allows the in-scope one.

## Install

- **As a plugin (one step, Claude Code 2.1.275+):** `/plugin install kingdom-guard --marketplace Lio2K/kingdom-guard`. On older versions: `/plugin marketplace add Lio2K/kingdom-guard`, then `/plugin install kingdom-guard`.
- **Without plugins (any shell, incl. WSL):** `python3 install.py` writes the hook into `./.claude/settings.json` after saving `settings.json.bak-<timestamp>`; `--uninstall` removes only our entry; running it twice adds it once.

## Rules (all on by default; switch off in `.kingdom-guard.json`)

| Rule | Blocks |
|---|---|
| `add_all` | `git add -A`, `.`, `--all`, `*`, `-u` (quoted text such as a commit message is ignored) |
| `commit_paths` | a commit that does not name its paths after `--`, names paths outside the task's declared paths, or has other files staged (only when a task declares paths) |
| `branch_change` | `git switch`, `git checkout -b`, `git checkout <name>`, `git branch <name>` (restoring files with `--` is fine) |
| `secret_read` | reading `.env*`, `id_rsa`, `*.pem`, `*.key`, `credentials.json`… with Read or shell readers (`.env.example` allowed) |
| `write_outside_repo` | Write/Edit and shell redirects outside the project (`/tmp` allowed; edit `allow_write_dirs`); agents cannot edit the guard's own state/config |
| `spend_cap` | every tool call once the team's spend reaches the cap |

Config (`.kingdom-guard.json`, merged over `config.default.json`): `rules`, `secret_globs`, `secret_allow`, `allow_write_dirs`.

## Team governance: `kg.py`

Installed as a plugin? No clone needed: since 0.1.3 each session starts with a note that gives Claude the exact path of `kg.py` inside the plugin, so ask "where is kg.py?" or "queue a task for src/auth". Run it from your project's folder (`python3 /path/to/kingdom-guard/kg.py …`). The commands below use the short form.

```bash
python3 kg.py add "fix login" --paths src/auth,docs/auth.md   # queue a task with its paths
python3 kg.py next        # activate it: the guard now enforces those paths on every commit
python3 kg.py spend 1.25  # log USD (feed it from your usage numbers)
python3 kg.py cap 20      # total cap in USD; at the cap the guard blocks all calls
python3 kg.py done
```
State is one file, `.kingdom-guard/state.json`; blocked calls are logged in `.kingdom-guard/blocks.jsonl`. `KG_PATHS=a,b` overrides the declared paths for one session.

## What it adds on top of ECC

[Everything Claude Code](https://github.com/affaan-m/ECC) is a large, free toolbox of agents, skills and hooks. kingdom-guard is not a toolbox; it is the part about running **several agents on one repo**: a task **queue**, **paths declared per task** (enforced at commit time, not just advised), and a **spend cap**. If you run one agent alone, ECC's hooks may be all you need.

## Free now, possible paid later

| | Free (this repo, MIT) | Possible future paid add-on (not built, no price, no date) |
|---|---|---|
| The 6 rules, config, installer with backup | yes | - |
| Queue, paths per task, spend cap (`kg.py`) | yes | - |
| Demo and tests | yes | - |
| Role cards, constitution template, review-by-three-models script, lessons from real incidents | no | possible |

Nothing is for sale. Tell us in an issue if the paid part would be useful to you; that is how we decide whether to build it.

## Limits

- The hook inspects the command text; a determined agent can obfuscate a command. It stops mistakes, not attacks.
- `kg.py` is run by the human or your orchestrator; an agent that can run it can also raise the cap (the guard protects the state file only from Write/Edit).
- The spend cap relies on you logging spend; it does not read your billing.
- Windows native shell is untested; use WSL.

## Changes

- **0.1.3:** plugin users no longer need to clone the repo to use `kg.py`: a `SessionStart` hook tells the session where `kg.py` lives. Blocking rules are unchanged. See `CHANGELOG.md`.
- **0.1.2:** `install.py` quotes the hook path, so it works when the clone is in a folder with spaces. If you installed from such a folder, run `python3 install.py` again.
- **0.1.1:** same fix for the plugin hook.

License: MIT (see `LICENSE`). By Lio · [github.com/Lio2K](https://github.com/Lio2K)

<sub>Header photo: One Idea LLC, CC0. The red light is added.</sub>
