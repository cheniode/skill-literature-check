"""Check page numbers in in-text citations.

For every citation with a page locator (or a direct quotation):
  1. Range check (no full text needed): is the cited page inside the work's page range
     (from the reference entry or the database record)?
  2. Full-text check, if a PDF of the cited work is available:
       --fulltext-dir DIR   PDFs supplied by the user (matched to references by DOI or title)
       --download-oa        download open-access PDFs (best_oa_location.pdf_url, free)
     * direct quotation -> searched in the text; reports the page it is actually on
     * paraphrase       -> the cited page's text is put in `needs_judgement` for the agent to read
  3. Anything that cannot be checked is listed in `manual` - never silently skipped.

Printed page numbers are inferred from page headers/footers, falling back to the article's first page.

Usage: python3 lc_pages.py citations.json match.json verify.json [--fulltext-dir DIR] [--download-oa] [-o pages.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import (STOPWORDS, cache_dir, clean_doi, http_get, norm, read_json,  # noqa: E402
                       title_similarity, unify_dashes, write_json)


def _int(x):
    try:
        return int(str(x).strip())
    except (TypeError, ValueError):
        return None


def _roman(s: str):
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    s = s.lower()
    if not s or any(c not in vals for c in s):
        return None
    tot = 0
    for i, c in enumerate(s):
        v = vals[c]
        tot += -v if i + 1 < len(s) and vals[s[i + 1]] > v else v
    return tot


def page_value(p: str):
    p = str(p).strip()
    return _int(p) if p.isdigit() else _int(re.sub(r"^[A-Za-z]+", "", p)) if re.match(r"^[A-Za-z]+\d+$", p) else None


# --------------------------------------------------------------------------- full text


class FullText:
    def __init__(self, path: Path, source: str):
        from lc_convert import pdf_pages_text

        self.path = path
        self.source = source
        self.warnings: list[str] = []
        self.pages, self.ocr_pages = pdf_pages_text(path, self.warnings, allow_ocr=True)
        self.norm_pages = [norm(p) for p in self.pages]
        self.offset, self.offset_method = None, None

    def infer_offset(self, first_page_hint: int | None):
        """printed_page = physical_index(0-based) + offset."""
        votes = Counter()
        for i, p in enumerate(self.pages):
            lines = [ln.strip() for ln in p.split("\n") if ln.strip()]
            edge = lines[:3] + lines[-3:]
            for ln in edge:
                for tok in re.findall(r"(?<![\d.,/:-])(\d{1,4})(?![\d.,/:%-])", ln):
                    if len(ln) <= 120:
                        votes[int(tok) - i] += 1
        if votes:
            off, cnt = votes.most_common(1)[0]
            if cnt >= max(2, 0.4 * len(self.pages)):
                self.offset, self.offset_method = off, f"printed page numbers ({cnt}/{len(self.pages)} pages)"
                return
        if first_page_hint:
            self.offset, self.offset_method = first_page_hint, "article first page (assumes PDF starts at it)"
            return
        self.offset, self.offset_method = 1, "physical PDF pages (no printed page numbers found)"

    def physical(self, printed: int) -> int | None:
        i = printed - self.offset
        return i if 0 <= i < len(self.pages) else None

    def printed(self, physical: int) -> int:
        return physical + self.offset

    def find_quote(self, quote: str) -> list[int]:
        q = norm(quote)
        if len(q) < 8:
            return []
        hits = [i for i, t in enumerate(self.norm_pages) if q in t]
        if hits:
            return hits
        # across a page break
        for i in range(len(self.norm_pages) - 1):
            if q in self.norm_pages[i] + " " + self.norm_pages[i + 1]:
                return [i]
        # fuzzy: OCR noise, hyphenation, small wording changes
        from difflib import SequenceMatcher

        best, best_i = 0.0, None
        qw = q.split()
        for i, t in enumerate(self.norm_pages):
            tw = t.split()
            if not tw:
                continue
            anchor = qw[0]
            for j, w in enumerate(tw):
                if w != anchor and not (len(qw) > 1 and w == qw[1]):
                    continue
                window = " ".join(tw[max(0, j - 1): j + len(qw) + 2])
                r = SequenceMatcher(None, q, window).ratio()
                if r > best:
                    best, best_i = r, i
        return [best_i] if best >= 0.85 and best_i is not None else []

    def best_pages_for(self, claim: str, k: int = 3) -> list[tuple[int, float]]:
        cw = {w for w in norm(claim).split() if w not in STOPWORDS and len(w) > 3 and not w.isdigit()}
        if not cw:
            return []
        scores = []
        for i, t in enumerate(self.norm_pages):
            tw = set(t.split())
            scores.append((i, len(cw & tw) / len(cw)))
        return sorted(scores, key=lambda x: -x[1])[:k]


def _pdf_ok(path: Path) -> bool:
    try:
        return path.read_bytes()[:5] == b"%PDF-"
    except OSError:
        return False


def index_fulltext_dir(d: Path) -> list[dict]:
    from lc_convert import pdf_pages_text

    out = []
    for p in sorted(x for x in d.rglob("*") if x.suffix.lower() == ".pdf" or (x.is_file() and not x.suffix and _pdf_ok(x))):
        w: list[str] = []
        pages, _ = pdf_pages_text(p, w, allow_ocr=False, max_pages=2)
        head = " ".join(pages[:2])
        out.append({"path": p, "head": head, "dois": {clean_doi(m) for m in re.findall(r"10\.\d{4,9}/\S+", head)}})
    return out


def locate_fulltext(ref: dict, v: dict | None, idx: list[dict], download_oa: bool, notes: list) -> tuple[Path | None, str | None]:
    doi = ref.get("doi") or ((v or {}).get("match") or {}).get("doi")
    title = ref.get("title") or ""
    for e in idx:
        if doi and doi in e["dois"]:
            return e["path"], f"user-supplied PDF ({e['path'].name}, matched by DOI)"
        if ref.get("key") and e["path"].stem == ref["key"]:
            return e["path"], f"user-supplied PDF ({e['path'].name}, matched by file name)"
    for e in idx:
        if title and len(title) > 15:
            nt = norm(title)
            if nt in norm(e["head"]) or title_similarity(title, e["head"][:400]) > 0.9:
                return e["path"], f"user-supplied PDF ({e['path'].name}, matched by title)"
    if download_oa and v and v.get("match") and v["match"].get("oa_pdf_url"):
        url = v["match"]["oa_pdf_url"]
        dest = cache_dir() / ("oa_" + hashlib.sha256(url.encode()).hexdigest()[:20] + ".pdf")
        if not dest.exists():
            try:
                body, _ = http_get(url, binary=True, timeout=60, use_cache=False, headers={"Accept": "application/pdf"})
                dest.write_bytes(body)
            except Exception as e:  # noqa: BLE001
                notes.append(f"Open-access PDF download failed ({url}): {e}")
                return None, None
        if _pdf_ok(dest):
            return dest, f"open-access PDF ({url})"
        notes.append(f"Open-access link did not return a PDF ({url}); publishers often block automated downloads.")
        dest.unlink(missing_ok=True)
    return None, None


# --------------------------------------------------------------------------- main logic


def work_range(ref: dict, v: dict | None):
    lo = hi = None
    if ref.get("pages"):
        m = re.match(r"^\s*[A-Za-z]?(\d+)\s*-\s*[A-Za-z]?(\d+)", unify_dashes(str(ref["pages"])))
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi < lo:  # abbreviated "417-23"
                hi = int(str(lo)[: len(str(lo)) - len(str(hi))] + str(hi))
    if lo is None and v and v.get("match") and v.get("verdict") in ("verified", "verified_with_issues"):
        lo, hi = _int(v["match"].get("first_page")), _int(v["match"].get("last_page"))
    return lo, hi


def check_pages(cit: dict, match: dict, verify: dict, fulltext_dir: str | None = None,
                download_oa: bool = False) -> dict:
    refs = {r["id"]: r for r in cit["references"]}
    vmap = {v["id"]: v for v in verify.get("results", [])} if verify else {}
    idx = index_fulltext_dir(Path(fulltext_dir)) if fulltext_dir else []
    ft_cache: dict[str, FullText | None] = {}
    checks, manual, judge, notes = [], [], [], []
    for c in cit["citations"]:
        loc = c.get("locator") or {}
        pages = loc.get("pages") or []
        if not pages and not c.get("quote"):
            continue
        rids = match["links"].get(c["id"], [])
        label = c.get("raw") or c.get("key")
        if len(rids) != 1:
            checks.append({"citation_id": c["id"], "where": c["loc"], "citation": label, "status": "skipped",
                           "detail": "Citation is not linked to exactly one reference; fix matching first."})
            continue
        ref, v = refs[rids[0]], vmap.get(rids[0])
        rec = {"citation_id": c["id"], "reference_id": ref["id"], "where": c["loc"], "citation": label,
               "pages_cited": loc.get("raw"), "quote": c.get("quote"), "claim": c.get("context")}
        # 1. range check
        lo, hi = work_range(ref, v)
        bad = []
        for a, b in pages:
            pa, pb = page_value(a), page_value(b)
            if lo and hi and pa and pb and (pa < lo or pb > hi):
                bad.append(f"{a}-{b}" if a != b else a)
        if bad:
            rec.update(status="out_of_range",
                       detail=f"Cited page(s) {', '.join(bad)} outside the work's pages {lo}–{hi}.")
            checks.append(rec)
            continue
        # 2. full text
        if ref["id"] not in ft_cache:
            path, src = locate_fulltext(ref, v, idx, download_oa, notes)
            ft = None
            if path:
                try:
                    ft = FullText(path, src)
                    fp = lo or _int(((v or {}).get("match") or {}).get("first_page"))
                    ft.infer_offset(fp)
                except Exception as e:  # noqa: BLE001
                    notes.append(f"Could not read full text for {ref['id']}: {e}")
            ft_cache[ref["id"]] = ft
        ft = ft_cache[ref["id"]]
        if ft is None:
            rec.update(status="manual_check_required",
                       detail="No full text available: check this page number by hand.",
                       source_hint=_source_hint(ref, v), range_ok=bool(lo and hi))
            manual.append(rec)
            checks.append(rec)
            continue
        rec["fulltext"] = ft.source
        rec["page_mapping"] = ft.offset_method
        cited_phys = []
        for a, b in pages:
            pa, pb = page_value(a), page_value(b)
            if pa is None:
                continue
            for p in range(pa, (pb or pa) + 1):
                i = ft.physical(p)
                if i is not None:
                    cited_phys.append(i)
        if c.get("quote"):
            hits = ft.find_quote(c["quote"])
            if not hits:
                rec.update(status="quote_not_found",
                           detail="The quoted text was not found in the full text (wording may differ, or wrong source).")
            elif not pages:
                rec.update(status="quote_page_missing",
                           detail=f"Quote found on p. {ft.printed(hits[0])}, but the citation gives no page.")
            elif set(hits) & set(cited_phys):
                rec.update(status="ok", detail=f"Quote found on cited page {ft.printed(hits[0])}.")
            else:
                rec.update(status="page_mismatch",
                           detail=f"Quote is on p. {', '.join(str(ft.printed(h)) for h in hits)}, not on {loc.get('raw')}.")
            checks.append(rec)
            continue
        if not cited_phys:
            rec.update(status="manual_check_required",
                       detail=f"Cited page not present in the available PDF (mapping: {ft.offset_method}).",
                       source_hint=_source_hint(ref, v))
            manual.append(rec)
            checks.append(rec)
            continue
        best = ft.best_pages_for(c.get("context") or "")
        cited_score = max((s for i, s in ft.best_pages_for(c.get("context") or "", k=10**6) if i in cited_phys), default=0)
        rec.update(status="needs_judgement",
                   detail="Paraphrase: read the cited page and decide whether it supports the claim.",
                   cited_page_text="\n".join(ft.pages[i] for i in sorted(set(cited_phys)))[:6000],
                   keyword_overlap_cited=round(cited_score, 2),
                   best_matching_pages=[{"page": ft.printed(i), "overlap": round(s, 2)} for i, s in best])
        judge.append(rec)
        checks.append(rec)
    counts = Counter(ch["status"] for ch in checks)
    return {"checks": checks, "manual": manual, "needs_judgement": judge, "counts": dict(counts), "notes": notes}


def _source_hint(ref, v):
    m = (v or {}).get("match") or {}
    doi = ref.get("doi") or m.get("doi")
    return {"title": ref.get("title"), "doi_url": f"https://doi.org/{doi}" if doi else None,
            "open_access_pdf": m.get("oa_pdf_url"), "open_access_page": m.get("oa_landing_url")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("citations_json")
    ap.add_argument("match_json")
    ap.add_argument("verify_json", nargs="?")
    ap.add_argument("--fulltext-dir")
    ap.add_argument("--download-oa", action="store_true")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    res = check_pages(read_json(a.citations_json), read_json(a.match_json),
                      read_json(a.verify_json) if a.verify_json else {}, a.fulltext_dir, a.download_oa)
    if a.out:
        write_json(a.out, res)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
