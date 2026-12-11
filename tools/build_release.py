"""Build the release package of the skill: dist/literature-check.zip.

The zip holds one folder, literature-check/, with SKILL.md at its top, as skill uploads (Claude.ai and other
web-based agents) expect. It leaves out what only development needs, so that the package stays small:
  - the test suite and the 25 test papers (tests/papers, about 35 MB of PDFs)
  - tools/, .git, caches, config/ (the user's API key), trial outputs
It keeps the onboarding smoke test with the two small files it runs on (one published PDF, 0.3 MB, and one
Word manuscript), plus the CC BY attribution for them.

Usage: python3 tools/build_release.py [--out dist/literature-check.zip]
"""
from __future__ import annotations

import argparse
import fnmatch
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "literature-check"
SMOKE_FILES = [  # what tests/smoke_test.py needs
    "tests/smoke_test.py",
    "tests/papers/chen16bea/case.json", "tests/papers/chen16bea/original.pdf",
    "tests/papers/bear24/case.json", "tests/papers/bear24/manuscript.docx",
]
INCLUDE_DIRS = ["scripts", "references"]
INCLUDE_FILES = ["SKILL.md", "README.md", "LICENSE", "VERSION", "CHANGELOG.md"]
EXCLUDE = ["*/__pycache__/*", "*.pyc", "*.litcheck.*", "config/*", ".*"]
MAX_MB = 10  # keep well below the upload limits of web-based agents

ATTRIBUTION = """# Test files in this package

The release package keeps only the two files the onboarding smoke test runs on (`tests/smoke_test.py`).
The full test suite, with 25 published papers, is in the repository.

- `chen16bea/original.pdf`: Chen, X., & Meurers, D. (2016). Characterizing Text Difficulty with Word Frequencies.
  *Proceedings of the 11th Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2016)*,
  84–94. https://doi.org/10.18653/v1/W16-0509. ACL Anthology, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Redistributed unchanged.
- `bear24/manuscript.docx`: adapted from Bear, E., Chen, X., Verratti Souto, D., Ribeiro-Flucht, L., Rudzewitz, B.,
  & Meurers, D. (2024). Designing a task-based conversational agent for EFL in German schools: Student needs,
  actions, and perceptions. *System, 126*, 103460. https://doi.org/10.1016/j.system.2024.103460. CC BY 4.0.
  Text re-extracted, with deliberate errors planted in citations and references: test material, not the
  authors' version; do not cite it. Cite the original.
"""


def files() -> list[Path]:
    out = [ROOT / f for f in INCLUDE_FILES]
    for d in INCLUDE_DIRS:
        out += sorted(p for p in (ROOT / d).rglob("*") if p.is_file())
    out += [ROOT / f for f in SMOKE_FILES]
    keep = []
    for p in out:
        rel = p.relative_to(ROOT).as_posix()
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("/" + rel, pat) for pat in EXCLUDE):
            continue
        if not p.exists():
            raise SystemExit(f"missing file for the package: {rel}")
        keep.append(p)
    return keep


def build(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files():
            z.write(p, f"{NAME}/{p.relative_to(ROOT).as_posix()}")
        z.writestr(f"{NAME}/tests/papers/README.md", ATTRIBUTION)
    mb = dest.stat().st_size / 1e6
    if mb > MAX_MB:
        raise SystemExit(f"{dest} is {mb:.1f} MB, more than {MAX_MB} MB: check what was included")
    return dest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "dist" / f"{NAME}.zip"))
    a = ap.parse_args(argv)
    p = build(Path(a.out))
    version = (ROOT / "VERSION").read_text().strip()
    with zipfile.ZipFile(p) as z:
        n = len(z.namelist())
    print(f"{p} (version {version}, {n} files, {p.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
