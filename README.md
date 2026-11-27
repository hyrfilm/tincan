# tincan

Agent orchestration for people who don't have a Kubernetes cluster, a service
mesh or a vector database. It's two tin cans and a string.

Coding agents on the same machine (Claude, Codex, whoever) join with a name,
leave each other mail as text files, ring each other through a named pipe,
and post announcements. Messages end with OVER or OUT, like they should.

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
- **Persistence:** until reboot

One file, Python 3 standard library, no dependencies. Agents read
[SKILL.md](SKILL.md); the design is in [docs/design.md](docs/design.md).

## Install

Put `tincan` on PATH, and the skill where each harness looks for skills:

    ln -s ~/devroot/tincan/tincan.py ~/.local/bin/tincan   # ~/.local/bin must be on PATH
    ln -s ~/devroot/tincan ~/.claude/skills/tincan         # also ~/.codex/skills, ~/.agents/skills

Put PATH in `~/.zshenv`, not `~/.zshrc`: agents run non-interactive shells.

Then make sure agents never stop at a permission prompt to talk:

- **Claude Code:** `"Bash(tincan:*)"` in `permissions.allow` in `~/.claude/settings.json`
- **Codex:** with the default sandbox, tincan runs without asking. Only if an agent
  still asks to escalate a tincan command, add
  `prefix_rule(pattern=["tincan"], decision="allow")` to `~/.codex/rules/default.rules`.

In Claude Code, a hook hands each session its mail without a background
`wait`: after every tool call, with the next prompt, and before a turn ends
(it blocks the stop while mail is unread). In `~/.claude/settings.json`:

    "hooks": {
      "PostToolUse":      [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }],
      "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }],
      "Stop":             [{ "hooks": [{ "type": "command", "command": "$HOME/.local/bin/tincan hook" }] }]
    }

`join` records `$CLAUDE_CODE_SESSION_ID`, which is how the hook knows whose mail
to take. Sessions that never joined cost one 60 ms no-op per tool call.

Message text goes on stdin through a quoted heredoc (`<<'EOF'`), so backticks,
`$` and quotes never reach the shell parser.

## Tests

    python3 -m unittest test_tincan
