"""Render the full report (on request) from the JSON results in an output directory.
The default output of a run is the annotated copy of the manuscript plus a brief summary (summary.txt, see brief()).

Agent judgements on paraphrase page checks can be added in OUT_DIR/.data/judgements.json:
  {"C12": {"verdict": "supported" | "not_supported" | "unclear", "note": "..."}}
then re-run:  python3 lc_report.py OUT_DIR
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import data_dir, read_json  # noqa: E402

VERDICT_ORDER = ["doi_not_registered", "not_found", "author_mismatch", "doi_mismatch", "uncertain",
                 "verified_with_issues", "skipped", "not_checkable", "verified"]
VERDICT_TEXT = {
    "doi_not_registered": "🔴 DOI does not exist",
    "not_found": "🔴 Not found in any database",
    "author_mismatch": "🔴 Title exists, authors differ",
    "doi_mismatch": "🔴 DOI points to a different work",
    "uncertain": "🟠 Weak match – check",
    "verified_with_issues": "🟡 Found, metadata differs",
    "skipped": "⚪ NOT checked",
    "not_checkable": "⚪ Check by hand",
    "verified": "🟢 Verified",
}
SEV = {"error": "🔴", "warning": "🟡", "info": "ℹ️"}


def _load(d: Path, name):
    p = data_dir(d) / name
    return read_json(p) if p.exists() else None


def _esc(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def render(out_dir: str | Path) -> str:
    d = Path(out_dir)
    doc = _load(d, "document.json") or {}
    cit = _load(d, "citations.json") or {"citations": [], "references": [], "mode": "?"}
    match = _load(d, "match.json") or {"findings": [], "summary": {}}
    ver = _load(d, "verify.json")
    sty = _load(d, "style.json")
    pages = _load(d, "pages.json")
    judg = _load(d, "judgements.json") or {}
    refs = {r["id"]: r for r in cit["references"]}
    L = []
    L.append(f"# Literature check report\n\n**Manuscript:** `{doc.get('source', '?')}` ({doc.get('format', '?')}) · "
             f"**Citation mode:** {cit.get('mode')} · **In-text citations:** {len(cit['citations'])} · "
             f"**Reference entries:** {len(cit['references'])}\n")

    # ------------------------------------------------ summary
    s = match.get("summary", {})
    rows = [("Citations without a reference entry", s.get("missing_reference", 0)),
            ("Reference entries never cited", s.get("uncited_reference", 0))]
    if ver:
        bad = sum(ver["counts"].get(k, 0) for k in ("doi_not_registered", "not_found", "author_mismatch", "doi_mismatch"))
        rows.append(("References that may be fabricated or wrong (red)", bad))
        rows.append(("References not verified automatically (check by hand)",
                     sum(ver["counts"].get(k, 0) for k in ("uncertain", "skipped", "not_checkable"))))
    if sty:
        rows.append(("Style problems (errors / warnings)",
                     f"{sum(1 for f in sty['findings'] if f['severity'] == 'error')} / "
                     f"{sum(1 for f in sty['findings'] if f['severity'] == 'warning')}"))
    intext_style = [f for f in match.get("findings", []) if f["type"] not in ("missing_reference", "uncited_reference")]
    rows.append(("In-text citation issues", len(intext_style)))
    if pages:
        c = pages["counts"]
        rows.append(("Page numbers confirmed", c.get("ok", 0)))
        rows.append(("Page-number problems", sum(c.get(k, 0) for k in ("out_of_range", "page_mismatch", "quote_not_found", "quote_page_missing"))))
        rows.append(("**Page numbers YOU must check by hand**", f"**{c.get('manual_check_required', 0)}**"))
        rows.append(("Paraphrase page checks needing judgement",
                     sum(1 for j in pages["needs_judgement"] if j["citation_id"] not in judg)))
    L.append("## Summary\n\n| Check | Result |\n|---|---|")
    L += [f"| {a} | {b} |" for a, b in rows]
    L.append("")
    import lc_compare
    L += lc_compare.report_section(_load(d, "compare.json"))

    # ------------------------------------------------ matching
    L.append("## 1. In-text citations ↔ reference list\n")
    miss = [f for f in match["findings"] if f["type"] == "missing_reference"]
    unc = [f for f in match["findings"] if f["type"] == "uncited_reference"]
    if not miss and not [u for u in unc if u["severity"] != "info"]:
        L.append("✅ Every citation has a reference entry and every entry is cited.\n")
    if miss:
        L.append("### Citations without a reference entry\n\n| Where | Citation | Suggestion |\n|---|---|---|")
        cmap = {c["id"]: c for c in cit["citations"]}
        for f in miss:
            c = cmap[f["citation_ids"][0]]
            L.append(f"| {_esc(c['loc'])} | {_esc(c.get('raw') or c.get('key'))} | {_esc(f.get('suggestion') or '')} |")
        L.append("")
    if unc:
        L.append("### Reference entries not cited\n\n| Entry | Note |\n|---|---|")
        for f in unc:
            r = refs[f["reference_ids"][0]]
            L.append(f"| {_esc(r.get('raw')[:150])} | {_esc(f['message'] if f['severity'] == 'info' else '')} |")
        L.append("")
    amb = [f for f in match["findings"] if f["type"] in ("ambiguous_citation", "year_suffix_mismatch")]
    for f in amb:
        L.append(f"- 🟡 {_esc(f['where'])}: {f['message']}")
    if amb:
        L.append("")

    # ------------------------------------------------ verification
    L.append("## 2. Do the references exist? (database check)\n")
    if not ver:
        L.append("⚠️ **Not run.** References were not checked against literature databases.\n")
    else:
        L.append(f"Checked with OpenAlex (first), Crossref and the DOI registry. OpenAlex searches: {ver['openalex_searches']}, "
                 f"cost ≈ ${ver['openalex_spent_usd']:.3f}, API key: {'yes' if ver['api_key_used'] else 'no'}.\n")
        for w in ver.get("warnings", []):
            L.append(f"> ⚠️ {w}\n")
        L.append("| Ref | Result | Entry | Details |\n|---|---|---|---|")
        for v in sorted(ver["results"], key=lambda x: VERDICT_ORDER.index(x["verdict"]) if x["verdict"] in VERDICT_ORDER else 99):
            det = list(v.get("notes", [])) + list(v.get("discrepancies", []))
            m = v.get("match")
            if m and v["verdict"] in ("author_mismatch", "uncertain", "doi_mismatch"):
                det.append(f"Closest record: '{m.get('title')}' – {', '.join(m.get('authors', [])[:3])} ({m.get('year')})"
                           + (f", doi {m['doi']}" if m.get("doi") else ""))
            if v["verdict"] == "verified" and not det:
                det = ["–"]
            r = refs.get(v["id"], {})
            L.append(f"| {v['id']} | {VERDICT_TEXT.get(v['verdict'], v['verdict'])} | {_esc((r.get('raw') or '')[:110])} | {_esc('; '.join(det))} |")
        L.append("\n_A 'not found' result is strong evidence for journal articles, weaker for books, reports and "
                 "non-English works. Confirm red items in a library catalogue before deleting them._\n")

    # ------------------------------------------------ style
    import lc_styles
    sname = None if sty is None else "APA 7" if sty.get("style", "apa7") == "apa7" else lc_styles.STYLES.get(sty["style"], {}).get("name", sty["style"])
    L.append(f"## 3. Citation style ({sname or 'no rule set'})\n")
    if sty is None:
        L.append("Style check not run (no rule set for this style, or the citation mode does not fit it – the agent "
                 "reviews entries against the style guide).\n")
    else:
        if sty.get("note"):
            L.append(f"> {sty['note']}\n")
        if not sty["findings"]:
            L.append("✅ No reference-list style problems found by the automatic rules.\n")
        else:
            L.append("### Reference list\n\n| | Entry / location | Problem |\n|---|---|---|")
            for f in sty["findings"]:
                L.append(f"| {SEV[f['severity']]} | {_esc(f.get('entry')[:90] or f.get('where'))} | {_esc(f['message'])} |")
            L.append("")
    if intext_style:
        L.append("### In-text citations\n\n| | Where | Citation | Problem |\n|---|---|---|---|")
        cmap = {c["id"]: c for c in cit["citations"]}
        for f in intext_style:
            if f["type"] in ("ambiguous_citation", "year_suffix_mismatch"):
                continue
            c = cmap.get(f["citation_ids"][0]) if f["citation_ids"] else {}
            L.append(f"| {SEV.get(f['severity'], '')} | {_esc(c.get('loc'))} | {_esc(c.get('raw') or c.get('key'))} | {_esc(f['message'])} |")
        L.append("")

    # ------------------------------------------------ pages
    L.append("## 4. Page numbers in citations\n")
    if not pages:
        L.append("Not run.\n")
    else:
        probs = [c for c in pages["checks"] if c["status"] in ("out_of_range", "page_mismatch", "quote_not_found", "quote_page_missing", "skipped")]
        oks = [c for c in pages["checks"] if c["status"] == "ok"]
        if probs:
            L.append("### Problems\n\n| Where | Citation | Problem |\n|---|---|---|")
            for c in probs:
                L.append(f"| {_esc(c['where'])} | {_esc(c['citation'])} | {_esc(c['detail'])} |")
            L.append("")
        if oks:
            L.append("### Confirmed\n")
            for c in oks:
                L.append(f"- 🟢 {c['where']}: {_esc(c['citation'])} – {c['detail']} ({c.get('fulltext')})")
            L.append("")
        js = pages.get("needs_judgement", [])
        if js:
            L.append("### Paraphrases checked against the cited page\n\n| Where | Citation | Verdict | Note |\n|---|---|---|---|")
            for j in js:
                jj = judg.get(j["citation_id"])
                verdict = {"supported": "🟢 supported", "not_supported": "🔴 not supported", "unclear": "🟠 unclear"}.get(
                    (jj or {}).get("verdict"), "⏳ awaiting judgement")
                L.append(f"| {_esc(j['where'])} | {_esc(j['citation'])} | {verdict} | {_esc((jj or {}).get('note') or '')} |")
            L.append("")
        man = pages.get("manual", [])
        if man:
            L.append("### ✋ Check these page numbers yourself (no full text was available)\n\n"
                     "Open each source and confirm that the cited page contains the quoted or paraphrased content. "
                     "Or put the PDFs in a folder and re-run with `--fulltext-dir`.\n")
            L.append("| Where | Citation | Pages | Quote / claim | Source |\n|---|---|---|---|---|")
            for m in man:
                h = m.get("source_hint") or {}
                src = h.get("doi_url") or h.get("open_access_pdf") or h.get("title") or ""
                txt = ('"' + m["quote"][:120] + '"') if m.get("quote") else (m.get("claim") or "")[:160]
                L.append(f"| {_esc(m['where'])} | {_esc(m['citation'])} | {_esc(m.get('pages_cited'))} | {_esc(txt)} | {_esc(src)} |")
            L.append("")
        for n in pages.get("notes", []):
            L.append(f"- ℹ️ {n}")
        if pages.get("notes"):
            L.append("")
        if not pages["checks"]:
            L.append("No citations with page numbers or direct quotations were found.\n")

    # ------------------------------------------------ limitations
    warns = list(doc.get("warnings", []))
    if warns:
        L.append("## Conversion warnings and limitations\n")
        L += [f"- ⚠️ {w}" for w in warns]
        L.append("")
    L.append("---\n_Automatic checks can miss problems and raise false alarms. Treat 🔴 as 'look at this now', 🟡 as "
             "'probably needs fixing', and ✋ as work only a human with access to the sources can do._")
    return "\n".join(L) + "\n"


def brief(out_dir: str | Path, max_items: int = 12) -> str:
    """A short plain-text summary (the default output, next to the annotated copy): counts and the most
    important problems. The full report is written only on request (main / lc_run --report-format)."""
    import lc_annotate
    d = Path(out_dir)
    doc = _load(d, "document.json") or {}
    an = lc_annotate.assess(d)
    cit, mt = an["cit"], an["match"]
    ver = _load(d, "verify.json")
    pages = _load(d, "pages.json") or {"checks": [], "counts": {}}
    refs = {r["id"]: r for r in cit["references"]}
    cits = {c["id"]: c for c in cit["citations"]}

    def counts(group):
        out = {k: 0 for k in lc_annotate.LEVELS}
        for a in an[group].values():
            out[a["level"]] += 1
        return out
    cc, rc = counts("citations"), counts("references")
    L = [f"Literature check of {Path(doc.get('source', '?')).name}: {len(cit['citations'])} in-text citations, "
         f"{len(cit['references'])} reference entries ({cit.get('mode')} citations).",
         f"Citations: {cc['ok']} passed, {cc['error']} problems, {cc['warning']} to check, {cc['manual']} to check by hand.",
         f"Reference entries: {rc['ok']} passed, {rc['error']} problems, {rc['warning']} to check, {rc['manual']} to check by hand."]
    import lc_compare
    L += lc_compare.summary_lines(_load(d, "compare.json"))
    items = []  # (rank, text)
    vres = {v["id"]: v for v in (ver or {}).get("results", [])}
    for rid, v in vres.items():
        if v["verdict"] in lc_annotate.RED:
            r = refs.get(rid, {})
            extra = next((n for n in v.get("notes", []) if "wrong DOI" in n or "different work" in n), "")
            items.append((0, f"Reference may be fabricated or wrong – {lc_annotate._short_ref(r)}: "
                             f"{lc_annotate.VERDICT[v['verdict']]}" + (f" {extra}" if extra else "")))
    for f in mt["findings"]:
        if f["type"] == "missing_reference":
            c = cits[f["citation_ids"][0]]
            items.append((1, f"No reference entry for {c.get('raw')} ({c['loc']})"
                             + (f" – {f['suggestion']}" if f.get("suggestion") else "")))
        elif f["type"] == "uncited_reference" and f["severity"] != "info":
            items.append((2, f"Never cited: {lc_annotate._short_ref(refs[f['reference_ids'][0]])}"))
    for pc in pages.get("checks", []):
        if pc["status"] in ("out_of_range", "page_mismatch", "quote_not_found"):
            items.append((3, f"Page problem in {pc['citation']} ({pc['where']}): {pc.get('detail')}"))
    items.sort(key=lambda x: x[0])
    if items:
        L.append("Most important problems:")
        L += [f"- {t}" for _, t in items[:max_items]]
        if len(items) > max_items:
            L.append(f"- … and {len(items) - max_items} more.")
    other = sum(1 for a in list(an["citations"].values()) + list(an["references"].values()) if a["level"] == "warning")
    manual_pages = pages.get("counts", {}).get("manual_check_required", 0)
    unver = sum((ver or {}).get("counts", {}).get(k, 0) for k in ("uncertain", "skipped", "not_checkable"))
    tail = []
    if other:
        tail.append(f"{other} items to check (style, et al., weak database matches, …)")
    if manual_pages:
        tail.append(f"{manual_pages} page numbers to check by hand (no full text)")
    if unver:
        tail.append(f"{unver} references the databases could not confirm")
    if ver is None:
        tail.append("references NOT checked against the databases (verification skipped)")
    if tail:
        L.append("Also: " + "; ".join(tail) + ".")
    sugg = (_load(d, "suggestions.json") or {}).get("suggestions", [])
    if sugg:
        src = {}
        for sg in sugg:
            k = ("database records" if sg["source"].startswith(("OpenAlex", "Crossref")) else
                 "the reference list" if sg["source"] == "reference list" else
                 "the agent" if sg["source"].startswith("agent") else "style rules")
            src[k] = src.get(k, 0) + 1
        fmt = doc.get("format")
        how = ("as field changes in the annotated .bib and \\lcrepl markup in the .tex copy" if fmt == "tex" else
               "as CriticMarkup ({~~old~>new~~})" if fmt in ("md", "txt") else
               "in the Word version (lc_annotate.py --docx), not in the PDF" if fmt == "pdf" else
               "as tracked changes")
        L.append(f"Suggested corrections: {len(sugg)} ({', '.join(f'{n} from {k}' for k, n in src.items())}), "
                 f"in the annotated copy {how}.")
    for w in (ver or {}).get("warnings", [])[:2]:
        L.append(f"Note: {w}")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir")
    ap.add_argument("--format", nargs="+", default=["auto"],
                    help="auto (same as the manuscript; PDF -> docx), md, docx, tex, html, pdf")
    a = ap.parse_args(argv)
    import lc_export

    md = render(a.out_dir)
    mdp = data_dir(a.out_dir, create=True) / "report.md"
    mdp.write_text(md)
    doc = _load(Path(a.out_dir), "document.json") or {}
    for f in dict.fromkeys(a.format):
        f = lc_export.DEFAULT_FOR_INPUT.get(doc.get("format"), "md") if f == "auto" else f
        try:
            print(str(lc_export.export(mdp, f, Path(a.out_dir) / f"report.{f}")))
        except (RuntimeError, KeyError) as e:
            print(f"{f}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
