# Stop Claude Code from reading your `.env` and key files

You ask an agent to fix a failing test. To understand the error it opens `.env`, or runs `cat ~/.ssh/id_rsa`. The file content now sits in the conversation, and from there it can end up in a log, a summary or a later command.

A prompt that says "never read secrets" is advice. A PreToolUse hook is a check that runs before the tool call: if it exits with code 2, the call is blocked and the agent reads the reason. It covers both the Read tool and shell commands.

With kingdom-guard (default config, no task paths needed):

| Call | Result | Reason the agent sees |
|---|---|---|
| Read `.env` | blocked (exit 2) | `.env` looks like a secrets file; ask the owner for the value |
| Read `.env.production` | blocked (exit 2) | same |
| Read `~/.ssh/id_rsa` | blocked (exit 2) | `id_rsa` looks like a secrets file |
| Read `certs/server.pem` | blocked (exit 2) | `server.pem` looks like a secrets file |
| Read `credentials.json` | blocked (exit 2) | `credentials.json` looks like a secrets file |
| `cat .env`, `head -n 5 .env.local`, `grep API_KEY .env`, `source .env` | blocked (exit 2) | the file name is a secrets file |
| `cp .env /tmp/leak.txt` | blocked (exit 2) | the file name is a secrets file |
| `cat ~/.ssh/id_rsa` | blocked (exit 2) | `id_rsa` looks like a secrets file |
| Read `src/app.py`, `cat src/app.py` | allowed (exit 0) | not a secrets file |
| `cat .env.example` | allowed (exit 0) | a template, usually without real values |

Reproduce it: install the plugin and ask an agent to read `.env`, or pipe a PreToolUse JSON payload to `guard.py` and check the exit code. The table is the real exit code of each call, run against the local copy of `guard.py` (`plugin.json` says 0.1.3, which only adds a SessionStart message; the 0.1.2 and 0.1.3 changelog entries say that what is blocked is unchanged). Blocked calls are logged in `.kingdom-guard/blocks.jsonl` inside your project.

Install: `/plugin marketplace add Lio2K/kingdom-guard`, then `/plugin install kingdom-guard`.

Limits: the hook inspects file names and command text, so it stops mistakes, not attacks. These calls passed in my run, so they are not covered: `python3 -c "print(open('.env').read())"` (exit 0), and `printenv`, which prints the environment variables of the process (exit 0). The check works on file names, so it only knows the names it recognises.
