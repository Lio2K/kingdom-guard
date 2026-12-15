# Changelog

## 0.1.3
- Plugin users no longer need to clone the repo to use `kg.py`: a `SessionStart` hook (in `hooks/hooks.json`, handled by `guard.py`) tells the session the exact path of `kg.py` inside the plugin.
- What the guard blocks is unchanged.

## 0.1.2
- `install.py` quotes the hook path, so it works when the clone is in a folder with spaces. If you installed from such a folder, run `python3 install.py` again.

## 0.1.1
- Same fix for the plugin hook (`${CLAUDE_PLUGIN_ROOT}` quoted in `hooks/hooks.json`).
