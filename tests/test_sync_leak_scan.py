"""tools/sync_from_skill.py leak scan: the backstop that aborts a sync when a published
payload carries a machine-local path or helper."""
import importlib.util
import os

import pytest

_spec = importlib.util.spec_from_file_location(
    "sync_from_skill", os.path.join(os.path.dirname(__file__), "..", "tools", "sync_from_skill.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


@pytest.mark.parametrize("text", [
    'p = r"C:\\Users\\someone\\x.mp4"',
    "D:/Users/a/b",
    "cd /mnt/c/Users/x/proj",
    "open('/home/alice/data')",
    "see /Users/bob/Documents",
    "from _platform import secret",
    'key = secret("GEMINI_API_KEY")',
    'sys.path.insert(0, "~/.claude/hooks")',
    r"\\nas\home\x",
    r"C:\Users\someone\x.mp4",
    "//nas/home/x",
    'sys.path.insert(0, "~/.claude/scripts")',
    "from claude_api import client",
    "GEMINI_API_KEY_SOMEONE is not set",
    "Pilot on 2031 春季年會 session B",
    "Pilot on the 2031 Spring Annual Meeting",
    "keep the result (C123)",
    "timestamps. C123 item 4.",
    "see r3001-07 for the report",
    "### Changed (pending the owner's decision before this ships)",
    "sync: drift - NOT reviewed for publication",
])
def test_leaks_are_caught(text):
    assert S.leak_scan("f.py", text.encode())


@pytest.mark.parametrize("text", [
    "Drop the tree into `~/.claude/skills/lecture-to-notes/`",
    "subprocess.run(['wsl.exe', '-d', 'Ubuntu'])",
    'timeout 900 $HOME/.local/bin/agy -p "x"',
    "return f'/mnt/{p[0].lower()}{p[2:]}'",
    "set `GEMINI_API_KEY` or `GROQ_API_KEY` first",
    "on the 2024-05 Conference-Y batch",
    "the C5-C6 level, C7 root",
    "claims naming ownership first; the owner of a segment",
])
def test_generic_text_passes(text):
    assert S.leak_scan("f.py", text.encode()) == []


def test_current_tree_is_clean():
    skill = os.path.expanduser("~/.claude/skills/lecture-to-notes")
    if not os.path.isdir(skill):
        pytest.skip("no upstream skill tree on this machine")
    from pathlib import Path
    deny = S.load_denylist(Path(skill))
    S._DENY[:] = deny
    hits = []
    for src, dst, fn in S.collect(Path(skill)):
        hits += S.leak_scan(dst.relative_to(S.REPO).as_posix(), S.render(src, fn), deny)
    assert hits == []


def test_slide_check_scripts_are_named_in_the_manifest():
    """Other shipped scripts import or print these two, so a source tree without them must stop
    the sync. A glob match alone would just publish nothing for them and report success."""
    named = {dst for _src, dst, _fn in S.FILES}
    assert {"scripts/slide_check.py", "scripts/patient_check.py"} <= named


def test_edits_abort_when_upstream_changes_shape():
    E = S.public_edits
    with pytest.raises(E.EditError):
        E.apply([E.swap("gone", "x")])("text without it")
    with pytest.raises(E.EditError):
        E.apply([E.swap("twice", "x")])("twice twice")
    with pytest.raises(E.EditError):
        E.apply([E.cut("start", "end")])("start but nothing after")
    with pytest.raises(E.EditError):
        E.apply([])("import claude" + "_api")      # a trace the edits missed


def test_removed_engine_leaves_no_trace_in_code_or_docs():
    """What the documents say leaves the computer must match the program: the public
    edition has no hosted slide-vision engine, so nothing may mention one."""
    from pathlib import Path
    root = Path(S.REPO)
    files = [root / f for f in ("README.md", "README.zh-TW.md", "SECURITY.md", "SKILL.md",
                                "config.example.yaml")]
    for d in ("docs", "reference", "scripts"):
        files += [p for p in (root / d).rglob("*") if p.suffix in (".md", ".py", ".js")]
    hits = [f"{p.relative_to(root)}: {m.group(0)}" for p in files
            for m in S.public_edits.FORBIDDEN.finditer(p.read_text(encoding="utf-8"))]
    assert hits == []
