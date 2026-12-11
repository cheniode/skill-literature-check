"""Generate test fixtures (DOCX, text-layer PDF, image-only PDF) with the standard library only."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

# --------------------------------------------------------------------------- DOCX


def make_docx(path: Path, paragraphs: list) -> Path:
    """paragraphs: list of items; each item is ('Heading1'|'Normal'|'Bibliography', [(text, italic), ...])
    or a plain string (Normal, no italics)."""
    body = []
    for item in paragraphs:
        if isinstance(item, str):
            style, runs = "Normal", [(item, False)]
        else:
            style, runs = item
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style != "Normal" else ""
        rs = []
        for text, it in runs:
            rpr = "<w:rPr><w:i/></w:rPr>" if it else ""
            rs.append(f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>')
        body.append(f"<w:p>{ppr}{''.join(rs)}</w:p>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + "</w:body></w:document>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Bibliography"><w:name w:val="Bibliography"/>'
              '<w:pPr><w:ind w:left="720" w:hanging="720"/></w:pPr></w:style></w:styles>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
             '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", drels)
    return path


# --------------------------------------------------------------------------- PDF (text layer)


def _pdf_escape(s: str) -> bytes:
    b = s.encode("cp1252", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _write_pdf(path: Path, page_streams: list[bytes], resources: list[bytes], w=612, h=792) -> Path:
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    pages_id = len(objs) + 1
    add(b"")  # placeholder for Pages
    kids = []
    for stream, extra in zip(page_streams, resources):
        cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        res = b"<< /Font << /F1 %d 0 R >> %s >>" % (font, extra)
        pid = add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R /Resources %s >>"
                   % (pages_id, w, h, cid, res))
        kids.append(pid)
    objs[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    cat = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, xref)
    Path(path).write_bytes(bytes(out))
    return Path(path)


def make_text_pdf(path: Path, pages: list[list[str]], footer_numbers: list[int] | None = None,
                  font_size: int = 11) -> Path:
    """Each page is a list of lines (empty string = blank line). Optional printed page number in the footer."""
    streams = []
    for pi, lines in enumerate(pages):
        parts = [b"BT /F1 %d Tf %d TL 72 720 Td" % (font_size, int(font_size * 1.45))]
        for ln in lines:
            parts.append(b"(" + _pdf_escape(ln) + b") Tj T*")
        parts.append(b"ET")
        if footer_numbers:
            parts.append(b"BT /F1 10 Tf 300 40 Td (" + _pdf_escape(str(footer_numbers[pi])) + b") Tj ET")
        streams.append(b"\n".join(parts))
    return _write_pdf(path, streams, [b""] * len(streams))


# --------------------------------------------------------------------------- PDF (image only = "scanned")


def make_scanned_pdf(path: Path, pages: list[list[str]], dpi: int = 150) -> Path | None:
    """Render a text PDF with pdftoppm and wrap the bitmaps into an image-only PDF. Needs pdftoppm."""
    if not shutil.which("pdftoppm"):
        return None
    tmp = Path(tempfile.mkdtemp(prefix="litcheck_fx_"))
    src = make_text_pdf(tmp / "src.pdf", pages, font_size=13)
    streams, res = [], []
    imgs = []
    for i in range(len(pages)):
        stem = tmp / f"p{i}"
        subprocess.run(["pdftoppm", "-gray", "-r", str(dpi), "-f", str(i + 1), "-l", str(i + 1),
                        "-singlefile", str(src), str(stem)], check=True, capture_output=True)
        data = (stem.with_suffix(".pgm")).read_bytes()
        # parse binary PGM (P5)
        parts = data.split(maxsplit=4)
        assert parts[0] == b"P5"
        wpx, hpx, maxv = int(parts[1]), int(parts[2]), int(parts[3])
        raw = parts[4][: wpx * hpx]
        imgs.append((wpx, hpx, zlib.compress(raw)))
    # build PDF with one image XObject per page
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    pages_id = add(b"")
    kids = []
    for wpx, hpx, comp in imgs:
        im = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                 b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (wpx, hpx, len(comp))
                 + comp + b"\nendstream")
        content = b"q 612 0 0 792 0 0 cm /Im0 Do Q"
        cid = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        pid = add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                  b"/Resources << /XObject << /Im0 %d 0 R >> >> >>" % (pages_id, cid, im))
        kids.append(pid)
    objs[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    cat = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, x)
    Path(path).write_bytes(bytes(out))
    shutil.rmtree(tmp, ignore_errors=True)
    return Path(path)
