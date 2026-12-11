"""Run the test suite and report per feature (used by onboarding). Prints JSON.

Usage: python3 run_tests.py [--live] [--json]
"""
import argparse
import contextlib
import json
import os
import sys
import unittest
from pathlib import Path

FEATURES = {
    "test_extract": "In-text citation extraction",
    "test_match": "Citation <-> reference matching",
    "test_style": "Reference parsing and APA 7 style rules",
    "test_styles": "IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date rules",
    "test_verify_offline": "Fabricated-reference detection logic",
    "test_convert": "Format conversion (Markdown, DOCX, LaTeX, PDF, OCR)",
    "test_pages": "Page-number checks",
    "test_keys": "OpenAlex API-key storage and request handling",
    "test_annotate": "Annotated copy of the manuscript (comments on citations and entries)",
    "test_odt": "OpenDocument text (.odt) input and annotated .odt copy",
    "test_compare": "Comparison with an earlier run of the same manuscript (found by content)",
    "test_fixes_151": "Regressions from the skill-vs-no-skill evaluation (volume, DOI, URL period, colleagues, author order)",
    "test_suggest": "Suggested corrections as tracked changes (Word, LaTeX, .bib, Markdown, Word version of a PDF)",
    "test_papers": "End-to-end on 25 published CC BY papers with planted problems",
    "test_own_papers": "End-to-end on the user's own papers (skipped if not configured)",
    "test_live": "Live database checks (OpenAlex, Crossref, doi.org)",
}


class Collect(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.records = []

    def addSuccess(self, t):
        super().addSuccess(t)
        self.records.append((t.id(), "pass", ""))

    def addFailure(self, t, err):
        super().addFailure(t, err)
        self.records.append((t.id(), "fail", self._exc_info_to_string(err, t)[-600:]))

    def addError(self, t, err):
        super().addError(t, err)
        self.records.append((t.id(), "error", self._exc_info_to_string(err, t)[-600:]))

    def addSkip(self, t, reason):
        super().addSkip(t, reason)
        self.records.append((t.id(), "skip", reason))


def run(live: bool) -> dict:
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    if live:
        os.environ["LITCHECK_LIVE"] = "1"
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for mod in FEATURES:
        if mod == "test_live" and not live:
            continue
        suite.addTests(loader.loadTestsFromName(mod))
    with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):  # stdout carries only the JSON
        runner = unittest.TextTestRunner(stream=devnull, resultclass=Collect, verbosity=0)
        res = runner.run(suite)
    features = {}
    for tid, status, detail in res.records:
        mod = tid.split(".")[0]
        f = features.setdefault(mod, {"feature": FEATURES.get(mod, mod), "pass": 0, "fail": 0, "skip": 0, "problems": []})
        key = "fail" if status in ("fail", "error") else status
        f[key] += 1
        if status != "pass":
            f["problems"].append({"test": tid.split(".", 1)[1], "status": status, "detail": detail.strip()})
    total = {k: sum(f[k] for f in features.values()) for k in ("pass", "fail", "skip")}
    return {"total": total, "features": features}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.live), indent=2))
