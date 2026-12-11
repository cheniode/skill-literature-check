"""Annotated copies of the manuscript (lc_annotate): every citation and reference entry gets a note.

Runs the offline pipeline (no database lookups) on real-paper fixtures and checks that
  * the copy is valid (DOCX XML parses, comments part registered; PDF opens),
  * every citation / entry is marked, and planted problems carry the right note,
  * LaTeX and Markdown copies differ from the original only by the added notes.
"""
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import lc_run  # noqa: E402

PAPERS = HERE / "papers"


def run(manuscript: Path) -> Path:
    out = Path(tempfile.mkdtemp(prefix="litcheck_ann_"))
    lc_run.main([str(manuscript), "--out-dir", str(out), "--skip-verify", "--report-format", "md"])
    return out


class TestAnnotateDocx(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run(PAPERS / "bear24" / "manuscript.docx")
        cls.ann = cls.out / "manuscript.litcheck.docx"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_user_sees_only_deliverables(self):
        # work files (JSON, summary.txt, report.md source) live in the hidden .data subfolder
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [".data", "manuscript.litcheck.docx", "report.md"])
        self.assertTrue((self.out / ".data" / "summary.txt").is_file())
        self.assertTrue((self.out / ".data" / "citations.json").is_file())

    def test_valid_and_complete(self):
        self.assertTrue(self.ann.exists())
        with zipfile.ZipFile(self.ann) as z:
            doc = z.read("word/document.xml")
            com = z.read("word/comments.xml")
            self.assertIn(b"comments.xml", z.read("word/_rels/document.xml.rels"))
            self.assertIn(b"/word/comments.xml", z.read("[Content_Types].xml"))
        ET.fromstring(doc)
        ET.fromstring(com)
        n_start = doc.count(b"commentRangeStart")
        self.assertEqual(n_start, doc.count(b"commentRangeEnd"))
        self.assertEqual(n_start, com.count(b"<w:comment "))
        self.assertGreater(n_start, 150)

    def test_planted_problem_note(self):
        with zipfile.ZipFile(self.ann) as z:
            doc = z.read("word/document.xml").decode()
            com = z.read("word/comments.xml").decode()
        # the misspelled 'Norirs' citation is inside a comment range whose note names the problem
        m = re.search(r'<w:commentRangeStart w:id="(\d+)" />((?:(?!commentRangeEnd).)*?)Norirs', doc, re.S)
        self.assertIsNotNone(m)
        cm = re.search(rf'<w:comment w:id="{m.group(1)}".*?</w:comment>', com, re.S).group(0)
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", cm))
        self.assertIn("Problem", text)
        self.assertIn("No reference entry", text)
        self.assertIn("FFC7CE", m.group(2) + doc[m.end():m.end() + 400])  # highlighted light red

    def test_passed_note(self):
        with zipfile.ZipFile(self.ann) as z:
            com = z.read("word/comments.xml").decode()
        self.assertIn("Check passed", com)
        self.assertIn("summary", com)


class TestAnnotateTex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = PAPERS / "weiss21" / "manuscript.tex"
        cls.out = run(cls.src)
        cls.ann = cls.out / "manuscript.litcheck.tex"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_notes_and_marks(self):
        t = self.ann.read_text()
        self.assertGreater(t.count("% LITCHECK LC"), 100)
        self.assertIn(r"\lcmark{error}", t)  # e.g. the undefined (mistyped) cite key
        self.assertIn(r"\section*{Literature check notes}", t)

    def test_only_notes_added(self):
        t = self.ann.read_text()
        t = re.sub(r"\n%% ---- added by literature-check: .*?%% ---- end of literature-check block\n", "", t, flags=re.S)
        t = re.sub(r"\n%% ---- added by literature-check\n.*?(?=\\end\{document\})", "", t, flags=re.S)
        t = re.sub(r"\n% LITCHECK[^\n]*", "", t)
        t = re.sub(r"^% LITCHECK[^\n]*\n", "", t, flags=re.M)
        t = re.sub(r"\\lcref\{\w+\}\{\d+\}", "", t)
        from test_suggest import tex_reject
        t = tex_reject(t)  # suggested corrections rejected -> the original text
        while r"\lcmark" in t:
            t2 = re.sub(r"\\lcmark\{\w+\}\{\d+\}\{((?:[^{}]|\{[^{}]*\})*)\}", r"\1", t)
            self.assertNotEqual(t2, t, "\\lcmark that cannot be removed")
            t = t2
        self.assertEqual(t, self.src.read_text())


class TestAnnotateMarkdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = PAPERS / "ruiz19" / "manuscript.md"
        cls.out = run(cls.src)
        cls.ann = cls.out / "manuscript.litcheck.md"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_footnotes_match_marks(self):
        t = self.ann.read_text()
        defs = set(re.findall(r"^\[\^lc(\d+)\]:", t, re.M))
        refs = set(re.findall(r"\[\^lc(\d+)\](?!:)", t))
        self.assertEqual(defs, refs)
        self.assertEqual(t.count("<mark>"), t.count("</mark>"))
        self.assertNotIn("<mark><mark>", t)  # '[1–3]' is one note, not three nested ones

    def test_only_notes_added(self):
        t = self.ann.read_text()
        t = re.sub(r"^<!-- Literature check: summary.*?-->\n\n", "", t, flags=re.S)
        t = re.sub(r"\n\n\[\^lc1\]:.*\Z", "\n", t, flags=re.S)
        t = re.sub(r"<!-- Literature check:.*?-->", "", t, flags=re.S)
        t = re.sub(r"</mark>\[\^lc\d+\]", "", t).replace("<mark>", "")
        self.assertEqual(t.rstrip(), self.src.read_text().rstrip())


def _has_pypdf():
    try:
        import lc_common  # noqa: F401  (adds the skill's venv)
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(_has_pypdf() and shutil.which("pdftotext"), "needs pypdf and pdftotext")
class TestAnnotatePdf(unittest.TestCase):
    def test_highlights(self):
        out = run(PAPERS / "ludewig23" / "original.pdf")
        try:
            from pypdf import PdfReader
            ann = out / "original.litcheck.pdf"
            r = PdfReader(str(ann))
            subs = [a.get_object().get("/Subtype") for p in r.pages for a in (p.get("/Annots") or [])]
            self.assertGreater(subs.count("/Highlight"), 100)
            self.assertEqual(len(r.pages), len(PdfReader(str(PAPERS / "ludewig23" / "original.pdf")).pages))
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
