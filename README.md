# literature-check

An agent skill that checks a manuscript's citations and reference list before submission. See `SKILL.md` for what it does and how the agent runs it.

## What it does

**Input.** A manuscript in one of these formats:
- Word (`.docx`)
- LaTeX (`.tex`, with its `.bib` file or `\bibitem` list)
- PDF, including scanned PDFs, which are read with OCR
- Markdown or plain text

Optional: a folder of PDFs of the cited works, for page-number checks.

**The work.** The scripts do all the checking, without an LLM:
1. **Citations ↔ reference list.** Every in-text citation must have a reference entry, and every entry must be cited. Near misses are suggested, e.g. a misspelt name or a wrong year.
2. **Do the references exist?** Each entry is looked up in OpenAlex, then Crossref and doi.org. This catches fabricated or AI-hallucinated references, wrong DOIs, wrong authors and title typos.
3. **Style.** Rules are checked automatically for APA 7, IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date. For other styles, the agent reviews the entries.
4. **Page numbers.** Cited pages are checked against the work's page range and, when the full text is available, against the quoted text. Pages that can't be checked are listed for you to check by hand.

The agent then handles what needs judgement, such as whether a cited page supports a paraphrase.

**Output.**
- **An annotated copy of your manuscript** (`<name>.litcheck.docx`, `.tex`, `.pdf` or `.md`). Your original file is not changed. Every citation and reference entry gets a note:
  - "Check passed"
  - or a highlight and a comment that says what is wrong
- **A brief summary** from the agent.
- **A detailed report** (Word, Markdown, LaTeX, HTML or PDF) if you ask for it.

### Example

One of the test manuscripts has problems planted in it. The run ends with this summary (shortened):

```
Literature check of manuscript.docx: 134 in-text citations, 66 reference entries (author-date citations).
Citations: 111 passed, 5 problems, 12 to check, 6 to check by hand.
Reference entries: 26 passed, 22 problems, 14 to check, 4 to check by hand.
Most important problems:
- Reference may be fabricated or wrong – Delacroix & Hartmann (2020): The DOI does not exist.
- Reference may be fabricated or wrong – Ellis (2017): The DOI does not exist. The described work exists
  with DOI 10.1017/s0261444817000179: the reference has the wrong DOI.
- Reference may be fabricated or wrong – Hoffmann (1996): A work with this title exists, but with different authors.
- No reference entry for (Norirs, 2009, p. 581) (para 23) – Did you mean: R48 (Norris, 2009) - spelling?
- Page problem in (Fryer & Carpenter, 2006, p. 39) (para 20): Cited page(s) 39 outside the work's pages 8–14.
Also: 26 items to check (style, et al., weak database matches, …); 8 page numbers to check by hand (no full text).
```

In the annotated Word copy:
- **"(Norirs, 2009, p. 581)"** is highlighted red, with the comment: *❌ Problem: No reference entry for 'Norirs, 2009'. Did you mean: Norris (2009) – spelling?*
- **A correct citation** gets the comment: *✅ Check passed: Matches the reference entry Skehan (1998).*

All of the checking runs locally. The only data sent out is reference metadata (titles, authors, DOIs) to the public literature databases.

## Install

Clone the repository into your agent harness's skills folder. For Claude Code:

```bash
git clone <repository-url> ~/.claude/skills/literature-check
```

Other harnesses (Codex, OpenCode, …) have their own skills folder; check their documentation. To use one copy in several harnesses, clone it once and symlink it into each skills folder.

Python 3.10+ is needed. Optional packages for PDF and OCR input are installed during onboarding, with your consent.

## Updates

Each time the skill starts, onboarding checks (at most once a day) whether a newer version has been published. If there is one, the agent tells you what changed (from `CHANGELOG.md`) and asks before updating. To update by hand:

```bash
git -C ~/.claude/skills/literature-check pull --ff-only
```

Your OpenAlex API key lives in `config/`, which git ignores, so updates never touch it.

## Tests

On first use, onboarding runs a smoke test of about 10 seconds: the real pipeline on one published PDF and one Word manuscript, plus two live database lookups (`tests/smoke_test.py`).

The whole test suite is for development. It covers each feature and runs end-to-end tests on 25 published CC BY papers with planted problems:

```bash
python3 tests/run_tests.py            # offline
python3 tests/run_tests.py --live     # plus live database tests (about $0.003 of the free OpenAlex allowance)
python3 scripts/lc_onboard.py --full --test-suite   # onboarding with the whole suite instead of the smoke test
```

## Licence

The code is under the [MIT licence](LICENSE). The test papers in `tests/papers/` are published papers under their own CC BY 4.0 licences; see `tests/papers/README.md` for attribution.
