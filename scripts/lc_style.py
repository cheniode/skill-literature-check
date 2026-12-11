"""Rule-based reference-list checks: APA 7 here; IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date in
lc_styles.py (plus BibTeX fields for LaTeX manuscripts).

Each finding: {reference_id, rule, severity, message}. Heuristic rules (e.g. sentence case) are
reported as warnings so the agent/user can judge them; they are not certain errors.

Usage: python3 lc_style.py citations.json [--verify verify.json] [-o style.json] [--format docx]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import norm, norm_name, read_json, strip_accents, write_json  # noqa: E402

MINOR = set("a an the and but or nor for so yet as at by in of off on per to up via with from into over".split())


def _f(ref, rule, sev, msg):
    return {"reference_id": ref["id"], "where": ref.get("loc") or ref.get("key"), "rule": rule, "severity": sev,
            "message": msg, "entry": ref.get("raw", "")[:160]}


def looks_title_case(title: str) -> bool:
    segs = re.split(r"[:?!]\s+|\s[-–—]\s", title)
    words = []
    for seg in segs:
        ws = re.findall(r"[A-Za-zÀ-ɏ][\wÀ-ɏ'’\-]*", seg)
        words += ws[1:]  # first word of title and subtitle are capitalised anyway
    content = [w for w in words if w.lower() not in MINOR and not (w.isupper() and len(w) > 1)
               and not re.search(r"\d", w) and not re.search(r"[a-z][A-Z]", w)]
    if len(content) < 3:
        return False
    caps = sum(1 for w in content if w[0].isupper())
    return caps / len(content) >= 0.75


def check_entry(ref: dict, fmt: str, verify: dict | None) -> list[dict]:
    out = []
    raw = ref.get("raw", "")
    s = raw.strip()
    if not ref.get("parse_ok"):
        out.append(_f(ref, "unparseable", "error",
                      "Entry does not follow the APA pattern 'Author, A. A. (Year). Title. Source.' (could not find author/date/title)."))
        return out
    pre_year = re.split(r"\((?:\d{4}[a-z]?|n\.\s?d\.|in press)", s, maxsplit=1)[0]
    # ---------------- authors
    if re.match(r"^[A-Z][\w'’\-]+,\s+[A-Z][a-z]{2,}\b(?!\s+(?:of|for|and)\b)", pre_year) and ref["authors"][0].get("group"):
        out.append(_f(ref, "author_initials", "error", "Give authors' given names as initials (e.g., 'Smith, J. A.')."))
    if not ref["authors"][0].get("group"):
        if re.search(r"\bet al\.?", pre_year):
            out.append(_f(ref, "author_et_al", "error", "'et al.' is not used in an APA 7 reference list: list up to 20 authors."))
        if re.search(r",\s+and\s+[A-Z]|\s+and\s+[A-Z][^\s,]+,\s+[A-Z]\.", pre_year):
            out.append(_f(ref, "author_and", "error", "Use '&' (not 'and') before the final author."))
        n = len(ref["authors"])
        if n >= 2 and "&" not in pre_year and not ref.get("authors_truncated"):
            out.append(_f(ref, "author_ampersand", "error", "Missing '&' before the final author."))
        if re.search(r"(?:^|,\s|&\s)[A-Z][a-z'’\-]+,\s+[A-Z][a-z]{2,}", pre_year):
            out.append(_f(ref, "author_initials", "error", "Give authors' given names as initials (e.g., 'Smith, J. A.')."))
        if re.search(r"\b[A-Z]\.[A-Z]\.", pre_year):
            out.append(_f(ref, "initials_spacing", "warning", "Put a space between initials ('J. A.' not 'J.A.')."))
        if n > 20 and not ref.get("authors_truncated"):
            out.append(_f(ref, "author_21plus", "error", "21+ authors: list the first 19, an ellipsis (…), then the final author."))
        if ref.get("authors_truncated") and n not in (20,):
            out.append(_f(ref, "author_ellipsis", "warning",
                          f"Ellipsis used with {n} listed authors; APA 7 lists exactly 19 + … + final author (21+ authors only)."))
    # ---------------- date
    m = re.search(r"\((\d{4}[a-z]?|n\.\s?d\.|in press)(?:,[^)]*)?\)(.?)", s)
    if m and m.group(2) != ".":
        out.append(_f(ref, "date_period", "error", "The date in parentheses must be followed by a period: '(2020).'"))
    if m and re.search(r"n\.\s?d\.", m.group(1)) and "n. d." in m.group(1):
        out.append(_f(ref, "nd_format", "warning", "Write 'n.d.' without a space."))
    # ---------------- title
    title = ref.get("title") or ""
    if ref.get("type") in ("journal", "chapter", "book", "other") and looks_title_case(title):
        out.append(_f(ref, "title_sentence_case", "warning",
                      f"Title looks like Title Case; APA 7 uses sentence case for article/book titles: '{title[:80]}'. "
                      "(Ignore if the capitals are proper nouns.)"))
    # ---------------- journal details
    after = ref.get("after_title", "")
    if re.search(r"^[^.(]+,\s*(Vol\.|No\.)", after):
        out.append(_f(ref, "journal_vol_label", "error", "Do not write 'Vol.'/'No.' for journals: 'Journal, 12(3), 45–67.'"))
    if ref.get("type") == "journal":
        if re.search(r"\d\s+\(\d", after):
            out.append(_f(ref, "issue_spacing", "error", "No space between volume and issue: '12(3)'."))
        if re.search(r",\s*pp?\.\s*\d", after):
            out.append(_f(ref, "journal_pp", "error", "Do not use 'p.'/'pp.' before journal article page numbers."))
        seg = raw.split("http")[0]
        if title and title in seg:
            seg = seg[seg.find(title) + len(title):]  # after the title (hyphens in titles are fine)
        if ref.get("pages") and re.search(r"\d-\d", seg) and not re.search(r"\d–\d", seg):
            out.append(_f(ref, "page_dash", "warning", "Use an en dash (–) in page ranges, not a hyphen."))
        if not ref.get("volume"):
            out.append(_f(ref, "journal_volume", "warning", "Journal article without a volume number."))
        if verify and verify.get("match") and verify["match"].get("issue") and not ref.get("issue") \
                and verify.get("verdict") in ("verified", "verified_with_issues"):
            out.append(_f(ref, "journal_issue", "error",
                          f"Issue number missing; the database lists issue {verify['match']['issue']} (APA 7 requires it when it exists)."))
        if fmt in ("docx", "odt", "md"):
            it = " ".join(ref.get("italic", []))
            src = ref.get("source") or ""
            if src and norm(src) not in norm(it):
                out.append(_f(ref, "journal_italics", "warning", f"Journal name '{src}' should be italic."))
            if ref.get("volume") and not re.search(rf"(^|\D){re.escape(ref['volume'])}(\D|$)", it):
                out.append(_f(ref, "volume_italics", "warning", "Volume number should be italic (issue number is not)."))
            if ref.get("issue") and re.search(rf"\({re.escape(ref['issue'])}\)", it):
                out.append(_f(ref, "issue_italics", "warning", "Issue number (in parentheses) should not be italic."))
        if title and title.endswith(".") is False and fmt in ("docx", "odt", "md"):
            it_text = norm(" ".join(ref.get("italic", [])))
            if norm(title) and norm(title) in it_text:
                out.append(_f(ref, "article_title_italic", "warning", "Journal article titles are not italic."))
    if ref.get("type") == "book" and fmt in ("docx", "odt", "md"):
        if norm(title) and norm(title)[:40] not in norm(" ".join(ref.get("italic", []))):
            out.append(_f(ref, "book_italics", "warning", "Book titles should be italic."))
    # ---------------- DOI / URL
    if re.search(r"\bdoi:\s*10\.|\bDOI:?\s*10\.", s):
        out.append(_f(ref, "doi_format", "error", "Format DOIs as URLs: 'https://doi.org/10.xxxx/...'."))
    elif re.search(r"https?://(dx\.)?doi\.org/", s) and not re.search(r"https://doi\.org/", s):
        out.append(_f(ref, "doi_format", "warning", "Use the current DOI format 'https://doi.org/...'."))
    if re.search(r"(https?://\S+)\.$", s):
        out.append(_f(ref, "url_period", "error", "Do not put a period after a DOI or URL."))
    if re.search(r"Retrieved from\s+https?://", s) and ref.get("doi"):
        out.append(_f(ref, "retrieved_from", "warning", "APA 7 drops 'Retrieved from' before DOIs/URLs."))
    # a URL without "http", or one broken by a space, still ends the entry: no period after it
    if not re.search(r"https?://|doi\.org/|\bdoi:|www\.|\b10\.\d{4,9}/", s, re.I) and not s.endswith("."):
        out.append(_f(ref, "end_period", "warning", "Entry should end with a period (unless it ends with a DOI/URL)."))
    if verify and verify.get("suggested_doi"):
        out.append(_f(ref, "missing_doi", "warning", f"No DOI, but the database lists https://doi.org/{verify['suggested_doi']} "
                                                     "for this work: check it is the same work, then add it."))
    return out


def check_list_level(refs: list[dict], fmt: str) -> list[dict]:
    out = []

    def sort_key(r):
        a = r.get("authors") or [{"family": r.get("title") or ""}]
        fam = strip_accents(a[0]["family"]).lower()
        fam = re.sub(r"^(the|a|an)\s+", "", fam) if a[0].get("group") else fam
        return (re.sub(r"[^a-z ]", "", fam), [norm_name(x["family"]) for x in a[1:]], r.get("year") or "")

    keys = [sort_key(r) for r in refs]
    for i in range(1, len(refs)):
        if keys[i][0] < keys[i - 1][0]:
            out.append(_f(refs[i], "list_order", "error",
                          f"Reference list not alphabetical: '{refs[i]['authors'][0]['family'] if refs[i].get('authors') else '?'}' "
                          f"comes after '{refs[i - 1]['authors'][0]['family'] if refs[i - 1].get('authors') else '?'}'."))
    seen = {}
    for r in refs:
        if not r.get("authors") or not r.get("year"):
            continue
        k = (tuple(norm_name(a["family"]) for a in r["authors"]), re.sub(r"[a-z]$", "", r["year"]))
        seen.setdefault(k, []).append(r)
    for k, group in seen.items():
        if len(group) > 1 and len({g["year"] for g in group}) < len(group):
            for g in group:
                out.append(_f(g, "year_suffix_needed", "error",
                              "Same author(s) and year as another entry: add a, b, … after the year (and in the citations)."))
    if fmt in ("docx", "odt"):
        hi = [r.get("hanging_indent") for r in refs]
        if refs and not any(hi):
            out.append({"reference_id": None, "where": "reference list", "rule": "hanging_indent", "severity": "warning",
                        "message": "No hanging indent detected on reference entries (APA 7 uses a 0.5 in hanging indent).",
                        "entry": ""})
    return out


def check_bib(refs: list[dict], latex: dict) -> list[dict]:
    out = []
    style = latex.get("bib_style")
    if not latex.get("uses_biblatex_apa"):
        out.append({"reference_id": None, "where": "preamble", "rule": "bib_style", "severity": "error",
                    "message": f"Bibliography style is {style or 'not set'}; for APA 7 use "
                               "\\usepackage[style=apa,backend=biber]{biblatex} (or a journal-provided APA 7 .bst).",
                    "entry": ""})
    req = {"article": ["author", "title", "journal|journaltitle", "year|date", "volume", "pages|eid"],
           "book": ["author|editor", "title", "publisher", "year|date"],
           "incollection": ["author", "title", "booktitle", "editor", "publisher", "year|date", "pages"],
           "inproceedings": ["author", "title", "booktitle", "year|date"]}
    for r in refs:
        f = r.get("fields") or {}
        for need in req.get(r.get("bibtype", ""), []):
            if not any(f.get(x) for x in need.split("|")):
                out.append(_f(r, "bib_missing_field", "error", f"@{r['bibtype']}{{{r['key']}}} lacks '{need}'."))
        if r.get("bibtype") == "article" and not f.get("doi"):
            out.append(_f(r, "bib_missing_doi", "warning", f"{r['key']}: no DOI field (APA 7 requires the DOI when one exists)."))
        t = f.get("title", "")
        unprotected = [w for w in re.findall(r"(?<![{\w])([A-Z]{2,}[a-z]*|[A-Z][a-z]+[A-Z]\w*)(?![\w}])", t)
                       if not re.search(r"\{[^}]*" + re.escape(w), t)]
        if unprotected and latex.get("uses_biblatex_apa"):
            out.append(_f(r, "bib_protect_caps", "warning",
                          f"{r['key']}: protect acronyms/proper nouns from sentence-casing with braces: {', '.join(unprotected[:5])}"))
        if f.get("pages") and re.search(r"\d-\d", f["pages"]) and "--" not in f["pages"]:
            out.append(_f(r, "bib_page_dash", "warning", f"{r['key']}: use '--' for page ranges in BibTeX."))
    return out


def check_all(cit: dict, verify: dict | None, fmt: str, latex: dict | None = None, style: str = "apa7") -> dict:
    vmap = {v["id"]: v for v in (verify or {}).get("results", [])}
    if style != "apa7":
        return check_all_other(cit, vmap, fmt, latex, style)
    findings = []
    if cit["mode"] == "latex" and latex is not None and any(r.get("bibtype") for r in cit["references"]):
        findings += check_bib(cit["references"], latex)
        for r in cit["references"]:
            v = vmap.get(r["id"])
            if v and v.get("suggested_doi"):
                findings.append(_f(r, "missing_doi", "warning", f"{r['key']}: the database lists doi = {{{v['suggested_doi']}}}; check it is the same work, then add it"))
    else:
        for r in cit["references"]:
            findings += check_entry(r, fmt, vmap.get(r["id"]))
        if cit["mode"] != "numeric":
            findings += check_list_level(cit["references"], fmt)
    if fmt in ("pdf", "tex", "txt"):
        note = "Italics/indentation cannot be checked from this format; check them visually."
    else:
        note = None
    return {"style": "apa7", "findings": findings, "note": note}


def check_all_other(cit: dict, vmap: dict, fmt: str, latex: dict | None, style: str) -> dict:
    import lc_styles
    findings = []
    if cit["mode"] == "latex" and latex is not None and any(r.get("bibtype") for r in cit["references"]):
        findings += lc_styles.check_bib(cit["references"], latex, style)
        for r in cit["references"]:
            v = vmap.get(r["id"])
            if v and v.get("suggested_doi"):
                findings.append(_f(r, "missing_doi", "warning", f"{r['key']}: the database lists doi = {{{v['suggested_doi']}}}; check it is the same work, then add it"))
    else:
        for r in cit["references"]:
            findings += lc_styles.check_entry(r, fmt, vmap.get(r["id"]), style)
        findings += lc_styles.check_list_level(cit["references"], cit["citations"], style, fmt)
    note = "Italics cannot be checked from this format; check them visually." if fmt in ("pdf", "tex", "txt") else None
    return {"style": style, "findings": findings, "note": note}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("citations_json")
    ap.add_argument("--verify")
    ap.add_argument("--doc", help="converted document JSON (for format/LaTeX info)")
    ap.add_argument("-o", "--out")
    ap.add_argument("--style", default="apa7", help="apa7, ieee, vancouver, acl, lncs, chicago")
    a = ap.parse_args(argv)
    doc = read_json(a.doc) if a.doc else {"format": "txt"}
    import lc_styles
    style = "apa7" if a.style.lower().replace(" ", "") in ("apa", "apa7") else lc_styles.resolve(a.style)
    if not style:
        sys.exit(f"no rule set for style '{a.style}' (rule sets: apa7, {', '.join(lc_styles.STYLES)})")
    res = check_all(read_json(a.citations_json), read_json(a.verify) if a.verify else None, doc["format"], doc.get("latex"), style)
    if a.out:
        write_json(a.out, res)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
