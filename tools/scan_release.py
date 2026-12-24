#!/usr/bin/env python3
"""Scan a branch before it is published: every file at the ref, every commit message and
every line any commit adds (so a leak that a later commit removes is still found).

    python tools/scan_release.py [--ref HEAD] [--base origin/main] [--skill-dir DIR]

The sync tool scans only what it copies. CHANGELOG, README, tests and commit messages
never pass through it, which is what this is for. Prints place and reason, never the
matched text. Exit 1 on any hit. gitleaks (key values) is separate; run both.
"""
from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):      # piped on Windows: cp1252/cp950 cannot print Chinese paths
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from leak_patterns import LEAK_PATTERNS  # noqa: E402
from sync_from_skill import DEFAULT_SKILL_DIR, DENYLIST_NAME, load_denylist  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

# Files that spell some of the shapes on purpose.
SPELLS_THEM = {
    "tests/test_sync_leak_scan.py": None,            # the examples the patterns must catch
    "tests/test_release_scan.py": None,
    "tools/leak_patterns.py": None,                  # the patterns themselves
    "tests/test_gemini_asr.py": {"machine-local secret helper module"},   # asserts its absence
    "tools/sync_from_skill.py": {"machine-local secret helper module"},   # refuses it
    "SYNC-LEDGER.md": {"machine-local secret helper module", "private hooks directory",
                       "local secret-store lookup"},   # documents what the scan looks for
}


def scan_text(name: str, text: str, patterns) -> list[str]:
    allowed = SPELLS_THEM.get(name, set())
    hits = []
    if allowed is None:
        return hits
    for n, line in enumerate(text.splitlines(), 1):
        hits += [f"{name}:{n}: {why}" for pat, why in patterns
                 if why not in allowed and pat.search(line)]
    return hits


def _git(*args) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True,
                          capture_output=True).stdout


def scan_ref(ref: str, base: str, patterns) -> list[str]:
    hits = []
    with tarfile.open(fileobj=io.BytesIO(_git("archive", ref))) as tar:
        for m in tar:
            if m.isfile():
                try:
                    text = tar.extractfile(m).read().decode("utf-8")
                except UnicodeDecodeError:
                    continue
                hits += scan_text(m.name, text, patterns)
    for sha in _git("rev-list", "--reverse", f"{base}..{ref}").decode().split():
        msg = _git("show", "-s", "--format=%B", sha).decode("utf-8", "replace")
        hits += [f"commit {sha[:7]} message, {h.split(':', 1)[1]}"
                 for h in scan_text("message", msg, patterns)]
        name = ""
        for line in _git("show", "--format=", "--unified=0", "--no-ext-diff",
                         sha).decode("utf-8", "replace").splitlines():
            if line.startswith("+++ "):
                name = line[6:].strip('"\t')
            elif line.startswith("+"):
                hits += [f"commit {sha[:7]} adds to {name}: {h.rsplit(': ', 1)[1]}"
                         for h in scan_text(name, line[1:], patterns)]
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL_DIR,
                    help=f"where the private {DENYLIST_NAME} is; without one only the shapes run")
    args = ap.parse_args()
    names = load_denylist(args.skill_dir)
    hits = scan_ref(args.ref, args.base, LEAK_PATTERNS + names)
    for h in hits:
        print(h)
    print(f"{args.base}..{args.ref}: {len(hits)} hit(s) "
          f"({len(LEAK_PATTERNS)} shapes, {len(names)} private names)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
