"""Regression tests for the problems found in the skill-vs-no-skill evaluation (docs/evaluation.md), version 1.5.1."""
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

import _base  # noqa: F401
import lc_annotate
import lc_citations
import lc_common
import lc_compare
import lc_run
import lc_suggest
from lc_common import read_json, write_json
from lc_verify import Lookup, discrepancies, score, verify_reference
from test_verify_offline import Mock, oa_work, ref

HERE = Path(__file__).resolve().parent


class TestVolumeIssue(unittest.TestCase):
    def test_leading_zero_is_the_same_number(self):
        self.assertTrue(lc_suggest._same_number("5", "05"))
        self.assertTrue(lc_suggest._same_number("7", " 07"))
        self.assertFalse(lc_suggest._same_number("5", "6"))
        self.assertFalse(lc_suggest._same_number("5a", "05a"))

    def test_page_range_is_not_a_volume(self):
        r = lc_citations.parse_reference("Alscher, P., & McElvany, N. (2022). Civic literacy. Zeitschrift für "
                                         "Erziehungswissenschaft, 1–21. https://doi.org/10.1007/s11618-022-01085-0")
        self.assertIsNone(r["volume"])
        self.assertEqual(r["pages"], "1-21")
        r = lc_citations.parse_reference("Smith, A. (2020). Title. Journal of X, 12, 45–67.")
        self.assertEqual((r["volume"], r["pages"]), ("12", "45-67"))


class TestSpacedDoi(unittest.TestCase):
    def test_whole_broken_doi_is_replaced(self):
        raw = "Friedman, L. (2005). Title. The American Statistician, 59(2), 127–136. https://doi.org/10.1198/00031 3005X41337"
        i = raw.find("10.1198/00031")
        n = lc_suggest._spaced_len(raw, i, "10.1198/000313005x41337", len("10.1198/00031"))
        self.assertEqual(raw[i:i + n], "10.1198/00031 3005X41337")

    def test_unrelated_text_after_doi_is_kept(self):
        raw = "Title. https://doi.org/10.1037/xlm00 00564 1 3"
        i = raw.find("10.1037/xlm00")
        n = lc_suggest._spaced_len(raw, i, "10.1037/xlm0000564", len("10.1037/xlm00"))
        self.assertEqual(raw[i:i + n], "10.1037/xlm00 00564")


class TestReviewIsNotTheWork(unittest.TestCase):
    def tearDown(self):
        lc_common.set_transport(None)

    def test_book_review_doi_not_suggested(self):
        lc_common.Budget.exhausted = False
        review = oa_work("What Americans know about politics and why it matters",
                         ["Clem Brooks", "Michael X. Delli Carpini", "Scott Keeter"], 1997, "10.2307/2655098",
                         venue="Contemporary Sociology")
        review["type"] = "book-review"
        lc_common.set_transport(Mock([("doi.org/api/handles", 200, {"responseCode": 100}),
                                      ("search=", 200, {"results": [review]}),
                                      ("crossref.org/works?", 200, {"message": {"items": []}})]))
        out = verify_reference(ref("Delli Carpini, M. X., & Keeter, S. (1996). What Americans know about politics and "
                                   "why it matters. Yale University Press. https://doi.org/10.2307/j.ctt1cc2kv1"), Lookup())
        self.assertEqual(out["verdict"], "doi_not_registered")
        self.assertNotIn("correct_doi", out)
        self.assertTrue(any("review" in n for n in out["notes"]))


class TestNoPeriodAfterUrl(unittest.TestCase):
    def suggestions(self, raw):
        doc = {"format": "md", "source": "x.md", "body": [{"text": "See (Robitzsch et al., 2018).", "loc": "para 1"}],
               "references": [{"raw": raw, "loc": "para 2"}]}
        cit = lc_citations.extract_all(doc)
        b = lc_suggest.Builder(cit, "apa7")
        sty = {"findings": [{"reference_id": r["id"], "rule": "end_period"} for r in cit["references"]]}
        lc_suggest.style_suggestions(b, sty, "md", "md")
        return [s for s in b.out if s["reason"].startswith("The entry ends with a period")]

    def test_style_rule_quiet_too(self):
        import lc_style
        r = lc_citations.parse_reference("Robitzsch, A. (2018). TAM: Test analysis modules. https://github.com/alexanderr obitzsch/TAM")
        r["id"] = "R1"
        self.assertNotIn("end_period", [f["rule"] for f in lc_style.check_entry(r, "md", None)])

    def test_url_without_http_or_broken(self):
        self.assertEqual(self.suggestions("Robitzsch, A., Kiefer, T., & Wu, M. (2018). TAM: Test analysis modules. "
                                          "https://github.com/alexanderr obitzsch/TAM"), [])
        self.assertEqual(self.suggestions("American Psychological Association. (2020). APA guidelines. "
                                          "www.apa.org/about/policy/guidelines.pdf"), [])

    def test_still_asked_without_link(self):
        self.assertEqual(len(self.suggestions("Robitzsch, A., Kiefer, T., & Wu, M. (2018). TAM: Test analysis "
                                              "modules. R package")), 1)


class TestNarrativeColleagues(unittest.TestCase):
    def test_and_colleagues(self):
        doc = {"format": "md", "body": [{"text": "As Ruiz and colleagues (2019) showed, and Smith and her co-workers "
                                                 "(2020) agreed.", "loc": "para 1"}], "references": []}
        cits = lc_citations.extract_all(doc)["citations"]
        self.assertEqual([(c["raw"], c["names"], c["et_al"]) for c in cits],
                         [("Ruiz and colleagues (2019)", ["Ruiz"], True),
                          ("Smith and her co-workers (2020)", ["Smith"], True)])


class TestAuthorOrder(unittest.TestCase):
    def test_swapped_coauthors(self):
        r = ref("Sinharay, S., Russell, D., & Stern, H. S. (2001). The use of multiple imputation for the analysis of "
                "missing data. Psychological Methods, 6(4), 317–329.")
        rec = {"title": "The use of multiple imputation for the analysis of missing data.", "year": 2001,
               "authors": ["Sandip Sinharay", "Hal S. Stern", "Daniel W. Russell"], "volume": "6", "issue": "4"}
        d = discrepancies(r, rec, score(r, rec))
        self.assertTrue(any(x.startswith("author order: the database lists") for x in d), d)

    def test_same_order_no_note(self):
        r = ref("Sinharay, S., Stern, H. S., & Russell, D. (2001). The use of multiple imputation for the analysis of "
                "missing data. Psychological Methods, 6(4), 317–329.")
        rec = {"title": "The use of multiple imputation for the analysis of missing data.", "year": 2001,
               "authors": ["Sandip Sinharay", "Hal S. Stern", "Daniel W. Russell"], "volume": "06", "issue": "4"}
        self.assertEqual(discrepancies(r, rec, score(r, rec)), [])


class TestCopyElsewhere(unittest.TestCase):
    """The same manuscript in another folder is compared, but the earlier agent work is not reused."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="litcheck_151_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_not_carried_over(self):
        a, b = self.tmp / "a", self.tmp / "b"
        a.mkdir()
        b.mkdir()
        shutil.copy(HERE / "papers" / "bear24" / "manuscript.docx", a / "paper.docx")
        shutil.copy(HERE / "papers" / "bear24" / "manuscript.docx", b / "paper.docx")
        lc_run.main([str(a / "paper.docx"), "--skip-verify", "--no-annotate"])
        write_json(a / "paper_litcheck" / ".data" / "judgements.json", {"C7": {"verdict": "unclear"}})
        lc_run.main([str(b / "paper.docx"), "--skip-verify", "--no-annotate"])
        dd = b / "paper_litcheck" / ".data"
        cmp = read_json(dd / "compare.json")
        self.assertEqual(cmp["status"], "compared")
        self.assertTrue(cmp.get("not_carried_over"))
        self.assertFalse((dd / "judgements.json").exists())
        self.assertIn("not reused", (dd / "summary.txt").read_text())
        lc_compare.main([str(b / "paper_litcheck"), "--with", str(a / "paper_litcheck")])  # the user's word
        self.assertTrue((dd / "judgements.json").exists())


if __name__ == "__main__":
    unittest.main()
