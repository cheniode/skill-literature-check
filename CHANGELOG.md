# Changelog

Newest first. Each release bumps `VERSION`. Users are told about updates during onboarding (Step 0).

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
