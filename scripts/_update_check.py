"""Tell the user, at the end of a run, that a newer lecture-to-notes release exists.

People install this tool with `git clone` and never look at GitHub again, so they
do not learn that a fix shipped. The entry scripts (`route_inputs.py`,
`transcribe_video.py`) call into this module; whether to print, and what, is
decided here in code -- no AI agent is asked to look anything up. The line is:

    lecture-to-notes 有新版 0.13.0（你現在是 0.12.0），對 AI 說『幫我更新 lecture-to-notes』 · New version 0.13.0 (you have 0.12.0): ask your AI agent to update lecture-to-notes

How it decides:
- Installed version: the `version = "..."` line of this checkout's `pyproject.toml`.
  No version -> nothing.
- Latest version: GitHub's public, unauthenticated API (`releases/latest`), at most
  once per CHECK_INTERVAL_S (24 h). The time of the last attempt and the last answer
  are cached in `~/.cache/lecture-to-notes/update_check.json` (outside the clone);
  between checks the cached answer is used with no network at all.
- One GET with a 3 s socket timeout, run in a daemon thread that starts when the
  script starts; at the end the script waits for it at most TIMEOUT_S = 3 s more
  and then abandons it, so a hanging DNS lookup cannot stall the run either;
  header `User-Agent: lecture-to-notes-update-check`. Nothing about the user, the
  machine, the recordings or the run is sent. No GitHub account is needed.
- Rate limit (HTTP 403/429 from the API, e.g. a classroom behind one NAT address):
  one more GET of `pyproject.toml` on `main` (RAW_URL, same cap), whose version line
  equals the latest release because the version is bumped only in release commits.
- No network, a timeout, no release, a malformed answer or an unwritable cache ->
  silently nothing. The attempt's time is recorded before the request, so an offline
  machine (or one whose request hangs) pays the 3 s at most once a day, not every run.
- The line is printed only when the latest release is strictly newer than the
  installed version; never in a `--json` run (stdout is then a machine format)
  nor in transcribe_video's `--decode-only` child processes.

`LTN_UPDATE_CHECK=0` turns all of it off: nothing is read, written or requested,
and the output is byte-identical to a build without this module.
Test hooks: `LTN_UPDATE_URL` (API URL), `LTN_UPDATE_RAW_URL` (fallback URL),
`LTN_UPDATE_CACHE` (cache file path).

Repo-only file: it is not part of the upstream skill tree; the two entry-script
hooks are added by `tools/sync_from_skill.py` (see SYNC-LEDGER.md).
"""
from __future__ import annotations

import atexit
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

TOOL = "lecture-to-notes"
API_URL = "https://api.github.com/repos/drpwchen/lecture-to-notes/releases/latest"
RAW_URL = "https://raw.githubusercontent.com/drpwchen/lecture-to-notes/main/pyproject.toml"
ENV_PREFIX = "LTN"
CHECK_INTERVAL_S = 24 * 3600
TIMEOUT_S = 3.0
USER_AGENT = f"{TOOL}-update-check"
MESSAGE = ("lecture-to-notes 有新版 {latest}（你現在是 {current}），對 AI 說『幫我更新 lecture-to-notes』"
           " · New version {latest} (you have {current}): ask your AI agent to update lecture-to-notes")
VERSION_FILE = Path(__file__).resolve().parent.parent / "pyproject.toml"
_VERSION_RE = r'(?m)^version\s*=\s*"([^"]+)"'
# No line when stdout is a machine format (--json) or in transcribe_video's own
# child processes (--decode-only): the parent prints it once.
SKIP_ARGS = ("--json", "--decode-only")

_registered = False
_thread: threading.Thread | None = None
_box: list = []


def _env(name: str) -> str | None:
    return os.environ.get(f"{ENV_PREFIX}_{name}")


def enabled() -> bool:
    return _env("UPDATE_CHECK") != "0" and not any(a in sys.argv[1:] for a in SKIP_ARGS)


def cache_path() -> Path:
    p = _env("UPDATE_CACHE")
    return Path(p) if p else Path.home() / ".cache" / TOOL / "update_check.json"


def parse_version(s) -> tuple | None:
    """'v0.9.1' / '0.9.1' -> (0, 9, 1); anything without a leading number -> None."""
    if not isinstance(s, str):
        return None
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", s)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def installed_version() -> str | None:
    try:
        m = re.search(_VERSION_RE, VERSION_FILE.read_text(encoding="utf-8"))
        return m.group(1) if m else None
    except Exception:
        return None


def _get(url: str, accept: str | None = None) -> str | None:
    """Body of one GET (at most 64 KiB) or None when the status is not 200. Raises on errors."""
    import urllib.request
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        if r.status != 200:
            return None
        return r.read(65536).decode("utf-8")


def _fetch() -> str | None:
    """Latest version string, or None. May raise; may block (caller caps the time)."""
    import urllib.error
    try:
        body = _get(_env("UPDATE_URL") or API_URL, "application/vnd.github+json")
        tag = json.loads(body).get("tag_name") if body else None
        return tag.lstrip("v") if parse_version(tag) else None
    except urllib.error.HTTPError as e:
        if e.code not in (403, 429):
            return None
    body = _get(_env("UPDATE_RAW_URL") or RAW_URL)
    m = re.search(_VERSION_RE, body or "")
    return m.group(1) if m and parse_version(m.group(1)) else None


def fetch_latest() -> str | None:
    """_fetch(), None on any failure. Blocking; callers run it in the lookup thread."""
    try:
        return _fetch()
    except Exception:
        return None


def latest_version(now: float | None = None) -> str | None:
    """Cached answer if checked within CHECK_INTERVAL_S, else one fetch (recorded either way)."""
    now = time.time() if now is None else now
    path = cache_path()
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(cached, dict):
            cached = {}
    except Exception:
        cached = {}
    checked = cached.get("checked_at")
    if isinstance(checked, (int, float)) and 0 <= now - checked < CHECK_INTERVAL_S:
        return cached.get("latest")
    def save(latest):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"checked_at": now, "latest": latest}), encoding="utf-8")
        except Exception:
            pass
    # Record the attempt BEFORE fetching: a request that hangs is abandoned with
    # the thread, and must not be retried (and waited for) on every run.
    save(cached.get("latest"))
    latest = fetch_latest() or cached.get("latest")
    save(latest)
    return latest


def notice(current: str | None, latest: str | None) -> str | None:
    """The one line to print, or None."""
    cv, lv = parse_version(current), parse_version(latest)
    if cv is None or lv is None or lv <= cv:
        return None
    return MESSAGE.format(latest=latest, current=current)


def start() -> None:
    """Begin the lookup (cache read, at most one fetch) in a daemon thread, once.

    Started as early as possible so the request overlaps the tool's own work; a
    thread cannot be started from an atexit handler (Python 3.12+), so register()
    starts it up front and run() only collects it."""
    global _thread
    if _thread is not None:
        return
    def work():
        try:
            _box.append(latest_version())
        except Exception:
            pass
    _thread = threading.Thread(target=work, daemon=True)
    _thread.start()


def run() -> None:
    """Never raises; waits at most TIMEOUT_S for the lookup; prints at most one line."""
    try:
        if not enabled():
            return
        current = installed_version()
        if parse_version(current) is None:
            return
        start()
        _thread.join(TIMEOUT_S)
        line = notice(current, _box[0] if _box else None)
        if line:
            try:
                sys.stdout.flush()
                print(line, flush=True)
            except UnicodeEncodeError:  # a non-UTF-8 console: the English half only
                try:
                    print(line.split(" · ", 1)[-1], flush=True)
                except Exception:
                    pass
            except Exception:
                pass
    except Exception:
        pass


def register() -> None:
    """Start the lookup now and print at interpreter exit, once. No-op when disabled."""
    global _registered
    try:
        if _registered or not enabled():
            return
        _registered = True
        start()
        atexit.register(run)
    except Exception:
        pass
