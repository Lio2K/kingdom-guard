#!/usr/bin/env python3
"""Install kingdom-guard as a PreToolUse hook WITHOUT the plugin system (copy of settings.json is made first).

  install.py [--settings path/to/settings.json]   default: ./.claude/settings.json
  install.py --uninstall [--settings ...]         removes only our entry
Idempotent: running twice adds the hook once. Standard library only."""
import json
import shlex
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "kingdom-guard"


def entry():
    return {"matcher": "Bash|Read|Write|Edit|MultiEdit|NotebookEdit",
            "hooks": [{"type": "command", "command": "python3 %s  # %s" % (shlex.quote(str(HERE / "guard.py")), MARK)}]}


def main(argv):
    settings = Path(argv[argv.index("--settings") + 1]) if "--settings" in argv else Path(".claude/settings.json")
    data = {}
    if settings.exists():
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
        except ValueError:
            print("settings.json is not valid JSON; nothing changed:", settings)
            return 1
        backup = settings.with_name(settings.name + ".bak-" + time.strftime("%Y%m%d%H%M%S"))
        shutil.copy2(settings, backup)
        print("backup:", backup)
    pre = data.setdefault("hooks", {}).setdefault("PreToolUse", [])
    pre[:] = [e for e in pre if MARK not in json.dumps(e)]
    if "--uninstall" not in argv:
        pre.append(entry())
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("uninstalled from" if "--uninstall" in argv else "installed in", settings)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
