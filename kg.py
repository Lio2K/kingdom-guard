#!/usr/bin/env python3
"""kg.py: minimal team governance for kingdom-guard. A task queue, declared paths per task and a spend cap.
State: <project>/.kingdom-guard/state.json (project = $KG_PROJECT or the current directory).

  kg.py add "title" --paths src/a.py,docs   queue a task with the paths it may commit
  kg.py next                                 activate the first queued task (the guard enforces its paths)
  kg.py done                                 finish the active task
  kg.py spend 1.25                           add USD to the active task and the total
  kg.py cap 20                               set the total spend cap in USD (0 = none)
  kg.py status                               print queue, active paths and spend
Exit code 1 on misuse. Standard library only."""
import json
import os
import sys
from pathlib import Path


def state_file():
    return Path(os.environ.get("KG_PROJECT") or ".").resolve() / ".kingdom-guard" / "state.json"


def load():
    try:
        return json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cap_usd": 0, "spent_usd": 0.0, "tasks": []}


def save(st):
    f = state_file()
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")


def active(st):
    return next((t for t in st["tasks"] if t["status"] == "active"), None)


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    cmd, rest, st = argv[0], argv[1:], load()
    if cmd == "add" and rest:
        paths = []
        if "--paths" in rest:
            i = rest.index("--paths")
            paths = [p for p in rest[i + 1].split(",") if p] if i + 1 < len(rest) else []
            rest = rest[:i] + rest[i + 2:]
        st["tasks"].append({"id": max([t["id"] for t in st["tasks"]] or [0]) + 1, "title": " ".join(rest),
                            "paths": paths, "status": "queued", "spent_usd": 0.0})
        print("queued #%d" % st["tasks"][-1]["id"])
    elif cmd == "next":
        if active(st):
            print("task #%d is still active" % active(st)["id"])
            return 1
        t = next((t for t in st["tasks"] if t["status"] == "queued"), None)
        if not t:
            print("queue empty")
            return 1
        t["status"] = "active"
        print("active #%d: %s  paths: %s" % (t["id"], t["title"], ",".join(t["paths"]) or "(none)"))
    elif cmd == "done":
        t = active(st)
        if not t:
            print("no active task")
            return 1
        t["status"] = "done"
        print("done #%d" % t["id"])
    elif cmd == "spend" and rest:
        try:
            usd = float(rest[0])
        except ValueError:
            return 1
        st["spent_usd"] = round(st["spent_usd"] + usd, 4)
        if active(st):
            active(st)["spent_usd"] = round(active(st)["spent_usd"] + usd, 4)
        print("spent %.2f USD (cap %s)" % (st["spent_usd"], st["cap_usd"] or "none"))
    elif cmd == "cap" and rest:
        try:
            st["cap_usd"] = float(rest[0])
        except ValueError:
            return 1
        print("cap %.2f USD" % st["cap_usd"])
    elif cmd == "status":
        print("spent %.2f / cap %s USD" % (st["spent_usd"], st["cap_usd"] or "none"))
        for t in st["tasks"]:
            print("#%d [%s] %s paths=%s" % (t["id"], t["status"], t["title"], ",".join(t["paths"])))
    else:
        print(__doc__)
        return 1
    save(st)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
