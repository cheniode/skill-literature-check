"""Extract in-text citations from body text and parse reference-list entries.

Supports
  * author-date (APA and similar): parenthetical "(Smith & Lee, 2020, p. 4; Wu et al., 2019a)"
    and narrative "Smith and Lee (2020)", "Wu et al.'s (2019, pp. 3-5)"
  * numeric: "[3]", "[1, 4-6]"
  * LaTeX: \\cite-family commands (handled in lc_convert, normalised here)

Usage: python3 lc_citations.py converted.json [-o citations.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import clean_doi, read_json, unify_dashes, write_json  # noqa: E402

YEAR_TOKEN = re.compile(r"^(?:(?P<y>1[5-9]\d\d|20\d\d)(?:/\d{2,4})?(?P<s>[a-z])?|(?P<nd>n\.\s?d\.)(?:-(?P<s2>[a-z]))?|(?P<ip>in press|forthcoming)(?:-(?P<s3>[a-z]))?)$", re.I)
LOCATOR = re.compile(r"^(?P<kind>pp?\.|paras?\.|¶|chap\.|ch\.|chapter|sec\.|section|table|fig\.|figure|slide|line|lines|min\.|timestamp|vol\.)\s*(?P<val>.+)$", re.I)
# "Baten & Håkansson 2015", "Flynn et al. 2004": author text and year without a comma
COMMALESS = re.compile(r"^(.*?[A-Za-zÀ-ɏ.’'])\s+((?:1[5-9]\d\d|20\d\d)[a-z]?)$")
NOT_AUTHOR_WORD = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|"
                             r"December|Spring|Summer|Fall|Autumn|Winter|Table|Figure|Fig\.|Study|Experiment|Wave|"
                             r"Version|Release|Python|Windows|Office|COVID|Census|Survey|PISA|TIMSS|SemEval|in|since|"
                             r"until|from|by|after|before|during|year|years)\b")
LOCATOR_TOKEN = re.compile(r"^(?:pp?\.|paras?\.|chap\.|¶|sec\.|Table|Figure)\s*\S", re.I)
PREFIX = re.compile(r"^(?:see also|see,? e\.g\.,?|see|e\.g\.,?|i\.e\.,?|cf\.|compare|for (?:a |an )?(?:reviews?|overviews?|discussions?|examples?|meta-analys[ie]s),? see|for example,?|for instance,?|also|but see|as cited in|reviewed in|in)\s+", re.I)
SENTENCE_STARTERS = set("""a an the in on at of for to from by with without however although though while whereas
moreover furthermore additionally similarly likewise thus therefore hence consequently notably recently
indeed accordingly according as since because following unlike like contrary despite given in this that these
those such both early earlier later first second third finally specifically overall here there when where
we our it its they their he she his her one some many most several few previous prior other another
table figure fig study studies research work findings results evidence data meanwhile nevertheless nonetheless
instead rather still yet also so then only even after before during within among between via per""".split())
PARTICLES = {"van", "von", "de", "der", "den", "du", "da", "di", "del", "della", "la", "le", "dos", "das", "ter", "ten", "y", "st.", "mc", "o'"}

NAME_WORD = r"[A-ZÀ-ɏ][\wÀ-ɏ'’\-]*"


# =========================================================================== in-text citations


YEAR_IN = re.compile(r"\b(1[5-9]\d\d|20\d\d)[a-z]?\b")


def _parse_year_tokens(tokens: list[str]):
    years = []
    for t in tokens:
        m = YEAR_TOKEN.match(t.strip())
        if not m:
            break
        if m.group("y"):
            years.append(m.group("y") + (m.group("s") or ""))
        elif m.group("nd"):
            years.append("n.d." + (("-" + m.group("s2")) if m.group("s2") else ""))
        else:
            years.append("in press" + (("-" + m.group("s3")) if m.group("s3") else ""))
    return years


def parse_locator(s: str | None) -> dict | None:
    if not s:
        return None
    s = unify_dashes(s.replace("~", " ").replace("\\,", " ").strip().rstrip(".,;")).replace("--", "-")
    m = LOCATOR.match(s)
    if not m:
        return {"raw": s, "kind": "other", "pages": []}
    kind = m.group("kind").lower()
    val = m.group("val").strip()
    pages = []
    if kind.startswith("para") or kind == "¶":
        kind = "paragraph"
    elif kind.startswith("p"):
        for part in re.split(r",\s*|\s+and\s+", val):
            r = re.match(r"^([A-Za-z]?\d+|[ivxlcdm]+)\s*(?:-\s*([A-Za-z]?\d+|[ivxlcdm]+))?", part.strip(), re.I)
            if r:
                pages.append([r.group(1), r.group(2) or r.group(1)])
        kind = "page"
    return {"raw": s, "kind": kind, "pages": pages}


def split_author_names(authors: str) -> dict:
    """'Smith, Jones, & Lee' -> names; detects 'et al.' and bracketed abbreviations."""
    a = authors.strip().strip(",").strip()
    abbr = None
    m = re.search(r"\s*\[([^\]]+)\]\s*$", a)
    if m:
        abbr = m.group(1).strip()
        a = a[: m.start()].strip()
    et_al = bool(re.search(r"\bet\s+al\.?$", a))
    a = re.sub(r",?\s*\bet\s+al\.?$", "", a).strip()
    parts = [p.strip() for p in re.split(r"\s*,\s*(?:&|and)\s+|\s*,\s*|\s+&\s+|\s+and\s+", a) if p.strip()]
    if len(parts) > 1 and any(len(p.split()) > 3 for p in parts):
        parts = [a]  # probably a group author containing "and" (e.g. "Ministry of Health and Welfare")
    return {"names": parts, "et_al": et_al, "abbr": abbr, "group": len(parts) == 1 and len(parts[0].split()) > 2}


def _valid_authors(s: str) -> bool:
    s = s.strip()
    if not s or not re.match(r"^(?:[A-ZÀ-ɏ]|(?:(?:van|von|de|der|den|du|da|di|del|della|la|le|dos|das|ter|ten)\s+)+[A-ZÀ-ɏ])", s):
        return False
    if re.search(r"[=<>±%]|\d", re.sub(r"\[[^\]]*\]", "", s)):
        return False
    words = s.split()
    if len(words) > 14:
        return False
    first = re.sub(r"[^\w]", "", words[0]).lower()
    if first in SENTENCE_STARTERS and len(words) <= 2 and first not in ("la", "le", "de"):
        return False
    return True


def _quote_before(text: str, pos: int) -> str | None:
    """Return a direct quotation that ends shortly before the citation at `pos`."""
    window = text[max(0, pos - 600):pos]
    m = None
    for m in re.finditer(r"[\"“]([^\"“”]{8,500})[\"”]", window):
        pass
    if m and len(window) - m.end() <= 120:
        between = window[m.end():]
        if re.search(r"[.?!]\s+[A-Z]", between):
            return None  # a sentence boundary lies between the quote and the citation
        return m.group(1).strip()
    return None


def _sentence_at(text: str, start: int, end: int) -> str:
    b = max(text.rfind(". ", 0, start), text.rfind("? ", 0, start), text.rfind("! ", 0, start))
    b = 0 if b < 0 else b + 2
    e_candidates = [i for i in (text.find(". ", end), text.find("? ", end), text.find("! ", end)) if i >= 0]
    e = min(e_candidates) + 1 if e_candidates else len(text)
    return text[b:e].strip()


def _narrative_authors(before: str) -> tuple[str, int] | None:
    """Parse author phrase immediately preceding '(' . Returns (authors_text, start_offset_in_before)."""
    s = before.rstrip()
    s2 = re.sub(r"(['’]s|['’])$", "", s)
    # "Ruiz and colleagues (2019)", "Smith and her co-workers (2020)": an et al. citation
    col = re.search(r"\s+(?:and|&)\s+(?:(?:his|her|their)\s+)?(?:colleagues|co-?workers|coauthors|co-authors|associates)$", s2)
    if col:
        s2 = s2[:col.start()] + " et al."
    end = len(s2)
    et = re.search(r"\s+et\s+al\.?$", s2)
    core_end = et.start() if et else end
    chunk_re = re.compile(rf"(?<![\w'’\-.])((?:(?:{NAME_WORD}|(?:{'|'.join(sorted(PARTICLES, key=len, reverse=True))}))\s+)*{NAME_WORD})$")
    pos = core_end
    start = None
    n = 0
    while True:
        m = chunk_re.search(s2[:pos])
        if not m:
            break
        chunk = m.group(1)
        words = chunk.split()
        # drop leading sentence starters / particles without a following name
        while len(words) > 1 and re.sub(r"\W", "", words[0]).lower() in SENTENCE_STARTERS:
            words = words[1:]
        if n >= 1 and len(words) == 1 and (re.fullmatch(r"[A-Z]{2,6}s?", words[0])
                                           or re.search(r"[a-z][A-Z][a-z]+[A-Z]", words[0])):  # "AutoSubClause"
            break  # "In SLA, Nagle and Rehman (2021)": an acronym, not an author
        if n >= 1 and len(words) > 1 and not any(w.lower() in PARTICLES for w in words[:-1]):
            # a multi-word chunk left of "and"/"&" in an author list: only its last word is a surname
            start = pos - len(words[-1])
            n += 1
            break
        chunk_start = pos - len(" ".join(words))
        if re.sub(r"\W", "", words[0]).lower() in SENTENCE_STARTERS and len(words) == 1:
            break
        start = chunk_start
        n += 1
        if len(words) > 1 and words[0] != chunk.split()[0]:
            break  # we trimmed a sentence starter: this chunk begins the phrase
        j = re.search(r"(,\s+(?:and|&)\s+|\s+(?:and|&)\s+|,\s+)$", s2[:chunk_start])
        if not j:
            break
        joiner = j.group(1)
        if n == 1 and joiner.strip() == ",":
            break  # "However, Smith (2020)" - bare comma before a single name is not an author list
        pos = j.start()
        if n > 6:
            break
    if start is None:
        return None
    authors = s2[start:end].strip()
    if not _valid_authors(authors):
        return None
    return authors, start


class _PM:
    """Minimal re.Match stand-in for a parenthesis nested inside another one."""

    def __init__(self, text: str, start: int, end: int):
        self._t, self._s, self._e = text, start, end

    def start(self, g=0):
        return self._s if g == 0 else self._s + 1

    def end(self, g=0):
        return self._e if g == 0 else self._e - 1

    def group(self, g=0):
        return self._t[self._s:self._e] if g == 0 else self._t[self._s + 1:self._e - 1]


def _paren_matches(text: str) -> list:
    out = []
    for pm in re.finditer(r"\(((?:[^()]|\([^()]*\))*)\)", text):
        out.append(pm)
        for nm in re.finditer(r"\(([^()]*)\)", pm.group(1)):
            if YEAR_TOKEN.match(re.split(r"[,;]", nm.group(1))[0].strip()):
                s0 = pm.start(1) + nm.start()
                out.append(_PM(text, s0, s0 + len(nm.group(0))))
    return out


def extract_author_date(body: list[dict]) -> tuple[list[dict], dict]:
    cites: list[dict] = []
    abbrevs: dict[str, str] = {}
    carry = ""
    for para in body:
        text = para["text"]
        fc, fo = text.find(")"), text.find("(")
        # citation groups cut by a column/page/table break: close or open the dangling parenthesis
        if fc != -1 and (fo == -1 or fc < fo) and YEAR_IN.search(text[:fc]) and fc < 400:
            text = (carry + " " + text) if carry else "(" + text
        carry = ""
        if text.count("(") > text.count(")"):
            lo = text.rfind("(")
            if len(text) - lo < 200:
                carry = text[lo:].rstrip()  # "(Just and" | "Carpenter, 1980)": re-joined at the next paragraph
            text = text + ")"
        for pm in _paren_matches(text):
            inner = pm.group(1)
            if re.match(r"^\s*(pp?\.|paras?\.|¶)\s*\S", inner) and cites and ";" not in inner:
                # "(p. 421)" after a quote belongs to the preceding narrative citation in this paragraph
                prev = cites[-1]
                if prev["loc"] == para["loc"] and prev["kind"] == "narrative" and prev.get("_end", 0) <= pm.start() \
                        and pm.start() - prev.get("_end", 0) < 600:
                    prev["locator"] = prev["locator"] or parse_locator(inner)
                    prev["quote"] = prev["quote"] or _quote_before(text, pm.start())
                    prev["raw_locator_paren"] = pm.group(0)
                continue
            if not re.search(r"\b(1[5-9]\d\d|20\d\d)[a-z]?\b|n\.\s?d\.|in press|forthcoming", inner, re.I):
                continue
            segments = [s.strip() for s in re.split(r";", inner) if s.strip()]
            # "Erlam, 2006, but also see West, 2012": a second citation after a comma
            segments = [x.strip() for seg in segments for x in re.split(
                r"(?<=\d{4}),\s+(?=(?:but\s+|and\s+)?(?:also\s+)?(?:see\s+)?(?:also\s+)?(?:e\.g\.,?\s+)?[A-ZÀ-ɏ][\w'’\-]+(?:\s+(?:&|and)\s+[A-ZÀ-ɏ][\w'’\-]+|\s+et\s+al\.)?,\s*(?:1[5-9]|20)\d\d)",
                seg) if x.strip()]
            leading_year = YEAR_TOKEN.match(segments[0].split(",")[0].strip()) if segments else None
            seg_cites_start = len(cites)
            for si, seg in enumerate(segments):
                tokens = [t.strip() for t in seg.split(",")]
                yi = next((i for i, t in enumerate(tokens) if YEAR_TOKEN.match(t)), None)
                commaless = False
                # "Baten & Håkansson 2015", "Kyle & Crossley 2017, 2018" (no comma before the (first) year)
                if True:
                    for ti, t in enumerate(tokens if yi is None else tokens[:yi]):
                        cm = COMMALESS.match(t)
                        if cm and not NOT_AUTHOR_WORD.search(cm.group(1)):
                            tokens = tokens[:ti] + [cm.group(1), cm.group(2)] + tokens[ti + 1:]
                            yi = ti + 1
                            commaless = True
                            break
                if yi is None:
                    continue
                if yi == 0 and si > 0 and len(cites) > seg_cites_start and cites[-1]["kind"] == "parenthetical" \
                        and all(YEAR_TOKEN.match(t) or LOCATOR_TOKEN.match(t) for t in tokens):
                    # "(Comrie, 2002; 2007)": a further year of the previous author
                    prev = cites[-1]
                    yrs = _parse_year_tokens(tokens)
                    lt = tokens[len(yrs):]
                    for y in yrs:
                        cites.append(dict(prev, year=y, locator=parse_locator(", ".join(lt)) if lt else None,
                                          segment=seg))
                    continue
                years = _parse_year_tokens(tokens[yi:])
                loc_tokens = tokens[yi + len(years):]
                locator = parse_locator(", ".join(loc_tokens)) if loc_tokens else None
                if yi == 0 and si == 0 and leading_year:
                    # narrative: authors precede the parenthesis
                    before = text[: pm.start()]
                    abm = re.search(r"\s*\[([A-Z][A-Za-z]{1,12})\]\s*$", before)
                    if abm:
                        before = before[: abm.start()]
                    na = _narrative_authors(before)
                    if not na:
                        continue
                    authors, astart = na
                    kind = "narrative"
                    raw = text[astart: pm.end()]
                    cstart = astart
                elif yi == 0 and leading_year and cites and cites[-1].get("_paren_start") == pm.start() \
                        and len(tokens) == len(years) + len(tokens[yi + len(years):]):
                    # "Murakami (2013; 2016)": further years of the same narrative citation
                    prev = cites[-1]
                    for y in years:
                        cites.append(dict(prev, year=y, locator=locator, id=None))
                    continue
                elif yi == 0:
                    continue
                else:
                    tk = tokens[:yi]
                    if len(tk) >= 2 and re.fullmatch(r"[A-Z][A-Z0-9]{1,6}s?", tk[0]):
                        tk = tk[1:]  # "(ZPD, Vygotsky, 1978)": a term abbreviation, not an author
                    pre = ", ".join(tk)
                    if ":" in pre:  # "also called “auxiliary variables”: Mustillo & Kwon"
                        pre = pre.rsplit(":", 1)[1].strip()
                    # lowercase lead-in: "cf., e.g., the contributions in VanPatten & Williams"
                    lead = re.match(r"^(?:[^A-ZÀ-ɏ]*?\s)(?=(?:van|von|de|der|den|du|da|di|del|la|le)\s+[A-ZÀ-ɏ]|[A-ZÀ-ɏ])", pre)
                    if lead and re.fullmatch(r"[a-z0-9.,;:=<>\s'’\-]+", lead.group(0)) and len(lead.group(0).split()) <= 8:
                        cut = lead.end()
                        words = lead.group(0).split()
                        if words and words[-1].lower() in PARTICLES:  # keep "de" in "de Bot"
                            cut = lead.end() - len(lead.group(0)) + lead.group(0).rstrip().rfind(words[-1])
                        pre = pre[cut:]
                    prefix = None
                    pm2 = PREFIX.match(pre)
                    while pm2:
                        prefix = (prefix or "") + pm2.group(0)
                        pre = pre[pm2.end():]
                        pm2 = PREFIX.match(pre)
                    if "," in pre and not re.search(r"&|\band\b|et al|\bund\b", pre):
                        # "(e.g., Readlang, Bown, 2018)": a list of names without '&' -> only the last is an author
                        last = pre.rsplit(",", 1)[1].strip()
                        if _valid_authors(last) and not _valid_authors(pre):
                            pre = last
                        elif _valid_authors(last) and len(pre.split(",")) >= 2 and not all(
                                re.fullmatch(r"[A-ZÀ-ɏ][\w'’\-]+", x.strip()) for x in pre.split(",")):
                            pre = last
                    if not _valid_authors(pre):
                        continue
                    authors = pre
                    kind = "parenthetical"
                    raw = "(" + inner + ")"
                    cstart = pm.start()
                info = split_author_names(authors)
                if kind == "narrative" and abm:
                    info["abbr"] = abm.group(1)
                if info["abbr"]:
                    abbrevs[info["abbr"]] = info["names"][0]
                quote = _quote_before(text, cstart)
                for y in years:
                    cites.append({
                        "kind": kind, "raw": raw, "segment": seg if kind == "parenthetical" else raw,
                        "authors_text": authors, "names": info["names"], "et_al": info["et_al"],
                        "abbr": info["abbr"], "year": y, "locator": locator, "quote": quote,
                        "loc": para["loc"], "context": _sentence_at(text, cstart, pm.end()),
                        "multi_in_paren": len(segments) > 1, "paren_inner": inner if kind == "parenthetical" else None,
                        "_end": pm.end(), "_paren_start": pm.start(), "commaless": commaless or None,
                    })
    # resolve abbreviations used later, e.g. (APA, 2020) -> American Psychological Association
    for c in cites:
        c.pop("_end", None)
        c.pop("_paren_start", None)
        if len(c["names"]) == 1 and c["names"][0] in abbrevs:
            c["abbr_of"] = abbrevs[c["names"][0]]
    return cites, abbrevs


def extract_numeric(body: list[dict], paren: bool = False, max_n: int = 999) -> list[dict]:
    cites = []
    if paren:  # '(1)', '(4,5)', '(1-3)', '(2, p. 14)'; only used when there are no bracketed citations
        pat = r"\((\d{1,3}(?:\s*[-–,]\s*\d{1,3})*)(?:,\s*(p{1,2}\.\s*[^)]+))?\)()"
    else:
        pat = (r"\[(\d{1,3}(?:\s*[-–,]\s*\d{1,3})*)(?:,\s*(p{1,2}\.\s*[^\]]+))?\]"
               r"|\[([1-9]\d{0,2}(?:\s*[-–,]\s*[1-9]\d{0,2})+)\)")
    for para in body:
        text = para["text"]
        for m in re.finditer(pat, text):
            if paren and any(int(x) > max_n or int(x) == 0 for x in re.findall(r"\d+", m.group(1))):
                continue  # '(2019)', '(0)': not citations
            nums = []
            malformed = bool(m.group(3))
            for part in re.split(r"\s*,\s*", m.group(1) or m.group(3)):
                r = re.match(r"(\d+)\s*[-–]\s*(\d+)", part)
                if r:
                    nums += list(range(int(r.group(1)), int(r.group(2)) + 1))
                elif part.strip().isdigit():
                    nums.append(int(part))
            for n in nums:
                cites.append({"kind": "numeric", "raw": m.group(0), "number": n,
                              "locator": parse_locator(m.group(2)), "quote": _quote_before(text, m.start()),
                              "loc": para["loc"], "context": _sentence_at(text, m.start(), m.end()),
                              "malformed": malformed or None})
    return cites


def extract_latex(doc: dict) -> list[dict]:
    cites = []
    for cc in doc.get("latex", {}).get("cite_commands", []):
        before = cc.get("context_before", "")
        quote = _quote_before(before, len(before))
        for k in cc["keys"]:
            cites.append({"kind": "latex", "command": cc["command"], "key": k, "raw": cc["raw"],
                          "locator": parse_locator(cc["postnote"]) if cc["postnote"] else None,
                          "prenote": cc["prenote"], "quote": quote if len(cc["keys"]) == 1 else None,
                          "loc": cc["loc"], "context": cc["context"][-500:]})
    return cites


# =========================================================================== reference entries

REF_YEAR = re.compile(r"\((?P<y>1[5-9]\d\d|20\d\d)(?P<s>[a-z])?(?:,\s*(?P<date>[^)]*))?\)|\((?P<nd>n\.\s?d\.)(?:-(?P<s2>[a-z]))?\)|\((?P<ip>in press|forthcoming)(?:-(?P<s3>[a-z]))?\)", re.I)
APA_AUTHOR = re.compile(r"(?P<sur>[^,&]+?),\s*(?P<ini>(?:[A-ZÀ-ɏ](?:[a-z]?\.|\.?-[a-z]+\.)(?:\s|-)?\s*)+)(?:,|\s*$|\s*&)")


def parse_authors_apa(s: str) -> tuple[list[dict], bool]:
    s = s.strip()
    s = re.sub(r"\s*\((?:Eds?|Trans|Comp)\.?\)\.?\s*$", "", s)
    ellipsis = bool(re.search(r"…|\.\s?\.\s?\.", s))
    found = []
    s_scan = re.sub(r"…|\.\s?\.\s?\.", ",", s)
    for m in APA_AUTHOR.finditer(s_scan + ","):
        sur = m.group("sur").strip().lstrip("&").strip()
        if sur and not re.search(r"\d", sur):
            found.append({"family": sur, "initials": m.group("ini").strip()})
    if not found and s:
        return [{"family": s.rstrip(".").strip(), "initials": "", "group": True}], False
    return found, ellipsis


ACL_YEAR = re.compile(r"[.,]\s+(?P<y>1[5-9]\d\d|20\d\d)(?P<s>[a-z])?\.\s+")


def _given_first_family(name: str) -> dict:
    name = name.strip().strip(",").strip()
    if "," in name:  # "Granger, Sylviane"
        fam, given = name.split(",", 1)
        return {"family": fam.strip(), "initials": " ".join(w[0] + "." for w in given.split() if w[:1].isalpha())}
    parts = name.split()
    if not parts:
        return {"family": "", "initials": ""}
    i = len(parts) - 1
    while i > 0 and parts[i - 1].lower() in PARTICLES:
        i -= 1
    if len(parts) > 1 and parts[-1].rstrip(".") in ("Jr", "Sr", "II", "III"):
        i = max(0, len(parts) - 2)
    return {"family": " ".join(parts[i:]), "initials": " ".join(w[0] + "." for w in parts[:i] if w[:1].isalpha())}


def parse_reference_year_after_authors(s: str, r: dict) -> dict | None:
    """ACL / Chicago author-date: 'Given Family and Given Family. 2017. Title. Venue.'
    or 'Family, G., and G. Family. 2017. Title.'"""
    m = ACL_YEAR.search(s)
    if not m or m.start() > 400:
        return None
    auth = s[: m.start()].strip()
    if not auth or SENT_END_IN_AUTH.search(auth):
        return None
    parts = [p for p in re.split(r",\s*and\s+|\s+and\s+|\s*&\s*|,\s+(?=[A-Z\u00C0-\u024F][^,]*\s)", auth) if p.strip()]
    # "Family, G." first author (Chicago): re-join "Family" + "G." pieces
    merged = []
    for p in parts:
        if merged and re.fullmatch(r"(?:[A-Z\u00C0-\u024F]\.\s?-?)+|[A-Z][a-z]+(?:\s[A-Z]\.?)*", p.strip()) and "," not in merged[-1] \
                and len(merged[-1].split()) == 1:
            merged[-1] = merged[-1] + ", " + p.strip()
        else:
            merged.append(p)
    authors = []
    split = []
    for p in merged:  # "Edward Gibson et al." -> "Edward Gibson", "et al."
        em = re.match(r"^(.+?)\s+et\s+al\.?$", p.strip())
        split += [em.group(1), "et al."] if em else [p]
    merged = split
    for p in merged:
        p = p.strip()
        if re.fullmatch(r"et\s+al\.?|\d+\s+others|others", p):
            authors.append({"family": "et al.", "initials": "", "others": True})
        elif len(p.split()) > 5 or p.lower().startswith(("the ", "a ")) or re.search(r"\s[A-Z]{2,}$", p) \
                or re.search(r"\s(?:of|for|and|on)\s", p):  # "Mistral AI", "Council of Europe"
            authors.append({"family": p, "initials": "", "group": True})
        elif re.match(r"^[^,]+,\s+\S", p):  # 'Krashen, Stephen D.' (Chicago: first author inverted)
            fam, given = [x.strip() for x in p.split(",", 1)]
            authors.append({"family": fam, "initials": " ".join(w[0] + "." for w in re.findall(r"[A-ZÀ-ɏ][\w'’\-]*", given))})
        else:
            authors.append(_given_first_family(p))
    rest = s[m.end():]
    qm = re.match(r"^[\"“](?P<t>.+?)[.,]?[\"”]\s*(?P<rest>.*)$", rest)
    tm = re.match(r"^(?P<t>.+?[.?!])(?:\s+|$)(?P<rest>.*)$", rest)
    if qm:
        title, after = qm.group("t").strip(), qm.group("rest")
    else:
        title, after = (tm.group("t").rstrip(".").strip(), tm.group("rest")) if tm else (rest, "")
    inverted = bool(re.match(r"^(?:(?:van|von|de|der|den|da|du|del|la|le)\s)*[^\s,]+,\s+[A-Z]", auth))
    r.update(authors=authors, authors_truncated=False, year=m.group("y") + (m.group("s") or ""),
             year_num=int(m.group("y")), title=title, after_title=after,
             style="chicago" if inverted else "acl")
    if r["style"] == "chicago":
        cj = re.match(r"^(?P<src>[^0-9\"“]+?),?\s+(?P<vol>\d+)(?:,\s*no\.\s*(?P<iss2>[\w–-]+))?\s*(?:\((?P<iss>[^)]+)\))?"
                      r"(?::\s*(?P<pages>[A-Za-z]?\d+(?:\s*[-–]\s*[A-Za-z]?\d+)?))?", after)
        if re.match(r"^In\s", after):
            bm = re.match(r"^In\s+(?P<src>.+?)(?:,\s+(?:edited|ed\.|eds\.|translated)\b|,\s+\d|\.\s)", after)
            pm = re.search(r",\s*(\d+\s*[-–]\s*\d+)\.", after)
            r.update(type="chapter", source=bm.group("src") if bm else None, pages=unify_dashes(pm.group(1)) if pm else None)
        elif cj and (cj.group("pages") or cj.group("iss") or cj.group("iss2")):
            r.update(type="journal", source=cj.group("src").strip(), volume=cj.group("vol"),
                     issue=cj.group("iss") or cj.group("iss2"), pages=unify_dashes(cj.group("pages")) if cj.group("pages") else None)
        elif re.match(r"^[A-Z][^:.]{1,40}:\s*[^.]+\.", after):
            r.update(type="book", source=after.split("http")[0].strip().rstrip("."))
        else:
            r.update(type="other", source=after.split("http")[0].strip().rstrip(".") or None)
        r["parse_ok"] = bool(title) and bool(authors)
        return r
    jm = re.match(r"^(?P<src>[^.]+?),\s*(?P<vol>\d+)(?:\((?P<iss>[^)]+)\))?[:,]\s*(?P<pages>\d+\s*[-–]\s*\d+)", after)
    if re.match(r"^In\s", after):
        r["type"] = "chapter"
        bm = re.search(r"In (?:.{3,200}?,\s+editors?,\s+)?(?:Proceedings of )?(.+?)(?:,\s*pages|,\s*volume|\.\s|\.$|$)", after)
        r["source"] = bm.group(1) if bm else None
        pm = re.search(r"pages\s+(\d+\s*[-–]\s*\d+)", after)
        r["pages"] = unify_dashes(pm.group(1)) if pm else None
    elif jm:
        r.update(type="journal", source=jm.group("src").strip(), volume=jm.group("vol"), issue=jm.group("iss"),
                 pages=unify_dashes(jm.group("pages")))
    else:
        r["type"] = "other"
        r["source"] = after.split("http")[0].strip().rstrip(".") or None
    r["parse_ok"] = bool(title) and bool(authors)
    return r


SENT_END_IN_AUTH = re.compile(r"(?<=[a-z]{3})\.\s+[A-Z][a-z]+\s+[a-z]")


def _guess_authors_initials_first(s: str) -> list[dict]:
    """'S. D. Krashen, E. Dale, J. S. Chall, Title...' -> families from the leading initials+name run."""
    out = []
    pat = re.compile(r"\s*(?:and\s+|&\s+)?((?:[A-Z]\.\s?-?)+)\s*((?:(?:van|von|de|der|den|da|dos|du|del|la|le|ten|ter)\s)*[A-Z\u00C0-\u024F][\w\u00C0-\u024F'’\-]+(?:\s(?:van|von|de|der)\s\w+)?)\s*,?")
    pos = 0
    while True:
        m = pat.match(s, pos)
        if not m:
            break
        out.append({"family": m.group(2), "initials": m.group(1).strip()})
        pos = m.end()
    return out


_FAM = r"(?:(?:van|von|de|der|den|da|dos|du|del|la|le|ten|ter)\s)*[A-ZÀ-ɏ][\w'’\-\u0300-\u036f]+(?:\s(?:van|von|de|der|den|da|dos|du|del|la|le)\s[\w'’\-]+|\s[A-ZÀ-ɏ][a-zà-ɏ'’\-]+)?"
_INI = r"(?:[A-Z]\.(?:\s?-?[A-Z]\.)*)"
VENUE_AFTER = re.compile(
    r"^(?:[Ii]n:?\s|[^,]{2,160}?\s\d+\s?(?:\(\d+\)\s?)?\((?:1[5-9]|20)\d\d\)|[^,]{2,160}?\s\d+\s?\(\d+\)|"
    r"[^,]{2,160}?,\s(?:\d+|vol\.)|.{0,120}?\b(?:Press|Publishing|Publishers|Verlag|Books|Wiley|Routledge|Springer|Sage|Elsevier|"
    r"Academic|University|Information)\b)")


def _split_title_comma(rest: str) -> tuple[str, str]:
    """Elsevier/CEUR numeric: 'Title, Journal 59 (2015) 64–71' -> (title, venue part)."""
    for m in re.finditer(r",\s+", rest):
        if VENUE_AFTER.match(rest[m.end():]):
            return rest[: m.start()].strip(), rest[m.end():].strip()
    i = rest.find(", ")
    return (rest[:i], rest[i + 2:]) if i > 0 else (rest, "")


def _title_venue(rest: str) -> tuple[str, str]:
    """Split 'Title. Venue 12, 3-4 (2020)' at the end of the title. A title ending in '?' or '!' may go on with a
    second part ('Learning by explaining? Text complexity matters. Learn. Instr. 68, ...')."""
    t = re.match(r"^(?P<t>.+?[.?!])\s+(?P<v>.*)$", rest)
    if not t:
        return rest, ""
    title, venue = t.group("t"), t.group("v")
    if title.endswith(("?", "!")):
        n = re.match(r"^(?P<t2>[A-Z][^.?!\d]{3,120}?[.?!])\s+(?P<v>.*\d.*)$", venue)
        if n and len(n.group("t2").split()) >= 2 and not re.search(r"\b(?:[A-Z][a-z]{0,5}\.\s){1,}", n.group("t2") + " "):
            title, venue = title + " " + n.group("t2"), n.group("v")
    return title, venue


_INI_U = r"(?:[A-ZÀ-ɏ]\.(?:\s?-?[A-ZÀ-ɏ]\.)*)"
IEEE_AUTH = rf"(?P<a>(?:(?:and\s+|&\s+)?{_INI_U}\s?{_FAM}(?:,\s+and\s+|,\s+|\s+and\s+|\s*&\s*)?)+(?:\s*et\s+al\.)?)"
_YEAR = r"(?:1[5-9]|20)\d\d"


def parse_ieee_entry(s: str) -> dict | None:
    """IEEE: 'J. A. Smith and M. Jones, "Title," Journal, vol. 12, no. 3, pp. 45-67, Mar. 2019, doi: ...'
    / 'A. Vaswani et al., "Title," in Proc. X, City, 2017, pp. 1-9.' / book: 'R. Ellis, Title. City, ST: Publisher, 2003.'"""
    m = re.match(rf"^{IEEE_AUTH},?\s*[\"“](?P<t>.+?)[,.]?[\"”]\s*,?\s*(?P<rest>.*)$", s)
    book = None
    if not m:
        book = re.match(rf"^{IEEE_AUTH},\s+(?P<t>[^.]{{3,300}}?[?!]?)\.\s+(?P<rest>(?:[A-Z][^:,]{{1,40}}(?:,\s*[A-Z][\w. ]{{1,12}})?:\s*.+?,\s*{_YEAR}).*)$", s)
        if not book:
            return None
        m = book
    authors = _guess_authors_initials_first(m.group("a"))
    if re.search(r"et\s+al\.", m.group("a")):
        authors.append({"family": "et al.", "initials": "", "others": True})
    if not authors:
        return None
    rest = m.group("rest")
    out = {"authors": authors, "title": re.sub(r"\s+", " ", m.group("t")).strip(), "style": "ieee", "after_title": rest}
    if book:
        pm = re.match(r"^(?P<place>[^:]+):\s*(?P<pub>.+?),\s*" + _YEAR, rest)
        out.update(type="book", source=pm.group("pub").strip() if pm else None)
        return out
    vol = re.search(r"\bvol\.\s*(\w+)", rest) or re.search(r",\s*(\d+),\s*no\.", rest)
    no = re.search(r"\bno\.\s*([\w/–-]+)", rest)
    pp = re.search(r"\bpp?\.\s*([A-Za-z]?\d+(?:\s*[-–]\s*[A-Za-z]?\d+)?)", rest)
    art = re.search(r"\bArt\.\s*no\.\s*(\w+)", rest)
    if re.match(r"^(?:in|presented at)\s", rest):
        out["type"] = "chapter"
        sm = re.match(r"^(?:in|presented at)\s+(?P<src>.+?)(?:,\s+(?:[A-Z][a-z]+\.?\s)?\d|,\s+pp?\.|,\s+vol\.|$)", rest)
        out["source"] = sm.group("src").strip() if sm else None
    else:
        sm = re.match(r"^(?P<src>.+?)(?:,\s+vol\.|,\s+\d+,\s+no\.|,\s+no\.|,\s+pp?\.|,\s+(?:[A-Z][a-z]{2}\.?\s+)?" + _YEAR + r"|$)", rest)
        out["source"] = sm.group("src").strip() if sm else None
        out["type"] = "journal" if vol else "other"
    out.update(volume=vol.group(1) if vol else None, issue=no.group(1) if no and not art else None,
               pages=unify_dashes(pp.group(1)).replace(" ", "") if pp else (art.group(1) if art else None))
    return out


def parse_numeric_entry(s: str) -> dict | None:
    """Author/title/source for numeric styles. s has no leading number. Returns None if no style fits."""
    s = s.strip()
    out = {}
    ieee = parse_ieee_entry(s)
    if ieee:
        return ieee
    # Springer LNCS: "Xu, W., Ouyang, F.: Title. Venue 9(59) (2022)" / "OECD: Title. ..."
    m = re.match(rf"^(?P<a>(?:{_FAM},\s{_INI}(?:,\s|\s?&\s?|\s+and\s+)?)+(?:et al\.)?):\s+(?P<rest>.+)$", s)
    if m:
        authors = [{"family": f, "initials": i} for f, i in re.findall(rf"({_FAM}),\s({_INI})", m.group("a"))] \
            or [{"family": m.group("a").strip(), "initials": "", "group": True}]
        tt, vv_ = _title_venue(m.group("rest"))
        out.update(authors=authors, title=tt.rstrip("."), venue=vv_)
        out["style"] = "lncs"
    # Nature/APA-like without date: "Hattie, J. & Timperley, H. The power of feedback. Rev. Educ. Res. 77(1), 81–112 (2007)."
    if not out:
        m = re.match(rf"^(?P<a>(?:{_FAM},\s{_INI}(?:,\s|,?\s&\s|\s)?)+(?:et al\.\s)?)(?P<rest>[A-Z0-9\"“‘'].+)$", s)
        if m and re.search(_INI + r"\s*$", re.sub(r"\s*et al\.\s*$", "", m.group("a").strip()).rstrip(",&").strip()):
            authors = [{"family": f, "initials": i} for f, i in re.findall(rf"({_FAM}),\s({_INI})", m.group("a"))]
            tt, vv_ = _title_venue(m.group("rest"))
            out.update(authors=authors, title=tt.rstrip("."), venue=vv_)
            out["style"] = "nature"
    # Vancouver (PLOS, PubMed): "Larsen-Freeman D. Title. Journal. 2018; 51(1):55–72." / "Conway ARA, ..., et al. (2005) Title."
    if not out:
        m = re.match(rf"^(?P<a>(?:{_FAM}\s[A-Z]{{1,4}}(?:,\s|\.\s|\s\(|,\set al\.[\s(]|\sand\s|\s&\s)+)+)(?P<rest>.+)$", s)
        if m:
            authors = [{"family": f, "initials": ". ".join(i) + "."} for f, i in re.findall(rf"({_FAM})\s([A-Z]{{1,4}})(?=[,.\s(])", m.group("a"))]
            rest = re.sub(r"^\(?(?:1[5-9]|20)\d\d[a-z]?\)?\.?\s*", "", m.group("rest").lstrip("( "))
            rest = re.sub(r"^et al\.\s*", "", rest)
            t = re.match(r"^(?P<t>.+?[.?!])\s+(?P<v>.*)$", rest)
            out.update(authors=authors, title=(t.group("t") if t else rest).rstrip("."), venue=t.group("v") if t else "")
            out["style"] = "vancouver"
    # Elsevier/CEUR/IEEE initials first: "Y. Ma, K. Cain, A. Ushakova, Title, Journal 214 (2024) 105025"
    if not out:
        m = re.match(rf"^(?P<a>(?:(?:and\s+|&\s+)?{_INI}\s?{_FAM}(?:,\s+|\s+and\s+|\s*&\s*))+)(?P<rest>.+)$", s)
        if m:
            authors = _guess_authors_initials_first(m.group("a"))
            title, venue = _split_title_comma(m.group("rest"))
            out.update(authors=authors, title=title.strip().rstrip("."), venue=venue)
            out["style"] = "initials-first"
    # group author, LNCS: "OECD: PISA 2022 Results. ..."
    if not out:
        m = re.match(r"^(?P<a>[A-Z][\w&\- ]{1,60}?):\s+(?P<rest>.+)$", s)
        if m:
            t = re.match(r"^(?P<t>.+?[.?!])\s+(?P<v>.*)$", m.group("rest"))
            out.update(authors=[{"family": m.group("a").strip(), "initials": "", "group": True}],
                       title=(t.group("t") if t else m.group("rest")).rstrip("."), venue=t.group("v") if t else "", style="lncs")
    if not out or not out.get("title") or not out.get("authors"):
        return None
    v = out.pop("venue", "") or ""
    vv = re.match(r"^(?P<src>[^.;]{2,160}?)\.?\s*(?:1[5-9]|20)\d\d[^;:]{0,12};\s*(?P<vol>\d+)(?:\((?P<iss>[^)]+)\))?:\s*"
                  r"(?P<pages>[A-Za-z]?\d+(?:\s*[-–]\s*[A-Za-z]?\d+)?)", v)
    if out.get("style") == "vancouver" and vv:
        out.update(source=vv.group("src").strip(), volume=vv.group("vol"), issue=vv.group("iss"),
                   pages=unify_dashes(vv.group("pages")).replace(" ", ""), type="journal")
        return out
    out["title"] = re.sub(r"\s+", " ", out["title"]).strip().strip("\"“”")
    ppm = re.search(r",?\s*pp?\.\s*([A-Za-z]?\d+(?:\s*[-–]\s*[A-Za-z]?\d+)?)", v)
    if ppm:
        v = v[:ppm.start()] + v[ppm.end():]
    vm = re.match(r"^(?:[Ii]n:?\s+)?(?P<src>[^0-9(]{2,160})[.,]?\s*(?P<vol>\d+)?\s*(?:\((?P<iss>[^)]{1,8})\))?"
                  r"(?:[\s,:]+\((?:1[5-9]|20)\d\d\))?[\s,:]*(?P<pages>[A-Za-z]?\d+\s*-\s*[A-Za-z]?\d+|\d{4,})?", unify_dashes(v))
    if vm and vm.group("src"):
        out["source"] = re.sub(r"\s*\.$", "", vm.group("src").strip().rstrip(".;,"))
        out["volume"], out["issue"], out["pages"] = vm.group("vol"), vm.group("iss"), vm.group("pages")
        if out["issue"] and re.fullmatch(_YEAR + r"[a-z]?", out["issue"]):
            out["issue"] = None  # '(2003)' is the year, not an issue
        if ppm and not out["pages"]:
            out["pages"] = unify_dashes(ppm.group(1)).replace(" ", "")
        if re.match(r"^[Ii]n:?\s", v) or re.search(r"\b(Proceedings|Conference|Workshop|editors?|eds?\.)\b", v):
            out["type"] = "chapter"
        elif vm.group("vol"):
            out["type"] = "journal"
        elif re.search(r"\b(Press|Publishing|Publishers|Verlag|Books|Wiley|Routledge|Springer|Sage|Academic)\b", v):
            out["type"] = "book"
        else:
            out["type"] = "other"
    return out


_TITLE_ABBR = re.compile(r"(?:\b(?:vs|e\.g|i\.e|cf|etc|St|Dr|No|Vol|al|approx|ca)|\b[A-Z])\.$")


def _apa_title_split(rest: str) -> tuple[str, str] | None:
    """Split 'Title. Source...' at the end of the title. Skips abbreviations ('face-to-face vs. a computer'),
    and keeps a subtitle after '?' or '!' ('Are they useful? A systematic review. Journal, 38(1), ...')."""
    pos = 0
    while True:
        m = re.compile(r"[.?!](?=\s+|$)").search(rest, pos)
        if not m:
            return None
        end = m.end()
        head = rest[:end]
        tail = rest[end:].strip()
        if head.endswith(".") and _TITLE_ABBR.search(head) and tail[:1].islower():
            pos = end  # "vs. a computer-guided ...": not the end of the title
            continue
        if head.endswith(("?", "!")) and tail:
            n = re.match(r"^(?P<sub>[A-Z][^.?!]{3,200}?[.?!])\s+(?P<src>.+)$", tail)
            if n and not re.search(r"\d", n.group("sub")) and not n.group("sub").startswith("In ") \
                    and re.search(r"\d", n.group("src")) and not n.group("src").startswith("http"):
                return head + " " + n.group("sub"), n.group("src")
        return head, tail


def parse_reference(raw: str) -> dict:
    r = {"raw": raw}
    s = unify_dashes(raw.strip())
    num = re.match(r"^\s*(?:\[(\d+)\]|(\d{1,3})\.)\s+", s)
    if num:
        r["number"] = int(num.group(1) or num.group(2))
        s = s[num.end():]
    r["doi"] = clean_doi(s)
    um = re.search(r"https?://\S+", s)
    r["url"] = um.group(0).rstrip(".") if um else None
    ym = REF_YEAR.search(s)
    if ym and r.get("number") is not None:
        tail = re.sub(r"https?://\S+|doi:\s*\S+", "", s[ym.end():], flags=re.I).strip(" .")
        if len(tail) < 3 and parse_numeric_entry(s):
            ym = None  # 'Ellis, R.: Title. Publisher (2003)': the year closes the entry (LNCS), not APA
    if ym and (ym.start() > 400 or re.search(r"\d", s[: ym.start()])):
        ym = None  # "(2015)" after a volume number (Elsevier numeric style) is not an APA author-date
    if not ym:
        acl = None if (r.get("number") is not None and parse_numeric_entry(s)) else parse_reference_year_after_authors(s, r)
        if acl:
            return acl
        r.update(authors=[], title=None, source=None, type="unknown", parse_ok=False, style="unknown")
        years = re.findall(r"\b(1[5-9]\d\d|20\d\d)[a-z]?\b", re.sub(r"https?://\S+|10\.\d{4,9}/\S+", " ", s))
        r["year"] = years[-1] if years else None
        r["year_num"] = int(years[-1][:4]) if years else None
        # numeric styles (LNCS, Nature, Vancouver, Elsevier, IEEE)
        ne = parse_numeric_entry(s)
        if ne:
            r.update(ne)
            r["parse_ok"] = True
            py = re.findall(r"\((1[5-9]\d\d|20\d\d)[a-z]?\)", re.sub(r"https?://\S+|10\.\d{4,9}/\S+", " ", s))
            if py:  # "(2023)" in Elsevier/Nature/LNCS numeric styles is the year; page numbers can look like years
                r["year"], r["year_num"] = py[-1], int(py[-1])
        else:
            r["authors"] = _guess_authors_initials_first(s)
        return r
    if ym.group("y"):
        r["year"] = ym.group("y") + (ym.group("s") or "")
        r["year_num"] = int(ym.group("y"))
        r["date_extra"] = ym.group("date")
    elif ym.group("nd"):
        r["year"] = "n.d." + (("-" + ym.group("s2")) if ym.group("s2") else "")
    else:
        r["year"] = "in press" + (("-" + ym.group("s3")) if ym.group("s3") else "")
    authors, ell = parse_authors_apa(s[: ym.start()])
    if not authors or (len(authors) == 1 and authors[0].get("group") and "," in authors[0]["family"]):
        fm = re.match(r"^\s*((?:(?:van|von|de|der|den|da|du|del|la|le)\s)*[A-ZÀ-ɏ][\w'’\-]+),\s+([A-ZÀ-ɏ][a-zà-ɏ]+)", s[: ym.start()])
        if fm:  # given names written in full: wrong for APA (lc_style reports it), but the work is still identifiable
            authors = [{"family": fm.group(1), "initials": fm.group(2)[0] + "."}]
        elif authors and authors[0].get("group"):
            pass
    r["authors"] = authors
    r["authors_truncated"] = ell
    rest = s[ym.end():].lstrip(". ").strip()
    # title: up to first sentence end not inside brackets
    tm = _apa_title_split(rest)
    if tm:
        title, after = tm
        # titles with a bracketed description: "Title [Doctoral dissertation, X]."
        r["title"] = re.sub(r"\s*\[[^\]]*\]\s*[.]?$", "", title).rstrip(".").strip()
    else:
        r["title"], after = rest, ""
    r["after_title"] = after
    jm = re.match(r"^(?P<src>[^.]+?),\s*(?P<vol>\d+)(?:\s*\((?P<iss>[^)]+)\))?(?:,\s*(?P<pages>(?:[A-Za-z]?\d+(?:\s*-\s*[A-Za-z]?\d+)?|Article\s+\w+)))?", after)
    if re.match(r"^In\s", after):
        r["type"] = "chapter"
        pm = re.search(r"\(pp?\.\s*([\w]+(?:\s*-\s*\w+)?)\)", after)
        r["pages"] = pm.group(1) if pm else None
        bm = re.search(r"\),\s*(.+?)\s*(?:\(pp?\.|\.)", after)
        r["source"] = bm.group(1) if bm else None
    elif jm:
        r["type"] = "journal"
        r["source"] = jm.group("src").strip()
        r["volume"] = jm.group("vol")
        r["issue"] = jm.group("iss")
        r["pages"] = jm.group("pages")
        rng = re.match(r"\s*[-–—]\s*(\d+)", after[jm.end("vol"):]) if not jm.group("iss") else None
        if rng:  # "Journal, 1–21." (online first): pages without a volume, not volume 1
            r["volume"], r["pages"] = None, f"{jm.group('vol')}-{rng.group(1)}"
    elif r["doi"] is None and re.search(r"(Press|Publishing|Publishers|Verlag|Books|Wiley|Routledge|Springer|Sage|Elsevier|Academic)\b", after):
        r["type"] = "book"
        r["source"] = after.split("https")[0].strip().rstrip(".")
    elif r["url"] and not r["doi"]:
        r["type"] = "web"
        r["source"] = after.split("http")[0].strip().rstrip(".")
    else:
        r["type"] = "other"
        r["source"] = after.split("http")[0].strip().rstrip(".") or None
    r["parse_ok"] = bool(r.get("title")) and bool(authors)
    return r


def _bib_authors(s: str) -> list[dict]:
    out = []
    for a in re.split(r"\s+and\s+", s or ""):
        a = a.strip().strip("{}")
        if not a:
            continue
        if a.lower() == "others":
            out.append({"family": "et al.", "initials": "", "others": True})
            continue
        if "," in a:
            fam, given = a.split(",", 1)
        else:
            parts = a.split()
            # keep particles with the family name
            i = len(parts) - 1
            while i > 0 and parts[i - 1].lower() in PARTICLES:
                i -= 1
            fam, given = " ".join(parts[i:]), " ".join(parts[:i])
        fam = re.sub(r"[{}\\]", "", fam).strip()
        ini = " ".join(w[0] + "." for w in re.split(r"[\s\-]+", re.sub(r"[{}\\.]", " ", given).strip()) if w)
        out.append({"family": fam, "initials": ini, "group": not given.strip()})
    return out


def bib_to_reference(key: str, entry: dict) -> dict:
    f = entry["fields"]
    if entry["type"] == "bibitem":
        r = parse_reference(f.get("raw", ""))
        r["key"] = key
        return r
    from lc_convert import tex_to_plain

    y = re.search(r"\d{4}", f.get("year", "") or f.get("date", ""))
    jt = f.get("journal") or f.get("journaltitle") or f.get("booktitle") or f.get("publisher")
    return {
        "key": key, "raw": f"@{entry['type']}{{{key}}}", "bibtype": entry["type"],
        "authors": _bib_authors(tex_to_plain(f.get("author") or f.get("editor") or "")),
        "year": (y.group(0) if y else None), "year_num": int(y.group(0)) if y else None,
        "title": tex_to_plain(f.get("title", "")).strip() or None,
        "source": tex_to_plain(jt).strip() if jt else None,
        "volume": f.get("volume"), "issue": f.get("number") or f.get("issue"), "pages": unify_dashes(f.get("pages", "")).replace("--", "-") or None,
        "doi": clean_doi(f.get("doi")), "url": f.get("url"),
        "type": {"article": "journal", "incollection": "chapter", "inbook": "chapter", "book": "book",
                 "online": "web", "misc": "other"}.get(entry["type"], "other"),
        "fields": f, "parse_ok": True,
    }


# =========================================================================== driver


def detect_mode(doc: dict, refs: list[dict]) -> str:
    if doc["format"] == "tex" and doc.get("latex", {}).get("cite_commands"):
        return "latex"
    numbered = sum(1 for r in refs if r.get("number") is not None)
    if refs and numbered >= 0.6 * len(refs):
        return "numeric"
    return "author-date"


def extract_all(doc: dict) -> dict:
    if doc["format"] == "tex" and doc.get("bib") and doc.get("latex", {}).get("cite_commands"):
        refs = [bib_to_reference(k, v) for k, v in doc["bib"].items()]
    else:
        refs = []
        for r in doc["references"]:
            p = parse_reference(r["raw"])
            p.update(loc=r.get("loc"), italic=r.get("italic", []), hanging_indent=r.get("hanging_indent"))
            if r.get("key"):
                p["key"] = r["key"]
            refs.append(p)
    for i, r in enumerate(refs):
        r["id"] = f"R{i + 1}"
    mode = detect_mode(doc, refs)
    abbrevs = {}
    if mode == "latex":
        cites = extract_latex(doc)
    elif mode == "numeric":
        cites = extract_numeric(doc["body"])
        if not cites:  # no '[n]' citations: Vancouver-style '(1)', '(2,3)', '(4-6)'
            cites = extract_numeric(doc["body"], paren=True, max_n=len(refs))
    else:
        cites, abbrevs = extract_author_date(doc["body"])
    for i, c in enumerate(cites):
        c["id"] = f"C{i + 1}"
    return {"mode": mode, "citations": cites, "references": refs, "abbreviations": abbrevs}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("converted_json")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    res = extract_all(read_json(a.converted_json))
    if a.out:
        write_json(a.out, res)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
