"""--engine groq on a machine with no GPU: no key stops, a Groq result is never
thrown away, and a CPU-only box does not crash on missing NVIDIA packages.

Nothing here touches the network, a real key, the local secret store or a GPU:
``groq_asr.transcribe_groq`` is stubbed and ``_key_from_local_store`` is pinned to
"" for every test (an autouse fixture), so a test can never read a real secret.
"""
import json
import os
import subprocess
import sys

import pytest

import _common
import groq_asr
import transcribe_video as tv


@pytest.fixture(autouse=True)
def _no_real_secrets(monkeypatch):
    monkeypatch.setattr(groq_asr, "_key_from_local_store", lambda: "", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LECTURE_LOCAL_ONLY", raising=False)
    monkeypatch.delenv("LECTURE_ASR_DEVICE", raising=False)


@pytest.fixture
def media(tmp_path):
    p = tmp_path / "talk.wav"
    p.write_bytes(b"RIFF0000WAVE")  # never decoded: ffmpeg/ffprobe are stubbed
    return str(p)


def _argv(media, out, *extra):
    return [media, "--lang", "zh", "--engine", "groq", "--output-dir", str(out), *extra]


def _run_main(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["transcribe_video.py", *argv])
    return tv.main()


def _forbid_local(monkeypatch):
    """Any step of the local path = test failure."""
    def boom(*a, **k):
        raise AssertionError("local transcription path was entered")
    monkeypatch.setattr(tv, "setup_nvidia_path", boom)
    monkeypatch.setattr(tv, "extract_audio", boom)
    monkeypatch.setattr(tv, "gpu_lease_ctx", boom)
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # import -> ImportError


def _child_env(monkeypatch):
    monkeypatch.setattr(tv, "require_binaries", lambda *n: None)
    monkeypatch.setattr(tv, "probe_duration_seconds", lambda p: 60.0)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_not_a_real_key")


GOOD = [{"start": 0.0, "end": 10.0, "text": "今天我們談復健科的評估與治療計畫，先從病史開始。"},
        {"start": 10.0, "end": 20.0, "text": "接著是理學檢查，要注意關節活動度與肌力分級。"}]
LOOP = [{"start": 20.0 + i * 2, "end": 22.0 + i * 2, "text": "好的好的"} for i in range(4)]


# ---------------------------------------------------------------- no key stops

def test_missing_key_stops_before_anything_runs(monkeypatch, media, tmp_path, capsys):
    def no_spawn(*a, **k):
        raise AssertionError("a decode child was spawned")
    monkeypatch.setattr(subprocess, "run", no_spawn)
    _forbid_local(monkeypatch)
    rc = _run_main(monkeypatch, _argv(media, tmp_path / "out"))
    err = capsys.readouterr().err
    assert rc == 2
    assert "GROQ_API_KEY" in err and "console.groq.com/keys" in err
    assert "Nothing was uploaded" in err
    assert not (tmp_path / "out" / "transcript.json").exists()


def test_missing_key_in_child_is_not_a_fallback(monkeypatch, media, tmp_path, capsys):
    """Even if the child is reached without a key (direct --decode-only call),
    it stops instead of loading faster-whisper, regardless of --groq-fallback."""
    _child_env(monkeypatch)
    monkeypatch.delenv("GROQ_API_KEY")
    _forbid_local(monkeypatch)
    rc = _run_main(monkeypatch, _argv(media, tmp_path / "out", "--decode-only",
                                      "--groq-fallback", "local"))
    assert rc == 2
    assert "needs a Groq API key" in capsys.readouterr().err


def test_transcribe_groq_raises_keymissing(monkeypatch, tmp_path):
    with pytest.raises(groq_asr.GroqKeyMissing):
        groq_asr.transcribe_groq(str(tmp_path / "x.wav"))


# ------------------------------------------- collapse: keep + flag, never redo

def test_collapse_is_flagged_and_result_kept(monkeypatch, media, tmp_path, capsys):
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    result = GOOD + LOOP
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: list(result))
    out = tmp_path / "out"
    rc = _run_main(monkeypatch, _argv(media, out, "--decode-only"))
    assert rc == 0
    assert json.loads((out / "transcript.json").read_text(encoding="utf-8")) == result
    assert (out / "transcript.txt").read_text(encoding="utf-8").count("\n") == len(result)
    flags = json.loads((out / "transcript.collapses.json").read_text(encoding="utf-8"))
    assert flags["engine"] == "groq" and len(flags["ranges"]) == 1
    assert flags["ranges"][0]["start"] == 20.0 and "repeated text" in flags["ranges"][0]["reason"]
    handoff = json.loads((out / tv.HANDOFF_NAME).read_text(encoding="utf-8"))
    assert handoff["engine"] == "groq" and handoff["n_collapse_ranges"] == 1
    assert "KEPT" in capsys.readouterr().err


def test_clean_result_leaves_no_flag_file_and_clears_a_stale_one(monkeypatch, media, tmp_path):
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: list(GOOD))
    out = tmp_path / "out"
    out.mkdir()
    (out / "transcript.collapses.json").write_text("{}", encoding="utf-8")
    assert _run_main(monkeypatch, _argv(media, out, "--decode-only")) == 0
    assert not (out / "transcript.collapses.json").exists()


def test_detector_crash_does_not_lose_the_transcript(monkeypatch, media, tmp_path):
    import retranscribe_segment
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: list(GOOD))

    def bad(_):
        raise ValueError("detector bug")
    monkeypatch.setattr(retranscribe_segment, "detect_collapses", bad)
    out = tmp_path / "out"
    assert _run_main(monkeypatch, _argv(media, out, "--decode-only")) == 0
    assert json.loads((out / "transcript.json").read_text(encoding="utf-8")) == GOOD


def test_transcript_is_saved_before_the_check_runs(monkeypatch, media, tmp_path):
    import retranscribe_segment
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: list(GOOD))
    out = tmp_path / "out"
    seen = {}

    def spy(segs):
        seen["on_disk"] = (out / "transcript.json").is_file()
        return []
    monkeypatch.setattr(retranscribe_segment, "detect_collapses", spy)
    assert _run_main(monkeypatch, _argv(media, out, "--decode-only")) == 0
    assert seen["on_disk"] is True


def test_empty_groq_result_is_a_failure_not_a_fallback(monkeypatch, media, tmp_path, capsys):
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: [])
    out = tmp_path / "out"
    assert _run_main(monkeypatch, _argv(media, out, "--decode-only")) == 3
    assert not (out / "transcript.json").exists()


# ---------------------------------------------- other Groq failures: opt-in only

def _failing(*a, **k):
    raise RuntimeError("429 Too Many Requests")


def test_groq_failure_stops_by_default(monkeypatch, media, tmp_path, capsys):
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", _failing)
    out = tmp_path / "out"
    assert _run_main(monkeypatch, _argv(media, out, "--decode-only")) == 2
    err = capsys.readouterr().err
    assert "429" in err and "--groq-fallback local" in err
    assert not (out / "transcript.json").exists()


def test_groq_failure_falls_back_only_when_asked(monkeypatch, media, tmp_path):
    _child_env(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", _failing)

    class Reached(Exception):
        pass

    def extract(*a, **k):
        raise Reached
    monkeypatch.setattr(tv, "extract_audio", extract)
    with pytest.raises(Reached):  # got past the Groq block into the local path
        _run_main(monkeypatch, _argv(media, tmp_path / "out", "--decode-only",
                                     "--groq-fallback", "local"))


def test_default_local_model_alias_does_not_abort_a_groq_run(monkeypatch, media, tmp_path):
    """A student's config.yaml from config.example.yaml maps the default model
    alias to a directory that is not on their machine."""
    _child_env(monkeypatch)
    _forbid_local(monkeypatch)
    monkeypatch.setattr(groq_asr, "transcribe_groq", lambda *a, **k: list(GOOD))
    monkeypatch.setattr(tv, "load_config", lambda *a, **k: {
        "models": {"aliases": {"breeze25": "{whisper_model_dir}/breeze-asr-25-ct2"}}})
    assert _run_main(monkeypatch, _argv(media, tmp_path / "out", "--decode-only")) == 0


# ------------------------------------------------ parent: no local retry for groq

def test_parent_does_not_start_a_local_retry_after_groq(monkeypatch, media, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    audio = out / "audio.wav"
    audio.write_bytes(b"stale audio left by an earlier run")
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        (out / "transcript.json").write_text(json.dumps(GOOD + LOOP), encoding="utf-8")
        (out / tv.HANDOFF_NAME).write_text(json.dumps(
            {"n_segments": 6, "device_cpu": False, "duration_s": 60.0, "engine": "groq",
             "n_collapse_ranges": 1}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(subprocess, "run", fake_run)

    class A:  # the bits _run_parent reads
        model, lang, retry_timeout, keep_audio = "breeze25", "zh", None, False
    rc = tv._run_parent(A, str(out), str(audio), str(out / "transcript.json"),
                        str(out / tv.HANDOFF_NAME), media)
    assert rc == 0
    assert len(calls) == 1, "a second subprocess (local retranscribe) was started"


# ------------------------------------------------ CPU box without NVIDIA packages

def test_setup_nvidia_path_survives_missing_nvidia_package(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "nvidia", None)  # `import nvidia` -> ModuleNotFoundError
    monkeypatch.delitem(sys.modules, "nvidia.cublas", raising=False)
    monkeypatch.delitem(sys.modules, "nvidia.cudnn", raising=False)
    before = os.environ.get("PATH")
    _common.setup_nvidia_path()  # used to raise ModuleNotFoundError: nvidia
    assert os.environ.get("PATH") == before
