"""Export the Markdown report to Word (.docx), LaTeX (.tex), HTML or PDF. Standard library only.

The report Markdown uses a small subset: #-headings, paragraphs, pipe tables, '- ' bullets, '> ' quotes,
**bold**, _italic_, `code` and '---'. This module converts exactly that subset.

  python3 lc_export.py OUT_DIR/report.md --format docx|tex|html|pdf|md
Default format for a manuscript: same as the input (Word -> Word, LaTeX -> LaTeX), PDF -> Word, Markdown/text -> Markdown.
"""
from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xesc

DEFAULT_FOR_INPUT = {"docx": "docx", "odt": "odt", "tex": "tex", "pdf": "docx", "md": "md", "txt": "md"}
FORMATS = ("md", "docx", "odt", "tex", "html", "pdf")

# emoji used in the report -> plain labels for LaTeX (pdflatex cannot print emoji)
EMOJI_TEXT = {"🔴": "[!]", "🟠": "[?]", "🟡": "[~]", "🟢": "[ok]", "⚪": "[ ]", "ℹ️": "[i]", "⚠️": "[!]",
              "✅": "[ok]", "✋": "[manual]", "⏳": "[...]"}
EMOJI_COLOR = {"🔴": "C00000", "🟠": "D97700", "🟡": "B8860B", "🟢": "2E7D32", "✅": "2E7D32", "✋": "C00000"}


# --------------------------------------------------------------------------- parsing
def parse_blocks(md: str) -> list[tuple]:
    """-> [('h', level, text) | ('p', text) | ('table', rows) | ('ul', items) | ('quote', text) | ('hr',)]"""
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            out.append(("h", len(m.group(1)), m.group(2).strip()))
            i += 1
            continue
        if ln.strip() == "---":
            out.append(("hr",))
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = _split_row(lines[i])
                if not all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in cells):
                    rows.append(cells)
                i += 1
            out.append(("table", rows))
            continue
        if ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:].strip())
                i += 1
            out.append(("ul", items))
            continue
        if ln.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].startswith(">"):
                buf.append(lines[i].lstrip(">").strip())
                i += 1
            out.append(("quote", " ".join(buf)))
            continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|\||- |>|---$)", lines[i]):
            buf.append(lines[i].strip())
            i += 1
        out.append(("p", " ".join(buf)))
    return out


def _split_row(ln: str) -> list[str]:
    s = ln.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    cells, cur, k = [], "", 0
    while k < len(s):
        if s[k] == "\\" and k + 1 < len(s) and s[k + 1] == "|":
            cur += "|"
            k += 2
            continue
        if s[k] == "|":
            cells.append(cur.strip())
            cur = ""
        else:
            cur += s[k]
        k += 1
    cells.append(cur.strip())
    return cells


INLINE = re.compile(r"(\*\*(.+?)\*\*|`([^`]+)`|(?<![\w])_(.+?)_(?![\w]))")


def inline_runs(text: str) -> list[tuple[str, set]]:
    """-> [(text, {'b','i','code'})]"""
    runs, pos = [], 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], set()))
        if m.group(2) is not None:
            for t, f in inline_runs(m.group(2)):
                runs.append((t, f | {"b"}))
        elif m.group(3) is not None:
            runs.append((m.group(3), {"code"}))
        else:
            for t, f in inline_runs(m.group(4)):
                runs.append((t, f | {"i"}))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], set()))
    return runs


# --------------------------------------------------------------------------- DOCX
def _w_runs(text: str, extra: set = frozenset()) -> str:
    out = []
    for t, f in inline_runs(text):
        f = f | set(extra)
        for part in re.split(r"(🔴|🟠|🟡|🟢|✅|✋)", t):
            if not part:
                continue
            rpr = ""
            if "b" in f:
                rpr += "<w:b/>"
            if "i" in f:
                rpr += "<w:i/>"
            if "code" in f:
                rpr += '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>'
            if part in EMOJI_COLOR:
                rpr += f'<w:color w:val="{EMOJI_COLOR[part]}"/>'
            if "small" in f:
                rpr += '<w:sz w:val="18"/>'
            out.append(f'<w:r>{"<w:rPr>" + rpr + "</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{xesc(part)}</w:t></w:r>')
    return "".join(out)


def to_docx(md: str, path: Path) -> Path:
    body = []
    for b in parse_blocks(md):
        if b[0] == "h":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="Heading{min(b[1], 3)}"/></w:pPr>{_w_runs(b[2])}</w:p>')
        elif b[0] == "p":
            body.append(f"<w:p>{_w_runs(b[1])}</w:p>")
        elif b[0] == "quote":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="Quote"/></w:pPr>{_w_runs(b[1])}</w:p>')
        elif b[0] == "hr":
            body.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="999999"/></w:pBdr></w:pPr></w:p>')
        elif b[0] == "ul":
            for it in b[1]:
                body.append(f'<w:p><w:pPr><w:pStyle w:val="ListBullet"/></w:pPr>{_w_runs("• " + it)}</w:p>')
        elif b[0] == "table":
            rows = b[1]
            ncol = max(len(r) for r in rows)
            tr = []
            for ri, r in enumerate(rows):
                cells = []
                for c in r + [""] * (ncol - len(r)):
                    shade = '<w:shd w:val="clear" w:color="auto" w:fill="E7E6E6"/>' if ri == 0 else ""
                    cells.append(f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/>{shade}</w:tcPr>'
                                 f'<w:p>{_w_runs(c, {"b", "small"} if ri == 0 else {"small"})}</w:p></w:tc>')
                hdr = "<w:trPr><w:tblHeader/></w:trPr>" if ri == 0 else ""
                tr.append(f"<w:tr>{hdr}{''.join(cells)}</w:tr>")
            body.append('<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="5000" w:type="pct"/>'
                        '<w:tblBorders>' + "".join(f'<w:{s} w:val="single" w:sz="4" w:color="BFBFBF"/>'
                                                   for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
                        + "</w:tblBorders></w:tblPr>" + "".join(tr) + "</w:tbl><w:p/>")
    sect = ('<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
            '<w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="500" w:footer="500" w:gutter="0"/></w:sectPr>')
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>{"".join(body)}{sect}</w:body></w:document>'
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {ns}>'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>'
              '<w:sz w:val="21"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="80"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{k}"><w:name w:val="heading {k}"/><w:basedOn w:val="Normal"/>'
                        f'<w:pPr><w:keepNext/><w:spacing w:before="{240 - 40 * k}" w:after="80"/><w:outlineLvl w:val="{k - 1}"/></w:pPr>'
                        f'<w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="{36 - 4 * k}"/></w:rPr></w:style>' for k in (1, 2, 3))
              + '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/>'
                '<w:pPr><w:ind w:left="567"/></w:pPr><w:rPr><w:i/><w:color w:val="595959"/></w:rPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/>'
                '<w:pPr><w:ind w:left="360" w:hanging="200"/></w:pPr></w:style>'
                '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblCellMar>'
                '<w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", drels)
    return path


# --------------------------------------------------------------------------- LaTeX
TEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
               "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
               "↔": r"$\leftrightarrow$", "≈": r"$\approx$", "→": r"$\rightarrow$", "–": "--", "—": "---",
               " ": "~"}


def _tex_esc(s: str) -> str:
    for e, t in EMOJI_TEXT.items():
        s = s.replace(e, t)
    s = s.replace("️", "")
    return "".join(TEX_SPECIAL.get(ch, ch) for ch in s)


def _tex_inline(text: str) -> str:
    out = []
    for t, f in inline_runs(text):
        if "code" in f:
            # break long paths/URLs
            s = r"\texttt{" + _tex_esc(t).replace("/", r"/\allowbreak{}") + "}"
        else:
            s = _tex_esc(t)
        if "b" in f:
            s = r"\textbf{" + s + "}"
        if "i" in f:
            s = r"\emph{" + s + "}"
        out.append(s)
    return "".join(out)


def to_tex(md: str, path: Path) -> Path:
    L = [r"\documentclass[10pt]{article}",
         r"\usepackage[a4paper,landscape,margin=1.8cm]{geometry}",
         r"\usepackage{iftex}",
         r"\ifPDFTeX\usepackage[T1]{fontenc}\usepackage[utf8]{inputenc}\usepackage{lmodern}"
         r"\else\usepackage{fontspec}\fi",
         r"\usepackage{longtable,array,booktabs}", r"\usepackage[hidelinks]{hyperref}", r"\usepackage{xcolor}",
         r"\setlength{\parindent}{0pt}\setlength{\parskip}{4pt}",
         r"\renewcommand{\arraystretch}{1.15}",
         r"% Compile with pdflatex, xelatex or lualatex. Status labels: [!] problem, [~] probably needs fixing,",
         r"% [?] weak match, [ok] fine, [manual] check by hand, [i] information.",
         r"\begin{document}"]
    first_h1 = True
    for b in parse_blocks(md):
        if b[0] == "h":
            if b[1] == 1 and first_h1:
                L.append(r"{\LARGE\bfseries " + _tex_inline(b[2]) + r"\par}\medskip")
                first_h1 = False
            else:
                cmd = {1: "section*", 2: "section*", 3: "subsection*"}.get(b[1], "subsubsection*")
                L.append(f"\\{cmd}{{{_tex_inline(b[2])}}}")
        elif b[0] == "p":
            L.append(_tex_inline(b[1]) + "\n")
        elif b[0] == "quote":
            L.append(r"\begin{quote}\itshape " + _tex_inline(b[1]) + r"\end{quote}")
        elif b[0] == "hr":
            L.append(r"\noindent\rule{\linewidth}{0.4pt}")
        elif b[0] == "ul":
            L.append(r"\begin{itemize}")
            L += [r"\item " + _tex_inline(it) for it in b[1]]
            L.append(r"\end{itemize}")
        elif b[0] == "table":
            rows = b[1]
            ncol = max(len(r) for r in rows)
            widths = _col_widths(rows, ncol)
            spec = "".join(f">{{\\raggedright\\arraybackslash}}p{{{w:.3f}\\linewidth}}" for w in widths)
            L.append(r"{\small\begin{longtable}{" + spec + "}")
            L.append(r"\toprule")
            L.append(" & ".join(r"\textbf{" + _tex_inline(c) + "}" for c in rows[0] + [""] * (ncol - len(rows[0]))) + r" \\")
            L.append(r"\midrule\endhead")
            for r in rows[1:]:
                L.append(" & ".join(_tex_inline(c) for c in r + [""] * (ncol - len(r))) + r" \\")
            L.append(r"\bottomrule\end{longtable}}")
    L.append(r"\end{document}")
    path.write_text("\n".join(L) + "\n")
    return path


def _col_widths(rows, ncol) -> list[float]:
    lens = [max(4, min(80, max((len(r[k]) if k < len(r) else 0) for r in rows))) for k in range(ncol)]
    tot = sum(lens)
    usable = 0.96 - 0.012 * ncol
    return [usable * x / tot for x in lens]


# --------------------------------------------------------------------------- HTML
def _h_inline(text: str) -> str:
    out = []
    for t, f in inline_runs(text):
        s = html.escape(t)
        if "code" in f:
            s = f"<code>{s}</code>"
        if "b" in f:
            s = f"<strong>{s}</strong>"
        if "i" in f:
            s = f"<em>{s}</em>"
        out.append(s)
    return "".join(out)


def to_html(md: str, path: Path) -> Path:
    H = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Literature check report</title>',
         "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:2em auto;padding:0 1em;color:#222}"
         "table{border-collapse:collapse;width:100%;margin:.5em 0 1.2em;font-size:13px}"
         "th,td{border:1px solid #ccc;padding:4px 6px;text-align:left;vertical-align:top}th{background:#eee}"
         "blockquote{color:#555;border-left:3px solid #ccc;margin:0;padding-left:1em}code{font-size:12px}</style></head><body>"]
    for b in parse_blocks(md):
        if b[0] == "h":
            H.append(f"<h{b[1]}>{_h_inline(b[2])}</h{b[1]}>")
        elif b[0] == "p":
            H.append(f"<p>{_h_inline(b[1])}</p>")
        elif b[0] == "quote":
            H.append(f"<blockquote>{_h_inline(b[1])}</blockquote>")
        elif b[0] == "hr":
            H.append("<hr>")
        elif b[0] == "ul":
            H.append("<ul>" + "".join(f"<li>{_h_inline(i)}</li>" for i in b[1]) + "</ul>")
        elif b[0] == "table":
            rows = b[1]
            H.append("<table><thead><tr>" + "".join(f"<th>{_h_inline(c)}</th>" for c in rows[0]) + "</tr></thead><tbody>"
                     + "".join("<tr>" + "".join(f"<td>{_h_inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
                     + "</tbody></table>")
    H.append("</body></html>")
    path.write_text("\n".join(H))
    return path


# --------------------------------------------------------------------------- PDF
def to_pdf(md: str, path: Path) -> Path:
    """Via LaTeX (pdflatex/xelatex/lualatex/tectonic) or LibreOffice; raises RuntimeError if neither exists."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for eng in ("tectonic", "pdflatex", "xelatex", "lualatex"):
            if shutil.which(eng):
                tex = to_tex(md, td / "report.tex")
                cmd = [eng, str(tex)] if eng == "tectonic" else [eng, "-interaction=nonstopmode", "-halt-on-error", tex.name]
                for _ in range(1 if eng == "tectonic" else 2):  # longtable needs two passes
                    subprocess.run(cmd, cwd=td, capture_output=True, timeout=300)
                if (td / "report.pdf").exists():
                    shutil.copy(td / "report.pdf", path)
                    return path
        office = shutil.which("soffice") or shutil.which("libreoffice")
        if office:
            dx = to_docx(md, td / "report.docx")
            subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(td), str(dx)],
                           capture_output=True, timeout=300)
            if (td / "report.pdf").exists():
                shutil.copy(td / "report.pdf", path)
                return path
    raise RuntimeError("PDF export needs LaTeX (pdflatex, xelatex, lualatex or tectonic) or LibreOffice; none worked here. "
                       "Export to docx or html and print to PDF instead.")


def export(md_path: Path, fmt: str, dest: Path | None = None) -> Path:
    md = Path(md_path).read_text()
    dest = dest or Path(md_path).with_suffix("." + fmt)
    if fmt == "md":
        if dest != Path(md_path):
            dest.write_text(md)
        return dest
    from lc_common import office_binary

    if fmt == "odt" and not office_binary():
        return to_docx(md, dest.with_suffix(".docx"))  # no LibreOffice: Word, which LibreOffice also opens
    return {"docx": to_docx, "odt": to_odt, "tex": to_tex, "html": to_html, "pdf": to_pdf}[fmt](md, dest)


def to_odt(md: str, path: Path) -> Path:
    """Via the Word version and LibreOffice."""
    from lc_common import office_convert

    with tempfile.TemporaryDirectory() as td:
        dx = to_docx(md, Path(td) / (path.stem + ".docx"))
        out = office_convert(dx, "odt", td)
        shutil.move(str(out), path)
    return path


def available_formats() -> list[str]:
    from lc_common import office_binary

    fm = ["md", "docx", "tex", "html"] + (["odt"] if office_binary() else [])
    if any(shutil.which(x) for x in ("tectonic", "pdflatex", "xelatex", "lualatex", "soffice", "libreoffice")):
        fm.append("pdf")
    return fm


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report_md")
    ap.add_argument("--format", required=True, choices=FORMATS, nargs="+")
    a = ap.parse_args(argv)
    for f in a.format:
        try:
            print(export(Path(a.report_md), f))
        except RuntimeError as e:
            print(f"{f}: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
