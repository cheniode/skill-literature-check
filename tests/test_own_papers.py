"""Tests on the user's own published papers (see own_papers/cases.json).

Skipped when the papers folder is not available (own_papers/config.json or LITCHECK_OWN_PAPERS).
Live verification of the planted references runs only with LITCHECK_LIVE=1.
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import _base  # noqa: F401  (paths, isolated state)

sys.path.insert(0, str(Path(__file__).resolve().parent / "own_papers"))
import build  # noqa: E402
from lc_citations import extract_all  # noqa: E402
from lc_convert import convert  # noqa: E402
from lc_match import match  # noqa: E402
from lc_pages import check_pages  # noqa: E402
from lc_style import check_all  # noqa: E402

PAPERS = build.papers_dir()
LIVE = os.environ.get("LITCHECK_LIVE") == "1"
_CACHE: dict = {}


def run_case(case: dict) -> dict:
    """Convert (building the edited manuscript first if needed), extract and match; cached per case."""
    if case["id"] in _CACHE:
        return _CACHE[case["id"]]
    tmp = Path(tempfile.mkdtemp(prefix="litcheck_own_"))
    src = build.build_manuscript(case, tmp) if case["kind"] == "edited" else PAPERS / case["paper"]
    doc = convert(src, allow_ocr=False)
    cit = extract_all(doc)
    res = {"tmp": tmp, "src": src, "doc": doc, "cit": cit, "match": match(cit, doc=doc)}
    _CACHE[case["id"]] = res
    return res


def missing_pairs(res) -> list:
    cm = {c["id"]: c for c in res["cit"]["citations"]}
    out = set()
    for f in res["match"]["findings"]:
        if f["type"] == "missing_reference":
            c = cm[f["citation_ids"][0]]
            out.add((" ".join(c.get("names") or [str(c.get("number"))]), str(c.get("year"))))
    return sorted(out)


def uncited_raws(res) -> list:
    rm = {r["id"]: r for r in res["cit"]["references"]}
    return [rm[f["reference_ids"][0]]["raw"] for f in res["match"]["findings"]
            if f["type"] == "uncited_reference" and f["severity"] != "info"]


class OwnPaperCase(unittest.TestCase):
    case: dict = {}

    def setUp(self):
        if PAPERS is None:
            self.skipTest("own papers folder not configured (tests/own_papers/config.json or LITCHECK_OWN_PAPERS)")
        if not (PAPERS / self.case["paper"]).exists():
            self.skipTest(f"{self.case['paper']} not in {PAPERS}")
        if not (shutil.which("pdftotext") or _has_pypdf()):
            self.skipTest("no PDF text extractor")
        self.res = run_case(self.case)
        self.exp = self.case["expect"]

    def test_counts_and_mode(self):
        cit = self.res["cit"]
        if "mode" in self.exp:
            self.assertEqual(cit["mode"], self.exp["mode"])
        self.assertGreaterEqual(len(cit["references"]), self.exp.get("min_references", 1))
        self.assertGreaterEqual(len(cit["citations"]), self.exp.get("min_citations", 1))

    def test_missing_references(self):
        want = self.exp.get("missing_exact", self.exp.get("missing"))
        if want is None:
            self.skipTest("no expectation")
        got = missing_pairs(self.res)
        self.assertEqual(sorted(tuple(x) for x in want), got, f"missing references: {got}")

    def test_uncited_references(self):
        want = self.exp.get("uncited_exact", self.exp.get("uncited"))
        if want is None:
            self.skipTest("no expectation")
        got = uncited_raws(self.res)
        self.assertEqual(len(want), len(got), f"uncited: {[g[:60] for g in got]}")
        for w in want:
            self.assertTrue(any(w in g for g in got), f"{w!r} not reported as uncited: {[g[:60] for g in got]}")

    def test_intext_findings(self):
        cm = {c["id"]: c for c in self.res["cit"]["citations"]}
        for e in self.exp.get("findings", []):
            hits = [f for f in self.res["match"]["findings"] if f["type"] == e["type"]
                    and any(e["cite_names"] in " ".join(cm[i].get("names") or []) for i in f["citation_ids"])]
            self.assertTrue(hits, f"no {e['type']} finding for {e['cite_names']}")

    def test_style(self):
        if not self.exp.get("style"):
            self.skipTest("no expectation")
        st = check_all(self.res["cit"], None, self.res["doc"]["format"])
        rm = {r["id"]: r for r in self.res["cit"]["references"]}
        for e in self.exp["style"]:
            hits = [f for f in st["findings"] if f["rule"] == e["rule"] and f.get("reference_id")
                    and e["ref_contains"] in rm[f["reference_id"]]["raw"]]
            self.assertTrue(hits, f"no style finding {e['rule']} for {e['ref_contains']}")

    def test_pages(self):
        if not self.exp.get("pages"):
            self.skipTest("no expectation")
        ft = build.fulltext_dir(self.case, self.res["tmp"])
        pr = check_pages(self.res["cit"], self.res["match"], {}, fulltext_dir=str(ft) if ft else None)
        by = {}
        for c in pr["checks"]:
            by.setdefault(c["pages_cited"], c)
        for e in self.exp["pages"]:
            c = by.get(e["pages_cited"])
            self.assertIsNotNone(c, f"no page check for {e['pages_cited']}: {sorted(by)}")
            self.assertEqual(c["status"], e["status"], f"{e['pages_cited']}: {c.get('detail')}")
            if e.get("detail_contains"):
                self.assertIn(e["detail_contains"], c.get("detail") or "")
            if e["status"] == "manual_check_required":
                self.assertIn(c, pr["manual"])

    @unittest.skipUnless(LIVE, "live database test (set LITCHECK_LIVE=1)")
    def test_verify_live(self):
        if not self.exp.get("verify_live"):
            self.skipTest("no expectation")
        from lc_verify import verify_all

        refs = self.res["cit"]["references"]
        want = {}
        for e in self.exp["verify_live"]:
            r = next((r for r in refs if e["ref_contains"] in r["raw"]), None)
            self.assertIsNotNone(r, f"reference {e['ref_contains']!r} not extracted")
            want[r["id"]] = e
        v = {x["id"]: x for x in verify_all(self.res["cit"], only_ids=set(want), log=None)["results"]}
        for rid, e in want.items():
            self.assertIn(v[rid]["verdict"], e["verdict_in"], f"{e['ref_contains']}: {v[rid]}")
            if e.get("correct_doi"):
                notes = " ".join(v[rid]["notes"]) + str(v[rid].get("correct_doi") or "")
                self.assertIn(e["correct_doi"], notes.lower())


def _has_pypdf():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for case in build.load_cases():
        cls = type(f"Case_{case['id']}", (OwnPaperCase,), {"case": case})
        suite.addTests(loader.loadTestsFromTestCase(cls))
    return suite


if __name__ == "__main__":
    unittest.main()
