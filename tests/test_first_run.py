"""What used to stop or mislead someone on their first run, one test per fix.

No model, no network. Tests that need ffmpeg, pandoc or a runtime package skip where
they are missing; the first-run CI job installs everything and runs them all.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

import _common as c
import page_times
import route_inputs as ri
from conftest import REPO, SCRIPTS

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


# ---- the plan fits the computer --------------------------------------------------------
def _plan(tmp_path, *flags, env=None, files=("talk.mp4",)):
    d = tmp_path / "my course"
    d.mkdir(exist_ok=True)
    for f in files:
        (d / f).write_bytes(b"")
    e = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
    e.update({"CUDA_VISIBLE_DEVICES": "-1", "LECTURE_LOCAL_ONLY": "", **(env or {})})
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "route_inputs.py"), str(d), *flags],
                       capture_output=True, encoding="utf-8", env=e, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def _argv(out, start):
    return next(s["argv"] for s in json.loads(out)["steps"] if s["what"].startswith(start))


def test_without_a_card_the_plan_needs_no_card_no_key_and_no_ollama(tmp_path):
    out = _plan(tmp_path, "--json")
    assert "--word-timestamps" in _argv(out, "transcribe ")     # captions are cut by the word
    assert _argv(out, "transcribe ")[-4:] == ["--device", "cpu", "--model", "small"]
    assert _argv(out, "VLM signals")[-2:] == ["--vlm-engine", "none"]
    assert _argv(out, "web viewer export")[-2:] == ["--export", "--no-compress"]
    assert not any(s["network"] == "internet" for s in json.loads(out)["steps"])


def test_groq_only_when_asked_for_and_never_in_local_only_mode(tmp_path):
    key = {"GROQ_API_KEY": "gsk_" + "x" * 20}
    assert "groq" in _argv(_plan(tmp_path, "--json", "--asr", "groq", env=key), "transcribe ")
    assert "groq" not in _argv(_plan(tmp_path, "--json", env=key), "transcribe ")
    assert "groq" not in _argv(_plan(tmp_path, "--json", "--asr", "cpu", env=key), "transcribe ")
    local = {**key, "LECTURE_LOCAL_ONLY": "1"}
    assert "groq" not in _argv(_plan(tmp_path, "--json", "--asr", "groq", env=local), "transcribe ")


def test_the_plan_a_person_reads(tmp_path):
    out = _plan(tmp_path)
    assert "easiest: let an AI agent do it" in out and "Read SKILL.md" in out
    if os.name == "nt":
        assert "\\" not in out.split("== or run it yourself")[1]     # pastes into Git Bash too
    assert "Stage" not in out.split("== or run it yourself")[1]
    zh = _plan(tmp_path, env={"LTN_LANG": "zh"})
    assert "把聲音變成逐字稿" in zh and "還沒有執行任何東西" in zh


def test_every_step_has_a_plain_description(tmp_path):
    for i, files in enumerate((["talk.mp4"], ["rec.m4a", "deck.pdf"], ["a.mp4", "b.mp4", "deck.pdf"],
                               ["rec.m4a"] + [f"s{k}.jpg" for k in range(5)])):
        d = tmp_path / str(i)
        d.mkdir()
        for f in files:
            (d / f).write_bytes(b"")
        for no_gpu in (True, False):
            plan = ri.build_plan(ri.classify(str(d)), str(d), str(d / "_lecture"), no_gpu=no_gpu)
            for s in plan["steps"]:
                assert ri.plain(s["what"]) != s["what"], s["what"]


def test_captions_and_exact_pictures_are_in_the_plan(tmp_path):
    what = [s["what"] for s in json.loads(_plan(tmp_path, "--json"))["steps"]]
    assert (what.index("segment plan (Claude)") < what.index("captions and exact pictures (Claude)")
            < what.index("assemble the web viewer folder"))


def test_suspect_words_are_flagged_after_the_slides_are_read(tmp_path):
    what = [s["what"] for s in json.loads(_plan(tmp_path, "--json"))["steps"]]
    assert what.index("transcript grounding (Stage E)") < what.index("flag ASR suspects")


def test_leftovers_of_a_run_are_not_new_material(tmp_path):
    for f in ("talk.mp4", "audio.wav", "metadata.json"):
        (tmp_path / f).write_bytes(b"")
    (tmp_path / "_lecture" / "slides").mkdir(parents=True)
    (tmp_path / "_lecture" / "slides" / "frame_0001.jpg").write_bytes(b"")
    b = ri.classify(str(tmp_path), recursive=True)
    assert len(b["video"]) == 1 and not b["audio"] and not b["image"]


# ---- a model this computer can have ----------------------------------------------------
def test_default_model_exists_for_everybody(monkeypatch, tmp_path):
    monkeypatch.delenv("LECTURE_WHISPER_MODEL_DIR", raising=False)
    cfg = {"models": {"aliases": {"breeze25": "{whisper_model_dir}/breeze"}}, "paths": {"whisper_model_dir": ""}}
    monkeypatch.setattr(c, "gpu_total_mb", lambda: 8192)
    assert c.default_model(cfg, on_gpu=True) == "large-v3"
    assert c.default_model(cfg, on_gpu=False) == "small"
    monkeypatch.setattr(c, "gpu_total_mb", lambda: 4096)
    assert c.default_model({}, on_gpu=True) == "small"
    (tmp_path / "breeze").mkdir()
    cfg["paths"]["whisper_model_dir"] = str(tmp_path)
    assert c.default_model(cfg, on_gpu=False) == "breeze25"


def test_a_card_without_its_library_is_not_usable(monkeypatch):
    monkeypatch.setattr(c, "gpu_total_mb", lambda: 0)
    assert c.cuda_status()[0] is False
    if sys.platform != "win32":
        return
    import ctypes

    def absent(*_a, **_k):
        raise OSError("not found")
    monkeypatch.setattr(c, "gpu_total_mb", lambda: 8192)
    monkeypatch.setattr(c, "setup_nvidia_path", lambda: None)
    monkeypatch.setattr(ctypes, "CDLL", absent)
    ok, why = c.cuda_status()
    assert not ok and "requirements-nvidia.txt" in why


# ---- messages --------------------------------------------------------------------------
def test_a_missing_package_is_a_sentence_not_a_traceback():
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPTS!r}); import _common\n"
                        "raise ModuleNotFoundError('x', name='faster_whisper')"], capture_output=True, encoding="utf-8")
    assert r.returncode == 1 and "Traceback" not in r.stderr and "faster_whisper" in r.stderr


def test_intel_macs_are_not_sent_to_homebrew(monkeypatch):
    monkeypatch.setattr(c.sys, "platform", "darwin")
    monkeypatch.setattr(c.os, "name", "posix")
    monkeypatch.setattr(c.platform, "machine", lambda: "x86_64")
    assert "port install pandoc" in c.install_hint("pandoc")
    monkeypatch.setattr(c.platform, "machine", lambda: "arm64")
    assert "brew install pandoc" in c.install_hint("pandoc")


def test_captured_output_is_utf8_whatever_the_code_page():
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"} | {"PYTHONIOENCODING": "cp1252"}
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPTS!r}); import _common\n"
                        "print('完成 ✓')"], capture_output=True, env=env)
    assert r.returncode == 0 and "完成 ✓" in r.stdout.decode("utf-8")


# Loads a script as its own process would, up to main(), then prints what the stages print.
# A package that is not installed here ends the loading early; the output is set up before that.
# A script that ends itself (SystemExit) goes no further, so only its message is looked at.
_LOAD_AND_PRINT = """
import os, runpy, sys
path = sys.argv[1]
sys.path.insert(0, os.path.dirname(path))
sys.argv = [path]
if path.endswith("_paths.py"):
    runpy.run_path(path, run_name="__main__")
else:
    try:
        runpy.run_path(path, run_name="loaded")
    except ImportError as e:
        print(e, file=sys.stderr)
print("\\u5b8c\\u6210 \\u2713")
"""


def _output_problem(code, out, err):
    """What is wrong with how a script printed, or None. Ending because a package is missing
    is fine if it says so in words that can be read: stderr never raises, it turns what the
    code page lacks into \\uXXXX."""
    if "UnicodeEncodeError" in err:
        return "stops at the first Chinese character: " + err[-200:]
    if code == 0:
        return None if "完成 ✓" in out else "prints something else: " + out[-200:]
    if "Traceback" in err or not err.strip():
        return "stops without a message: " + err[-200:]
    if re.search(r"\\u[0-9a-f]{4}", err):
        return "its message cannot be read: " + err[-200:]
    return None


def _runnable():
    found = []
    for top in ("scripts", "tools", "ocr_bench"):
        for folder, _dirs, files in os.walk(os.path.join(REPO, top)):
            for f in files:
                path = os.path.join(folder, f)
                if f.endswith(".py") and "\nif __name__ ==" in open(path, encoding="utf-8").read():
                    found.append(path)
    return found


def _load_and_print(path, *flags):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONPATH")} | {"PYTHONIOENCODING": "cp1252"}
    r = subprocess.run([sys.executable, "-B", *flags, "-c", _LOAD_AND_PRINT, str(path)], capture_output=True, env=env, timeout=120)
    return _output_problem(r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))


@pytest.mark.parametrize("flags", [(), ("-S",)], ids=["packages as installed here", "no packages at all"])
def test_no_script_stops_at_a_chinese_name_when_its_output_is_captured(flags):
    """Windows gives a pipe or a log file cp1252 or cp950, and print() then raises. Without
    packages (-S) a script that imports one before it sets up its output is caught everywhere."""
    scripts = _runnable()
    assert len(scripts) > 50
    with ThreadPoolExecutor(4) as pool:
        problems = list(pool.map(lambda p: _load_and_print(p, *flags), scripts))
    bad = [f"{os.path.relpath(p, REPO)} {why}" for p, why in zip(scripts, problems) if why]
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("source, problem", [
    ("import no_such_package\nimport sys\nsys.stdout.reconfigure(encoding='utf-8')", "stops at the first"),
    ("print('缺少套件')", "stops at the first"),
    ("raise SystemExit('缺少套件')", "cannot be read"),
    ("raise SystemExit(2)", "without a message"),
    ("raise SystemExit('requests is not installed: pip install requests')", None),
    ("import sys\nsys.stderr.reconfigure(encoding='utf-8')\nraise SystemExit('缺少套件')", None),
    ("import sys\nsys.stdout.reconfigure(encoding='utf-8')\nimport no_such_package", None),
])
def test_what_counts_as_an_output_problem(tmp_path, source, problem):
    script = tmp_path / "script.py"
    script.write_text(source, encoding="utf-8")
    found = _load_and_print(script)
    assert (problem in (found or "")) if problem else found is None, found


def test_text_from_other_programs_is_read_as_utf8():
    """With text=True alone Windows decodes with its own code page: a Chinese file name in the
    output of ffmpeg or of another stage then loses the output or stops the script."""
    bad = []
    for path in _runnable() + [os.path.join(SCRIPTS, "_log.py"), os.path.join(SCRIPTS, "_common.py")]:
        for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "subprocess":
                given = {k.arg for k in n.keywords}
                if "text" in given and "encoding" not in given:
                    bad.append(f"{os.path.relpath(path, REPO)}:{n.lineno}")
    assert not bad, bad


def test_check_setup_names_what_is_missing(tmp_path):
    env = {**os.environ, "PATH": str(tmp_path)}
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_setup.py")], capture_output=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 1 and "[!!]" in r.stdout and "Traceback" not in r.stderr


# ---- pictures and their times ----------------------------------------------------------
def _slides_module(name):
    for pkg in ("PIL", "numpy", "imagehash"):
        pytest.importorskip(pkg)
    return pytest.importorskip(name)


@needs_ffmpeg
def test_frame_n_is_the_picture_at_that_second(tmp_path):
    ex = _slides_module("extract_slides")
    clip = tmp_path / "ramp.mp4"            # brightness = 4 x the second it was shown
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=41",
                    "-vf", "geq=lum='16+4*floor(T)':cb=128:cr=128", "-pix_fmt", "yuv420p", str(clip)], check=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", ex.sample_filter(10) + ",format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    seen = [raw[i * 4096 + 2048] for i in range(len(raw) // 4096)]
    step = (seen[-1] - seen[0]) / (len(seen) - 1) / 10      # grey levels per second of video
    at = [(v - seen[0]) / step for v in seen[:4]]
    first = raw[2048]
    ref = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-frames:v", "1", "-vf", "format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout[2048]
    assert abs(first - ref) <= 1                            # frame 1 is second 0 ...
    assert all(abs(a - 10 * i) <= 1 for i, a in enumerate(at)), at      # ... and frame N is (N-1) x 10


def test_only_moving_pictures_are_thinned():
    ex = _slides_module("extract_slides")
    still = [[0, 1, 2], [3], [4, 5]]
    assert ex.thin_moving(still, 5) == still                # a slide shown for one sample stays
    moving = [[i] for i in range(9)]
    assert ex.thin_moving(moving, 5) == moving              # a short demonstration keeps every picture
    out = ex.thin_moving(moving, 5, most=8)
    assert len(out) == 3 and sorted(i for g in out for i in g) == list(range(9))


def test_slides_of_one_template_are_not_merged():
    d = _slides_module("dedup_semantic")
    a, b = "Wrist drop after stroke", "Shoulder subluxation care"
    assert d.should_merge(a, b, 0.40, 0.95, 88, 0.85) == (False, True)
    assert d.should_merge(a, a + " and splinting", 0.99, 0.80, 88, 0.85)[0]      # a build
    assert d.should_merge("", "", 0.0, 0.95, 88, 0.85)[0]                        # pictures without text
    assert not d.should_merge("12", "Table 12 of the results", 1.0, 0.30, 88, 0.85)[0]


def test_the_finished_build_is_the_one_kept(tmp_path):
    _slides_module("dedup_semantic")
    pytest.importorskip("rapidfuzz")
    from PIL import Image
    (tmp_path / "slides").mkdir()
    full = "Improved functional outcome. Reduced complications. Shorter stay. Community re-integration"
    texts = [full[:30], full, full[:-6]]        # the OCR of the last frame lost a few characters
    raw = []
    for i, t in enumerate(texts):
        Image.new("RGB", (320, 180), "white").save(tmp_path / "slides" / f"frame_{i:04d}.jpg")
        raw.append({"slide_id": i + 1, "filename": f"frame_{i:04d}.jpg", "timestamp_start": i * 5,
                    "timestamp_end": i * 5 + 5, "ocr": {"quick_text": t}, "entropy": {}})
    (tmp_path / "slides_raw.json").write_text(json.dumps(raw), encoding="utf-8")
    r = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "dedup_semantic.py"), str(tmp_path)],
                       capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads((tmp_path / "slides_dedup.json").read_text(encoding="utf-8"))
    assert [s["slide_id"] for s in out if s["dedup"]["is_canonical"]] == [3]


# ---- pages of a handout ----------------------------------------------------------------
PAGES = ["Epidemiology of stroke incidence", "Spasticity botulinum injection dose", "Gait training treadmill robot"]


def test_pages_go_where_their_words_are_spoken():
    said = ["incidence and epidemiology first"] + ["botulinum dose for spasticity"] * 7 + ["treadmill gait robot"] * 2
    segs = [{"start": i * 10, "end": i * 10 + 10, "text": t} for i, t in enumerate(said)]
    assert page_times.estimate(PAGES, segs, 100) == [(0.0, 10.0), (10.0, 80.0), (80.0, 100.0)]


def test_no_shared_words_means_no_answer():
    segs = [{"start": i, "end": i + 1, "text": "完全無關的內容"} for i in range(20)]
    assert page_times.estimate(PAGES, segs, 20) is None
    assert page_times.estimate(PAGES, segs[:2], 2) is None


def test_grounding_says_how_a_time_was_found():
    g = pytest.importorskip("ground_slides")

    def deck():
        return [{"slide_id": i + 1, "timestamp_start": i * 33, "timestamp_end": i * 33 + 33, "time_basis": "even",
                 "dedup": {"is_canonical": True}, "ocr": {"quick_text": t}} for i, t in enumerate(PAGES)]
    segs = [{"start": i * 10, "end": i * 10 + 10, "text": t} for i, t in enumerate(
        ["epidemiology incidence"] + ["botulinum spasticity"] * 7 + ["gait treadmill"] * 2)]
    s = deck()
    assert g.place_pages(s, segs) == (3, True)
    assert [x["timestamp_start"] for x in s] == [0, 10, 80] and {x["time_basis"] for x in s} == {"speech"}
    s = deck()
    assert g.place_pages(s, [{"start": 0, "end": 99, "text": "hello"}]) == (3, False)
    assert s == deck()


# ---- the page --------------------------------------------------------------------------
def test_page_title_and_transcript_source(tmp_path):
    import build_single_talk_web as b
    assert b.course_title(str(tmp_path / "Stroke rehab" / "_lecture")) == "Stroke rehab"
    assert b.course_title(str(tmp_path / "Stroke rehab")) == "Stroke rehab"
    assert "本機" in b.transcript_note(str(tmp_path), False)
    (tmp_path / "provenance.json").write_text(json.dumps(
        {"artifacts": {"transcript.json": {"engine": "groq"}}}), encoding="utf-8")
    note = b.transcript_note(str(tmp_path), False)
    assert "Groq" in note and "本機" not in note


def test_a_transcript_line_never_starts_before_its_segment():
    import build_single_talk_web as b
    said = [{"start": 40, "text": "one"}, {"start": 50, "text": "two"}, {"start": 65, "text": "three"}]
    assert b.slice_l2(said, 46, 90) == ["- `(V1 00:50)` two", "- `(V1 01:05)` three"]


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    if not all(map(shutil.which, ("ffmpeg", "ffprobe", "pandoc"))):
        pytest.skip("needs ffmpeg and pandoc")
    from test_publish_page import _course, _run
    d = _course(tmp_path_factory.mktemp("copy"))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=64x64:r=5:d=2", "-f", "lavfi",
                    "-i", "sine=d=2", "-shortest", "-pix_fmt", "yuv420p", str(d / "talk.mp4")], check=True)
    (d / "slides_grounded.json").write_text(json.dumps([{
        "slide_id": 1, "filename": "f.jpg", "timestamp_start": 5, "timestamp_end": 9, "dedup": {"is_canonical": True},
        "ocr": {"quick_text": "Zygapophyseal joint injection"}, "vlm": {}}]), encoding="utf-8")
    _run("export_web.py", d, "--no-compress", "--media-in-place")
    return d


def test_words_on_the_slides_can_be_searched(exported):
    assert "Zygapophyseal" in (exported / "影片筆記整合.html").read_text(encoding="utf-8")


def test_exporting_a_copy_leaves_the_original_alone(exported, tmp_path):
    from test_publish_page import _run
    copy = tmp_path / "copy"
    shutil.copytree(exported, copy)
    (copy / "影片筆記整合.html").unlink()
    before = {p: p.stat().st_mtime_ns for p in exported.rglob("*") if p.is_file()}
    _run("export_web.py", copy, "--no-compress")
    assert (copy / "影片筆記整合.html").is_file()
    assert before == {p: p.stat().st_mtime_ns for p in exported.rglob("*") if p.is_file()}


# ---- the readme and what it points at --------------------------------------------------
def test_the_readme_commands_exist():
    for name in ("README.md", "README.zh-TW.md"):
        text = open(os.path.join(REPO, name), encoding="utf-8").read()
        for path in ("scripts/check_setup.py", "scripts/route_inputs.py", "requirements-optional.txt",
                     "requirements-nvidia.txt", "examples/first-run"):
            assert path in text, (name, path)
            assert os.path.exists(os.path.join(REPO, path)), path
    clip = os.path.join(REPO, "examples", "first-run", "shoulder.mp4")
    assert 1_000_000 < os.path.getsize(clip) < 5_000_000
