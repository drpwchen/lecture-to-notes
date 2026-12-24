#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bilingual captions for the viewer: the speaker's words plus a translation.

    python captions.py prepare <lecture_dir> [--max-sec 9] [--max-chars 150]
    #   … an LLM (or a person) writes <lecture_dir>/cues_zh.json …
    python captions.py merge   <lecture_dir>

`prepare` cuts transcript.json into sentence-sized cues -> cues.json
    [{"id": 1, "start": 12.3, "end": 17.9, "text": "…"}, …]
  With `transcribe_video.py --word-timestamps` the cuts fall on real word times.

The translation is Stage F's: cues_zh.json maps every id to one line,
    {"1": "…", "2": "…"}
  Optional cue_fixes.json lists reviewed corrections of mis-heard words, one by one:
    [{"id": 7, "from": "super spinners", "to": "supraspinatus", "why": "slide at 02:10"}]
  or removes a cue nobody said (a recogniser fills silence and music with stock phrases):
    [{"id": 80, "drop": true, "why": "no voice after 07:24"}]

`merge` checks both and writes captions.json, which build_single_talk_web.py (transcript
panel) and export_web.py (caption line under the player) pick up:
    [{"id", "start", "end", "text", "tr"}, …]
  It exits 2 — writing nothing — when an id is missing or unknown, a line is empty, or a
  fix names words that are not in that cue. transcript.json is never changed: a fix lives
  in its own file, with its reason, and `prepare` run again gives the raw words back.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import atomic_write_json, contained_path, die_on_unsafe_path  # noqa: E402

SENT_END = re.compile(r"[.?!。？！…][\"'”’)\]]*$")
CLAUSE_END = re.compile(r"[,;:，、；：][\"'”’)\]]*$")


def _words(seg):
    """[(start, end, text)] for one transcript entry; the whole entry when it has no words."""
    out = []
    for w in seg.get("words") or []:
        t = w.get("word", w.get("text", ""))
        if t and w.get("start") is not None and w.get("end") is not None:
            out.append((float(w["start"]), float(w["end"]), t))
    return out or [(float(seg["start"]), float(seg["end"]), " " + str(seg.get("text", "")).strip())]


def _split(toks, max_sec, max_chars):
    """Halve a run-on sentence at the comma nearest its middle, else at its longest pause."""
    span = toks[-1][1] - toks[0][0]
    if len(toks) < 4 or (span <= max_sec and sum(len(t) for _, _, t in toks) <= max_chars):
        return [toks]
    mid = toks[0][0] + span / 2
    inner = [i for i in range(1, len(toks))
             if min(toks[i - 1][1] - toks[0][0], toks[-1][1] - toks[i][0]) >= span * 0.25]
    commas = [i for i in inner if CLAUSE_END.search(toks[i - 1][2].strip())]
    if commas:
        cut = min(commas, key=lambda i: abs(toks[i][0] - mid))
    elif inner:
        cut = max(inner, key=lambda i: (toks[i][0] - toks[i - 1][1], -abs(toks[i][0] - mid)))
    else:
        return [toks]
    return _split(toks[:cut], max_sec, max_chars) + _split(toks[cut:], max_sec, max_chars)


def build_cues(transcript, max_sec=9.0, max_chars=150, min_sec=1.6, gap=1.2):
    """Sentence-sized cues: cut at sentence ends and at pauses longer than `gap`, split what
    is still too long, then join a fragment shorter than `min_sec` to its neighbour."""
    toks = []
    for seg in transcript:
        ws = _words(seg) if str(seg.get("text", "")).strip() else []
        # with word timestamps, Whisper often repeats the last word of one segment as the
        # first of the next ("… labeling images | images for clarity"): keep one of the two
        if ws and toks and seg.get("words") and ws[0][2].strip().lower() == toks[-1][2].strip().lower() \
                and ws[0][0] - toks[-1][1] <= 0.6:
            ws = ws[1:]
        toks += ws
    groups, cur = [], []
    for tok in toks:
        if cur and tok[0] - cur[-1][1] > gap:
            groups.append(cur)
            cur = []
        cur.append(tok)
        if SENT_END.search(tok[2].strip()):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    groups = [g for s in groups for g in _split(s, max_sec, max_chars)]
    joined = []
    for g in groups:
        if joined and g[0][0] - joined[-1][-1][1] <= gap and g[-1][1] - joined[-1][0][0] <= max_sec \
                and min(g[-1][1] - g[0][0], joined[-1][-1][1] - joined[-1][0][0]) < min_sec:
            joined[-1] = joined[-1] + g
        else:
            joined.append(g)
    out = []
    for g in joined:
        text = re.sub(r"\s+", " ", "".join(t for _, _, t in g)).strip()
        if text:
            out.append({"id": len(out) + 1, "start": round(g[0][0], 2), "end": round(g[-1][1], 2), "text": text})
    return out


def merge_cues(cues, tr, fixes=()):
    """-> (captions, problems). Nothing should be written when problems is non-empty."""
    problems, by_id = [], {c["id"]: dict(c) for c in cues}
    tr = {str(k): v for k, v in tr.items()}
    drops = [f for f in fixes if f.get("drop")]       # words the recogniser made up over silence or music
    fixes = [f for f in fixes if not f.get("drop")]
    for f in drops:
        if f.get("id") not in by_id:
            problems.append(f"drop {f.get('id')}: no such cue")
        elif not str(f.get("why", "")).strip():
            problems.append(f"drop {f['id']}: no reason given (why)")
        else:
            del by_id[f["id"]]
            tr.pop(str(f["id"]), None)
    for k in tr:
        if not k.isdigit() or int(k) not in by_id:
            problems.append(f"translation for unknown cue {k!r}")
    for i, c in by_id.items():
        line = tr.get(str(i))
        if not isinstance(line, str) or not line.strip():
            problems.append(f"cue {i} ({c['start']:.0f}s) has no translation")
        else:
            c["tr"] = re.sub(r"\s+", " ", line).strip()
    for f in fixes:
        c = by_id.get(f.get("id"))
        if c is None or not f.get("from") or f["from"] not in c["text"]:
            problems.append(f"fix {f.get('id')}: {f.get('from')!r} is not in that cue")
        elif not str(f.get("why", "")).strip():
            problems.append(f"fix {f['id']}: no reason given (why)")
        else:
            c["text"] = c["text"].replace(f["from"], str(f.get("to", "")))
    return [by_id[c["id"]] for c in cues if c["id"] in by_id], problems


def _load(path, default=None):
    if default is not None and not os.path.isfile(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise SystemExit(f"ERROR: {path} not found") from None
    except ValueError as e:
        raise SystemExit(f"ERROR: {path} is not valid JSON ({e})") from None


@die_on_unsafe_path
def main(argv=None):
    ap = argparse.ArgumentParser(description="Bilingual captions: prepare cues, merge a translation.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="transcript.json -> cues.json")
    p.add_argument("lecture_dir")
    p.add_argument("--max-sec", type=float, default=9.0)
    p.add_argument("--max-chars", type=int, default=150)
    m = sub.add_parser("merge", help="cues.json + cues_zh.json [+ cue_fixes.json] -> captions.json")
    m.add_argument("lecture_dir")
    A = ap.parse_args(argv)
    at = lambda n: contained_path(os.path.abspath(A.lecture_dir), n)  # noqa: E731
    if A.cmd == "prepare":
        cues = build_cues(_load(at("transcript.json")), A.max_sec, A.max_chars)
        atomic_write_json(at("cues.json"), cues, indent=0)
        print(f"{len(cues)} cues -> cues.json; next: write cues_zh.json "
              '{"<id>": "<translation>"} for every id, then: captions.py merge')
        return 0
    fixes = _load(at("cue_fixes.json"), [])
    caps, problems = merge_cues(_load(at("cues.json")), _load(at("cues_zh.json")), fixes)
    if problems:
        print(f"ERROR: {len(problems)} problem(s), captions.json not written:", file=sys.stderr)
        for x in problems[:40]:
            print("  " + x, file=sys.stderr)
        return 2
    atomic_write_json(at("captions.json"), caps, indent=0)
    print(f"{len(caps)} captions -> captions.json ({len(fixes)} reviewed fix(es) applied)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
