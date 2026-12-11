"""Developer tool: build the shareable real-paper test fixtures in tests/papers/.

Not needed to run the tests. It reads the CC BY papers listed in papers.json from a local folder,
copies each original PDF, derives a manuscript (DOCX, LaTeX or Markdown) from its text, plants about ten
known problems, and writes case.json with the expected results. Run again only to rebuild the fixtures:

    python3 build_fixtures.py /path/to/papers [--only ID ...]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "scripts"))
sys.path.insert(0, str(HERE.parent))

from fixturegen import make_docx  # noqa: E402
from lc_citations import extract_all, parse_reference  # noqa: E402
from lc_convert import convert  # noqa: E402
from lc_match import match  # noqa: E402
from lc_pages import check_pages, work_range  # noqa: E402
from lc_style import check_all  # noqa: E402

FAKE_SURNAMES = ["Lindqvist", "Okonkwo", "Brennan", "Castellano", "Nakamura", "Haldane", "Varga", "Osei", "Ferreira",
                 "Kowalczyk", "Hartmann", "Sørlie", "Delacroix", "Abernathy", "Mbeki", "Tanaka", "Quintero", "Rasku"]
FAKE_GIVEN = ["Maren", "Tobenna", "Elif", "Jonas", "Priya", "Lucien", "Ingrid", "Kwame", "Sofia", "Haruto"]
CHIMERA_SURNAMES = ["Hoffmann", "Lindgren", "Brennan", "Castellano", "Nakamura", "Okafor", "Varga", "Delgado",
                    "Whitfield", "Kowalski", "Marchetti", "Andersson"]
TITLE_A = ["Adaptive", "Longitudinal", "Multimodal", "Fine-grained", "Teacher-mediated", "Gamified", "Corpus-informed"]
TITLE_B = ["scaffolding of", "profiling of", "feedback on", "dashboards for", "modelling of", "benchmarks for"]
TITLE_C = ["second language reading", "learner engagement in online courses", "syntactic development in EFL writing",
           "vocabulary uptake in adolescent learners", "spoken fluency in classroom dialogue"]
TITLE_D = ["A latent profile study", "Evidence from a classroom intervention", "A multi-site replication",
           "Insights from trace data", "A design-based study"]
FAKE_VENUES = ["Journal of Applied Language Analytics", "International Journal of Adaptive Language Learning",
               "Language Learning Technologies Review", "Journal of Educational Trace Data"]
QUOTES = ["engagement is best understood as a dynamic, context-sensitive state",
          "complexity measures are only meaningful relative to the task",
          "learners rarely notice feedback that is not tied to their own goals"]
WORD_SWAPS = {"learning": "teaching", "second": "foreign", "language": "linguistic", "students": "learners",
              "analysis": "assessment", "effects": "impacts", "development": "progress", "study": "survey",
              "complexity": "difficulty", "reading": "writing", "online": "digital", "model": "framework",
              "effect": "impact", "measures": "indices", "learners": "students", "data": "records"}


# --------------------------------------------------------------------------- helpers
def ascii_key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"[^a-z]", "", s.encode("ascii", "ignore").decode().lower()) or "x"


def para_doc(doc: dict, paras: list[str]) -> dict:
    d = dict(doc)
    d["body"] = [{"text": t, "loc": f"para {i}"} for i, t in enumerate(paras)]
    return d


def analyse(doc: dict, paras: list[str], refs: list[str]) -> tuple[dict, dict]:
    d = para_doc(doc, paras)
    d["references"] = [{"raw": r, "loc": "ref", "italic": [], "hanging_indent": None} for r in refs]
    cit = extract_all(d)
    return cit, match(cit, doc=d)


def pidx(c: dict) -> int:
    return int(c["loc"].split()[1])


def cites_of(cit, m, rid):
    cm = {c["id"]: c for c in cit["citations"]}
    return [cm[i] for i in m["cited_by"].get(rid, [])]


def seg_replace(c: dict, old: str, new: str) -> str:
    """The citation's raw text with `old` replaced inside this citation's own segment (not a neighbour's)."""
    seg = c.get("segment") if c["kind"] == "parenthetical" else None
    if seg and seg in c["raw"] and old in seg:
        return c["raw"].replace(seg, seg.replace(old, new, 1), 1)
    return c["raw"].replace(old, new, 1)


def swap_doi_digits(doi: str, rng: random.Random) -> str | None:
    pre, _, suf = doi.partition("/")
    idx = [i for i in range(len(suf) - 1) if suf[i].isdigit() and suf[i + 1].isdigit() and suf[i] != suf[i + 1]]
    if not idx:
        return None
    i = idx[-1] if rng.random() < 0.6 else rng.choice(idx)
    s = list(suf)
    s[i], s[i + 1] = s[i + 1], s[i]
    return pre + "/" + "".join(s)


def fake_entry(style: str, rng: random.Random, number: int | None = None, fake_doi: bool = False) -> tuple[str, dict]:
    a1, a2 = rng.sample(FAKE_SURNAMES, 2)
    g1, g2 = rng.sample(FAKE_GIVEN, 2)
    year = rng.randint(2016, 2022)
    title = f"{rng.choice(TITLE_A)} {rng.choice(TITLE_B)} {rng.choice(TITLE_C)}: {rng.choice(TITLE_D)}"
    venue = rng.choice(FAKE_VENUES)
    vol, iss, p1 = rng.randint(5, 30), rng.randint(1, 4), rng.randint(20, 300)
    p2 = p1 + rng.randint(12, 25)
    doi = f"10.{rng.randint(1000, 9999)}/{ascii_key(venue)[:4]}.{year}.{rng.randint(100000, 999999)}" if fake_doi else None
    d = f" https://doi.org/{doi}" if doi else ""
    i1, i2 = g1[0] + ".", g2[0] + "."
    if style == "apa":
        raw = f"{a1}, {i1}, & {a2}, {i2} ({year}). {title}. {venue}, {vol}({iss}), {p1}–{p2}.{d}"
    elif style == "acl":
        raw = f"{g1} {a1} and {g2} {a2}. {year}. {title}. {venue}, {vol}({iss}):{p1}–{p2}.{d}"
    elif style == "vancouver":
        raw = f"{number}. {a1} {g1[0]}, {a2} {g2[0]}. {title}. {venue}. {year}; {vol}({iss}):{p1}–{p2}.{d}"
    elif style == "nature":
        raw = f"{number}. {a1}, {i1} & {a2}, {i2} {title}. {venue} {vol}({iss}), {p1}–{p2}.{d} ({year})."
    elif style == "lncs":
        raw = f"{number}. {a1}, {i1}, {a2}, {i2}: {title}. {venue} {vol}({iss}), {p1}–{p2} ({year}).{d}"
    else:  # initials-first, bracketed
        raw = f"[{number}] {i1} {a1}, {i2} {a2}, {title}, {venue} {vol} ({year}) {p1}–{p2}.{d}"
    return raw, {"a1": a1, "a2": a2, "year": str(year), "title": title, "doi": doi}


# --------------------------------------------------------------------------- LaTeX conversion
def to_latex_struct(doc, paras, refs, cit, m):
    """Replace author-date citations by natbib commands; references become \\bibitem entries."""
    keys, used = {}, set()
    for r in cit["references"]:
        fam = r["authors"][0]["family"] if r.get("authors") else r["raw"].split()[0]
        k = ascii_key(fam.split()[-1]) + str(r.get("year") or "nd")[:5]
        k = re.sub(r"[^a-z0-9]", "", k)
        base, n = k, 0
        while k in used:
            n += 1
            k = base + "abcdefghij"[n - 1]
        used.add(k)
        keys[r["id"]] = k
    rmap = {r["id"]: r for r in cit["references"]}

    def fit(c, rid):
        fams = [a.get("family", "") for a in rmap[rid].get("authors") or []]
        names = c.get("names") or []
        score = sum(1 for n in names if any(n.split()[-1] in f for f in fams))
        if not c.get("et_al") and len(names) == len(fams):
            score += 2
        if c.get("et_al") and len(fams) > 2:
            score += 2
        return score

    def ckey(c):
        links = m["links"].get(c["id"]) or []
        rid = max(links, key=lambda x: fit(c, x)) if links else None
        if rid:
            return keys[rid]
        k = ascii_key((c.get("names") or ["x"])[0].split()[-1]) + re.sub(r"[^0-9a-z]", "", str(c.get("year")))
        return k + ("x" if k in used else "")
    out_paras = []
    by_para: dict[int, list] = {}
    for c in cit["citations"]:
        by_para.setdefault(pidx(c), []).append(c)
    for i, t in enumerate(paras):
        groups: dict[str, list] = {}
        order = []
        for c in by_para.get(i, []):
            if c["raw"] not in groups:
                order.append(c["raw"])
            groups.setdefault(c["raw"], []).append(c)
        tokens = {}
        for j, raw in enumerate(order):
            cs = groups[raw]
            if raw not in t:
                continue
            ks = ",".join(dict.fromkeys(ckey(c) for c in cs))
            loc = cs[0].get("locator") or {}
            post = ""
            if len(cs) == 1 and loc.get("raw"):
                post = loc["raw"].replace(" ", "~")
            if cs[0]["kind"] == "narrative":
                cmd = f"\\citet[{post}]{{{ks}}}" if post else f"\\citet{{{ks}}}"
                tail = "’s" if raw.endswith(("’s", "'s")) else ""
                cmd += tail
            else:
                pm = re.match(r"^\(\s*((?:e\.g\.|see also|see|cf\.|i\.e\.)[,]?)\s", raw)
                pre = pm.group(1) if pm else ""
                if pre or post:
                    cmd = f"\\citep[{pre}][{post}]{{{ks}}}"
                else:
                    cmd = f"\\citep{{{ks}}}"
            tok = f"\x00{j}\x00"
            tokens[tok] = cmd
            t = t.replace(raw, tok, 1)
        t = tex_escape(t)
        for tok, cmd in tokens.items():
            t = t.replace(tok, cmd)
        out_paras.append(t)
    bib = []
    for r in cit["references"]:
        fam = r["authors"][0]["family"] if r.get("authors") else ""
        n = len(r.get("authors") or [])
        lab = f"{fam}{' et al.' if n > 2 else (' and ' + r['authors'][1]['family'] if n == 2 else '')}({r.get('year')})"
        bib.append({"key": keys[r["id"]], "label": lab, "raw": r["raw"]})
    return out_paras, bib, keys


def tex_escape(s: str) -> str:
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
           "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(rep.get(ch, ch) for ch in s)


def write_tex(path: Path, title: str, paras: list[str], bib: list[dict]) -> None:
    L = [r"\documentclass{article}", r"\usepackage[utf8]{inputenc}", r"\usepackage[T1]{fontenc}",
         r"\usepackage[round]{natbib}", r"\begin{document}", r"\section*{" + tex_escape(title) + "}", ""]
    for p in paras:
        L += [p, ""]
    L += [r"\begin{thebibliography}{" + str(len(bib)) + "}"]
    for b in bib:
        L.append(f"\\bibitem[{{{tex_escape(b['label'])}}}]{{{b['key']}}}")
        L.append(tex_escape(b["raw"]))
        L.append("")
    L += [r"\end{thebibliography}", r"\end{document}", ""]
    path.write_text("\n".join(L))


# --------------------------------------------------------------------------- DOCX / Markdown
def ref_runs(raw: str) -> list[tuple[str, bool]]:
    """Italicise journal + volume (journal articles) or the title (books), as APA 7 requires."""
    r = parse_reference(raw)
    span = None
    if r.get("type") == "journal" and r.get("source") and r.get("volume"):
        m = re.search(re.escape(r["source"]) + r",\s*" + re.escape(r["volume"]), raw)
        span = m.span() if m else None
    elif r.get("type") == "book" and r.get("title"):
        i = raw.find(r["title"])
        span = (i, i + len(r["title"])) if i >= 0 else None
    if not span:
        return [(raw, False)]
    return [(raw[:span[0]], False), (raw[span[0]:span[1]], True), (raw[span[1]:], False)]


def write_docx(path: Path, title: str, paras: list[str], refs: list[str]) -> None:
    items = [("Heading1", [(title, False)])] + list(paras) + [("Heading1", [("References", False)])]
    items += [("Bibliography", [x for x in ref_runs(r) if x[0]]) for r in refs]
    make_docx(path, items)


def write_md(path: Path, title: str, paras: list[str], refs: list[str]) -> None:
    path.write_text(f"# {title}\n\n" + "\n\n".join(paras) + "\n\n## References\n\n" + "\n\n".join(refs) + "\n")


# --------------------------------------------------------------------------- planting
class Planter:
    def __init__(self, paper, doc, paras, refs, rng):
        self.p, self.doc, self.paras, self.refs, self.rng = paper, doc, list(paras), list(refs), rng
        self.changes: list[dict] = []
        self.used_refs: set[str] = set()  # raw strings of references already touched
        self.refresh()

    def refresh(self):
        self.cit, self.m = analyse(self.doc, self.paras, self.refs)
        self.rid2raw = {r["id"]: r["raw"] for r in self.cit["references"]}

    def add(self, kind, what, why, expect, **extra):
        self.changes.append({"id": f"P{len(self.changes) + 1}", "kind": kind, "what": what, "why": why,
                             "expect": expect, **extra})

    def ref_obj(self, raw):
        return next(r for r in self.cit["references"] if r["raw"] == raw)

    def candidates(self, cond, n_cites=None):
        out = []
        for r in self.cit["references"]:
            if r["raw"] in self.used_refs:
                continue
            cs = cites_of(self.cit, self.m, r["id"])
            if n_cites is not None and len(cs) not in n_cites:
                continue
            if cond(r, cs):
                out.append((r, cs))
        self.rng.shuffle(out)
        return out

    def unique_fam_year(self, r):
        fam = (r.get("authors") or [{}])[0].get("family")
        return fam and sum(1 for x in self.cit["references"] if x.get("authors") and x["authors"][0]["family"] == fam
                           and str(x.get("year"))[:4] == str(r.get("year"))[:4]) == 1

    # ---- author-date ---------------------------------------------------------------------------
    def drop_ref(self):
        for r, cs in self.candidates(lambda r, cs: self.unique_fam_year(r) and r.get("authors")
                                     and not r["authors"][0].get("group"), n_cites=(1, 2, 3)):
            keys = sorted({(c["names"][0], str(c["year"])) for c in cs})
            self.refs.remove(r["raw"])
            self.used_refs.add(r["raw"])
            self.add("missing_reference", f"Deleted the reference entry '{r['raw'][:90]}…'",
                     f"Cited work without an entry: {len(cs)} citation(s) of {keys[0][0]} ({keys[0][1]}) lose their entry.",
                     {"missing": [list(k) for k in keys]})
            self.refresh()
            return True
        return False

    def _paren_single(self, cs):
        return [c for c in cs if c["kind"] == "parenthetical" and self.paras[pidx(c)].count(c["raw"]) == 1]

    def year_change(self):
        for r, cs in self.candidates(lambda r, cs: self.unique_fam_year(r) and str(r.get("year", "")).isdigit(), n_cites=(1,)):
            c = cs[0]
            if c["kind"] != "parenthetical" or self.paras[pidx(c)].count(c["raw"]) != 1:
                continue
            y = str(c["year"])
            ny = str(int(y[:4]) + 1)
            if any(x.get("authors") and x["authors"][0]["family"] == r["authors"][0]["family"] and str(x.get("year"))[:4] == ny
                   for x in self.cit["references"]):
                continue
            seg = c["segment"]
            if seg.count(y) != 1:
                continue
            new_raw = c["raw"].replace(seg, seg.replace(y, ny), 1)
            i = pidx(c)
            self.paras[i] = self.paras[i].replace(c["raw"], new_raw, 1)
            self.used_refs.add(r["raw"])
            self.add("year_mismatch", f"In-text citation '{seg}' changed to '{seg.replace(y, ny)}'",
                     "Citation year differs from the reference list: the citation has no entry and the entry is no longer cited.",
                     {"missing": [[c["names"][0], ny]], "uncited": [r["raw"][:60]]})
            self.refresh()
            return True
        return False

    def remove_cite(self):
        for r, cs in self.candidates(lambda r, cs: True, n_cites=(1,)):
            c = cs[0]
            i = pidx(c)
            if c["kind"] != "parenthetical" or self.paras[i].count(c["raw"]) != 1:
                continue
            inner = c["raw"][1:-1]
            segs = [s.strip() for s in inner.split(";")]
            if len(segs) > 1:
                k = next((j for j, s in enumerate(segs) if s == c["segment"] and j > 0), None)
                if k is None:
                    continue
                new = "(" + "; ".join(s for j, s in enumerate(segs) if j != k) + ")"
                self.paras[i] = self.paras[i].replace(c["raw"], new, 1)
                what = f"Removed '{c['segment']}' from the citation group '{c['raw'][:80]}'"
            else:
                if (" " + c["raw"]) not in self.paras[i]:
                    continue
                self.paras[i] = self.paras[i].replace(" " + c["raw"], "", 1)
                what = f"Removed the only citation '{c['raw']}'"
            self.used_refs.add(r["raw"])
            self.add("uncited_reference", what, "The entry is no longer cited anywhere.", {"uncited": [r["raw"][:60]]})
            self.refresh()
            return True
        return False

    def etal_misuse(self, joiner):
        for r, cs in self.candidates(lambda r, cs: len(r.get("authors") or []) == 2 and not r.get("authors_truncated")):
            for c in self._paren_single(cs):
                seg = c["segment"]
                mm = re.match(rf"^(.*?)({re.escape(c['names'][0])})\s+(?:&|and)\s+{re.escape(c['names'][-1])},\s*", seg)
                if len(c["names"]) != 2 or not mm:
                    continue
                new_seg = seg[:mm.start(2)] + c["names"][0] + " et al., " + seg[mm.end():]
                i = pidx(c)
                self.paras[i] = self.paras[i].replace(c["raw"], c["raw"].replace(seg, new_seg, 1), 1)
                self.used_refs.add(r["raw"])
                self.add("et_al_misuse", f"'{seg}' changed to '{new_seg}'",
                         "'et al.' used for a work with only two authors.", {"finding": {"type": "et_al_misuse", "names": c["names"][0]}})
                self.refresh()
                return True
        return False

    def ampersand(self):
        for r, cs in self.candidates(lambda r, cs: len(r.get("authors") or []) >= 2):
            for c in self._paren_single(cs):
                seg = c["segment"]
                if " & " not in seg or c.get("et_al"):
                    continue
                new_seg = seg.replace(" & ", " and ", 1)
                i = pidx(c)
                self.paras[i] = self.paras[i].replace(c["raw"], c["raw"].replace(seg, new_seg, 1), 1)
                self.used_refs.add(r["raw"])
                self.add("ampersand_usage", f"'{seg}' changed to '{new_seg}'",
                         "'and' inside a parenthetical citation (APA 7 wants '&').",
                         {"finding": {"type": "ampersand_usage", "names": c["names"][0]}})
                self.refresh()
                return True
        return False

    def chimeric(self):
        for r, cs in self.candidates(lambda r, cs: r.get("doi") and r.get("type") == "journal" and r.get("authors")
                                     and self.unique_fam_year(r) and not r["authors"][0].get("group"), n_cites=(1, 2, 3)):
            fam = r["authors"][0]["family"]
            if any(self.paras[pidx(c)].count(c["raw"]) != 1 or fam not in c["raw"] for c in cs):
                continue
            if r["raw"].count(fam) < 1:
                continue
            new = next(n for n in self.rng.sample(CHIMERA_SURNAMES, len(CHIMERA_SURNAMES))
                       if n not in " ".join(self.refs) and n != fam)
            new_raw = r["raw"].replace(fam, new, 1)
            for c in cs:
                i = pidx(c)
                self.paras[i] = self.paras[i].replace(c["raw"], seg_replace(c, fam, new), 1)
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("chimeric_reference", f"First author '{fam}' replaced by '{new}' in the entry and its citation(s); title, journal and DOI unchanged",
                     "A real paper attributed to the wrong author (a typical AI-hallucination pattern).",
                     {"verify": {"ref_contains": new_raw[:60], "verdict_in": ["author_mismatch"]}})
            self.refresh()
            return True
        return False

    def doi_swap(self):
        for r, cs in self.candidates(lambda r, cs: r.get("doi") and r.get("type") == "journal", n_cites=(1, 2, 3, 4)):
            doi = r["doi"]
            i = r["raw"].lower().find(doi)
            if i < 0:
                continue
            new = swap_doi_digits(doi, self.rng)
            if not new:
                continue
            orig = r["raw"][i:i + len(doi)]
            new_cased = orig[:len(orig) - len(new)] + new if False else "".join(
                (n.upper() if o.isupper() else n) for o, n in zip(orig, new))
            new_raw = r["raw"][:i] + new_cased + r["raw"][i + len(doi):]
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("wrong_doi", f"DOI {orig} changed to {new_cased} (two digits swapped)",
                     "The DOI no longer points to this work; the correct DOI should be suggested.",
                     {"verify": {"ref_contains": new_raw[:60], "verdict_in": ["doi_mismatch", "doi_not_registered"],
                                 "correct_doi": doi}})
            self.refresh()
            return True
        return False

    def title_change(self):
        for r, cs in self.candidates(lambda r, cs: r.get("doi") and r.get("title") and len(r["title"].split()) >= 6,
                                     n_cites=(1, 2, 3, 4, 5)):
            words = r["title"].split()
            cand = [(k, w) for k, w in enumerate(words) if k > 0 and re.sub(r"\W", "", w).lower() in WORD_SWAPS]
            if not cand:
                continue
            k, w = self.rng.choice(cand)
            core = re.sub(r"\W", "", w)
            rep = WORD_SWAPS[core.lower()]
            rep = rep.capitalize() if core[0].isupper() else rep
            new_title = " ".join(words[:k] + [w.replace(core, rep)] + words[k + 1:])
            if r["title"] not in r["raw"]:
                continue
            new_raw = r["raw"].replace(r["title"], new_title, 1)
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("title_altered", f"Title word '{core}' changed to '{rep}' in '{r['title'][:70]}'",
                     "The title no longer matches the database record (the DOI still resolves): a title discrepancy should be reported.",
                     {"verify": {"ref_contains": new_raw[:60], "verdict_in": ["verified", "verified_with_issues", "uncertain"],
                                 "discrepancy_contains": "title"}})
            self.refresh()
            return True
        return False

    def fabricated(self, style, numbered=False, bracket=False, fake_doi=False):
        num = None
        if numbered:
            num = max([r.get("number") or 0 for r in self.cit["references"]] + [len(self.refs)]) + 1
        raw, info = fake_entry(style, self.rng, num, fake_doi)
        long_paras = [i for i, t in enumerate(self.paras) if len(t) > 300 and i > 2]
        i = self.rng.choice(long_paras[len(long_paras) // 3:] or long_paras)
        if numbered:
            cite = f"[{num}]"
            sent = f" Comparable effects were reported for adaptive reading dashboards {cite}."
            self.refs.append(raw)
        else:
            amp = "&" if style == "apa" else "and"
            cite = f"({info['a1']} {amp} {info['a2']}, {info['year']})"
            sent = f" Comparable effects were reported for adaptive reading dashboards {cite}."
            key = raw.lower()
            j = next((k for k, x in enumerate(self.refs) if x.lower() > key), len(self.refs))
            self.refs.insert(j, raw)
        self.paras[i] = self.paras[i].rstrip() + sent
        self.used_refs.add(raw)
        self.add("fabricated_reference", f"Added the invented entry '{raw}' and the sentence '{sent.strip()}'",
                 "Authors, title and journal are made up: no database has this work." +
                 (" The DOI is invented too." if fake_doi else ""),
                 {"verify": {"ref_contains": raw[:60], "verdict_in": ["not_found", "doi_not_registered"] if fake_doi else ["not_found"]}})
        self.refresh()
        return True

    def style_error(self):
        for r, cs in self.candidates(lambda r, cs: r.get("type") == "journal" and r.get("volume") and r.get("pages") and re.search(r"\d–\d", r["raw"])):
            pages = re.search(r"(\d+)–(\d+)", r["raw"].split("http")[0])
            if not pages:
                continue
            new_raw = r["raw"].replace(pages.group(0), pages.group(1) + "-" + pages.group(2), 1)
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("style_page_dash", f"Page range '{pages.group(0)}' written with a hyphen: '{pages.group(1)}-{pages.group(2)}'",
                     "APA 7 page ranges use an en dash.", {"style": {"rule": "page_dash", "ref_contains": new_raw[:60]}})
            self.refresh()
            return True
        return False

    def initials_spacing(self):
        for r, cs in self.candidates(lambda r, cs: re.match(r"^[^,]+, [A-Z]\. [A-Z]\.", r["raw"])):
            new_raw = re.sub(r"^([^,]+, [A-Z]\.) ([A-Z]\.)", r"\1\2", r["raw"], 1)
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("style_initials", f"Initials written without a space in '{new_raw[:40]}…'",
                     "APA 7 separates initials with a space.", {"style": {"rule": "initials_spacing", "ref_contains": new_raw[:40]}})
            self.refresh()
            return True
        return False

    def page_cite(self, out_of_range: bool):
        for r, cs in self.candidates(lambda r, cs: r.get("type") == "journal" and work_range(r, None)[0] is not None
                                     and work_range(r, None)[1] - work_range(r, None)[0] >= 3):
            lo, hi = work_range(r, None)
            for c in self._paren_single(cs):
                if c.get("locator") or len(c["raw"]) < 6 or not c["raw"].endswith(")") \
                        or len(re.findall(r"\b(?:1[5-9]|20)\d\d", c["segment"])) != 1:
                    continue
                page = hi + 25 if out_of_range else lo + 1
                seg = c["segment"]
                new_raw = c["raw"].replace(seg, f"{seg}, p. {page}", 1)
                i = pidx(c)
                self.paras[i] = self.paras[i].replace(c["raw"], new_raw, 1)
                self.used_refs.add(r["raw"])
                if out_of_range:
                    self.add("page_out_of_range", f"'{c['raw']}' changed to '{new_raw}' (the work spans pp. {lo}–{hi})",
                             "Cited page outside the page range of the work.",
                             {"page": {"pages_cited": f"p. {page}", "status": "out_of_range", "names": c["names"][0]}})
                else:
                    self.add("page_manual", f"'{c['raw']}' changed to '{new_raw}'",
                             "A page citation that can only be checked with the full text: it must be listed for manual checking, not passed silently.",
                             {"page": {"pages_cited": f"p. {page}", "status": "manual_check_required", "names": c["names"][0]}})
                self.refresh()
                return True
        return False

    def quote_without_page(self, amp):
        for r, cs in self.candidates(lambda r, cs: r.get("authors") and len(r["authors"]) <= 2 and not r["authors"][0].get("group")):
            if not cs:
                continue
            a = r["authors"]
            names = a[0]["family"] + (f" {amp} {a[1]['family']}" if len(a) == 2 else "")
            q = self.rng.choice(QUOTES)
            sent = f' As one study put it, "{q}" ({names}, {r["year"]}).'
            long_paras = [i for i, t in enumerate(self.paras) if len(t) > 300]
            i = self.rng.choice(long_paras)
            self.paras[i] = self.paras[i].rstrip() + sent
            self.used_refs.add(r["raw"])
            self.add("quote_without_page", f"Added the sentence '{sent.strip()}'",
                     "A direct quotation without a page number (APA 7 requires one).",
                     {"finding": {"type": "quote_without_page", "names": a[0]["family"]}})
            self.refresh()
            return True
        return False

    def name_typo(self):
        for r, cs in self.candidates(lambda r, cs: r.get("authors") and len(r["authors"][0]["family"]) >= 6
                                     and self.unique_fam_year(r), n_cites=(1,)):
            c = cs[0]
            fam = r["authors"][0]["family"]
            i = pidx(c)
            if self.paras[i].count(c["raw"]) != 1 or fam not in c["raw"]:
                continue
            k = len(fam) // 2
            typo = fam[:k] + fam[k + 1] + fam[k] + fam[k + 2:]
            if typo == fam:
                continue
            self.paras[i] = self.paras[i].replace(c["raw"], seg_replace(c, fam, typo), 1)
            self.used_refs.add(r["raw"])
            self.add("name_misspelled", f"'{fam}' misspelled as '{typo}' in the citation '{c['raw'][:70]}'",
                     "The misspelled citation has no entry (a spelling suggestion should name the right one), and the entry is no longer cited.",
                     {"missing": [[typo, str(c["year"])]], "uncited": [r["raw"][:60]]})
            self.refresh()
            return True
        return False


# ---- numeric ----------------------------------------------------------------------------------------
class NumPlanter(Planter):
    def num_cites(self, n):
        return [c for c in self.cit["citations"] if c.get("number") == n]

    def drop_entry(self):
        for r, cs in self.candidates(lambda r, cs: r.get("number"), n_cites=(1, 2)):
            self.refs.remove(r["raw"])
            self.used_refs.add(r["raw"])
            self.add("missing_reference", f"Deleted reference entry [{r['number']}] '{r['raw'][:80]}…'",
                     f"Citation [{r['number']}] has no entry.", {"missing_number": [r["number"]]})
            self.refresh()
            return True
        return False

    def cite_beyond(self):
        n = max(r.get("number") or 0 for r in self.cit["references"]) + 3
        long_paras = [i for i, t in enumerate(self.paras) if len(t) > 300]
        i = self.rng.choice(long_paras[: max(1, len(long_paras) // 2)])
        sent = f" This has been reported repeatedly [{n}]."
        self.paras[i] = self.paras[i].rstrip() + sent
        self.add("missing_reference", f"Added the sentence '{sent.strip()}' citing a number beyond the list",
                 f"Citation [{n}] has no entry.", {"missing_number": [n]})
        self.refresh()
        return True

    def remove_numeric_cite(self):
        for r, cs in self.candidates(lambda r, cs: r.get("number"), n_cites=(1,)):
            c = cs[0]
            i = pidx(c)
            raw = c["raw"]
            if self.paras[i].count(raw) != 1:
                continue
            nums = re.findall(r"\d+", raw)
            if "–" in raw or "-" in raw:
                continue
            if len(nums) == 1:
                self.paras[i] = self.paras[i].replace(raw, "", 1)
                what = f"Removed the citation {raw}"
            else:
                rest = [x for x in nums if int(x) != r["number"]]
                new = "[" + ",".join(rest) + "]"
                self.paras[i] = self.paras[i].replace(raw, new, 1)
                what = f"Citation {raw} changed to {new}"
            self.used_refs.add(r["raw"])
            self.add("uncited_reference", what, f"Entry [{r['number']}] is no longer cited.", {"uncited_number": [r["number"]]})
            self.refresh()
            return True
        return False

    def malformed(self):
        for c in self.rng.sample(self.cit["citations"], len(self.cit["citations"])):
            raw = c["raw"]
            if not re.fullmatch(r"\[\d+(?:,\s?\d+)+\]", raw):
                continue
            i = pidx(c)
            if self.paras[i].count(raw) != 1:
                continue
            new = raw[:-1] + ")"
            self.paras[i] = self.paras[i].replace(raw, new, 1)
            self.add("malformed_citation", f"Citation {raw} written as {new}",
                     "Bracket closed with ')': the citation must still be read and flagged.",
                     {"finding": {"type": "malformed_citation", "raw": new}})
            self.refresh()
            return True
        return False

    def chimeric(self):
        for r, cs in self.candidates(lambda r, cs: r.get("doi") and r.get("authors") and r.get("title")
                                     and not r["authors"][0].get("group"), n_cites=(1, 2, 3)):
            fam = r["authors"][0]["family"]
            if r["raw"].count(fam) < 1:
                continue
            new = next(n for n in self.rng.sample(CHIMERA_SURNAMES, len(CHIMERA_SURNAMES)) if n not in " ".join(self.refs))
            new_raw = r["raw"].replace(fam, new, 1)
            self.refs[self.refs.index(r["raw"])] = new_raw
            self.used_refs.add(new_raw)
            self.add("chimeric_reference", f"First author '{fam}' of entry [{r['number']}] replaced by '{new}'; title, journal and DOI unchanged",
                     "A real paper attributed to the wrong author.",
                     {"verify": {"ref_contains": new_raw[:60], "verdict_in": ["author_mismatch"]}})
            self.refresh()
            return True
        return False

    def page_cite(self, out_of_range: bool):
        for r, cs in self.candidates(lambda r, cs: r.get("number") and work_range(r, None)[0] is not None
                                     and work_range(r, None)[1] - work_range(r, None)[0] >= 3):
            lo, hi = work_range(r, None)
            for c in cs:
                raw = c["raw"]
                i = pidx(c)
                if raw != f"[{r['number']}]" or self.paras[i].count(raw) != 1:
                    continue
                page = hi + 25 if out_of_range else lo + 1
                new = f"[{r['number']}, p. {page}]"
                self.paras[i] = self.paras[i].replace(raw, new, 1)
                self.used_refs.add(r["raw"])
                st = "out_of_range" if out_of_range else "manual_check_required"
                self.add("page_out_of_range" if out_of_range else "page_manual", f"Citation {raw} changed to {new}" +
                         (f" (the work spans pp. {lo}–{hi})" if out_of_range else ""),
                         "Cited page outside the work's page range." if out_of_range else
                         "A page citation that needs the full text: it must be listed for manual checking.",
                         {"page": {"pages_cited": f"p. {page}", "status": st, "number": r["number"]}})
                self.refresh()
                return True
        return False


# ---- LaTeX -------------------------------------------------------------------------------------------
class TexPlanter:
    """Plants problems in the LaTeX version (\\cite keys, \\bibitem entries)."""

    def __init__(self, paras, bib, rng):
        self.paras, self.bib, self.rng = list(paras), [dict(b) for b in bib], rng
        self.changes: list[dict] = []
        self.used: set[str] = set()

    def add(self, kind, what, why, expect):
        self.changes.append({"id": f"P{len(self.changes) + 1}", "kind": kind, "what": what, "why": why, "expect": expect})

    def cite_cmds(self):
        out = []
        for i, t in enumerate(self.paras):
            for m in re.finditer(r"\\cite[pt](?:\[[^\]]*\]){0,2}\{([^}]*)\}", t):
                out.append((i, m, [k.strip() for k in m.group(1).split(",")]))
        return out

    def uses(self, key):
        return [(i, m, ks) for i, m, ks in self.cite_cmds() if key in ks]

    def pick(self, cond, n_uses=None):
        cands = [b for b in self.bib if b["key"] not in self.used and cond(b)
                 and (n_uses is None or len(self.uses(b["key"])) in n_uses)]
        self.rng.shuffle(cands)
        return cands

    def drop_bibitem(self):
        for b in self.pick(lambda b: True, n_uses=(1, 2, 3)):
            self.bib.remove(b)
            self.used.add(b["key"])
            self.add("missing_reference", f"Deleted \\bibitem{{{b['key']}}} ('{b['raw'][:70]}…')",
                     f"\\cite{{{b['key']}}} has no bibliography entry.", {"missing_key": [b["key"]]})
            return True
        return False

    def _replace_key(self, i, m, old, new):
        t = self.paras[i]
        cmd = m.group(0)
        new_cmd = re.sub(r"\{([^}]*)\}$", lambda mm: "{" + ",".join(new if k.strip() == old else k for k in mm.group(1).split(",")) + "}", cmd)
        self.paras[i] = t[:m.start()] + new_cmd + t[m.end():]
        return cmd, new_cmd

    def key_typo(self):
        for b in self.pick(lambda b: len(b["key"]) > 6, n_uses=(1,)):
            (i, m, ks), = self.uses(b["key"])
            k = b["key"]
            typo = k[:2] + k[3] + k[2] + k[4:] if k[2] != k[3] else k[:-1]
            if any(x["key"] == typo for x in self.bib):
                continue
            cmd, new_cmd = self._replace_key(i, m, k, typo)
            self.used.add(k)
            self.add("wrong_cite_key", f"{cmd} changed to {new_cmd}",
                     "Undefined key (a similar key should be suggested); the entry is no longer cited.",
                     {"missing_key": [typo], "uncited_key": [k]})
            return True
        return False

    def remove_cite(self):
        for b in self.pick(lambda b: True, n_uses=(1,)):
            (i, m, ks), = self.uses(b["key"])
            cmd = m.group(0)
            if len(ks) > 1:
                _, new_cmd = self._replace_key(i, m, b["key"], "")
                new_cmd2 = re.sub(r"\{,|,\}|,,", lambda x: {"{,": "{", ",}": "}", ",,": ","}[x.group(0)], new_cmd)
                t = self.paras[i]
                self.paras[i] = t.replace(new_cmd, new_cmd2, 1)
                what = f"{cmd} changed to {new_cmd2}"
            else:
                if not cmd.startswith("\\citep"):
                    continue
                t = self.paras[i]
                self.paras[i] = t[:m.start()].rstrip() + t[m.end():]
                what = f"Removed {cmd}"
            self.used.add(b["key"])
            self.add("uncited_reference", what, "The \\bibitem is no longer cited.", {"uncited_key": [b["key"]]})
            return True
        return False

    def edit_raw(self, b, new_raw):
        b["raw"] = new_raw
        self.used.add(b["key"])

    def chimeric(self):
        for b in self.pick(lambda b: (parse_reference(b["raw"]).get("authors") or [None])[0] is not None
                           and parse_reference(b["raw"]).get("title") and parse_reference(b["raw"]).get("style") == "acl"
                           and len(parse_reference(b["raw"])["title"].split()) >= 5, n_uses=(1, 2, 3)):
            r = parse_reference(b["raw"])
            fam = r["authors"][0]["family"]
            if b["raw"].count(fam) < 1:
                continue
            new = next(n for n in self.rng.sample(CHIMERA_SURNAMES, len(CHIMERA_SURNAMES)) if n not in b["raw"])
            new_raw = b["raw"].replace(fam, new, 1)
            self.edit_raw(b, new_raw)
            b["label"] = b["label"].replace(fam, new, 1)
            self.add("chimeric_reference", f"First author '{fam}' replaced by '{new}' in \\bibitem{{{b['key']}}}; title and venue unchanged",
                     "A real paper attributed to the wrong author.", {"verify": {"ref_contains": new_raw[:60], "verdict_in": ["author_mismatch"]}})
            return True
        return False

    def doi_swap(self):
        for b in self.pick(lambda b: parse_reference(b["raw"]).get("doi"), n_uses=(1, 2, 3, 4)):
            doi = parse_reference(b["raw"])["doi"]
            i = b["raw"].lower().find(doi)
            new = swap_doi_digits(doi, self.rng)
            if i < 0 or not new:
                continue
            orig = b["raw"][i:i + len(doi)]
            new_cased = "".join((n.upper() if o.isupper() else n) for o, n in zip(orig, new))
            self.edit_raw(b, b["raw"][:i] + new_cased + b["raw"][i + len(doi):])
            self.add("wrong_doi", f"DOI {orig} changed to {new_cased} in \\bibitem{{{b['key']}}}",
                     "The DOI no longer points to this work.",
                     {"verify": {"ref_contains": b["raw"][:60], "verdict_in": ["doi_mismatch", "doi_not_registered"], "correct_doi": doi}})
            return True
        return False

    def title_change(self):
        for b in self.pick(lambda b: parse_reference(b["raw"]).get("doi") and parse_reference(b["raw"]).get("title")
                           and len(parse_reference(b["raw"])["title"].split()) >= 6,
                           n_uses=(1, 2, 3, 4)):
            title = parse_reference(b["raw"])["title"]
            words = title.split()
            cand = [(k, w) for k, w in enumerate(words) if k > 0 and re.sub(r"\W", "", w).lower() in WORD_SWAPS]
            if not cand or title not in b["raw"]:
                continue
            k, w = self.rng.choice(cand)
            core = re.sub(r"\W", "", w)
            rep = WORD_SWAPS[core.lower()]
            rep = rep.capitalize() if core[0].isupper() else rep
            new_title = " ".join(words[:k] + [w.replace(core, rep)] + words[k + 1:])
            self.edit_raw(b, b["raw"].replace(title, new_title, 1))
            self.add("title_altered", f"Title word '{core}' changed to '{rep}' in \\bibitem{{{b['key']}}} ('{title[:60]}')",
                     "The title no longer matches the database record.",
                     {"verify": {"ref_contains": b["raw"][:60], "verdict_in": ["verified", "verified_with_issues", "uncertain"],
                                 "discrepancy_contains": "title"}})
            return True
        return False

    def fabricated(self):
        raw, info = fake_entry("acl", self.rng)
        key = ascii_key(info["a1"]) + info["year"]
        self.bib.append({"key": key, "label": f"{info['a1']} and {info['a2']}({info['year']})", "raw": raw})
        long_paras = [i for i, t in enumerate(self.paras) if len(t) > 300 and i > 2]
        i = self.rng.choice(long_paras[len(long_paras) // 3:] or long_paras)
        sent = f" Comparable effects were reported for adaptive reading dashboards \\citep{{{key}}}."
        self.paras[i] = self.paras[i].rstrip() + sent
        self.used.add(key)
        self.add("fabricated_reference", f"Added the invented \\bibitem{{{key}}} '{raw}' and the sentence '{sent.strip()}'",
                 "Authors, title and venue are made up: no database has this work.",
                 {"verify": {"ref_contains": raw[:60], "verdict_in": ["not_found"]}})
        return True

    def page_cite(self, out_of_range: bool):
        for b in self.pick(lambda b: work_range(parse_reference(b["raw"]), None)[0] is not None
                           and work_range(parse_reference(b["raw"]), None)[1] - work_range(parse_reference(b["raw"]), None)[0] >= 3):
            lo, hi = work_range(parse_reference(b["raw"]), None)
            for i, m, ks in self.uses(b["key"]):
                cmd = m.group(0)
                if ks != [b["key"]] or "[" in cmd:
                    continue
                page = hi + 25 if out_of_range else lo + 1
                new_cmd = cmd.replace("{", f"[p.~{page}]{{", 1) if cmd.startswith("\\citet") else cmd.replace("{", f"[][p.~{page}]{{", 1)
                t = self.paras[i]
                self.paras[i] = t[:m.start()] + new_cmd + t[m.end():]
                self.used.add(b["key"])
                st = "out_of_range" if out_of_range else "manual_check_required"
                self.add("page_out_of_range" if out_of_range else "page_manual", f"{cmd} changed to {new_cmd}" +
                         (f" (the work spans pp. {lo}–{hi})" if out_of_range else ""),
                         "Cited page outside the work's page range." if out_of_range else
                         "A page citation that needs the full text: it must be listed for manual checking.",
                         {"page": {"pages_cited": f"p. {page}", "status": st, "key": b["key"]}})
                return True
        return False


# --------------------------------------------------------------------------- evaluation
def run_checks(path: Path, fulltext=None) -> dict:
    doc = convert(path, allow_ocr=False)
    cit = extract_all(doc)
    m = match(cit, doc=doc)
    sty = check_all(cit, None, doc["format"], doc.get("latex"))
    pg = check_pages(cit, m, {}, fulltext)
    return {"doc": doc, "cit": cit, "match": m, "style": sty, "pages": pg}


def summarize(res: dict) -> dict:
    """Missing/uncited in a form that survives re-extraction: author-date (name, year), numbers or keys."""
    cit, m = res["cit"], res["match"]
    cm = {c["id"]: c for c in cit["citations"]}
    rm = {r["id"]: r for r in cit["references"]}
    miss, unc = set(), set()
    for f in m["findings"]:
        if f["type"] == "missing_reference":
            c = cm[f["citation_ids"][0]]
            if c.get("key"):
                miss.add(("key", c["key"]))
            elif c.get("number") is not None:
                miss.add(("number", c["number"]))
            else:
                miss.add(("name", (c.get("names") or ["?"])[0], str(c.get("year"))))
        elif f["type"] == "uncited_reference" and f["severity"] != "info":
            r = rm[f["reference_ids"][0]]
            unc.add(("key", r["key"]) if r.get("key") else ("number", r["number"]) if r.get("number") is not None
                    and cit["mode"] == "numeric" else ("raw", r["raw"][:60]))
    return {"missing": sorted(miss), "uncited": sorted(unc)}


def expected_sets(changes):
    miss, unc = set(), set()
    for ch in changes:
        e = ch["expect"]
        for n, y in e.get("missing", []):
            miss.add(("name", n, y))
        for n in e.get("missing_number", []):
            miss.add(("number", n))
        for k in e.get("missing_key", []):
            miss.add(("key", k))
        for u in e.get("uncited", []):
            unc.add(("raw", u))
        for k in e.get("uncited_key", []):
            unc.add(("key", k))
        for n in e.get("uncited_number", []):
            unc.add(("number", n))
    return miss, unc


def check_expectations(res: dict, changes: list[dict]) -> list[str]:
    """Problems with the offline-checkable expectations (live verification is checked by the tests)."""
    errs = []
    s = summarize(res)
    miss, unc = set(map(tuple, s["missing"])), set(map(tuple, s["uncited"]))
    cm = {c["id"]: c for c in res["cit"]["citations"]}
    rm = {r["id"]: r for r in res["cit"]["references"]}
    unc_numbers = {rm[f["reference_ids"][0]].get("number") for f in res["match"]["findings"]
                   if f["type"] == "uncited_reference"}
    for ch in changes:
        e = ch["expect"]
        for n, y in e.get("missing", []):
            if ("name", n, y) not in miss:
                errs.append(f"{ch['id']}: missing ({n}, {y}) not reported")
        for n in e.get("missing_number", []):
            if ("number", n) not in miss:
                errs.append(f"{ch['id']}: missing [{n}] not reported")
        for k in e.get("missing_key", []):
            if ("key", k) not in miss:
                errs.append(f"{ch['id']}: missing key {k} not reported")
        for u in e.get("uncited", []):
            if not any(x[0] == "raw" and x[1].startswith(u[:50]) for x in unc):
                errs.append(f"{ch['id']}: uncited {u[:40]} not reported")
        for k in e.get("uncited_key", []):
            if ("key", k) not in unc:
                errs.append(f"{ch['id']}: uncited key {k} not reported")
        for n in e.get("uncited_number", []):
            if n not in unc_numbers:
                errs.append(f"{ch['id']}: uncited [{n}] not reported")
        if "finding" in e:
            f = e["finding"]
            hits = [x for x in res["match"]["findings"] if x["type"] == f["type"] and (
                ("names" in f and any(f["names"] in " ".join(cm[i].get("names") or []) for i in x["citation_ids"]))
                or ("raw" in f and any(cm[i]["raw"] == f["raw"] for i in x["citation_ids"])))]
            if not hits:
                errs.append(f"{ch['id']}: finding {f} not reported")
        if "style" in e:
            st = e["style"]
            if not any(x["rule"] == st["rule"] and x.get("reference_id") and rm[x["reference_id"]]["raw"].startswith(st["ref_contains"][:35])
                       for x in res["style"]["findings"]):
                errs.append(f"{ch['id']}: style {st['rule']} not reported")
        if "page" in e:
            pgx = e["page"]
            hits = [c for c in res["pages"]["checks"] if c.get("pages_cited") == pgx["pages_cited"] and c["status"] == pgx["status"]]
            if not hits:
                got = [(c["pages_cited"], c["status"]) for c in res["pages"]["checks"] if c.get("pages_cited") == pgx["pages_cited"]]
                errs.append(f"{ch['id']}: page {pgx} not reported (got {got})")
        if "verify" in e:
            if not any(r["raw"].startswith(e["verify"]["ref_contains"][:50]) for r in res["cit"]["references"]):
                errs.append(f"{ch['id']}: reference for live check not extracted: {e['verify']['ref_contains'][:40]}")
    return errs


# --------------------------------------------------------------------------- main
def build_case(paper: dict, src_dir: Path, out_root: Path) -> dict:
    pid = paper["id"]
    out = out_root / pid
    out.mkdir(parents=True, exist_ok=True)
    pdf = src_dir / paper["file"]
    shutil.copy(pdf, out / "original.pdf")
    rng = random.Random(f"litcheck-{pid}")

    doc = convert(out / "original.pdf", allow_ocr=False)
    ctrl = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
    paras, held, open_i = [], [], None
    for b in doc["body"]:
        t = ctrl.sub("", b["text"])
        if not t.strip():
            continue
        # a citation parenthesis left open at a page/column break, possibly with a table or figure in between:
        # join the sentence back together and move the intervening blocks after it
        if open_i is not None:
            head = re.split(r"\(", t, maxsplit=1)[0]
            if ")" in head or (not held and t[:1].islower() and not re.match(r"(https?:|www\.)", t)):
                paras[open_i] = paras[open_i].rstrip() + " " + t.lstrip()
                paras += held
                held = []
                if paras[open_i].count("(") <= paras[open_i].count(")") or open_i != len(paras) - 1:
                    open_i = None
                continue
            held.append(t)
            if len(held) > 30:
                paras += held
                held, open_i = [], None
            continue
        paras.append(t)
        if t.count("(") > t.count(")"):
            open_i = len(paras) - 1
    paras += held
    refs = [ctrl.sub("", r["raw"]) for r in doc["references"]]
    base_orig = run_checks(out / "original.pdf")

    fmt, fam = paper["format"], paper["family"]
    title = paper["title"]
    tmp = Path(tempfile.mkdtemp(prefix="litcheck_build_"))
    if fmt == "tex":
        cit, m = analyse(doc, paras, refs)
        tparas, bib, _ = to_latex_struct(doc, paras, refs, cit, m)
        write_tex(tmp / "clean.tex", title, tparas, bib)
        clean_res = run_checks(tmp / "clean.tex")
        P = TexPlanter(tparas, bib, rng)
        steps = [P.drop_bibitem, P.key_typo, P.remove_cite, P.chimeric, P.doi_swap, P.title_change, P.fabricated,
                 lambda: P.page_cite(True), lambda: P.page_cite(False)]
        for st in steps:
            st()
        # ACL papers often have few DOIs: top up with further problems of the offline-checkable kinds
        extra = [P.remove_cite, P.drop_bibitem, P.key_typo, lambda: P.page_cite(True)]
        k = 0
        while len(P.changes) < 10 and k < 8:
            extra[k % len(extra)]()
            k += 1
        man = out / "manuscript.tex"
        write_tex(man, title, P.paras, P.bib)
        changes = P.changes
    else:
        writer = write_docx if fmt == "docx" else write_md
        writer(tmp / f"clean.{fmt}", title, paras, refs)
        clean_res = run_checks(tmp / f"clean.{fmt}")
        if fam == "numeric":
            P = NumPlanter(paper, doc, paras, refs, rng)
            nstyle = paper.get("num_style", "vancouver")
            steps = [P.drop_entry, P.cite_beyond, P.remove_numeric_cite, P.malformed, P.chimeric, P.doi_swap,
                     P.title_change, lambda: P.fabricated(nstyle, numbered=True),
                     lambda: P.page_cite(True), lambda: P.page_cite(False)]
        else:
            P = Planter(paper, doc, paras, refs, rng)
            apa = fam == "apa"
            steps = [P.drop_ref, P.year_change, P.remove_cite, P.name_typo,
                     lambda: P.etal_misuse("&" if apa else "and"),
                     P.chimeric, P.doi_swap, P.title_change,
                     lambda: P.fabricated("apa" if apa else "acl", fake_doi=rng.random() < 0.3),
                     lambda: P.page_cite(True), lambda: P.page_cite(False)]
            if apa:
                steps += [P.ampersand, P.style_error, lambda: P.quote_without_page("&")]
        for st in steps:
            st()
        man = out / f"manuscript.{fmt}"
        writer(man, title, P.paras, P.refs)
        changes = P.changes
    res = run_checks(man)
    errs = check_expectations(res, changes)
    # findings not explained by the planted changes must already be in the clean derived manuscript
    s, sc = summarize(res), summarize(clean_res)
    pm, pu = expected_sets(changes)
    extra_m = [x for x in map(tuple, s["missing"]) if x not in pm]
    extra_u = [x for x in map(tuple, s["uncited"]) if x not in pu
               and not any(x[0] == "raw" and p[0] == "raw" and x[1].startswith(p[1][:50]) for p in pu)]
    collateral = [x for x in extra_m if x not in set(map(tuple, sc["missing"]))] + \
                 [x for x in extra_u if x not in set(map(tuple, sc["uncited"]))]
    if collateral:
        errs.append(f"collateral findings caused by edits: {collateral}")
    case = {
        "id": pid, "paper": {k: paper[k] for k in ("title", "authors", "year", "venue", "doi", "license", "license_url")},
        "family": fam, "format": fmt, "original": "original.pdf", "manuscript": man.name,
        "original_expect": {
            "mode": base_orig["cit"]["mode"],
            "min_references": len(base_orig["cit"]["references"]),
            "min_citations": int(len(base_orig["cit"]["citations"]) * 0.95),
            **summarize(base_orig),
            "notes": paper.get("genuine_notes", []),
        },
        "manuscript_expect": {"baseline": {"missing": [list(x) for x in extra_m], "uncited": [list(x) for x in extra_u]}},
        "changes": changes,
    }
    (out / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)
    return {"id": pid, "n_changes": len(changes), "errors": errs, "orig": summarize(base_orig),
            "baseline_extra": (extra_m, extra_u)}


def write_changes_md(root: Path) -> None:
    """CHANGES.md: every planted problem, per paper, for human review (also the 'indication of changes' CC BY asks for)."""
    L = ["# Planted problems in the test manuscripts", "",
         "Each `manuscript.*` was derived from the unchanged `original.pdf` (CC BY 4.0) and then changed as listed here. "
         "The originals are not modified. Generated by `build_fixtures.py`; expectations are in each `case.json`.", ""]
    for cj in sorted(root.glob("*/case.json")):
        c = json.loads(cj.read_text())
        p = c["paper"]
        L += [f"## {c['id']}: {p['authors']} ({p['year']})", "",
              f"*{p['title']}*. {p['venue']}." + (f" https://doi.org/{p['doi']}" if p.get("doi") else ""), "",
              f"Manuscript: `{c['id']}/{c['manuscript']}` ({c['family']} citations)", ""]
        notes = c["original_expect"].get("notes") or []
        if notes:
            L += ["Genuine issues already in the published version (expected to be reported for both files):", ""]
            L += [f"- {n}" for n in notes] + [""]
        L += ["| # | Problem | Change | Expected result |", "|---|---|---|---|"]
        for ch in c["changes"]:
            what = ch["what"].replace("|", "\\|").replace("\n", " ")
            L.append(f"| {ch['id']} | {ch['kind'].replace('_', ' ')} | {what} | {ch['why'].replace('|', '/')} |")
        L.append("")
    (root / "CHANGES.md").write_text("\n".join(L))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("papers_dir")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    papers = json.loads((HERE / "papers.json").read_text())["papers"]
    ok = True
    for p in papers:
        if a.only and p["id"] not in a.only:
            continue
        r = build_case(p, Path(a.papers_dir), HERE)
        print(f"{r['id']:<18} changes={r['n_changes']:>2}  original missing={len(r['orig']['missing'])} uncited={len(r['orig']['uncited'])}"
              f"  baseline-extra={len(r['baseline_extra'][0])}/{len(r['baseline_extra'][1])}")
        for e in r["errors"]:
            ok = False
            print("     !!", e)
    write_changes_md(HERE)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
