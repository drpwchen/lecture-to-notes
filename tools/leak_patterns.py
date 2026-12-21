"""Shapes that must never be published: machine-local paths and helpers, private key
names, internal ticket numbers, unreleased-decision notes, real event names.

Patterns are shapes, not names, so this list publishes nothing private. Names go in
the private denylist next to the upstream skill (see sync_from_skill.py).
"""
import re

LEAK_PATTERNS = [
    (re.compile(r"[A-Za-z]:[/\\]+Users[/\\]"), "absolute Windows user path"),
    (re.compile(r"/mnt/[a-z]/Users/"), "WSL path into a Windows user dir"),
    (re.compile(r"/home/[a-z][\w.-]*/"), "absolute Linux home path"),
    (re.compile(r"/Users/[A-Za-z][\w.-]*/"), "absolute macOS home path"),
    (re.compile(r"\b_platform\b"), "machine-local secret helper module"),
    (re.compile(r"\.claude[/\\]hooks"), "private hooks directory"),
    (re.compile(r"\.claude[/\\]scripts"), "private helper-script directory"),
    (re.compile(r"\bclaude[_]api\b"), "private API helper module"),
    (re.compile(r"\bsecret\(\s*[\"']"), "local secret-store lookup"),
    (re.compile(r"(?:[/\\]{2}|\\\\)nas[/\\]", re.I), "NAS share path"),
    # GEMINI_API_KEY is a public convention; GEMINI_API_KEY_SOMEONE is an entry in
    # somebody's own key store.
    (re.compile(r"\b[A-Z][A-Z0-9]*_API_KEY_[A-Z0-9]+"), "name of a private key-store entry"),
    # A real meeting: year next to a meeting word, in either order of languages.
    # De-identified text uses Conference-Y.
    (re.compile(r"(?:19|20)\d{2}[^\n\d]{0,20}(?:年會|研討會|學術大會|學會|高峰會)"),
     "year + meeting name"),
    (re.compile(r"(?:19|20)\d{2}[^\n\d]{0,40}\b(?:annual (?:meeting|congress|conference)|symposium|congress)\b",
                re.I), "year + meeting name"),
    (re.compile(r"\bC[1-9]\d{2}\b"), "internal ticket number"),
    (re.compile(r"\br\d{4}-\d{2}\b"), "internal run number"),
    (re.compile(r"not reviewed for publication|\bowner(?:'s)? deci(?:des?|sion)|"
                r"pending (?:the )?(?:owner|maintainer)|待(?:決|拍板|裁示)", re.I),
     "undecided / internal note"),
]
