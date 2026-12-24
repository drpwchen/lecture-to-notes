"""Nothing is uploaded because a key or an address happens to be set on the computer.

The recording goes to Groq only with `--asr groq` or after a yes at the keyboard; slide images
go to an ollama elsewhere only with `--allow-remote-ollama`. No network, no real key, no model.
"""
import io
import json
import os
import subprocess
import sys
import tempfile

import pytest

from conftest import SCRIPTS

import route_inputs as ri

KEY = "gsk_" + "x" * 20


@pytest.fixture(autouse=True)
def _computer(monkeypatch):
    monkeypatch.setenv("LECTURE_LOCAL_ONLY", "0")
    monkeypatch.setenv("LTN_LANG", "en")
    monkeypatch.setenv("LTN_UPDATE_CHECK", "0")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "-1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.fixture
def course(tmp_path):
    d = tmp_path / "my course"
    d.mkdir()
    (d / "talk.wav").write_bytes(b"RIFF0000WAVE")
    return str(d)


def _route(course, *flags):
    """The script as an agent runs it. stdin is a pipe that stays open and silent: a script that
    waits for an answer there would hang, and the timeout fails the test."""
    with tempfile.TemporaryFile("w+", encoding="utf-8") as out:       # a pipe nobody empties fills up
        p = subprocess.Popen([sys.executable, os.path.join(SCRIPTS, "route_inputs.py"), course, "--no-gpu", *flags],
                             stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT)
        try:
            rc = p.wait(timeout=30)
        finally:
            p.kill()
            p.stdin.close()
            p.wait()
        out.seek(0)
        text = out.read()
    assert rc == 0, text
    return text


def _transcribe(plan):
    return next(s for s in plan["steps"] if s["what"].startswith("transcribe "))


class _Tty(io.StringIO):
    def isatty(self):
        return True


def _at_keyboard(monkeypatch, course, typed, *flags):
    """-> everything a person sees at a terminal after typing `typed`"""
    screen = _Tty()
    monkeypatch.setattr(sys, "stdin", _Tty(typed))
    monkeypatch.setattr(sys, "stdout", screen)
    monkeypatch.setattr(sys, "argv", ["route_inputs.py", course, "--no-gpu", *flags])
    monkeypatch.setattr(ri, "media_duration", lambda p: 3600.0)
    ri.main()
    return screen.getvalue()


# ---- the plan ----------------------------------------------------------------------------
def test_a_key_alone_uploads_nothing_and_does_not_wait(course, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    plan = json.loads(_route(course, "--json"))
    assert not [s["what"] for s in plan["steps"] if s["network"] == "internet"]
    assert _transcribe(plan)["argv"][-4:] == ["--device", "cpu", "--model", "small"]
    assert len([w for w in plan["warnings"] if "--asr groq" in w]) == 1
    text = _route(course)
    assert "--engine groq" not in text and text.count("--asr groq") == 1
    assert "must ask the user first" in text


def test_the_flag_uploads(course, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    step = _transcribe(json.loads(_route(course, "--json", "--asr", "groq")))
    assert step["argv"][-2:] == ["--engine", "groq"] and step["network"] == "internet"
    assert "give route_inputs.py --asr groq" in _route(course, "--asr", "groq")   # the text for Claude says it too


def test_without_a_key_nothing_new_is_said(course):
    plan = json.loads(_route(course, "--json"))
    assert _transcribe(plan)["network"] == "none"
    assert "groq" not in json.dumps(plan).lower()


@pytest.mark.parametrize("typed,uploads", [("y\n", True), ("YES\n", True), ("\n", False), ("n\n", False),
                                           ("sure\n", False), ("", False)])
def test_a_person_is_told_where_and_how_much_then_asked(course, monkeypatch, typed, uploads):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    out = _at_keyboard(monkeypatch, course, typed)
    question = out.split("[y/N]")[0]
    assert "api.groq.com" in question and "60 min, about 28.8 MB" in question
    assert ("--engine groq" in out) is uploads


@pytest.mark.parametrize("key,flags,env", [
    (None, (), {}), (KEY, ("--asr", "cpu"), {}), (KEY, ("--asr", "groq"), {}), (KEY, ("--json",), {}),
    (KEY, (), {"LECTURE_LOCAL_ONLY": "1"})])
def test_no_question_when_there_is_nothing_to_decide(course, monkeypatch, key, flags, env):
    for k, v in {**env, **({"GROQ_API_KEY": key} if key else {})}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("asked"))
    _at_keyboard(monkeypatch, course, "y\n", *flags)


def test_build_plan_defaults_to_this_computer(course):
    plan = ri.build_plan(ri.classify(course), course, os.path.join(course, "_lecture"), no_gpu=True)
    assert _transcribe(plan)["network"] == "none"


# ---- the printed command, run ------------------------------------------------------------
@pytest.mark.parametrize("flags,sent", [((), 0), (("--asr", "groq"), 1)])
def test_the_printed_command_uploads_only_after_the_flag(course, monkeypatch, tmp_path, flags, sent):
    pytest.importorskip("requests")
    import groq_asr
    import transcribe_video as tv
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    argv = _transcribe(json.loads(_route(course, "--json", *flags)))["argv"]

    class LocalPath(Exception):
        pass

    def local(*a, **k):
        raise LocalPath

    calls = []
    monkeypatch.setattr(groq_asr, "transcribe_groq",
                        lambda *a, **k: calls.append(a) or [{"start": 0.0, "end": 9.0, "text": "knee flexion"}])
    monkeypatch.setattr(tv, "require_binaries", lambda *n: None)
    monkeypatch.setattr(tv, "probe_duration_seconds", lambda p: 9.0)
    monkeypatch.setattr(tv, "extract_audio", local)
    monkeypatch.setattr(sys, "argv", ["transcribe_video.py", "--decode-only"]
                        + [a.replace("<LANG>", "en") for a in argv[2:]])
    try:
        tv.main()
        went_local = False
    except LocalPath:
        went_local = True
    assert (len(calls), went_local) == (sent, not sent)


# ---- slide images ------------------------------------------------------------------------
@pytest.mark.parametrize("url,model", [("http://192.0.2.7:11434/api/generate", "minicpm-v:8b"),
                                       (None, "qwen3-vl:235b-cloud")])
def test_slide_images_leave_only_with_the_flag(monkeypatch, tmp_path, capsys, url, model):
    pytest.importorskip("requests")
    import vlm_signals as vs
    if url:
        monkeypatch.setattr(vs, "OLLAMA_URL", url)

    class Reached(Exception):
        pass

    def reached(*a, **k):
        raise Reached

    monkeypatch.setattr("_common.gpu_lease_ctx", reached)      # the first thing after the check
    monkeypatch.setattr(sys, "argv", ["vlm_signals.py", str(tmp_path), "--model", model])
    with pytest.raises(SystemExit) as e:
        vs.main()
    err = capsys.readouterr().err
    assert e.value.code == 2 and "Nothing was sent" in err and "--allow-remote-ollama" in err
    monkeypatch.setattr(sys, "argv", sys.argv + ["--allow-remote-ollama"])
    with pytest.raises(Reached):
        vs.main()


# ---- what the READMEs tell people to paste -------------------------------------------------
@pytest.mark.parametrize("name,stay,go", [
    ("README.md", "Transcribe on this computer; do not upload the recording.", "give route_inputs.py --asr groq"),
    ("README.zh-TW.md", "錄音留在這台電腦轉錄，不要上傳。", "route_inputs.py 加 --asr groq")])
def test_readme_text_to_paste_keeps_the_recording_here(name, stay, go):
    with open(os.path.join(os.path.dirname(SCRIPTS), name), encoding="utf-8") as fh:
        text = fh.read()
    own = next(b for b in text.split("```text\n")[1:] if "SKILL.md" in b and ("病人資料：" in b or "Patient information:" in b))
    assert stay in own.split("```")[0]
    assert go in text
