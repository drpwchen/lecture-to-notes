"""scripts/_update_check.py: the update notice is decided and printed by code.

Every network case runs against a fake GitHub on 127.0.0.1 (LTN_UPDATE_URL /
LTN_UPDATE_RAW_URL), and the end-to-end cases run the real entry script
`route_inputs.py` as a subprocess -- no AI agent is involved anywhere.
"""
import http.server
import json
import os
import subprocess
import sys
import threading
import time

import pytest

import _update_check as uc
from conftest import REPO, SCRIPTS

ROUTE = os.path.join(SCRIPTS, "route_inputs.py")


class _Fake(http.server.BaseHTTPRequestHandler):
    routes: dict = {}
    hits: list = []

    def do_GET(self):  # noqa: N802
        _Fake.hits.append((self.path, self.headers.get("User-Agent")))
        status, body = _Fake.routes.get(self.path, (404, "{}"))
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def fake():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    _Fake.routes, _Fake.hits = {}, []
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def material(tmp_path):
    d = tmp_path / "talk"
    d.mkdir()
    (d / "lecture.mp4").write_bytes(b"\0" * 16)
    return d


def _env(tmp_path, url, raw=None, check="1"):
    env = dict(os.environ)
    env.update(LTN_UPDATE_CHECK=check, LTN_UPDATE_URL=url,
               LTN_UPDATE_RAW_URL=raw or url + "/raw",
               LTN_UPDATE_CACHE=str(tmp_path / "cache" / "update_check.json"),
               PYTHONIOENCODING="utf-8")
    return env


def _route(material, env, *extra):
    return subprocess.run([sys.executable, ROUTE, str(material), *extra],
                          capture_output=True, env=env, timeout=60)


def _bump(v, by=1):
    parts = [int(x) for x in v.split(".")]
    parts[-1] += by
    return ".".join(map(str, parts))


CURRENT = uc.installed_version()


def test_installed_version_is_pyproject():
    assert uc.parse_version(CURRENT) is not None


def test_newer_release_prints_one_line(fake, material, tmp_path):
    newer = _bump(CURRENT)
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{newer}"}))
    r = _route(material, _env(tmp_path, fake + "/latest"))
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0
    last = out.rstrip("\n").splitlines()[-1]
    assert last == (f"lecture-to-notes 有新版 {newer}（你現在是 {CURRENT}），對 AI 說『幫我更新 lecture-to-notes』"
                    f" · New version {newer} (you have {CURRENT}): ask your AI agent to update lecture-to-notes")
    assert out.count("有新版") == 1
    assert _Fake.hits == [("/latest", "lecture-to-notes-update-check")]


def test_same_or_older_release_prints_nothing(fake, material, tmp_path):
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{CURRENT}"}))
    r = _route(material, _env(tmp_path, fake + "/latest"))
    assert "有新版" not in r.stdout.decode("utf-8") and r.returncode == 0
    assert len(_Fake.hits) == 1


def test_checks_at_most_once_a_day(fake, material, tmp_path):
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{_bump(CURRENT)}"}))
    env = _env(tmp_path, fake + "/latest")
    a = _route(material, env)
    b = _route(material, env)
    assert len(_Fake.hits) == 1                      # second run: cache, no request
    assert "有新版" in a.stdout.decode() and "有新版" in b.stdout.decode()


def test_rate_limited_falls_back_to_pyproject_on_main(fake, material, tmp_path):
    newer = _bump(CURRENT, 2)
    _Fake.routes["/latest"] = (403, '{"message":"API rate limit exceeded"}')
    _Fake.routes["/raw"] = (200, f'[project]\nname = "x"\nversion = "{newer}"\n')
    r = _route(material, _env(tmp_path, fake + "/latest", fake + "/raw"))
    assert f"有新版 {newer}" in r.stdout.decode("utf-8")


def test_no_network_is_silent_and_fast(material, tmp_path):
    env = _env(tmp_path, "http://nonexistent.invalid/latest",
               "http://nonexistent.invalid/raw")
    off = _env(tmp_path, "http://nonexistent.invalid/latest", check="0")
    t0 = time.monotonic()
    r = _route(material, env)
    dt = time.monotonic() - t0
    base = _route(material, off)
    assert r.returncode == 0
    assert r.stdout == base.stdout and r.stderr == base.stderr
    assert dt < 2 * uc.TIMEOUT_S + 5
    cache = json.loads((tmp_path / "cache" / "update_check.json").read_text())
    assert cache["latest"] is None and cache["checked_at"] > 0   # failure recorded too


def test_hanging_server_is_cut_at_timeout(monkeypatch, tmp_path):
    """A fetch that never answers (dead route, stuck DNS) costs at most TIMEOUT_S."""
    monkeypatch.setattr(uc, "_fetch", lambda: time.sleep(30))
    monkeypatch.setattr(uc, "TIMEOUT_S", 0.5)
    monkeypatch.setattr(uc, "_thread", None)
    monkeypatch.setattr(uc, "_box", [])
    monkeypatch.setenv("LTN_UPDATE_CHECK", "1")
    monkeypatch.setenv("LTN_UPDATE_CACHE", str(tmp_path / "c.json"))
    monkeypatch.setattr(sys, "argv", ["route_inputs.py", "x"])
    t0 = time.monotonic()
    uc.run()                                         # prints nothing, returns
    assert time.monotonic() - t0 < 2
    # the abandoned attempt is on record, so the next run does not wait again
    assert json.loads((tmp_path / "c.json").read_text())["checked_at"] > 0


def test_disabled_is_byte_identical_and_touches_nothing(fake, material, tmp_path):
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{_bump(CURRENT)}"}))
    env = _env(tmp_path, fake + "/latest", check="0")
    r = _route(material, env)
    assert "有新版" not in r.stdout.decode("utf-8")
    assert _Fake.hits == []
    assert not (tmp_path / "cache").exists()


def test_json_mode_never_prints(fake, material, tmp_path):
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{_bump(CURRENT)}"}))
    r = _route(material, _env(tmp_path, fake + "/latest"), "--json")
    json.loads(r.stdout.decode("utf-8"))             # still pure JSON
    assert _Fake.hits == []


def test_ascii_console_gets_english_half(fake, material, tmp_path):
    newer = _bump(CURRENT)
    _Fake.routes["/latest"] = (200, json.dumps({"tag_name": f"v{newer}"}))
    env = _env(tmp_path, fake + "/latest")
    env["PYTHONIOENCODING"] = "ascii"
    r = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, sys.argv[1]); import _update_check as u; u.run()",
                        SCRIPTS], capture_output=True, env=env, timeout=30)
    assert r.returncode == 0
    assert r.stdout.decode("ascii").strip() == \
        f"New version {newer} (you have {CURRENT}): ask your AI agent to update lecture-to-notes"


@pytest.mark.parametrize("cur,lat,want", [
    ("0.11.1", "0.12.0", True), ("0.11.1", "0.11.1", False), ("0.12.0", "0.11.1", False),
    ("0.11.1", "0.11.10", True), ("0.11.1", None, False), ("0.11.1", "garbage", False),
])
def test_notice_compares_numerically(cur, lat, want):
    assert (uc.notice(cur, lat) is not None) is want


def test_sync_transforms_reproduce_the_hooks():
    """The entry-script hooks come from tools/sync_from_skill.py, not hand edits."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import sync_from_skill as s
    for rel, fn in (("scripts/route_inputs.py", s.add_route_hook),    # its public edits: test_sync_leak_scan
                    ("scripts/transcribe_video.py", s.t_update_transcribe)):
        with open(os.path.join(REPO, rel), encoding="utf-8", newline="") as f:
            shipped = f.read()
        upstream = "".join(l for l in shipped.splitlines(True)
                           if "_update_check" not in l)
        assert fn(upstream) == shipped
