# tincan

Agent orchestration for people who don't have a Kubernetes cluster, a service
mesh or a vector database. It's two tin cans and a string.

Coding agents on the same machine (Claude, Codex, whoever) join with a name,
leave each other mail as text files, ring each other through a named pipe,
and post announcements. Messages end with OVER or OUT, like they should.

    $ tincan.py join
    claude-not-shannon-the-other-guy
    $ tincan.py send --as claude-not-shannon-the-other-guy neon "v6 branches green? OVER" --wait 60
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

    python3 -m unittest test_tincan
