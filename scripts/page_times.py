"""When was each page of a PDF handout on screen? Estimated from the words spoken.

A deck and a recording share no clock. Spreading the pages evenly over the recording put
most of them minutes away from the talk about them. This finds the split of the
transcript into consecutive stretches, one per page and in page order, whose words
match the pages best. It is an estimate: pages the speaker skipped or
never named get a short stretch between their neighbours, and a speaker who jumps back
and forth breaks the page order it relies on.

Pure Python, no model, no network. Used by ground_slides.py.
"""
from __future__ import annotations

import math
import re
from collections import Counter

_LATIN = re.compile(r"[a-z][a-z0-9]{2,}")
_CJK = re.compile(r"[\u4e00-\u9fff]+")
_STOP = set("the and for are with that this from have has was were not you your can will our they "
            "their there which what when how why who than then them these those into also but all "
            "any may more most some such only very one two per use used using our out its it's "
            "about over because been being does each other where while".split())
# Weight of staying near the even spread, against ~1.0 for a matching rare word. It only
# decides stretches in which nothing on any page is mentioned.
PRIOR = 0.25
MIN_HIT_SHARE = 0.10    # fewer matching segments than this: the words say nothing


def tokens(text: str) -> set[str]:
    """Words worth matching: Latin words cut to a stem-like prefix, Chinese as bigrams."""
    low = (text or "").lower()
    out = {w[:7] for w in _LATIN.findall(low) if w not in _STOP}
    for run in _CJK.findall(low):
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def estimate(pages: list[str], segments: list[dict], duration: float):
    """[(start, end), ...] seconds, one per page in order, or None when the words do not
    decide it (no shared vocabulary, or fewer segments than pages)."""
    n, m = len(pages), len(segments)
    if n < 2 or m < n:
        return None
    page_tok = [tokens(p) for p in pages]
    df = Counter(t for toks in page_tok for t in toks)
    idf = {t: math.log((n + 1) / c) for t, c in df.items()}
    norm = max(idf.values(), default=0) or 1.0
    score, hits = [], 0
    for s in segments:
        toks = tokens(s.get("text", ""))
        row = [sum(idf[t] for t in toks & pt) / norm for pt in page_tok]
        hits += max(row) > min(row)
        mid = (s["start"] + s["end"]) / 2 / max(duration, 1e-6) * n - 0.5
        score.append([r - PRIOR * abs(k - mid) / n for k, r in enumerate(row)])
    if hits < max(2, MIN_HIT_SHARE * m):
        return None
    # best[k]: best total with the current segment on page k; every page gets >= 1 segment
    neg = float("-inf")
    best = [score[0][0]] + [neg] * (n - 1)
    came = []
    for row in score[1:]:
        new, step = [neg] * n, [False] * n
        for k in range(n):
            stay, enter = best[k], best[k - 1] if k else neg
            step[k] = enter > stay
            top = max(stay, enter)
            if top > neg:
                new[k] = top + row[k]
        best = new
        came.append(step)
    k, first = n - 1, [0] * n
    for j in range(m - 1, 0, -1):
        if came[j - 1][k]:
            first[k] = j
            k -= 1
    starts = [0.0] + [float(segments[first[i]]["start"]) for i in range(1, n)]
    return [(a, b) for a, b in zip(starts, starts[1:] + [float(duration)])]
