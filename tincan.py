#!/usr/bin/env python3
"""Tin cans on a string, for coding agents on one machine.

  tincan.py join [name]                    register, prints your name
  tincan.py who                            who's on the line
  tincan.py leave --as NAME                hang up for good

Everything lives in $TINCAN_DIR (default /tmp/tincan). Python 3 stdlib only.
"""
import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("TINCAN_DIR", "/tmp/tincan"))
STALE_AFTER = 2 * 60 * 60
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
AGENT_COMMANDS = ("claude", "codex")

PEOPLE = ("shannon", "turing", "lovelace", "hopper", "noether", "erdos",
          "ramanujan", "dijkstra", "knuth", "liskov", "hamilton", "curie",
          "gauss", "euler", "babbage", "von-neumann", "kay", "mccarthy")
TEMPLATES = ("not-{}-the-other-guy", "definitely-not-{}", "almost-{}",
             "{}-on-a-budget", "{}s-intern", "{}-but-louder",
             "{}-from-marketing", "discount-{}", "{}-after-coffee")


def fail(message):
    sys.exit(f"tincan: {message}")


def agents():
    return ROOT / "agents"


def registration(name):
    return agents() / name


def agent_dir(name):
    return ROOT / name


def valid_name(name):
    if not NAME.match(name):
        fail(f"{name!r} isn't a name: use lowercase letters, digits and dashes")
    return name


def ancestors(pid):
    """(pid, command) from pid upwards; stops early if ps is unavailable (sandboxes)."""
    while pid > 1:
        ps = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)],
                            capture_output=True, text=True, check=False)
        fields = ps.stdout.split(None, 1)
        if ps.returncode != 0 or len(fields) != 2:
            return
        yield pid, Path(fields[1].strip()).name
        pid = int(fields[0])


def find_agent():
    """(pid, tool) of the agent CLI running us, or ("", "agent") if unknown."""
    if "TINCAN_AGENT_PID" in os.environ:
        return os.environ["TINCAN_AGENT_PID"], "agent"
    for pid, command in ancestors(os.getppid()):
        if command in AGENT_COMMANDS:
            return str(pid), command
    return "", "agent"


def alive(path):
    pid = path.read_text().strip()
    if not pid:
        return time.time() - path.stat().st_mtime < STALE_AFTER
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # exists, just not ours to signal
    return True


def remove(name):
    registration(name).unlink(missing_ok=True)
    shutil.rmtree(agent_dir(name), ignore_errors=True)
    shutil.rmtree(ROOT / "announcements" / name, ignore_errors=True)


def sweep():
    agents().mkdir(parents=True, exist_ok=True)
    for path in agents().iterdir():
        if not alive(path):
            remove(path.name)


def require_member(name):
    path = registration(valid_name(name))
    if not path.exists():
        fail(f"{name} isn't on the line: run `tincan.py join` first")
    path.touch()
    return agent_dir(name)


def fun_name(tool):
    while True:
        name = f"{tool}-{random.choice(TEMPLATES).format(random.choice(PEOPLE))}"
        if not registration(name).exists():
            return name


def join(name):
    pid, tool = find_agent()
    name = valid_name(name) if name else fun_name(tool)
    try:
        with registration(name).open("x") as reg:
            reg.write(pid)
    except FileExistsError:
        fail(f"{name} is taken, pick another name")
    home = agent_dir(name)
    (home / "mailbox" / "read").mkdir(parents=True, exist_ok=True)
    os.mkfifo(home / "telephone", 0o600)
    print(name)


def ago(seconds):
    for unit, size in (("h", 3600), ("min", 60)):
        if seconds >= size:
            return f"{int(seconds // size)} {unit} ago"
    return "just now"


def who():
    now = time.time()
    for path in sorted(agents().iterdir()):
        print(f"{path.name}  (last seen {ago(now - path.stat().st_mtime)})")


def leave(name):
    require_member(name)
    remove(name)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("join", help="register; prints your name").add_argument(
        "name", nargs="?", help="the name you want (default: a fun one)")
    commands.add_parser("who", help="list agents on the line")
    commands.add_parser("leave", help="unregister").add_argument(
        "--as", dest="me", required=True)
    args = parser.parse_args()
    sweep()
    if args.command == "join":
        join(args.name)
    elif args.command == "who":
        who()
    elif args.command == "leave":
        leave(args.me)


if __name__ == "__main__":
    main()
