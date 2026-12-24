"""Shared helpers for the lecture-to-notes pipeline scripts.

Created 2026-08-02 (WP4) as the portability foundation: every helper that was
duplicated (and had drifted) across stage scripts lives here in ONE canonical
form, and every machine-specific path/model reference resolves through
env -> config.yaml -> built-in default so the skill runs on a fresh machine.

Nothing here imports heavy deps at module scope — numpy/PIL/yaml/rapidocr are
imported lazily inside the functions that need them, so a script that only
wants `fmt_hms` does not pay for (or crash on) a missing OCR stack.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Iterable, Sequence

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)


def _utf8_when_piped() -> None:
    """Output that is captured (an AI agent, a log file) becomes UTF-8.

    On Windows a pipe gets the ANSI code page: cp950 or cp1252 cannot encode the check
    marks and Chinese the stages print, and the script died with UnicodeEncodeError
    after the work was done. A real console window is already Unicode."""
    for st in (sys.stdout, sys.stderr):
        try:
            if not st.isatty() and (st.encoding or "").lower().replace("-", "") != "utf8":
                st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_utf8_when_piped()

# Hugging Face's advice on Windows is to switch on Developer Mode or run as administrator
# to save some disk space. Nobody needs either here.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def ui_lang() -> str:
    """"zh" or "en": the language of messages meant for a person. ``LTN_LANG`` wins,
    else the language the computer is set to."""
    v = (os.environ.get("LTN_LANG") or "").strip().lower()
    if v:
        return "zh" if v.startswith("zh") else "en"
    if sys.platform == "win32":
        try:
            import ctypes
            return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 4 else "en"
        except (AttributeError, OSError):
            return "en"
    for k in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(k) and not os.environ[k].startswith(("C", "POSIX")):
            if os.environ[k].lower().startswith("zh"):
                return "zh"
            break
    if sys.platform == "darwin":        # Terminal often runs with LANG unset or en_US
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], timeout=3,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
            return "zh" if re.search(r'\(\s*"?zh', out) else "en"
        except (OSError, subprocess.SubprocessError):
            pass
    return "en"


def say(zh: str, en: str) -> str:
    return zh if ui_lang() == "zh" else en


# import name -> what it is for; every one of these is in requirements.txt
_PACKAGES = {"faster_whisper", "ctranslate2", "av", "rapidocr_onnxruntime", "PIL", "numpy",
             "fitz", "pymupdf", "imagehash", "yaml", "rapidfuzz", "requests", "json_repair"}


def venv_python() -> str | None:
    """The interpreter of ``.venv`` inside this repo, if the user made one."""
    p = os.path.join(SKILL_DIR, ".venv",
                     *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
    return p if os.path.isfile(p) else None


def python_cmd() -> str:
    """How this very interpreter is started from the folder the user is in, ready to paste."""
    which = shutil.which("python")
    try:
        if which and os.path.samefile(which, sys.executable):
            return "python"
    except OSError:
        pass
    try:
        rel = os.path.relpath(sys.executable)
        if not rel.startswith("..") and " " not in rel:
            return rel
    except ValueError:      # another drive
        pass
    if " " not in sys.executable:
        return sys.executable
    # PowerShell runs a quoted path only after the call operator
    return ("& " if os.name == "nt" else "") + f'"{sys.executable}"'


def missing_package_message(name: str) -> str:
    v = venv_python()
    if v and os.path.normcase(os.path.abspath(sys.prefix)) != os.path.normcase(
            os.path.dirname(os.path.dirname(v))):
        rel = ".venv\\Scripts\\python" if os.name == "nt" else ".venv/bin/python"
        return say(f"錯誤：這次用的 Python 不是安裝時的那一個，所以找不到套件 {name}。\n"
                   f"  請把指令開頭的 python 換成 {rel} 再跑一次（在 lecture-to-notes 資料夾裡）。",
                   f"ERROR: this is not the Python the packages were installed into ({name} is missing).\n"
                   f"  Start the command with {rel} instead of python (inside the lecture-to-notes folder).")
    return say(f"錯誤：還沒安裝套件 {name}。在 lecture-to-notes 資料夾裡執行：\n"
               f"  {python_cmd()} -m pip install -r requirements.txt",
               f"ERROR: the package {name} is not installed. In the lecture-to-notes folder run:\n"
               f"  {python_cmd()} -m pip install -r requirements.txt")


def _friendly_excepthook(tp, val, tb) -> None:
    if issubclass(tp, ModuleNotFoundError):
        name = (val.name or "").split(".")[0]
        if name in _PACKAGES:
            print(missing_package_message(name), file=sys.stderr)
            return
    sys.__excepthook__(tp, val, tb)


if sys.excepthook is sys.__excepthook__:
    sys.excepthook = _friendly_excepthook


def _die(msg: str) -> None:
    """Print an actionable message to stderr and exit 2 (the pipeline's
    'bad input / bad environment' code, as used by every stage script)."""
    print(msg, file=sys.stderr)
    sys.exit(2)


# ----------------------------------------------------------------------
# Path containment (0.10.0)
# ----------------------------------------------------------------------
# A directory given on the command line (the lecture dir, --out, --vault-root)
# is the APPROVED root: the user chose it. A name that comes out of a data file
# is not — a segment slug and an L3 note are written by an LLM (Stage F), an
# `attachment_name` too, a manifest clip path by whoever built the course, an
# embed target by whatever the note says. Every such name is joined through
# `contained_path` (sub-directories allowed) or checked with `safe_basename`
# (one plain component) before anything is read or written with it. Nothing is
# sanitized into a different name: a valid name passes unchanged, so outputs
# stay byte-identical, and an invalid one is refused.

class UnsafePathError(ValueError):
    """A data-derived path would leave its approved root, or is not a plain name."""


_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WIN_DEVICE_RE = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$", re.I)
_SEP_RE = re.compile(r"[/\\]")


def safe_basename(name: Any, what: str = "file name") -> str:
    """Return ``name`` unchanged if it is ONE plain path component, else raise.

    Refused: empty, ``.``/``..``, any ``/`` or ``\\``, a drive (``C:``) or any
    ``:`` (an NTFS alternate data stream on Windows), control characters, and
    Windows device names (``CON``, ``NUL.md``, ``COM1``…).
    """
    if not isinstance(name, str) or not name:
        raise UnsafePathError(f"{what}: {name!r} is not a non-empty string")
    if name in (".", ".."):
        raise UnsafePathError(f"{what}: {name!r} is a directory reference, not a name")
    if _SEP_RE.search(name):
        raise UnsafePathError(f"{what}: {name!r} contains a path separator")
    if ":" in name:
        raise UnsafePathError(f"{what}: {name!r} contains ':' (drive / alternate data stream)")
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise UnsafePathError(f"{what}: {name!r} contains a control character")
    if _WIN_DEVICE_RE.match(name):
        raise UnsafePathError(f"{what}: {name!r} is a Windows device name")
    return name


def _norm_real(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def is_within(root: Any, path: Any) -> bool:
    """True if ``path`` resolves (symlinks/junctions followed) to ``root`` or below."""
    r, p = _norm_real(os.fspath(root)), _norm_real(os.fspath(path))
    try:
        return os.path.commonpath([r, p]) == r
    except ValueError:  # different drives on Windows
        return False


def contained_path(root: Any, *parts: Any, what: str = "path") -> Any:
    """Join ``parts`` under ``root`` and return the joined path — refusing escapes.

    Each part may hold sub-directories (``"L2/x.md"``) but no absolute path, no
    drive, no ``..`` component and no control character; the joined result must
    also resolve inside ``root`` after following symlinks/junctions, so a
    planted link cannot redirect a write. The return value is the plain
    ``os.path.join`` (not the resolved path) so printed paths and anything
    derived from them are unchanged. ``root`` may be a str or a Path; the result
    has the same type.
    """
    from pathlib import PurePath
    if not parts:
        raise UnsafePathError(f"{what}: nothing to join under {os.fspath(root)!r}")
    clean = []
    for part in parts:
        part = os.fspath(part) if isinstance(part, PurePath) else part
        if not isinstance(part, str) or not part:
            raise UnsafePathError(f"{what}: {part!r} is not a non-empty string")
        if os.path.isabs(part) or _DRIVE_RE.match(part) or part[0] in "/\\":
            raise UnsafePathError(f"{what}: {part!r} is an absolute path")
        for comp in _SEP_RE.split(part):
            if comp == "..":
                raise UnsafePathError(f"{what}: {part!r} climbs out with '..'")
            if any(ord(c) < 32 for c in comp):
                raise UnsafePathError(f"{what}: {part!r} contains a control character")
        clean.append(part)
    joined = os.path.join(os.fspath(root), *clean)
    if not is_within(root, joined):
        raise UnsafePathError(f"{what}: {joined!r} resolves outside {os.fspath(root)!r} "
                              "(symlink or junction?)")
    return type(root)(joined) if isinstance(root, PurePath) else joined


def die_on_unsafe_path(main: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator for a stage's ``main``: an UnsafePathError becomes exit 2 + message."""
    import functools

    @functools.wraps(main)
    def wrapper(*a: Any, **kw: Any) -> Any:
        try:
            return main(*a, **kw)
        except UnsafePathError as e:
            _die(f"ERROR: refusing unsafe path — {e}")
    return wrapper


# ----------------------------------------------------------------------
# Local-only mode (0.10.0)
# ----------------------------------------------------------------------

def local_only() -> bool:
    """True when env ``LECTURE_LOCAL_ONLY`` is truthy or config ``privacy.local_only``."""
    v = (os.environ.get("LECTURE_LOCAL_ONLY") or "").strip().lower()
    if v:
        return v not in ("0", "false", "no", "off")
    try:
        cfg = load_config()
    except Exception:  # noqa: BLE001 — no pyyaml / a typo: still find a switch that is on
        try:
            with open(os.path.join(SKILL_DIR, "config.yaml"), encoding="utf-8") as fh:
                return bool(re.search(r"^\s*local_only:\s*[\"']?(true|yes|on|1)\b", fh.read(),
                                      re.I | re.M))
        except (OSError, UnicodeDecodeError):
            return False
    return bool((cfg.get("privacy") or {}).get("local_only"))


def require_network_allowed(what: str, instead: str = "use the local engine") -> None:
    """Fail closed (exit 2) before anything is sent out while local-only mode is on.

    No stage ever falls back from local to a cloud service; this guard is for
    the cloud routes (``--engine groq``, Gemini, an ollama that is not on this
    machine), so a run started with
    ``LECTURE_LOCAL_ONLY=1`` cannot upload audio or slide images through a
    mistyped flag or a default. ``instead`` names the way to stay local.
    """
    if local_only():
        _die(f"ERROR: local-only mode is on (LECTURE_LOCAL_ONLY / config "
             f"privacy.local_only) — refusing to {what}. Nothing was sent. "
             f"Unset it to allow the upload, or {instead}.")


# ----------------------------------------------------------------------
# Segment / transcript I/O
# ----------------------------------------------------------------------

def load_segments(path: str) -> list[dict]:
    """Load a transcript segment list, accepting both on-disk shapes.

    The pipeline has two writers: transcript.json is a bare ``[{start, end,
    text}, ...]`` list, while some tools emit ``{"segments": [...]}``. Stage
    scripts disagreed about which they accepted (ground_slides /
    flag_asr_suspects crashed on the dict form). This is the single reader.

    Raises SystemExit(2) with an actionable message when the file is missing,
    unparseable, or neither shape.
    """
    if not os.path.isfile(path):
        _die(f"ERROR: segments file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, OSError) as e:
        _die(f"ERROR: cannot read segments from {path}: {e}")

    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("segments"), list):
        return data["segments"]
    _die(f"ERROR: {path} is neither a list of segments nor "
         f'{{"segments": [...]}} (got {type(data).__name__})')


def fmt_hms(seconds: float) -> str:
    """Seconds -> ``MM:SS`` under one hour, ``H:MM:SS`` at/over one hour.

    Existing transcript.txt files use ``[MM:SS]``; keeping that below 60 min
    means re-running a stage produces a clean diff.
    """
    total = int(seconds)
    if total < 0:
        total = 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def write_transcript_lines(segments: Iterable[dict], txt_path: str) -> None:
    """Canonical ``[MM:SS] text`` transcript writer (one line per segment).

    Text is ``.strip()``ed (retranscribe_segment's behavior wins) so a rerun
    over already-written output is idempotent.
    """
    with open(txt_path, "w", encoding="utf-8") as fh:
        for seg in segments:
            fh.write(f"[{fmt_hms(seg.get('start', 0.0))}] "
                     f"{(seg.get('text') or '').strip()}\n")


def atomic_write_json(path: str, obj: Any, **json_kw: Any) -> None:
    """Write JSON via ``path + '.tmp'`` then ``os.replace``.

    Prevents a crash mid-write from leaving a truncated slides_*.json that a
    later stage would happily parse as "fewer slides".
    """
    json_kw.setdefault("ensure_ascii", False)
    json_kw.setdefault("indent", 2)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, **json_kw)
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Environment / preflight
# ----------------------------------------------------------------------

def setup_nvidia_path() -> None:
    """Add NVIDIA DLL paths for CUDA on Windows (cublas, cudnn from pip)."""
    if sys.platform == "win32":
        import importlib.util
        for pkg in ("nvidia.cublas", "nvidia.cudnn"):
            # find_spec("a.b") imports the parent package "a" first, so a machine
            # with no NVIDIA pip packages at all (every no-GPU laptop) gets
            # ModuleNotFoundError here, not None. That used to abort the run even
            # with --device cpu. A missing package just means "nothing to add".
            try:
                spec = importlib.util.find_spec(pkg)
            except (ImportError, ValueError):
                continue
            if spec and spec.submodule_search_locations:
                for loc in spec.submodule_search_locations:
                    bin_dir = os.path.join(loc, "bin")
                    if os.path.isdir(bin_dir):
                        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")


_INSTALL_CMDS = {      # (Windows, macOS, Linux)
    "ffmpeg": ("winget install Gyan.FFmpeg", "brew install ffmpeg", "sudo apt install ffmpeg"),
    "pandoc": ("winget install JohnMacFarlane.Pandoc", "brew install pandoc", "sudo apt install pandoc"),
}
_INSTALL_CMDS["ffprobe"] = _INSTALL_CMDS["ffmpeg"]      # ships with ffmpeg


def install_hint(name: str) -> str:
    """How to get a missing program on THIS system, in one or two plain sentences."""
    if name not in _INSTALL_CMDS:
        return say(f"請安裝 {name}", f"install {name} and put it on PATH")
    cmd = _INSTALL_CMDS[name][0 if os.name == "nt" else 1 if sys.platform == "darwin" else 2]
    if sys.platform == "darwin" and platform.machine() == "x86_64":
        # Homebrew has had no ready-made Intel packages since 2026-09; it compiles for hours
        cmd = cmd.replace("brew install", "sudo port install") + " (https://www.macports.org)"
    return say(f"安裝指令：{cmd}　裝完要關掉這個視窗、重開一個，才找得到",
               f"install it with: {cmd}   then close this window and open a new one")


def require_binaries(*names: str) -> None:
    """``shutil.which`` preflight; exit 2 naming each missing binary + how to get it."""
    missing = [n for n in names if shutil.which(n) is None]
    if not missing:
        return
    for n in missing:
        print(say(f"錯誤：這台電腦找不到 {n}。{install_hint(n)}",
                  f"ERROR: required binary '{n}' not found — {install_hint(n)}"), file=sys.stderr)
    sys.exit(2)


def gpu_total_mb() -> int:
    """Total memory of the first NVIDIA card in MB; 0 when there is none to use."""
    if os.environ.get("CUDA_VISIBLE_DEVICES", "0").strip() in ("", "-1"):
        return 0
    try:
        out = subprocess.run(["nvidia-smi", "--id=0", "--query-gpu=memory.total",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=10).stdout.strip().splitlines()
        return int(out[0].strip()) if out else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def cuda_status() -> tuple[bool, str]:
    """(usable, why not) for transcription on the NVIDIA card.

    A card alone is not enough on Windows: CTranslate2 needs cublas64_12.dll, which
    comes with neither the driver nor faster-whisper. It only notices halfway, and the
    run used to end as "0 segments, wrong --lang?"."""
    if not gpu_total_mb():
        return False, say("這台電腦沒有可用的 NVIDIA 顯示卡", "no usable NVIDIA card in this computer")
    if sys.platform == "win32":
        import ctypes
        setup_nvidia_path()
        try:
            ctypes.CDLL("cublas64_12.dll", winmode=0)
        except OSError:
            return False, say(
                "有 NVIDIA 顯示卡，但缺少它的運算元件（cublas64_12.dll）。要用顯示卡加速，先執行：\n"
                f"  {python_cmd()} -m pip install -r requirements-nvidia.txt",
                "there is an NVIDIA card, but its maths library (cublas64_12.dll) is missing. To use "
                f"the card, first run:\n  {python_cmd()} -m pip install -r requirements-nvidia.txt")
    return True, ""


# Processor time per minute of recording, four cores (measured 2026-12: small 0.5 on a
# desktop; large-v3-turbo 8 on the same one). Wide on purpose: laptops differ a lot, and
# the progress line replaces the guess after the first minute.
CPU_FACTOR = {"tiny": (0.1, 0.4), "base": (0.2, 0.7), "small": (0.5, 1.5), "medium": (1.5, 5)}


def cpu_minutes(model: str, seconds: float) -> tuple[int, int]:
    lo, hi = CPU_FACTOR.get(model, (3, 10))
    return max(1, round(seconds * lo / 60)), max(2, round(seconds * hi / 60))


def media_duration(path: str) -> float | None:
    """Length in seconds, or None when ffprobe is missing or cannot tell."""
    try:
        return float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def ollama_ready(model="minicpm-v:8b"):
    """(installed, slide-vision model pulled). Asks only the ollama on this computer."""
    if not shutil.which("ollama"):
        return False, False
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as r:
            return True, model in {m.get("name") for m in json.load(r).get("models") or []}
    except Exception:  # noqa: BLE001 — not running
        return True, False


def nvidia_smi_mem_mb() -> int | None:
    """Used VRAM (MB) on GPU 0. None if nvidia-smi is unavailable.

    Multi-GPU safe: nvidia-smi prints one row per GPU, so take the first.
    """
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--id=0", "--query-gpu=memory.used",
             "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", timeout=3,
        ).strip().splitlines()
        if out:
            return int(out[0].strip())
    except (subprocess.SubprocessError, FileNotFoundError, ValueError, OSError):
        pass
    return None


# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------

def load_config(skill_dir: str | None = None, filename: str = "config.yaml") -> dict:
    """Load ``<skill_dir>/<filename>``. Returns {} if the file is absent.

    A missing pyyaml is reported as a pyyaml problem — never silently as
    "config not set", which previously sent people hunting the wrong bug.
    """
    skill_dir = skill_dir or SKILL_DIR
    cfg_path = os.path.join(skill_dir, filename)
    if not os.path.isfile(cfg_path):
        return {}
    try:
        import yaml  # type: ignore
    except ImportError:
        raise RuntimeError(
            f"cannot read {cfg_path}: pyyaml is not installed. "
            "Fix with: pip install pyyaml"
        ) from None
    with open(cfg_path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


AUTHOR_MODEL = "breeze25"       # a local conversion; nobody else has it unless they build it
# Hugging Face repo and download size of the models named in the docs.
MODEL_DOWNLOADS = {"tiny": ("Systran/faster-whisper-tiny", 0.08),
                   "base": ("Systran/faster-whisper-base", 0.15),
                   "small": ("Systran/faster-whisper-small", 0.5),
                   "medium": ("Systran/faster-whisper-medium", 1.5),
                   "large-v3": ("Systran/faster-whisper-large-v3", 3.1),
                   "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1.6),
                   "turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1.6)}


def has_author_model(cfg: dict | None = None) -> bool:
    """True when the breeze25 alias points at a directory that exists here."""
    ref = (((cfg or {}).get("models") or {}).get("aliases") or {}).get(AUTHOR_MODEL) or ""
    root = (os.environ.get("LECTURE_WHISPER_MODEL_DIR")
            or ((cfg or {}).get("paths") or {}).get("whisper_model_dir") or "")
    if "{whisper_model_dir}" in ref and not root:
        return False
    path = ref.replace("{whisper_model_dir}", str(root).rstrip("/\\"))
    return bool(path) and os.path.isdir(path)


def default_model(cfg: dict | None, on_gpu: bool) -> str:
    """The model used when --model is not given: one this computer has or can download,
    and can run. large-v3 needs ~4.5 GB of graphics memory."""
    if has_author_model(cfg):
        return AUTHOR_MODEL
    return "large-v3" if on_gpu and gpu_total_mb() >= 5500 else "small"


def model_download_gb(ref: str) -> float:
    """GB that loading ``ref`` will download first; 0 when it is already here or a path."""
    if ref not in MODEL_DOWNLOADS:
        return 0.0
    repo, gb = MODEL_DOWNLOADS[ref]
    try:
        from huggingface_hub import try_to_load_from_cache
        return 0.0 if isinstance(try_to_load_from_cache(repo, "model.bin"), str) else gb
    except Exception:  # noqa: BLE001 — only a notice depends on this
        return gb


def resolve_model(name: str, cfg: dict | None = None) -> str:
    """Resolve a model alias (``models.aliases``) to a path or HF hub name.

    ``{whisper_model_dir}`` inside an alias is filled from env
    ``LECTURE_WHISPER_MODEL_DIR`` -> ``paths.whisper_model_dir`` -> ''. If an
    alias expands to a filesystem path that does not exist, exit 2 with a
    suggestion rather than letting faster-whisper fail deep in a load.
    """
    cfg = cfg if cfg is not None else {}
    aliases = ((cfg.get("models") or {}).get("aliases") or {})
    resolved = aliases.get(name, name)
    if name == AUTHOR_MODEL and not has_author_model(cfg):
        _die(say(
            f"錯誤：模型 {AUTHOR_MODEL} 是作者自己轉換的，這台電腦上沒有。\n"
            "  把 --model 整個拿掉，程式會自己選一個能下載的；或指定 --model small"
            "（0.5 GB，沒有顯示卡也能跑）、--model large-v3（3.1 GB，要 NVIDIA 顯示卡）。",
            f"ERROR: model alias '{AUTHOR_MODEL}' needs a local model directory: it is the author's own "
            "conversion and is not on this computer.\n"
            "  Leave --model out and the script picks one it can download, or name one: "
            "--model small (0.5 GB, runs without a graphics card) or --model large-v3 (3.1 GB, "
            "needs an NVIDIA card). Built your own? Set paths.whisper_model_dir in config.yaml."))

    model_dir = (os.environ.get("LECTURE_WHISPER_MODEL_DIR")
                 or ((cfg.get("paths") or {}).get("whisper_model_dir") or ""))
    if "{whisper_model_dir}" in resolved:
        if not model_dir:
            _die(
                f"ERROR: model alias '{name}' needs a local model directory but none "
                "is set. Either use '--model large-v3' (auto-downloaded from the HF "
                "hub) or set paths.whisper_model_dir in config.yaml / the "
                "LECTURE_WHISPER_MODEL_DIR env var."
            )
        resolved = resolved.replace("{whisper_model_dir}", str(model_dir).rstrip("/\\"))

    looks_like_path = (os.path.isabs(resolved) or "/" in resolved or "\\" in resolved)
    if looks_like_path and not os.path.exists(resolved):
        _die(
            f"ERROR: model '{name}' resolves to '{resolved}', which does not exist. "
            "Either use '--model large-v3' (auto-downloaded from the HF hub) or point "
            "paths.whisper_model_dir / LECTURE_WHISPER_MODEL_DIR at the directory "
            "holding your converted models."
        )
    return resolved


# ----------------------------------------------------------------------
# Cooperative GPU pause flag
# ----------------------------------------------------------------------

def resolve_pause_flag(cfg: dict | None = None) -> str | None:
    """Path of the cooperative GPU pause flag, or None when the feature is off.

    Resolution order: env ``LECTURE_PAUSE_FLAG`` -> ``paths.pause_flag`` in
    config.yaml -> None. An empty/blank value at any level means "disabled",
    which is the right default on a machine that has no batch runner.
    """
    env_val = (os.environ.get("LECTURE_PAUSE_FLAG") or "").strip()
    if env_val:
        return env_val
    cfg_val = str(((cfg or {}).get("paths") or {}).get("pause_flag") or "").strip()
    return cfg_val or None


def gpu_lease_ctx(name: str, min_free_mb: int = 6000, timeout: float = 2400):
    """Machine-wide GPU lease as a context manager (FIFO-queued since 2026-08-10).

    Leaf scripts that actually run CUDA/ollama wrap their GPU phase in this, so
    the whole tree is lease-compliant no matter which orchestrator invoked it:

    * under a lease-holding parent (``gpu_lease run`` sets GPU_LEASE_BYPASS=1)
      the inner acquire short-circuits — no self-deadlock;
    * standalone, it queues like everyone else and RAISES on acquire timeout —
      never run the GPU without the lease;
    * where no ``gpu_lease`` module is importable (the normal case outside the
      author's machine) it is a silent no-op.
    """
    import contextlib
    try:
        from gpu_lease import lease
    except ImportError:
        return contextlib.nullcontext()
    return lease(name, min_free_mb=min_free_mb, timeout=timeout)


def wait_if_paused(flag_path: str | None,
                   log_fn: Callable[[str], None] | None = None,
                   max_wait_s: int = 3600,
                   poll_s: int = 10) -> None:
    """Block while ``flag_path`` exists, up to ``max_wait_s``, then continue.

    Used so two CUDA jobs never collide: whoever holds ``gpu_lease pause``
    creates the flag. The wait is BOUNDED — a stale flag left by a crashed job
    must not wedge the pipeline forever — and this never deletes the flag, since
    it does not own it. Callers set GPU_LEASE_BYPASS=1 to skip waiting on
    themselves.
    """
    if not flag_path or os.environ.get("GPU_LEASE_BYPASS"):
        return

    def _say(msg: str) -> None:
        if log_fn:
            try:
                log_fn(msg)
                return
            except Exception:
                pass
        print(msg, file=sys.stderr)

    waited = 0
    announced = False
    while os.path.exists(flag_path):
        if waited >= max_wait_s:
            _say(f"[pause] flag still present after {max_wait_s}s — treating "
                 f"{flag_path} as stale and continuing (flag NOT removed)")
            return
        if not announced:
            _say(f"[pause] waiting on GPU pause flag {flag_path}")
            announced = True
        elif waited % 60 == 0:
            _say(f"[pause] still waiting on {flag_path} ({waited}s)")
        time.sleep(poll_s)
        waited += poll_s


# ----------------------------------------------------------------------
# OCR (RapidOCR)
# ----------------------------------------------------------------------

_RAPIDOCR_ENGINE: Any = None
_RAPIDOCR_TRIED = False


def rapidocr_engine() -> Any | None:
    """Lazy singleton RapidOCR engine; None (with a one-time warning) if absent."""
    global _RAPIDOCR_ENGINE, _RAPIDOCR_TRIED
    if _RAPIDOCR_TRIED:
        return _RAPIDOCR_ENGINE
    _RAPIDOCR_TRIED = True
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
        _RAPIDOCR_ENGINE = RapidOCR()
    except Exception as e:  # ImportError, or onnxruntime provider failures
        print(f"WARNING: rapidocr_onnxruntime unavailable ({e}); OCR text will "
              "be empty for every image", file=sys.stderr)
        _RAPIDOCR_ENGINE = None
    return _RAPIDOCR_ENGINE


def _normalize_ocr_result(raw: Any) -> list[tuple]:
    """Normalize either RapidOCR return shape to ``[(bbox, text, conf), ...]``.

    v1 (installed here) returns ``(list_of_[bbox, text, conf], elapse_list)``.
    Newer releases return a single result object exposing ``.boxes/.txts/
    .scores``. Probed with hasattr rather than a version check so an upgrade
    does not silently produce empty text.
    """
    if raw is None:
        return []

    # New object API: .boxes / .txts / .scores
    if hasattr(raw, "txts") and not isinstance(raw, (list, tuple)):
        txts = list(getattr(raw, "txts", None) or [])
        boxes = list(getattr(raw, "boxes", None) or [])
        scores = list(getattr(raw, "scores", None) or [])
        out = []
        for i, t in enumerate(txts):
            bbox = boxes[i] if i < len(boxes) else []
            conf = scores[i] if i < len(scores) else 0.0
            out.append((bbox, t, float(conf or 0.0)))
        return out

    items: Any = raw
    # v1 tuple form: (result, elapse)
    if (isinstance(raw, tuple) and len(raw) == 2
            and (raw[0] is None or isinstance(raw[0], list))):
        items = raw[0]
    if not items:
        return []

    out = []
    for it in items:
        if isinstance(it, (list, tuple)) and len(it) >= 3:
            out.append((it[0], it[1], float(it[2] or 0.0)))
        elif isinstance(it, (list, tuple)) and len(it) == 2:
            out.append((it[0], it[1], 0.0))
    return out


def _bbox_top_y(bbox: Sequence) -> float:
    try:
        return float(min(pt[1] for pt in bbox))
    except (TypeError, ValueError, IndexError):
        return 0.0


def _bbox_left_x(bbox: Sequence) -> float:
    try:
        return float(min(pt[0] for pt in bbox))
    except (TypeError, ValueError, IndexError):
        return 0.0


def rapidocr_text(img_path: str, engine: Any = None) -> tuple[str, float, list]:
    """OCR one image -> ``(joined_text, mean_confidence, raw_items)``.

    Text is joined in reading order (top-to-bottom, then left-to-right), which
    is quick_ocr.py's canonical behavior — downstream title guessing and
    transcript grounding both assume it. ``raw_items`` is the normalized
    ``[(bbox, text, conf), ...]`` list so callers can still compute density or
    pick a title without re-running OCR.
    """
    engine = engine if engine is not None else rapidocr_engine()
    if engine is None:
        return "", 0.0, []
    try:
        items = _normalize_ocr_result(engine(img_path))
    except Exception as e:
        print(f"  WARN: rapidocr failed on {os.path.basename(img_path)}: {e}",
              file=sys.stderr)
        return "", 0.0, []
    if not items:
        return "", 0.0, []

    ordered = sorted(items, key=lambda r: (_bbox_top_y(r[0]), _bbox_left_x(r[0])))
    text = "\n".join(r[1] for r in ordered if r[1] and r[1].strip())
    confs = [r[2] for r in items if len(r) >= 3]
    mean_conf = float(sum(confs) / len(confs)) if confs else 0.0
    return text, mean_conf, items


def laplacian_variance(img_path: str, target_width: int = 512) -> float:
    """3x3 Laplacian variance on grayscale, resized to <= target_width.

    Low variance => few edges => likely decorative / single-tone background.
    Resizing first normalizes the metric across slide resolutions (1080p vs 4K
    change raw variance roughly linearly in pixel count). Pure NumPy so no
    scipy/cv2 dependency.
    """
    import numpy as np
    from PIL import Image
    try:
        with Image.open(img_path) as img:
            img = img.convert("L")
            w, h = img.size
            if w > target_width and w > 0:
                scale = target_width / w
                img = img.resize((target_width, max(1, int(h * scale))))
            arr = np.asarray(img, dtype=np.float32)
    except Exception:
        return 0.0
    if arr.shape[0] < 3 or arr.shape[1] < 3:
        return 0.0
    # 3x3 Laplacian via shifted-array trick (center=-4, edges=+1).
    center = arr[1:-1, 1:-1]
    lap = (arr[1:-1, :-2] + arr[1:-1, 2:]
           + arr[:-2, 1:-1] + arr[2:, 1:-1]
           - 4.0 * center)
    return round(float(lap.var()), 2)


# ----------------------------------------------------------------------
# Slide tier parsing
# ----------------------------------------------------------------------

def parse_tier(val: Any, default: int = 3) -> int:
    """Parse a Stage-F ``tier`` value into an int, robustly.

    Stage F is an LLM step, so the field arrives as 1, "1", "T1", "T1 核心",
    "tier 2" — anything that reads as a tier to a human. ``int(str(v).lstrip("Tt"))``
    handled only the first three and raised ValueError on the rest, which callers
    swallowed into tier 3 = "drop this slide": a labeling wobble silently deleted
    content.

    Absent/None -> ``default`` (3, the existing "untiered" convention).
    Present but unparseable -> 1 with a warning: the slide is KEPT, because the
    reviewable failure (an extra figure in the note) beats the invisible one.
    """
    if val is None:
        return default
    if isinstance(val, bool):
        pass  # bools are ints in Python; treat as unparseable
    elif isinstance(val, (int, float)):
        return int(val)
    else:
        # First 1-9 digit anywhere in the label ("T1 核心" -> 1). A scan rather
        # than a regex so this module's import list stays untouched.
        for ch in str(val):
            if ch.isdigit() and ch != "0":
                return int(ch)
    print(f"WARNING: cannot parse tier {val!r}; treating as tier 1 (keeping the "
          "slide) — check the Stage F output", file=sys.stderr)
    return 1


# ----------------------------------------------------------------------
# Stem matching (media index <-> ASR output dirs)
# ----------------------------------------------------------------------

def match_stem(sub: str, by_stem: dict) -> Any | None:
    """Resolve an ASR subdirectory name to its media-index row.

    Exact key match first; otherwise a substring match that must be UNIQUE.
    The previous ``next(r for k, r in ... if k in sub or sub in k)`` took the
    first arbitrary hit, so ``clip1`` happily matched ``clip10`` and inherited
    the wrong capture time — every wall-clock citation derived from it was then
    off by however far apart the two clips were recorded.

    Returns None (with a warning naming the candidates) when the match is
    ambiguous or absent, so the caller can skip rather than cite a wrong clock.
    """
    if sub in by_stem:
        return by_stem[sub]
    cands = [k for k in by_stem if k in sub or sub in k]
    if len(cands) == 1:
        return by_stem[cands[0]]
    if len(cands) > 1:
        print(f"WARNING: '{sub}' matches {len(cands)} index stems ambiguously "
              f"({', '.join(sorted(cands)[:6])}) — skipping rather than guessing. "
              "Rename the ASR dir to the media stem, or pass a name map.",
              file=sys.stderr)
    return None


# ----------------------------------------------------------------------
# OCR, error-visible variant (appended by WP2, 2026-08-02)
# ----------------------------------------------------------------------

RAPIDOCR_INSTALL_HINT = (
    "install it with: pip install rapidocr_onnxruntime\n"
    "  (Stage B needs it — without OCR text every slide looks decorative to the "
    "Stage D skip gate and the run finishes 'successfully' with an empty note.)"
)


def rapidocr_text_ex(img_path: str, engine: Any = None
                     ) -> tuple[str, float, list, str | None]:
    """Like :func:`rapidocr_text` but reports *why* the text is empty.

    Returns ``(text, mean_conf, raw_items, error)``. ``error`` is None when the
    call succeeded (an empty result then genuinely means "no text on this
    image") and a short ``Type: message`` string when the OCR call raised.
    Callers need the distinction because a broken engine and a blank slide used
    to be indistinguishable downstream — both wrote ``parse_valid: true`` with
    empty text.
    """
    engine = engine if engine is not None else rapidocr_engine()
    if engine is None:
        return "", 0.0, [], "engine_unavailable"
    try:
        items = _normalize_ocr_result(engine(img_path))
    except Exception as e:  # noqa: BLE001 — any engine failure must stay visible
        return "", 0.0, [], f"{type(e).__name__}: {str(e)[:200]}"
    if not items:
        return "", 0.0, [], None

    ordered = sorted(items, key=lambda r: (_bbox_top_y(r[0]), _bbox_left_x(r[0])))
    text = "\n".join(r[1] for r in ordered if r[1] and r[1].strip())
    confs = [r[2] for r in items if len(r) >= 3]
    mean_conf = float(sum(confs) / len(confs)) if confs else 0.0
    return text, mean_conf, items, None
