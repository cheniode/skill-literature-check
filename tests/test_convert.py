"""Format conversion: Markdown, DOCX, LaTeX, PDF with a text layer, scanned PDF (OCR model)."""
import shutil
import tempfile
import unittest
from pathlib import Path

from _base import FIXTURES
from fixturegen import make_docx, make_scanned_pdf, make_text_pdf
from lc_citations import extract_all
from lc_convert import convert

BODY_LINES = [
    "Working memory is limited (Miller, 1956). Baddeley (2000) proposed",
    "the episodic buffer. Risky choice deviates from utility (Kahneman &",
    "Tversky, 1979, p. 263).",
]
REF_LINES = [
    "References",
    "",
    "Baddeley, A. (2000). The episodic buffer: A new component of working",
    "memory? Trends in Cognitive Sciences, 4(11), 417-423.",
    "Kahneman, D., & Tversky, A. (1979). Prospect theory: An analysis of",
    "decision under risk. Econometrica, 47(2), 263-291.",
    "Miller, G. A. (1956). The magical number seven, plus or minus two: Some",
    "limits on our capacity for processing information. Psychological Review,",
    "63(2), 81-97.",
]


def _pdf_tools():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return bool(shutil.which("pdftotext"))


class TestConvert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="litcheck_conv_"))

    def check_basic(self, doc, n_refs=3):
        cit = extract_all(doc)
        self.assertEqual(len(cit["references"]), n_refs, [r["raw"] for r in cit["references"]])
        firsts = sorted(r["authors"][0]["family"] for r in cit["references"])
        self.assertEqual(firsts, ["Baddeley", "Kahneman", "Miller"][:n_refs])
        names = {c["names"][0] for c in cit["citations"]}
        self.assertTrue({"Miller", "Baddeley", "Kahneman"} <= names, names)
        return cit

    def test_markdown(self):
        doc = convert(FIXTURES / "manuscript_apa.md")
        self.assertEqual(len(doc["references"]), 11)
        self.assertTrue(any("Trends in Cognitive Sciences" in s for r in doc["references"] for s in r["italic"]))

    def test_docx(self):
        p = make_docx(self.tmp / "m.docx", [
            ("Heading1", [("Introduction", False)]),
            " ".join(BODY_LINES),
            ("Heading1", [("References", False)]),
            ("Bibliography", [("Baddeley, A. (2000). The episodic buffer: A new component of working memory? ", False),
                              ("Trends in Cognitive Sciences, 4", True), ("(11), 417–423.", False)]),
            ("Bibliography", [("Kahneman, D., & Tversky, A. (1979). Prospect theory: An analysis of decision under risk. ", False),
                              ("Econometrica, 47", True), ("(2), 263–291.", False)]),
            ("Bibliography", [("Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity "
                               "for processing information. ", False), ("Psychological Review, 63", True), ("(2), 81–97.", False)]),
            ("Heading1", [("Appendix A", False)]),
            "Not a reference (Nobody, 2001).",
        ])
        doc = convert(p)
        cit = self.check_basic(doc)
        self.assertEqual(cit["references"][0]["italic"], ["Trends in Cognitive Sciences, 4"])
        self.assertTrue(cit["references"][0]["hanging_indent"])

    def test_latex(self):
        doc = convert(FIXTURES / "manuscript.tex")
        keys = [c["keys"] for c in doc["latex"]["cite_commands"]]
        self.assertIn(["cohen1992"], keys, "\\input{} files must be followed")
        self.assertNotIn(["commented2020"], keys, "commented-out citations must be ignored")
        self.assertTrue(doc["latex"]["uses_biblatex_apa"])
        self.assertEqual(doc["bib"]["miller1956"]["fields"]["journal"], "Psychological Review")
        cit = extract_all(doc)
        kc = [c for c in cit["citations"] if c["key"] == "kahneman1979"][0]
        self.assertEqual(kc["locator"]["pages"], [["263", "265"]])

    @unittest.skipUnless(_pdf_tools(), "no PDF text extractor (pdftotext or pypdf)")
    def test_pdf_text_layer(self):
        p = make_text_pdf(self.tmp / "m.pdf", [["Introduction", ""] + BODY_LINES, REF_LINES])
        doc = convert(p, allow_ocr=False)
        self.check_basic(doc)

    def test_pdf_scanned_ocr(self):
        from lc_ocr import available

        ok, msg = available()
        if not ok:
            self.skipTest(f"OCR unavailable: {msg}")
        p = make_scanned_pdf(self.tmp / "scan.pdf", [["Introduction", ""] + BODY_LINES, REF_LINES])
        if p is None:
            self.skipTest("pdftoppm not available to build the scanned fixture")
        doc = convert(p, allow_ocr=True)
        self.assertTrue(doc.get("ocr_pages"), doc["warnings"])
        self.check_basic(doc)


if __name__ == "__main__":
    unittest.main()
