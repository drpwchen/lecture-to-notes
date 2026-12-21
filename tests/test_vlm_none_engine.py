"""Stage D's two engines: ``local`` (ollama, the default) and ``none``.

``--vlm-engine none`` is the formal "run no slide-vision model" route: it writes
slides_vlm.json with every canonical slide recorded as not analysed, and the next
stage (Stage E grounding) runs on it. An engine that is needed but absent stops
the run up front with the options, instead of failing slide by slide.

No network, no GPU: ``requests`` is patched.
"""
import contextlib
import json
import os
import sys

import pytest

pytest.importorskip("requests")     # vlm_signals exits without it

import ground_slides
import vlm_signals as vs


def _lecture(tmp_path, n=3):
    out = tmp_path / "lec"
    (out / "slides").mkdir(parents=True)
    slides = []
    for i in range(1, n + 1):
        fn = f"page_{i:02d}.jpg"
        (out / "slides" / fn).write_bytes(b"\xff\xd8\xff\xd9")  # never decoded
        slides.append({
            "slide_id": i, "filename": fn, "timestamp_start": i * 10,
            "timestamp_end": i * 10 + 10, "dedup": {"is_canonical": True},
            "ocr": {"quick_text": f"Slide {i}: 評估與治療 CMJ jump height " * 3,
                    "ocr_text_density": 0.2},
            "entropy": {"quick_text_len": 80, "file_size_kb": 200,
                        "laplacian_variance": 500},
        })
    # one non-canonical duplicate, to prove it is carried through
    slides.append({"slide_id": 4, "filename": "page_01_dup.jpg", "timestamp_start": 5,
                   "dedup": {"is_canonical": False, "superseded_by": 1}, "ocr": {}})
    (out / "slides_dedup.json").write_text(json.dumps(slides), encoding="utf-8")
    (out / "transcript.json").write_text(json.dumps([
        {"start": 8.0, "end": 18.0, "text": "我們先看 CMJ jump height 的評估。"},
        {"start": 20.0, "end": 30.0, "text": "接著談治療計畫。"}]), encoding="utf-8")
    return out


def _run(monkeypatch, mod, argv):
    monkeypatch.setattr(sys, "argv", [mod.__name__ + ".py", *argv])
    return mod.main()


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("the network was used")
    monkeypatch.setattr(vs.requests, "post", no_net)


def test_none_engine_writes_every_slide_as_not_analysed(monkeypatch, tmp_path, capsys):
    out = _lecture(tmp_path)
    _run(monkeypatch, vs, [str(out), "--vlm-engine", "none"])
    res = json.loads((out / "slides_vlm.json").read_text(encoding="utf-8"))
    assert [s["slide_id"] for s in res] == [1, 2, 3, 4]
    canon = [s for s in res if s["dedup"]["is_canonical"]]
    assert len(canon) == 3
    for s in canon:
        assert s["vlm_skip"] is True and s["skip_reason"] == "vlm_not_run"
        assert s["vlm_signals"] is None
        assert s["ocr"]["vlm_engine"] == "none" and s["ocr"]["vlm_text"] == ""
        assert s["ocr"]["quick_text"].startswith("Slide")      # OCR text untouched
    assert res[3]["vlm_skip"] is False                          # duplicate carried through
    err = capsys.readouterr().err
    assert "no slide-vision model is run" in err and "OCR / PDF text only" in err
    prov = json.loads((out / "provenance.json").read_text(encoding="utf-8"))
    entry = json.dumps(prov)
    assert '"engine": "none"' in entry and '"network": "none"' in entry


def test_not_run_is_not_labelled_decorative(monkeypatch, tmp_path):
    """make_skipped_signals() would tag real slides decorative and Stage F would
    tier them down; the none engine must not."""
    out = _lecture(tmp_path)
    _run(monkeypatch, vs, [str(out), "--vlm-engine", "none"])
    text = (out / "slides_vlm.json").read_text(encoding="utf-8")
    assert "decorative" not in text


def test_stage_e_grounding_runs_on_the_none_output(monkeypatch, tmp_path):
    out = _lecture(tmp_path)
    _run(monkeypatch, vs, [str(out), "--vlm-engine", "none"])
    _run(monkeypatch, ground_slides, [str(out)])
    grounded = json.loads((out / "slides_grounded.json").read_text(encoding="utf-8"))
    assert [g["slide_id"] for g in grounded if g["dedup"]["is_canonical"]] == [1, 2, 3]
    assert (out / "slides_grounded.json").stat().st_size > 0


def test_none_engine_takes_no_gpu_lease(monkeypatch, tmp_path):
    import _common

    def boom(*a, **k):
        raise AssertionError("GPU lease requested")
    monkeypatch.setattr(_common, "gpu_lease_ctx", boom)
    _run(monkeypatch, vs, [str(_lecture(tmp_path)), "--vlm-engine", "none"])


def test_local_engine_without_ollama_stops_before_the_slide_loop(monkeypatch, tmp_path, capsys):
    def down(*a, **k):
        raise vs.requests.ConnectionError("refused")
    monkeypatch.setattr(vs.requests, "get", down)
    out = _lecture(tmp_path)
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, vs, [str(out), "--vlm-engine", "local"])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "ollama is not reachable" in err and "--vlm-engine none" in err
    assert not (out / "slides_vlm.json").exists()


def test_default_engine_is_local(monkeypatch, tmp_path, capsys):
    """No flag = ollama on this machine; absent ollama stops and names the way out."""
    def down(*a, **k):
        raise vs.requests.ConnectionError("refused")
    monkeypatch.setattr(vs.requests, "get", down)
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, vs, [str(_lecture(tmp_path))])
    assert e.value.code == 2
    cap = capsys.readouterr()
    assert "engine=local" in cap.out and "--vlm-engine none" in cap.err


def test_there_is_no_hosted_engine(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, vs, [str(_lecture(tmp_path)), "--vlm-engine", "claude"])
    assert e.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


SIGNALS = {"content_type": ["chart"], "visible_labels": ["CMJ"], "model_confidence": 0.8}


@pytest.fixture
def ollama(monkeypatch):
    """A working ollama that counts calls."""
    calls = []

    def answer(image_path, *a, **k):
        calls.append(os.path.basename(image_path))
        return json.dumps(SIGNALS)
    monkeypatch.setattr("_common.gpu_lease_ctx", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(vs, "ollama_preflight", lambda *a, **k: None)
    monkeypatch.setattr(vs, "call_ollama", answer)
    return calls


def test_local_engine_records_engine_and_provenance(monkeypatch, tmp_path, ollama):
    out = _lecture(tmp_path)
    _run(monkeypatch, vs, [str(out)])
    res = json.loads((out / "slides_vlm.json").read_text(encoding="utf-8"))
    assert ollama == ["page_01.jpg", "page_02.jpg", "page_03.jpg"]
    for s in res[:3]:
        assert (s["ocr"]["vlm_engine"], s["ocr"]["vlm_model"]) == ("local", "minicpm-v:8b")
        assert s["vlm_signals"]["content_type"] == ["chart"]
    prov = (out / "provenance.json").read_text(encoding="utf-8")
    assert '"engine": "ollama"' in prov and '"network": "loopback"' in prov


def test_resume_after_none_analyses_every_slide(monkeypatch, tmp_path, ollama):
    """'Not analysed' is not 'done'; a real result is, and is kept."""
    out = _lecture(tmp_path)
    _run(monkeypatch, vs, [str(out), "--vlm-engine", "none"])
    assert ollama == []
    _run(monkeypatch, vs, [str(out), "--resume"])
    assert len(ollama) == 3
    _run(monkeypatch, vs, [str(out), "--resume"])
    assert len(ollama) == 3


def test_ollama_up_but_model_missing_is_named(monkeypatch, tmp_path, capsys):
    class R:
        def raise_for_status(self): pass
        def json(self): return {"models": [{"name": "llava:7b"}]}
    monkeypatch.setattr(vs.requests, "get", lambda *a, **k: R())
    with pytest.raises(SystemExit):
        _run(monkeypatch, vs, [str(_lecture(tmp_path)), "--vlm-engine", "local"])
    assert "ollama pull minicpm-v:8b" in capsys.readouterr().err
