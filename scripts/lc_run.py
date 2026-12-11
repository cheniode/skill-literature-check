"""Run the whole literature check on one manuscript and write OUT_DIR/report.md (+ JSON files).

Usage:
  python3 lc_run.py MANUSCRIPT [--out-dir DIR] [--style apa7|ieee|vancouver|acl|lncs|chicago|other] [--fulltext-dir DIR] [--download-oa]
                    [--skip-verify] [--max-searches N] [--no-crossref] [--no-ocr]

Steps: convert -> extract citations/references -> match -> verify (OpenAlex/Crossref) -> style -> pages -> report
       -> annotated copy of the manuscript (<name>.litcheck.<ext>: a comment on every citation and reference entry)
Exit code 0 even when problems are found; 2 if the manuscript could not be read.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lc_citations  # noqa: E402
import lc_convert  # noqa: E402
import lc_match  # noqa: E402
import lc_pages  # noqa: E402
import lc_export  # noqa: E402
import lc_report  # noqa: E402
import lc_style  # noqa: E402
import lc_styles  # noqa: E402
import lc_annotate  # noqa: E402
import lc_compare  # noqa: E402
import lc_verify  # noqa: E402
from lc_common import data_dir, home_dir, read_json, write_json  # noqa: E402


def log(*a, **k):
    print(*a, file=sys.stderr, **{x: y for x, y in k.items() if x != "file"})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manuscript")
    ap.add_argument("--out-dir")
    ap.add_argument("--compare-with", metavar="PATH",
                    help="compare with this earlier run (its output folder, or the earlier manuscript); default: "
                         "the earlier run of the same document, found by content")
    ap.add_argument("--no-compare", action="store_true", help="do not compare with an earlier run")
    ap.add_argument("--no-suggestions", action="store_true",
                    help="comments only: no suggested corrections (tracked changes) in the annotated copy")
    ap.add_argument("--docx", action="store_true",
                    help="PDF input: also write a Word version of the text with comments and tracked changes")
    ap.add_argument("--no-annotate", action="store_true",
                    help="do not write the annotated copy of the manuscript (<name>.litcheck.<ext>)")
    ap.add_argument("--style", default="apa7", help="apa7, ieee, vancouver, acl, lncs, chicago (rule-based checks), or any other name (agent review)")
    ap.add_argument("--fulltext-dir", help="folder with PDFs of cited works, for page-number checks")
    ap.add_argument("--download-oa", action="store_true", help="download open-access PDFs for page checks")
    ap.add_argument("--skip-verify", action="store_true")
    ap.add_argument("--max-searches", type=int)
    ap.add_argument("--no-crossref", action="store_true")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--report-format", nargs="+", choices=["none", "auto"] + list(lc_export.FORMATS), default=["none"],
                    help="also write the full report: auto = same format as the manuscript (Word->Word, LaTeX->LaTeX, "
                         "PDF->Word), or md docx tex html pdf. Default: none (the annotated copy and summary.txt only; "
                         "the report can be written later with lc_report.py OUT_DIR --format ...)")
    a = ap.parse_args(argv)

    ms = Path(a.manuscript).resolve()
    if not ms.exists():
        log(f"Manuscript not found: {ms}")
        return 2
    out = Path(a.out_dir) if a.out_dir else ms.parent / f"{ms.stem}_litcheck"
    out.mkdir(parents=True, exist_ok=True)
    dd = data_dir(out, create=True)  # work files (JSON, summary.txt) go here, hidden from the user
    state = home_dir() / "onboarding.json"
    if not state.exists():
        log("WARNING: onboarding has not been run in this environment (python3 lc_onboard.py).")
    else:
        st = read_json(state)
        if st.get("status") != "ok":
            log(f"WARNING: last onboarding reported problems: {', '.join(st.get('problems', []))[:300]}")

    t0 = time.time()
    log(f"1/6 Converting {ms.name} ...")
    try:
        doc = lc_convert.convert(ms, allow_ocr=not a.no_ocr)
    except SystemExit as e:
        log(str(e))
        return 2
    prev = lc_compare.archive(out)  # the previous run in this folder -> .data/history/<time>/
    write_json(dd / "document.json", doc)
    for w in doc["warnings"]:
        log("   warning:", w)

    log("2/6 Extracting citations and reference entries ...")
    cit = lc_citations.extract_all(doc)
    write_json(dd / "citations.json", cit)
    log(f"   {len(cit['citations'])} citations, {len(cit['references'])} references, mode={cit['mode']}")

    log("3/6 Matching citations to references ...")
    style = "apa7" if a.style.lower().replace(" ", "") in ("apa", "apa7") else (lc_styles.resolve(a.style) or a.style)
    guess, share = lc_styles.detect(cit["references"]) if cit["mode"] != "latex" else (None, 0)
    if guess and share >= 0.6 and guess != style:
        log(f"   NOTE: most reference entries look like {guess.upper() if len(guess) <= 4 else guess.capitalize()} "
            f"style ({share:.0%}), but the style is '{style}'. If that is the required style, re-run with --style {guess}.")
    m = lc_match.match(cit, style)
    write_json(dd / "match.json", m)
    log(f"   {m['summary']}")

    ver = None
    if not a.skip_verify:
        log("4/6 Verifying references (OpenAlex -> Crossref -> doi.org) ...")
        only = None
        if cit["mode"] == "latex" and not any(c.get("key") == "*" for c in cit["citations"]):
            # BibTeX/biber print only cited entries: don't spend searches on unused .bib entries
            only = {rid for rid, cs in m["cited_by"].items() if cs}
        ver = lc_verify.verify_all(cit, use_crossref=not a.no_crossref, max_searches=a.max_searches,
                                   only_ids=only, log=log)
        write_json(dd / "verify.json", ver)
        log(f"   {ver['counts']}  (OpenAlex searches: {ver['openalex_searches']}, ~${ver['openalex_spent_usd']})")
    else:
        log("4/6 Verification skipped (--skip-verify)")
        (dd / "verify.json").unlink(missing_ok=True)

    rules = style == "apa7" or style in lc_styles.STYLES
    name = "APA 7" if style == "apa7" else lc_styles.STYLES[style]["name"] if rules else style
    want = "author-date" if style == "apa7" else lc_styles.STYLES[style]["mode"] if rules else None
    if rules and cit["mode"] in ("numeric", "author-date") and cit["mode"] != want:
        log(f"5/6 {name} rules not applied: the manuscript uses {cit['mode']} citations, but {name} uses {want} "
            "citations. Check the required style (--style).")
        (dd / "style.json").unlink(missing_ok=True)
    elif rules:
        log(f"5/6 Checking {name} formatting ...")
        sty = lc_style.check_all(cit, ver, doc["format"], doc.get("latex"), style)
        write_json(dd / "style.json", sty)
    else:
        log(f"5/6 Style '{style}': no rule set; the agent reviews entries against the style guide.")
        (dd / "style.json").unlink(missing_ok=True)

    log("6/6 Checking page numbers ...")
    pg = lc_pages.check_pages(cit, m, ver or {}, a.fulltext_dir, a.download_oa)
    write_json(dd / "pages.json", pg)
    log(f"   {pg['counts']}")

    if not a.no_compare:
        try:
            lc_compare.auto(out, prev, a.compare_with, log=log)
        except Exception as e:  # noqa: BLE001  (never fail the run because of the comparison)
            log(f"   comparison with the earlier run failed: {e}")

    ann = None
    if not a.no_annotate:
        try:
            ann = lc_annotate.annotate(out, log=log, suggest=not a.no_suggestions)
            if a.docx and doc["format"] == "pdf":
                ann2 = lc_annotate.annotate(out, log=log, suggest=not a.no_suggestions, as_docx=True)
                ann = ann2 or ann
        except Exception as e:  # noqa: BLE001  (never fail the run because of the copy)
            log(f"   annotated copy failed: {e}")
    try:
        lc_compare.register(out)
    except Exception as e:  # noqa: BLE001
        log(f"   could not register the run for later comparison: {e}")
    summary = lc_report.brief(out)
    (dd / "summary.txt").write_text(summary)
    written = []
    fmts = [f for f in a.report_format if f != "none"]
    if fmts:
        (dd / "report.md").write_text(lc_report.render(out))
        fmts = [lc_export.DEFAULT_FOR_INPUT.get(doc["format"], "md") if f == "auto" else f for f in fmts]
        for f in dict.fromkeys(fmts):
            try:
                written.append(lc_export.export(dd / "report.md", f, out / f"report.{f}"))
            except RuntimeError as e:
                log(f"   could not write the {f} report: {e}")
    log(f"Done in {time.time() - t0:.1f}s")
    log("")
    for line in summary.rstrip().splitlines():
        log(line)
    log("")
    log(f"Full report on request: python3 {Path(__file__).parent / 'lc_report.py'} {out} --format auto|md|docx|tex|html|pdf")
    for p in ([ann] if ann else []) + [dd / "summary.txt"] + written:
        print(str(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
