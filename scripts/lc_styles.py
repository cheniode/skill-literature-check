"""Rule sets for reference styles other than APA 7 (APA 7 lives in lc_style.py).

Styles: IEEE, Vancouver (NLM/ICMJE), ACL (ACL Anthology, acl_natbib), Springer LNCS (splncs04),
Chicago author-date (17th ed.). Each rule is a conservative pattern check on the entry text plus the
parsed fields; rules that can misfire are warnings. Findings have the same shape as APA findings.

Sources: IEEE Reference Guide (2023); NLM "Citing Medicine" and the ICMJE recommendations; ACL
Anthology / ACL style files (acl_natbib.bst); Springer LNCS author guidelines (splncs04.bst);
The Chicago Manual of Style, 17th ed., ch. 15 (author-date).
"""
from __future__ import annotations

import re

from lc_common import norm, norm_name, strip_accents

STYLES = {
    # mode: citation mode the style uses; order: reference list order; parse: parser style tags that fit;
    # etal_min: number of authors from which the in-text citation uses "et al." (author-date styles);
    # bib: accepted LaTeX bibliography styles (substrings of doc.latex.bib_style)
    "ieee": {"name": "IEEE", "mode": "numeric", "order": "citation", "parse": {"ieee"},
             "bib": ("ieeetr", "biblatex:ieee")},
    "vancouver": {"name": "Vancouver", "mode": "numeric", "order": "citation", "parse": {"vancouver"},
                  "bib": ("vancouver", "biblatex:vancouver", "biblatex:nejm", "unsrtnat")},
    "acl": {"name": "ACL", "mode": "author-date", "order": "alpha", "parse": {"acl"}, "etal_min": 3,
            "bib": ("acl_natbib", "acl")},
    "lncs": {"name": "Springer LNCS", "mode": "numeric", "order": "either", "parse": {"lncs"},
             "bib": ("splncs",)},
    "chicago": {"name": "Chicago author-date", "mode": "author-date", "order": "alpha", "parse": {"chicago"},
                "etal_min": 4, "bib": ("biblatex:chicago", "chicago")},
}
ALIASES = {
    "ieee": "ieee", "ieeetran": "ieee",
    "vancouver": "vancouver", "nlm": "vancouver", "icmje": "vancouver", "citingmedicine": "vancouver",
    "acl": "acl", "aclanthology": "acl", "aclnatbib": "acl", "naacl": "acl", "emnlp": "acl", "eacl": "acl",
    "lncs": "lncs", "springerlncs": "lncs", "llncs": "lncs", "splncs": "lncs", "splncs04": "lncs", "springer": "lncs",
    "chicago": "chicago", "chicagoauthordate": "chicago", "chicagoad": "chicago", "cmos": "chicago",
    "chicago17": "chicago", "chicagoauthordate17": "chicago",
}
PATTERN = {
    "ieee": "[1] A. B. Author and C. Author, \"Article title,\" Abbrev. Journal, vol. 1, no. 2, pp. 3–9, Mon. Year.",
    "vancouver": "1. Author AB, Author C. Article title. Abbrev Journal. Year;Vol(Issue):pages.",
    "acl": "Firstname Author and Firstname Author. Year. Title. In Proceedings of ..., pages 1–9.",
    "lncs": "1. Author, A.B., Author, C.: Title. Journal 1(2), 3–9 (Year)",
    "chicago": "Author, First, and First Author. Year. \"Article Title.\" Journal 1 (2): 3–9.",
}


def resolve(name: str | None) -> str | None:
    """Style key for a user-given name ('IEEE', 'Chicago author-date', 'springer lncs', ...), or None."""
    if not name:
        return None
    k = re.sub(r"[^a-z0-9]", "", name.lower())
    k = re.sub(r"(style|17th|17|ed|edition)$", "", k) or k
    return ALIASES.get(k) or ALIASES.get(re.sub(r"\d+$", "", k))


def _f(ref, rule, sev, msg):
    return {"reference_id": ref["id"], "where": ref.get("loc") or ref.get("key"), "rule": rule, "severity": sev,
            "message": msg, "entry": ref.get("raw", "")[:160]}


def _body(ref) -> str:
    """Entry text without its leading number."""
    return re.sub(r"^\s*(?:\[\d+\]|\d{1,3}\.)\s+", "", ref.get("raw", "").strip())


def _authors_part(ref, s: str) -> str:
    t = ref.get("title") or ""
    i = s.find(t[:25]) if t else -1
    return s[:i] if i > 0 else s[:120]


def _after(ref, s: str) -> str:
    t = ref.get("title") or ""
    if t and t in s:
        return s[s.find(t) + len(t):].lstrip("\"”'’,.: ")
    return ref.get("after_title") or ""


def _italic(ref) -> str:
    return norm(" ".join(ref.get("italic", [])))


def _italic_check(ref, fmt, what: str, text: str | None, style_name: str) -> list[dict]:
    st = next((k for k, v in STYLES.items() if v["name"] == style_name or k == style_name.lower()), None)
    if st and ref.get("style") not in STYLES[st]["parse"]:
        return []  # the entry's parts were not recognised reliably; the pattern error is reported instead
    if fmt not in ("docx", "md") or not text or not norm(text):
        return []
    if norm(text)[:40] not in _italic(ref):
        return [_f(ref, f"{what}_italics", "warning", f"{style_name}: the {what.replace('_', ' ')} should be italic: '{text[:60]}'.")]
    return []


def _n_listed(ref) -> int:
    return sum(1 for a in ref.get("authors", []) if not a.get("others"))


def _has_etal(ref, s) -> bool:
    return any(a.get("others") for a in ref.get("authors", [])) or bool(re.search(r"\bet\s+al\.|\band\s+(?:\d+\s+)?others\b", s))


def _db_authors(verify) -> int | None:
    m = (verify or {}).get("match") or {}
    a = m.get("authors")
    return len(a) if isinstance(a, list) and a and verify.get("verdict") in ("verified", "verified_with_issues") else None


def _doi_suggestion(ref, verify, fmt_doi: str) -> list[dict]:
    if verify and verify.get("suggested_doi"):
        return [_f(ref, "missing_doi", "warning", f"No DOI, but the database lists {fmt_doi.format(verify['suggested_doi'])} "
                                                   "for this work: check it is the same work, then add it.")]
    return []


# --------------------------------------------------------------------------- IEEE

def check_ieee(ref, fmt, verify) -> list[dict]:
    out, s, raw = [], _body(ref), ref.get("raw", "").strip()
    if ref.get("number") is not None and not re.match(r"^\s*\[\d+\]", raw):
        out.append(_f(ref, "ieee_number", "warning", "IEEE numbers entries in square brackets: '[1]'."))
    auth = _authors_part(ref, s)
    if re.match(r"^\s*[A-ZÀ-ɏ][\w'’\-]+,\s+[A-Z]\.", auth):
        out.append(_f(ref, "ieee_author_order", "error", "IEEE puts initials before the surname: 'J. A. Smith', not 'Smith, J. A.'."))
    if "&" in auth:
        out.append(_f(ref, "ieee_author_and", "error", "Use 'and' (not '&') before the last author."))
    n = _n_listed(ref)
    if n > 6 and not _has_etal(ref, auth):
        out.append(_f(ref, "ieee_et_al", "warning", f"{n} authors listed: IEEE gives the first author followed by 'et al.' "
                                                    "when there are more than six."))
    dbn = _db_authors(verify)
    if _has_etal(ref, auth) and dbn is not None and dbn <= 6:
        out.append(_f(ref, "ieee_et_al", "warning", f"'et al.' used, but the work has only {dbn} authors: IEEE lists all "
                                                    "authors up to six."))
    typ = ref.get("type")
    title = ref.get("title") or ""
    if typ in ("journal", "chapter") and title and not re.search(r"[\"“]" + re.escape(title[:20]), s):
        out.append(_f(ref, "ieee_title_quotes", "error", "IEEE puts article and paper titles in quotation marks: "
                                                         "'\"Title,\" Journal, ...' (comma inside the quotes)."))
    after = _after(ref, s)
    if typ == "journal":
        if ref.get("volume") and not re.search(r"\bvol\.\s*\w", after):
            out.append(_f(ref, "ieee_vol", "error", "Write the volume as 'vol. 12'."))
        if ref.get("issue") and not re.search(r"\bno\.\s*\w", after):
            out.append(_f(ref, "ieee_no", "error", "Write the issue as 'no. 3'."))
        out += _italic_check(ref, fmt, "journal_name", ref.get("source"), "IEEE")
    if typ in ("journal", "chapter") and ref.get("pages"):
        single = not re.search(r"[-–]", ref["pages"])
        if not re.search(r"\bpp?\.\s*[A-Za-z]?\d", after) and not re.search(r"Art\.\s*no\.", after):
            out.append(_f(ref, "ieee_pp", "error", "Give page ranges as 'pp. 45–67' (single page: 'p. 45')."))
        elif single and re.search(r"\bpp\.", after) or (not single and re.search(r"\bp\.\s*\d", after)):
            out.append(_f(ref, "ieee_pp", "warning", "Use 'p.' for one page and 'pp.' for a range."))
    if typ == "chapter" and not re.match(r"^(?:in|presented at)\s", after):
        out.append(_f(ref, "ieee_in", "warning", "Conference papers and chapters: 'in Proc. ...' or 'in Book Title, ...'."))
    if typ == "book":
        out += _italic_check(ref, fmt, "book_title", title, "IEEE")
        if not re.search(r":\s*[^,]+,\s*(?:1[5-9]|20)\d\d", after):
            out.append(_f(ref, "ieee_book_pub", "warning", "Books: 'City, Country: Publisher, Year.'"))
    if re.search(r"https?://(?:dx\.)?doi\.org/", s):
        out.append(_f(ref, "ieee_doi", "warning", "IEEE writes DOIs as 'doi: 10.xxxx/...', not as a doi.org link."))
    out += _doi_suggestion(ref, verify, "doi: {}")
    return out


# --------------------------------------------------------------------------- Vancouver

def check_vancouver(ref, fmt, verify) -> list[dict]:
    out, s = [], _body(ref)
    auth = re.split(r"(?<=[A-Za-z])\.\s|\s\((?:1[5-9]|20)\d\d", s, maxsplit=1)[0]  # authors end at the first '. 
    if re.search(r"[A-ZÀ-ɏ][a-zà-ɏ'’\-][\w'’\-]*,\s+[A-Z]{1,3}\.?(?:\s|,|$)", auth):
        out.append(_f(ref, "vancouver_author", "error", "Vancouver writes authors as 'Smith JA' (surname, initials without "
                                                         "periods or comma)."))
    elif re.search(r"\b[A-Z]\.[A-Z]?\.?(?:,|\s)", auth) and not re.search(r"\b(?:[A-Z]{1,4})(?:,|\.\s)", auth):
        out.append(_f(ref, "vancouver_initials", "error", "Initials have no periods in Vancouver: 'Smith JA'."))
    if re.search(r"\s(?:&|and)\s", auth):
        out.append(_f(ref, "vancouver_and", "error", "Vancouver separates all authors with commas, no 'and' or '&'."))
    n = len(re.findall(r"[A-ZÀ-ɏ][\w'’\-\u0300-\u036f]+,?\s[A-Z]{1,4}(?=[,.\s]|$)", re.split(r"\bet\s+al", auth)[0])) or _n_listed(ref)
    if n > 6 and not _has_etal(ref, auth):
        out.append(_f(ref, "vancouver_et_al", "warning", f"{n} authors listed: Vancouver (ICMJE) lists the first six, "
                                                         "then 'et al.'."))
    elif _has_etal(ref, auth) and n < 6:
        out.append(_f(ref, "vancouver_et_al", "warning", f"'et al.' after {n} author(s): Vancouver lists the first six "
                                                         "authors before 'et al.'."))
    typ = ref.get("type")
    title = ref.get("title") or ""
    if re.search(r"[\"“]" + re.escape(title[:20]), s) if title else False:
        out.append(_f(ref, "vancouver_quotes", "error", "Vancouver does not put titles in quotation marks."))
    bookish = re.search(r"\b[A-Z][\w .,()]{1,40}:\s*[^;:]{2,80}?[;.,]\s*(?:1[5-9]|20)\d\d\.?\s*$", s.split("http")[0].strip())
    if bookish:
        typ = "book"
    if typ == "journal":
        if not re.search(r"(?:1[5-9]|20)\d\d[^;]{0,20};\s*\d+\s*(?:\([^)]+\))?\s*:\s*[A-Za-z]?\d", s):
            out.append(_f(ref, "vancouver_journal", "error", "Journal details should read 'Year;Volume(Issue):Pages' "
                                                              "(e.g. '2019;111(3):45-67')."))
        src = ref.get("source") or ""
        if re.search(r"\b[A-Z][a-z]{0,8}\.\s+[A-Z]", src):
            out.append(_f(ref, "vancouver_journal_abbr", "warning", f"NLM journal abbreviations have no periods: '{src}' "
                                                                    f"→ '{src.replace('.', '')}'."))
        if title and fmt in ("docx", "odt", "md") and norm(title)[:40] in _italic(ref):
            out.append(_f(ref, "vancouver_italics", "warning", "Vancouver does not use italics for titles."))
    if typ in ("journal", "chapter", "other") and title:
        from lc_style import looks_title_case
        if looks_title_case(title):
            out.append(_f(ref, "title_sentence_case", "warning", f"Title looks like Title Case; Vancouver uses sentence "
                                                                  f"case: '{title[:80]}'. (Ignore if the capitals are proper nouns.)"))
    if typ == "book" and not re.search(r":\s*[^;]+;\s*(?:1[5-9]|20)\d\d", s):
        out.append(_f(ref, "vancouver_book", "warning", "Books: 'Place: Publisher; Year.'"))
    out += _doi_suggestion(ref, verify, "doi:{}")
    return out


# --------------------------------------------------------------------------- ACL

def check_acl(ref, fmt, verify) -> list[dict]:
    out, s = [], _body(ref)
    if ref.get("style") not in ("acl",) and ref.get("parse_ok") is not None:
        pass  # pattern problem reported by check_entry
    auth = s.split(f". {ref.get('year', '')}.")[0] if ref.get("year") else _authors_part(ref, s)
    if re.match(r"^\s*(?:(?:van|von|de|der)\s)*[A-ZÀ-ɏ][\w'’\-]+,\s+[A-Z]", auth):
        out.append(_f(ref, "acl_author_order", "error", "ACL writes names in full, given name first: 'Mary Smith', not "
                                                        "'Smith, M.'."))
    if "&" in auth:
        out.append(_f(ref, "acl_author_and", "error", "Use 'and' (not '&') before the last author."))
    n = _n_listed(ref)
    if n == 2 and re.search(r",\s+and\s", auth):
        out.append(_f(ref, "acl_serial_comma", "warning", "Two authors: 'A and B', without a comma."))
    elif n >= 3 and re.search(r"[^,]\s+and\s+[A-ZÀ-ɏ]", auth) and not re.search(r",\s+and\s", auth):
        out.append(_f(ref, "acl_serial_comma", "warning", "Three or more authors: put a comma before the final 'and'."))
    typ = ref.get("type")
    after = _after(ref, s)
    if typ == "chapter" and (ref.get("pages") or re.search(r"\bpp?\.\s*\d", after)) and not re.search(r"\bpages\s+\d", after):
        out.append(_f(ref, "acl_pages", "warning", "Proceedings papers give the pages as 'pages 45–67'."))
    if (typ == "journal" or re.search(r"\s\d+\s*\(\w+\)\s*:\s*\d", after)) and not re.search(r",\s*\d+(?:\([^)]+\))?:\s*[A-Za-z]?\d", after):
        out.append(_f(ref, "acl_journal", "warning", "Journal details should read 'Journal, Volume(Issue):Pages.'"))
    if typ == "chapter" and fmt in ("docx", "odt", "md") and ref.get("source"):
        out += _italic_check(ref, fmt, "venue", ref["source"], "ACL")
    out += _doi_suggestion(ref, verify, "https://doi.org/{}")
    return out


# --------------------------------------------------------------------------- Springer LNCS

def check_lncs(ref, fmt, verify) -> list[dict]:
    out, s = [], _body(ref)
    if not re.match(r"^[^:]{2,600}?:\s", s):
        out.append(_f(ref, "lncs_colon", "error", "LNCS ends the author list with a colon: 'Smith, J., Jones, M.: Title.'"))
    auth = s.split(":")[0] if ":" in s[:600] else _authors_part(ref, s)
    if re.match(r"^\s*[A-Z]\.(?:\s?[A-Z]\.)*\s+[A-ZÀ-ɏ]", auth):
        out.append(_f(ref, "lncs_author_order", "error", "LNCS puts the surname first: 'Smith, J.A.'."))
    if re.search(r"\s(?:&|and)\s", auth):
        out.append(_f(ref, "lncs_and", "warning", "LNCS separates authors with commas only: 'Smith, J., Jones, M.:'."))
    if not re.search(r"\((?:1[5-9]|20)\d\d[a-z]?\)", re.sub(r"https?://\S+", "", s)):
        out.append(_f(ref, "lncs_year", "error", "LNCS gives the year in parentheses at the end: '... 45–67 (2019)'."))
    typ = ref.get("type")
    after = s[s.find(ref["title"]) + len(ref["title"]):] if ref.get("title") and ref["title"] in s else s
    if typ == "journal" and re.search(r"\bpp?\.\s*\d", after):
        out.append(_f(ref, "lncs_journal_pp", "warning", "Journal articles: no 'pp.' before the pages: 'Journal 12(3), 45–67 (2019)'."))
    if typ == "chapter":
        if not re.search(r"\bIn:\s", after):
            out.append(_f(ref, "lncs_in", "warning", "Proceedings papers and chapters: 'In: Editor, A. (ed.) Book Title, pp. 1–10. Publisher, City (Year)'."))
        if ref.get("pages") and not re.search(r"\bpp?\.\s*\d", after):
            out.append(_f(ref, "lncs_pp", "warning", "Proceedings papers and chapters: pages as 'pp. 45–67'."))
    if re.search(r"\bdoi:\s*10\.", s, re.I):
        out.append(_f(ref, "lncs_doi", "warning", "Springer writes DOIs as links: 'https://doi.org/10.xxxx/...'."))
    out += _doi_suggestion(ref, verify, "https://doi.org/{}")
    return out


# --------------------------------------------------------------------------- Chicago author-date

def check_chicago(ref, fmt, verify) -> list[dict]:
    out, s = [], _body(ref)
    y = ref.get("year") or ""
    if y and re.search(r"\(\s*" + re.escape(y) + r"\s*\)", s[:400]):
        out.append(_f(ref, "chicago_year", "error", "Chicago author-date puts the year after the authors without "
                                                    "parentheses: 'Smith, John. 2019. Title.'"))
    auth = s.split(f". {y}.")[0] if y and f". {y}." in s else _authors_part(ref, s)
    authors = [a for a in ref.get("authors", []) if not a.get("others") and not a.get("group")]
    if authors and not re.match(r"^\s*(?:(?:van|von|de|der|den|da|du|del|la|le)\s)*[^\s,]+(?:\s[^\s,]+)?,\s+[A-Z]", auth) \
            and not (ref.get("authors") or [{}])[0].get("group"):
        out.append(_f(ref, "chicago_first_author", "error", "Invert only the first author's name: 'Smith, John, and Mary Jones.'"))
    if len(authors) >= 2 and re.search(r",\s+and\s+[A-ZÀ-ɏ][\w'’\-]+,\s+[A-Z]|,\s+[A-ZÀ-ɏ][\w'’\-]+,\s+[A-Z][a-z]*\.?,", auth[auth.find(",") + 1:] if "," in auth else ""):
        out.append(_f(ref, "chicago_other_authors", "warning", "Only the first author is inverted; give the others as "
                                                               "'Mary Jones'."))
    if "&" in auth:
        out.append(_f(ref, "chicago_and", "error", "Use 'and' (not '&') before the last author."))
    n = _n_listed(ref)
    if n > 10 and not _has_etal(ref, auth):
        out.append(_f(ref, "chicago_et_al", "warning", f"{n} authors listed: for more than ten, Chicago lists the first "
                                                       "seven followed by 'et al.'."))
    typ = ref.get("type")
    title = ref.get("title") or ""
    quoted = bool(title) and bool(re.search(r"[\"“]" + re.escape(title[:20]), s))
    if typ in ("journal", "chapter") and title and not quoted:
        out.append(_f(ref, "chicago_title_quotes", "error", "Article and chapter titles go in quotation marks: "
                                                            "'\"Title.\" Journal ...' (period inside the quotes)."))
    if typ == "book" and quoted:
        out.append(_f(ref, "chicago_book_quotes", "error", "Book titles are italic, not in quotation marks."))
    from lc_style import MINOR
    words = [w for seg in re.split(r"[:?!]\s+", title) for w in re.findall(r"[A-Za-zÀ-ɏ][\wÀ-ɏ'’\-]*", seg)[1:]] if title else []
    lower = [w for w in words if w.lower() not in MINOR and w[0].islower() and not re.search(r"\d", w)]
    if len(words) >= 3 and len(lower) >= 2:
        out.append(_f(ref, "chicago_headline_case", "warning", f"Chicago uses headline-style capitalization for titles: "
                                                               f"'{title[:80]}'."))
    after = _after(ref, s)
    if typ == "journal":
        if not re.search(r"\d+\s*(?:\(\s*[^)]+\)|,\s*no\.\s*\w+)?\s*:\s*[A-Za-z]?\d", after):
            out.append(_f(ref, "chicago_journal", "warning", "Journal details should read 'Journal 12 (3): 45–67.'"))
        out += _italic_check(ref, fmt, "journal_name", ref.get("source"), "Chicago")
    if typ == "book":
        out += _italic_check(ref, fmt, "book_title", title, "Chicago")
    if re.search(r"\bdoi:\s*10\.", s, re.I):
        out.append(_f(ref, "chicago_doi", "warning", "Chicago writes DOIs as links: 'https://doi.org/10.xxxx/...'."))
    if not s.rstrip().endswith("."):
        out.append(_f(ref, "end_period", "warning", "Entry should end with a period."))
    out += _doi_suggestion(ref, verify, "https://doi.org/{}")
    return out


CHECKS = {"ieee": check_ieee, "vancouver": check_vancouver, "acl": check_acl, "lncs": check_lncs, "chicago": check_chicago}


def check_entry(ref: dict, fmt: str, verify: dict | None, style: str) -> list[dict]:
    st = STYLES[style]
    if not ref.get("parse_ok"):
        out = [_f(ref, "unparseable", "error", f"Entry does not follow the {st['name']} pattern: {PATTERN[style]}")]
        s = _body(ref)
        if style in ("lncs", "vancouver", "chicago") and re.match(r"^[A-ZÀ-ɏ]\.\s?(?:[A-ZÀ-ɏ]\.\s?)*[A-ZÀ-ɏ][a-z]", s):
            out.append(_f(ref, f"{style}_author_order", "error", f"{st['name']} puts the surname first."))
        return out
    out = []
    if ref.get("style") not in st["parse"] and not (ref.get("authors") or [{}])[0].get("group"):
        out.append(_f(ref, "style_pattern", "error", f"Entry does not look like {st['name']} style. Expected: {PATTERN[style]}"))
    return out + CHECKS[style](ref, fmt, verify)


def _sort_candidates(r) -> tuple[str, str]:
    """(lowest, highest) sort key the first author could have: BibTeX and people sort particles ('van der Lee'),
    double surnames ('Madrazo Azpiazu') and braced accents differently, so any of them is accepted."""
    a = (r.get("authors") or [{"family": r.get("title") or ""}])[0]
    raw = _body(r)
    pre = re.split(r"\.\s+(?:1[5-9]|20)\d\d", raw)[0]
    name = raw.split(",")[0] if r.get("style") in ("chicago", "lncs", "vancouver") else re.split(r",|\s+and\s+|\s*&\s*", pre)[0]
    toks = [t for t in re.findall(r"[^\W\d_][\w'’\-]*", strip_accents(name)) if len(t) > 1]
    fam = strip_accents(a.get("family", "")).lower()
    cands = {re.sub(r"[^a-z ]", "", fam)}
    if r.get("style") not in ("chicago", "lncs", "vancouver") and toks:  # given name first: surname at the end
        sub = [toks[-1:], toks[-2:] if len(toks) >= 3 else toks[-1:]]
        sub += [toks[i:] for i, t in enumerate(toks) if t.lower() in ("van", "von", "de", "der", "den", "da", "du", "del", "la", "le", "vor")]
        for x in sub:
            cands.add(re.sub(r"[^a-z ]", "", " ".join(x).lower()))
        part = [t for t in toks if t.lower() not in ("van", "von", "de", "der", "den", "da", "du", "del", "la", "le", "vor")]
        if part:
            cands.add(re.sub(r"[^a-z ]", "", part[-1].lower()))
    cands = {c.strip() for c in cands if c.strip()} or {""}
    return min(cands), max(cands)


def _alpha_key(r):
    a = r.get("authors") or [{"family": r.get("title") or ""}]
    fam = strip_accents(a[0]["family"]).lower()
    fam = re.sub(r"^(the|a|an)\s+", "", fam) if a[0].get("group") else fam
    return re.sub(r"[^a-z ]", "", fam)


def check_list_level(refs: list[dict], cites: list[dict], style: str, fmt: str = "") -> list[dict]:
    st, out = STYLES[style], []
    pdf = fmt == "pdf"  # text extraction from two-column PDFs can change the order of entries
    if not refs:
        return out
    numbered = [r for r in refs if r.get("number") is not None]
    if st["mode"] == "numeric":
        nums = [r["number"] for r in numbered]
        if nums and nums != list(range(1, len(nums) + 1)):
            bad = next(i for i, x in enumerate(nums) if x != i + 1)
            out.append(_f(numbered[bad], "numbering", "error", f"Reference numbers are not consecutive: entry {nums[bad]} "
                                                               f"where {bad + 1} was expected."))
        first = []
        for c in cites:
            n = c.get("number")
            if n is not None and n not in first:
                first.append(n)
        by_cite = first == sorted(first) and bool(first)
        alpha_keys = [_alpha_key(r) for r in numbered]
        by_alpha = alpha_keys == sorted(alpha_keys)
        if st["order"] == "citation" and first and not by_cite:
            i = next(i for i, x in enumerate(first) if x != sorted(first)[i])
            out.append({"reference_id": None, "where": "reference list", "rule": "list_order", "severity": "error",
                        "message": f"{st['name']} numbers references in the order they are first cited, but [{first[i]}] "
                                   f"is cited before [{sorted(first)[i]}].", "entry": ""})
        if st["order"] == "either" and first and not by_cite and not by_alpha:
            out.append({"reference_id": None, "where": "reference list", "rule": "list_order", "severity": "warning",
                        "message": f"References are neither in order of first citation nor alphabetical ({st['name']} "
                                   "uses one of the two).", "entry": ""})
    else:
        keys = [_sort_candidates(r) for r in refs]
        for i in range(1, len(refs)):
            if keys[i][1] < keys[i - 1][0]:  # out of order whichever way the names are sorted
                out.append(_f(refs[i], "list_order", "warning" if pdf else "error", f"Reference list not alphabetical: "
                                                              f"'{(refs[i].get('authors') or [{'family': '?'}])[0]['family']}' "
                                                              f"comes after '{(refs[i - 1].get('authors') or [{'family': '?'}])[0]['family']}'."
                                                              + (" (In a PDF, check the order in the original: text extraction can mix columns.)" if pdf else "")))
        seen = {}
        for r in refs:
            if r.get("authors") and r.get("year"):
                k = (tuple(norm_name(a["family"]) for a in r["authors"]), re.sub(r"[a-z]$", "", r["year"]))
                seen.setdefault(k, []).append(r)
        for group in seen.values():
            if len(group) > 1 and len({g["year"] for g in group}) < len(group):
                for g in group:
                    out.append(_f(g, "year_suffix_needed", "error", "Same author(s) and year as another entry: add a, b, … "
                                                                    "after the year (and in the citations)."))
    return out


def check_bib(refs: list[dict], latex: dict, style: str) -> list[dict]:
    st, out = STYLES[style], []
    bs = (latex.get("bib_style") or "").lower()
    if not any(b in bs for b in st["bib"]):
        out.append({"reference_id": None, "where": "preamble", "rule": "bib_style", "severity": "warning",
                    "message": f"Bibliography style is {latex.get('bib_style') or 'not set'}; for {st['name']} use the "
                               f"official style ({' / '.join(st['bib'])}) or the journal's own.", "entry": ""})
    req = {"article": ["author", "title", "journal|journaltitle", "year|date", "volume", "pages|eid"],
           "book": ["author|editor", "title", "publisher", "year|date"],
           "incollection": ["author", "title", "booktitle", "publisher", "year|date", "pages"],
           "inproceedings": ["author", "title", "booktitle", "year|date"]}
    for r in refs:
        f = r.get("fields") or {}
        for need in req.get(r.get("bibtype", ""), []):
            if not any(f.get(x) for x in need.split("|")):
                out.append(_f(r, "bib_missing_field", "error", f"@{r['bibtype']}{{{r['key']}}} lacks '{need}'."))
        if style == "acl" and r.get("bibtype") == "inproceedings" and not f.get("pages"):
            out.append(_f(r, "bib_missing_field", "warning", f"{r['key']}: no 'pages' field (ACL lists the pages of proceedings papers)."))
        if f.get("pages") and re.search(r"\d-\d", f["pages"]) and "--" not in f["pages"]:
            out.append(_f(r, "bib_page_dash", "warning", f"{r['key']}: use '--' for page ranges in BibTeX."))
    return out


PARSE_TO_STYLE = {"ieee": "ieee", "vancouver": "vancouver", "acl": "acl", "lncs": "lncs", "chicago": "chicago",
                  "apa": "apa7", "nature": "nature", "initials-first": "elsevier"}


def detect(refs: list[dict]) -> tuple[str | None, float]:
    """Most common entry pattern among the parsed references: (style key or 'nature'/'elsevier', share)."""
    tags = []
    for r in refs:
        if not r.get("parse_ok"):
            continue
        t = r.get("style") or ("apa" if r.get("raw") and re.search(r"\((?:1[5-9]|20)\d\d[a-z]?|n\.d\.", r["raw"][:300]) else None)
        if t:
            tags.append(PARSE_TO_STYLE.get(t, t))
    if not tags:
        return None, 0.0
    best = max(set(tags), key=tags.count)
    return best, tags.count(best) / len(tags)
