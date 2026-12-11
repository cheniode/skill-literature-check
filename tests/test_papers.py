"""End-to-end tests on real published papers (CC BY 4.0) with planted problems: tests/papers/<id>/.

For each paper:
  * original.pdf  - the published paper, unchanged. The checker must find exactly the genuine problems recorded
                    in case.json (usually none), and roughly all of its citations and references.
  * manuscript.*  - an edited version (DOCX, LaTeX or Markdown) with about ten planted problems. Every planted
                    problem must be reported, and nothing else beyond the genuine ones.
Live verification of the planted chimeric, fabricated, wrong-DOI and altered-title entries runs only with
LITCHECK_LIVE=1 (DOI lookups are free; each not-found entry costs a few OpenAlex searches).
"""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE / "papers"))

from build_fixtures import check_expectations, expected_sets, run_checks, summarize  # noqa: E402

LIVE = os.environ.get("LITCHECK_LIVE") == "1"
ROOT = HERE / "papers"


def load_cases():
    return [json.loads(p.read_text()) for p in sorted(ROOT.glob("*/case.json"))]


class PaperCase(unittest.TestCase):
    case: dict = {}
    _cache: dict = {}

    @classmethod
    def res(cls, which):
        key = (cls.case["id"], which)
        if key not in PaperCase._cache:
            name = cls.case["original"] if which == "original" else cls.case["manuscript"]
            PaperCase._cache[key] = run_checks(ROOT / cls.case["id"] / name)
        return PaperCase._cache[key]

    # ---- the published original
    def test_original_extraction(self):
        r, e = self.res("original"), self.case["original_expect"]
        self.assertEqual(r["cit"]["mode"], e["mode"])
        self.assertGreaterEqual(len(r["cit"]["references"]), e["min_references"])
        self.assertGreaterEqual(len(r["cit"]["citations"]), e["min_citations"])

    def test_original_only_genuine_problems(self):
        s, e = summarize(self.res("original")), self.case["original_expect"]
        self.assertEqual([list(x) for x in s["missing"]], e["missing"], "missing references differ from the genuine ones")
        self.assertEqual([list(x) for x in s["uncited"]], e["uncited"], "uncited references differ from the genuine ones")

    # ---- the edited manuscript
    def test_planted_problems_detected(self):
        errs = check_expectations(self.res("manuscript"), self.case["changes"])
        self.assertEqual(errs, [], "\n".join(errs))

    def test_no_unexpected_findings(self):
        s = summarize(self.res("manuscript"))
        pm, pu = expected_sets(self.case["changes"])
        base = self.case["manuscript_expect"]["baseline"]
        bm, bu = {tuple(x) for x in base["missing"]}, {tuple(x) for x in base["uncited"]}
        extra_m = [x for x in map(tuple, s["missing"]) if x not in pm | bm]
        extra_u = [x for x in map(tuple, s["uncited"]) if x not in pu | bu
                   and not any(x[0] == "raw" and p[0] == "raw" and x[1].startswith(p[1][:50]) for p in pu)]
        self.assertEqual(extra_m + extra_u, [])

    @unittest.skipUnless(LIVE, "live database test (set LITCHECK_LIVE=1)")
    def test_verify_live(self):
        from lc_verify import verify_all

        res = self.res("manuscript")
        refs = res["cit"]["references"]
        want = {}
        for ch in self.case["changes"]:
            e = ch["expect"].get("verify")
            if not e:
                continue
            r = next((r for r in refs if r["raw"].startswith(e["ref_contains"][:50])), None)
            self.assertIsNotNone(r, f"{ch['id']}: reference not extracted")
            want[r["id"]] = (ch, e)
        if not want:
            self.skipTest("nothing to verify")
        v = {x["id"]: x for x in verify_all(res["cit"], only_ids=set(want), log=None)["results"]}
        fails = []
        for rid, (ch, e) in want.items():
            got = v[rid]
            if got["verdict"] not in e["verdict_in"]:
                fails.append(f"{ch['id']} {ch['kind']}: verdict {got['verdict']} not in {e['verdict_in']} ({got['notes']})")
                continue
            if e.get("correct_doi"):
                notes = " ".join(got["notes"]).lower() + str(got.get("correct_doi") or "").lower()
                if e["correct_doi"].lower() not in notes:
                    fails.append(f"{ch['id']}: correct DOI {e['correct_doi']} not suggested")
            if e.get("discrepancy_contains"):
                if not any(e["discrepancy_contains"] in d.lower() for d in got["discrepancies"]):
                    fails.append(f"{ch['id']}: no '{e['discrepancy_contains']}' discrepancy ({got['discrepancies']})")
        self.assertEqual(fails, [], "\n".join(fails))


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for case in load_cases():
        cls = type(f"Paper_{case['id']}", (PaperCase,), {"case": case})
        suite.addTests(loader.loadTestsFromTestCase(cls))
    return suite


if __name__ == "__main__":
    unittest.main()
