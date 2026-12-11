# Changelog

Newest first. Each release bumps `VERSION`. Users are told about updates during onboarding (Step 0).

## 1.5.1 (2026-12-12)

Fixes for problems found in the evaluation with and without the skill ([docs/evaluation.md](docs/evaluation.md)):
- No more volume/issue "corrections" like 5 → "05"; "Journal, 1–21" is read as pages, not volume 1.
- A review of a book is never taken as the book: no DOI "correction" to the review's DOI.
- A DOI broken by a space is replaced in full; no period suggested after URLs without "http" or broken by a space.
- "Ruiz and colleagues (2019)" is recognised as a citation.
- Author order is compared with the database record. Differences in author order, authors, journal or volume are
  warnings now, not minor differences.
- Earlier agent work (judgements, corrections) is reused only for a revision in the same folder or when the user
  names the earlier run; a copy elsewhere is compared but starts fresh.
- SKILL.md: agents leave the OpenAlex key file to the scripts and don't read it themselves.
- [docs/evaluation.md](docs/evaluation.md): agents with and without the skill (Claude Code with Opus 5.5, OpenCode
  with DeepSeek-V4.1-Flash), scored blind against planted problems.

## 1.5.0 (2026-12-11)

- Re-runs are compared with the earlier run of the same manuscript: problems fixed, still open and new. The earlier run is found by content (reference list and text), also when the revision has a new file name; uncertain cases are left for the agent to ask (`lc_compare.py --with`). Thresholds tuned on the 25 test papers.
- Earlier results are kept in `.data/history/` (last 5) instead of being overwritten.
- The agent's page judgements and suggested corrections are carried over only for unchanged items; before, they stayed in the folder and could land on the wrong, renumbered citation.

## 1.4.0 (2026-12-11)

- OpenDocument text (`.odt`) input. With LibreOffice installed, the annotated copy is `.odt` with comments and tracked changes, and the report can be `.odt` too. Without LibreOffice, the `.odt` is read directly and checked in full; the annotated copy is then Word.

## 1.3.0 (2026-12-11)

- Suggested corrections in the annotated copy, to accept or reject: Word tracked changes, `\lcrepl{new}{old}` in LaTeX with field changes in the annotated `.bib`, CriticMarkup in Markdown. Only from a source: the database record (wrong or missing DOI; volume and issue when the year agrees), unambiguous style rules, or the reference list (misspelt names, wrong years and keys in citations, 'et al.' misuse). Year and page differences from the databases stay comments.
- PDF manuscripts: `--docx` writes a Word version of the text with comments and tracked changes.
- The agent can add checked corrections of its own (`.data/agent_suggestions.json`).
- Release package `literature-check.zip` (0.4 MB, without the test papers) for web-based agents such as Claude.ai; built by `tools/build_release.py` and published by a GitHub workflow for each version tag. Installs from the zip check the latest GitHub release for updates.
- MIT licence.

## 1.2.0 (2026-12-11)

- The output folder `<name>_litcheck/` now holds only what the user needs: the annotated copy and any report they asked for. The JSON results and `summary.txt` are in its hidden subfolder `.data/`. Output folders from earlier versions can still be read.
- Onboarding warns when pypdf is missing (`pdf_annotate`): without it, PDF manuscripts get no annotated copy. Previously this went unnoticed when `pdftotext` was installed.

## 1.1.0 (2026-12-11)

- Automatic style rules for IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date (`--style ieee|vancouver|acl|lncs|chicago`; common names such as "Chicago author-date" or "EMNLP" work too), including in-text checks and the LaTeX bibliography style.
- The run notes when the reference entries look like a different style from the one requested.
- Better reading of IEEE, Chicago and LNCS entries (also improves the database lookups); Vancouver citations written as "(1)".
- Onboarding runs a short smoke test (the real pipeline on one PDF and one Word manuscript, two live lookups, about 10 seconds) instead of the whole test suite. The suite is for development: `lc_onboard.py --full --test-suite`.
- Fix: highlights in annotated Markdown copies ended early when an entry contained *italics*.

## 1.0.0 (2026-12-11)

- First release: citation ↔ reference matching, reference verification (OpenAlex → Crossref → doi.org), APA 7 rules, page-number checks, Word / LaTeX / PDF (incl. OCR) / Markdown input.
- Annotated copy of the manuscript (`<name>.litcheck.<ext>`) with a note on every citation and reference entry.
- Brief summary by default; the detailed report is offered on request.
- Tests on 25 published CC BY papers.
