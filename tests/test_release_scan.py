"""tools/scan_release.py: this tree is publishable, and the scan reads commit messages and
lines a later commit removed."""
import os
import subprocess
import sys

import pytest

from conftest import REPO

sys.path.insert(0, os.path.join(REPO, "tools"))
import scan_release  # noqa: E402
from leak_patterns import LEAK_PATTERNS  # noqa: E402


def test_working_tree_is_clean():
    try:
        names = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], check=True,
                               capture_output=True).stdout.decode().split("\0")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    hits = []
    for n in filter(None, names):
        p = os.path.join(REPO, n)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                try:
                    text = f.read().decode("utf-8")
                except UnicodeDecodeError:
                    continue
            hits += scan_release.scan_text(n, text, LEAK_PATTERNS)
    assert hits == []


def test_message_and_removed_line_are_found(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *a],
                       check=True, capture_output=True)
    try:
        git("init", "-q", "-b", "main")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    f = tmp_path / "a.md"
    f.write_text("clean\n", encoding="utf-8")
    git("add", "a.md"); git("commit", "-qm", "base"); git("tag", "base")
    f.write_text("clean\n2031 春季年會\n", encoding="utf-8")
    git("commit", "-qam", "add (C123)")
    f.write_text("clean\n", encoding="utf-8")
    git("commit", "-qam", "remove it again")
    monkeypatch.setattr(scan_release, "REPO", tmp_path)
    hits = scan_release.scan_ref("HEAD", "base", LEAK_PATTERNS)
    assert [h.split(", ")[-1] if "message" in h else h.split(" ", 2)[2] for h in hits] == [
        "1: internal ticket number", "adds to a.md: year + meeting name"]
    assert "春季" not in "".join(hits)          # reports the place, not the text
