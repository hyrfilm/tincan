# Tincan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A skill (`SKILL.md` + `tincan.py`) that lets CLI agents on one machine register by name, mail each other, talk live over a FIFO, and post announcements.

**Architecture:** One stdlib-only Python script with argparse subcommands over a directory tree in `$TINCAN_DIR` (default `/tmp/tincan`). Messages are files written atomically; a per-agent FIFO carries rings. Liveness by recorded agent pid (`os.kill(pid, 0)`), falling back to registration mtime.

**Tech Stack:** Python 3.8+ stdlib (`argparse`, `os`, `selectors`, `subprocess`, `tempfile`, `unittest`).

**Spec:** `~/devroot/tincan/docs/design.md`

## Global Constraints

- Python standard library only; macOS and Linux.
- Root: `$TINCAN_DIR`, default `/tmp/tincan`.
- Names match `^[a-z0-9][a-z0-9-]{0,63}$`.
- `send` text must end with `OVER` or `OUT` (after stripping whitespace).
- Stale after 2 hours idle when no pid is known (`STALE_AFTER = 2 * 60 * 60`).
- `TINCAN_AGENT_PID` env var overrides pid detection (tests; also an escape hatch).
- Own repo at `~/devroot/tincan`; one commit per task.

## Review Focus

- Name with `/` or `..` → rejected, never touches paths outside the root.
- Sending to an unregistered name → clear error, non-zero exit, no file written.
- Message with newlines / non-ASCII / > 512 bytes → delivered intact (files, not pipe payloads).
- Recipient's FIFO exists but nobody reads it → `send` doesn't block or crash; reports "left in mailbox".
- `ps` unavailable (sandbox) → `join` still works with no pid.

---

### Task 1: Registry — join, who, leave, sweep

**Files:**
- Create: `~/devroot/tincan/tincan.py`
- Test: `~/devroot/tincan/test_tincan.py`

**Interfaces:**
- Produces: `run(*args, env=None) -> CompletedProcess` test helper in `test_tincan.py` that runs the script with `TINCAN_DIR` set to the test's temp dir; `agent_dir(name) -> Path`, `sweep(root) -> None`, `require_member(name) -> Path` (exits "join first" if unregistered, touches registration).

- [ ] **Step 1: Write failing tests** — `test_join_with_name_is_listed_by_who`, `test_join_generates_unique_name` (two joins without a name print different valid names), `test_join_taken_name_fails` (non-zero), `test_invalid_name_rejected` (`../x` non-zero, nothing created outside root), `test_dead_pid_is_swept` (`TINCAN_AGENT_PID` = pid of a `sleep 60` child, kill it, `who` omits), `test_idle_without_pid_is_swept` (`TINCAN_AGENT_PID=""`, `os.utime` registration 3 h back, `who` omits), `test_leave_unregisters`.
- [ ] **Step 2: Run** `python3 -m unittest test_tincan -v` — expect failures.
- [ ] **Step 3: Implement** `join`, `who`, `leave`, `sweep`. Pid detection: walk ancestors with `ps -o ppid=,comm= -p <pid>` (`check=False`), nearest whose basename is `claude` or `codex`; none → empty. Fun name: `<tool or "agent">-<template with a famous computer scientist/mathematician>`, retried while taken.
- [ ] **Step 4: Run tests** — expect PASS.

### Task 2: Mail, telephone, wait

**Interfaces:**
- Consumes: `require_member`, `agent_dir`, `sweep`.
- Produces: `deliver(sender, recipient, text) -> bool` (True = heard live), `take_unread(name) -> list[str]` (formatted lines, marks read).

- [ ] **Step 1: Write failing tests** — `test_send_without_listener_leaves_mail_read_once` (inbox shows it; second inbox shows nothing), `test_send_requires_over_or_out`, `test_send_to_unknown_fails`, `test_wait_receives_live_message` (Popen `wait --timeout 10`, then send; send says heard live, wait output has the text, wait exits within 5 s), `test_wait_times_out_quietly` (`--timeout 1`, exit 0), `test_send_wait_returns_reply` (Popen `send … --wait 10` from a, then b sends reply; a's output contains reply), `test_multiline_unicode_long_message_intact` (3 kB body with `\n` and `å`), `test_sent_shows_read_receipt` (unread before, read after recipient's inbox).
- [ ] **Step 2: Run** — expect failures.
- [ ] **Step 3: Implement.** Write `<ns>-<sender>.txt` via tempfile (`.`-prefixed) + rename in the recipient's mailbox. Ring: `os.open(fifo, O_WRONLY|O_NONBLOCK)`; ENXIO → not live. `wait`: hold FIFO open read+keepalive-write, `selectors` loop with 1 s tick, returns as soon as `take_unread` is non-empty (filtered by sender for `send --wait`).
- [ ] **Step 4: Run tests** — expect PASS.

### Task 3: Announcements

- [ ] **Step 1: Write failing tests** — `test_announcement_reaches_others_not_self`, `test_announcement_shown_once`.
- [ ] **Step 2: Implement** `announce`; `take_unread` also returns announcements from others newer than `announcements-seen`, then advances it.
- [ ] **Step 3: Run all tests** — expect PASS.

### Task 4: SKILL.md and install

- [ ] **Step 1:** Write `SKILL.md`: frontmatter (`name: tincan`, description of when to use), quick start, protocol (OVER/OUT), etiquette (announce what you're working on; ask before touching others' branches; `curl` help requests via announcements, used responsibly), Claude vs Codex waiting patterns, command reference.
- [ ] **Step 2:** Symlink into `~/.claude/skills/tincan`, `~/.codex/skills/tincan`, `~/.agents/skills/tincan`.
- [ ] **Step 3:** Smoke test as myself: `join`, `who`, `announce`, `inbox`, `leave` against the real `/tmp/tincan`.
