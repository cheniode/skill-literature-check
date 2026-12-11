"""Page-number checks: range check, quote location in full text, paraphrase -> judgement, manual fallback."""
import shutil
import tempfile
import unittest
from pathlib import Path

from _base import body
from fixturegen import make_text_pdf
from lc_citations import extract_author_date, parse_reference
from lc_match import match
from lc_pages import check_pages


def _pdf_tools():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return bool(shutil.which("pdftotext"))


SOURCE_PAGES = [
    ["Journal of Test Studies, 12(3), 245-247", "https://doi.org/10.9999/jts.2020.12", "",
     "Rivers, P. Memory and rivers.", "", "The opening page discusses the history of the field."],
    ["Here the author states that working memory resembles a river delta", "with many small channels.",
     "", "Other unrelated material follows on this page."],
    ["The final page concludes that sleep strongly improves consolidation", "in older adults."],
]
REFS = [
    "Rivers, P. (2020). Memory and rivers. Journal of Test Studies, 12(3), 245–247. https://doi.org/10.9999/jts.2020.12",
    "Stone, Q. (2019). Another work. Journal of Test Studies, 11(1), 10–30. https://doi.org/10.9999/jts.2019.11",
]
TEXT = (
    'Memory is "working memory resembles a river delta" (Rivers, 2020, p. 246). '
    'Again, "working memory resembles a river delta" (Rivers, 2020, p. 245). '
    "Something is on a page that does not exist (Rivers, 2020, p. 300). "
    "Sleep improves consolidation in older adults (Rivers, 2020, p. 247). "
    "No full text exists for this claim (Stone, 2019, p. 15)."
)


@unittest.skipUnless(_pdf_tools(), "no PDF text extractor (pdftotext or pypdf)")
class TestPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ft = Path(tempfile.mkdtemp(prefix="litcheck_ft_"))
        make_text_pdf(cls.ft / "rivers.pdf", SOURCE_PAGES, footer_numbers=[245, 246, 247])
        cites, ab = extract_author_date(body(TEXT))
        refs = [parse_reference(r) for r in REFS]
        for i, r in enumerate(refs):
            r["id"] = f"R{i + 1}"
        for i, c in enumerate(cites):
            c["id"] = f"C{i + 1}"
        cit = {"mode": "author-date", "citations": cites, "references": refs, "abbreviations": ab}
        cls.res = check_pages(cit, match(cit), {}, fulltext_dir=str(cls.ft))
        cls.by_page = {c["pages_cited"]: c for c in cls.res["checks"]}

    def test_quote_on_cited_page(self):
        self.assertEqual(self.by_page["p. 246"]["status"], "ok")

    def test_quote_on_other_page(self):
        c = self.by_page["p. 245"]
        self.assertEqual(c["status"], "page_mismatch")
        self.assertIn("246", c["detail"])

    def test_out_of_range(self):
        self.assertEqual(self.by_page["p. 300"]["status"], "out_of_range")

    def test_paraphrase_needs_judgement(self):
        c = self.by_page["p. 247"]
        self.assertEqual(c["status"], "needs_judgement")
        self.assertIn("sleep strongly improves", c["cited_page_text"])

    def test_no_fulltext_is_manual_not_silent(self):
        c = self.by_page["p. 15"]
        self.assertEqual(c["status"], "manual_check_required")
        self.assertIn(c, self.res["manual"])
        self.assertEqual(c["source_hint"]["doi_url"], "https://doi.org/10.9999/jts.2019.11")


if __name__ == "__main__":
    unittest.main()
