"""Cross-match in-text citations against the reference list (both directions).

Findings (each {type, severity, message, citation_ids, reference_ids, suggestion}):
  missing_reference    citation without a reference entry               (error)
  uncited_reference    reference entry never cited                      (error; info for shared .bib)
  ambiguous_citation   citation matches several entries                 (warning)
  year_mismatch        author found but different year (near miss)      (shown as suggestion)
  et_al_misuse / names_incomplete / ampersand_usage                     (APA 7 in-text style, warning)
  year_comma / et_al_* (ACL, Chicago author-date), bracket_form (IEEE, LNCS)  (in-text style, warning)

Usage: python3 lc_match.py citations.json [-o match.json] [--style apa7]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import norm, norm_name, read_json, write_json  # noqa: E402


def _year_key(y: str | None) -> str:
    return (y or "").replace(" ", "").lower()


def _base_year(y: str | None) -> str:
    y = _year_key(y)
    return re.sub(r"(?<=\d{4})[a-z]$|-[a-z]$", "", y)


def _families(ref: dict) -> list[str]:
    return [norm_name(a["family"]) for a in ref.get("authors", []) if not a.get("others")]


def _n_authors(ref: dict) -> int:
    n = len([a for a in ref.get("authors", [])])
    if ref.get("authors_truncated") or any(a.get("others") for a in ref.get("authors", [])):
        n = max(n, 21 if ref.get("authors_truncated") else 3)
    return n


_PARTICLE_RE = re.compile(r"^(?:(?:van|von|de|der|den|du|da|di|del|della|des|la|le|dos|das|ter|ten|op|het|'t)\s+)+", re.I)


def _name_eq(a: str, b: str) -> bool:
    pa, pb = _PARTICLE_RE.sub("", a or ""), _PARTICLE_RE.sub("", b or "")
    if pa and pb and norm_name(pa) == norm_name(pb):
        return True  # "Ek" vs "van Ek": BibTeX/natbib styles drop the particle in citations
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # tolerate particles ("van der Berg" vs "Berg") and compound names
    return (len(b) >= 4 and a.endswith(b)) or (len(a) >= 4 and b.endswith(a))


def _group_eq(cite_name: str, ref: dict, abbreviations: dict) -> bool:
    if not ref.get("authors") or not ref["authors"][0].get("group"):
        return False
    full = norm(ref["authors"][0]["family"])
    c = norm(abbreviations.get(cite_name, cite_name))
    if c == full or (len(c) > 6 and (c in full or full in c)):
        return True
    # "Assessment & Evaluation" vs "Assessmentand Evaluation" (a space lost in the PDF)
    sq = lambda x: re.sub(r"and|[^a-z]", "", x)  # noqa: E731
    return len(sq(c)) > 10 and sq(c) == sq(full)


def match_author_date(cites: list[dict], refs: list[dict], abbreviations: dict, style: str) -> dict:
    findings = []
    links: dict[str, list[str]] = {c["id"]: [] for c in cites}
    cited_by: dict[str, list[str]] = {r["id"]: [] for r in refs}
    for c in cites:
        names = c["names"]
        first = c.get("abbr_of") or names[0]
        cands = []
        for r in refs:
            fams = _families(r)
            if not fams:
                continue
            if not (_name_eq(first, r["authors"][0]["family"]) or _group_eq(first, r, abbreviations)):
                continue
            cands.append(r)
        same_year = [r for r in cands if _year_key(r.get("year")) == _year_key(c["year"])]
        if not same_year:
            # cited 2020 but listed 2020a (or vice versa) counts as a match with a style warning
            same_year = [r for r in cands if _base_year(r.get("year")) == _base_year(c["year"])]
            if same_year and len(same_year) == 1:
                findings.append(_f("year_suffix_mismatch", "warning",
                                   f"Cited as {c['year']} but the reference list has {same_year[0]['year']}.",
                                   [c], same_year))
        # narrow by co-authors when the citation lists several names
        if len(same_year) > 1 and len(names) > 1:
            narrowed = [r for r in same_year if all(any(_name_eq(n, f) for f in r_f) for n, r_f in
                                                   ((n, [a["family"] for a in r["authors"]]) for n in names))]
            if narrowed:
                same_year = narrowed
        if len(same_year) > 1 and c["et_al"]:
            # APA 7: if et al. is ambiguous, more names (or a/b suffixes) are needed
            findings.append(_f("ambiguous_citation", "warning",
                               f"'{c['authors_text']}, {c['year']}' matches {len(same_year)} entries; "
                               "add co-author names or year suffixes (a, b) to disambiguate.", [c], same_year))
        if not same_year and len(names) > 1 and not c["et_al"] and not re.search(r"&|\band\b|\bund\b", c["authors_text"]):
            # "(e.g., Readlang, Bown, 2018)": a tool or term listed before the author, not a co-author
            last = names[-1]
            alt = [r for r in refs if _families(r) and _name_eq(last, r["authors"][0]["family"])
                   and _year_key(r.get("year")) == _year_key(c["year"])]
            if len(alt) == 1:
                same_year = alt
        if not same_year:
            sugg = []
            for r in cands:
                sugg.append(f"{r['id']} ({r['authors'][0]['family']}, {r.get('year')})")
            if not cands:
                for r in refs:
                    if r.get("authors") and _year_key(r.get("year")) == _year_key(c["year"]):
                        fam = r["authors"][0]["family"]
                        if SequenceMatcher(None, norm_name(first), norm_name(fam)).ratio() >= 0.75:
                            sugg.append(f"{r['id']} ({fam}, {r.get('year')}) - spelling?")
            findings.append(_f("missing_reference", "error",
                               f"No reference entry for in-text citation '{c['authors_text']}, {c['year']}'.",
                               [c], [], suggestion=("Did you mean: " + "; ".join(sugg)) if sugg else None))
            continue
        for r in same_year:
            links[c["id"]].append(r["id"])
            cited_by[r["id"]].append(c["id"])
        if style == "apa7" and len(same_year) == 1:
            findings += apa_intext_checks(c, same_year[0])
        elif style in ("acl", "chicago") and len(same_year) == 1:
            findings += ad_intext_checks(c, same_year[0], style)
    for r in refs:
        if not cited_by[r["id"]]:
            findings.append(_f("uncited_reference", "error",
                               f"Reference entry is not cited in the text: {r['raw'][:120]}", [], [r]))
    if style == "apa7":
        findings += apa_paren_order_checks(cites)
    return {"links": links, "cited_by": cited_by, "findings": findings}


def apa_intext_checks(c: dict, r: dict) -> list[dict]:
    out = []
    n = _n_authors(r)
    names = c["names"]
    group = r["authors"][0].get("group") if r.get("authors") else False
    if group:
        return out
    if c["et_al"] and n <= 2:
        out.append(_f("et_al_misuse", "warning",
                      f"'et al.' used for a work with only {n} author{'s' if n != 1 else ''}: "
                      + ("cite the single author." if n == 1 else "APA 7 names both authors of a two-author work."), [c], [r]))
    elif not c["et_al"] and n >= 3:
        out.append(_f("et_al_missing", "warning",
                      f"Work has {n} authors; APA 7 uses '{r['authors'][0]['family']} et al.' from the first citation.", [c], [r]))
    elif not c["et_al"] and n == 2 and len(names) < 2:
        out.append(_f("names_incomplete", "warning",
                      f"Two-author work: cite both '{r['authors'][0]['family']}' and '{r['authors'][1]['family']}'.", [c], [r]))
    elif n == 2 and len(names) == 2 and not _name_eq(names[1], r["authors"][1]["family"]):
        out.append(_f("coauthor_mismatch", "warning",
                      f"Second author cited as '{names[1]}' but the reference lists '{r['authors'][1]['family']}'.", [c], [r]))
    txt = c["authors_text"]
    if c["kind"] == "parenthetical" and re.search(r"\band\b", txt) and len(names) >= 2:
        out.append(_f("ampersand_usage", "warning", "Use '&' between author names inside parentheses (APA 7).", [c], [r]))
    if c["kind"] == "narrative" and "&" in txt:
        out.append(_f("ampersand_usage", "warning", "Use 'and' (not '&') in narrative citations (APA 7).", [c], [r]))
    if c.get("quote") and not (c.get("locator") and c["locator"].get("pages") or (c.get("locator") or {}).get("kind") == "paragraph"):
        out.append(_f("quote_without_page", "error",
                      f"Direct quotation (\"{c['quote'][:60]}...\") cited without a page/paragraph number.", [c], [r]))
    loc = c.get("locator")
    if loc and loc.get("kind") == "page" and loc.get("pages"):
        rng = any(p[0] != p[1] for p in loc["pages"]) or len(loc["pages"]) > 1
        if rng and loc["raw"].lower().startswith("p.") or (not rng and loc["raw"].lower().startswith("pp.")):
            out.append(_f("page_label", "warning", f"Use 'p.' for one page and 'pp.' for a range: '{loc['raw']}'.", [c], [r]))
    return out


AD_STYLE = {"acl": {"name": "ACL", "etal_min": 3, "comma": True},
            "chicago": {"name": "Chicago", "etal_min": 4, "comma": False}}


def ad_intext_checks(c: dict, r: dict, style: str) -> list[dict]:
    """In-text checks for author-date styles other than APA: ACL (natbib: 'Smith and Jones, 2019', 3+ authors
    'et al.') and Chicago author-date ('Smith and Jones 2019, 45', no comma; 4+ authors 'et al.')."""
    st, out = AD_STYLE[style], []
    n = _n_authors(r)
    if not r.get("authors") or r["authors"][0].get("group"):
        return out
    if c["et_al"] and n < st["etal_min"]:
        out.append(_f("et_al_misuse", "warning", f"'et al.' used for a work with only {n} author{'s' if n != 1 else ''}: "
                                                 f"{st['name']} names all authors of works with fewer than {st['etal_min']}.", [c], [r]))
    elif not c["et_al"] and n >= st["etal_min"] and len(c["names"]) < n:
        out.append(_f("et_al_missing", "warning", f"Work has {n} authors; {st['name']} cites it as "
                                                  f"'{r['authors'][0]['family']} et al.'.", [c], [r]))
    elif not c["et_al"] and 2 <= n < st["etal_min"] and len(c["names"]) < n:
        out.append(_f("names_incomplete", "warning", f"Cite all {n} authors: "
                                                     f"{', '.join(a['family'] for a in r['authors'][:n])}.", [c], [r]))
    txt = c["authors_text"]
    if "&" in txt:
        out.append(_f("ampersand_usage", "warning", f"{st['name']} uses 'and' between author names, not '&'.", [c], [r]))
    if c["kind"] == "parenthetical":
        seg = c.get("segment") or c["raw"]
        m = re.search(re.escape(txt) + r"(,?)\s*\(?" + re.escape(str(c["year"])[:4]), seg)
        if m and st["comma"] and not m.group(1):
            out.append(_f("year_comma", "warning", f"{st['name']} puts a comma between author and year: '({txt}, {c['year']})'.", [c], [r]))
        elif m and not st["comma"] and m.group(1):
            out.append(_f("year_comma", "warning", f"Chicago author-date has no comma between author and year: '({txt} {c['year']})'.", [c], [r]))
    if style == "chicago" and c.get("quote") and not (c.get("locator") and (c["locator"].get("pages") or c["locator"].get("raw"))):
        out.append(_f("quote_without_page", "error",
                      f"Direct quotation (\"{c['quote'][:60]}...\") cited without a page number.", [c], [r]))
    return out


def numeric_form_checks(cites: list[dict], style: str) -> list[dict]:
    """IEEE and LNCS cite with numbers in square brackets."""
    out, seen = [], set()
    if style not in ("ieee", "lncs"):
        return out
    for c in cites:
        raw = c.get("raw", "")
        if raw in seen or not raw or raw.lstrip().startswith("["):
            continue
        seen.add(raw)
        out.append(_f("bracket_form", "warning", f"{'IEEE' if style == 'ieee' else 'LNCS'} cites with numbers in square "
                                                 f"brackets, e.g. '[1]': found '{raw}'.", [c], []))
    return out


def apa_paren_order_checks(cites: list[dict]) -> list[dict]:
    out = []
    seen = set()
    for c in cites:
        if c["kind"] != "parenthetical" or not c.get("multi_in_paren") or c["raw"] in seen:
            continue
        seen.add(c["raw"])
        group = [x for x in cites if x["raw"] == c["raw"] and x["loc"] == c["loc"]]
        firsts, order = [], []
        for x in group:
            key = norm_name(x["names"][0])
            if not firsts or firsts[-1] != key:
                firsts.append(key)
                order.append(x)
        if firsts != sorted(firsts):
            out.append(_f("paren_order", "warning",
                          f"Multiple works in one parenthesis should be in alphabetical order (APA 7): {c['raw']}",
                          [group[0]], []))
    return out


def _malformed_findings(cites) -> list[dict]:
    out, seen = [], set()
    for c in cites:
        if c.get("malformed") and (c["loc"], c["raw"]) not in seen:
            seen.add((c["loc"], c["raw"]))
            out.append(_f("malformed_citation", "warning",
                          f"Citation bracket is not closed properly: '{c['raw']}' (should end with ']').", [c], []))
    return out


def match_numeric(cites, refs):
    findings = []
    by_num = {r.get("number"): r for r in refs}
    links = {c["id"]: [] for c in cites}
    cited_by = {r["id"]: [] for r in refs}
    for c in cites:
        r = by_num.get(c["number"])
        if not r:
            findings.append(_f("missing_reference", "error", f"Citation [{c['number']}] has no reference entry.", [c], []))
            continue
        links[c["id"]].append(r["id"])
        cited_by[r["id"]].append(c["id"])
    for r in refs:
        if not cited_by[r["id"]]:
            findings.append(_f("uncited_reference", "error", f"Reference [{r.get('number')}] is not cited.", [], [r]))
    # numbering order of first appearance
    first_seen = []
    for c in cites:
        if c["number"] not in first_seen:
            first_seen.append(c["number"])
    if first_seen != sorted(first_seen):
        findings.append(_f("numeric_order", "info",
                           "References are not numbered in order of first citation (required by Vancouver/IEEE).", [], []))
    return {"links": links, "cited_by": cited_by, "findings": findings}


def match_latex(cites, refs, nocite_all: bool, manual_list: bool):
    findings = []
    by_key = {r["key"]: r for r in refs}
    links = {c["id"]: [] for c in cites}
    cited_by = {r["id"]: [] for r in refs}
    for c in cites:
        if c["key"] == "*":
            continue
        r = by_key.get(c["key"])
        if not r:
            close = [k for k in by_key if SequenceMatcher(None, k.lower(), c["key"].lower()).ratio() > 0.8]
            findings.append(_f("missing_reference", "error",
                               f"\\{c['command']}{{{c['key']}}}: key not found in the bibliography (renders as '?').",
                               [c], [], suggestion=("Similar keys: " + ", ".join(close)) if close else None))
            continue
        links[c["id"]].append(r["id"])
        cited_by[r["id"]].append(c["id"])
    for r in refs:
        if not cited_by[r["id"]]:
            if nocite_all:
                sev, msg = "error", "printed via \\nocite{*} but never cited in the text"
            elif manual_list:
                sev, msg = "error", "listed in thebibliography but never cited"
            else:
                sev, msg = "info", "in the .bib file but not cited (BibTeX/biber will not print it)"
            findings.append(_f("uncited_reference", sev, f"{r['key']}: {msg}.", [], [r]))
    return {"links": links, "cited_by": cited_by, "findings": findings}


def _f(ftype, severity, message, cites, refs, suggestion=None):
    return {"type": ftype, "severity": severity, "message": message,
            "citation_ids": [c["id"] for c in cites], "reference_ids": [r["id"] for r in refs],
            "where": [c.get("loc") for c in cites] or [r.get("loc") or r.get("key") for r in refs],
            "suggestion": suggestion}


def match(cit: dict, style: str = "apa7", doc: dict | None = None) -> dict:
    mode = cit["mode"]
    if mode == "numeric":
        res = match_numeric(cit["citations"], cit["references"])
        res["findings"] = _malformed_findings(cit["citations"]) + res["findings"] + numeric_form_checks(cit["citations"], style)
        if style in ("ieee", "vancouver", "lncs"):  # the style rules check the order (lc_styles.check_list_level)
            res["findings"] = [f for f in res["findings"] if f["type"] != "numeric_order"]
    elif mode == "latex":
        nocite_all = any(c["key"] == "*" for c in cit["citations"])
        manual = any(r.get("raw", "").startswith("@") is False for r in cit["references"])
        res = match_latex(cit["citations"], cit["references"], nocite_all, manual)
    else:
        res = match_author_date(cit["citations"], cit["references"], cit.get("abbreviations", {}), style)
    res["mode"] = mode
    res["summary"] = {
        "citations": len(cit["citations"]),
        "unique_cited_works": sum(1 for v in res["cited_by"].values() if v),
        "references": len(cit["references"]),
        "missing_reference": sum(1 for f in res["findings"] if f["type"] == "missing_reference"),
        "uncited_reference": sum(1 for f in res["findings"] if f["type"] == "uncited_reference" and f["severity"] != "info"),
    }
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("citations_json")
    ap.add_argument("-o", "--out")
    ap.add_argument("--style", default="apa7")
    a = ap.parse_args(argv)
    import lc_styles
    res = match(read_json(a.citations_json), "apa7" if a.style.lower() in ("apa", "apa7") else (lc_styles.resolve(a.style) or a.style))
    if a.out:
        write_json(a.out, res)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
