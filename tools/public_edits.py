"""Text edits that turn the upstream skill files into the public edition.

The public edition has two Stage D engines: ``local`` (ollama on this machine, the
default) and ``none``. Upstream has a third, hosted one that needs a helper this repo
does not ship. Everything about it is removed here, in code and in prose, so that the
documents and the program agree on what leaves the computer.

Every edit names its anchors. A missing or repeated anchor raises EditError: the
upstream file changed shape and somebody has to look before anything is published.
After the edits, ``FORBIDDEN`` must not match anywhere in the edited file.
"""
from __future__ import annotations

import re


class EditError(RuntimeError):
    pass


def swap(old: str, new: str):
    """Replace exactly one occurrence of ``old``."""
    def f(text: str) -> str:
        if text.count(old) != 1:
            raise EditError(f"expected exactly one {old[:60]!r}, found {text.count(old)}")
        return text.replace(old, new)
    return f


def cut(start: str, end: str | None, new: str = ""):
    """Replace from ``start`` (unique, included) up to the next ``end`` (kept);
    ``end=None`` = to the end of the file."""
    def f(text: str) -> str:
        if text.count(start) != 1:
            raise EditError(f"expected exactly one {start[:60]!r}, found {text.count(start)}")
        i = text.index(start)
        j = len(text) if end is None else text.find(end, i + len(start))
        if j < 0:
            raise EditError(f"no {end[:60]!r} after {start[:60]!r}")
        return text[:i] + new + text[j:]
    return f


# Traces of the removed engine and of helpers that exist on one machine only.
FORBIDDEN = re.compile(
    r"claude[_]api|\.claude[/\\]scripts|anthropic|haiku-|claude-(?:sonnet|opus)|ENGINE_CLAUDE|"
    r"call_claude|VLM_CLAUDE|vlm-engine claude|claude engine", re.I)


VLM_SIGNALS = [
    cut("Two engines (2026-11-14):", "Renamed from ``ocr_slides.py``", '''\
Two engines:
  * ``--vlm-engine local`` (DEFAULT) — ollama minicpm-v:8b on the local GPU. If ollama
    is not reachable (or the model is not pulled) the run STOPS before the slide loop
    and names the options, instead of failing slide by slide. Slide images go to the
    server in ``OLLAMA_URL``, which is this machine unless you point it elsewhere; another
    host or a hosted ``-cloud`` model also needs ``--allow-remote-ollama``.
    Under local-only mode (``LECTURE_LOCAL_ONLY=1`` or config ``privacy.local_only``)
    an ollama on another host and ollama's hosted ``-cloud`` models are refused with
    exit 2 before any image is read.
  * ``--vlm-engine none`` — the formal "no slide vision" route for a machine without
    ollama (e.g. a student laptop). Runs NO model: every canonical slide is recorded
    as not analysed (``vlm_skip=True``, ``skip_reason="vlm_not_run"``,
    ``vlm_signals=None``) and ``slides_vlm.json`` is written so Stage E grounding and
    the notes stage still run, from OCR / PDF text only. It is never chosen
    automatically — you have to ask for it — and it is recorded in provenance as
    engine ``none``.

'''),
    cut("[--vlm-engine claude|local|none]", "[--num-ctx 4096]",
        "[--vlm-engine local|none]\n"
        "                          [--model minicpm-v:8b]\n"
        "                          "),
    swap("local engine: downscale width before", "downscale width before"),
    cut("    VLM_CLAUDE_MAX_EDGE", "\nInput:\n"),
    cut("# ----------------------------------------------------------------------\n"
        "# Claude vision engine (default since", "def mark_vlm_not_run(slide):", '''\
# ----------------------------------------------------------------------
# Engines
# ----------------------------------------------------------------------

ENGINE_LOCAL = "local"
ENGINE_NONE = "none"
SKIP_REASON_NOT_RUN = "vlm_not_run"


'''),
    swap("set up an API key or ollama and re-run without --vlm-engine none.",
         "set up ollama and re-run without --vlm-engine none."),
    cut('    "    3. Use the Claude API engine', ")\n\n\ndef ollama_preflight"),
    cut("                  engine=ENGINE_LOCAL, claude_client=None", '    """Run VLM on one slide',
        "                  engine=ENGINE_LOCAL):\n"),
    cut("skip path before this function). ``engine`` picks", "    ``ocr.vlm_engine`` / ``ocr.vlm_model`` (vlm_cache",
        "skip path before this function). The engine/model that produced the signals\n"
        "    are recorded in\n"),
    cut("    if engine == ENGINE_CLAUDE:\n        try:\n            parsed, usage",
        "    try:\n        raw = call_ollama_with_retry("),
    cut('choices=[ENGINE_CLAUDE, ENGINE_LOCAL, ENGINE_NONE]', '    parser.add_argument("--model", "-m"', '''\
choices=[ENGINE_LOCAL, ENGINE_NONE],
                        default=ENGINE_LOCAL,
                        help="local (default; ollama on this machine) or none (run no "
                             "model; slides recorded as not analysed, notes use OCR/PDF "
                             "text only — for a machine without ollama)")
'''),
    cut("    if args.concurrency < 1:", "    # ---- Engine resolution"),
    cut("    # ---- Engine resolution", "    if engine == ENGINE_LOCAL:\n        refuse_remote_ollama",
        "    engine = args.vlm_engine\n"),
    cut("    model = (None if engine == ENGINE_NONE", "    # ---- Machine-wide GPU lease",
        "    model = None if engine == ENGINE_NONE else args.model\n"
        '    print(f"[vlm_signals] engine={engine} model={model}")\n\n'),
    cut("    # Claude engine uses no GPU", "    if engine == ENGINE_LOCAL:\n        import atexit"),
    swap('    usage_total = {"input_tokens": 0, "output_tokens": 0}\n', ""),
    cut("    # Gate decisions up front, so", "    gate = {}\n",
        "    # Gate decisions up front, so the ollama check below runs only when some slide\n"
        "    # needs a call.\n"),
    cut("        acc = {}\n        t0 = time.time()", "    # Heartbeat thread runs only", '''\
        t0 = time.time()
        s, status = process_slide(
            s, slides_dir, model, args.num_ctx,
            args.connect_timeout, args.inference_timeout,
            log=log, max_retries=args.max_retries, sampling=sampling,
            engine=engine)
        return s, status, time.time() - t0

'''),
    cut("            if slide_id in futures:", "            vlm_total_s += dt",
        "            s, status, dt = _run_one(s)\n"),
    cut("    if pool is not None:", "    # Carry non-canonical through"),
    cut("    if engine == ENGINE_CLAUDE:\n        _prov_engine", "    record_provenance(args.out_dir",
        '    _network = "loopback" if _ollama_on_this_machine() else "remote"\n'),
    swap("provider=_provider,\n                      engine=_prov_engine,",
         'provider="local",\n                      engine="ollama",'),
    swap('"vlm_engine": engine, "usage": usage_total,', '"vlm_engine": engine,'),
]

VLM_CACHE = [
    swap("with the VLM (Haiku,\nbilled) is wasteful.", "with the VLM is\nwasteful."),
    cut("Engine/model key (2026-11-14):", "``apply`` / ``seed`` take optional", '''\
Engine/model key: every cache entry carries ``engine`` + ``model`` (read from the
slide's ``ocr.vlm_engine`` / ``ocr.vlm_model``; slides written before that field existed
are ``unknown``), and ``build`` dedups on (dhash, engine, model) — so readings of the
same frame by two models are two entries, never one overwriting the other.
'''),
    swap("[--engine claude|local]", "[--engine local]"),
]

COMMON = [
    swap("the cloud routes (``--engine groq``, Gemini, Stage D's Claude engine, an\n    ollama that is not on this machine)",
         "the cloud routes (``--engine groq``, Gemini, an ollama that is not on this\n    machine)"),
    cut("    * where ``~/.claude/", "    import contextlib",
        "    * where no ``gpu_lease`` module is importable (the normal case outside the\n"
        "      author's machine) it is a silent no-op.\n"
        '    """\n'),
    cut('    lease_dir = os.path.expanduser(', "    try:\n        from gpu_lease import lease"),
]

PATHS = [
    cut('"""Vendored from', "Shared path resolver", '"""'),
]

EXPORT_WEB = [
    cut("        # `20221029_", " is one real clip,", "        # `case 3 - knee, elbow, wrist.mp4`"),
]

ROUTE_INPUTS = [
    swap("transcription stays on the CPU, slide vision uses local ollama.",
         "transcription stays on the CPU, slide vision stays on local ollama (or off, with\n`--no-gpu`)."),
    cut('"internet" for a cloud API such as', "`gpu` (loads a model",
        '"internet" for a cloud API, i.e. Groq),\n'),
    cut('                "the text source). ==Never skip for speed.== Default engine = "',
        "            _cmd(v_argv), argv=v_argv",
        '                "the text source), by ollama on this machine. ==Never skip for "\n'
        '                "speed.== No ollama -> `--vlm-engine none`."),\n'),
    swap('network={None: "internet", "local": "loopback", "none": "none"}[vlm]',
         'network="none" if vlm == "none" else "loopback"'),
    swap('            gpu=vlm == "local")', '            gpu=vlm != "none")'),
    # Upstream's default engine needs no ollama, so upstream asks this in local-only mode only.
    swap("    # Stage D's default engine is the Claude API (no card, no ollama). Only local-only mode\n"
         "    # runs it on ollama, so only there does a missing ollama switch slide vision off.\n"
         "    if local_only() and not no_gpu and", "    if not no_gpu and"),
]

SKILL_MD = [
    # Upstream only: its default Stage D engine is hosted, so held slides need another engine there.
    swap("\n==Stage D's default Claude engine sends slide images too==: after a no, or with pages\n"
         "held, run Step 9 with `--vlm-engine local` or `none` (with pages held `vlm_signals.py`\n"
         "refuses the Claude engine by itself; after a `skip` it cannot know why).\n", ""),
    swap("past Stage D is `--vlm-engine none` on a machine with neither an API key nor\n   ollama:",
         "past Stage D is `--vlm-engine none` on a machine without\n   ollama:"),
    cut("6. ==Serialize all GPU work.==", "\n7. ", '''\
6. ==Serialize all GPU work.== Whisper and the VLM may not run concurrently on an
   8 GB card, and frame extraction must not run alongside transcription.'''),
    swap("makes every route that would send audio or\n"
         "   slide images out — Groq, Gemini, Stage D's default Claude engine, an ollama on\n"
         "   another host, handing slides to a model in Step 8b — exit 2 before uploading\n"
         "   anything. With it on, run Stage D with `--vlm-engine local` or `none`.",
         "makes every route that would send audio or\n"
         "   slide images out — Groq, Gemini, an ollama on another host, ollama's hosted\n"
         "   `-cloud` models, handing slides to a model in Step 8b — exit 2 before uploading anything. Stage D's default engine is\n"
         "   ollama on this machine, so slide images stay here unless you change that. ==Stage F\n"
         "   is different==: the agent writing the note reads the transcript, the slide text and\n"
         "   any slide image it opens, so all of that goes to whichever LLM runs the agent, and\n"
         "   this switch does not stop it."),
    cut('python <skill-dir>/scripts/vlm_signals.py "$OUT_DIR"                       #', "```", '''\
python <skill-dir>/scripts/vlm_signals.py "$OUT_DIR"                       # ollama minicpm-v:8b on this machine
python <skill-dir>/scripts/vlm_signals.py "$OUT_DIR" --vlm-engine none     # no ollama: OCR/PDF text only
'''),
    cut("==PHI switch: slides that show", "Semantic signals per canonical"),
    cut("Default engine = Claude vision via the API", "Output `slides_vlm.json`.",
        "Re-check the GPU first (Step 3). ollama down or the model not pulled → the run stops\n"
        "and names the options. "),
    swap("Stage D --vlm-engine local only", "Stage D"),
    cut("### Step 16 — Retrieval-corpus handoff", "### Last step"),
]

CONFIG = [
    cut("  # Step 16 — a Markdown file", "\nmodels:"),
    swap("(vlm_signals.py's\n  # default Claude engine, a remote OLLAMA_URL, ollama's hosted \"-cloud\" models) exit 2",
         "(vlm_signals.py with\n  # a remote OLLAMA_URL or one of ollama's hosted \"-cloud\" models) exit 2"),
]

PIPELINE_MD = [
    cut("==Two engines (2026-11-14).==", "| `--num-ctx` |", '''\
==Two engines.== `--vlm-engine local` (default) runs ollama on this machine. It checks
`/api/tags` first and STOPS (exit 2) naming the options when ollama is down or the model is
not pulled, instead of failing slide by slide. `--vlm-engine none` runs no model: every
canonical slide is written as not analysed (`vlm_skip=true`, `skip_reason=vlm_not_run`,
`vlm_signals=null`, provenance engine `none`) so Stage E and the notes run on OCR/PDF text
only. Explicit only — never chosen automatically. A later run with `--vlm-engine local
--resume` analyses those slides.

==What leaves the computer here:== nothing by default. Slide images go to the server in
`OLLAMA_URL` (default `127.0.0.1`), so they leave only if you point it at another host or
pick one of ollama's hosted `-cloud` models, and then only with `--allow-remote-ollama`
(without it the run exits 2 before any image is sent); local-only mode (`LECTURE_LOCAL_ONLY=1` /
config `privacy.local_only`) refuses both with exit 2 before any image is sent.

Each slide records `ocr.vlm_engine` / `ocr.vlm_model`; `batch/vlm_cache.py` keys cache
entries on (dhash, engine, model) and takes `--engine` / `--model` filters on `apply` /
`seed`.

| Flag | Default |
|---|---|
| `--vlm-engine` | `local` (or `none`) |
| `--model` / `-m` | `minicpm-v:8b` |
'''),
    cut(" (local engine only — the Claude 5 models", " |"),
]

DECISIONS_MD = [
    cut("- [Stage D on Claude vision by default]", "\n"),
    cut("\n## Stage D on Claude vision by default", None),
]


def apply(edits, forbid: bool = True):
    def f(text: str) -> str:
        for e in edits:
            text = e(text)
        m = FORBIDDEN.search(text) if forbid else None
        if m:
            line = text.count("\n", 0, m.start()) + 1
            raise EditError(f"line {line}: {m.group(0)!r} is still there after the edits")
        return text
    return f


EDITS = {
    "SKILL.md": apply(SKILL_MD),
    "config.example.yaml": apply(CONFIG),
    "reference/pipeline.md": apply(PIPELINE_MD),
    "reference/decisions.md": apply(DECISIONS_MD),
    "scripts/vlm_signals.py": apply(VLM_SIGNALS),
    "scripts/batch/vlm_cache.py": apply(VLM_CACHE),
    "scripts/_common.py": apply(COMMON),
    "scripts/_paths.py": apply(PATHS),
    "scripts/export_web.py": apply(EXPORT_WEB),
    "scripts/route_inputs.py": apply(ROUTE_INPUTS),
}
