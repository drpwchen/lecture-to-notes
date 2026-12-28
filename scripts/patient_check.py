# -*- coding: utf-8 -*-
"""Patient data check: which slides or pages look as if they came from a patient's record?

    python patient_check.py <lecture_dir | file.pdf>

Run it before any slide, handout page or scan is shown to an AI (slide_check.py runs it itself).
It runs on this computer, sends nothing, and prints page numbers and the kind of thing found,
never the text itself. For a lecture folder it searches the text already read from the slides
(OCR / PDF text); for a PDF, the PDF's own text. There is no exception for any kind of file.

Pages without text cannot be checked; for them, and for the pages with a finding, a page of
thumbnails is written that the USER opens (<folder>/_patient_check/look_yourself.html). An agent
must not open it.

It always misses some: handwriting, faces, names on a screenshot without a label, a case told in
full sentences, anything the OCR did not read. "Nothing found" is not a clearance.

Exit code: 0 nothing found on any page, 1 something found or some pages could not be checked,
2 not done.
"""
import argparse
import html
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import contained_path, die_on_unsafe_path  # noqa: E402

THUMB_EDGE = 900      # px, large enough to recognise a form or a face
NO_TEXT = "no text"
MISSES = ("This check always misses some: handwriting, faces, names without a label, cases told in full sentences, "
          "text the OCR did not read. If the material comes from a hospital system, or you are not sure, do not send "
          "it. · 自動檢查一定會漏（手寫、臉、沒有標題的名字、寫成故事的病例、OCR 沒讀到的字）。"
          "來自醫院系統或不確定的檔案，不要送出。")

# Looked for in text whose full-width forms are already plain ones. No \b: it does not hold between a Chinese
# character and a letter or digit. Simplified characters are included because OCR engines emit them now and then.
KINDS = {
    "chart number": r"病[歷历](?:號|号|編號|编号)|(?<![A-Za-z])MRN(?![A-Za-z])|Medical Record (?:No|Num)"
                    r"|(?<![A-Za-z])Chart (?:No\b|Number)",
    "ID number": r"身[分份][證证](?:字號|字号|號|号|統一編號)|健保卡[號号]"
                 r"|(?<![A-Za-z0-9])[A-Z][1289A-D]\d{8}(?!\d)",
    "date of birth": r"出生(?:日期|年月日)|生日\s*:|(?<![A-Za-z])DOB(?![A-Za-z])|Date of Birth|Birth ?date\s*:",
    "name field": r"姓名\s*:|(?:病人|患者|個案|个案)\s*:\s*[\u4e00-\u9fff]{2,4}(?![\u4e00-\u9fff])"
                  r"|(?:Patient|Pt)(?:'s)? ?Name\s*:?",
    "phone number": r"(?<!\d)09\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)"
                    r"|(?:聯絡|联络|住家|病人|家屬|家属)?(?:電話|电话|手機|手机)\s*:\s*[\d(+]",
}
KINDS = {k: re.compile(v, 0 if k == "ID number" else re.I) for k, v in KINDS.items()}


def kinds_in(text: str) -> list:
    text = unicodedata.normalize("NFKC", text)
    return [k for k, rx in KINDS.items() if rx.search(text)]


def too_little(text: str) -> bool:
    return len(re.sub(r"\s", "", text)) < 20


def load_slides(lecture_dir: str) -> list:
    """The canonical slides of a lecture folder, in order: {"id", "path", "text", "slide"}; `slide` is the
    record inside the list that comes with each entry as "all" (to write it back)."""
    with open(contained_path(lecture_dir, "slides_dedup.json"), encoding="utf-8") as fh:
        records = json.load(fh)
    slides_dir = contained_path(lecture_dir, "slides")
    out, seen = [], set()
    for s in records:
        if not (s.get("dedup") or {}).get("is_canonical", True):
            continue
        sid = int(s["slide_id"])
        if sid in seen:
            raise ValueError(f"slides_dedup.json names slide {sid} twice")
        seen.add(sid)
        out.append({"id": sid, "path": contained_path(slides_dir, s["filename"], what="slide image"),
                    "slide": s, "all": records})
    return sorted(out, key=lambda x: x["id"])


def searched_text(slide: dict) -> str:
    """Everything any stage has read on this slide. Two engines miss different things."""
    ocr = slide.get("ocr") or {}
    before = ocr.get("before_check") or {}
    return "\n".join(str(v) for v in (ocr.get("clean_text"), ocr.get("quick_text"), before.get("clean_text"),
                                      before.get("quick_text")) if v)


def open_image(path: str):
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def is_blank(image) -> bool:
    """One even colour, nothing on it."""
    low, high = image.convert("L").getextrema()
    return high - low < 16


def finding(text: str, image) -> list:
    """The kinds found in the text of one page; [NO_TEXT] when there is nothing to search on a page
    that is not blank; [] when nothing was found. `image` is a function that gives the page's image."""
    kinds = kinds_in(text)
    if kinds:
        return kinds
    return [NO_TEXT] if too_little(text) and not is_blank(image()) else []


def show(pages) -> str:
    """[3, 10, 11, 12] -> '3, 10-12'"""
    runs = []
    for p in sorted(pages):
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs) or "none"


def report(found: dict) -> str:
    unread = [n for n, k in found.items() if k == [NO_TEXT]]
    lines = [f"page {n}: looks like {', '.join(k)}" for n, k in sorted(found.items()) if k != [NO_TEXT]]
    if unread:
        lines.append(f"not checked, no text on them: {show(unread)}")
    return "\n".join(lines or ["nothing found"])


def thumbnails(images: dict, folder: str, name: str) -> str:
    """`images`: {page number: function that gives its image}. Returns the page the user opens."""
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):
        if re.fullmatch(r"page_\d+\.jpg", f):
            os.remove(os.path.join(folder, f))
    rows = []
    for n, image in sorted(images.items()):
        picture = image()
        picture.thumbnail((THUMB_EDGE, THUMB_EDGE))
        picture.save(os.path.join(folder, f"page_{n:04d}.jpg"), quality=85)
        rows.append(f'<figure><img loading="lazy" src="page_{n:04d}.jpg" alt=""><figcaption>{n}</figcaption></figure>')
    out = os.path.join(folder, "look_yourself.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write('<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>請自己看 · Look yourself</title>'
                 "<style>body{font:16px sans-serif;margin:24px}figure{display:inline-block;margin:8px;width:30%;"
                 "min-width:280px}img{width:100%;border:1px solid #888}figcaption{text-align:center}</style>"
                 f"<h1>{html.escape(name)}</h1><p>這些頁有沒有病人的資料？把有的頁碼告訴 AI，不要叫 AI 打開這一頁。<br>"
                 "Does any of these pages show patient data? Tell your AI agent the page numbers; do not let it "
                 "open this file.</p>" + "".join(rows))
    return out


def _pdf_pages(path: str) -> dict:
    """{page number: (text, function that gives its image)}"""
    import fitz
    from PIL import Image
    doc = fitz.open(path)
    if not doc.is_pdf or doc.needs_pass or not doc.page_count:
        raise ValueError("not a PDF that can be read without a password")

    def image(page):
        def make():
            zoom = THUMB_EDGE / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return make

    return {n: (page.get_text(), image(page)) for n, page in enumerate(doc, 1)}


@die_on_unsafe_path
def main():
    for stream in (sys.stdout, sys.stderr):
        if getattr(stream, "errors", None) == "strict" and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Which slides or pages look like patient data? Runs on this computer, "
                                             "prints page numbers only")
    ap.add_argument("material", help="a lecture folder (with slides_dedup.json) or a PDF")
    a = ap.parse_args()
    target = os.path.abspath(a.material)
    try:
        if os.path.isdir(target):
            folder = os.path.join(target, "_patient_check")
            pages = {s["id"]: (searched_text(s["slide"]), lambda p=s["path"]: open_image(p))
                     for s in load_slides(target)}
        else:
            folder = os.path.join(os.path.dirname(target), "_patient_check")
            pages = _pdf_pages(target)
        found = {n: k for n, (text, image) in pages.items() if (k := finding(text, image))}
        print(f"{len(pages)} pages, checked on this computer, nothing was sent")
        print(report(found))
        if found:
            where = thumbnails({n: pages[n][1] for n in found}, folder, os.path.basename(target))
            print(f"for the user to open, not for an agent: {where}")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as e:
        # the reason may quote a line of the data file, so only its kind is printed
        print(f"[STOP] cannot check {target}: {type(e).__name__}")
        sys.exit(2)
    print(MISSES)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
