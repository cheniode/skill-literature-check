"""Suggested corrections for the annotated copy, shown there as tracked changes (Word), \\lcrepl markup (LaTeX),
CriticMarkup (Markdown) or field changes in the annotated .bib.

A suggestion is made only when the correct text is known from a source, never guessed:
  database   the matched OpenAlex / Crossref record, only for strong matches: a wrong or missing DOI; volume and
             issue when the year agrees. Year and page differences stay comments (online-first years and article
             pagination differ from print).
  rule       an unambiguous style rule (en dash in page ranges, DOI format, no period after a URL, ...)
  list       the reference list itself (a misspelled name or wrong year in a citation, 'et al.' misuse, '&' vs 'and')
  agent      corrections the agent checked against a record and wrote to OUT_DIR/.data/agent_suggestions.json
Everything else (missing or uncited entries, wrong page numbers, entries not found, title capitalisation) stays a comment.

Each suggestion: {id, target: reference|citation, target_id, at, find, replace, format?, bib?, reason, source}
  at/find  offset and exact text inside the item's text (reference: raw entry; citation: its segment or raw text)
  format   {"italic": true|false} for formatting-only changes (Word only)
  bib      {"key", "field", "old", "new"} for entries that come from a .bib file

Agent suggestions (.data/agent_suggestions.json), a list of
  {"target": "reference"|"citation", "id": "R12", "find": "exact text", "replace": "new text",
   "reason": "...", "source": "e.g. publisher page https://..."}
or, for .bib entries: {"target": "bib", "id": "R12", "field": "year", "new": "2019", "reason": "...", "source": "..."}

Usage: python3 lc_suggest.py OUT_DIR     (writes OUT_DIR/.data/suggestions.json)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import data_dir, read_json, write_json  # noqa: E402

STRONG = ("verified", "verified_with_issues")
DASHES = "-–—‐‑"
DOI_FORM = {  # how to append a DOI that the entry lacks
    "apa7": " https://doi.org/{}", "lncs": " https://doi.org/{}", "chicago": " https://doi.org/{}.",
    "acl": " https://doi.org/{}", "vancouver": " doi:{}", "ieee": None,  # IEEE: handled specially (", doi: X.")
}


def _load(d: Path, name, default=None):
    p = d / name
    return read_json(p) if p.exists() else default


def item_text(kind: str, obj: dict) -> str:
    if kind == "reference":
        return obj.get("raw") or ""
    if obj.get("kind") == "parenthetical" and obj.get("segment"):
        return obj["segment"]
    return obj.get("raw") or ""


class Builder:
    def __init__(self, cit, style):
        self.cit, self.style = cit, style
        self.refs = {r["id"]: r for r in cit["references"]}
        self.cites = {c["id"]: c for c in cit["citations"]}
        self.out: list[dict] = []
        self._seen = set()

    def text(self, target, tid):
        obj = (self.refs if target == "reference" else self.cites).get(tid)
        return item_text(target, obj) if obj else ""

    def add(self, target, tid, at, find, replace, reason, source, fmt=None, bib=None):
        if bib is None:
            t = self.text(target, tid)
            if at is None or at < 0 or t[at:at + len(find)] != find or (find == replace and fmt is None):
                return
        key = (target, tid, at, find, replace, json.dumps(fmt), json.dumps(bib, sort_keys=True))
        if key in self._seen:
            return
        # overlapping text edits on one item: keep the first (they would conflict)
        if bib is None and fmt is None:
            for s in self.out:
                if s["target"] == target and s["target_id"] == tid and not s.get("format") and not s.get("bib") \
                        and at < s["at"] + max(len(s["find"]), 1) and s["at"] < at + max(len(find), 1):
                    return
        self._seen.add(key)
        s = {"id": f"S{len(self.out) + 1}", "target": target, "target_id": tid, "at": at, "find": find,
             "replace": replace, "reason": reason, "source": source}
        if fmt:
            s["format"] = fmt
        if bib:
            s["bib"] = bib
        self.out.append(s)

    def add_re(self, target, tid, pattern, repl, reason, source, start=0, flags=0, count=0):
        """One suggestion per regex match in the item's text (from `start`)."""
        t = self.text(target, tid)
        n = 0
        for m in re.finditer(pattern, t[start:], flags):
            a = start + m.start()
            new = m.expand(repl) if isinstance(repl, str) else repl(m)
            self.add(target, tid, a, m.group(0), new, reason, source)
            n += 1
            if count and n >= count:
                break


# --------------------------------------------------------------------------- helpers

def _title_end(r: dict) -> int:
    raw, title = r.get("raw") or "", r.get("title") or ""
    i = raw.find(title) if title else -1
    return i + len(title) if i >= 0 else 0


def _pre_year(r: dict) -> str:
    return re.split(r"\((?:\d{4}[a-z]?|n\.\s?d\.|in press)", r.get("raw") or "", maxsplit=1)[0]


def _pages_span(r: dict):
    """(start, end) of the entry's page range in raw (after the title), or None."""
    p = r.get("pages")
    if not p:
        return None
    parts = re.split(f"[{DASHES}]+", str(p))
    pat = f"[{DASHES}]+".join(re.escape(x.strip()) for x in parts if x.strip())
    raw = r.get("raw") or ""
    st = _title_end(r)
    m = None
    for m_ in re.finditer(rf"(?<![\d.]){pat}(?!\d)", raw[st:]):
        m = m_
    return (st + m.start(), st + m.end()) if m else None


def _year_positions(r: dict, year: str) -> list[int]:
    """Occurrences of the publication year in the entry, outside the title and outside DOIs/URLs."""
    raw = r.get("raw") or ""
    title = r.get("title") or ""
    ti = raw.find(title) if title else -1
    out = []
    for m in re.finditer(rf"(?<!\d){re.escape(year)}(?!\d)", raw):
        if ti >= 0 and ti <= m.start() < ti + len(title):
            continue
        tok_s = raw.rfind(" ", 0, m.start()) + 1
        tok_e = raw.find(" ", m.end())
        tok = raw[tok_s: tok_e if tok_e >= 0 else len(raw)]
        if "/" in tok or "doi" in tok.lower() or "http" in tok:
            continue
        out.append(m.start())
    return out


def _dbname(rec: dict) -> str:
    return "OpenAlex" if (rec or {}).get("db") == "openalex" else "Crossref"


def _strong(v: dict) -> bool:
    sc = v.get("scores") or {}
    return v.get("verdict") in STRONG and v.get("match") and sc.get("title", 0) >= 0.9 and sc.get("first_author")


# --------------------------------------------------------------------------- database corrections

def _same_number(a, b) -> bool:
    """'5' and '05' are the same volume; so are '12' and ' 12'."""
    a, b = str(a).strip(), str(b).strip()
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


def _spaced_len(raw: str, i: int, doi: str, default: int) -> int:
    """Length of the text at raw[i:] that spells `doi` with spaces in between (a DOI broken at a line end,
    '10.1198/00031 3005X41337'), so that the whole broken DOI is replaced, not only its first part."""
    j, k = i, 0
    while j < len(raw) and k < len(doi):
        if raw[j].lower() == doi[k].lower():
            j += 1
            k += 1
        elif raw[j] == " " and k > 0:
            j += 1
        else:
            break
    return j - i if k == len(doi) and j - i > default else default


def database_suggestions(b: Builder, ver: dict, links: dict, cited_by: dict):
    for v in (ver or {}).get("results", []):
        r = b.refs.get(v["id"])
        if not r:
            continue
        rec = v.get("match") or {}
        src = f"{_dbname(rec)} record" + (f" (https://doi.org/{rec['doi']})" if rec.get("doi") else "")
        bibf = r.get("fields")
        # wrong DOI: the described work exists with another DOI
        if v.get("correct_doi") and r.get("doi"):
            new = v["correct_doi"]
            if bibf is not None:
                b.add("reference", r["id"], None, "", "", "The DOI points to a different work or does not exist; the "
                      "database has this work under another DOI.", src, bib={"key": r.get("key"), "field": "doi",
                                                                             "old": r["doi"], "new": new})
            else:
                i = (r.get("raw") or "").lower().find(r["doi"].lower())
                if i >= 0:
                    old = r["raw"][i:i + _spaced_len(r["raw"], i, new, len(r["doi"]))]
                    if len(new) == len(old):  # DOIs are case-insensitive: keep the entry's capitals
                        new = "".join(c.upper() if o.isupper() else c for o, c in zip(old, new))
                    b.add("reference", r["id"], i, old, new,
                          "The DOI points to a different work or does not exist; the database has this work under "
                          "another DOI.", src)
            continue
        if not _strong(v):
            continue
        sc = v.get("scores") or {}
        # Year and page differences stay comments: databases often give the online-first year and article
        # pagination, so a difference is not proof that the entry is wrong. Volume and issue are corrected only
        # when the year agrees (the same version of the work).
        same_version = not sc.get("year_diff")
        # volume / issue
        for fld, rk, recv in (("volume", "volume", rec.get("volume")), ("number", "issue", rec.get("issue"))):
            old = r.get(rk)
            if not same_version:
                break
            if not old or not recv or _same_number(old, recv) or not re.fullmatch(r"[\w\-–]+", str(recv)):
                continue
            why = f"The database gives {rk} {recv}."
            if bibf is not None:
                fv = bibf.get(fld) or (bibf.get("issue") if fld == "number" else "")
                if fv:
                    b.add("reference", r["id"], None, "", "", why, src,
                          bib={"key": r.get("key"), "field": fld if bibf.get(fld) else "issue", "old": fv, "new": str(recv)})
                continue
            raw = r.get("raw") or ""
            st = _title_end(r)
            # a volume is never the first number of a page range ("Journal, 1–21": no volume, pages 1–21)
            pat = (rf"(?<![\w.]){re.escape(str(old))}(?!\w)(?!\s*[-–—]\s*\d)" if rk == "volume"
                   else rf"(?<=\(){re.escape(str(old))}(?=\))")
            hits = [m for m in re.finditer(pat, raw[st:])]
            if rk == "issue" and not hits:
                hits = [m for m in re.finditer(rf"(?<=no\. ){re.escape(str(old))}(?!\w)", raw[st:])]
            if len(hits) == 1:
                b.add("reference", r["id"], st + hits[0].start(), hits[0].group(0), str(recv), why, src)
        # missing issue (APA: Journal, 12(3), ...)
        if same_version and b.style == "apa7" and r.get("type") == "journal" and not r.get("issue") and rec.get("issue") \
                and r.get("volume") and bibf is None and re.fullmatch(r"[\w\-–]+", str(rec["issue"])):
            raw, st = r.get("raw") or "", _title_end(r)
            hits = list(re.finditer(rf"(?<![\w.]){re.escape(str(r['volume']))}(?=,)", raw[st:]))
            if len(hits) == 1:
                a = st + hits[0].end()
                # insert '(N)' right after the volume: expressed as replacing the comma after it
                b.add("reference", r["id"], a, ",", f"({rec['issue']}),",
                      f"Issue number missing; the database gives issue {rec['issue']} (APA 7 includes it).", src)
        # missing DOI
        if v.get("suggested_doi") and not r.get("doi"):
            doi = v["suggested_doi"]
            why = "The database lists this DOI for the work (same title, first author and year); check it is the same work."
            if bibf is not None:
                b.add("reference", r["id"], None, "", "", why, src, bib={"key": r.get("key"), "field": "doi", "old": None, "new": doi})
                continue
            raw = (r.get("raw") or "").rstrip()
            if re.search(r"https?://|www\.", raw):
                continue  # already ends with a URL: the user decides whether the DOI replaces it
            if b.style == "ieee":
                if raw.endswith("."):
                    b.add("reference", r["id"], len(raw) - 1, ".", f", doi: {doi}.", why, src)
                continue
            form = DOI_FORM.get(b.style)
            if form:
                if b.style == "apa7" and not raw.endswith("."):
                    continue
                b.add("reference", r["id"], len(raw) - 1, raw[-1], raw[-1] + form.format(doi), why, src)


# --------------------------------------------------------------------------- style-rule corrections

def _fix_doi_link(b, r, rule_src):
    raw = r.get("raw") or ""
    m = re.search(r"(?:\bdoi:\s*|\bDOI:?\s*|https?://(?:dx\.)?doi\.org/)(10\.\d{4,9}/\S+)", raw)
    if m and not m.group(0).startswith("https://doi.org/"):
        prefix = m.group(0)[: m.group(0).find(m.group(1))]
        b.add("reference", r["id"], m.start(), prefix, "https://doi.org/", "DOIs are written as links: https://doi.org/…", rule_src)


def style_suggestions(b: Builder, sty: dict, fmt: str, src_fmt: str | None = None):
    sname = {"apa7": "APA 7"}.get(b.style) or __import__("lc_styles").STYLES.get(b.style, {}).get("name", b.style)
    rule_src = f"{sname} rule"
    by_ref: dict[str, set] = {}
    for f in sty.get("findings", []):
        if f.get("reference_id"):
            by_ref.setdefault(f["reference_id"], set()).add(f["rule"])
    for rid, rules in by_ref.items():
        r = b.refs.get(rid)
        if not r or r.get("fields") is not None:  # .bib entries: BibTeX formats them (see bib rules below)
            continue
        raw = r.get("raw") or ""
        st = _title_end(r)
        if "url_period" in rules and src_fmt != "pdf":  # in PDF text a URL broken at a line end looks the same
            m = re.search(r"(https?://\S+?)\.$", raw.rstrip())
            if m:
                k = max(m.start(), m.end() - 12)  # only the end of the URL, so a DOI-format fix can sit before it
                b.add("reference", rid, k, raw[k:m.end()], raw[k:m.end() - 1], "No period after a DOI or URL.", rule_src)
        if "doi_format" in rules or "lncs_doi" in rules or "chicago_doi" in rules:
            _fix_doi_link(b, r, rule_src)
        if "ieee_doi" in rules:
            m = re.search(r"https?://(?:dx\.)?doi\.org/(10\.\d{4,9}/\S+?)(?=[.,;]?$|[.,;]?\s)", raw)
            if m:
                b.add("reference", rid, m.start(), m.group(0), f"doi: {m.group(1)}", "IEEE writes DOIs as 'doi: 10.…'.", rule_src)
        if "page_dash" in rules:
            sp = _pages_span(r)
            if sp and "-" in raw[sp[0]:sp[1]]:
                old = raw[sp[0]:sp[1]]
                b.add("reference", rid, sp[0], old, re.sub(r"-+", "–", old), "Page ranges take an en dash (–).", rule_src)
        if "issue_spacing" in rules:
            b.add_re("reference", rid, r"(\d)\s+\((\d[\w\-–]*)\)", r"\1(\2)", "No space between volume and issue.", rule_src, start=st)
        if "journal_pp" in rules:
            b.add_re("reference", rid, r",\s*pp?\.\s*(?=\d)", ", ", "No 'p.'/'pp.' before journal article pages.", rule_src, start=st, count=1)
        if "initials_spacing" in rules:
            pre = _pre_year(r)
            for m in re.finditer(r"\b[A-Z]\.(?:[A-Z]\.)+", pre):
                b.add("reference", rid, m.start(), m.group(0), re.sub(r"\.(?=[A-Z])", ". ", m.group(0)),
                      "A space between initials.", rule_src)
        if "author_and" in rules:
            pre = _pre_year(r)
            m = list(re.finditer(r",?\s+and\s+(?=[A-Z])", pre))
            if len(m) == 1:
                b.add("reference", rid, m[0].start(), m[0].group(0), ", & ", "'&' before the final author.", rule_src)
        if "date_period" in rules:
            m = re.search(r"\((?:\d{4}[a-z]?|n\.\s?d\.|in press)(?:,[^)]*)?\)(?!\.)", raw)
            if m:
                b.add("reference", rid, m.start(), m.group(0), m.group(0) + ".", "A period after the date.", rule_src)
        if "nd_format" in rules:
            b.add_re("reference", rid, r"n\.\s+d\.", "n.d.", "'n.d.' without a space.", rule_src, count=1)
        if "retrieved_from" in rules and r.get("doi"):
            b.add_re("reference", rid, r"Retrieved from\s+(?=https?://)", "", "APA 7 drops 'Retrieved from' before a DOI.", rule_src, count=1)
        if "end_period" in rules and src_fmt != "pdf":
            t = raw.rstrip()
            # no period after a DOI or URL (APA 7), also when the URL lacks "http" or is broken by a space;
            # and none after text that follows the URL (e.g. a publisher's note pasted onto the entry)
            has_link = re.search(r"https?://|doi\.org/|\bdoi:|www\.|\b10\.\d{4,9}/", t, re.I)
            if t and not t.endswith(".") and not has_link:
                k = max(0, len(t) - 20)
                b.add("reference", rid, k, t[k:], t[k:] + ".", "The entry ends with a period.", rule_src)
        if fmt in ("docx", "odt"):
            italic_suggestions(b, r, rules, rule_src)
    # BibTeX
    for f in sty.get("findings", []):
        r = b.refs.get(f.get("reference_id"))
        if not r or r.get("fields") is None:
            continue
        if f["rule"] == "bib_page_dash":
            pv = r["fields"].get("pages") or ""
            new = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", "--", pv)
            if new != pv:
                b.add("reference", r["id"], None, "", "", "BibTeX page ranges use '--'.", "BibTeX convention",
                      bib={"key": r.get("key"), "field": "pages", "old": pv, "new": new})


def italic_suggestions(b, r, rules, src):
    raw, st = r.get("raw") or "", _title_end(r)
    source = r.get("source") or ""
    if ("journal_italics" in rules or "volume_italics" in rules) and source:
        i = raw.find(source, st)
        if i >= 0:
            a, e = i, i + len(source)
            if r.get("volume"):
                m = re.match(rf",\s*{re.escape(str(r['volume']))}(?!\d)", raw[e:])
                if m:
                    e += m.end()
            if "journal_italics" not in rules and r.get("volume"):  # only the volume
                m = re.search(rf"(?<![\w.]){re.escape(str(r['volume']))}(?!\w)", raw[i + len(source):])
                if not m:
                    return
                a, e = i + len(source) + m.start(), i + len(source) + m.end()
            b.add("reference", r["id"], a, raw[a:e], raw[a:e], "Journal name and volume are italic.", src, fmt={"italic": True})
    if "issue_italics" in rules and r.get("issue"):
        m = re.search(rf"\({re.escape(str(r['issue']))}\)", raw[st:])
        if m:
            b.add("reference", r["id"], st + m.start(), m.group(0), m.group(0), "The issue number is not italic.", src, fmt={"italic": False})
    if "article_title_italic" in rules and r.get("title"):
        i = raw.find(r["title"])
        if i >= 0:
            b.add("reference", r["id"], i, r["title"], r["title"], "Article titles are not italic.", src, fmt={"italic": False})
    if "book_italics" in rules and r.get("title"):
        i = raw.find(r["title"])
        if i >= 0:
            b.add("reference", r["id"], i, r["title"], r["title"], "Book titles are italic.", src, fmt={"italic": True})


# --------------------------------------------------------------------------- in-text corrections

def intext_suggestions(b: Builder, mt: dict):
    src_list = "reference list"
    for f in mt.get("findings", []):
        cids = f.get("citation_ids") or []
        if len(cids) != 1:
            continue
        cid = cids[0]
        c = b.cites.get(cid)
        if not c:
            continue
        t = b.text("citation", cid)
        r = b.refs.get((f.get("reference_ids") or [None])[0]) if f.get("reference_ids") else None
        ty = f["type"]
        if ty == "missing_reference" and f.get("suggestion"):
            sg = f["suggestion"]
            if sg.startswith("Similar keys: "):
                keys = [k.strip() for k in sg[len("Similar keys: "):].split(",")]
                if len(keys) == 1 and c.get("key") and t.count(c["key"]) == 1:
                    b.add("citation", cid, t.find(c["key"]), c["key"], keys[0],
                          f"No entry with key '{c['key']}'; the bibliography has '{keys[0]}'.", src_list)
                continue
            cands = re.findall(r"(R\d+) \(([^)]*)\)( - spelling\?)?", sg)
            if len(cands) != 1:
                continue
            rid, label, spelling = cands[0]
            rr = b.refs.get(rid)
            if not rr or not rr.get("authors"):
                continue
            fam = rr["authors"][0]["family"]
            name = (c.get("names") or [""])[0]
            if spelling and name and t.count(name) == 1:
                b.add("citation", cid, t.find(name), name, fam, f"The reference list has '{fam}' ({rr.get('year')}).", src_list)
            elif not spelling and c.get("year") and rr.get("year") and str(c["year"]) != str(rr["year"]) and t.count(str(c["year"])) == 1:
                b.add("citation", cid, t.find(str(c["year"])), str(c["year"]), str(rr["year"]),
                      f"The reference list has {fam} ({rr['year']}); there is no {fam} ({c['year']}).", src_list)
            continue
        if not r:
            continue
        fams = [a["family"] for a in r.get("authors", []) if not a.get("others")]
        narrative = c.get("kind") == "narrative"
        amp = "&" if (b.style == "apa7" and not narrative) else "and"
        if ty == "et_al_misuse" and fams:
            m = re.search(r"\s+et\s+al\.?", t)
            if m and len(fams) == 1:
                b.add("citation", cid, m.start(), m.group(0), "", f"Single-author work ({fams[0]}).", src_list)
            elif m and len(fams) == 2:
                b.add("citation", cid, m.start(), m.group(0), f" {amp} {fams[1]}", f"Two-author work: {fams[0]} {amp} {fams[1]}.", src_list)
        elif ty == "et_al_missing" and fams and c.get("authors_text") and t.count(c["authors_text"]) == 1 \
                and len(c.get("names") or []) >= 2:
            new = f"{fams[0]} et al."
            if c["authors_text"].startswith(fams[0]):
                b.add("citation", cid, t.find(c["authors_text"]), c["authors_text"], new,
                      f"Work with {len(fams)} authors: '{new}'.", src_list)
        elif ty == "ampersand_usage":
            txt = c.get("authors_text") or ""
            i = t.find(txt) if txt else -1
            if i < 0:
                continue
            if amp == "&":
                m = re.search(r"\s+and\s+", txt)
                if m:
                    b.add("citation", cid, i + m.start(), m.group(0), " & ", "'&' between names inside parentheses.", src_list)
            else:
                m = re.search(r"\s*&\s*", txt)
                if m:
                    b.add("citation", cid, i + m.start(), m.group(0), " and ", "'and' between author names here.", src_list)
        elif ty == "year_comma":
            txt, yr = c.get("authors_text") or "", str(c.get("year") or "")[:4]
            m = re.search(re.escape(txt) + r"(,?)(\s*)(?=\(?" + re.escape(yr) + ")", t) if txt and yr else None
            if m:
                a = m.start() + len(txt)
                old = t[a:m.end()]
                b.add("citation", cid, a, old, ", " if b.style == "acl" else " ",
                      "Comma between author and year." if b.style == "acl" else "No comma between author and year.", src_list)
        elif ty == "year_suffix_mismatch" and r.get("year") and c.get("year"):
            y = str(c["year"])
            if t.count(y) == 1:
                b.add("citation", cid, t.find(y), y, str(r["year"]), f"The reference list has {r['year']}.", src_list)
        elif ty == "page_label":
            m = re.search(r"\bpp?\.\s*", t)
            loc = c.get("locator") or {}
            if m and loc.get("pages"):
                rng = any(p[0] != p[1] for p in loc["pages"]) or len(loc["pages"]) > 1
                new = "pp. " if rng else "p. "
                if m.group(0) != new:
                    b.add("citation", cid, m.start(), m.group(0), new, "'p.' for one page, 'pp.' for a range.", "APA 7 rule")


# --------------------------------------------------------------------------- agent suggestions

def agent_suggestions(b: Builder, items: list):
    for s in items or []:
        tgt, rid = s.get("target"), s.get("id") or s.get("target_id")
        why, src = s.get("reason") or "", "agent: " + (s.get("source") or "checked by the agent")
        if tgt == "bib":
            r = b.refs.get(rid)
            if r and r.get("fields") is not None and s.get("field") and s.get("new") is not None:
                b.add("reference", rid, None, "", "", why, src, bib={"key": r.get("key"), "field": s["field"],
                                                                     "old": r["fields"].get(s["field"]), "new": s["new"]})
            continue
        if tgt not in ("reference", "citation"):
            continue
        t = b.text(tgt, rid)
        find = s.get("find") or ""
        if find and t.count(find) == 1:
            b.add(tgt, rid, t.find(find), find, s.get("replace", ""), why, src)


# --------------------------------------------------------------------------- entry point

def build(out_dir, fmt: str | None = None) -> dict:
    d = data_dir(out_dir)
    cit = read_json(d / "citations.json")
    mt = read_json(d / "match.json")
    ver = _load(d, "verify.json")
    sty = _load(d, "style.json", {"findings": []})
    doc = _load(d, "document.json", {})
    style = sty.get("style", "apa7")
    b = Builder(cit, style)
    fmt = fmt or doc.get("format")
    # order matters only for overlaps: agent first (checked by hand), then database, list, rules
    agent_suggestions(b, _load(d, "agent_suggestions.json", []))
    database_suggestions(b, ver, mt.get("links", {}), mt.get("cited_by", {}))
    intext_suggestions(b, mt)
    style_suggestions(b, sty, fmt, doc.get("format"))
    res = {"suggestions": b.out}
    write_json(d / "suggestions.json", res)
    return res


def by_item(sugg: dict) -> dict:
    """(target, id) -> suggestions, ordered by position."""
    out: dict = {}
    for s in sugg.get("suggestions", []):
        out.setdefault((s["target"], s["target_id"]), []).append(s)
    for v in out.values():
        v.sort(key=lambda s: (s["at"] if s.get("at") is not None else -1))
    return out


def minimal(find: str, replace: str) -> tuple[int, str, str]:
    """Shrink a replacement to the changed part, widened to whole words: (offset in find, old, new)."""
    if find == replace:
        return 0, find, replace
    p = 0
    while p < min(len(find), len(replace)) and find[p] == replace[p]:
        p += 1
    q = 0
    while q < min(len(find), len(replace)) - p and find[-1 - q] == replace[-1 - q]:
        q += 1
    a, e1, e2 = p, len(find) - q, len(replace) - q
    while a > 0 and find[a - 1].isalnum() and (a < e1 and find[a].isalnum() or a < e2 and replace[a].isalnum()):
        a -= 1
    while e1 < len(find) and find[e1].isalnum() and (e1 > a and find[e1 - 1].isalnum() or e2 > a and replace[e2 - 1].isalnum()):
        e1 += 1
        e2 += 1
    return a, find[a:e1], replace[a:e2]


def describe(s: dict) -> str:
    """One note line for the comment on the item."""
    if s.get("bib"):
        bb = s["bib"]
        ch = f"add {bb['field']} = {{{bb['new']}}}" if bb.get("old") in (None, "") else f"{bb['field']}: '{bb['old']}' → '{bb['new']}'"
        return f"Suggested correction in the .bib file: {ch}. {s['reason']} (Source: {s['source']}.)"
    if s.get("format"):
        what = "italic" if s["format"].get("italic") else "not italic"
        return f"Suggested correction: '{s['find'][:60]}' {what}. {s['reason']} (Source: {s['source']}.)"
    _, old, new = minimal(s["find"], s["replace"])
    if len(old.strip()) < 2 and len(new.strip()) < 2 and s["find"] != old:  # show some context for tiny edits
        ch = f"'{s['find'][-40:]}' → '{s['replace'][-40:]}'"
    else:
        ch = f"insert '{new}'" if not old else (f"delete '{old}'" if not new else f"'{old}' → '{new}'")
    return f"Suggested correction: {ch}. {s['reason']} (Source: {s['source']}.)"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir")
    a = ap.parse_args(argv)
    res = build(a.out_dir)
    for s in res["suggestions"]:
        print(f"{s['id']} {s['target']} {s['target_id']}: {describe(s)}")


if __name__ == "__main__":
    main()
