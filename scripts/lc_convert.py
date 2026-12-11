"""Convert a manuscript (.docx, .tex, .pdf, .md, .txt) into a normalised JSON document.

Output structure (dict):
  source, format,
  body:        [{text, loc}]                  paragraphs before the reference section
  references:  [{raw, loc, italic: [str], hanging_indent: bool|None}]
  bib:         {key: {type, fields}}          LaTeX only (from .bib or thebibliography)
  latex:       {cite_commands: [...], bib_style: str|None, uses_biblatex_apa: bool}  LaTeX only
  pages:       [str]                          PDF only: text per physical page
  warnings:    [str]

Usage: python3 lc_convert.py MANUSCRIPT [-o out.json]
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import write_json  # noqa: E402

REF_HEADING = re.compile(
    r"^\s*(?:\d+\.?\s*)?(references?|reference list|bibliography|works cited|literature cited|"
    r"cited literature|literatur|literaturverzeichnis|quellenverzeichnis|sources)\s*:?\s*$",
    re.I,
)
END_HEADING = re.compile(
    r"^\s*(?:\d+\.?\s*)?(appendi(x|ces)\b.*|tables?|figures?( captions)?|figure legends|footnotes|"
    r"author note|supplementary (material|information).*|acknowledge?ments?|anhang.*|"
    r"credit authorship contribution statement|declaration of (competing )?interests?|conflicts? of interest|"
    r"data availability( statement)?|funding|author contributions|ethics statement|notes on contributors)\s*:?\s*$",
    re.I,
)

# A line that starts a new reference entry (APA-like author or group author, or numbered)
ENTRY_START = re.compile(
    r"^\s*(?:"
    r"\[\d+\]|\d{1,3}\.\s+(?=[A-Z])"  # numbered: [1] or 1.
    r"|[A-Z\u00C0-\u024F][\w\u00C0-\u024F'’\-]*(?:\s+(?:[a-z]{1,3}\s+)?[A-Z\u00C0-\u024F][\w\u00C0-\u024F'’\-]*)*,\s+(?:[A-Z\u00C0-\u024F]\.[\s\-]?)+"  # Surname, A. B.
    r"|(?:van|von|de|del|der|da|di|le|la)\s+[A-Z][\w'’\-]+,\s+(?:[A-Z]\.[\s\-]?)+"  # particles
    r"|[A-Z][\w&,'’\- ]{2,120}?\.\s+\((?:\d{4}[a-z]?|n\.d\.|in press)"  # Group Author. (2020)
    r")"
)
YEAR_PAREN = re.compile(r"\((?:\d{4}[a-z]?|n\.d\.|in press)(?:,[^)]*)?\)", re.I)


# =========================================================================== DOCX

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _flag_on(el) -> bool:
    if el is None:
        return False
    v = el.get(W + "val")
    return v not in ("0", "false", "none")


def _docx_paragraphs(xml_bytes: bytes, styles: dict):
    root = ET.fromstring(xml_bytes)
    out = []
    for p in root.iter(W + "p"):
        texts, italics = [], []
        cur_it = []
        for node in p.iter():
            if node.tag == W + "r":
                rpr = node.find(W + "rPr")
                is_it = rpr is not None and (_flag_on(rpr.find(W + "i")) or _flag_on(rpr.find(W + "iCs")))
                run_text = ""
                for c in node:
                    if c.tag == W + "t":
                        run_text += c.text or ""
                    elif c.tag == W + "tab":
                        run_text += "\t"
                    elif c.tag in (W + "br", W + "cr"):
                        run_text += " "
                texts.append(run_text)
                if is_it and run_text:
                    cur_it.append(run_text)
                elif run_text.strip() and cur_it:
                    italics.append("".join(cur_it))
                    cur_it = []
        if cur_it:
            italics.append("".join(cur_it))
        text = "".join(texts)
        ppr = p.find(W + "pPr")
        style = None
        hanging = None
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            if ps is not None:
                style = styles.get(ps.get(W + "val"), ps.get(W + "val"))
            ind = ppr.find(W + "ind")
            if ind is not None:
                hanging = bool(ind.get(W + "hanging")) and ind.get(W + "hanging") not in ("0",)
        if style and hanging is None:
            hanging = styles.get("__hanging__" + style)
        out.append({"text": text, "italic": [s.strip() for s in italics if s.strip()],
                    "style": style or "", "hanging_indent": hanging})
    return out


def _docx_styles(z: zipfile.ZipFile) -> dict:
    styles = {}
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return styles
    for st in root.iter(W + "style"):
        sid = st.get(W + "styleId")
        name_el = st.find(W + "name")
        name = name_el.get(W + "val") if name_el is not None else sid
        styles[sid] = name
        ind = st.find(f"{W}pPr/{W}ind")
        if ind is not None and ind.get(W + "hanging"):
            styles["__hanging__" + name] = True
    return styles


def convert_docx(path: Path) -> dict:
    doc = _empty(path, "docx")
    with zipfile.ZipFile(path) as z:
        styles = _docx_styles(z)
        paras = _docx_paragraphs(z.read("word/document.xml"), styles)
        foot = []
        for part in ("word/footnotes.xml", "word/endnotes.xml"):
            if part in z.namelist():
                foot += [p for p in _docx_paragraphs(z.read(part), styles) if p["text"].strip()]
    for i, p in enumerate(paras):
        p["loc"] = f"para {i + 1}"
        p["is_heading"] = p["style"].lower().startswith(("heading", "title", "überschrift"))
    _split_body_refs(doc, paras)
    for j, p in enumerate(foot):
        doc["body"].append({"text": p["text"], "loc": f"footnote {j + 1}"})
    # Zotero/EndNote bibliography fields put each entry in its own paragraph -> already split.
    _maybe_resplit_refs(doc)
    return doc


# =========================================================================== ODT (OpenDocument text)
ODF_NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
}
_T = "{%s}" % ODF_NS["text"]
_O = "{%s}" % ODF_NS["office"]
_S = "{%s}" % ODF_NS["style"]
_FO = "{%s}" % ODF_NS["fo"]
ODT_MIME = b"application/vnd.oasis.opendocument.text"


def is_odt(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return z.read("mimetype").strip() == ODT_MIME
    except (KeyError, zipfile.BadZipFile, OSError):
        return False


def _odf_styles(z: zipfile.ZipFile) -> dict:
    """style name -> {italic, hanging, display, parent} from styles.xml and the automatic styles in content.xml."""
    st = {}
    for part in ("styles.xml", "content.xml"):
        try:
            root = ET.fromstring(z.read(part))
        except KeyError:
            continue
        for el in root.iter(_S + "style"):
            name = el.get(_S + "name")
            tp = el.find(_S + "text-properties")
            pp = el.find(_S + "paragraph-properties")
            it = None if tp is None or tp.get(_FO + "font-style") is None else tp.get(_FO + "font-style") == "italic"
            hang = None
            if pp is not None and pp.get(_FO + "text-indent"):
                m = re.match(r"\s*(-?[\d.]+)", pp.get(_FO + "text-indent"))
                hang = bool(m and float(m.group(1)) < 0)
            st[name] = {"italic": it, "hanging": hang, "display": el.get(_S + "display-name") or name,
                        "parent": el.get(_S + "parent-style-name")}
    return st


def _odf_attr(st: dict, name: str | None, key: str):
    seen = 0
    while name and name in st and seen < 10:
        v = st[name][key]
        if v is not None:
            return v
        name = st[name]["parent"]
        seen += 1
    return None


def _odf_display(st: dict, name: str | None) -> str:
    """Name of the first named (non-automatic) style, e.g. 'Heading 1' for an automatic style P3."""
    seen = 0
    while name and name in st and seen < 10:
        d = st[name]["display"]
        if not re.fullmatch(r"[PT]\d+", d):
            return d
        name = st[name]["parent"]
        seen += 1
    return name or ""


def _odf_text(el, st: dict, italic: bool, pieces: list, notes: list):
    """Text of a paragraph element: (text, italic) pieces; footnote bodies go to `notes`."""
    def add(t, it):
        if t:
            pieces.append((re.sub(r"[ \t\r\n]+", " ", t), it))
    add(el.text, italic)
    for ch in el:
        tag = ch.tag
        if tag == _T + "s":
            pieces.append((" " * int(ch.get(_T + "c") or 1), italic))
        elif tag == _T + "tab":
            pieces.append(("\t", italic))
        elif tag == _T + "line-break":
            pieces.append((" ", italic))
        elif tag == _T + "note":
            body = ch.find(_T + "note-body")
            if body is not None:
                for np_ in body.iter():
                    if np_.tag in (_T + "p", _T + "h"):
                        pp_ = []
                        _odf_text(np_, st, False, pp_, notes)
                        t = "".join(x for x, _ in pp_).strip()
                        if t:
                            notes.append(t)
        elif tag in (_O + "annotation", _O + "annotation-end", _T + "tracked-changes", _T + "change",
                     _T + "change-start", _T + "change-end", _T + "bookmark", _T + "bookmark-start",
                     _T + "bookmark-end", _T + "soft-page-break", _T + "sequence-decls"):
            pass
        else:
            it = _odf_attr(st, ch.get(_T + "style-name"), "italic")
            _odf_text(ch, st, italic if it is None else it, pieces, notes)
        add(ch.tail, italic)


def _odt_paragraphs(path: Path):
    with zipfile.ZipFile(path) as z:
        st = _odf_styles(z)
        root = ET.fromstring(z.read("content.xml"))
    body = root.find(f"{_O}body/{_O}text")
    paras, notes = [], []

    def walk(el):
        for ch in el:
            if ch.tag in (_T + "p", _T + "h"):
                sname = ch.get(_T + "style-name")
                pieces = []
                _odf_text(ch, st, bool(_odf_attr(st, sname, "italic")), pieces, notes)
                text = "".join(t for t, _ in pieces)
                italics, cur = [], []
                for t, it in pieces:
                    if it and t:
                        cur.append(t)
                    elif t.strip() and cur:
                        italics.append("".join(cur))
                        cur = []
                if cur:
                    italics.append("".join(cur))
                disp = _odf_display(st, sname)
                paras.append({"text": text, "italic": [x.strip() for x in italics if x.strip()], "style": disp,
                              "hanging_indent": _odf_attr(st, sname, "hanging"),
                              "is_heading": ch.tag == _T + "h" or disp.lower().startswith(("heading", "title", "überschrift"))})
            elif ch.tag in (_T + "tracked-changes", _O + "annotation", _T + "sequence-decls"):
                continue
            else:
                walk(ch)
    if body is not None:
        walk(body)
    return paras, notes


def convert_odt_native(path: Path) -> dict:
    """OpenDocument text read directly (standard library only)."""
    doc = _empty(path, "odt")
    paras, notes = _odt_paragraphs(path)
    for i, p in enumerate(paras):
        p["loc"] = f"para {i + 1}"
    doc["odt_paras"] = [{"text": p["text"], "heading": p["is_heading"], "hanging": bool(p["hanging_indent"])} for p in paras]
    _split_body_refs(doc, paras)
    for j, t in enumerate(notes):
        doc["body"].append({"text": t, "loc": f"footnote {j + 1}"})
    _maybe_resplit_refs(doc)
    return doc


def convert_odt(path: Path) -> dict:
    """With LibreOffice: convert to Word and read that, so the annotated copy can be written as Word (comments,
    tracked changes) and converted back to .odt. Without it: read the .odt directly."""
    import hashlib

    from lc_common import home_dir, office_binary, office_convert

    if office_binary():
        h = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
        work = home_dir() / "odt" / h
        try:
            dx = work / (path.stem + ".docx")
            if not dx.exists():
                dx = office_convert(path, "docx", work)
            doc = convert_docx(dx)
            doc.update(format="odt", source=str(path), via_docx=str(dx))
            return doc
        except RuntimeError as e:
            doc = convert_odt_native(path)
            doc["warnings"].append(f"{e}; read the .odt directly, so the annotated copy will be Word (.docx).")
            return doc
    doc = convert_odt_native(path)
    doc["warnings"].append("LibreOffice is not installed: the annotated copy will be Word (.docx), not .odt.")
    return doc


# =========================================================================== plain text / markdown


def _paras_from_text(text: str, loc_prefix: str = "para"):
    paras = []
    blocks = re.split(r"\n\s*\n", text)
    for i, b in enumerate(blocks):
        lines = [ln.rstrip() for ln in b.strip("\n").split("\n")]
        if not any(ln.strip() for ln in lines):
            continue
        heading = None
        first = lines[0].strip()
        md = re.match(r"^#{1,6}\s+(.*)$", first)
        if md:
            heading = md.group(1).strip()
        elif len(lines) == 1 and (REF_HEADING.match(first) or END_HEADING.match(first)):
            heading = first
        if heading is not None:
            paras.append({"text": heading, "is_heading": True, "loc": f"{loc_prefix} {i + 1}",
                          "italic": [], "hanging_indent": None})
            rest = lines[1:]
            if not rest:
                continue
            lines = rest
        # a numbered or bulleted list without blank lines between items ('[1] ...\n[2] ...'): one paragraph per item
        item = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.|[-*+])\s+\S")
        if len(lines) >= 2 and item.match(lines[0]) and sum(1 for ln in lines if item.match(ln)) >= 2:
            groups = []
            for ln in lines:
                if item.match(ln) or not groups:
                    groups.append([ln])
                else:
                    groups[-1].append(ln)
            chunks = ["\n".join(g) for g in groups]
        else:
            chunks = ["\n".join(lines)]
        for t in chunks:
            paras.append({"text": t, "is_heading": False, "loc": f"{loc_prefix} {i + 1}",
                          "italic": re.findall(r"(?<![*\w])[*_]([^*_\n]+)[*_](?![*\w])", t),
                          "hanging_indent": None})
    return paras


def convert_text(path: Path, fmt: str) -> dict:
    doc = _empty(path, fmt)
    paras = _paras_from_text(path.read_text(encoding="utf-8", errors="replace"))
    _split_body_refs(doc, paras)
    _maybe_resplit_refs(doc)
    # markdown emphasis markers are not part of the reference text
    for r in doc["references"]:
        r["raw"] = re.sub(r"(?<![*\w])[*_]([^*_\n]+)[*_](?![*\w])", r"\1", r["raw"])
    for b in doc["body"]:
        b["text"] = re.sub(r"(?<![*\w])[*_]([^*_\n]+)[*_](?![*\w])", r"\1", b["text"])
    return doc


# =========================================================================== PDF


def _bbox_pages(path: Path, max_pages: int | None = None) -> list[str] | None:
    """Page texts in column-aware reading order, from `pdftotext -bbox-layout` block coordinates.

    pdftotext's default reading order sometimes interleaves the columns of two-column pages (e.g. the right
    column of a reference list printed before the 'References' heading in the left column). Here, on a page
    with two text columns, the blocks between full-width blocks are emitted left column first, then right.
    Blocks are separated by blank lines (paragraph boundaries)."""
    import html as _html

    cmd = ["pdftotext", "-bbox-layout", "-enc", "UTF-8"] + (["-l", str(max_pages)] if max_pages else []) + [str(path), "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=300, check=True).stdout.decode("utf-8", "replace")
    except (subprocess.SubprocessError, OSError):
        return None
    pages = []
    for pm in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', out, re.S):
        W = float(pm.group(1))
        blocks = []
        for bm in re.finditer(r'<block xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</block>', pm.group(3), re.S):
            lines = []
            for lm in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', bm.group(5), re.S):
                ws = [(float(a), float(b), float(c), float(d), _html.unescape(w)) for a, b, c, d, w in re.findall(
                    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', lm.group(5), re.S)]
                if ws:
                    hs = sorted(w[3] - w[1] for w in ws)
                    mh = hs[len(hs) // 2]
                    base = sorted(w[3] for w in ws)[len(ws) // 2]
                    sup = []
                    for k, (a, b, c, d, t) in enumerate(ws):
                        prevw = ws[k - 1][4] if k else ""
                        is_sup = (re.fullmatch(r"\d{1,3}(?:[,–\-]\d{1,3})*", t) and (d - b) < 0.8 * mh
                                  and d < base - 0.15 * mh and len(re.sub(r"\W", "", prevw)) >= 2
                                  and (not prevw.endswith(")") or len(re.findall(r"[^\W\d_]", prevw)) >= 4)
                                  and (not re.search(r"\d\W*$", prevw) or re.search(r"[^\W\d_]", prevw)
                                       or re.search(r"(?<!\d)\d{4}\W*$", prevw)))  # not χ², R², (x)², 10³
                        sup.append((a, b, c, d, f"[{t}]" if is_sup else t))
                    ws = sup  # superscript citation numbers -> [n]
                    txt = ws[0][4]
                    for prev, w in zip(ws, ws[1:]):
                        gap = w[0] - prev[2]
                        txt += ("" if gap < 0.12 * max(1.0, w[3] - w[1]) else " ") + w[4]
                    lines.append((float(lm.group(1)), float(lm.group(2)), float(lm.group(3)), txt))
            if lines:
                blocks.append([float(bm.group(1)), float(bm.group(2)), float(bm.group(3)), float(bm.group(4)), lines])
        # split blocks that pdftotext merged across the gutter (every line narrow, lines on both sides)
        def side(x0, x1):
            return "L" if x1 <= W * 0.56 else ("R" if x0 >= W * 0.44 else "F")
        nb = []
        for b in blocks:
            sides = {side(l[0], l[2]) for l in b[4]}
            if side(b[0], b[2]) == "F" and sides == {"L", "R"}:
                for sd in ("L", "R"):
                    ls = [l for l in b[4] if side(l[0], l[2]) == sd]
                    nb.append([min(l[0] for l in ls), min(l[1] for l in ls), max(l[2] for l in ls), max(l[1] for l in ls), ls])
            else:
                nb.append(b)
        blocks = nb
        # running headers/footers: emitted first/last so that the running-line filter sees them
        H = float(pm.group(2))
        head = sorted([b for b in blocks if b[3] < H * 0.085 and len(b[4]) <= 2], key=lambda b: (b[1], b[0]))
        foot = sorted([b for b in blocks if b[1] > H * 0.90 and len(b[4]) <= 3 and b not in head], key=lambda b: (b[1], b[0]))
        blocks = [b for b in blocks if b not in head and b not in foot]
        n_l = sum(1 for b in blocks if side(b[0], b[2]) == "L" and len(b[4]) >= 2)
        n_r = sum(1 for b in blocks if side(b[0], b[2]) == "R" and len(b[4]) >= 2)
        two_col = n_l >= 1 and n_r >= 1 and n_l + n_r >= 3
        ordered = []
        if not two_col:
            ordered = sorted(blocks, key=lambda b: (round(b[1]), b[0]))
        else:
            blocks.sort(key=lambda b: b[1])
            band: list = []

            def flush_band():
                ordered.extend(sorted([b for b in band if side(b[0], b[2]) != "R"], key=lambda b: b[1]))
                ordered.extend(sorted([b for b in band if side(b[0], b[2]) == "R"], key=lambda b: b[1]))
                band.clear()
            for b in blocks:
                if side(b[0], b[2]) == "F" and len(b[4]) >= 1 and (b[2] - b[0]) > W * 0.6:
                    flush_band()
                    ordered.append(b)
                else:
                    band.append(b)
            flush_band()
        # a block that is only a short number inside the text flow (footnote mark, page number, table cell) is not text
        ordered = [b for b in ordered if not (len(b[4]) == 1 and re.fullmatch(r"\d{1,3}", b[4][0][3].strip()))]
        ordered = head + ordered + foot
        pages.append("\n\n".join("\n".join(l[3] for l in b[4]) for b in ordered))
    return pages or None


def pdf_pages_text(path: Path, warnings: list, allow_ocr: bool = True,
                   max_pages: int | None = None) -> tuple[list[str], list[int]]:
    """Text per physical page. Uses pdftotext, else pypdf; OCRs pages without a text layer."""
    pages: list[str] = []
    if shutil.which("pdftotext") and os.environ.get("LITCHECK_PDF_ORDER", "bbox") == "bbox":
        pages = _bbox_pages(path, max_pages) or []
    if not pages and shutil.which("pdftotext"):
        try:
            cmd = ["pdftotext", "-enc", "UTF-8"] + (["-l", str(max_pages)] if max_pages else []) + [str(path), "-"]
            out = subprocess.run(cmd, capture_output=True,
                                 timeout=300, check=True).stdout.decode("utf-8", "replace")
            pages = out.split("\f")
            if pages and not pages[-1].strip():
                pages = pages[:-1]
        except (subprocess.SubprocessError, OSError) as e:
            warnings.append(f"pdftotext failed ({e}); trying pypdf")
    if not pages:
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(str(path))
            pages = [(pg.extract_text() or "") for pg in list(reader.pages)[:max_pages or None]]
        except ImportError:
            warnings.append("No PDF text extractor available (install poppler-utils or `pip install pypdf`).")
        except Exception as e:  # noqa: BLE001
            warnings.append(f"pypdf failed: {e}")
    # zero-width spaces/joiners and soft hyphens (Springer PDFs put U+200B inside every URL)
    pages = [re.sub("[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", t) for t in pages]
    ocr_pages = []
    empty = [i for i, t in enumerate(pages) if len(t.strip()) < 40]
    if not pages:
        try:
            import pypdf  # type: ignore  # noqa: F401
        except ImportError:
            pass
    if empty and allow_ocr:
        try:
            from lc_ocr import ocr_pdf_pages

            texts = ocr_pdf_pages(path, empty)
            for i, t in zip(empty, texts):
                pages[i] = t
                ocr_pages.append(i + 1)
            warnings.append(f"OCR used for {len(empty)} page(s) without a text layer: "
                            f"{', '.join(map(str, ocr_pages))}. OCR text may contain recognition errors.")
        except Exception as e:  # noqa: BLE001
            warnings.append(f"{len(empty)} page(s) have no text layer and OCR is unavailable ({e}). "
                            "Those pages were NOT checked — check them manually or install OCR support.")
    elif empty:
        warnings.append(f"{len(empty)} page(s) have no text layer; OCR disabled.")
    return pages, ocr_pages


# "Behavior Research Methods (2021) 53:2546–2562", "Studies in Second Language Acquisition (2024), 46, 946–967"
JOURNAL_HEADER = re.compile(r"^[A-Z][\w&,:’' \-]{3,90}\((?:19|20)\d\d\)[,.]?\s+\d+(?:\(\d+\))?[,:]\s*\d+(?:[–-]\d+)?\s*(?:\d+)?$"
                            r"|^[A-Z][\w& \-]{3,60}\s*\|\s*\((?:19|20)\d\d\)\s*\d+:\d+|^Vol\.?:?\.?\(\d{10}\)$")


def _mask_digits(s: str) -> str:
    return re.sub(r"\d+", "#", s)


def _strip_running_lines(pages: list[str]) -> list[list[str]]:
    """Drop page numbers and running headers/footers repeated on many pages."""
    from collections import Counter

    split = [[ln.strip() for ln in p.split("\n")] for p in pages]
    cnt = Counter()
    for lines in split:
        ne = [ln for ln in lines if ln]
        cand = {_mask_digits(x) for x in ne[:4] + ne[-4:]}
        cnt.update(cand)
    n = len(pages)
    running = {ln for ln, c in cnt.items() if n >= 4 and c >= max(3, n * 0.3) and len(re.sub(r"[#\W]", "", ln)) > 3}
    out = []
    for lines in split:
        ne = [ln for ln in lines if ln]
        edge = set(ne[:4] + ne[-4:])
        keep = [ln for ln in lines if not (ln in edge and (_mask_digits(ln) in running or JOURNAL_HEADER.match(ln)))
                and not re.fullmatch(r"\d{1,4}", ln)]
        out.append(keep)
    return out


def _dehyphen_join(lines: list[str]) -> str:
    text = ""
    for ln in lines:
        if not ln:
            text += "\n\n"
            continue
        last = text.rsplit(None, 1)[-1] if text.strip() else ""
        if (re.search(r"(https?:|doi\.org|10\.\d{4,9}/|www\.)\S*[./\-_:=]$", last) or last in ("http:", "https:")) \
                and not STRONG_APA_START.match(ln):
            text += ln  # a URL/DOI wrapped at the line end: no space
        elif text.endswith("-") and ln[:1].islower() and not text.endswith(" -"):
            text = text[:-1] + ln
        elif text and not text.endswith("\n"):
            text += " " + ln
        else:
            text += ln
    return text


def convert_pdf(path: Path, allow_ocr: bool = True) -> dict:
    """Two reading orders are tried when pdftotext is available: column-aware (from block coordinates) and
    pdftotext's own. The one whose citations and reference entries agree better is kept: a wrong reading order
    merges or splits reference entries, which shows up as citations without entries and entries never cited."""
    forced = os.environ.get("LITCHECK_PDF_ORDER")
    if forced in ("raw", "bbox") or not shutil.which("pdftotext"):
        return _convert_pdf(path, allow_ocr, forced or "raw")
    a = _convert_pdf(path, allow_ocr, "bbox")
    if a["ocr_pages"] and len(a["ocr_pages"]) == len(a["pages"]):
        return a  # fully scanned: both orders are the same OCR text
    b = _convert_pdf(path, allow_ocr=False, order="raw")
    b["ocr_pages"], b["warnings"] = a["ocr_pages"], a["warnings"] if not b["warnings"] else b["warnings"]
    if a["ocr_pages"]:
        return a
    sa, sb = _consistency(a), _consistency(b)
    best = a if sa <= sb else b
    best["reading_order"] = "column-aware" if best is a else "pdftotext"
    return best


def _consistency(doc: dict) -> int:
    from lc_citations import extract_all
    from lc_match import match

    if not doc["references"]:
        return 10 ** 6
    cit = extract_all(_nfc(json_clone(doc)))
    if not cit["citations"]:
        return 10 ** 5
    m = match(cit, doc=doc)["summary"]
    return m["missing_reference"] + m["uncited_reference"]


def json_clone(d: dict) -> dict:
    import copy

    return copy.deepcopy(d)


def _convert_pdf(path: Path, allow_ocr: bool = True, order: str = "bbox") -> dict:
    doc = _empty(path, "pdf")
    prev = os.environ.get("LITCHECK_PDF_ORDER")
    os.environ["LITCHECK_PDF_ORDER"] = order
    try:
        pages, ocr_pages = pdf_pages_text(path, doc["warnings"], allow_ocr)
    finally:
        if prev is None:
            os.environ.pop("LITCHECK_PDF_ORDER", None)
        else:
            os.environ["LITCHECK_PDF_ORDER"] = prev
    doc["pages"] = pages
    doc["ocr_pages"] = ocr_pages
    clean = _strip_running_lines(pages)
    paras = []
    for pi, lines in enumerate(clean):
        # paragraph = run of lines separated by blank line; headings = short lines matching patterns
        block: list[str] = []

        def flush():
            if block:
                paras.append({"text": _dehyphen_join(block), "is_heading": False, "loc": f"pdf p. {pi + 1}",
                              "italic": [], "hanging_indent": None, "lines": list(block)})
                block.clear()

        for ln in lines:
            if REF_HEADING.match(ln) or END_HEADING.match(ln):
                flush()
                paras.append({"text": ln, "is_heading": True, "loc": f"pdf p. {pi + 1}",
                              "italic": [], "hanging_indent": None})
            elif not ln:
                flush()
            else:
                block.append(ln)
        flush()
    # merge paragraphs split by a page break: the last paragraph of a page that does not end a sentence
    merged: list[dict] = []
    for p in paras:
        prev = merged[-1] if merged else None
        if (prev and not p.get("is_heading") and not prev.get("is_heading") and prev["loc"] != p["loc"]
                and not re.search(r"[.?!:\"”]\s*$", prev["text"].strip())):
            merged[-1] = dict(prev, text=_dehyphen_join([prev["text"], p["text"]]),
                              lines=prev.get("lines", []) + p.get("lines", []))
        else:
            merged.append(p)
    paras = merged
    _split_body_refs(doc, paras, line_level=True)
    if not doc["references"]:
        doc["warnings"].append("No reference-list heading found in the PDF.")
    return doc


# =========================================================================== LaTeX

CITE_CMD = re.compile(
    r"\\((?:[Cc]ite[a-zA-Z]*|[Pp]arencite|[Tt]extcite|[Aa]utocite|[Ff]ootcite[a-z]*|[Ss]martcite|"
    r"[Ss]upercite|nocite|citep|citet|citealp|citealt|citeauthor|citeyear|citeyearpar))\*?"
    r"\s*(?:\[([^\]]*)\])?\s*(?:\[([^\]]*)\])?\s*\{([^}]*)\}"
)


def _strip_tex_comments(s: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", s)


def _expand_inputs(path: Path, seen: set | None = None) -> str:
    seen = seen or set()
    if path in seen:
        return ""
    seen.add(path)
    text = _strip_tex_comments(path.read_text(encoding="utf-8", errors="replace"))

    def repl(m):
        name = m.group(2).strip()
        p = (path.parent / name)
        if not p.suffix:
            p = p.with_suffix(".tex")
        return _expand_inputs(p, seen) if p.exists() else ""

    return re.sub(r"\\(input|include|subfile)\{([^}]+)\}", repl, text)


def parse_bibtex(text: str) -> dict:
    """Minimal but robust BibTeX parser (nested braces, quotes, concatenation, @string)."""
    entries, strings = {}, {}
    i = 0
    while True:
        m = re.compile(r"@(\w+)\s*([{(])", re.S).search(text, i)
        if not m:
            break
        etype = m.group(1).lower()
        j = m.end()
        depth, k = 1, j
        while k < len(text) and depth:
            if text[k] in "{(":
                depth += 1
            elif text[k] in "})":
                depth -= 1
            k += 1
        body = text[j:k - 1]
        i = k
        if etype in ("comment", "preamble"):
            continue
        if etype == "string":
            mm = re.match(r"\s*(\w+)\s*=\s*[{\"](.*)[}\"]\s*$", body, re.S)
            if mm:
                strings[mm.group(1).lower()] = mm.group(2)
            continue
        key, _, rest = body.partition(",")
        fields = {}
        p = 0
        while p < len(rest):
            fm = re.compile(r"\s*([\w\-:]+)\s*=\s*", re.S).match(rest, p)
            if not fm:
                break
            name = fm.group(1).lower()
            p = fm.end()
            val = ""
            while p < len(rest):
                c = rest[p]
                if c == "{":
                    d, q = 1, p + 1
                    while q < len(rest) and d:
                        d += {"{": 1, "}": -1}.get(rest[q], 0)
                        q += 1
                    val += rest[p + 1:q - 1]
                    p = q
                elif c == '"':
                    q = p + 1
                    d = 0
                    while q < len(rest) and (rest[q] != '"' or d):
                        d += {"{": 1, "}": -1}.get(rest[q], 0)
                        q += 1
                    val += rest[p + 1:q]
                    p = q + 1
                else:
                    wm = re.compile(r"[\w\-]+").match(rest, p)
                    if wm:
                        val += strings.get(wm.group(0).lower(), wm.group(0))
                        p = wm.end()
                    else:
                        p += 1
                sm = re.compile(r"\s*#\s*").match(rest, p)
                if sm:
                    p = sm.end()
                    continue
                cm = re.compile(r"\s*,?").match(rest, p)
                p = cm.end()
                break
            fields[name] = re.sub(r"\s+", " ", val).strip()
        entries[key.strip()] = {"type": etype, "fields": fields}
    return entries


def tex_to_plain(s: str) -> str:
    """Rough LaTeX -> text for display and page/quote checks. Citations become [cite:key1,key2]."""
    s = CITE_CMD.sub(lambda m: f"[cite:{m.group(4)}{(';' + (m.group(3) or m.group(2))) if (m.group(3) or m.group(2)) else ''}]", s)
    s = re.sub(r"``|''", '"', s)
    s = s.replace("~", " ").replace("--", "–")
    s = re.sub(r"\\(emph|textit|textbf|textsc|texttt|mbox|enquote|textquote)\{([^{}]*)\}", r"\2", s)
    s = re.sub(r"\\(label|ref|eqref|autoref|cref|Cref|url|footnotemark)\{[^{}]*\}", "", s)
    s = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", "", s)
    s = re.sub(r"[{}]", "", s)
    return re.sub(r"[ \t]+", " ", s)


def convert_tex(path: Path) -> dict:
    doc = _empty(path, "tex")
    full = _expand_inputs(path)
    m = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", full, re.S)
    body_tex = m.group(1) if m else full
    preamble = full[: m.start()] if m else ""
    # bibliography sources
    bib_files = []
    for bm in re.finditer(r"\\(?:bibliography|addbibresource)(?:\[[^\]]*\])?\{([^}]+)\}", full):
        for name in bm.group(1).split(","):
            p = path.parent / name.strip()
            if not p.suffix:
                p = p.with_suffix(".bib")
            bib_files.append(p)
    bib = {}
    for p in bib_files:
        if p.exists():
            bib.update(parse_bibtex(p.read_text(encoding="utf-8", errors="replace")))
        else:
            doc["warnings"].append(f"Bibliography file not found: {p}")
    thebib = re.search(r"\\begin\{thebibliography\}.*?\n(.*?)\\end\{thebibliography\}", body_tex, re.S)
    if thebib:
        for im in re.finditer(r"\\bibitem\s*(?:\[([^\]]*)\])?\s*\{([^}]+)\}(.*?)(?=\\bibitem|\Z)", thebib.group(1), re.S):
            raw = tex_to_plain(im.group(3)).strip()
            bib[im.group(2).strip()] = {"type": "bibitem", "fields": {"raw": raw, "label": im.group(1) or ""}}
            doc["references"].append({"raw": raw, "loc": f"bibitem {im.group(2)}", "italic": [],
                                      "hanging_indent": None, "key": im.group(2).strip()})
        body_tex = body_tex[: thebib.start()]
    # .bbl: the formatted reference list as produced by BibTeX/biber (if the user compiled)
    bbl = path.with_suffix(".bbl")
    doc["bbl_present"] = bbl.exists()
    style_m = re.search(r"\\usepackage\[([^\]]*)\]\{biblatex\}", preamble)
    bst_m = re.search(r"\\bibliographystyle\{([^}]+)\}", full)
    style = None
    if style_m:
        sm = re.search(r"style\s*=\s*([\w\-]+)", style_m.group(1))
        style = "biblatex:" + (sm.group(1) if sm else "numeric")
    elif bst_m:
        style = "bibtex:" + bst_m.group(1)
    doc["latex"] = {"bib_style": style, "bib_files": [str(p) for p in bib_files],
                    "uses_biblatex_apa": bool(style and style.startswith("biblatex:apa")),
                    "cite_commands": []}
    # citations with locations (line numbers in the expanded source)
    for cm in CITE_CMD.finditer(body_tex):
        pre, post = cm.group(2), cm.group(3)
        if post is None and pre is not None:
            pre, post = None, pre  # single optional arg = postnote
        line = body_tex.count("\n", 0, cm.start()) + 1
        start = max(0, cm.start() - 400)
        ctx = tex_to_plain(body_tex[start:cm.end() + 200])
        doc["latex"]["cite_commands"].append({
            "command": cm.group(1), "keys": [k.strip() for k in cm.group(4).split(",") if k.strip()],
            "prenote": pre, "postnote": post, "loc": f"tex line {line}", "context": ctx.strip(),
            "context_before": tex_to_plain(body_tex[start:cm.start()]),
            "raw": cm.group(0)})
    doc["bib"] = bib
    # body paragraphs (plain) for quote/page checks
    for i, para in enumerate(re.split(r"\n\s*\n", body_tex)):
        t = tex_to_plain(para).strip()
        if t:
            doc["body"].append({"text": t, "loc": f"tex para {i + 1}"})
    if not bib:
        doc["warnings"].append("No bibliography entries found (.bib or thebibliography).")
    return doc


# =========================================================================== shared


def _empty(path: Path, fmt: str) -> dict:
    return {"source": str(path), "format": fmt, "body": [], "references": [], "bib": {}, "warnings": []}


def _split_body_refs(doc: dict, paras: list[dict], line_level: bool = False) -> None:
    ref_idx = None
    for i, p in enumerate(paras):
        t = p["text"].strip()
        if (p.get("is_heading") or len(t) < 40) and REF_HEADING.match(t):
            ref_idx = i  # last match wins (skips a table of contents)
    if ref_idx is None:
        doc["body"] = [{"text": p["text"], "loc": p["loc"]} for p in paras if p["text"].strip()]
        doc["warnings"].append("Reference-list heading not found; treating the whole document as body text.")
        return
    stray = set()
    if line_level:
        # two-column PDFs: entries can precede the heading in reading order on the heading's page
        hp = paras[ref_idx]["loc"]
        for k in range(ref_idx - 1, -1, -1):
            q = paras[k]
            if q["loc"] != hp:
                break
            if not q.get("is_heading") and _looks_like_entry_start(" ".join((q.get("lines") or [q["text"]])[:3])) \
                    and not CITE_LIKE.search(q["text"]):
                stray.add(k)
    doc["body"] = [{"text": p["text"], "loc": p["loc"]} for k, p in enumerate(paras[:ref_idx]) if p["text"].strip()
                   and not p.get("is_heading") and k not in stray]
    refs = []
    pending_lines: list[tuple[str, str]] = []  # PDF: all reference lines across pages, split once
    for k in sorted(stray):
        pending_lines.extend((ln, paras[k]["loc"]) for ln in paras[k].get("lines", []))
    paused = False  # PDF: inside back matter (Funding, Appendix, ...) interleaved with the reference list
    for p in paras[ref_idx + 1:]:
        t = p["text"].strip()
        if not t:
            continue
        if (p.get("is_heading") or len(t) < 60) and END_HEADING.match(t):
            if not line_level:
                break
            paused = True
            doc["body"].append({"text": t, "loc": p["loc"]})
            continue
        if paused:
            lines = p.get("lines") or [p["text"]]
            j = next((k for k in range(len(lines))
                      if _looks_like_entry_start(" ".join(lines[k:k + 3])) and not CITE_LIKE.search(lines[k])
                      and (k == 0 or re.search(r"[.)]\s*$", lines[k - 1].strip())
                           or STRONG_APA_START.match(" ".join(lines[k:k + 2])))), None)
            if j is None:
                doc["body"].append({"text": p["text"], "loc": p["loc"]})
                continue
            paused = False
            if j > 0:
                doc["body"].append({"text": _dehyphen_join(lines[:j]), "loc": p["loc"]})
                p = dict(p, lines=lines[j:], text=_dehyphen_join(lines[j:]))
        if p.get("is_heading") and not refs:
            continue
        if p.get("is_heading"):
            break
        if line_level and p.get("lines"):
            if pending_lines:
                pending_lines.append(("", p["loc"]))  # paragraph (text block) boundary
            pending_lines.extend((ln, p["loc"]) for ln in p["lines"])
        else:
            refs.append({"raw": re.sub(r"\s+", " ", t), "loc": p["loc"], "italic": p.get("italic", []),
                         "hanging_indent": p.get("hanging_indent")})
    if pending_lines:
        refs.extend(_entries_from_located_lines(pending_lines))
    doc["references"] = refs


APA_ANCHOR = re.compile(r"\(\s?(?:1[5-9]\d\d|20\d\d)[a-z]?(?:,[^)]{0,30})?\)|\((?:n\.\s?d\.|in press|forthcoming)\)", re.I)
ACL_ANCHOR = re.compile(r"[.,]\s(?:1[5-9]\d\d|20\d\d)[a-z]?\.(?:\s|$)")
CITE_LIKE = re.compile(r"\([A-Z][^()]{0,80},\s*(?:1[5-9]|20)\d\d[a-z]?\)")  # body text cites in parentheses
STRONG_APA_START = re.compile(r"^(?:[A-ZÀ-ɏ][\w'’\-]+(?: [A-ZÀ-ɏ][\w'’\-]+)?, (?:[A-Z]\.[ -]?)+,? (?:&\s)?)+.{0,80}?\((?:1[5-9]|20)\d\d[a-z]?\)")
SENT_END = re.compile(r"(?<=[a-z\u00DF-\u024F)\]]{2})[.?!](?=\s|$)")


def _looks_like_entry_start(window: str) -> bool:
    """Does `window` (a line plus the next one or two) begin a reference entry?
    True when an author list is followed by a year anchor before any sentence-ending period."""
    w = window.lstrip()
    if re.match(r"^\[\d{1,3}\]", w):
        return True
    if re.match(r"^[A-Z][\w.\-]{1,40} \[(?:computer software|computer program|software|data ?set|database)\]", w, re.I):
        return True  # "JiWER [computer software]. Retrieved from ..."
    if not re.match(r"^(?:[A-Z\u00C0-\u024F]|(?:van|von|de|der|den|du|da|di|del|la|le|dos|ter)\s)", w):
        return False
    anchors = [m.start() for m in (APA_ANCHOR.search(w[:600]), ACL_ANCHOR.search(w[:600])) if m]
    if not anchors:
        return False
    a = min(anchors)
    se = SENT_END.search(w[:a])
    if se:
        # allow one period ending a group author ("American Psychological Association. (2020)")
        rest = w[se.end():a].strip()
        if rest:
            return False
    authors = re.sub(r",?\s+and\s+\d+\s+others\s*\.?\s*$", "", w[:a])  # ACL: "..., and 1 others. 2021."
    if re.search(r"(?:^|[.,]\s)In:?\s", authors):  # "In Proceedings": a venue (but "Hae In Park", "Su-In Lee" are names)
        return False
    if re.search(r"\d|https?://|doi\.org|\b(pp?\.|Vol\.|Proceedings|Journal|University|Publish\w*|Verlag|"
                 r"Books|Inc\.|Ltd\.?|Review|Quarterly|Studies)\b", authors):
        return False
    return len(authors) < 600


def _merge_fragments(entries: list[dict]) -> list[dict]:
    """A short piece without a year after an entry ("Package ‘stringr’.") continues that entry."""
    out = []
    for e in entries:
        t = e["raw"].strip()
        if out and len(t) < 60 and not re.search(r"\b(?:1[5-9]|20)\d\d|n\.\s?d\.", t) and not re.match(r"^\[?\d", t):
            out[-1] = dict(out[-1], raw=out[-1]["raw"].rstrip() + " " + t)
            continue
        out.append(e)
    return out


def repair_urls(s: str) -> str:
    """Undo spaces inserted into URLs/DOIs by line wrapping in PDFs."""
    s = re.sub(r"(https?:)\s+//", r"\1//", s)
    s = re.sub(r"(https?://\S*?)\.\s+(doi\.org|org|com)\b", r"\1.\2", s)
    s = re.sub(r"(doi\.org/)\s+(10\.)", r"\1\2", s)
    # "10.1016/j.x.2016. 02.001": a DOI continuing after a space when the next token has no letters-word shape
    s = re.sub(r"(10\.\d{4,9}/\S*[./\-_])\s+(?=[\w.\-()/]*\d[\w.\-()/]*(?:\s|$))", r"\1", s)
    return s


def _entries_from_located_lines(items: list[tuple[str, str]]) -> list[dict]:
    lines = [ln for ln, _ in items]
    nums = [int(m.group(1)) for ln in lines for m in [re.match(r"^\s*([1-9]\d{0,2})\.(\s+[A-Z]|\s*$)", ln)] if m]
    first_line = next((ln for ln in lines if ln.strip()), "")
    numbered_list = (len(nums) >= 3 and min(nums) <= 2 and sum(1 for n in nums if n - 1 in nums) >= 0.6 * len(nums)
                     and bool(re.match(r"^\s*1\.(\s+[A-Z]|\s*$)", first_line)))  # the list itself starts at "1."
    starts = []
    expected = 1
    for i, ln in enumerate(lines):
        if not ln.strip():
            continue
        prev = next((lines[j] for j in range(i - 1, -1, -1) if lines[j].strip()), "")
        pv = prev.strip()
        block_start = i > 0 and not lines[i - 1].strip()  # first line of a new text block
        URLISH = r"(https?://|www\.|doi\.org/|\b10\.\d{4,9}/)\S*$"
        prev2 = next((lines[j] for j in range(i - 2, -1, -1) if lines[j].strip() and lines[j] != prev), "") if pv else ""
        url_end = bool(re.search(URLISH, pv)) or (
            bool(pv) and not re.search(r"\s", pv) and bool(re.search(r"(https?://|www\.|doi\.org/|\b10\.\d{4,9}/)\S*[-./_=]$",
                                                                   prev2.strip())))  # wrapped URL fragment
        prev_ends = (not pv) or block_start or url_end or (
            bool(re.search(r"([.)\]]|\S+/\S+|\d)$", pv))
                                                and not re.search(r"(^|[\s,])[A-Z]\.$", pv))  # "Philip M." continues
        if numbered_list:
            # only numbered lines start entries; "39." alone on a line starts the entry that follows it
            nm = re.match(r"^\s*([1-9]\d{0,2})\.(?:\s+[A-Z]|\s*$)", ln)
            if nm and (not starts or int(nm.group(1)) == expected):  # "92." ending a page range is not entry 92
                if not (starts and starts[-1] == i - 1 and re.fullmatch(r"\s*[1-9]\d{0,2}\.\s*", lines[i - 1])):
                    starts.append(i)
                expected = int(nm.group(1)) + 1
            continue
        if not prev_ends and STRONG_APA_START.match(ln):
            since = " ".join(lines[(starts[-1] if starts else 0):i])
            if APA_ANCHOR.search(since) and re.search(r"[,;]$", pv):
                starts.append(i)  # previous entry wrongly ends with a comma
                continue
        window = " ".join(x for x in lines[i:i + 3] if x.strip())
        if (prev_ends and _looks_like_entry_start(window)) or re.match(r"^\s*\[\d{1,3}\]", ln):
            starts.append(i)
    if not starts or starts[0] != 0:
        starts = [0] + starts
    out = []
    for k, st in enumerate(starts):
        en = starts[k + 1] if k + 1 < len(starts) else len(lines)
        chunk = [ln for ln in lines[st:en] if ln.strip()]
        if not chunk:
            continue
        raw = re.sub(r"\s+", " ", _dehyphen_join(chunk)).strip()
        raw = re.split(r"\s(?:CRediT authorship contribution statement|Declaration of competing interest|"
                       r"Data availability|Acknowledge?ments|Appendix [A-Z]\b|Conflicts? of interest)", raw)[0]
        raw = repair_urls(raw)
        if re.match(r"(Cite this (article|chapter)|To cite this article|How to cite)\b", raw, re.I):
            continue
        out.append({"raw": raw, "loc": items[st][1],
                    "italic": [], "hanging_indent": None})
    return _merge_fragments(out)


def _entries_from_lines(lines: list[str], loc: str) -> list[dict]:
    return _entries_from_located_lines([(ln, loc) for ln in lines])


def _maybe_resplit_refs(doc: dict) -> None:
    """If a reference paragraph contains several entries (soft line breaks), split them."""
    out = []
    for r in doc["references"]:
        lines = r["raw"].split("\n") if "\n" in r["raw"] else [r["raw"]]
        if len(lines) > 1:
            for e in _entries_from_lines(lines, r["loc"]):
                e["italic"] = [s for s in r.get("italic", []) if s in e["raw"]]
                e["hanging_indent"] = r.get("hanging_indent")
                out.append(e)
        else:
            out.append(r)
    for r in out:
        r["raw"] = re.sub(r"\s+", " ", r["raw"]).strip()
    doc["references"] = [r for r in out if len(r["raw"]) > 15]


def _nfc(doc: dict) -> dict:
    """Compose decomposed accents ('a' + U+030A -> 'å') that PDF extraction often produces."""
    import unicodedata

    for b in doc.get("body", []):
        b["text"] = unicodedata.normalize("NFC", b["text"])
    for r in doc.get("references", []):
        r["raw"] = unicodedata.normalize("NFC", r["raw"])
        r["italic"] = [unicodedata.normalize("NFC", x) for x in r.get("italic", [])]
    if doc.get("pages"):
        doc["pages"] = [unicodedata.normalize("NFC", p) for p in doc["pages"]]
    for c in doc.get("latex", {}).get("cite_commands", []):
        for k in ("context", "context_before"):
            if c.get(k):
                c[k] = unicodedata.normalize("NFC", c[k])
    return doc


def convert(path: str | Path, allow_ocr: bool = True) -> dict:
    return _nfc(_convert(path, allow_ocr))


def _convert(path: str | Path, allow_ocr: bool = True) -> dict:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in (".docx", ".odt", ".tex", ".pdf", ".md", ".markdown", ".txt", ".text", ".doc") and path.is_file():
        head = path.open("rb").read(8)
        if head.startswith(b"%PDF"):
            ext = ".pdf"
        elif head.startswith(b"PK") and zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                if "word/document.xml" in z.namelist():
                    ext = ".docx"
            if ext != ".docx" and is_odt(path):
                ext = ".odt"
    if ext == ".docx":
        return convert_docx(path)
    if ext == ".odt":
        return convert_odt(path)
    if ext == ".tex":
        return convert_tex(path)
    if ext == ".pdf":
        return convert_pdf(path, allow_ocr)
    if ext in (".md", ".markdown", ".txt", ".text"):
        return convert_text(path, "md" if ext.startswith(".m") else "txt")
    if ext == ".doc":
        raise SystemExit("Legacy .doc is not supported: save as .docx (or export to PDF) first.")
    raise SystemExit(f"Unsupported file type: {ext}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manuscript")
    ap.add_argument("-o", "--out")
    ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args(argv)
    doc = convert(a.manuscript, allow_ocr=not a.no_ocr)
    if a.out:
        write_json(a.out, doc)
    else:
        import json

        print(json.dumps(doc, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
