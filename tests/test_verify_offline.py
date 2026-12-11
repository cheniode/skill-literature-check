"""Hallucination / metadata detection logic with a mocked HTTP layer (no network, deterministic)."""
import json
import unittest

import _base  # noqa: F401
import lc_common
from lc_citations import parse_reference
from lc_verify import Lookup, verify_reference


def oa_work(title, authors, year, doi=None, venue="Psychological Review", vol="63", issue="2", fp="81", lp="97"):
    return {"id": "https://openalex.org/W1", "doi": f"https://doi.org/{doi}" if doi else None, "title": title,
            "publication_year": year, "authorships": [{"author": {"display_name": a}} for a in authors],
            "primary_location": {"source": {"display_name": venue}}, "biblio": {"volume": vol, "issue": issue,
            "first_page": fp, "last_page": lp}, "type": "article", "is_retracted": False, "best_oa_location": None}


MILLER = oa_work("The magical number seven, plus or minus two: Some limits on our capacity for processing information.",
                 ["George A. Miller"], 1956, "10.1037/h0043158")
OTHER = oa_work("Love is patient: People are more willing to wait for things they like.",
                ["Annabelle R. Roberts", "Franklin Shaddy"], 2021, "10.1037/xge0000999", venue="JEP: General")


class Mock:
    def __init__(self, routes):
        self.routes = routes  # list of (substring, status, body_obj)
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        for sub, status, obj in self.routes:
            if sub in url:
                body = json.dumps(obj).encode() if not isinstance(obj, (bytes, str)) else (obj.encode() if isinstance(obj, str) else obj)
                return status, {"x-ratelimit-cost-usd": "0.001" if "search=" in url else "0",
                                "x-ratelimit-remaining-usd": "0.09"}, body
        return 404, {}, b"{}"


def ref(raw):
    r = parse_reference(raw)
    r["id"] = "R1"
    return r


class TestVerify(unittest.TestCase):
    def setUp(self):
        lc_common.Budget.exhausted = False
        lc_common.Budget.remaining_usd = None

    def tearDown(self):
        lc_common.set_transport(None)

    def run_with(self, routes, raw, **kw):
        m = Mock(routes)
        lc_common.set_transport(m)
        return verify_reference(ref(raw), Lookup(**kw)), m

    def test_verified_by_doi(self):
        out, m = self.run_with([("works/doi:10.1037/h0043158", 200, MILLER)],
                               "Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity "
                               "for processing information. Psychological Review, 63(2), 81–97. https://doi.org/10.1037/h0043158")
        self.assertEqual(out["verdict"], "verified")
        self.assertFalse(any("search=" in u for u in m.calls), "a DOI match must not spend a paid search")

    def test_doi_points_elsewhere(self):
        out, _ = self.run_with([("works/doi:10.1037/xge0000999", 200, OTHER), ("search=", 200, {"results": []}),
                                ("crossref.org/works?", 200, {"message": {"items": []}})],
                               "Zhang, W., & Li, H. (2019). Working memory capacity predicts risky choice. Journal of "
                               "Experimental Psychology: General, 148(5), 900–912. https://doi.org/10.1037/xge0000999")
        self.assertEqual(out["verdict"], "doi_mismatch")

    def test_doi_not_registered(self):
        out, _ = self.run_with([("doi.org/api/handles", 200, {"responseCode": 100}), ("search=", 200, {"results": []}),
                                ("crossref.org/works?", 200, {"message": {"items": []}})],
                               "Hendricks, L. M., & Okafor, T. (2021). Recursive attentional scaffolding. Journal of "
                               "Cognitive Architecture, 14(3), 233–251. https://doi.org/10.1016/j.jca.2021.03.007")
        self.assertEqual(out["verdict"], "doi_not_registered")

    def test_found_by_title_suggests_doi(self):
        out, _ = self.run_with([("search=", 200, {"results": [OTHER, MILLER]})],
                               "Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity "
                               "for processing information. Psychological Review, 63(2), 81–97.")
        self.assertEqual(out["verdict"], "verified")
        self.assertEqual(out["suggested_doi"], "10.1037/h0043158")

    def test_chimeric_authors(self):
        out, _ = self.run_with([("search=", 200, {"results": [MILLER]}), ("crossref.org/works?", 200, {"message": {"items": []}})],
                               "Smith, J. A., & Brown, K. (1956). The magical number seven, plus or minus two: Some limits on "
                               "our capacity for processing information. Psychological Review, 63(2), 81–97.")
        self.assertEqual(out["verdict"], "author_mismatch")

    def test_wrong_year_and_pages(self):
        out, _ = self.run_with([("search=", 200, {"results": [MILLER]})],
                               "Miller, G. A. (1959). The magical number seven, plus or minus two: Some limits on our capacity "
                               "for processing information. Psychological Review, 63(2), 91–107.")
        self.assertEqual(out["verdict"], "verified_with_issues")
        self.assertTrue(any(d.startswith("year") for d in out["discrepancies"]))
        self.assertTrue(any(d.startswith("pages") for d in out["discrepancies"]))

    def test_not_found(self):
        out, _ = self.run_with([("search=", 200, {"results": [OTHER]}), ("crossref.org/works?", 200, {"message": {"items": []}})],
                               "Quill, R. (2022). Entangled cognition in quantum classrooms. Journal of Imaginary Studies, 3(1), 1–20.")
        self.assertEqual(out["verdict"], "not_found")

    def test_web_not_checkable(self):
        out, _ = self.run_with([("search=", 200, {"results": []}), ("crossref.org/works?", 200, {"message": {"items": []}})],
                               "City Council. (2021). Annual parks report. https://example.org/parks")
        self.assertEqual(out["verdict"], "not_checkable")

    def test_budget_exhausted_falls_back_to_crossref(self):
        cr = {"message": {"items": [{"DOI": "10.1037/h0043158", "title": [MILLER["title"]], "author": [{"given": "George A.", "family": "Miller"}],
                                     "issued": {"date-parts": [[1956]]}, "container-title": ["Psychological Review"]}]}}
        out, m = self.run_with([("search=", 429, {"error": "Daily budget exceeded"}), ("crossref.org/works?", 200, cr)],
                               "Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity "
                               "for processing information. Psychological Review, 63(2), 81–97.")
        self.assertEqual(out["verdict"], "verified")
        self.assertIn("crossref:search", out["checked_in"])

    def test_everything_down_is_skipped_not_silent(self):
        out, _ = self.run_with([("search=", 503, "down"), ("crossref.org", 503, "down")],
                               "Miller, G. A. (1956). The magical number seven. Psychological Review, 63(2), 81–97.")
        self.assertEqual(out["verdict"], "skipped")


if __name__ == "__main__":
    unittest.main()
