# -*- coding: utf-8 -*-
"""Where a recording lives online, and who made it (source.json).

A page you put on the web should not carry somebody else's video file. When the
recording is already online — a YouTube video, or an https:// .mp4 on the site that
owns it — `export_web.py --publish` plays it from there: every timestamp, screenshot
and caption still jumps the player to that second.

`<lecture_dir>/source.json` describes that source (all strings; only `url` is required):

  {"url":         "https://www.youtube.com/watch?v=XXXXXXXXXXX",   // or https://host/x.mp4
   "page_url":    "https://journal.example/article",  // human page, when url is a bare file
   "title":       "Title as the author wrote it",
   "author":      "Name(s) / channel",
   "license":     "CC BY 4.0",
   "license_url": "https://creativecommons.org/licenses/by/4.0/",
   "changes":     "one line: what you made from it",
   "notice":      "one line for the reader, shown at the top of the page"}

The credit fields are printed on the page: Creative Commons licences ask for title,
author, licence link and a note that changes were made.

Standard library only.
"""
from __future__ import annotations

import json
import os
import re
from urllib.parse import parse_qs, urlsplit

YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com",
            "www.youtube-nocookie.com"}
HOST = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::\d{2,5})?$")
MEDIA_PATH = re.compile(r"\.(mp4|m4v|webm|ogv|mp3|m4a|ogg|wav)$", re.I)
CREDIT_KEYS = ("title", "author", "license", "license_url", "page_url", "changes", "notice")


class SourceError(ValueError):
    """source.json is not usable; the message says why."""


def parse_online(url) -> dict:
    """-> {"kind": "youtube", "id": …} or {"kind": "file", "url": …, "host": …}."""
    if not isinstance(url, str) or not url.strip():
        raise SourceError("source url is empty")
    url = url.strip()
    if re.search(r"[\x00-\x20\x7f\"'<>\\;,]", url):
        raise SourceError(f"source url has characters a URL cannot contain: {url!r}")
    u = urlsplit(url)
    host = u.netloc.lower()
    if u.scheme != "https" or not HOST.match(host):
        raise SourceError(f"source url must be a plain https:// address: {url!r}")
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/")
    elif host in YT_HOSTS:
        parts = [p for p in u.path.split("/") if p]
        if parts[:1] == ["watch"]:
            vid = (parse_qs(u.query).get("v") or [""])[0]
        elif len(parts) == 2 and parts[0] in ("embed", "shorts", "live"):
            vid = parts[1]
    if vid is not None or host in YT_HOSTS:
        if not vid or not YT_ID.match(vid):
            raise SourceError(f"no YouTube video id in {url!r}")
        return {"kind": "youtube", "id": vid}
    if not MEDIA_PATH.search(u.path):
        raise SourceError(f"not a YouTube link and not a media file (.mp4, .webm, .mp3 …): {url!r}")
    return {"kind": "file", "url": url, "host": host}


def load_source(lecture_dir) -> dict | None:
    """Read <lecture_dir>/source.json -> {"online": …, "credit": {…}}; None if absent."""
    path = os.path.join(lecture_dir, "source.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except ValueError as e:
        raise SourceError(f"{path}: not valid JSON ({e})") from e
    if not isinstance(d, dict):
        raise SourceError(f"{path}: must be a JSON object")
    credit = {k: str(d[k]).strip() for k in CREDIT_KEYS if d.get(k)}
    for k in ("license_url", "page_url"):
        if k in credit and not credit[k].startswith("https://"):
            raise SourceError(f"{path}: {k} must start with https://")
    credit.setdefault("page_url", str(d.get("url") or ""))
    return {"online": parse_online(d.get("url")), "credit": credit}


def csp_sources(onlines) -> dict:
    """The extra CSP sources these recordings need: {"frame": [...], "media": [...]}."""
    frame, media = set(), set()
    for o in onlines:
        if o["kind"] == "youtube":
            frame.add("https://www.youtube-nocookie.com")
        else:
            media.add("https://" + o["host"])
    return {"frame": sorted(frame), "media": sorted(media)}
