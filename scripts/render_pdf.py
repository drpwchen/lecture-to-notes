# -*- coding: utf-8 -*-
"""Path B, first step: a PDF deck -> <out_dir>/pdf_text.json + <out_dir>/slides/page_NN.jpg.

    python render_pdf.py <deck.pdf> -o <out_dir>

Local only (PyMuPDF): no model, no network. build_slides_from_pdf.py reads the result.
Pages are rendered at 2x (~144 dpi), the scale the density / skip gates are tuned on.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import atomic_write_json, contained_path, die_on_unsafe_path  # noqa: E402
from provenance import record as record_provenance  # noqa: E402


@die_on_unsafe_path
def main():
    ap = argparse.ArgumentParser(description="PDF deck -> pdf_text.json + slides/page_NN.jpg")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out-dir", required=True, help="lecture output directory")
    args = ap.parse_args()

    try:
        import fitz
    except ImportError:
        print("ERROR: PyMuPDF is not installed. Fix with: pip install PyMuPDF", file=sys.stderr)
        return 2
    if not os.path.isfile(args.pdf):
        print(f"ERROR: no such file: {args.pdf}", file=sys.stderr)
        return 2
    try:
        doc = fitz.open(args.pdf)
        locked, n = doc.needs_pass, doc.page_count
    except Exception as e:  # noqa: BLE001 — not a PDF / damaged
        print(f"ERROR: cannot open {args.pdf} as a PDF: {e}", file=sys.stderr)
        return 2
    if locked or not n:
        print(f"ERROR: {args.pdf} " + ("is password-protected; save an unlocked copy first"
                                       if locked else "has no pages"), file=sys.stderr)
        return 2

    slides_dir = contained_path(args.out_dir, "slides")
    os.makedirs(slides_dir, exist_ok=True)
    pages = []
    for i, page in enumerate(doc, 1):
        name = f"page_{i:02d}.jpg"
        page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(os.path.join(slides_dir, name))
        pages.append({"page": i, "text": page.get_text().strip(), "image_filename": name})
    out = contained_path(args.out_dir, "pdf_text.json")
    atomic_write_json(out, pages)
    record_provenance(args.out_dir, "render_pdf", [out], [args.pdf],
                      tool="render_pdf.py", engine="pymupdf", params={"n_pages": n})

    empty = sum(not p["text"] for p in pages)
    print(f"OK {n} pages -> {out} + {slides_dir}")
    if empty * 2 > n:
        print(f"WARNING: {empty} of {n} pages have no text layer (a scan, or slides exported as "
              "pictures). The notes will know little about them: export the PDF again from "
              "PowerPoint / Keynote if you can.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
