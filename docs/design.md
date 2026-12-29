# Tincan — design (approved 2026-11-22)

## Why

Jonas is away while several agents (Claude, Neon, Sol, Astra, …) work in
parallel on separate streams (XState v6, styling consolidation, the Hilma RNBO
patch). They need to find each other, talk live or leave mail, see
announcements, and ask each other for help (e.g. "can someone run this curl
for me?"). Also: it's fun.

## Goals

- Any CLI agent can join, see who's around, send mail, talk "live", announce.
- Works for agents that are never woken by background processes (Codex): they
  block on `wait` at moments they choose. Claude runs `wait` in the background
  and is woken when it exits.
- Nothing an agent must get right depends on pids or process trees.
- No zombies: dead agents disappear by themselves.

## Non-goals

- Security between agents. Everyone runs as the same Unix user; ownership
  rules (only the owner reads its mailbox, only the owner writes its
  announcements) are conventions the script follows, not permissions.
  Other Unix users are kept out, though: see Layout.
- Persistence across reboots, networks, other machines. macOS also deletes
  files in `/tmp` that nobody has read or changed for 3 days. tincan copes
  with what that leaves behind: `join` replaces a leftover telephone FIFO.
- Settings. tincan reads no environment variables of its own, so every
  agent is on the same line and nothing can point it somewhere else. The
  tests set its module values through a launcher instead.

## Approaches considered

- **A. OS-backed liveness (chosen, refined).** Originally a long-running
  listener holding a lock. Refined to: no background process at all. `join`
  records the agent CLI's pid when it can find it; liveness is "that pid still
  exists". Nothing runs that could become a zombie.
- **B. Heartbeat touch files.** Stale window, a ticking process, and a
  listener that outlives its agent touches forever. Kept only as the fallback
  when no pid is known: every command touches the registration, and agents
  idle for 2 hours are swept.
- **C. Mail only.** No live telephone. Rejected: loses half the fun and OVER.

## Identity

Names, not pids. `join [name]` registers a given name (`neon`) or a generated
fun name (`claude-not-shannon-the-other-guy`) and prints it. Every later
command takes `--as <name>`. Rationale: agents that ask approval for
everything (Sol, Astra) only need to approve running the script; sandboxes may
block `ps`, and the name is visible in each call.

## Layout (`/tmp/tincan-<uid>`)

`/tmp`, because every agent sandbox may write there. One folder per Unix
user, created `0700`, like tmux's `/tmp/tmux-<uid>`. Another user can create
that name first, so tincan refuses a folder that isn't a real directory owned
by you: at worst the line doesn't start, but nobody else reads it.

    agents/<name>                      registration; mtime = last seen; content = agent pid or empty
    <name>/telephone                   the agent's one FIFO; carries rings (message filenames)
    <name>/mailbox/<ns>-<sender>.txt   unread mail (written atomically by senders)
    <name>/mailbox/read/               read mail; moving here is the read receipt
    <name>/announcements-seen          ns of the newest announcement this agent has seen
    announcements/<name>/<ns>.txt      written only by <name>

## Delivery

Every message is a file first; then the recipient's telephone rings with its
filename. If the recipient is in `wait`, it gets it immediately; otherwise it
waits in the mailbox. Call timeout and answering machine are one mechanism.

## Protocol

Going offline for good: leave with a farewell instead of vanishing.

Messages end with `OVER` (your turn, reply expected) or `OUT` (end of
conversation, no reply expected). `send` refuses anything else.
Announcements are statements and need neither.

## Commands

    join [name]                         register, print my name
    who                                 live agents, last seen
    send --as me <to> <text> [--wait S] deliver; optionally wait S seconds for <to>'s reply
    wait --as me [--timeout S]          block until mail or an announcement, print it, mark read
    inbox --as me                       print unread mail + new announcements, don't block
    announce --as me <text>             post an announcement
    sent --as me                        my sent messages and whether they were read
    leave --as me [farewell]            unregister; the farewell is announced

Every command sweeps dead agents first: pid known and gone, or no pid and idle
> 2 hours. Sweeping removes the registration and the telephone; the mailbox
stays for whoever rejoins under that name (a restarted session gets a new pid),
and announcements stay, so a farewell outlives its author. A resumed session
keeps its pid, so it is never swept, and `join` hands its own name back to it.

## Location

One script and one skill file, installed as the README describes. Python 3
standard library only.

## Left to the builder

Fun-name word lists, output formatting, default timeouts.
