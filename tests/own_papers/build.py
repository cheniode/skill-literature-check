"""Build test manuscripts from the user's own published papers.

The papers are NOT copied into the skill: they are read from `papers_dir` (config.json, or the
LITCHECK_OWN_PAPERS environment variable) when the tests run. A case either checks the published
PDF as it is ("baseline") or derives a DOCX/Markdown manuscript from the PDF's text and applies a list
of edits that plant known problems ("edited").
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "scripts"))
sys.path.insert(0, str(HERE.parent))

from lc_convert import convert  # noqa: E402


def papers_dir() -> Path | None:
    p = os.environ.get("LITCHECK_OWN_PAPERS")
    if not p:
        cfg = HERE / "config.json"
        if cfg.exists():
            p = json.loads(cfg.read_text()).get("papers_dir")
    if p and Path(p).is_dir():
        return Path(p)
    return None


def load_cases() -> list[dict]:
    return json.loads((HERE / "cases.json").read_text())["cases"]


class EditError(Exception):
    pass


def _replace(text: str, old: str, new: str, count) -> tuple[str, int]:
    n = text.count(old)
    if count == "all":
        return text.replace(old, new), n
    return text.replace(old, new, 1), min(n, 1)


def apply_edits(body: list[str], refs: list[str], edits: list[dict]) -> tuple[list[str], list[str]]:
    body, refs = list(body), list(refs)
    for e in edits:
        op = e["op"]
        if op == "replace_in_body":
            hits = 0
            for i, t in enumerate(body):
                if e["old"] in t:
                    body[i], n = _replace(t, e["old"], e["new"], e.get("count", 1))
                    hits += n
                    if e.get("count", 1) != "all":
                        break
            if not hits:
                raise EditError(f"replace_in_body: text not found: {e['old']!r}")
        elif op == "append_to_body":
            i = next((i for i, t in enumerate(body) if e["para_contains"] in t), None)
            if i is None:
                raise EditError(f"append_to_body: paragraph not found: {e['para_contains']!r}")
            body[i] = body[i].rstrip() + " " + e["text"].strip()
        elif op in ("replace_in_ref", "drop_ref"):
            i = next((i for i, r in enumerate(refs) if e["ref_contains"] in r), None)
            if i is None:
                raise EditError(f"{op}: reference not found: {e['ref_contains']!r}")
            if op == "drop_ref":
                refs.pop(i)
            else:
                if e["old"] not in refs[i]:
                    raise EditError(f"replace_in_ref: {e['old']!r} not in {refs[i][:80]!r}")
                refs[i] = refs[i].replace(e["old"], e["new"], 1)
        elif op == "add_ref":
            key = e["text"].lower()
            i = next((i for i, r in enumerate(refs) if r.lower() > key), len(refs))
            refs.insert(i, e["text"])
        else:
            raise EditError(f"unknown edit op {op}")
    return body, refs


def build_manuscript(case: dict, out_dir: Path) -> Path:
    """Derive an edited manuscript (docx or md) from the paper's PDF text."""
    from fixturegen import make_docx

    src = papers_dir() / case["paper"]
    doc = convert(src, allow_ocr=False)
    body = [b["text"] for b in doc["body"]]
    refs = [r["raw"] for r in doc["references"]]
    body, refs = apply_edits(body, refs, case.get("edits", []))
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"\W+", "_", case["id"])
    if case["format"] == "docx":
        paras = [("Heading1", [("Manuscript", False)])] + body + [("Heading1", [("References", False)])]
        paras += [("Bibliography", [(r, False)]) for r in refs]
        return make_docx(out_dir / f"{stem}.docx", paras)
    if case["format"] == "md":
        text = "# Manuscript\n\n" + "\n\n".join(body) + "\n\n## References\n\n" + "\n\n".join(refs) + "\n"
        p = out_dir / f"{stem}.md"
        p.write_text(text)
        return p
    raise ValueError(case["format"])


def fulltext_dir(case: dict, out_dir: Path) -> Path | None:
    names = case.get("fulltext") or []
    if not names:
        return None
    d = out_dir / "fulltext"
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        link = d / n
        if not link.exists():
            os.symlink(papers_dir() / n, link)
    return d
