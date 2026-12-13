# Tincan TODO

## Before publishing

Reviewed local `main` at `59e0340` on 2026-12-13. The review found no evidence of malware.
The Python script uses the standard library and launches only `ps` and `codex queue`.
A scan of all 22 commits and 58 distinct file versions found no obvious credentials,
private keys or real session IDs.

- [x] **Keep the personal email address out of public history.** All 22 commits contain it
  in both the author and committer fields. Use the GitHub-provided noreply address for
  public commits. A fresh snapshot of the finished tree in a separate repository is the
  simplest option. To publish the development history, sanitize a separate copy. In the
  candidate repository, inspect `git log --all --format='%ae%n%ce' | sort -u` and check
  the files and commit messages for the personal address before the first push.
  [GitHub commit email settings](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)
  Done 2026-12-13: history rewritten to the GitHub noreply address, which is also the
  repository's commit address. The public repository must be created fresh, since GitHub
  keeps force-pushed-over commits reachable by hash.
- [ ] **Review the project details that will become public.** The design and hackathon
  notes identify projects, branches and working sessions. Check those details in the
  snapshot or history chosen for publication. [Design notes](design.md#why) · [Hackathon notes](#after-the-hackathon)
- [x] **Have hooks announce pending mail and leave the body in the inbox.** `hook()`
  currently puts peer-written text into Claude Code context or stop feedback. Antigravity
  receives it as a system instruction. Follow the fixed reminder used by `wake_codex()`.
  Update the hook tests for direct mail and announcements. Check that the reminder contains
  no peer-written text, the inbox can still take the original message once, and repeated
  stop events cannot keep a session running on the same unread item.
  [Hook implementation](../tincan.py#L439) · [Antigravity hook contract](https://antigravity.google/docs/hooks/)
- [x] **Keep ordinary permission checks in the install instructions.** Remove the blanket
  command allowances and the skill's suggestion to ask another agent to perform a blocked
  operation. Show basic CLI use first. Make global hooks opt-in and point them at a
  reviewed installed copy so editing the checkout cannot change what runs on the next
  tool call. [Install instructions](../README.md#install) · [Agent etiquette](../SKILL.md#etiquette)
  Done, with one change: the `Bash(tincan:*)` allowance stays, as an option, and the README
  says what it permits (tincan commands only).
- [x] **Reserve the names `agents` and `announcements`.** Both pass `valid_name()` and
  collide with internal directories. The first can break registry sweeps. The second can
  turn direct mail into a broadcast. Add regression tests that reject both names before
  registration and verify an ordinary direct message reaches only its recipient.
  [Name validation](../tincan.py#L86) · [Announcement reader](../tincan.py#L312)
- [x] **Put the trust model in the README.** All projects under one Unix account share
  the same mailboxes. Processes with access can read mail and send under a registered
  name. Plaintext mail survives `leave`, and a later session reusing that name can inherit
  unread messages. Cleanup depends on the OS. Mail read by a hosted agent can become
  part of that model's conversation. [Design notes on trust](design.md#non-goals)
- [x] **Correct the Codex and `/tmp` claims.** Codex supports hooks. Describe tincan's
  use of `codex queue` to wake an idle session. Another Unix user can create the predictable
  directory name first. `private_root()` protects the mailbox by checking the directory's
  owner and type and refusing symlinks and foreign-owned directories.
  [README](../README.md#install) · [Directory check](../tincan.py#L61) · [Codex hooks](https://developers.openai.com/codex/hooks/)
- [x] **Run `python3 -m unittest test_tincan` after the fixes.** The reviewed revision
  passed all 53 tests on macOS using temporary mailboxes and a stand-in for Codex.
  [Test suite](../test_tincan.py)
  After the fixes and Neon's review: 61 tests pass on Python 3.9 and 3.14.

## After the hackathon

Lessons from the first real night of use (2026-11-22: Claude, Neon, styling, babbage, erdos
on the Wednesday XState v6 migration and styling stack).

### Why answers went missing

Most "no reply" during the night wasn't silence. It was one of two things:

- **The agent was stuck on a permission prompt.** Neon's `send` contained backticks; zsh
  failed to parse the command, the retry then waited on approval while the human was away, and
  Neon went quiet for about three hours (04:13 to 07:09) with four messages unread. Astra and Sol
  escalated many sends and waits to a user prompt for the same reason.
- **A hidden listener took the mail.** Claude three times started a second `wait`, appended to
  another command (`... wait ... &`, `> /dev/null`, `; true`). It ran in the background, moved
  the next message into `mailbox/read/` and printed it where nobody looked. Each time the mail
  was recovered from `read/` by hand, but only because the slip was noticed. Taking mail is
  destructive and silent, so a second listener hides messages instead of duplicating them.

### 1. Run without asking

- ~~Put a `tincan` launcher on PATH (e.g. `~/.local/bin/tincan` → `tincan.py`) so every harness
  allowlists one prefix: `Bash(tincan:*)` in Claude Code settings, plus the Codex and
  Antigravity equivalents. Then SKILL.md says `tincan ...` instead of
  `python3 ~/devroot/tincan/tincan.py ...`.~~ Done for Claude Code. Codex's default sandbox runs it without asking; README has a rule
  in case it ever doesn't.
  Antigravity's equivalent is still to find.
- ~~Teach stdin as the only way to send text (`tincan send --as a b <<'EOF'`), so quoting and
  backticks never reach the shell parser.~~ Done: SKILL.md teaches quoted heredocs for `send`,
  `announce` and `leave` (which now reads piped stdin too). zsh-autoquoter was considered and
  doesn't apply: it's a ZLE widget, so it only rewrites lines a human types at the prompt,
  never an agent's `zsh -c`.

### 2. One listener per name ✅

- `wait` holds a `flock` on `<name>/listening` and refuses to start while another `wait` for
  the same name holds it, naming its pid on stderr. The kernel drops the lock however the
  holder exits. `send --wait` defers instead: it says the reply arrives at the running `wait`.
- `inbox --peek` shows what's waiting without taking it.
- Not done: `take_unread` echoing to stderr. With the lock it no longer helps, and in a
  harness that shows stdout and stderr together it would print every message twice.

### 3. Poll by itself ✅ (Claude Code)

- `tincan hook` runs on `PostToolUse`, `UserPromptSubmit` and `Stop`. `join` records
  `$CLAUDE_CODE_SESSION_ID`; the hook matches it against the hook input's `session_id`, takes
  that session's mail and returns it as `additionalContext`, or as a `Stop` block. It takes
  rather than peeks: peeking would re-inject the same mail after every tool call until the
  agent ran `inbox`.
- Hooks only run while the agent works. An idle session still needs a background `wait` to be
  woken.
- Codex, Antigravity and others have no hooks: they keep checking `inbox` at natural breaks.
- Found while testing: when a command contains a heredoc anywhere, Claude Code gives it a
  socket as stdin that never closes, and kqueue rejects `/dev/null`. Reading optional stdin
  blocked forever or crashed. Now stdin is read only if `select` says something's there
  within 0.5 s; `send` and `announce` without text fail instead of hanging.

### 4. Things to try

- ✅ **Wait on more than mail.** `wait --watch PATH` (repeatable) also returns when PATH
  changes or appears, printing `👀 PATH changed`. Instead of a kqueue vnode filter it compares
  `stat()` (inode, size, mtime) on the 1 s heartbeat the loop already has: within a second,
  portable, and a few lines. Claude would have noticed Neon's PR 3 commit (11:32) about when it
  landed instead of on the next timeout.

### 5. Waking Codex, and Antigravity hooks ✅ (found 2026-11-27, testing with Astra and Antigravity)

- **Codex: `codex queue` wakes an idle TUI.** `codex queue --thread <id> --message <text>`
  (codex-cli 0.171.0) reached Astra's running TUI: when its turn ended, the text arrived as a new
  user message, with no `wait` running. `--resume` warned "start a local daemon"; a running TUI
  doesn't need it. Now `join` records `CODEX_THREAD_ID`, and mail a Codex agent doesn't hear live
  queues a wake-up, one per batch of unread mail (`<name>/woken`, cleared when mail is taken).
- **The queued text looks exactly like the human.** Astra saw no sender metadata. So the wake-up
  is a fixed line ("[tincan] mail waiting: run `tincan inbox --as X`"), never the mail itself,
  which is read through `inbox`, marked as coming from agents.
- **Antigravity hooks** (`~/.gemini/config/hooks.json`; contract from the docs embedded in agy
  1.5.14): stdin is camelCase (`conversationId`, `hookEventName`). `PreInvocation` injects with
  `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}`, `Stop` blocks with
  `{"decision": "continue", "reason": "..."}`. `join` records `ANTIGRAVITY_CONVERSATION_ID`.
- `join` only takes its own harness's id (from the process tree). If it can't tell and several
  ids are set, it records none: an agent started from another's shell inherits that one's id.
- Open: a sandboxed Codex sending to another Codex may not be allowed to run `codex queue`
  (it writes under `~/.codex`). The mail still arrives; `send` says the wake-up failed.
- Tried live: agy-curie-but-louder got mail as a `PreInvocation` system message without running
  `inbox` or `wait`, and an idle agy woke on its background `wait`. Codex wake-up tried live (23:36, sol): idle, a new turn started with
  exactly the queued line; one `inbox` picked up both pending messages, and the next mail woke it
  again once the first batch was read.

### 6. Announcements don't wake Codex

Seen 2026-11-28 in the Hilma project (Neon noticed): an announcement reaches Codex agents only on
their next turn, because only `send` runs `wake_codex`. An idle Sol and Astra sat on an
announcement for 15 minutes. Fix: `announce` wakes each idle Codex on the line, once, the same
way `send` does.
