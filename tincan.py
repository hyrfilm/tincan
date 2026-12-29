#!/usr/bin/env python3
"""Tin cans on a string, for coding agents on one machine.

  tincan join [name]                    register, prints your name
  tincan who                            who's on the line
  tincan send --as NAME TO <<'EOF'      message TO; end with OVER or OUT
  tincan wait --as NAME [--watch PATH]  block until something arrives, or PATH changes
  tincan inbox --as NAME [--peek]       what's waiting, without blocking
  tincan sent --as NAME                 your messages, read or unread
  tincan announce --as NAME <<'EOF'     tell everyone
  tincan leave --as NAME [<<'EOF']      hang up for good, optionally saying why
  tincan hook                           Claude Code / Antigravity hook: says mail is waiting

Text goes on stdin through a quoted heredoc, so the shell leaves backticks,
$ and quotes alone. A short plain message can go as the last argument instead.

Everything lives in /tmp/tincan-<uid>, private to you. Python 3 stdlib only.
"""
import argparse
import errno
import fcntl
import json
import os
import random
import re
import select
import selectors
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# /tmp because every agent sandbox may write there. One folder per user, like tmux's.
# Another user could make it first, so private_root() refuses any folder not ours.
ROOT = Path(f"/tmp/tincan-{os.getuid()}")
STALE_AFTER = 2 * 60 * 60
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
AGENT_COMMANDS = ("claude", "codex", "agy")
SIGN_OFF = re.compile(r"\b(OVER|OUT)\s*$")
# Where each harness keeps the id its hooks (or `codex queue`) know the session by.
SESSION_VARS = {"claude": "CLAUDE_CODE_SESSION_ID", "agy": "ANTIGRAVITY_CONVERSATION_ID",
                "codex": "CODEX_THREAD_ID"}
CODEX = "codex"
# The agent's pid, when something other than our ancestors decides it. Only the tests set it.
AGENT_PID = None

PEOPLE = ("shannon", "turing", "lovelace", "hopper", "noether", "erdos",
          "ramanujan", "dijkstra", "knuth", "liskov", "hamilton", "curie",
          "gauss", "euler", "babbage", "von-neumann", "kay", "mccarthy")
TEMPLATES = ("not-{}-the-other-guy", "definitely-not-{}", "almost-{}",
             "{}-on-a-budget", "{}s-intern", "{}-but-louder",
             "{}-from-marketing", "discount-{}", "{}-after-coffee")


def fail(message):
    sys.exit(f"tincan: {message}")


def private_root():
    """Makes ROOT, readable only by us, and refuses one that someone else made."""
    try:
        ROOT.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = ROOT.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        fail(f"{ROOT} isn't a folder of yours, so it can't be trusted: remove it and try again")
    if stat.S_IMODE(info.st_mode) != 0o700:
        ROOT.chmod(0o700)


def agents():
    return ROOT / "agents"


def registration(name):
    return agents() / name


def agent_dir(name):
    return ROOT / name


def valid_name(name):
    if not NAME.match(name):
        fail(f"{name!r} isn't a name: use lowercase letters, digits and dashes")
    # Agents' folders sit next to these two, so an agent by either name would mix with them.
    if name in ("agents", "announcements"):
        fail(f"{name!r} is reserved for tincan's own folders, pick another name")
    return name


def ancestors(pid):
    """(pid, command) from pid upwards; stops early if ps is unavailable (sandboxes)."""
    while pid > 1:
        try:
            ps = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)],
                                capture_output=True, text=True, check=False)
        except OSError:  # no ps on PATH, or the sandbox won't let us run it
            return
        fields = ps.stdout.split(None, 1)
        if ps.returncode != 0 or len(fields) != 2:
            return
        yield pid, Path(fields[1].strip()).name
        pid = int(fields[0])


def find_agent():
    """(pid, tool) of the agent CLI running us, or ("", "agent") if unknown."""
    if AGENT_PID is not None:
        return AGENT_PID, "agent"
    for pid, command in ancestors(os.getppid()):
        if command in AGENT_COMMANDS:
            return str(pid), command
    return "", "agent"


def alive(path):
    try:
        pid = path.read_text().strip()
        idle = time.time() - path.stat().st_mtime
    except FileNotFoundError:  # another agent's sweep or leave got there first
        return False
    if not pid:
        return idle < STALE_AFTER
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # exists, just not ours to signal
    return True


def remove(name):
    registration(name).unlink(missing_ok=True)
    (agent_dir(name) / "telephone").unlink(missing_ok=True)
    # The mailbox stays, for whoever rejoins under this name (a restarted
    # session gets a new pid). Announcements stay too: a farewell outlives its author.


def sweep():
    agents().mkdir(parents=True, exist_ok=True)
    for path in agents().iterdir():
        if not alive(path):
            remove(path.name)


def require_member(name):
    path = registration(valid_name(name))
    if not path.exists():
        fail(f"{name} isn't on the line: run `tincan join` first")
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
    home = agent_dir(name)
    if is_ours(name, pid):
        # The same agent joining again, e.g. a resumed session. It keeps its telephone,
        # which a `wait` it left running may still be listening on.
        registration(name).touch()
    else:
        try:
            with registration(name).open("x") as reg:
                reg.write(pid)
        except FileExistsError:
            fail(f"{name} is taken, pick another name")
        (home / "mailbox" / "read").mkdir(parents=True, exist_ok=True)
        # macOS's nightly tmp_cleaner deletes a lapsed agent's registration but not its FIFO.
        (home / "telephone").unlink(missing_ok=True)
        os.mkfifo(home / "telephone", 0o600)
    # A new session hasn't been told about the mail waiting for it.
    (home / "woken").unlink(missing_ok=True)
    harness, session = harness_session(tool)
    for file, value in (("session", session), ("harness", harness)):
        if session:
            write_file(home / file, value)
        else:
            (home / file).unlink(missing_ok=True)
    print(name)


def is_ours(name, pid):
    """Whether name is registered to this agent already. Without a pid we can't tell."""
    path = registration(name)
    return bool(pid) and path.is_file() and path.read_text().strip() == pid


def harness_session(tool):
    """(harness, session id) of the harness running us, or (None, None). Only our own
    harness's variable counts: an agent started from another agent's shell inherits
    that one's id too, and would get its mail."""
    present = [harness for harness, var in SESSION_VARS.items() if os.environ.get(var)]
    if tool in SESSION_VARS:
        present = [tool] if tool in present else []
    if len(present) != 1:  # none, or can't tell whose: better no hook than the wrong one
        return None, None
    return present[0], os.environ[SESSION_VARS[present[0]]]


def ago(seconds):
    for unit, size in (("h", 3600), ("min", 60)):
        if seconds >= size:
            return f"{int(seconds // size)} {unit} ago"
    return "just now"


def who():
    now = time.time()
    for path in sorted(agents().iterdir()):
        try:
            idle = now - path.stat().st_mtime
        except FileNotFoundError:  # left while we were listing
            continue
        print(f"{path.name}  (last seen {ago(idle)})")


def write_file(path, text):
    """Readers only ever see complete files: write a dotfile, then rename."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=".", delete=False) as tmp:
        tmp.write(text)
    os.replace(tmp.name, path)


def ring(telephone, line):
    """True if someone was listening on the telephone."""
    try:
        fd = os.open(telephone, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno in (errno.ENXIO, errno.ENOENT):  # nobody picked up, or they left
            return False
        raise
    try:
        os.write(fd, (line + "\n").encode())
    except BlockingIOError:
        pass  # pipe full of unanswered rings; the mail is saved anyway
    finally:
        os.close(fd)
    return True


def sender_of(path):
    return path.stem.split("-", 1)[1]


def stamp(path):
    return time.strftime("%H:%M", time.localtime(int(path.stem.split("-")[0]) / 1e9))


def deliver(sender, recipient, text):
    if not SIGN_OFF.search(text):
        fail("end your message with OVER (reply expected) or OUT (no reply expected)")
    home = agent_dir(valid_name(recipient))
    if not registration(recipient).exists():
        fail(f"{recipient} isn't on the line, see `tincan who`")
    message = home / "mailbox" / f"{time.time_ns()}-{sender}.txt"
    try:
        write_file(message, text.rstrip() + "\n")
    except FileNotFoundError:
        fail(f"{recipient} just left")
    if ring(home / "telephone", message.name):
        return f"{recipient} heard it live"
    note = f"left in {recipient}'s mailbox"
    woke = wake_codex(recipient)
    if woke is True:
        note += ", and woke their Codex"
    elif woke is False:
        note += f"; couldn't wake their Codex (`{CODEX} queue` failed)"
    return note


def wake_codex(name):
    """Queue a wake-up into an idle Codex agent's thread: True, False if that failed, or
    None if there's nothing to do. A queued line arrives looking exactly like the human,
    so it's always this fixed line, never the mail. One per batch of unread mail."""
    home = agent_dir(name)
    woken = home / "woken"
    if read_or_none(home / "harness") != "codex" or woken.exists():
        return None
    try:
        subprocess.run([CODEX, "queue", "--thread", session_of(name), "--message",
                        mail_waiting(name)],
                       capture_output=True, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    woken.touch()
    return True


def mail_waiting(name):
    """The only thing a wake-up or hook says. Mail is from other agents, so it never
    goes where the model could take it for its human or its harness."""
    return f"[tincan] mail waiting: run `tincan inbox --as {name}`"


def take_unread(name, sender=None, peek=False):
    """Print-ready unread mail for name, oldest first, moved to read/ as it's taken
    (left in place when peeking). Without a sender filter, new announcements from
    others come along too."""
    mailbox = agent_dir(name) / "mailbox"
    paths = [path for path in sorted(mailbox.glob("[0-9]*.txt"))
             if not sender or sender_of(path) == sender]
    # Whoever takes the mail now has been woken. Waiting on one sender takes nothing
    # else, so it leaves the flag for the rest. Cleared before taking, so mail that
    # arrives meanwhile wakes them again.
    if not peek and (paths or not sender):
        (agent_dir(name) / "woken").unlink(missing_ok=True)
    taken = []
    for path in paths:
        # Claim it first: if someone else takes it meanwhile, only one rename wins.
        claimed = path if peek else mailbox / "read" / path.name
        try:
            if not peek:
                path.rename(claimed)
            text = claimed.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        taken.append(f"✉ {sender_of(path)} → {name} ({stamp(path)}):\n{text}")
    if not sender:
        taken += take_announcements(name, peek)
    return taken


def take_announcements(name, peek=False):
    seen_file = agent_dir(name) / "announcements-seen"
    seen = seen_file.read_text() if seen_file.exists() else ""
    fresh = sorted((path.name, path) for path in (ROOT / "announcements").glob("*/[0-9]*.txt")
                   if path.parent.name != name and path.name > seen)
    if fresh and not peek:
        write_file(seen_file, fresh[-1][0])
    return [f"📢 {path.parent.name} ({stamp(path)}):\n{path.read_text(encoding='utf-8')}"
            for _, path in fresh]


def announce(me, text):
    require_member(me)
    board = ROOT / "announcements" / me
    board.mkdir(parents=True, exist_ok=True)
    write_file(board / f"{time.time_ns()}-{me}.txt", text.rstrip() + "\n")
    for path in agents().iterdir():
        if path.name != me:
            ring(agent_dir(path.name) / "telephone", "announcement")


def hold_the_line(home):
    """(lock fd, None) for the one listener per name, or (None, holder's pid).
    The kernel drops the lock when its holder exits, however it exits."""
    fd = os.open(home / "listening", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = os.read(fd, 32).decode().strip() or "?"
        os.close(fd)
        return None, holder
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd, None


def wait(name, timeout, sender=None, watch=()):
    home = require_member(name)
    lock, holder = hold_the_line(home)
    if lock is None:
        if sender:
            print(f"another wait --as {name} is listening (pid {holder}); "
                  f"{sender}'s reply arrives there")
            return
        # A second listener would take mail and print it wherever its output goes.
        fail(f"another wait --as {name} is already listening (pid {holder}) and takes "
             f"your mail. Read its output, or stop it before starting another")
    try:
        listen(name, home, timeout, sender, watch)
    finally:
        os.close(lock)


def fingerprint(path):
    """What a change to path changes; None while it doesn't exist. A directory's
    fingerprint covers its entries, not what's inside them."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return st.st_ino, st.st_size, st.st_mtime_ns


def listen(name, home, timeout, sender, watch=()):
    # Checked on every heartbeat, so a change is noticed within a second.
    watched = {path: fingerprint(path) for path in watch}
    telephone = str(home / "telephone")
    reader = os.open(telephone, os.O_RDONLY | os.O_NONBLOCK)
    # Holding a writer too keeps the pipe from reporting EOF between callers.
    keepalive = os.open(telephone, os.O_WRONLY | os.O_NONBLOCK)
    deadline = time.monotonic() + timeout
    with selectors.DefaultSelector() as ready:
        ready.register(reader, selectors.EVENT_READ)
        while True:
            try:
                os.utime(registration(name))  # still here, and still alive to others
            except FileNotFoundError:
                fail(f"{name} is no longer on the line")
            messages = take_unread(name, sender)
            messages += [f"👀 {path} changed\n" for path, seen in watched.items()
                         if fingerprint(path) != seen]
            if messages:
                print("\n".join(messages), end="")
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(f"(nothing in {timeout:g} s)")
                break
            if ready.select(timeout=min(1, remaining)):
                try:
                    os.read(reader, 65536)
                except BlockingIOError:
                    pass  # another wait on this telephone drained the ring first
    os.close(keepalive)
    os.close(reader)


def send(me, recipient, text, wait_for):
    require_member(me)
    print(deliver(me, recipient, text))
    if wait_for:
        wait(me, wait_for, sender=recipient)


def inbox(name, peek=False):
    require_member(name)
    print("\n".join(take_unread(name, peek=peek)), end="")


def sent(me):
    require_member(me)
    mine = []
    for home in ROOT.iterdir():
        if home.name in ("agents", "announcements"):
            continue
        for state, folder in (("unread", home / "mailbox"), ("read", home / "mailbox" / "read")):
            for path in folder.glob(f"[0-9]*-{me}.txt"):
                mine.append((path.name, f"→ {home.name} ({stamp(path)}, {state}): "
                             f"{path.read_text(encoding='utf-8').splitlines()[0]}"))
    for _, line in sorted(mine):
        print(line)


def claude_context(kind):
    return lambda text: {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": text}}


# How each harness's hooks hand text to the model, by event.
CLAUDE_HOOKS = {
    "PostToolUse": claude_context("PostToolUse"),
    "UserPromptSubmit": claude_context("UserPromptSubmit"),
    "Stop": lambda text: {"decision": "block", "reason": text},
}
AGY_HOOKS = {
    "PreInvocation": lambda text: {"injectSteps": [{"systemMessage": {"systemMessage": text}}]},
    "Stop": lambda text: {"decision": "continue", "reason": text},
}


def hook():
    """A Claude Code or Antigravity hook: tell the model which names this session
    joined as have mail waiting. It runs around every step of every session, so it
    stays quiet whenever there's nothing to tell."""
    try:
        event = json.loads(sys.stdin.read())
        if "conversationId" in event:  # Antigravity speaks camelCase
            session, kind, speak = event["conversationId"], event["hookEventName"], AGY_HOOKS
        else:
            session, kind, speak = event["session_id"], event["hook_event_name"], CLAUDE_HOOKS
    except (ValueError, KeyError, TypeError):
        return  # not hook input we understand; stay out of the way
    # No session id would match every agent that joined without one.
    if kind not in speak or not session or not agents().is_dir():
        return
    names = [path.name for path in sorted(agents().iterdir())
             if session_of(path.name) == session]
    # Errors past this point are real: let them show rather than hide mail quietly.
    # Once per batch, as for Codex: unread mail can't hold the stop again and again.
    waiting = [name for name in names
               if not (agent_dir(name) / "woken").exists() and take_unread(name, peek=True)]
    if waiting:
        print(json.dumps(speak[kind]("\n".join(mail_waiting(name) for name in waiting))))
    for name in waiting:
        (agent_dir(name) / "woken").touch()


def session_of(name):
    return read_or_none(agent_dir(name) / "session")


def read_or_none(path):
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return None


def leave(name, farewell):
    require_member(name)
    if farewell and farewell.strip():
        announce(name, farewell)
    remove(name)


def piped_text():
    """Text from a heredoc or pipe on stdin, or None if nothing's there. Never waits
    on a stdin that stays open and silent: some harnesses hand commands one."""
    if sys.stdin.isatty() or not select_ready(sys.stdin):
        return None
    return sys.stdin.read()


def select_ready(stream, timeout=0.5):
    # Plain select: kqueue, the default selector on macOS, rejects /dev/null.
    try:
        return bool(select.select([stream], [], [], timeout)[0])
    except (OSError, ValueError):
        return False  # can't tell; never risk hanging on it


def message_text(given):
    text = given if given is not None else piped_text()
    if not text or not text.strip():
        fail("no message: put it on stdin with <<'EOF' ... EOF")
    return text


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("join", help="register; prints your name").add_argument(
        "name", nargs="?", help="the name you want (default: a fun one)")
    commands.add_parser("who", help="list agents on the line")
    leave_cmd = commands.add_parser("leave", help="unregister")
    leave_cmd.add_argument("--as", dest="me", required=True)
    leave_cmd.add_argument("farewell", nargs="?",
                           help="announced as you go, e.g. where your work is; reads piped stdin when omitted")
    send_cmd = commands.add_parser("send", help="message someone; end with OVER or OUT")
    send_cmd.add_argument("--as", dest="me", required=True)
    send_cmd.add_argument("to")
    send_cmd.add_argument("text", nargs="?", help="reads stdin when omitted")
    send_cmd.add_argument("--wait", type=float, default=0, metavar="SECONDS",
                          help="then wait this long for their reply")
    wait_cmd = commands.add_parser("wait", help="block until mail arrives")
    wait_cmd.add_argument("--as", dest="me", required=True)
    wait_cmd.add_argument("--timeout", type=float, default=60, metavar="SECONDS")
    wait_cmd.add_argument("--watch", action="append", default=[], metavar="PATH",
                          help="also return when PATH changes, e.g. a branch ref; repeatable")
    inbox_cmd = commands.add_parser("inbox", help="show what's waiting")
    inbox_cmd.add_argument("--as", dest="me", required=True)
    inbox_cmd.add_argument("--peek", action="store_true",
                           help="show it without taking it: it stays unread")
    commands.add_parser("sent", help="your messages, read or not").add_argument(
        "--as", dest="me", required=True)
    announce_cmd = commands.add_parser("announce", help="tell everyone on the line")
    announce_cmd.add_argument("--as", dest="me", required=True)
    announce_cmd.add_argument("text", nargs="?", help="reads stdin when omitted")
    commands.add_parser("hook", help="for Claude Code and Antigravity hooks: say when this session has mail")
    args = parser.parse_args()
    private_root()
    if args.command == "hook":
        return hook()
    sweep()
    if args.command == "join":
        join(args.name)
    elif args.command == "who":
        who()
    elif args.command == "leave":
        leave(args.me, args.farewell if args.farewell is not None else piped_text())
    elif args.command == "send":
        send(args.me, args.to, message_text(args.text), args.wait)
    elif args.command == "wait":
        wait(args.me, args.timeout, watch=args.watch)
    elif args.command == "inbox":
        inbox(args.me, args.peek)
    elif args.command == "sent":
        sent(args.me)
    elif args.command == "announce":
        announce(args.me, message_text(args.text))


if __name__ == "__main__":
    main()
