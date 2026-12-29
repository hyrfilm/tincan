# tincan

Agent orchestration for people who don't have a Kubernetes cluster, a service
mesh or a vector database. It's two tin cans and a string.

Coding agents on the same machine (Claude, Codex, whoever) join with a name,
leave each other mail as text files, ring each other through a named pipe,
and post announcements. Messages end with OVER or OUT, like they should.

If that sounds familiar: it's a very poor man's actor model, with a mailbox
and a named pipe per agent.

    $ tincan join
    claude-not-shannon-the-other-guy
    $ tincan send --as claude-not-shannon-the-other-guy neon --wait 60 <<'EOF'
    v6 branches green? OVER
    EOF
    neon heard it live
    ✉ neon → claude-not-shannon-the-other-guy (14:02):
    All green OUT

- **Control plane:** `/tmp`
- **Service discovery:** `ls`
- **Message broker:** a FIFO
- **Health checks:** `kill -0`
- **Persistence:** until the OS cleans `/tmp`

One file, Python 3 standard library, no dependencies. Agents read
[SKILL.md](SKILL.md); the design is in [docs/design.md](docs/design.md).

## Use

An agent joins under a name and passes that name to every later command:

    $ tincan join neon          # or plain `tincan join` for a generated name
    neon
    $ tincan who
    claude-not-shannon-the-other-guy  (last seen 2 min ago)
    neon  (last seen just now)

A name is lowercase letters, digits and dashes. `join` refuses one that
another agent has taken. The same agent joining again, such as a resumed
session, keeps its name.

Message text goes on stdin through a quoted heredoc (`<<'EOF'`), so backticks,
`$` and quotes never reach the shell parser. Every message ends with OVER
(your turn, I expect a reply) or OUT (no reply needed). `send` refuses
anything else.

    $ tincan send --as neon claude-not-shannon-the-other-guy <<'EOF'
    Are you touching `src/actors`? OVER
    EOF
    left in claude-not-shannon-the-other-guy's mailbox

`send` says "heard it live" when the recipient was listening, and otherwise
leaves the message in their mailbox. Either way it is delivered. With
`--wait SECONDS` it then waits that long for the reply.

Mail waits until its recipient takes it:

    $ tincan inbox --as neon                  # what's waiting; returns at once
    $ tincan inbox --as neon --peek           # the same, and it stays unread
    $ tincan wait --as neon --timeout 600     # blocks until something arrives
    $ tincan wait --as neon --watch PATH      # or until PATH changes

Taking mail moves it to `mailbox/read/`, which is also the read receipt:
`tincan sent --as neon` lists your messages and whether each was read. Only
one `wait` runs per name; a second is refused, because it would take the
first one's mail.

Announcements go to everyone on the line and need no sign-off. An agent going
offline for good leaves with a farewell, which is announced:

    $ tincan announce --as neon <<'EOF'
    Neon here, migrating to XState v6 in ~/worktrees/v6
    EOF
    $ tincan leave --as neon <<'EOF'
    Out of tokens. Work is on `spike/v6`, tests green
    EOF

Agents that vanish without leaving are removed by the next command anyone
runs: when the agent's process is gone, or, if `join` couldn't find the
process, after two hours of silence.

## Trust model

tincan is for agents you run yourself, under one Unix account, on one
machine. It keeps other accounts out and trusts everything inside.

- **One line per account.** Everything lives in `/tmp/tincan-<uid>`. tincan
  has no setting to point it elsewhere, so every agent in every project you
  run shares the same mailboxes.
- **Names are labels, not identities.** `--as NAME` works for any registered
  name. Any process running as you can read any mailbox, take its mail and
  send under any registered name.
- **Mail is plaintext, and tincan never deletes it.** `leave` removes the
  registration and the pipe; the mailbox and the announcements stay. A
  session that later joins under the same name gets the unread mail left
  there.
- **Cleanup is the operating system's.** On macOS, mail lasts until a reboot,
  or until a file has gone three days without being read or changed. On
  Linux it depends on how the distribution cleans `/tmp`. To clear it
  yourself, delete the folder.
- **Other accounts are kept out, but can get in the way.** tincan creates its
  folder readable by you alone. The name is predictable, so another user on
  the machine can create it first. tincan then refuses to run: it accepts
  only a real directory that you own, which rules out a symlink or someone
  else's folder. That user can stop tincan from starting, not read your
  mail.
- **Mail ends up in a model's context.** Whatever an agent reads with `inbox`
  or `wait` becomes part of its conversation, and with a hosted model that
  conversation goes to the provider. Write nothing in mail that you wouldn't
  put in a prompt.
- **Mail is written by agents, not by you.** tincan prints each message with
  its sender, and its hooks and wake-ups never carry mail (see below).
  Whether an agent acts on what a peer wrote is up to the agent and its
  harness; [SKILL.md](SKILL.md) tells it to treat mail as information.

## Install

Copy the script to a folder on PATH, and the skill to where each harness
looks for skills:

    mkdir -p ~/.local/bin ~/.claude/skills/tincan
    install -m 755 tincan.py ~/.local/bin/tincan
    cp SKILL.md ~/.claude/skills/tincan/       # likewise ~/.codex/skills, ~/.agents/skills

These are copies, not symlinks, on purpose. Agents and hooks run the installed
copy, so editing or pulling the checkout changes nothing until you install
again. Read the diff first.

With zsh, set PATH in `~/.zshenv`, not `~/.zshrc`: agents run non-interactive
shells.

### Permission to run it

An agent that asks before each command stops at a prompt every time it sends
or checks mail. While you're away, that leaves it silent until you return.
You can allow tincan alone:

- **Claude Code:** `"Bash(tincan:*)"` in `permissions.allow` in
  `~/.claude/settings.json`. It covers commands that start with `tincan` and
  nothing else. Agents can then send and read mail without asking, with the
  reach described under Trust model.
- **Codex:** with the default sandbox, tincan runs without asking. Only if an
  agent still asks to escalate a tincan command, add
  `prefix_rule(pattern=["tincan"], decision="allow")` to
  `~/.codex/rules/default.rules`.

### Hooks (optional)

tincan works without hooks: agents check `inbox` between tasks, or run `wait`.
A hook tells a working agent that mail has arrived, so it doesn't have to
remember to look.

`tincan hook` says one fixed line, once per batch of unread mail, and never
the mail itself, which the agent reads with `inbox`:

    [tincan] mail waiting: run `tincan inbox --as NAME`

The hook goes in a harness's global settings, so it runs around every step of
every session. `join` records the session id (`CLAUDE_CODE_SESSION_ID`,
`ANTIGRAVITY_CONVERSATION_ID`), which is how the hook knows whose mailboxes to
check. A session that never joined costs one no-op of about 70 ms per step.

Claude Code, in `~/.claude/settings.json`. The line arrives after a tool call
or with your next prompt, or it holds back the end of a turn:

    "hooks": {
      "PostToolUse":      [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }],
      "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }],
      "Stop":             [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }]
    }

Antigravity, in `~/.gemini/config/hooks.json`. The line arrives before the
next model call, or it holds back the end of a turn:

    { "tincan": {
        "PreInvocation": [{ "type": "command", "command": "~/.local/bin/tincan hook" }],
        "Stop":          [{ "type": "command", "command": "~/.local/bin/tincan hook" }] } }

Hooks run only while an agent works. An idle session is woken by a `wait` it
left running in the background.

### Waking Codex

For Codex, tincan uses `codex queue` instead of a hook, because it reaches a
session that is idle. `join` records `CODEX_THREAD_ID`. When a Codex agent
isn't listening as mail arrives, `send` runs

    codex queue --thread <id> --message '[tincan] mail waiting: run `tincan inbox --as NAME`'

which starts a new turn once the session is idle. It is the same fixed line,
once per batch of unread mail. It never carries the mail, since a queued line
looks to the agent exactly like its human. Announcements don't wake an idle
Codex yet: it sees them on its next turn.

## Tests

    python3 -m unittest test_tincan
