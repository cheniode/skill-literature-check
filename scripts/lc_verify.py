"""Verify every reference against literature databases: OpenAlex first, then Crossref, then the
DOI registry (doi.org handle API). Flags fabricated, conflated ("chimeric") and mis-described references.

Verdicts per reference
  verified                 title, first author and year agree with a database record
  verified_with_issues     same work, but some metadata (year, volume, pages, venue, authors) differs
  author_mismatch          the title exists, but with different authors (possibly conflated/fabricated)
  doi_mismatch             the DOI belongs to a different work
  doi_not_registered       the DOI does not exist at all (strong fabrication signal)
  uncertain                only a weak/partial match - check manually
  not_found                no plausible record in any database (likely fabricated, if a journal article)
  not_checkable            type with poor database coverage (web page, report, software, ...) - check manually
  skipped                  budget exhausted / network unavailable - NOT checked

Costs (OpenAlex, Dec 2026): DOI lookups are free; a search costs $0.001.
Daily budget: $0.10 without key, $1 with a free key. Responses are cached on disk.

Usage: python3 lc_verify.py citations.json [-o verify.json] [--no-crossref] [--max-searches N]
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import (Budget, HttpError, clean_doi, http_get_json, is_cached, norm, norm_name, openalex_key,  # noqa: E402
                       STOPWORDS, read_json, title_similarity, unify_dashes, write_json)

OA = "https://api.openalex.org"
SELECT = ("id,doi,title,display_name,publication_year,authorships,primary_location,biblio,type,"
          "is_retracted,best_oa_location,open_access")


REVIEW_TYPES = {"book-review", "review", "peer-review", "erratum", "retraction", "editorial", "comment", "letter"}

def _oa_headers():
    k = openalex_key()
    return {"Authorization": f"Bearer {k}"} if k else {}


# --------------------------------------------------------------------------- record normalisation


def from_openalex(w: dict) -> dict:
    src = ((w.get("primary_location") or {}).get("source") or {})
    b = w.get("biblio") or {}
    oa = w.get("best_oa_location") or {}
    return {
        "db": "openalex", "id": w.get("id"), "doi": clean_doi(w.get("doi")),
        "title": w.get("title") or w.get("display_name") or "",
        "authors": [(a.get("author") or {}).get("display_name") or a.get("raw_author_name") or ""
                    for a in (w.get("authorships") or [])],
        "year": w.get("publication_year"), "venue": src.get("display_name"),
        "volume": b.get("volume"), "issue": b.get("issue"), "first_page": b.get("first_page"),
        "last_page": b.get("last_page"), "type": w.get("type"), "is_retracted": w.get("is_retracted"),
        "oa_pdf_url": oa.get("pdf_url"), "oa_landing_url": oa.get("landing_page_url"),
        "is_oa": (w.get("open_access") or {}).get("is_oa"),
    }


def from_crossref(m: dict) -> dict:
    def first(x):
        return (x or [None])[0]

    yr = None
    for k in ("published-print", "published-online", "issued", "created"):
        dp = (m.get(k) or {}).get("date-parts")
        if dp and dp[0] and dp[0][0]:
            yr = dp[0][0]
            break
    pages = m.get("page") or ""
    fp, _, lp = unify_dashes(pages).partition("-")
    return {
        "db": "crossref", "id": None, "doi": clean_doi(m.get("DOI")), "title": first(m.get("title")) or "",
        "authors": [((a.get("given") or "") + " " + (a.get("family") or a.get("name") or "")).strip()
                    for a in m.get("author", [])],
        "year": yr, "venue": first(m.get("container-title")), "volume": m.get("volume"),
        "issue": m.get("issue"), "first_page": fp or None, "last_page": lp or None, "type": m.get("type"),
        "is_retracted": None, "oa_pdf_url": None,
    }


# --------------------------------------------------------------------------- scoring


def _surname_in(fam: str, full_names: list[str]) -> bool:
    f = norm_name(fam)
    if not f:
        return False
    for n in full_names:
        nn = norm_name(n)
        last = norm_name(n.split()[-1]) if n.split() else ""
        if nn.endswith(f) or last == f or (len(f) > 3 and f in nn):
            return True
    return False


def score(ref: dict, rec: dict) -> dict:
    ts = title_similarity(ref.get("title") or "", rec.get("title") or "") if ref.get("title") else 0.0
    fams = [a["family"] for a in ref.get("authors", []) if not a.get("others") and not a.get("group")]
    group = bool(ref.get("authors") and ref["authors"][0].get("group"))
    first_ok = _surname_in(fams[0], rec["authors"]) if fams else None
    first_pos_ok = bool(fams and rec["authors"] and _surname_in(fams[0], rec["authors"][:1]))
    overlap = (sum(_surname_in(f, rec["authors"]) for f in fams) / len(fams)) if fams else None
    ry = ref.get("year_num")
    yd = abs(ry - rec["year"]) if (ry and rec.get("year")) else None
    return {"title": round(ts, 3), "first_author": first_ok, "first_author_position": first_pos_ok,
            "author_overlap": None if overlap is None else round(overlap, 2), "year_diff": yd, "group_author": group}


def _same_num(a, b) -> bool:
    a, b = str(a).strip(), str(b).strip()
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


def discrepancies(ref: dict, rec: dict, sc: dict) -> list[str]:
    d = []
    if sc["year_diff"]:
        d.append(f"year: reference {ref.get('year')} vs database {rec.get('year')}")
    if sc["first_author"] and not sc["first_author_position"]:
        d.append(f"author order: database first author is {rec['authors'][0] if rec['authors'] else '?'}")
    if sc["first_author_position"] and sc["author_overlap"] == 1 and rec["authors"]:
        # all authors present and the first one right: is the order of the others the same?
        fams = [a["family"] for a in ref.get("authors", []) if not a.get("group") and not a.get("others")]
        pos = [next((i for i, n in enumerate(rec["authors"]) if _surname_in(f, [n])), -1) for f in fams]
        if len(fams) > 2 and -1 not in pos and pos != sorted(pos):
            order = [rec["authors"][i] for i in sorted(pos)]
            d.append("author order: the database lists the authors as " + ", ".join(order[:8])
                     + (" …" if len(order) > 8 else ""))
    if sc["author_overlap"] is not None and sc["author_overlap"] < 1 and ref.get("authors"):
        missing = [a["family"] for a in ref["authors"] if not a.get("group") and not a.get("others")
                   and not _surname_in(a["family"], rec["authors"])]
        if missing:
            d.append("author(s) not in database record: " + ", ".join(missing[:5]))
    listed = len([a for a in ref.get("authors", []) if not a.get("others")])
    if rec["authors"] and listed and not sc["group_author"] and not ref.get("authors_truncated") and not any(a.get("others") for a in ref.get("authors", [])):
        if len(rec["authors"]) != listed and len(rec["authors"]) <= 20:
            d.append(f"author count: reference lists {listed}, database has {len(rec['authors'])}")
    if ref.get("volume") and rec.get("volume") and not _same_num(ref["volume"], rec["volume"]):
        d.append(f"volume: reference {ref['volume']} vs database {rec['volume']}")
    if ref.get("issue") and rec.get("issue") and not _same_num(ref["issue"], rec["issue"]):
        d.append(f"issue: reference {ref['issue']} vs database {rec['issue']}")
    if ref.get("pages") and rec.get("first_page"):
        rp = unify_dashes(str(ref["pages"])).replace(" ", "")
        fp = rp.split("-")[0].replace("Article", "").strip()
        if fp and str(rec["first_page"]).strip() and fp != str(rec["first_page"]).strip():
            d.append(f"pages: reference {ref['pages']} vs database {rec['first_page']}-{rec.get('last_page') or ''}")
    if ref.get("source") and rec.get("venue") and ref.get("type") == "journal":
        a = re.sub(r"^the ", "", norm(ref["source"]))
        b = re.sub(r"^the ", "", norm(rec["venue"]))
        if title_similarity(ref["source"], rec["venue"]) < 0.6:
            d.append(f"venue: reference '{ref['source']}' vs database '{rec['venue']}'")
        elif a != b and not (a in b or b in a):
            d.append(f"venue spelled differently (typo?): reference '{ref['source']}' vs database '{rec['venue']}'")
    if ref.get("doi") and rec.get("doi") and ref["doi"] != rec["doi"] and not rec.get("_via_ref_doi"):
        d.append(f"DOI: reference {ref['doi']} vs database {rec['doi']}")
    if ref.get("title") and rec.get("title"):
        wa = Counter(w for w in norm(ref["title"]).split() if w not in STOPWORDS)
        wb = Counter(w for w in norm(rec["title"]).split() if w not in STOPWORDS)
        changed = bool(wa - wb) and bool(wb - wa)  # words replaced, not just a subtitle left out
        if changed or title_similarity(ref["title"], rec["title"]) < 0.97:
            d.append(f"title wording differs: database title is '{rec['title']}'"
                     + (f" (reference has {', '.join(sorted(wa - wb)[:4])}; database has {', '.join(sorted(wb - wa)[:4])})"
                        if changed and len(wa - wb) <= 4 else ""))
    return d


def classify(ref: dict, rec: dict | None, sc: dict | None) -> str:
    if rec is None or sc is None:
        return "not_found"
    t, fa, yd = sc["title"], sc["first_author"], sc["year_diff"]
    if sc["group_author"]:
        fa = True
    if t >= 0.85 and fa and (yd is None or yd <= 1):
        return "verified"
    if t >= 0.85 and fa:
        return "verified_with_issues"
    if t >= 0.85 and fa is False:
        # the title exists, but the listed first author is not among its authors (co-authors may still match:
        # a real paper with a swapped-in first author is a typical conflated or fabricated reference)
        return "author_mismatch"
    if t >= 0.85 and fa is None:
        return "uncertain"
    if t >= 0.6 and fa is False and not sc["author_overlap"]:
        return "not_found"  # only a loosely similar title by entirely different authors: a different work
    if t >= 0.6:
        return "uncertain"
    return "not_found"


# --------------------------------------------------------------------------- lookups


class Lookup:
    def __init__(self, use_crossref=True, max_searches=None, log=None):
        self.use_crossref = use_crossref
        self.max_searches = max_searches
        self.searches = 0
        self.warnings: list[str] = []
        self.log = log or (lambda *a: None)
        self.openalex_down = False

    # ---- OpenAlex
    def oa_doi(self, doi: str):
        try:
            data, _ = http_get_json(f"{OA}/works/doi:{urllib.parse.quote(doi, safe='/()._-;:')}?select={SELECT}",
                                    headers=_oa_headers())
            return from_openalex(data)
        except HttpError as e:
            if e.status == 404:
                return None
            if e.status in (401, 403):
                self.warnings.append(f"OpenAlex refused the API key (HTTP {e.status}): {e.body[:120]}")
            raise

    def oa_search(self, title: str, n: int = 6) -> list[dict]:
        q = re.sub(r"[^\w\s\-']", " ", title)
        q = re.sub(r"\s+", " ", q).strip()[:300]
        url = f"{OA}/works?search={urllib.parse.quote(q)}&per_page={n}&select={SELECT}"
        if not is_cached(url):  # cached searches are free, even when today's budget is used up
            if Budget.exhausted:
                raise BudgetExhausted()
            if self.max_searches is not None and self.searches >= self.max_searches:
                raise BudgetExhausted("max-searches reached")
            if Budget.remaining_usd is not None and Budget.remaining_usd < 0.002:
                Budget.exhausted = True
                raise BudgetExhausted()
        data, h = http_get_json(url, headers=_oa_headers())
        if h.get("x-cache") != "hit":
            self.searches += 1
        return [from_openalex(w) for w in data.get("results", [])]

    # ---- Crossref (free, no key)
    def cr_doi(self, doi: str):
        try:
            data, _ = http_get_json(f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='/()._-;:')}")
            return from_crossref(data["message"])
        except HttpError as e:
            if e.status == 404:
                return None
            raise

    def cr_search(self, ref: dict, n: int = 5) -> list[dict]:
        q = ref.get("raw") if not ref.get("raw", "").startswith("@") else " ".join(
            filter(None, [ref.get("title"), " ".join(a["family"] for a in ref.get("authors", [])[:3]), str(ref.get("year") or "")]))
        q = re.sub(r"https?://\S+", " ", q)[:500]
        data, _ = http_get_json(f"https://api.crossref.org/works?query.bibliographic={urllib.parse.quote(q)}&rows={n}"
                                "&select=DOI,title,author,issued,published-print,published-online,container-title,volume,issue,page,type")
        return [from_crossref(m) for m in data["message"].get("items", [])]

    # ---- DOI registry
    def doi_registered(self, doi: str) -> bool | None:
        try:
            data, _ = http_get_json(f"https://doi.org/api/handles/{urllib.parse.quote(doi, safe='/()._-;:')}")
            return data.get("responseCode") == 1
        except HttpError as e:
            if e.status == 404:
                return False
            return None
        except Exception:  # noqa: BLE001
            return None


class BudgetExhausted(Exception):
    pass


def _best(ref, recs):
    best = None
    for rec in recs:
        sc = score(ref, rec)
        key = (sc["title"] + 0.15 * bool(sc["first_author"]) - 0.02 * min(sc["year_diff"] or 0, 5))
        if best is None or key > best[0]:
            best = (key, rec, sc)
    return (best[1], best[2]) if best else (None, None)


def verify_reference(ref: dict, lk: Lookup) -> dict:
    out = {"id": ref["id"], "key": ref.get("key"), "raw": ref.get("raw"), "type": ref.get("type"),
           "verdict": None, "checked_in": [], "match": None, "scores": None, "discrepancies": [], "notes": []}
    if not ref.get("title"):
        out["verdict"] = "not_checkable"
        out["notes"].append("Could not parse a title from this entry; check it manually (and check its formatting).")
        return out
    doi = ref.get("doi")
    candidates: list[dict] = []
    # 1. DOI route (free)
    if doi:
        rec = None
        try:
            rec = lk.oa_doi(doi)
            if rec:
                rec["_via_ref_doi"] = True  # the record has the reference's DOI (perhaps as an alias)
            out["checked_in"].append("openalex:doi")
        except Exception as e:  # noqa: BLE001
            out["notes"].append(f"OpenAlex DOI lookup failed: {e}")
        if rec is None and lk.use_crossref:
            try:
                rec = lk.cr_doi(doi)
                out["checked_in"].append("crossref:doi")
            except Exception as e:  # noqa: BLE001
                out["notes"].append(f"Crossref DOI lookup failed: {e}")
        if rec is None:
            reg = lk.doi_registered(doi)
            out["checked_in"].append("doi.org")
            if reg is False:
                out["verdict"] = "doi_not_registered"
                out["notes"].append(f"DOI {doi} is not registered at doi.org.")
            elif reg is True:
                out["notes"].append(f"DOI {doi} exists at doi.org but is not indexed by OpenAlex/Crossref (e.g. DataCite).")
        else:
            sc = score(ref, rec)
            if sc["title"] >= 0.75 or (sc["title"] >= 0.5 and sc["first_author"]):
                v = classify(ref, rec, sc)
                out.update(verdict=v, match=rec, scores=sc, discrepancies=discrepancies(ref, rec, sc))
                if rec.get("is_retracted"):
                    out["notes"].append("RETRACTED according to OpenAlex.")
                return out
            out["verdict"] = "doi_mismatch"
            out["notes"].append(f"DOI {doi} resolves to a different work: '{rec['title']}' "
                                f"({', '.join(rec['authors'][:3])}{' et al.' if len(rec['authors']) > 3 else ''}, {rec.get('year')}).")
            out["doi_target"] = rec
    # 2. title search: OpenAlex, then Crossref
    try:
        candidates += lk.oa_search(ref["title"])
        out["checked_in"].append("openalex:search")
    except BudgetExhausted as e:
        out["notes"].append(f"OpenAlex search skipped: {str(e) or 'daily budget exhausted'}.")
        out["_oa_skipped"] = True
    except Exception as e:  # noqa: BLE001
        out["notes"].append(f"OpenAlex search failed: {e}")
    rec, sc = _best(ref, candidates)
    if (rec is None or classify(ref, rec, sc) != "verified") and lk.use_crossref:
        try:
            cr = lk.cr_search(ref)
            out["checked_in"].append("crossref:search")
            r2, s2 = _best(ref, cr)
            if r2 is not None and (rec is None or (s2["title"] + 0.15 * bool(s2["first_author"])) >
                                   (sc["title"] + 0.15 * bool(sc["first_author"]))):
                rec, sc = r2, s2
        except Exception as e:  # noqa: BLE001
            out["notes"].append(f"Crossref search failed: {e}")
    if not [c for c in out["checked_in"] if "search" in c] and not out["verdict"]:
        out["verdict"] = "skipped"
        out["notes"].append("No database could be searched for this entry - NOT verified.")
        return out
    v = classify(ref, rec, sc)
    if out["verdict"] in ("doi_mismatch", "doi_not_registered"):
        # keep the DOI verdict but report whether the described work exists elsewhere
        if v in ("verified", "verified_with_issues") and (rec.get("type") or "").lower() in REVIEW_TYPES:
            # a review of the work carries its title (and often its authors): not the work's own DOI
            out["notes"].append(f"The database has a review of this work ({rec.get('type')}, DOI {rec.get('doi')}), "
                                "not the work itself: find the work's own DOI, if it has one.")
        elif v in ("verified", "verified_with_issues"):
            out["notes"].append(f"The described work exists with DOI {rec.get('doi')}: the reference has the wrong DOI.")
            out["correct_doi"] = rec.get("doi")
            if rec.get("doi") and re.sub(r"[^a-z0-9]", "", rec["doi"]) == re.sub(r"[^a-z0-9]", "", doi):
                out["notes"].append("The DOIs differ only in punctuation (e.g. a hyphen lost at a line break): "
                                    "most likely a typo or typesetting error, not a fabricated reference.")
        else:
            out["notes"].append("The described work was not found in any database either.")
        out.update(match=rec, scores=sc)
        return out
    if v == "not_found" and not doi and re.search(r"\b(Proceedings|Companion|Workshop|Conference|Symposium)\b",
                                                  ref.get("raw") or "", re.I):
        v = "not_checkable"
        out["notes"].append("Not found, but conference/workshop papers without a DOI are often not indexed: check manually.")
    if v == "not_found" and ref.get("type") in ("web", "other", "book") and not doi:
        v = "not_checkable"
        out["notes"].append("Not found, but books, reports, web pages and grey literature are poorly covered: check manually.")
    if rec is not None and not doi and ref.get("type") == "book" and (rec.get("type") or "").lower() in ARTICLE_TYPES \
            and v in ("verified", "verified_with_issues", "author_mismatch", "uncertain") \
            and not (sc and sc["first_author_position"] and (sc["year_diff"] or 0) <= 1):
        # a book matched to a journal item of the same title is usually a review of the book, not the book
        out["notes"].append(f"Only a journal item with a similar title was found ('{rec.get('title')}', "
                            f"{', '.join(rec.get('authors', [])[:2])}, {rec.get('year')}), probably a book review. "
                            "Books are poorly covered: check in a library catalogue.")
        v, rec, sc = "not_checkable", None, None
    if v == "not_found" and out.pop("_oa_skipped", False):
        v = "skipped"  # OpenAlex was never searched: absence elsewhere is not evidence of fabrication
        out["notes"].append("Not found in Crossref, and OpenAlex could not be searched: NOT checked. "
                            "Re-run with an API key or tomorrow.")
    out.pop("_oa_skipped", None)
    out.update(verdict=v, match=rec, scores=sc)
    if rec is not None and v in ("verified", "verified_with_issues", "author_mismatch", "uncertain"):
        out["discrepancies"] = discrepancies(ref, rec, sc)
        if rec.get("is_retracted"):
            out["notes"].append("RETRACTED according to OpenAlex.")
        if not doi and rec.get("doi") and v in ("verified", "verified_with_issues") and _doi_suggestion_safe(ref, rec, sc):
            out["notes"].append(f"This work seems to have a DOI (APA 7 requires it): https://doi.org/{rec['doi']} "
                                "– confirm it is the same work before adding it.")
            out["suggested_doi"] = rec["doi"]
    return out


BOOKISH = ("book", "chapter", "other", "web")
ARTICLE_TYPES = {"article", "journal-article", "review", "proceedings-article", "letter", "editorial", "erratum",
                 "peer-review", "paratext"}


def _doi_suggestion_safe(ref: dict, rec: dict, sc: dict) -> bool:
    """Only suggest a DOI for an entry without one when the record is very likely the same work:
    near-identical title, same first author, same year, and a compatible kind of work (a book is not given
    the DOI of a review of that book, or of a journal article with the same title)."""
    if sc["title"] < 0.95 or not sc["first_author"] or (sc["year_diff"] or 0) > 0:
        return False
    rtype = (rec.get("type") or "").lower()
    if ref.get("type") in BOOKISH and rtype in ARTICLE_TYPES:
        return False
    if ref.get("type") == "journal" and rtype in ("book", "book-chapter", "monograph", "edited-book"):
        return False
    return True


def verify_all(cit: dict, use_crossref=True, max_searches=None, only_ids=None, log=print) -> dict:
    lk = Lookup(use_crossref=use_crossref, max_searches=max_searches, log=log)
    results = []
    refs = [r for r in cit["references"] if not only_ids or r["id"] in only_ids]
    for i, ref in enumerate(refs):
        res = verify_reference(ref, lk)
        results.append(res)
        if log:
            log(f"[{i + 1}/{len(refs)}] {ref['id']} {res['verdict']:<22} {(ref.get('title') or ref.get('raw') or '')[:70]}",
                file=sys.stderr)
    counts: dict[str, int] = {}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    if Budget.exhausted:
        lk.warnings.append("OpenAlex daily budget exhausted during the run. Add a free API key (onboarding) "
                           "or re-run tomorrow; cached results are reused.")
    return {"results": results, "counts": counts, "openalex_searches": lk.searches,
            "openalex_spent_usd": round(Budget.spent_usd, 4), "openalex_remaining_usd": Budget.remaining_usd,
            "api_key_used": bool(openalex_key()), "warnings": lk.warnings}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("citations_json")
    ap.add_argument("-o", "--out")
    ap.add_argument("--no-crossref", action="store_true")
    ap.add_argument("--max-searches", type=int)
    ap.add_argument("--only", help="comma-separated reference ids (R1,R5)")
    a = ap.parse_args(argv)
    res = verify_all(read_json(a.citations_json), use_crossref=not a.no_crossref, max_searches=a.max_searches,
                     only_ids=set(a.only.split(",")) if a.only else None)
    if a.out:
        write_json(a.out, res)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
