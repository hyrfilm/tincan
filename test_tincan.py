import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("tincan.py")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class Tincan(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "tincan"
        self.addCleanup(self._tmp.cleanup)
        # By default an agent is "this test process", which outlives every call.
        self.agent_pid = str(os.getpid())

    def env(self, **extra):
        return {**os.environ, "TINCAN_DIR": str(self.root),
                "TINCAN_AGENT_PID": self.agent_pid, **extra}

    def run_tincan(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True,
                              env=self.env(**env), timeout=30)

    def start_tincan(self, *args):
        return subprocess.Popen([sys.executable, str(SCRIPT), *args],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env())

    def join(self, name, **env):
        result = self.run_tincan("join", name, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return name

    def who(self):
        return self.run_tincan("who").stdout

    def registration(self, name):
        return self.root / "agents" / name


class Registry(Tincan):
    def test_join_with_name_is_listed_by_who(self):
        self.join("neon")
        self.assertIn("neon", self.who())

    def test_join_generates_unique_valid_names(self):
        first = self.run_tincan("join").stdout.strip()
        second = self.run_tincan("join").stdout.strip()
        self.assertRegex(first, NAME)
        self.assertNotEqual(first, second)

    def test_join_taken_name_fails(self):
        self.join("neon")
        self.assertNotEqual(self.run_tincan("join", "neon").returncode, 0)

    def test_invalid_name_rejected(self):
        result = self.run_tincan("join", "../escaped")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root.parent / "escaped").exists())

    def test_dead_pid_is_swept(self):
        sleeper = subprocess.Popen(["sleep", "60"])
        self.join("ghost", TINCAN_AGENT_PID=str(sleeper.pid))
        sleeper.kill()
        sleeper.wait()
        self.assertNotIn("ghost", self.who())

    def test_idle_without_pid_is_swept(self):
        self.join("sleepy", TINCAN_AGENT_PID="")
        three_hours_ago = time.time() - 3 * 60 * 60
        os.utime(self.registration("sleepy"), (three_hours_ago, three_hours_ago))
        self.assertNotIn("sleepy", self.who())

    def test_leave_unregisters(self):
        self.join("neon")
        self.run_tincan("leave", "--as", "neon")
        self.assertNotIn("neon", self.who())


if __name__ == "__main__":
    unittest.main()
