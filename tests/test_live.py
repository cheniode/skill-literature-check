"""Live database tests (network). Run only when LITCHECK_LIVE=1 (onboarding sets it).

Cost: DOI lookups are free; at most ~3 OpenAlex searches (~$0.003). Responses are cached, so re-runs are free.
"""
import os
import unittest

import _base  # noqa: F401
import lc_common
from lc_citations import parse_reference
from lc_verify import Lookup, verify_reference

LIVE = os.environ.get("LITCHECK_LIVE") == "1"


def verify(raw):
    r = parse_reference(raw)
    r["id"] = "R1"
    return verify_reference(r, Lookup())


@unittest.skipUnless(LIVE, "set LITCHECK_LIVE=1 to run live database tests")
class TestLive(unittest.TestCase):
    def test_openalex_reachable(self):
        data, _ = lc_common.http_get_json("https://api.openalex.org/works/doi:10.1037/h0043158?select=id,title",
                                          headers={"Authorization": f"Bearer {lc_common.openalex_key()}"} if lc_common.openalex_key() else {})
        self.assertIn("magical number", data["title"].lower())

    def test_real_reference_by_doi(self):
        out = verify("Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity for "
                     "processing information. Psychological Review, 63(2), 81–97. https://doi.org/10.1037/h0043158")
        self.assertEqual(out["verdict"], "verified", out)

    def test_real_reference_by_title_search(self):
        out = verify("Cohen, J. (1992). A power primer. Psychological Bulletin, 112(1), 155–159.")
        self.assertEqual(out["verdict"], "verified", out)
        self.assertEqual(out.get("suggested_doi"), "10.1037/0033-2909.112.1.155")

    def test_fabricated_reference(self):
        out = verify("Hendricks, L. M., & Okafor, T. (2021). Recursive attentional scaffolding in bilingual working memory "
                     "consolidation. Journal of Cognitive Architecture, 14(3), 233–251. https://doi.org/10.1016/j.jca.2021.03.007")
        self.assertIn(out["verdict"], ("doi_not_registered", "not_found"), out)

    def test_chimeric_reference(self):
        out = verify("Smith, J. A., & Brown, K. (1956). The magical number seven, plus or minus two: Some limits on our "
                     "capacity for processing information. Psychological Review, 63(2), 81–97.")
        self.assertEqual(out["verdict"], "author_mismatch", out)


if __name__ == "__main__":
    unittest.main()
