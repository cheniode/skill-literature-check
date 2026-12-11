"""OCR for scanned PDF pages using a free OCR *model*: RapidOCR (PaddleOCR PP-OCR models run
with ONNX Runtime, Apache-2.0, CPU-only, ~15 MB of models downloaded on first use).

Install:  pip install rapidocr onnxruntime        (+ poppler-utils for pdftoppm, or `pip install pypdfium2`)

Rendering backends: pdftoppm (poppler) if on PATH, else pypdfium2.
Usage: python3 lc_ocr.py file.pdf [--pages 1,2,3]   (pages are 1-based)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lc_common  # noqa: E402,F401  (adds the skill's private venv, if any, to sys.path)

_engine = None


def available() -> tuple[bool, str]:
    try:
        import rapidocr  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError as e:
        return False, f"OCR model runtime missing ({e.name}); run: pip install rapidocr onnxruntime"
    if not shutil.which("pdftoppm"):
        try:
            import pypdfium2  # noqa: F401
        except ImportError:
            return False, "No PDF renderer: install poppler-utils (pdftoppm) or `pip install pypdfium2`"
    return True, "RapidOCR (PP-OCR ONNX models)"


def _get_engine():
    global _engine
    if _engine is None:
        import logging

        from rapidocr import RapidOCR  # type: ignore

        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        _engine = RapidOCR()
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
    return _engine


def render_pages(pdf: Path, pages0: list[int], dpi: int = 200) -> list[Path]:
    """Render 0-based page indices to PNG files; returns paths."""
    tmp = Path(tempfile.mkdtemp(prefix="litcheck_ocr_"))
    out = []
    if shutil.which("pdftoppm"):
        for i in pages0:
            stem = tmp / f"p{i + 1}"
            subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(i + 1), "-l", str(i + 1), "-png",
                            "-singlefile", str(pdf), str(stem)], check=True, capture_output=True, timeout=120)
            out.append(stem.with_suffix(".png"))
    else:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(str(pdf))
        for i in pages0:
            img = doc[i].render(scale=dpi / 72).to_pil()
            p = tmp / f"p{i + 1}.png"
            img.save(p)
            out.append(p)
    return out


def ocr_image(path: Path) -> str:
    res = _get_engine()(str(path))
    txts = list(getattr(res, "txts", None) or [])
    boxes = list(getattr(res, "boxes", None) if getattr(res, "boxes", None) is not None else [])
    if not txts:
        return ""
    items = []
    for t, b in zip(txts, boxes):
        ys = [pt[1] for pt in b]
        xs = [pt[0] for pt in b]
        items.append((min(ys), max(ys), min(xs), t))
    items.sort(key=lambda r: (r[0], r[2]))
    # group into lines by vertical overlap
    lines: list[list] = []
    for y0, y1, x0, t in items:
        if lines and y0 < (lines[-1][0][0] + lines[-1][0][1]) / 2:
            lines[-1].append((y0, y1, x0, t))
        else:
            lines.append([(y0, y1, x0, t)])
    out_lines = [" ".join(t for *_, t in sorted(ln, key=lambda r: r[2])) for ln in lines]
    # blank line where the vertical gap is large (paragraph break)
    text, prev_bottom, heights = [], None, [ln[0][1] - ln[0][0] for ln in lines]
    h = sorted(heights)[len(heights) // 2] if heights else 10
    for ln, s in zip(lines, out_lines):
        top = ln[0][0]
        if prev_bottom is not None and top - prev_bottom > 1.2 * h:
            text.append("")
        text.append(s)
        prev_bottom = max(r[1] for r in ln)
    return "\n".join(text)


def ocr_pdf_pages(pdf: str | Path, pages0: list[int]) -> list[str]:
    ok, msg = available()
    if not ok:
        raise RuntimeError(msg)
    imgs = render_pages(Path(pdf), pages0)
    try:
        return [ocr_image(p) for p in imgs]
    finally:
        for p in imgs:
            p.unlink(missing_ok=True)
        if imgs:
            shutil.rmtree(imgs[0].parent, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", help="1-based, comma-separated (default: all)")
    a = ap.parse_args(argv)
    if a.pages:
        pages0 = [int(x) - 1 for x in a.pages.split(",")]
    else:
        try:
            import pypdf  # type: ignore

            n = len(pypdf.PdfReader(a.pdf).pages)
        except ImportError:
            out = subprocess.run(["pdfinfo", a.pdf], capture_output=True, text=True).stdout
            n = int([ln.split()[-1] for ln in out.splitlines() if ln.startswith("Pages:")][0])
        pages0 = list(range(n))
    for i, t in zip(pages0, ocr_pdf_pages(a.pdf, pages0)):
        print(f"===== page {i + 1}\n{t}")


if __name__ == "__main__":
    sys.exit(main())
