import builtins
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

from . import __version__
from .helpers import *  # noqa: F401,F403


HELP = """Mobile Harness

Read SKILL.md for the default workflow and examples.

Typical usage:
  mobile-harness -c '
  open_app("com.apple.Preferences")
  wait_for(stable=True, timeout_ms=3000)
  print(observe(include=["ui_tree"]))
  '

Or run a script file (sys.argv is forwarded):
  mobile-harness path/to/flow.py arg1 arg2

Helpers are pre-imported. Requires MobAI's HTTP API at $MOBAI_URL
(default http://127.0.0.1:8686/api/v1) to be running.

Commands:
  mobile-harness --doctor            check MobAI API + device connectivity
  mobile-harness --update            git pull + reinstall (editable installs)
  mobile-harness --version           print package version
  mobile-harness -c "<python>"       run python with helpers in scope
  mobile-harness <script.py> [args]  run a python file with helpers in scope
"""


def _doctor():
    try:
        h = health()  # noqa: F405
        print(f"mobai api: ok ({h})")
    except Exception as e:
        print(f"mobai api: FAIL ({e})")
        return 1
    try:
        ds = list_devices()  # noqa: F405
        if not ds:
            print("devices: none connected")
            return 1
        for d in ds:
            print(f"device: {d}")
    except Exception as e:
        print(f"devices: FAIL ({e})")
        return 1
    return 0


def _update():
    """Pull the latest version and reinstall.

    For editable installs in a git checkout: `git pull --ff-only` + `pip install -e .`
    For everything else: `pip install --upgrade mobile-harness` (assumes published).
    Refuses to update with uncommitted changes - the agent's local helpers might
    contain unsaved skill work.
    """
    repo_root = Path(__file__).resolve().parent.parent.parent
    if (repo_root / ".git").is_dir():
        dirty = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain"],
            capture_output=True, text=True,
        ).stdout.strip()
        if dirty:
            print(f"uncommitted changes in {repo_root} - commit or stash first:")
            print(dirty)
            return 1
        print(f"updating {repo_root}")
        ret = subprocess.call(["git", "-C", str(repo_root), "pull", "--ff-only"])
        if ret != 0:
            return ret
        print("reinstalling dependencies")
        return subprocess.call([sys.executable, "-m", "pip", "install", "-e", str(repo_root)])
    print("non-editable install - running pip upgrade")
    return subprocess.call([sys.executable, "-m", "pip", "install", "--upgrade", "mobile-harness"])


def _run_file(path: str, extra_args: list[str]):
    """Run a .py file with helpers + agent_helpers pre-imported into globals.

    sys.argv is set to [path, *extra_args] so scripts can read their own args.
    Tracebacks reference the real file path.
    """
    sys.argv = [path] + extra_args
    with open(path) as f:
        code = f.read()
    builtins.exec(compile(code, path, "exec"), globals())


def main():
    args = sys.argv[1:]
    if args and args[0] in {"-h", "--help"}:
        print(HELP); return
    if args and args[0] == "--version":
        print(__version__); return
    if args and args[0] == "--doctor":
        sys.exit(_doctor())
    if args and args[0] == "--update":
        sys.exit(_update())
    if args and args[0] == "-c":
        if len(args) < 2:
            sys.exit('Usage: mobile-harness -c "print(list_devices())"')
        builtins.exec(args[1], globals())
        return
    if args and not args[0].startswith("-") and os.path.isfile(args[0]):
        _run_file(args[0], args[1:])
        return
    sys.exit('Usage: mobile-harness -c "<python>"  OR  mobile-harness <script.py> [args...]\nSee --help for more.')


if __name__ == "__main__":
    main()
