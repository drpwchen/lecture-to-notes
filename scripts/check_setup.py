# -*- coding: utf-8 -*-
"""Is this computer ready? Run it once after installing, and whenever something breaks.

    python scripts/check_setup.py [--json]

Prints one line per thing the pipeline needs: what is there, what is missing and the exact
command that fixes it; then what the first run will download, how long transcription takes
on this computer, and what leaves it. It installs nothing, downloads nothing, uploads
nothing, and never prints a key.

Exit code: 0 = ready, 1 = something required is missing.
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (AUTHOR_MODEL, SKILL_DIR, cuda_status, default_model,  # noqa: E402
                     gpu_total_mb, install_hint, load_config, local_only, model_download_gb,
                     ollama_ready, python_cmd, say, venv_python)

# import name, pip name
REQUIRED = [("faster_whisper", "faster-whisper"), ("av", "av"),
            ("rapidocr_onnxruntime", "rapidocr-onnxruntime"), ("PIL", "Pillow"),
            ("numpy", "numpy"), ("fitz", "PyMuPDF"), ("imagehash", "ImageHash"),
            ("yaml", "pyyaml"), ("rapidfuzz", "rapidfuzz"), ("requests", "requests"),
            ("json_repair", "json-repair")]
OPTIONAL = [("skimage", "scikit-image"), ("pillow_heif", "pillow-heif"),
            ("send2trash", "Send2Trash"), ("opencc", "opencc-python-reimplemented")]


def missing(names):
    return [pip for mod, pip in names if importlib.util.find_spec(mod) is None]


def python_problem():
    v = sys.version_info
    if v[:2] == (3, 12):
        return None
    make = ("py -3.12 -m venv .venv" if os.name == "nt" else "python3.12 -m venv .venv")
    return say(f"現在用的是 Python {v[0]}.{v[1]}，這個工具要 3.12（其他版本裝不起來）。"
               f"安裝 Python 3.12 後重建環境：{make}",
               f"this is Python {v[0]}.{v[1]}; the tool needs 3.12 (the OCR package has no other "
               f"build). Install Python 3.12, then: {make}")


def survey():
    """-> list of {"id", "level": ok|missing|optional|info, "text"} in reading order."""
    out = []

    def add(ident, level, zh, en):
        out.append({"id": ident, "level": level, "text": say(zh, en)})

    bad_py = python_problem()
    v = venv_python()
    outside = v and os.path.normcase(os.path.abspath(sys.prefix)) != os.path.normcase(
        os.path.dirname(os.path.dirname(v)))
    if bad_py and not outside:
        out.append({"id": "python", "level": "missing", "text": bad_py})
    elif outside:
        rel = ".venv\\Scripts\\python" if os.name == "nt" else ".venv/bin/python"
        add("python", "missing",
            f"這次用的不是 .venv 裡的 Python。指令開頭改用 {rel}：{rel} scripts/check_setup.py",
            f"this is not the Python in .venv. Start commands with {rel}: {rel} scripts/check_setup.py")
    else:
        add("python", "ok", "Python 3.12", "Python 3.12")

    if out[-1]["level"] == "missing":
        return out      # everything below would describe the wrong Python
    need = missing(REQUIRED)
    if need:
        add("packages", "missing",
            f"還沒安裝的套件：{'、'.join(need)}。執行：{python_cmd()} -m pip install -r requirements.txt",
            f"packages not installed: {', '.join(need)}. Run: {python_cmd()} -m pip install -r requirements.txt")
    else:
        add("packages", "ok", "必要套件都裝好了", "required packages are installed")
    extra = missing(OPTIONAL)
    if extra:
        add("optional", "optional",
            f"建議再裝：{'、'.join(extra)}（少了投影片重複會變多、不能讀 iPhone 的 HEIC 照片）。"
            f"執行：{python_cmd()} -m pip install -r requirements-optional.txt",
            f"recommended: {', '.join(extra)} (without them: more duplicate slides, no iPhone HEIC "
            f"photos). Run: {python_cmd()} -m pip install -r requirements-optional.txt")

    for name, zh, en in (("ffmpeg", "處理影片和聲音", "reads video and audio"),
                         ("ffprobe", "量影片長度，跟 ffmpeg 一起裝", "measures recordings, comes with ffmpeg"),
                         ("pandoc", "最後產生網頁", "writes the final web page")):
        if shutil.which(name):
            add(name, "ok", f"{name}（{zh}）", f"{name} ({en})")
        else:
            add(name, "missing", f"找不到 {name}（{zh}）。{install_hint(name)}",
                f"{name} not found ({en}). {install_hint(name)}")

    try:
        cfg = load_config()
    except Exception as e:  # noqa: BLE001
        cfg = {}
        add("config", "missing", f"config.yaml 讀不進來：{e}。不確定怎麼改就把這個檔刪掉，會用預設值。",
            f"config.yaml cannot be read: {e}. If unsure, delete it: the defaults are fine.")

    on_gpu, why = cuda_status()
    model = default_model(cfg, on_gpu)
    gb = model_download_gb(model)
    size = "" if model == AUTHOR_MODEL else (
        say(f"，第一次會下載 {gb} GB", f", {gb} GB to download on first use") if gb
        else say("，已下載", ", already downloaded"))
    if on_gpu:
        add("speech", "info",
            f"語音辨識：在 NVIDIA 顯示卡上跑，模型 {model}{size}。一小時的錄音約幾分鐘到十幾分鐘。",
            f"transcription: on the NVIDIA card, model {model}{size}. An hour of recording takes "
            "minutes.")
    else:
        add("speech", "info",
            f"語音辨識：用處理器跑，模型 {model}{size}。一小時的錄音約要 30 到 90 分鐘。"
            "英文可用；中文錯字偏多，見下一行。",
            f"transcription: on the processor, model {model}{size}. An hour of recording takes "
            "roughly 30 to 90 minutes. Fine for English, many mistakes on Mandarin: see the next line.")
        if gpu_total_mb():
            add("card", "optional", why, why)
    if local_only():
        add("groq", "info", "「只在本機」已打開：錄音和投影片圖片不會送出這台電腦。",
            "local-only mode is on: recordings and slide images do not leave this computer.")
    else:
        has_key = (os.environ.get("GROQ_API_KEY") or "").strip().startswith("gsk_")
        add("groq", "ok" if has_key else "optional",
            "已設定 Groq 金鑰。有金鑰不會自動上傳：route_inputs.py 加 --asr groq（或它問你時答 y）才會用 Groq；有病人資料的錄音不要用" if has_key else
            "沒有 Groq 金鑰（可以不設）。免費申請：https://console.groq.com/keys 。有了它，沒顯示卡也能幾分鐘"
            "轉完、中文準很多，但錄音會上傳；有病人資料的錄音不要用。",
            "a Groq key is set. The key alone uploads nothing: Groq is used only if you give route_inputs.py "
            "--asr groq (or answer y when it asks); never for recordings with patient information" if has_key else
            "no Groq key (not required). Free at https://console.groq.com/keys : an hour in minutes "
            "without a graphics card and far better Mandarin, but the audio is uploaded; never for "
            "recordings with patient information.")

    installed, pulled = ollama_ready()
    if pulled and on_gpu:
        add("ollama", "ok", "ollama 看圖模型（說明投影片上的圖）", "ollama vision model (describes slide images)")
    else:
        add("ollama", "info",
            "不使用看圖模型（可以不裝）：投影片只用上面的文字，圖由寫筆記的 AI 自己打開看。",
            "no vision model in use (not required): slides contribute their text, and the AI that "
            "writes the notes opens the pictures itself.")
    free = shutil.disk_usage(SKILL_DIR).free / 1e9
    if free < 5:        # the packages are in by now: only the model and the page are still to come
        add("disk", "missing" if free < 2 else "optional",
            f"硬碟只剩 {free:.1f} GB，長一點的課可能不夠用，建議留 5 GB。",
            f"only {free:.1f} GB of disk left; a long lecture may not fit. Keep 5 GB free.")
    return out


MARK = {"ok": "[OK]", "missing": "[!!]", "optional": "[--]", "info": "[ i]"}


def main():
    ap = argparse.ArgumentParser(description="Check whether this computer is ready to run the pipeline.")
    ap.add_argument("--json", action="store_true", help="machine-readable result")
    args = ap.parse_args()
    rows = survey()
    todo = [r for r in rows if r["level"] == "missing"]
    if args.json:
        print(json.dumps({"ready": not todo, "checks": rows}, ensure_ascii=False, indent=2))
        return 1 if todo else 0
    print(say("檢查這台電腦（只看，不安裝也不下載）\n", "Checking this computer (looks only; installs and downloads nothing)\n"))
    for r in rows:
        print(f"  {MARK[r['level']]} {r['text']}")
    print()
    if todo:
        print(say(f"還差 {len(todo)} 項，照上面 [!!] 的說明做完，再跑一次這個檢查。",
                  f"{len(todo)} thing(s) left: do what the [!!] lines say, then run this check again."))
        return 1
    print(say("可以開始了。[--] 是可以不做的。", "Ready. The [--] lines are optional."))
    print(say("會離開這台電腦的：寫筆記時，逐字稿和投影片會交給你用的 AI（例如 Claude）；錄音本身留在這裡，除非你選 Groq。",
              "What leaves this computer: when the notes are written, the transcript and slides go to the AI "
              "you use (Claude, for example). The recording stays here unless you choose Groq."))
    print(say(f"下一步：{python_cmd()} scripts/route_inputs.py <放素材的資料夾>",
              f"Next: {python_cmd()} scripts/route_inputs.py <folder with your material>"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
