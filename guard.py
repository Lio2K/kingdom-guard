#!/usr/bin/env python3
"""kingdom-guard: PreToolUse hook for Claude Code. Reads the tool call as JSON on stdin.
Exit 0 = allow. Exit 2 = block (Claude Code shows stderr to the agent). Standard library only.

Rules (each can be switched off in the JSON config, see config.default.json):
  add_all, commit_paths, branch_change, secret_read, write_outside_repo, spend_cap
Team state (queue, per-task paths, spend) lives in <project>/.kingdom-guard/state.json and is managed by kg.py."""
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
READERS = {"cat", "less", "more", "head", "tail", "grep", "egrep", "rg", "sed", "awk", "cp", "mv", "base64", "xxd",
           "strings", "source", ".", "bat", "nl", "od", "tac", "curl", "scp"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def project_dir(data):
    return Path(os.environ.get("KG_PROJECT") or os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def load_config(proj):
    base = json.loads((HERE / "config.default.json").read_text(encoding="utf-8"))
    for cand in (os.environ.get("KG_CONFIG"), str(proj / ".kingdom-guard.json")):
        if cand and Path(cand).is_file():
            try:
                user = json.loads(Path(cand).read_text(encoding="utf-8"))
            except ValueError:
                continue
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(base.get(k), dict):
                    base[k].update(v)
                else:
                    base[k] = v
            break
    return base


def load_state(proj):
    try:
        return json.loads((proj / ".kingdom-guard" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def declared_paths(state):
    env = os.environ.get("KG_PATHS")
    if env is not None:
        return [p for p in env.split(",") if p]
    for t in state.get("tasks", []):
        if t.get("status") == "active":
            return list(t.get("paths", []))
    return []


def mask_quotes(cmd):
    """Quoted text (a commit message that quotes a command) is not a command: blank it, keep separators outside."""
    return re.sub(r"(['\"])(?:\\.|(?!\1).)*\1", lambda m: m.group(1) * 2, cmd, flags=re.S)


def segments(cmd):
    """Split a shell line into command segments; return token lists (quotes honoured by shlex)."""
    out = []
    flat = re.sub(r"(['\"])((?:\\.|(?!\1).)*)\1",
                  lambda m: m.group(0).replace(";", " ").replace("|", " ").replace("&", " ").replace("\n", " "),
                  cmd, flags=re.S)
    for seg in re.split(r"&&|\|\||[;|\n]", flat):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        if toks:
            out.append(toks)
    return out


def git_args(toks):
    """('add', [args]) for `git [-C dir] [-c k=v] add ...`, else None."""
    if not toks or toks[0] != "git":
        return None
    i = 1
    while i < len(toks) and toks[i].startswith("-"):
        i += 2 if toks[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    return (toks[i], toks[i + 1:]) if i < len(toks) else None


def within(path, root):
    try:
        Path(os.path.normpath(os.path.join(root, path))).relative_to(root)
        return True
    except ValueError:
        return False


def declared_covers(rel, paths):
    rel = rel.strip("/").replace("\\", "/")
    return any(rel == p.strip("/") or rel.startswith(p.strip("/") + "/") for p in paths)


def staged(proj):
    try:
        out = subprocess.run(["git", "-C", str(proj), "diff", "--cached", "--name-only"], capture_output=True,
                             text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [f for f in out.splitlines() if f]


# ---- rules: each returns a reason string or None --------------------------------------------------------------

def r_add_all(toks, ctx):
    g = git_args(toks)
    if g and g[0] == "add":
        args = [a for a in g[1] if a != "--"]
        if any(a in ("-A", "--all", ".", "./", "*", ":/", "-u", "--update") for a in args) or any(
                re.fullmatch(r"-[a-zA-Z]*A[a-zA-Z]*", a) for a in args):
            return "Blocked: bulk `git add` stages other people's work and secrets. Add each path by name: git add path1 path2."


def r_commit_paths(toks, ctx):
    g = git_args(toks)
    if not g or g[0] != "commit" or not ctx["paths"]:
        return None
    args = g[1]
    if "--" not in args:
        return ("Blocked: this task declares paths (%s). Name them after `--`: git commit -m msg -- %s"
                % (", ".join(ctx["paths"]), " ".join(ctx["paths"])))
    named = args[args.index("--") + 1:]
    bad = [n for n in named if os.path.isabs(n) or not declared_covers(os.path.normpath(n), ctx["paths"])]
    if bad:
        return "Blocked: %s is outside this task's declared paths (%s)." % (", ".join(bad), ", ".join(ctx["paths"]))
    extra = [f for f in staged(ctx["proj"]) if not declared_covers(f, ctx["paths"])]
    if extra:
        return "Blocked: the index holds files outside the declared paths: %s. Unstage them (git restore --staged)." % ", ".join(extra[:5])


def r_branch_change(toks, ctx):
    g = git_args(toks)
    if not g:
        return None
    sub, a = g
    msg = "Blocked: stay on the current branch (team rule: one branch, small commits)."
    if sub == "switch":
        return msg
    if sub == "checkout":
        if "--" in a or a[:1] == ["--"]:
            return None  # restoring files is not a branch change
        if any(x in ("-b", "-B", "--orphan") for x in a):
            return msg
        names = [x for x in a if not x.startswith("-")]
        if len(names) == 1 and not (ctx["proj"] / names[0]).exists():
            return msg  # `git checkout <name>` that is not a file in the repo = branch switch
        return None
    if sub == "branch":
        names = [x for x in a if not x.startswith("-")]
        flags = [x for x in a if x.startswith("-")]
        if names and not any(f in ("-l", "--list", "--contains", "--merged", "--no-merged", "--points-at") for f in flags):
            return msg
    return None


def secret_name(tok, globs, allow):
    base = os.path.basename(tok.strip("'\"")).lower()
    if not base or any(fnmatch.fnmatch(base, g) for g in allow):
        return False
    return any(fnmatch.fnmatch(base, g) for g in globs)


def r_secret_bash(toks, ctx):
    if toks[0] in READERS or toks[0] in ("python", "python3", "node", "ruby", "perl", "git"):
        for t in toks[1:]:
            if secret_name(t, ctx["cfg"]["secret_globs"], ctx["cfg"]["secret_allow"]):
                return "Blocked: %s looks like a secrets file. Ask the owner for the value; never read it." % os.path.basename(t)


def r_write_outside(path, ctx):
    p = Path(os.path.expanduser(path))
    p = (ctx["proj"] / p) if not p.is_absolute() else p
    p = Path(os.path.normpath(p))
    if within(str(p), ctx["proj"]):
        return None
    if any(within(str(p), Path(d)) for d in ctx["cfg"]["allow_write_dirs"]):
        return None
    return "Blocked: %s is outside the repo (%s). Write only inside the project." % (p, ctx["proj"])


def r_redirect_outside(cmd, ctx):
    for m in re.finditer(r"(?<![\w<-])\d?>>?\s*([^\s&|;<>]+)", mask_quotes(cmd)):
        tgt = m.group(1).strip("'\"")
        if tgt.startswith(("/dev/", "&")) or not tgt:
            continue
        r = r_write_outside(tgt, ctx)
        if r:
            return r


def r_spend(ctx):
    cap, spent = ctx["state"].get("cap_usd"), ctx["state"].get("spent_usd", 0)
    if cap and spent >= cap:
        return "Blocked: spend cap reached (%.2f of %.2f USD). A human must raise it with `kg.py cap`." % (spent, cap)


def check(data):
    """Return a reason (str) if the call must be blocked, else None."""
    proj = project_dir(data)
    cfg, state = load_config(proj), load_state(proj)
    on = cfg["rules"]
    ctx = {"proj": proj, "cfg": cfg, "state": state, "paths": declared_paths(state)}
    tool, inp = data.get("tool_name", ""), data.get("tool_input") or {}
    if on.get("spend_cap"):
        r = r_spend(ctx)
        if r:
            return r
    if tool in WRITE_TOOLS or tool == "Read":
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        if tool == "Read" and on.get("secret_read") and path and secret_name(path, cfg["secret_globs"], cfg["secret_allow"]):
            return "Blocked: %s looks like a secrets file. Ask the owner for the value; never read it." % os.path.basename(path)
        if tool in WRITE_TOOLS and path:
            if on.get("write_outside_repo"):
                r = r_write_outside(path, ctx)
                if r:
                    return r
            if within(path if os.path.isabs(path) else str(proj / path), proj / ".kingdom-guard") or Path(path).name == ".kingdom-guard.json":
                return "Blocked: the guard's own state and config are not editable by agents."
        return None
    if tool != "Bash":
        return None
    cmd = inp.get("command", "")
    if on.get("write_outside_repo"):
        r = r_redirect_outside(cmd, ctx)
        if r:
            return r
    for toks in segments(cmd):
        for key, fn in (("add_all", r_add_all), ("commit_paths", r_commit_paths), ("branch_change", r_branch_change),
                        ("secret_read", r_secret_bash)):
            if on.get(key):
                r = fn(toks, ctx)
                if r:
                    return r
    return None


def log_block(proj, data, reason):
    try:
        d = proj / ".kingdom-guard"
        d.mkdir(exist_ok=True)
        with open(d / "blocks.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": data.get("tool_name"), "reason": reason}) + "\n")
    except OSError:
        pass


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0  # not our payload: never break the session
    if data.get("hook_event_name") == "SessionStart":
        # stdout of a SessionStart hook reaches the session: a plugin user learns where kg.py is without cloning.
        print('kingdom-guard is active. Team commands (queue, paths per task, spend cap): python3 "%s" add|next|done|spend|cap|status. Run them from the project folder; do not raise the cap yourself.' % (Path(__file__).resolve().parent / "kg.py"))
        return 0
    reason = check(data)
    if reason:
        log_block(project_dir(data), data, reason)
        print("kingdom-guard: " + reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
