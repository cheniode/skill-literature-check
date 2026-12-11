# literature-check

An agent skill that checks a manuscript's citations and reference list before submission. See `SKILL.md` for what it does and how the agent runs it.

## What it does

**Input.** A manuscript in one of these formats:
- Word (`.docx`) or OpenDocument (`.odt`, e.g. from LibreOffice Writer)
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
- **An annotated copy of your manuscript** (`<name>.litcheck.docx`, `.odt`, `.tex`, `.pdf` or `.md`, the same format as yours; `.odt` copies need LibreOffice installed, otherwise you get a Word copy). Your original file is not changed. Every citation and reference entry gets a note:
  - "Check passed"
  - or a highlight and a comment that says what is wrong
  - and, where the right text is known, a **suggested correction** you can accept or reject: tracked changes in Word and OpenDocument, `\lcrepl{new}{old}` markup in LaTeX (plus a corrected `.bib` copy), CriticMarkup in Markdown. Corrections come only from a source: the database record (e.g. a wrong or missing DOI), an unambiguous style rule (e.g. an en dash in page ranges), or your own reference list (e.g. a misspelt name in a citation).
- **For a PDF manuscript**, on request: a Word version of its text with the comments and the corrections as tracked changes.
- **A brief summary** from the agent.
- **On a re-run after you revise the manuscript**: what you fixed, what is still open and what is new. The skill recognises the earlier version by its content, also under a new file name; if it isn't sure, the agent asks you.
- **A detailed report** (Word, OpenDocument, Markdown, LaTeX, HTML or PDF) if you ask for it.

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
- **"(Norirs, 2009, p. 581)"** is highlighted red, with the comment: *❌ Problem: No reference entry for 'Norirs, 2009'. Did you mean: Norris (2009) – spelling?*, and "Norirs" → "Norris" as a tracked change.
- **The wrong DOI of Ellis (2017)** is corrected as a tracked change (…0197 → …0179), with the database record as the source.
- **A correct citation** gets the comment: *✅ Check passed: Matches the reference entry Skehan (1998).*

All of the checking runs locally. The only data sent out is reference metadata (titles, authors, DOIs) to the public literature databases.

## Does it help?

In a blind test on four manuscripts with planted problems, agents with and without the skill both found every
citation-list mismatch and fabricated reference they were asked about. With the skill they also found the other
planted problems (wrong DOIs, titles, authors, page numbers: 19–22 of 22 vs 15–16 without) and more real errors in
the published papers, with no false alarms. Details: [docs/evaluation.md](docs/evaluation.md).

## Install

### In a web chat (Claude.ai, ChatGPT and other web-based agents)

Each release comes as a ready-made skill package, `literature-check.zip` (under 1 MB; the test papers are left out). The newest one is always at:

https://github.com/cheniode/skill-literature-check/releases/latest/download/literature-check.zip

1. Download the zip, or ask the agent to fetch it for you: *"Download the literature-check skill package from https://github.com/cheniode/skill-literature-check/releases/latest/download/literature-check.zip and give me the file."*
2. Upload it where the app installs skills. In Claude.ai: **Settings → Capabilities → Skills → Upload skill**. In other apps, use their option for adding skills or plugins (the menus change over time; see the app's help).
3. Allow the agent's code sandbox to reach `api.openalex.org`, `api.crossref.org` and `doi.org` (in Claude.ai: the network settings under Capabilities). Without them, the references can't be checked against the databases; everything else still works.

**For AI agents** asked to install this skill for a user in a web chat:
1. Download `https://github.com/cheniode/skill-literature-check/releases/latest/download/literature-check.zip`. Do not build your own zip from the repository: the release package is the tested one, and the repository is too large to upload.
2. Check that it is a zip with `literature-check/SKILL.md` inside, then give the file to the user (as a download or attachment).
3. Tell the user how to upload it in their app (Claude.ai: Settings → Capabilities → Skills → Upload skill). If you can't download files, give the user the link instead.

### In a coding agent (Claude Code, Codex, OpenCode, …)

Clone the repository into your agent harness's skills folder. For Claude Code:

```bash
git clone https://github.com/cheniode/skill-literature-check.git ~/.claude/skills/literature-check
```

Other harnesses have their own skills folder; check their documentation. To use one copy in several harnesses, clone it once and symlink it into each skills folder. You can also unpack the release zip there.

Python 3.9+ is needed. Optional packages for PDF and OCR input are installed during onboarding, with your consent.

## Updates

Each time the skill starts, onboarding checks (at most once a day) whether a newer version has been published. If there is one, the agent tells you what changed and asks before updating.
- **Git install**: the agent runs `git pull` for you, or update by hand: `git -C ~/.claude/skills/literature-check pull --ff-only`.
- **Release zip**: the agent gives you the new package (the link above); upload or unpack it in place of the old one.

Your OpenAlex API key lives in `config/`, which git ignores and the release package doesn't contain, so updates never touch it.

## Releases (for maintainers)

1. Bump `VERSION` and add a section to `CHANGELOG.md`.
2. Commit, tag and push the branch, then the tag on its own: `git tag v$(cat VERSION) && git push origin main && git push origin v$(cat VERSION)`. (GitHub starts no workflow when more than three tags are pushed at once.) A release can also be started by hand: **Actions → release → Run workflow**.
3. The GitHub workflow (`.github/workflows/release.yml`) runs the tests, builds `dist/literature-check.zip` with `tools/build_release.py` and publishes the release with the changelog section as notes.

To build the package locally: `python3 tools/build_release.py`. It contains the skill, its documentation and the onboarding smoke test with its two small files (one published PDF and one Word manuscript), but not the full test suite and its 25 papers.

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
