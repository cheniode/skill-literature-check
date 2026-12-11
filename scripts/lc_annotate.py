"""Annotate a copy of the checked manuscript: a note on every in-text citation and reference entry.

  passed  -> "Check passed" note, no highlight
  error   -> highlighted light red, note lists the problems
  warning -> highlighted yellow, note lists what to check
  manual  -> highlighted blue, note says what to check by hand (e.g. page numbers without full text)

Formats (the copy keeps the input's format; the original file is never changed):
  .docx  Word comments anchored on the citation / entry, plus highlighting
  .tex   '% LITCHECK LCn: ...' comment lines in the source; problems coloured and numbered [LCn] in the PDF,
         with a "Literature check notes" list at the end; .bib files get an annotated copy (*.litcheck.bib)
  .md    <mark> + footnotes for problems, <!-- --> notes for passed items
  .pdf   highlight annotations with pop-up notes (needs pypdf)

Suggested corrections (lc_suggest.py: from database records, unambiguous style rules and the reference list) are
added as tracked changes: Word revisions, \\lcrepl{new}{old} in LaTeX and field changes in the .bib copy,
CriticMarkup in Markdown. A PDF cannot hold them: --docx writes a Word version of the PDF's text instead.

Usage: python3 lc_annotate.py OUT_DIR [--docx] [--no-suggestions]      (OUT_DIR from lc_run.py, results in OUT_DIR/.data; writes OUT_DIR/<name>.litcheck.<ext>)
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import data_dir, read_json  # noqa: E402
import lc_suggest  # noqa: E402

AUTHOR = "Literature check"
LEVELS = ["ok", "manual", "warning", "error"]  # increasing severity
HEAD = {"ok": "✅ Check passed", "manual": "✋ Check by hand", "warning": "⚠️ Please check", "error": "❌ Problem"}
HEAD_PLAIN = {"ok": "PASSED", "manual": "CHECK BY HAND", "warning": "PLEASE CHECK", "error": "PROBLEM"}
RED = {"doi_not_registered", "not_found", "author_mismatch", "doi_mismatch"}
VERDICT = {
    "doi_not_registered": "The DOI does not exist.",
    "not_found": "Not found in any database (OpenAlex, Crossref).",
    "author_mismatch": "A work with this title exists, but with different authors.",
    "doi_mismatch": "The DOI points to a different work.",
    "uncertain": "Only a weak match in the databases.",
    "verified_with_issues": "Found in the databases, but some details differ.",
    "not_checkable": "Could not be verified automatically.",
    "skipped": "NOT checked against the databases.",
}


# =========================================================================== assessment
def _worst(levels):
    return max(levels, key=LEVELS.index) if levels else "ok"


def _short_ref(r: dict) -> str:
    a = r.get("authors") or []
    if a:
        fam = a[0].get("family", "")
        n = len([x for x in a if not x.get("others")])
        who = fam if n == 1 else (f"{fam} & {a[1].get('family', '')}" if n == 2 else f"{fam} et al.")
    else:
        who = (r.get("raw") or "")[:40]
    return f"{who} ({r.get('year') or 'n.d.'})"


def _record(m: dict | None) -> str:
    if not m:
        return ""
    au = ", ".join(m.get("authors", [])[:3]) + (" et al." if len(m.get("authors", [])) > 3 else "")
    return f"Closest database record: '{m.get('title')}' – {au} ({m.get('year')})" + (
        f", https://doi.org/{m['doi']}" if m.get("doi") else "")


def assess(out_dir: Path) -> dict:
    """Per citation and per reference: level ('ok'|'manual'|'warning'|'error') and note lines."""
    out_dir = data_dir(out_dir)
    cit = read_json(out_dir / "citations.json")
    mt = read_json(out_dir / "match.json")
    ver = read_json(out_dir / "verify.json") if (out_dir / "verify.json").exists() else None
    sty = read_json(out_dir / "style.json") if (out_dir / "style.json").exists() else {"findings": []}
    pg = read_json(out_dir / "pages.json") if (out_dir / "pages.json").exists() else {"checks": []}
    judg = read_json(out_dir / "judgements.json") if (out_dir / "judgements.json").exists() else {}
    refs = {r["id"]: r for r in cit["references"]}
    vres = {v["id"]: v for v in (ver or {}).get("results", [])}

    cnotes: dict[str, list] = {c["id"]: [] for c in cit["citations"]}
    rnotes: dict[str, list] = {r["id"]: [] for r in cit["references"]}
    for f in mt["findings"]:
        if f["severity"] == "info":
            continue
        lvl = "error" if f["severity"] == "error" else "warning"
        msg = f["message"] + (f" {f['suggestion']}" if f.get("suggestion") else "")
        if f["type"] == "uncited_reference":
            for rid in f["reference_ids"]:
                rnotes[rid].append((lvl, "Not cited anywhere in the text."))
            continue
        for cid in f["citation_ids"]:
            if cid in cnotes:
                cnotes[cid].append((lvl, msg))
    for pc in pg.get("checks", []):
        cid, st = pc.get("citation_id"), pc.get("status")
        if cid not in cnotes or st == "skipped":
            continue
        pages = pc.get("pages_cited") or ""
        if st == "ok":
            cnotes[cid].append(("ok", f"Page {pages} confirmed in the full text."))
        elif st == "manual_check_required":
            src = (pc.get("source_hint") or {}).get("doi_url") or ""
            cnotes[cid].append(("manual", f"Page number {pages}: no full text available – open the source and check that "
                                          f"this page contains the quoted or paraphrased content. {src}".strip()))
        elif st == "needs_judgement":
            j = judg.get(cid) or {}
            jv, jn = j.get("verdict"), (f" ({j['note']})" if j.get("note") else "")
            if jv == "supported":
                cnotes[cid].append(("ok", f"Page {pages} supports the claim (agent's judgement){jn}."))
            elif jv == "not_supported":
                cnotes[cid].append(("error", f"Page {pages} does not seem to support the claim (agent's judgement){jn}."))
            else:
                cnotes[cid].append(("manual", f"Page {pages}: does this page support the paraphrased claim? Needs reading{jn}."))
        else:
            cnotes[cid].append(("error", f"Page number {pages}: {pc.get('detail') or st}"))
    for c in cit["citations"]:
        rids = mt["links"].get(c["id"]) or []
        if len(rids) == 1:
            r = refs[rids[0]]
            cnotes[c["id"]].insert(0, ("info", f"Matches the reference entry {_short_ref(r)}."))
            v = vres.get(rids[0])
            if v and v["verdict"] in RED:
                cnotes[c["id"]].append(("warning", "The reference entry it points to may be wrong or fabricated: "
                                                   + VERDICT[v["verdict"]] + " See the note on that entry."))
    for rid, r in refs.items():
        n = len(mt["cited_by"].get(rid) or [])
        if n:
            rnotes[rid].insert(0, ("info", f"Cited {n} time{'s' if n != 1 else ''} in the text."))
        v = vres.get(rid)
        if ver is None or v is None:
            rnotes[rid].append(("manual", "Not checked against the databases (verification was skipped)."))
        else:
            vd = v["verdict"]
            det = v.get("notes", []) + v.get("discrepancies", [])
            if vd == "verified":
                db = "OpenAlex" if any(x.startswith("openalex") for x in v.get("checked_in", [])) else "Crossref"
                rnotes[rid].append(("ok", f"Found in {db}: authors, title and year match."))
                for d in v.get("discrepancies", []):
                    # wrong order, missing or extra authors, another journal or volume: the entry needs fixing.
                    # Year and page differences are usually online-first vs print: minor.
                    serious = re.match(r"author order: the database lists|author\(s\) not in|venue:|volume:", d) \
                        and not (d.startswith("volume:") and v.get("scores", {}).get("year_diff"))
                    rnotes[rid].append(("warning", "Differs from the database record – " + d) if serious
                                       else ("info", "Minor difference: " + d))
                rnotes[rid] += [("warning", n_) for n_ in v.get("notes", []) if "DOI" in n_ or "RETRACTED" in n_]
            else:
                lvl = "error" if vd in RED else "warning" if vd in ("uncertain", "verified_with_issues") else "manual"
                rnotes[rid].append((lvl, VERDICT.get(vd, vd)))
                rnotes[rid] += [(lvl if lvl != "error" else "info", d) for d in det
                                if not d.startswith("OpenAlex search skipped")]
                if vd in RED | {"uncertain"} and v.get("match") and vd != "doi_not_registered":
                    rnotes[rid].append(("info", _record(v.get("match"))))
    sname = "APA 7" if sty.get("style", "apa7") == "apa7" else __import__("lc_styles").STYLES.get(sty["style"], {}).get("name", sty["style"])
    for f in sty.get("findings", []):
        rid = f.get("reference_id")
        if rid in rnotes:
            rnotes[rid].append(("error" if f["severity"] == "error" else "warning", f"{sname}: " + f["message"]))
        cid = f.get("citation_id")
        if cid in cnotes:
            cnotes[cid].append(("error" if f["severity"] == "error" else "warning", f"{sname}: " + f["message"]))

    sugg = read_json(out_dir / "suggestions.json") if (out_dir / "suggestions.json").exists() else {"suggestions": []}
    for sg in sugg.get("suggestions", []):
        tgt = cnotes if sg["target"] == "citation" else rnotes
        if sg["target_id"] in tgt:
            tgt[sg["target_id"]].append(("info", lc_suggest.describe(sg)))

    def pack(lines):
        lvl = _worst([l for l, _ in lines if l in LEVELS])
        return {"level": lvl, "lines": [(l, t) for l, t in lines if t]}
    return {"citations": {k: pack(v) for k, v in cnotes.items()},
            "references": {k: pack(v) for k, v in rnotes.items()},
            "cit": cit, "match": mt, "suggestions": lc_suggest.by_item(sugg)}


def note_text(a: dict, plain: bool = False) -> list[str]:
    """Heading line + one line per point (problems first)."""
    order = {"error": 0, "warning": 1, "manual": 2, "ok": 3, "info": 4}
    lines = sorted(a["lines"], key=lambda x: order.get(x[0], 5))
    head = (HEAD_PLAIN if plain else HEAD)[a["level"]]
    return [f"{AUTHOR}: {head}"] + [("- " if plain else "• ") + t for _, t in lines]


def summary_text(an: dict) -> list[str]:
    def count(group):
        out = {k: 0 for k in LEVELS}
        for a in an[group].values():
            out[a["level"]] += 1
        return out
    c = {k: 0 for k in LEVELS}
    for cid, a in an["citations"].items():
        if not cid.startswith("G"):
            c[a["level"]] += 1
    r = count("references")
    return [f"{AUTHOR}: summary",
            f"In-text citations: {sum(c.values())} – passed {c['ok']}, problems {c['error']}, please check {c['warning']}, "
            f"check by hand {c['manual']}.",
            f"Reference entries: {sum(r.values())} – passed {r['ok']}, problems {r['error']}, please check {r['warning']}, "
            f"check by hand {r['manual']}.",
            "Every citation and entry has a note: ✅ passed (not highlighted), ❌ problem (red), ⚠️ please check (yellow), "
            "✋ check by hand (blue). The full report is in report.* next to this file."]


def _label(c: dict) -> str:
    if c.get("number") is not None:
        return f"[{c['number']}]"
    if c.get("key"):
        return c["key"]
    names = c.get("names") or ["?"]
    who = names[0] + (" et al." if c.get("et_al") else (" & " + names[1] if len(names) == 2 else ""))
    return f"{who}, {c.get('year')}"


def group_citations(an: dict) -> list[tuple[str, dict]]:
    """Citations that share one piece of text ('[1–3]', 'Smith (2001, 2003)') become one group with one note."""
    groups, cur = [], None
    for c in an["cit"]["citations"]:
        seg = c.get("segment") if c.get("kind") == "parenthetical" else None
        k = (c["loc"], c.get("raw"), seg)
        if cur and cur[0] == k:
            cur[1].append(c)
        else:
            cur = (k, [c])
            groups.append(cur)
    out = []
    for gi, (k, cs) in enumerate(groups):
        if len(cs) == 1:
            an.setdefault("groups", {})[cs[0]["id"]] = [cs[0]["id"]]
            out.append((cs[0]["id"], cs[0]))
            continue
        gid = f"G{gi}"
        an.setdefault("groups", {})[gid] = [c["id"] for c in cs]
        parts = [an["citations"][c["id"]] for c in cs]
        lines = []
        for c, a in zip(cs, parts):
            lines.append((a["level"] if a["level"] != "ok" else "info", f"{_label(c)}: {HEAD[a['level']][2:].strip()}"))
            lines += [(l, "   " + t) for l, t in a["lines"]]
        an["citations"][gid] = {"level": _worst([a["level"] for a in parts]), "lines": lines}
        out.append((gid, dict(cs[0], id=gid)))
    return out


def _occurrences(an: dict) -> dict:
    """loc -> ordered list of ('cite'|'ref', id, raw, segment) as they appear in that paragraph."""
    by = {}
    for gid, c in group_citations(an):
        by.setdefault(c["loc"], []).append(("cite", gid, c.get("raw") or "", c.get("segment")))
    for r in an["cit"]["references"]:
        by.setdefault(r["loc"], []).append(("ref", r["id"], r.get("raw") or "", None))
    return by


def _spans(text: str, items: list) -> list[tuple[int, int, str, str]]:
    """Character spans (start, end, kind, id) of the items in `text` (same order as extracted)."""
    out, cur = [], 0
    last = None  # (raw, start, seg_cursor) of the previous citation group
    norm = unicodedata.normalize("NFC", text)
    t = norm if len(norm) == len(text) else text
    for kind, iid, raw, seg in items:
        if kind == "ref":
            key = raw[:50]
            i = t.find(key)
            if i < 0:
                key = raw[:20]
                i = t.find(key)
            if i < 0:
                out.append((0, len(t), kind, iid))
                continue
            end = -1
            for n in (25, 10, 4):  # markup inside the entry (Markdown *italics*) can hide a longer tail
                tail = raw[-n:]
                j = t.find(tail, i + max(0, len(raw) - 3 * n - 40))
                if j >= 0:
                    end = j + len(tail)
                    break
            if end < 0:
                k = t.find("\n", i + len(raw) - 10)
                end = k if k >= 0 else len(t)
            out.append((i, end, kind, iid))
            continue
        if last and last[0] == raw and seg and seg in t[last[1]: last[1] + len(raw)][last[2] - last[1]:]:
            rs = last[1]
        else:
            rs = t.find(raw, cur) if raw else -1
            if rs < 0 and raw:
                rs = t.find(raw)
            if rs < 0:
                if seg and t.find(seg, cur) >= 0:
                    s = t.find(seg, cur)
                    out.append((s, s + len(seg), kind, iid))
                    cur = s + len(seg)
                else:
                    out.append((-1, -1, kind, iid))
                last = None
                continue
            last = (raw, rs, rs)
        re_ = rs + len(raw)
        if seg and seg != raw:
            s = t.find(seg, max(last[2], rs), re_)
            if s >= 0:
                out.append((s, s + len(seg), kind, iid))
                last = (raw, rs, s + len(seg))
                cur = re_
                continue
        out.append((rs, re_, kind, iid))
        cur = re_
    return out


# =========================================================================== DOCX
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{%s}" % W_NS
SHADE = {"error": "FFC7CE", "warning": "FFEB9C", "manual": "BDD7EE"}
RPR_AFTER_SHD = {"fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath", "rPrChange"}


def _register_ns(xml: bytes) -> bytes:
    root_tag = re.search(rb"<(\w+:)?\w+[^>]*>", xml[xml.find(b"<", xml.find(b"?>") + 2 if b"?>" in xml[:100] else 0):]).group(0)
    for p, u in re.findall(rb'xmlns:(\w+)="([^"]+)"', root_tag):
        ET.register_namespace(p.decode(), u.decode())
    return root_tag


def _serialize(root, orig_root_tag: bytes) -> bytes:
    out = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    m = re.search(rb"<(?!\?)[^>]*>", out)
    return out[:m.start()] + orig_root_tag + out[m.end():]


def _run_atoms(r):
    out = []
    for ch in list(r):
        if ch.tag == W + "t":
            out.append((ch, len(ch.text or "")))
        elif ch.tag == W + "tab" or ch.tag in (W + "br", W + "cr"):
            out.append((ch, 1))
    return out


def _para_runs(p):
    runs, pos = [], 0
    for node in p.iter(W + "r"):
        n = sum(k for _, k in _run_atoms(node))
        runs.append((node, pos, pos + n))
        pos += n
    return runs


def _split_run(run, parent, at: int):
    """Split `run` so that the first part has `at` characters."""
    r2 = copy.deepcopy(run)
    acc = 0
    for (a1, n1), (a2, _) in zip(_run_atoms(run), _run_atoms(r2)):
        if acc + n1 <= at:  # wholly in the first part
            r2.remove(a2)
        elif acc >= at:  # wholly in the second part
            run.remove(a1)
        else:  # a w:t cut in two
            k = at - acc
            txt = a1.text or ""
            a1.text, a2.text = txt[:k], txt[k:]
            for el in (a1, a2):
                el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        acc += n1
    parent.insert(list(parent).index(run) + 1, r2)


def _shade(run, level):
    if level not in SHADE:
        return
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = ET.Element(W + "rPr")
        run.insert(0, rpr)
    for old in rpr.findall(W + "shd") + rpr.findall(W + "highlight"):
        rpr.remove(old)
    shd = ET.Element(W + "shd", {W + "val": "clear", W + "color": "auto", W + "fill": SHADE[level]})
    idx = next((i for i, ch in enumerate(rpr) if ch.tag.split("}")[-1] in RPR_AFTER_SHD), len(rpr))
    rpr.insert(idx, shd)


def _wrap(p, parents, a: int, b: int, cid: int, level: str):
    """Comment range around characters [a, b) of paragraph p (splitting runs as needed)."""
    for cut in (a, b):
        for run, s, e in _para_runs(p):
            if s < cut < e:
                _split_run(run, parents[run], cut - s)
                parents.update({ch: par for par in [parents[run]] for ch in par})
                break
    inside = [r for r, s, e in _para_runs(p) if s >= a and e <= b and e > s]
    start = ET.Element(W + "commentRangeStart", {W + "id": str(cid)})
    end = ET.Element(W + "commentRangeEnd", {W + "id": str(cid)})
    ref = ET.Element(W + "r")
    ET.SubElement(ref, W + "commentReference", {W + "id": str(cid)})
    if not inside:  # nothing to wrap: anchor at the paragraph start
        pos = 1 if (len(p) and p[0].tag == W + "pPr") else 0
        for el in (ref, end, start):
            p.insert(pos, el)
        return
    first, last = inside[0], inside[-1]
    pf, pl = parents[first], parents[last]
    pf.insert(list(pf).index(first), start)
    i = list(pl).index(last)
    pl.insert(i + 1, end)
    pl.insert(i + 2, ref)
    for r in inside:
        _shade(r, level)


def _comment_el(cid: int, lines: list[str], date: str):
    c = ET.Element(W + "comment", {W + "id": str(cid), W + "author": AUTHOR, W + "initials": "LC", W + "date": date})
    for k, line in enumerate(lines):
        p = ET.SubElement(c, W + "p")
        r = ET.SubElement(p, W + "r")
        if k == 0:
            rpr = ET.SubElement(r, W + "rPr")
            ET.SubElement(rpr, W + "b")
        t = ET.SubElement(r, W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        t.text = line
    return c


# ---- suggested corrections (tracked changes)
def place_suggestions(text: str, s: int, e: int, kind: str, iid: str, an: dict) -> list[tuple[int, dict]]:
    """Absolute positions in `text` of the suggestions for the item at span [s, e)."""
    if s < 0:
        return []
    out = []
    members = an.get("groups", {}).get(iid, [iid]) if kind == "cite" else [iid]
    target = "citation" if kind == "cite" else "reference"
    objs = {c["id"]: c for c in an["cit"]["citations"]} if kind == "cite" else {r["id"]: r for r in an["cit"]["references"]}
    for mid in members:
        for sg in an.get("suggestions", {}).get((target, mid), []):
            if sg.get("bib") or sg.get("at") is None:
                continue
            it = lc_suggest.item_text(target, objs.get(mid, {}))
            pos = -1
            base = text.find(it, max(0, s - 2), e + 2) if it else -1
            if base >= 0 and text[base + sg["at"]: base + sg["at"] + len(sg["find"])] == sg["find"]:
                pos = base + sg["at"]
            elif sg["find"] and text.count(sg["find"], s, e) == 1:
                pos = text.find(sg["find"], s, e)
            if pos >= 0:
                out.append((pos, sg))
    return out


def drop_overlaps(placed: list) -> list:
    """Keep one suggestion per stretch of text (the same citation can be placed twice, e.g. via a group)."""
    kept = []
    for pos, sg in sorted(placed, key=lambda x: x[0]):
        end = pos + max(len(sg["find"]), 1)
        if any(pos < e and p < end for p, e, _ in kept):
            continue
        kept.append((pos, end, sg))
    return [(p, sg) for p, _, sg in kept]


_REV = {"n": 90000}


def _rev_attrs(date):
    _REV["n"] += 1
    return {W + "id": str(_REV["n"]), W + "author": AUTHOR, W + "date": date}


def _cut(p, at):
    parents = {ch: par for par in p.iter() for ch in par}
    for run, s, e in _para_runs(p):
        if s < at < e:
            _split_run(run, parents[run], at - s)
            return


RPR_BEFORE_I = {"rStyle", "rFonts", "b", "bCs"}


def _set_italic(rpr, on: bool):
    for old in rpr.findall(W + "i") + rpr.findall(W + "iCs"):
        rpr.remove(old)
    if on:
        idx = 0
        for k, ch in enumerate(list(rpr)):
            if ch.tag.split("}")[-1] in RPR_BEFORE_I:
                idx = k + 1
        rpr.insert(idx, ET.Element(W + "i"))


def docx_track_edit(p, a: int, b: int, new: str, date: str, fmt: dict | None = None) -> bool:
    """Tracked change on characters [a, b) of paragraph p: deletion + insertion, or a formatting change."""
    _cut(p, a)
    _cut(p, b)
    parents = {ch: par for par in p.iter() for ch in par}
    runs = [(r, s, e) for r, s, e in _para_runs(p) if e > s]
    inside = [r for r, s, e in runs if s >= a and e <= b]
    if fmt is not None:
        for r in inside:
            rpr = r.find(W + "rPr")
            if rpr is None:
                rpr = ET.Element(W + "rPr")
                r.insert(0, rpr)
            old = copy.deepcopy(rpr)
            for ch in old.findall(W + "rPrChange"):
                old.remove(ch)
            for ch in rpr.findall(W + "rPrChange"):
                rpr.remove(ch)
            _set_italic(rpr, bool(fmt.get("italic")))
            chg = ET.SubElement(rpr, W + "rPrChange", _rev_attrs(date))
            old.tag = W + "rPr"
            chg.append(old)
        return bool(inside)
    before = [r for r, s, e in runs if e == a]
    after = [r for r, s, e in runs if s == b]
    tmpl = inside[0] if inside else (before[-1] if before else (after[0] if after else None))
    if tmpl is None and a != b:
        return False
    last_del = None
    for r in inside:
        par = parents[r]
        d = ET.Element(W + "del", _rev_attrs(date))
        i = list(par).index(r)
        par.remove(r)
        d.append(r)
        par.insert(i, d)
        parents[d] = par
        for t in r.findall(W + "t"):
            t.tag = W + "delText"
        last_del = d
    if new:
        ins = ET.Element(W + "ins", _rev_attrs(date))
        nr = ET.SubElement(ins, W + "r")
        rpr = tmpl.find(W + "rPr") if tmpl is not None else None
        if rpr is not None:
            rc = copy.deepcopy(rpr)
            for ch in rc.findall(W + "rPrChange"):
                rc.remove(ch)
            nr.append(rc)
        t = ET.SubElement(nr, W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        t.text = new
        if last_del is not None:
            par = parents[last_del]
            par.insert(list(par).index(last_del) + 1, ins)
        elif before:
            par = parents[before[-1]]
            par.insert(list(par).index(before[-1]) + 1, ins)
        elif after:
            par = parents[after[0]]
            par.insert(list(par).index(after[0]), ins)
        else:
            p.append(ins)
    return True


def apply_docx_suggestions(p, placed: list, date: str, stats: dict):
    for pos, sg in sorted(placed, key=lambda x: -x[0]):
        if sg.get("format"):
            ok = docx_track_edit(p, pos, pos + len(sg["find"]), "", date, fmt=sg["format"])
        else:
            off, old, new = lc_suggest.minimal(sg["find"], sg["replace"])
            ok = docx_track_edit(p, pos + off, pos + off + len(old), new, date)
        stats["suggestions"] += 1 if ok else 0


def annotate_docx(src: Path, dst: Path, an: dict) -> dict:
    with zipfile.ZipFile(src) as z:
        files = {n: z.read(n) for n in z.namelist()}
    doc_xml = files["word/document.xml"]
    orig_tag = _register_ns(doc_xml)
    root = ET.fromstring(doc_xml)
    parents = {ch: par for par in root.iter() for ch in par}
    paras = list(root.iter(W + "p"))
    occ = _occurrences(an)

    # existing comments part
    cpart = files.get("word/comments.xml")
    if cpart:
        ctag = _register_ns(cpart)
        croot = ET.fromstring(cpart)
        next_id = max([int(c.get(W + "id")) for c in croot.findall(W + "comment")] + [-1]) + 1
    else:
        ctag = None
        croot = ET.Element(W + "comments")
        next_id = 0
    date = _dt.datetime.now().replace(microsecond=0).isoformat() + "Z"
    stats = {"anchored": 0, "unanchored": 0, "suggestions": 0}

    for loc, items in occ.items():
        m = re.fullmatch(r"para (\d+)", loc)
        if not m or int(m.group(1)) - 1 >= len(paras):
            stats["unanchored"] += len(items)
            continue
        p = paras[int(m.group(1)) - 1]
        text = ""
        for run, s, e in _para_runs(p):
            for a, n in _run_atoms(run):
                text += (a.text or "") if a.tag == W + "t" else (" " if a.tag != W + "tab" else "\t")
        spans = _spans(text, items)
        placed = drop_overlaps([x for s, e, kind, iid in spans for x in place_suggestions(text, s, e, kind, iid, an)])
        # wrap from the end so earlier offsets stay valid
        for s, e, kind, iid in sorted(spans, key=lambda x: -x[0]):
            a = an["citations" if kind == "cite" else "references"][iid]
            if s < 0:
                s, e = 0, 0
                stats["unanchored"] += 1
            else:
                stats["anchored"] += 1
            _wrap(p, parents, s, e, next_id, a["level"])
            croot.append(_comment_el(next_id, note_text(a), date))
            next_id += 1
        if placed:
            apply_docx_suggestions(p, placed, date, stats)
            parents.update({ch: par for par in p.iter() for ch in par})
    # summary comment on the first paragraph with text
    first = next((p for p in paras if "".join(t.text or "" for t in p.iter(W + "t")).strip()), None)
    if first is not None:
        flen = sum(e - s for _, s, e in _para_runs(first))
        _wrap(first, parents, 0, flen, next_id, "ok")
        croot.append(_comment_el(next_id, summary_text(an), date))

    files["word/document.xml"] = _serialize(root, orig_tag)
    if ctag:
        files["word/comments.xml"] = _serialize(croot, ctag)
    else:
        files["word/comments.xml"] = ET.tostring(croot, encoding="UTF-8", xml_declaration=True)
        rels = files["word/_rels/document.xml.rels"].decode("utf-8")
        ids = [int(x) for x in re.findall(r'Id="rId(\d+)"', rels)] or [0]
        rels = rels.replace("</Relationships>",
                            f'<Relationship Id="rId{max(ids) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                            f'2006/relationships/comments" Target="comments.xml"/></Relationships>')
        files["word/_rels/document.xml.rels"] = rels.encode("utf-8")
        ct = files["[Content_Types].xml"].decode("utf-8")
        if "/word/comments.xml" not in ct:
            ct = ct.replace("</Types>", '<Override PartName="/word/comments.xml" ContentType="application/'
                                        'vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>')
        files["[Content_Types].xml"] = ct.encode("utf-8")
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in files.items():
            z.writestr(n, data)
    return stats


# =========================================================================== LaTeX
CITE_CMD = re.compile(
    r"\\((?:[Cc]ite[a-zA-Z]*|[Pp]arencite|[Tt]extcite|[Aa]utocite|[Ff]ootcite[a-z]*|[Ss]martcite|"
    r"[Ss]upercite|nocite|citep|citet|citealp|citealt|citeauthor|citeyear|citeyearpar))\*?"
    r"\s*(?:\[([^\]]*)\])?\s*(?:\[([^\]]*)\])?\s*\{([^}]*)\}")
TEX_PREAMBLE = r"""
%% ---- added by literature-check: notes on citations and references (delete this block and the \lc... commands
%% ---- to restore the original; every note is also a '% LITCHECK' comment next to the citation in the source)
\usepackage{xcolor}
\definecolor{lcerror}{RGB}{200,0,0}\definecolor{lcwarning}{RGB}{190,110,0}\definecolor{lcmanual}{RGB}{0,90,200}
\providecommand{\lcmark}[3]{{\color{lc#1}#3}\textsuperscript{\color{lc#1}[LC#2]}}
\providecommand{\lcref}[2]{\textsuperscript{\color{lc#1}[LC#2]}~}
%% suggested corrections: \lcrepl{new}{old}, \lcins{new}, \lcdel{old}. To accept one, keep only the new text;
%% to reject it, keep only the old text.
\makeatletter\@ifpackageloaded{ulem}{}{\usepackage[normalem]{ulem}}\makeatother
\definecolor{lcins}{RGB}{0,120,0}\definecolor{lcdel}{RGB}{200,0,0}
\providecommand{\lcins}[1]{{\color{lcins}\uline{\mbox{#1}}}}
\providecommand{\lcdel}[1]{{\color{lcdel}\sout{\mbox{#1}}}}
\providecommand{\lcrepl}[2]{\lcdel{#2}\lcins{#1}}
%% ---- end of literature-check block
"""


def tex_escape(s: str) -> str:
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
           "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(rep.get(ch, ch) for ch in s)


def _mask_comments(s: str) -> str:
    return re.sub(r"(?<!\\)%.*", lambda m: " " * len(m.group(0)), s)


def _tex_walk(path: Path, state: dict, out: list, seen: set):
    """Cite commands in expansion order (as the converter sees them): (file, start, end, raw)."""
    if path in seen or not path.exists():
        return
    seen.add(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    masked = _mask_comments(text)
    pat = re.compile(r"\\begin\{document\}|\\end\{document\}|\\begin\{thebibliography\}|\\(?:input|include|subfile)\{([^}]+)\}|"
                     + CITE_CMD.pattern)
    for m in pat.finditer(masked):
        tok = m.group(0)
        if tok == r"\begin{document}":
            state["in"] = True
        elif tok in (r"\end{document}", r"\begin{thebibliography}"):
            state["in"] = False
        elif re.match(r"\\(?:input|include|subfile)\{", tok):
            p = path.parent / m.group(1).strip()
            _tex_walk(p if p.suffix else p.with_suffix(".tex"), state, out, seen)
        elif state["in"]:
            out.append((path, m.start(), m.end(), text[m.start():m.end()]))


def _tex_files(main: Path, seen=None) -> list[Path]:
    seen = seen if seen is not None else []
    if main in seen or not main.exists():
        return seen
    seen.append(main)
    for m in re.finditer(r"\\(?:input|include|subfile)\{([^}]+)\}", _mask_comments(main.read_text(encoding="utf-8", errors="replace"))):
        p = main.parent / m.group(1).strip()
        _tex_files(p if p.suffix else p.with_suffix(".tex"), seen)
    return seen


def tex_change(old: str, new: str, escape_new: bool = True) -> str:
    nw = tex_escape(new) if escape_new else new
    return f"\\lcrepl{{{nw}}}{{{old}}}" if old and new else (f"\\lcins{{{nw}}}" if new else f"\\lcdel{{{old}}}")


def _bib_entry_span(txt: str, key: str):
    m = re.search(r"@\w+\s*([{(])\s*" + re.escape(key) + r"\s*,", txt)
    if not m:
        return None
    depth, i = 0, m.start(1)
    while i < len(txt):
        ch = txt[i]
        if ch in "{(":
            depth += 1
        elif ch in "})":
            depth -= 1
            if depth == 0:
                return m.start(), i + 1, m.end()
        i += 1
    return None


def _bib_field_span(entry: str, field: str):
    """(start, end) of the value of `field` (without delimiters) inside an entry's text."""
    m = re.search(r"(?:^|[,\s])" + re.escape(field) + r"\s*=\s*", entry, re.I)
    if not m:
        return None
    i = m.end()
    if i < len(entry) and entry[i] == "{":
        depth, j = 0, i
        while j < len(entry):
            if entry[j] == "{":
                depth += 1
            elif entry[j] == "}":
                depth -= 1
                if depth == 0:
                    return i + 1, j
            j += 1
        return None
    if i < len(entry) and entry[i] == '"':
        j = entry.find('"', i + 1)
        return (i + 1, j) if j > 0 else None
    mm = re.match(r"[\w.\-]+", entry[i:])
    return (i, i + mm.end()) if mm else None


def bib_apply(txt: str, key: str, changes: list[dict]) -> tuple[str, int]:
    """Apply suggested field changes to one entry of a .bib text; the old values go into % LITCHECK comments."""
    sp = _bib_entry_span(txt, key)
    if not sp:
        return txt, 0
    s0, s1, head_end = sp
    entry = txt[s0:s1]
    notes, n = [], 0
    for sg in changes:
        bb = sg["bib"]
        fs = _bib_field_span(entry, bb["field"])
        if fs:
            old = entry[fs[0]:fs[1]]
            entry = entry[:fs[0]] + bb["new"] + entry[fs[1]:]
            notes.append(f"% LITCHECK suggested change: {bb['field']} was {{{old}}}, now {{{bb['new']}}}. "
                         f"{sg['reason']} (Source: {sg['source']}.)")
        elif bb.get("old") in (None, ""):
            k = head_end - s0
            entry = entry[:k] + f"\n  {bb['field']} = {{{bb['new']}}}," + entry[k:]
            notes.append(f"% LITCHECK suggested change: added {bb['field']} = {{{bb['new']}}}. "
                         f"{sg['reason']} (Source: {sg['source']}.)")
        else:
            continue
        n += 1
    if not n:
        return txt, 0
    return txt[:s0] + "\n".join(notes) + "\n" + entry + txt[s1:], n


def annotate_tex(src: Path, dst_dir: Path, an: dict, doc: dict) -> dict:
    cit = an["cit"]
    occ: list = []
    _tex_walk(src, {"in": False}, occ, set())
    ccs = doc.get("latex", {}).get("cite_commands", [])
    # align converter commands (with their per-key citations) with source occurrences
    cites = [c for c in cit["citations"] if c.get("kind") == "latex"]
    ci = 0
    cmd_cits = []
    for cc in ccs:
        ids = []
        for k in cc["keys"]:
            if ci < len(cites) and cites[ci]["key"] == k:
                ids.append(cites[ci]["id"])
                ci += 1
        cmd_cits.append((cc["raw"], ids))
    edits: dict[Path, list] = {}
    notes: list[tuple[int, str, list[str]]] = []
    n = 0
    stats = {"anchored": 0, "unanchored": 0, "suggestions": 0}
    j = 0
    for path, s, e, raw in occ:
        while j < len(cmd_cits) and re.sub(r"\s+", "", cmd_cits[j][0]) != re.sub(r"\s+", "", raw):
            j += 1
        if j >= len(cmd_cits):
            break
        ids = cmd_cits[j][1]
        j += 1
        if not ids:
            continue
        n += 1
        parts = [an["citations"][i] for i in ids]
        lvl = _worst([p["level"] for p in parts])
        lines = []
        for i, p in zip(ids, parts):
            key = next(c["key"] for c in cites if c["id"] == i)
            sub = note_text(p, plain=True)
            lines.append(f"{key}: {sub[0].split(': ', 1)[1]}")
            lines += ["  " + x for x in sub[1:]]
        stats["anchored"] += len(ids)
        ed = edits.setdefault(path, [])
        shown = raw
        for i in ids:
            for sg in an.get("suggestions", {}).get(("citation", i), []):
                c_ = next((c for c in cites if c["id"] == i), {})
                if c_.get("key") and sg["find"] == c_["key"]:
                    new_raw = re.sub(r"([{,]\s*)" + re.escape(c_["key"]) + r"(\s*[,}])", lambda m_: m_.group(1) + sg["replace"] + m_.group(2), raw, count=1)
                    if new_raw != raw:
                        shown = f"\\lcrepl{{{new_raw}}}{{{raw}}}"
                        stats["suggestions"] += 1
        if lvl != "ok":
            ed.append((s, e, f"\\lcmark{{{lvl}}}{{{n}}}{{{shown}}}"))
            notes.append((n, lvl, lines))
        ed.append(("eol", e, "\n".join(f"% LITCHECK LC{n}: {x}" if k == 0 else f"% LITCHECK      {x}"
                                         for k, x in enumerate(lines))))
    # references: \bibitem in a source file, or entries of .bib files
    refs = cit["references"]
    bib_paths = [Path(p) for p in doc.get("latex", {}).get("bib_files", [])]
    for f in _tex_files(src):
        txt = f.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", _mask_comments(txt)):
            r = next((x for x in refs if x.get("key") == m.group(1).strip()), None)
            if not r:
                continue
            n += 1
            a = an["references"][r["id"]]
            lines = note_text(a, plain=True)
            stats["anchored"] += 1
            ed = edits.setdefault(f, [])
            ed.append(("bol", m.start(), "\n".join((f"% LITCHECK LC{n}: " if k == 0 else "% LITCHECK      ") + x.replace(f"{AUTHOR}: ", "")
                                                   for k, x in enumerate(lines))))
            if a["level"] != "ok":
                ed.append((m.end(), m.end(), f"\\lcref{{{a['level']}}}{{{n}}}"))
                notes.append((n, a["level"], [f"Reference {r['key']}: {lines[0].split(': ', 1)[1]}"] + lines[1:]))
            nxt = re.search(r"\\bibitem\b|\\end\{thebibliography\}", txt[m.end():])
            seg_e = m.end() + (nxt.start() if nxt else len(txt) - m.end())
            seg = txt[m.end():seg_e]
            taken = []
            for sg in an.get("suggestions", {}).get(("reference", r["id"]), []):
                if sg.get("format") or sg.get("bib") or not sg["find"] or seg.count(sg["find"]) != 1:
                    continue
                off, old, new = lc_suggest.minimal(sg["find"], sg["replace"])
                a0 = m.end() + seg.find(sg["find"]) + off
                if any(a0 < y and x < a0 + max(len(old), 1) for x, y in taken):
                    continue
                taken.append((a0, a0 + max(len(old), 1)))
                ed.append((a0, a0 + len(old), tex_change(old, new)))
                stats["suggestions"] += 1
    out_files = {}
    for bp in bib_paths:
        if not bp.exists():
            continue
        txt = bp.read_text(encoding="utf-8", errors="replace")
        ins = []
        for m in re.finditer(r"@\w+\s*[{(]\s*([^,\s]+)\s*,", txt):
            r = next((x for x in refs if x.get("key") == m.group(1)), None)
            if not r:
                continue
            n += 1
            a = an["references"][r["id"]]
            lines = note_text(a, plain=True)
            stats["anchored"] += 1
            ins.append((m.start(), "\n".join((f"% LITCHECK LC{n}: " if k == 0 else "% LITCHECK      ") + x.replace(f"{AUTHOR}: ", "")
                                             for k, x in enumerate(lines)) + "\n"))
            if a["level"] != "ok":
                notes.append((n, a["level"], [f"Reference {r['key']} ({bp.name}): {lines[0].split(': ', 1)[1]}"] + lines[1:]))
        for pos, s_ in sorted(ins, reverse=True):
            txt = txt[:pos] + s_ + txt[pos:]
        for r in refs:
            ch = [sg for sg in an.get("suggestions", {}).get(("reference", r["id"]), []) if sg.get("bib")]
            if ch and r.get("key"):
                txt, k = bib_apply(txt, r["key"], ch)
                stats["suggestions"] += k
        dstb = dst_dir / (bp.stem + ".litcheck.bib")
        dstb.write_text(txt, encoding="utf-8")
        out_files[str(bp)] = str(dstb)
    # write annotated tex files
    main_out = None
    for f in _tex_files(src):
        txt = f.read_text(encoding="utf-8", errors="replace")
        ed = edits.get(f, [])
        ops = []
        for x in ed:
            if x[0] == "eol":
                nl = txt.find("\n", x[1])
                ops.append((len(txt) if nl < 0 else nl, len(txt) if nl < 0 else nl, "\n" + x[2]))
            elif x[0] == "bol":
                bol = txt.rfind("\n", 0, x[1]) + 1
                ops.append((bol, bol, x[2] + "\n"))
            else:
                ops.append(x)
        # apply from the end; for equal positions keep the original order
        for s, e, rep in sorted(ops, key=lambda o: (o[0], o[1]), reverse=True):
            txt = txt[:s] + rep + txt[e:]
        if f == src:
            bd = txt.find(r"\begin{document}")
            if bd >= 0:
                txt = txt[:bd] + TEX_PREAMBLE + txt[bd:]
            items = "\n".join(f"\\item[LC{k} ({HEAD_PLAIN[l].lower()})] " + " \\\\ ".join(tex_escape(x) for x in ls)
                              for k, l, ls in sorted(notes))
            block = ("\n%% ---- added by literature-check\n\\clearpage\\section*{Literature check notes}\n"
                     "{\\small Problems and items to check found by the literature check; the numbers [LCn] appear in the "
                     "text and in '\\% LITCHECK' comments in the source.}\n"
                     + (f"\\begin{{description}}\\small\n{items}\n\\end{{description}}\n" if notes else "No problems found.\n"))
            ed_ = txt.rfind(r"\end{document}")
            txt = txt[:ed_] + block + txt[ed_:] if ed_ >= 0 else txt + block
            # point \input/\include to the annotated copies
            txt = re.sub(r"\\(input|include|subfile)\{([^}]+)\}",
                         lambda m: f"\\{m.group(1)}{{{Path(m.group(2)).with_suffix('').as_posix()}.litcheck}}", txt)
            dst = dst_dir / (f.stem + ".litcheck.tex")
            main_out = dst
        else:
            rel = f.relative_to(src.parent) if f.is_relative_to(src.parent) else Path(f.name)
            dst = dst_dir / rel.with_suffix("").with_name(rel.stem + ".litcheck.tex")
            dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(txt, encoding="utf-8")
        out_files[str(f)] = str(dst)
    stats["files"] = out_files
    stats["main"] = str(main_out)
    return stats


# =========================================================================== Markdown / text
def annotate_md(src: Path, dst: Path, an: dict) -> dict:
    text = src.read_text(encoding="utf-8", errors="replace")
    blocks = []
    pos = 0
    for m in re.finditer(r"\n\s*\n", text + "\n\n"):
        blocks.append((pos, m.start()))
        pos = m.end()
    occ = _occurrences(an)
    ops, notes = [], []
    n = 0
    stats = {"anchored": 0, "unanchored": 0, "suggestions": 0}
    for loc, items in occ.items():
        m = re.fullmatch(r"para (\d+)", loc)
        if not m or int(m.group(1)) - 1 >= len(blocks):
            stats["unanchored"] += len(items)
            continue
        b0, b1 = blocks[int(m.group(1)) - 1]
        btxt = text[b0:b1]
        spans = _spans(btxt, items)
        for pos, sg in drop_overlaps([x for s, e, kind, iid in spans for x in place_suggestions(btxt, s, e, kind, iid, an)]):
            if sg.get("format"):
                continue  # italics: described in the note only
            off, old, new = lc_suggest.minimal(sg["find"], sg["replace"])
            a_ = b0 + pos + off
            mark = (f"{{~~{old}~>{new}~~}}" if old and new else f"{{++{new}++}}" if new else f"{{--{old}--}}")
            ops.append((a_, a_ + len(old), mark, 1))
            stats["suggestions"] += 1
        for s, e, kind, iid in spans:
            a = an["citations" if kind == "cite" else "references"][iid]
            lines = note_text(a)
            if s < 0:
                stats["unanchored"] += 1
                s = e = len(btxt)
            else:
                stats["anchored"] += 1
            if a["level"] == "ok":
                ops.append((b0 + e, b0 + e, f"<!-- {' '.join(lines)} -->", 2))
            else:
                n += 1
                ops.append((b0 + s, b0 + s, "<mark>", 0))
                ops.append((b0 + e, b0 + e, f"</mark>[^lc{n}]", 2))
                notes.append(f"[^lc{n}]: {lines[0]} " + " ".join(lines[1:]))
    # applied from the end; at one position: closing marks, then edits, then opening marks (so edits sit inside)
    for s, e, rep, _ in sorted(ops, key=lambda o: (o[0], o[3]), reverse=True):
        text = text[:s] + rep + text[e:]
    text = f"<!-- {' '.join(summary_text(an))} -->\n\n" + text.rstrip() + "\n\n" + "\n\n".join(notes) + "\n"
    dst.write_text(text, encoding="utf-8")
    return stats


# =========================================================================== PDF
PDF_COLOR = {"error": (1.0, 0.55, 0.55), "warning": (1.0, 0.85, 0.3), "manual": (0.55, 0.75, 1.0), "ok": (0.6, 0.9, 0.6)}


def _pdf_words(path: Path) -> list[dict]:
    out = subprocess.run(["pdftotext", "-bbox", str(path), "-"], capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
    pages = []
    for pm in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', out, re.S):
        words = [(float(a), float(b), float(c), float(d), unicodedata.normalize("NFKC", w))
                 for a, b, c, d, w in re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', pm.group(3))]
        words = [(a, b, c, d, w.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) for a, b, c, d, w in words]
        pages.append({"w": float(pm.group(1)), "h": float(pm.group(2)), "words": words})
    return pages


def _ntok(s: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", s).lower())


def _find_words(words: list, raw: str, used: set, long_entry: bool = False):
    toks = [t for t in (_ntok(x) for x in raw.split()) if t]
    if not toks:
        return None
    wt = [_ntok(w[4]) for w in words]
    n = len(toks)
    head = toks[: min(n, 6)]
    for i in range(len(wt)):
        if i in used or wt[i] != head[0]:
            continue
        k, ok = i, True
        for t in head[1:]:
            k += 1
            while k < len(wt) and not wt[k]:
                k += 1
            if k >= len(wt) or (wt[k] != t and not t.startswith(wt[k])):
                ok = False
                break
        if not ok:
            continue
        if not long_entry:
            end = i
            cnt = 0
            while end < len(wt) and cnt < n:
                if wt[end]:
                    cnt += 1
                end += 1
            return list(range(i, end))
        tail = toks[-2:]
        for e in range(i + len(head), min(len(wt), i + n + 40)):
            if wt[e] == tail[-1] and (len(tail) < 2 or wt[e - 1] == tail[0]):
                return list(range(i, e + 1))
        return list(range(i, min(len(wt), i + n)))
    return None


def annotate_pdf(src: Path, dst: Path, an: dict) -> dict:
    try:
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject,
                                   TextStringObject)
    except ImportError:
        raise RuntimeError("PDF annotation needs pypdf (pip install pypdf)")
    pages = _pdf_words(src)
    reader = PdfReader(str(src))
    writer = PdfWriter()
    writer.append(reader)
    stats = {"anchored": 0, "unanchored": 0}
    used = [set() for _ in pages]
    date = _dt.datetime.now().strftime("D:%Y%m%d%H%M%S")

    def page_of(loc):
        m = re.search(r"page (\d+)", loc or "")
        return int(m.group(1)) - 1 if m else None

    def add(pi, idxs, lines, level):
        pg = pages[pi]
        H = pg["h"]
        mb = writer.pages[pi].mediabox
        ox, oy = float(mb.left), float(mb.bottom)
        ws = [pg["words"][i] for i in idxs]
        rows = []
        for w in ws:
            if rows and abs(rows[-1][1] - w[1]) < 2 and w[0] >= rows[-1][2] - 1:
                r = rows[-1]
                rows[-1] = (r[0], min(r[1], w[1]), max(r[2], w[2]), max(r[3], w[3]))
            else:
                rows.append((w[0], w[1], w[2], w[3]))
        quads = []
        for x0, y0, x1, y1 in rows:
            X0, X1, Y0, Y1 = ox + x0, ox + x1, oy + H - y1, oy + H - y0
            quads += [X0, Y1, X1, Y1, X0, Y0, X1, Y0]
        xs = quads[0::2]
        ys = quads[1::2]
        annot = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Highlight"),
            NameObject("/Rect"): ArrayObject([FloatObject(min(xs)), FloatObject(min(ys)), FloatObject(max(xs)), FloatObject(max(ys))]),
            NameObject("/QuadPoints"): ArrayObject([FloatObject(q) for q in quads]),
            NameObject("/C"): ArrayObject([FloatObject(c) for c in PDF_COLOR[level]]),
            NameObject("/CA"): FloatObject(0.45 if level == "ok" else 0.8),
            NameObject("/T"): TextStringObject(AUTHOR),
            NameObject("/Contents"): TextStringObject("\n".join(lines)),
            NameObject("/M"): TextStringObject(date),
            NameObject("/F"): NumberObject(4),
        })
        writer.add_annotation(page_number=pi, annotation=annot)

    items = [("cite", gid, c.get("segment") if c.get("kind") == "parenthetical" and c.get("segment") else c.get("raw"), c["loc"])
             for gid, c in group_citations(an)]
    items += [("ref", r["id"], r.get("raw") or "", r["loc"]) for r in an["cit"]["references"]]
    for kind, iid, raw, loc in items:
        a = an["citations" if kind == "cite" else "references"][iid]
        p0 = page_of(loc)
        order = [p0] + [p for p in (p0 - 1, p0 + 1) if p is not None and 0 <= p < len(pages)] if p0 is not None \
            and 0 <= p0 < len(pages) else list(range(len(pages)))
        hit = None
        for pi in order:
            idxs = _find_words(pages[pi]["words"], raw, used[pi], long_entry=(kind == "ref"))
            if idxs:
                hit = (pi, idxs)
                break
        if not hit:
            stats["unanchored"] += 1
            continue
        pi, idxs = hit
        used[pi].update(idxs[:1])
        add(pi, idxs, note_text(a), a["level"])
        stats["anchored"] += 1
    # summary note on page 1
    if pages:
        annot = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Text"),
            NameObject("/Rect"): ArrayObject([FloatObject(10), FloatObject(pages[0]["h"] - 40), FloatObject(30), FloatObject(pages[0]["h"] - 20)]),
            NameObject("/T"): TextStringObject(AUTHOR), NameObject("/Contents"): TextStringObject("\n".join(summary_text(an))),
            NameObject("/Name"): NameObject("/Comment"),
            NameObject("/F"): NumberObject(4),
        })
        writer.add_annotation(page_number=0, annotation=annot)
    with open(dst, "wb") as fh:
        writer.write(fh)
    return stats


# =========================================================================== PDF -> Word with tracked changes
_DOCX_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
_DOCX_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
              '</Relationships>')
_DOC_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')


def _xml_esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def write_plain_docx(paras: list[tuple[str, str]], dst: Path):
    """Minimal Word file: one paragraph per (kind, text); kind 'h' = bold heading, 'i' = italic note, 'p' = text."""
    body = []
    for kind, text in paras:
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        rpr = "<w:rPr><w:b/><w:sz w:val=\"28\"/></w:rPr>" if kind == "h" else ("<w:rPr><w:i/></w:rPr>" if kind == "i" else "")
        ppr = '<w:pPr><w:spacing w:after="160"/>' + ('<w:ind w:left="720" w:hanging="720"/>' if kind == "r" else "") + "</w:pPr>"
        body.append(f'<w:p>{ppr}<w:r>{rpr}<w:t xml:space="preserve">{_xml_esc(text)}</w:t></w:r></w:p>')
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document xmlns:w="{W_NS}"><w:body>{"".join(body)}<w:sectPr/></w:body></w:document>')
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _DOCX_CT)
        z.writestr("_rels/.rels", _DOCX_RELS)
        z.writestr("word/_rels/document.xml.rels", _DOC_RELS)
        z.writestr("word/document.xml", xml)


def annotate_pdf_as_docx(src: Path, dst: Path, an: dict, doc: dict, work: Path) -> dict:
    """Word version of a PDF manuscript: its extracted text, one paragraph per text block, then the reference list;
    comments and suggested corrections (tracked changes) as for a Word manuscript. Layout, figures and tables are lost."""
    body = doc.get("body") or []
    refs_doc = doc.get("references") or []
    paras = [("i", f"Text of {src.name}, extracted by the literature check so that suggested corrections can be shown "
                   "as tracked changes. Layout, figures and tables are not kept: make the accepted changes in your "
                   "source document.")]
    paras += [("p", b_["text"]) for b_ in body]
    head = len(paras)
    paras.append(("h", "References"))
    paras += [("r", r["raw"]) for r in refs_doc]
    an = copy.deepcopy(an)
    # map PDF locations ('pdf p. 3') to the new paragraphs ('para N'), keeping the order of the citations
    ptr = 0
    for c in an["cit"]["citations"]:
        raw = c.get("raw") or ""
        page = c.get("loc")
        found = None
        for i in list(range(ptr, len(body))) + list(range(0, ptr)):
            if body[i].get("loc") == page and raw and raw in body[i]["text"]:
                found = i
                break
        if found is None:
            found = next((i for i, b_ in enumerate(body) if raw and raw in b_["text"]), None)
        if found is not None:
            ptr = found
            c["loc"] = f"para {found + 2}"
        else:
            c["loc"] = "unplaced"
    used = set()
    for r in an["cit"]["references"]:
        k = next((i for i, x in enumerate(refs_doc) if i not in used and x["raw"] == r.get("raw")), None)
        if k is None:
            k = next((i for i, x in enumerate(refs_doc) if i not in used and (r.get("raw") or "")[:40] in x["raw"]), None)
        if k is not None:
            used.add(k)
            r["loc"] = f"para {head + 2 + k}"
        else:
            r["loc"] = "unplaced"
    base = work / f"{src.stem}.text.docx"
    write_plain_docx(paras, base)
    return annotate_docx(base, dst, an)


# =========================================================================== ODT
def annotate_odt(src: Path, out_dir: Path, an: dict, doc: dict, work: Path, name: str, log=print):
    """.odt input: annotate the Word version LibreOffice made of it, then convert back to .odt (comments and
    tracked changes survive). Without LibreOffice: a Word copy built from the text (formatting not kept)."""
    from lc_common import office_convert

    tmp = work / f"{name}.litcheck.docx"
    if doc.get("via_docx") and Path(doc["via_docx"]).exists():
        st = annotate_docx(Path(doc["via_docx"]), tmp, an)
        try:
            odt = office_convert(tmp, "odt", work)
            dst = out_dir / f"{name}.litcheck.odt"
            shutil.move(str(odt), dst)
            tmp.unlink(missing_ok=True)
            return dst, st
        except RuntimeError as e:
            log(f"   could not convert the annotated copy back to .odt ({e}); writing Word (.docx) instead")
            dst = out_dir / f"{name}.litcheck.docx"
            shutil.move(str(tmp), dst)
            return dst, st
    paras = [("h" if p.get("heading") else "r" if p.get("hanging") else "p", p["text"]) for p in doc.get("odt_paras", [])]
    base = work / f"{name}.text.docx"
    write_plain_docx(paras, base)
    dst = out_dir / f"{name}.litcheck.docx"
    st = annotate_docx(base, dst, an)
    log("   LibreOffice is not installed, so the annotated copy is Word (.docx) with the text of the .odt "
        "(formatting not kept); LibreOffice and Word both open it")
    return dst, st


# =========================================================================== entry point
def annotate(out_dir: Path, log=print, suggest: bool = True, as_docx: bool = False) -> Path | None:
    """Write the annotated copy. suggest: also suggested corrections as tracked changes.
    as_docx: for PDF input, write a Word version (text of the PDF) with comments and tracked changes."""
    out_dir = Path(out_dir)
    dd = data_dir(out_dir)
    doc = read_json(dd / "document.json")
    src = Path(doc["source"])
    fmt = doc["format"]
    if suggest:
        sfmt = ("docx" if (fmt == "pdf" and as_docx) else
                "odt-plain" if (fmt == "odt" and not doc.get("via_docx")) else fmt)  # plain copy: no italics edits
        lc_suggest.build(out_dir, fmt=sfmt)
    elif (dd / "suggestions.json").exists():
        (dd / "suggestions.json").unlink()
    an = assess(out_dir)
    name = src.name.split(".")[0] if src.suffix else src.name
    if fmt == "docx":
        dst = out_dir / f"{name}.litcheck.docx"
        st = annotate_docx(src, dst, an)
    elif fmt == "odt":
        dst, st = annotate_odt(src, out_dir, an, doc, dd, name, log)
    elif fmt == "tex":
        st = annotate_tex(src, out_dir, an, doc)
        dst = Path(st["main"])
    elif fmt in ("md", "txt"):
        dst = out_dir / f"{name}.litcheck{src.suffix or '.md'}"
        st = annotate_md(src, dst, an)
    elif fmt == "pdf" and as_docx:
        dst = out_dir / f"{name}.litcheck.docx"
        st = annotate_pdf_as_docx(src, dst, an, doc, dd)
    elif fmt == "pdf":
        dst = out_dir / f"{name}.litcheck.pdf"
        try:
            st = annotate_pdf(src, dst, an)
        except RuntimeError as e:
            log(f"   annotated copy not written: {e}")
            return None
    else:
        log(f"   annotated copy not available for format {fmt}")
        return None
    total = st["anchored"] + st["unanchored"]
    n_sug = sum(len(v) for v in an.get("suggestions", {}).values())
    log(f"   annotated copy: {dst.name} ({st['anchored']} of {total} citations/entries marked"
        + (f"; {st['unanchored']} could not be located – see the report" if st["unanchored"] else "")
        + (f"; {st.get('suggestions', 0)} of {n_sug} suggested corrections as tracked changes" if n_sug else "") + ")")
    return dst


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir")
    ap.add_argument("--no-suggestions", action="store_true", help="comments only, no suggested corrections")
    ap.add_argument("--docx", action="store_true",
                    help="PDF input: write a Word version of the text with comments and tracked changes")
    a = ap.parse_args(argv)
    p = annotate(Path(a.out_dir), suggest=not a.no_suggestions, as_docx=a.docx)
    if p:
        print(p)
    return 0 if p else 1


if __name__ == "__main__":
    sys.exit(main())
