"""Smoke test for onboarding: run the real pipeline once on one published paper and check that it works.

This is what onboarding runs by default (a few seconds, at most one paid OpenAlex search, $0.001).
The full test suite (run_tests.py) is for development; onboarding runs it only with --test-suite.

Steps:
  pipeline  lc_run.py on tests/papers/chen16bea/original.pdf (ACL 2016, CC BY 4.0) with --skip-verify:
            conversion, citation/reference extraction, matching, style rules, page checks, summary.
            The paper's known extraction results are in its case.json. Without a PDF text extractor the
            same checks run on a Word manuscript (bear24), and the PDF step is reported as skipped.
  live      (only with --live) verify two real references: one by DOI (free) and one by title search.

Prints JSON in the same shape as run_tests.py: {"total": {...}, "features": {...}}.

Usage: python3 smoke_test.py [--live]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
PAPERS = HERE / "papers"
PDF_CASE, DOCX_CASE = "chen16bea", "bear24"

FEATURES = {
    "smoke_pdf": "Pipeline on a published PDF (conversion, extraction, matching, style, summary)",
    "smoke_docx": "Pipeline on a Word manuscript",
    "smoke_live": "Live database check (OpenAlex, doi.org)",
}


def _pdf_reader() -> bool:
    if shutil.which("pdftotext"):
        return True
    sys.path.insert(0, str(SCRIPTS))
    try:
        import lc_common  # noqa: F401  (adds the private venv, if any)
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def run_pipeline(case_id: str, which: str) -> list:
    """Run lc_run.py as the agent does; return a list of (test, status, detail)."""
    case = json.loads((PAPERS / case_id / "case.json").read_text())
    src = PAPERS / case_id / case[which]
    exp = case["original_expect"] if which == "original" else None
    out = []
    with tempfile.TemporaryDirectory(prefix="litcheck-smoke-") as tmp:
        od = Path(tmp) / "out"
        cmd = [sys.executable, str(SCRIPTS / "lc_run.py"), str(src), "--out-dir", str(od), "--skip-verify", "--no-ocr", "--no-compare"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                               env={**os.environ, "LITCHECK_NO_REGISTER": "1"})
        except Exception as e:  # noqa: BLE001
            return [("run", "error", f"lc_run.py could not run: {e}")]
        if p.returncode != 0:
            return [("run", "error", f"lc_run.py exit code {p.returncode}: {(p.stderr or p.stdout)[-400:]}")]
        out.append(("run", "pass", ""))
        try:
            cit = json.loads((od / ".data" / "citations.json").read_text())
            m = json.loads((od / ".data" / "match.json").read_text())
        except Exception as e:  # noqa: BLE001
            return out + [("outputs", "error", f"result files missing or unreadable: {e}")]
        nref, ncit = len(cit["references"]), len(cit["citations"])
        if exp:
            ok = cit["mode"] == exp["mode"] and nref >= exp["min_references"] and ncit >= exp["min_citations"]
            out.append(("extraction", "pass" if ok else "fail",
                        "" if ok else f"found {nref} references and {ncit} citations ({cit['mode']}); expected at least "
                        f"{exp['min_references']} and {exp['min_citations']} ({exp['mode']})"))
            bad = [f["type"] for f in m["findings"] if f["type"] == "missing_reference"
                   or (f["type"] == "uncited_reference" and f.get("severity") != "info")]
            out.append(("matching", "pass" if not bad else "fail",
                        "" if not bad else f"{len(bad)} false missing/uncited findings on a paper that has none"))
        else:
            ok = nref >= 10 and ncit >= 10
            out.append(("extraction", "pass" if ok else "fail", "" if ok else f"only {nref} references and {ncit} citations found"))
        ok = (od / ".data" / "summary.txt").is_file() and (od / ".data" / "style.json").is_file()
        out.append(("summary", "pass" if ok else "fail", "" if ok else "summary.txt or style.json not written"))
        if src.suffix != ".pdf":  # annotated PDF copies need pypdf; Word, LaTeX and Markdown need nothing extra
            ok = any(od.glob(f"{src.stem}.litcheck.*"))
            out.append(("annotated_copy", "pass" if ok else "fail", "" if ok else "annotated copy not written"))
    return out


def run_live() -> list:
    sys.path.insert(0, str(SCRIPTS))
    from lc_citations import parse_reference
    from lc_verify import Lookup, verify_reference

    out = []
    for name, raw, want in (
        ("doi_lookup", "Miller, G. A. (1956). The magical number seven, plus or minus two: Some limits on our capacity for "
         "processing information. Psychological Review, 63(2), 81–97. https://doi.org/10.1037/h0043158", "verified"),
        ("title_search", "Cohen, J. (1992). A power primer. Psychological Bulletin, 112(1), 155–159.", "verified"),
    ):
        try:
            r = parse_reference(raw)
            r["id"] = "R1"
            v = verify_reference(r, Lookup())["verdict"]
            out.append((name, "pass" if v == want else "fail", "" if v == want else f"verdict {v}, expected {want}"))
        except Exception as e:  # noqa: BLE001
            out.append((name, "error", f"{type(e).__name__}: {e}"))
    return out


def run(live: bool) -> dict:
    records = {}
    if _pdf_reader():
        records["smoke_pdf"] = run_pipeline(PDF_CASE, "original")
    else:
        records["smoke_pdf"] = [("run", "skip", "no PDF text extractor (pdftotext or pypdf)")]
    records["smoke_docx"] = run_pipeline(DOCX_CASE, "manuscript")
    if live:
        records["smoke_live"] = run_live()
    features = {}
    for mod, recs in records.items():
        f = features.setdefault(mod, {"feature": FEATURES[mod], "pass": 0, "fail": 0, "skip": 0, "problems": []})
        for test, status, detail in recs:
            f["fail" if status in ("fail", "error") else status] += 1
            if status != "pass":
                f["problems"].append({"test": test, "status": status, "detail": detail})
    total = {k: sum(f[k] for f in features.values()) for k in ("pass", "fail", "skip")}
    return {"total": total, "features": features}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.live), indent=2))
