#!/usr/bin/env python3
"""Compare a run with an earlier run on the same manuscript (e.g. before and after the user's revision).

Which earlier run? lc_run.py decides automatically, by content, not by file name:
  - Each run stores a fingerprint in a local registry (LITCHECK_HOME/runs.json; nothing leaves the machine):
    hashed keys of the reference entries (first author + first title words) and a sample of hashed
    five-word sequences of the body text.
  - Before a run overwrites an output folder, the previous results are moved to OUT_DIR/.data/history/<time>/.
  - The new run is compared with the previous run in its own folder and with the runs registered for other
    folders (a revision saved under a new name). The most similar one decides:
      match     -> compared automatically ("compare.json", a line in summary.txt)
      possible  -> not compared; summary.txt names the candidate and the agent asks the user
      none      -> treated as a new document
  - The user's word overrides this: lc_run.py --compare-with PATH, or afterwards:

    python3 lc_compare.py OUT_DIR --with EARLIER_OUT_DIR_OR_HISTORY_FOLDER

Items are matched by content, not by their numbers (C12, R5), which change with every edit:
reference entries by first author + first title words, citations by the sentence around them.
The agent's page judgements and its suggested corrections are carried over only for items that are unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lc_common import data_dir, home_dir, norm, read_json, write_json  # noqa: E402

RESULT_FILES = ("document.json", "citations.json", "match.json", "verify.json", "style.json", "pages.json",
                "suggestions.json", "judgements.json", "agent_suggestions.json", "summary.txt", "compare.json")
AGENT_FILES = ("judgements.json", "agent_suggestions.json")
HISTORY_KEEP = 5
REGISTRY_KEEP = 200

# Bands, tuned on the test papers (tests/test_compare.py). Each published PDF against its planted-error
# manuscript (Word, LaTeX or Markdown) shares >= 0.88 of the sampled text and >= 0.80 of the references.
# Different papers share <= 0.13 of the text, but related papers by the same authors share up to 0.64 of the
# references (a data paper and its article): the text decides "same document", shared references alone only
# make it "possible" (the agent asks). A revision keeps most of its text, so 0.5 leaves room for heavy edits.
MATCH_TEXT = 0.5           # text alone
MATCH_TEXT_WITH_REFS = 0.3  # ... or this much text and
MATCH_REFS = 0.8            # this many references
POSSIBLE_REFS, POSSIBLE_TEXT = 0.4, 0.2


def _h(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- content keys

def ref_key(r: dict) -> str:
    fam = norm((r.get("authors") or [{}])[0].get("family") or "") if r.get("authors") else ""
    title = [w for w in norm(r.get("title") or "").split() if len(w) > 2][:4]
    if fam and title:
        return fam + "|" + " ".join(title)
    if r.get("key"):  # LaTeX entry without a parsed title
        return "key|" + r["key"]
    return "raw|" + norm(r.get("raw") or "")[:60]


def _context_wo(c: dict) -> str:
    ctx = c.get("context") or ""
    for s in (c.get("raw"), c.get("segment")):
        if s:
            ctx = ctx.replace(s, " ")
    return norm(ctx)


def item_keys(cit: dict) -> tuple[dict, dict]:
    """id -> content key, for references and citations; repeated keys get an ordinal."""
    rk, ck, seen = {}, {}, {}
    for r in cit.get("references", []):
        k = ref_key(r)
        seen[k] = seen.get(k, 0) + 1
        rk[r["id"]] = k + (f"#{seen[k]}" if seen[k] > 1 else "")
    for c in cit.get("citations", []):
        k = "cite|" + _context_wo(c)[:240]
        seen[k] = seen.get(k, 0) + 1
        ck[c["id"]] = k + f"#{seen[k]}"
    return rk, ck


def strict_cite_key(c: dict) -> str:
    """For carrying over the agent's page judgements: the citation and its sentence unchanged."""
    return norm(c.get("raw") or "") + "|" + norm(c.get("segment") or "") + "|" + norm(c.get("context") or "")


# --------------------------------------------------------------------------- fingerprint and registry

def fingerprint(dd: Path) -> dict:
    cit = read_json(dd / "citations.json")
    doc = read_json(dd / "document.json")
    refs = sorted({_h(ref_key(r)) for r in cit.get("references", [])})
    words = norm(" ".join(b.get("text") or "" for b in doc.get("body", []))).split()
    text = set()
    for i in range(len(words) - 4):
        h = _h(" ".join(words[i:i + 5]))
        if int(h[:2], 16) % 4 == 0:  # a quarter sample keeps the registry small
            text.add(h[:10])
    return {"refs": refs, "text": sorted(text)}


def similarity(a: dict, b: dict) -> dict:
    def ov(x, y):
        x, y = set(x), set(y)
        return round(len(x & y) / min(len(x), len(y)), 3) if x and y else None
    return {"refs": ov(a.get("refs"), b.get("refs")) if min(len(a.get("refs", [])), len(b.get("refs", []))) >= 3 else None,
            "text": ov(a.get("text"), b.get("text")) if min(len(a.get("text", [])), len(b.get("text", []))) >= 20 else None}


def band(sim: dict) -> str:
    r, t = sim.get("refs"), sim.get("text")
    if r is None and t is None:
        return "none"
    r, t_ = r or 0.0, t or 0.0
    if t_ >= MATCH_TEXT or (r >= MATCH_REFS and t_ >= MATCH_TEXT_WITH_REFS):
        return "match"
    if r >= MATCH_REFS and t is None:  # too little body text to compare
        return "match"
    if r >= POSSIBLE_REFS or t_ >= POSSIBLE_TEXT:
        return "possible"
    return "none"


def _registry_path() -> Path:
    return home_dir() / "runs.json"


def load_registry() -> list:
    p = _registry_path()
    try:
        return read_json(p) if p.exists() else []
    except Exception:  # noqa: BLE001  (a damaged registry must not stop a run)
        return []


def register(out_dir: Path) -> None:
    import os

    if os.environ.get("LITCHECK_NO_REGISTER"):  # smoke test: don't remember test runs
        return
    dd = data_dir(out_dir)
    doc = read_json(dd / "document.json")
    entry = {"out": str(Path(out_dir).resolve()), "source": doc.get("source"),
             "time": datetime.now().isoformat(timespec="seconds"), **fingerprint(dd)}
    reg = [e for e in load_registry() if e.get("out") != entry["out"]] + [entry]
    write_json(_registry_path(), reg[-REGISTRY_KEEP:])


# --------------------------------------------------------------------------- history

def archive(out_dir: Path) -> Path | None:
    """Move the previous run's results to .data/history/<time>/ before a new run overwrites them."""
    dd = data_dir(out_dir)
    if not (dd / "citations.json").exists() or not (dd / "document.json").exists():
        return None
    stamp = datetime.fromtimestamp((dd / "citations.json").stat().st_mtime).strftime("%Y%m%d-%H%M%S")
    dst = dd / "history" / stamp
    n = 1
    while dst.exists():
        n += 1
        dst = dd / "history" / f"{stamp}-{n}"
    dst.mkdir(parents=True)
    for f in RESULT_FILES:
        if (dd / f).exists():
            shutil.move(str(dd / f), dst / f)
    old = sorted(p for p in (dd / "history").iterdir() if p.is_dir())
    for p in old[:-HISTORY_KEEP]:
        shutil.rmtree(p, ignore_errors=True)
    return dst


def latest_history(out_dir: Path) -> Path | None:
    h = data_dir(out_dir) / "history"
    runs = sorted(p for p in h.iterdir() if p.is_dir() and (p / "citations.json").exists()) if h.is_dir() else []
    return runs[-1] if runs else None


def resolve(path: str | Path, out_dir: Path | None = None) -> Path | None:
    """An earlier run's data folder from: an output folder, its .data folder or a history folder.
    For the current output folder itself: its latest history entry."""
    p = Path(path).resolve()
    if (p / "citations.json").exists() and (p / "document.json").exists():
        return p
    if out_dir is not None and p == Path(out_dir).resolve():
        return latest_history(p)
    d = data_dir(p)
    if (d / "citations.json").exists():
        return d
    if p.is_file():  # the earlier manuscript itself
        alt = p.parent / f"{p.stem}_litcheck"
        if (data_dir(alt) / "citations.json").exists():
            return data_dir(alt)
    return None


def _run_time(d: Path) -> str:
    t = datetime.fromtimestamp((d / "citations.json").stat().st_mtime)
    return f"{t.day} {t:%b %Y, %H:%M}"


# --------------------------------------------------------------------------- problems

def problems(d: Path) -> tuple[dict, set]:
    """Problems (errors and warnings, not 'check by hand') of a run, keyed by item content + check,
    and the checks that ran (match, verify, style:<style>, pages)."""
    import lc_annotate

    cit = read_json(d / "citations.json")
    rk, ck = item_keys(cit)
    refs = {r["id"]: r for r in cit["references"]}
    cits = {c["id"]: c for c in cit["citations"]}
    mt = read_json(d / "match.json")
    ver = read_json(d / "verify.json") if (d / "verify.json").exists() else None
    sty = read_json(d / "style.json") if (d / "style.json").exists() else None
    pg = read_json(d / "pages.json") if (d / "pages.json").exists() else {"checks": []}
    judg = read_json(d / "judgements.json") if (d / "judgements.json").exists() else {}
    ran = {"match", "pages"} | ({"verify"} if ver else set()) | ({"style:" + sty.get("style", "apa7")} if sty else set())
    out: dict[str, dict] = {}

    def label(kind, i):
        if kind == "reference":
            return lc_annotate._short_ref(refs[i])
        c = cits[i]
        return f"{c.get('raw') or c.get('key')} ({c['loc']})"

    def add(kind, i, check, code, msg, sev):
        if i not in (refs if kind == "reference" else cits):
            return
        key = (rk if kind == "reference" else ck)[i] + "|" + check + "|" + code
        n = 1
        while key + (f"~{n}" if n > 1 else "") in out:
            n += 1
        out[key + (f"~{n}" if n > 1 else "")] = {"item": label(kind, i), "kind": kind, "check": check,
                                                 "severity": sev, "message": msg}

    for f in mt["findings"]:
        if f["severity"] == "info":
            continue
        if f["type"] == "uncited_reference":
            for rid in f["reference_ids"]:
                add("reference", rid, "match", f["type"], "Not cited anywhere in the text.", f["severity"])
        else:
            for cid in f["citation_ids"][:1]:
                add("citation", cid, "match", f["type"], f["message"], f["severity"])
    for v in (ver or {}).get("results", []):
        vd = v["verdict"]
        if vd in lc_annotate.RED or vd in ("uncertain", "verified_with_issues"):
            add("reference", v["id"], "verify", vd, lc_annotate.VERDICT.get(vd, vd),
                "error" if vd in lc_annotate.RED else "warning")
    for f in (sty or {}).get("findings", []):
        chk = "style:" + sty.get("style", "apa7")
        if f.get("reference_id"):
            add("reference", f["reference_id"], chk, f.get("rule") or "style", f["message"], f["severity"])
        elif f.get("citation_id"):
            add("citation", f["citation_id"], chk, f.get("rule") or "style", f["message"], f["severity"])
    for pc in pg.get("checks", []):
        st, cid = pc.get("status"), pc.get("citation_id")
        if st in ("ok", "skipped", "manual_check_required"):
            continue
        if st == "needs_judgement":
            if (judg.get(cid) or {}).get("verdict") == "not_supported":
                add("citation", cid, "pages", "not_supported", "The cited page does not seem to support the claim.", "error")
            continue
        add("citation", cid, "pages", st, f"Page number {pc.get('pages_cited') or ''}: {pc.get('detail') or st}", "error")
    return out, ran


def compare(new: Path, old: Path) -> dict:
    """new, old: data folders. Returns fixed / still open / new problems, for the checks both runs made."""
    pn, rn = problems(new)
    po, ro = problems(old)
    common = rn & ro
    skipped = sorted((rn | ro) - common)
    pn = {k: v for k, v in pn.items() if v["check"] in common}
    po = {k: v for k, v in po.items() if v["check"] in common}
    return {"fixed": [po[k] for k in po if k not in pn],
            "open": [pn[k] for k in pn if k in po],
            "new": [pn[k] for k in pn if k not in po],
            "not_compared": skipped}


# --------------------------------------------------------------------------- carrying over the agent's work

def carry_over(new: Path, old: Path) -> dict:
    """Agent judgements and agent suggestions from an earlier run, for items that are unchanged."""
    cn, co = read_json(new / "citations.json"), read_json(old / "citations.json")
    stats = {"judgements": 0, "judgements_dropped": 0, "suggestions": 0, "suggestions_dropped": 0}
    oj = read_json(old / "judgements.json") if (old / "judgements.json").exists() else {}
    if oj:
        by_old = {c["id"]: c for c in co["citations"]}
        newk = {}
        for c in cn["citations"]:
            newk.setdefault(strict_cite_key(c), []).append(c["id"])
        pn = read_json(new / "pages.json") if (new / "pages.json").exists() else {"checks": []}
        po = read_json(old / "pages.json") if (old / "pages.json").exists() else {"checks": []}
        pages_new = {p["citation_id"]: p.get("pages_cited") for p in pn.get("checks", [])}
        pages_old = {p["citation_id"]: p.get("pages_cited") for p in po.get("checks", [])}
        nj = read_json(new / "judgements.json") if (new / "judgements.json").exists() else {}
        for cid, j in oj.items():
            c = by_old.get(cid)
            ids = newk.get(strict_cite_key(c), []) if c else []
            ids = [i for i in ids if pages_new.get(i) == pages_old.get(cid)]
            if len(ids) == 1 and ids[0] not in nj:
                nj[ids[0]] = j
                stats["judgements"] += 1
            else:
                stats["judgements_dropped"] += 1
        if nj:
            write_json(new / "judgements.json", nj)
    oa = read_json(old / "agent_suggestions.json") if (old / "agent_suggestions.json").exists() else []
    if oa:
        rko, cko = item_keys(co)
        rkn, ckn = item_keys(cn)
        inv = {("reference", k): i for i, k in rkn.items()} | {("citation", k): i for i, k in ckn.items()}
        text = {r["id"]: r.get("raw") or "" for r in cn["references"]} | {c["id"]: c.get("raw") or "" for c in cn["citations"]}
        keys_by_ref = {r["id"]: r.get("key") for r in cn["references"]}
        na = read_json(new / "agent_suggestions.json") if (new / "agent_suggestions.json").exists() else []
        for s in oa:
            tgt, oid = s.get("target"), s.get("id") or s.get("target_id")
            if tgt == "bib":
                okey = next((r.get("key") for r in co["references"] if r["id"] == oid), None)
                nid = next((i for i, k in keys_by_ref.items() if okey and k == okey), None)
                ok = nid is not None
            else:
                k = (rko if tgt == "reference" else cko).get(oid)
                nid = inv.get((tgt, k))
                ok = nid is not None and (s.get("find") or "") and text.get(nid, "").count(s["find"]) == 1
            if ok:
                s = dict(s)
                s.pop("id", None)
                s["target_id"] = nid
                na.append(s)
                stats["suggestions"] += 1
            else:
                stats["suggestions_dropped"] += 1
        if na:
            write_json(new / "agent_suggestions.json", na)
    return stats


# --------------------------------------------------------------------------- entry points

def candidates(out_dir: Path, prev: Path | None) -> list[dict]:
    """Earlier runs to compare with, most similar first: the previous run in this folder, and the latest run
    registered for every other output folder that still exists."""
    dd = data_dir(out_dir)
    fp = fingerprint(dd)
    me = str(Path(out_dir).resolve())
    out = []
    if prev is not None:
        out.append({"dir": prev, "same_folder": True, "fp": fingerprint(prev)})
    for e in load_registry():
        if e.get("out") == me:
            continue
        d = data_dir(e["out"])
        if (d / "citations.json").exists():
            out.append({"dir": d, "same_folder": False, "fp": e})
    for c in out:
        c["similarity"] = similarity(fp, c["fp"])
        c["band"] = band(c["similarity"])
        s = c["similarity"]
        c["score"] = (s.get("refs") or 0) + (s.get("text") or 0) + (0.05 if c["same_folder"] else 0)
    order = {"match": 0, "possible": 1, "none": 2}
    return sorted(out, key=lambda c: (order[c["band"]], -c["score"]))


def write_comparison(out_dir: Path, old: Path, how: str, sim: dict | None = None) -> dict:
    dd = data_dir(out_dir)
    res = compare(dd, old)
    old_doc = read_json(old / "document.json")
    cmp = {"status": "compared", "how": how, "baseline": str(old), "baseline_source": old_doc.get("source"),
           "baseline_time": _run_time(old), "similarity": sim, **res}
    write_json(dd / "compare.json", cmp)
    return cmp


def auto(out_dir: Path, prev: Path | None, with_path: str | None = None, log=print) -> dict:
    """Called by lc_run.py after the checks (before the annotated copy is written)."""
    dd = data_dir(out_dir)
    (dd / "compare.json").unlink(missing_ok=True)
    if with_path:
        old = resolve(with_path, out_dir)
        if old is None:
            log(f"   no earlier run found at {with_path}: not compared")
            return {"status": "none"}
        sim = similarity(fingerprint(dd), fingerprint(old))
        cmp = write_comparison(out_dir, old, "requested", sim)
    else:
        cands = candidates(out_dir, prev)
        best = cands[0] if cands else None
        if best is None or best["band"] == "none":
            if prev is not None:
                note = {"status": "different", "baseline": str(prev), "baseline_source": read_json(prev / "document.json").get("source"),
                        "baseline_time": _run_time(prev), "similarity": cands[0]["similarity"] if cands else None}
                write_json(dd / "compare.json", note)
                log("   the previous run in this folder was on a different document: not compared")
                return note
            return {"status": "none"}
        if best["band"] == "possible":
            note = {"status": "possible", "baseline": str(best["dir"]),
                    "baseline_source": read_json(best["dir"] / "document.json").get("source"),
                    "baseline_time": _run_time(best["dir"]), "similarity": best["similarity"]}
            write_json(dd / "compare.json", note)
            log(f"   may be a revision of {Path(note['baseline_source'] or '?').name} (checked {note['baseline_time']}); "
                "not compared automatically")
            return note
        old = best["dir"]
        cmp = write_comparison(out_dir, old, "automatic", best["similarity"])
    # The agent's earlier judgements and corrections are reused only for the user's own revision: an earlier run
    # in this output folder, of a manuscript in the same folder, or one the user named. A copy of the manuscript
    # elsewhere (a colleague's copy, a test folder) is compared, but starts without earlier agent work.
    new_src = read_json(dd / "document.json").get("source")
    same_place = (cmp["how"] == "requested" or Path(cmp["baseline"]).parent == dd / "history"
                  or (new_src and cmp.get("baseline_source")
                      and Path(new_src).resolve().parent == Path(cmp["baseline_source"]).resolve().parent))
    if same_place:
        cmp["carried_over"] = carry_over(dd, Path(cmp["baseline"]))
    else:
        cmp["carried_over"] = None
        cmp["not_carried_over"] = True
    write_json(dd / "compare.json", cmp)
    log(f"   compared with the run of {cmp['baseline_time']} on {Path(cmp['baseline_source'] or '?').name}: "
        f"{len(cmp['fixed'])} fixed, {len(cmp['open'])} still open, {len(cmp['new'])} new")
    return cmp


def summary_lines(cmp: dict | None, max_new: int = 8) -> list[str]:
    if not cmp:
        return []
    src = Path(cmp.get("baseline_source") or "?").name
    if cmp["status"] == "possible":
        s = cmp.get("similarity") or {}
        why = []
        if s.get("refs") is not None:
            why.append(f"{s['refs']:.0%} of the references shared")
        if s.get("text") is not None:
            why.append(f"{s['text']:.0%} of the text")
        return [f"Earlier run: this may be a revision of {src}, checked {cmp['baseline_time']} ({', '.join(why)}). "
                f"Not compared automatically. To compare: lc_compare.py OUT_DIR --with \"{cmp['baseline']}\""]
    if cmp["status"] == "different":
        return [f"Earlier run: the previous run in this folder ({src}, {cmp['baseline_time']}) was on a different "
                "document, so the results were not compared."]
    if cmp["status"] != "compared":
        return []
    L = [f"Compared with the run of {cmp['baseline_time']} on {src}: {len(cmp['fixed'])} problems fixed, "
         f"{len(cmp['open'])} still open, {len(cmp['new'])} new."]
    if cmp["new"]:
        L.append("New problems:")
        L += [f"- {p['item']}: {p['message']}" for p in cmp["new"][:max_new]]
        if len(cmp["new"]) > max_new:
            L.append(f"- … and {len(cmp['new']) - max_new} more.")
    nc = [c.replace("style:", "style check ") for c in cmp.get("not_compared", [])]
    if nc:
        L.append(f"Not compared (only one of the runs made it): {', '.join(nc)}.")
    if cmp.get("not_carried_over"):
        L.append("The earlier run was of a copy in another folder, so the agent's earlier judgements and corrections "
                 f"were not reused (to reuse them: lc_compare.py OUT_DIR --with \"{cmp['baseline']}\").")
    co = cmp.get("carried_over") or {}
    kept = co.get("judgements", 0) + co.get("suggestions", 0)
    dropped = co.get("judgements_dropped", 0) + co.get("suggestions_dropped", 0)
    if kept or dropped:
        L.append(f"Agent's earlier work: {kept} judgements/corrections kept for unchanged items"
                 + (f", {dropped} dropped because the text changed." if dropped else "."))
    return L


def report_section(cmp: dict | None) -> list[str]:
    if not cmp or cmp.get("status") != "compared":
        return []
    L = [f"## Changes since the earlier run\n\nCompared with the run of {cmp['baseline_time']} on "
         f"`{Path(cmp.get('baseline_source') or '?').name}`. Items are matched by their content, not by their numbers.\n"]
    for title, k in (("New problems", "new"), ("Still open", "open"), ("Fixed (no longer reported)", "fixed")):
        L.append(f"### {title}: {len(cmp[k])}\n")
        if cmp[k]:
            L.append("| | Item | Problem |\n|---|---|---|")
            L += [f"| {'🔴' if p['severity'] == 'error' else '🟡'} | {p['item'].replace('|', '/')} | "
                  f"{p['message'].replace('|', '/')} |" for p in cmp[k]]
            L.append("")
    if cmp.get("not_compared"):
        L.append(f"_Not compared, because only one of the runs made these checks: {', '.join(cmp['not_compared'])}._\n")
    return L


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", help="output folder of the new run")
    ap.add_argument("--with", dest="with_path", help="the earlier run: its output folder, a .data/history/<time> "
                                                     "folder, or the earlier manuscript; default: the previous run in OUT_DIR")
    ap.add_argument("--list", action="store_true", help="list earlier runs and their similarity, compare nothing")
    a = ap.parse_args(argv)
    out = Path(a.out_dir)
    dd = data_dir(out)
    if not (dd / "citations.json").exists():
        print(f"No results in {out}")
        return 2
    if a.list:
        for c in candidates(out, latest_history(out))[:10]:
            print(f"{c['band']:9} refs={c['similarity']['refs']} text={c['similarity']['text']}  {c['dir']}")
        return 0
    cmp = auto(out, latest_history(out), a.with_path or str(out))
    if cmp.get("status") == "compared":
        import lc_annotate
        import lc_report

        lc_annotate.annotate(out, log=lambda *x: None)  # carried-over judgements and corrections
        (dd / "summary.txt").write_text(lc_report.brief(out))
        print("\n".join(summary_lines(cmp, max_new=50)))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
