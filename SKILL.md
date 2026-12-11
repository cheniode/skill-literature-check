---
name: literature-check
description: Check a manuscript's citations and reference list before submission. Verifies that every in-text citation has a reference entry and every entry is cited, checks every reference against literature databases (OpenAlex first, then Crossref and doi.org) to catch fabricated, AI-hallucinated or mis-described references, checks reference formatting against the required style (rule-based APA 7, IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date; other styles reviewed by the agent), and checks the page numbers given in citations against the full text, listing the ones the user must check by hand when no full text is available. Works with Word (.docx), OpenDocument (.odt), LaTeX (.tex + .bib), PDF (including scanned PDFs via an OCR model) and Markdown. Use whenever someone wants to check, audit, proofread or verify references, citations, a bibliography or reference list, or to find fake, missing, uncited or wrongly formatted references, even if they only mention one of these checks.
license: MIT (see LICENSE; the test papers in tests/papers are CC BY 4.0)
---

# Literature check

Scripts are in `scripts/` and tests in `tests/`, inside this skill's folder. Below, `SKILL_DIR` means the absolute path of the folder that contains this file. Run everything with `python3` (3.9+). The core code uses only the standard library. PDF and OCR support use optional packages. End-to-end tests on 25 published CC BY papers with planted problems are frozen in `tests/papers/` (see its README for attribution). Further optional tests (`tests/own_papers/`) run only when `tests/own_papers/config.json` names a local folder of PDFs; those papers are never copied into the skill.

The workflow has five steps. **Never skip step 0**, and never drop a check silently: anything that could not be checked automatically must reach the user as a manual to-do.

## Step 0: Onboarding (every time the skill is activated)

This step checks that the current harness can run the skill. Harnesses include Claude Code, Claude.ai with code execution, the API with sandboxed tools, Codex, Cursor and others.

1. **Can you execute code?** If this harness cannot run shell commands or Python, stop and tell the user:
   > This skill needs to run Python code and to reach api.openalex.org. Neither is available here. I can read the manuscript and point out obvious citation/reference mismatches, but I **cannot** verify that references exist, and I can't check page numbers reliably.
   >
   > **Recommended:** for the full check, use an agent harness that can run code and access the internet, such as Claude Code, Codex CLI, OpenCode or DeepSeek's coding agent, and start the check again there.
   >
   > Or should I continue here in limited mode?

   Continue only if the user agrees. In limited mode, label every finding as unverified.
2. Run the onboarding script. If you already know the manuscript, count its reference entries roughly and pass the number:
   ```bash
   python3 SKILL_DIR/scripts/lc_onboard.py --json --expected-refs <N>
   ```
   The first run, and any run after the environment changes or 30 days pass, does a **full** check:
   - Python version and a writable state folder
   - network access to OpenAlex, Crossref and doi.org
   - the OpenAlex budget and API key
   - PDF text extraction and the OCR model
   - a **smoke test**, which takes a few seconds: the real pipeline runs once on a published PDF and once on a Word manuscript, and two real references are looked up live (one free DOI lookup, one title search costing $0.001)

   Later runs do a quick check of the network, key and budget only, plus a daily check for a newer version of the skill. Use `--full` to force a full check. The whole test suite (`tests/run_tests.py`, about a minute) is for development; run it only when the user asks, or when the smoke test fails and you need to find out which feature is affected: `--full --test-suite`. If the state folder is not writable, which happens in some sandboxes, set `LITCHECK_HOME=<a writable folder>` for all commands.
3. Read the JSON and act on it:
   - **`status: ok`**: tell the user in one line that the environment is ready, then continue.
   - **`status: warn` or `fail`**: before going on, show the user a short list of the problems and what each one means for the results. Take the `impact` field of each check whose status is not `pass`. For example:
     - a missing OCR model means scanned PDFs can't be read
     - a failed live smoke test means the database verification may be unreliable
     - an unreachable network means references cannot be verified

     Then **ask whether to continue**. Do not continue without confirmation when `status` is `fail`, or when any `tests:*` check failed (as opposed to skipped).
   - **`needs_api_key: true`**: the free OpenAlex allowance without a key ($0.10/day, about 100 title searches) will not cover this manuscript. A free key raises it to $1/day. Nothing is billed either way: the "cost" is drawn from a free daily allowance, and paying only starts if the user buys prepaid credit. Handle the key in this order:
     1. **Offer to request a key on the user's behalf.** Explain that this sends their email address to OpenAlex, which then emails them an activation link. Ask for their consent and their email address, and never guess or reuse an address from elsewhere. If they agree, run `python3 SKILL_DIR/scripts/lc_onboard.py --request-key <email>`. Tell them to click the link titled "Activate your OpenAlex API key" (valid 7 days); the key works from then on, with no further step.
     2. **If they decline, or the request fails**, run `python3 SKILL_DIR/scripts/lc_onboard.py --key-help`. It creates the key file `SKILL_DIR/config/openalex.json` with an empty `api_key` and prints the steps. Show the user those steps, with the file's full path:
        1. Go to https://openalex.org and sign up, or log in.
        2. Confirm the email address.
        3. Open https://openalex.org/settings/api (Settings → API key) and click Copy.
        4. Open the key file in an editor, paste the key between the quotes of `"api_key"`, and save.
        5. Tell the agent when it's done.

        **Do not ask the user to paste the key into the chat.** When they say they're done, run `python3 SKILL_DIR/scripts/lc_onboard.py --check-key`, which validates the key without printing it. If they paste the key into the chat anyway, store it with `--set-key <KEY>`, and suggest they revoke and replace it if the chat is logged or shared.
     3. **If they want neither**, continue without a key. Searches beyond the allowance fall back to Crossref, and anything not checked is marked *skipped* in the report.

     Request answers that need explaining (the script prints the guidance):
     - *agent_key_exists*: the account already has an assistant-requested key. OpenAlex shows that key only to the assistant that asked for it; the user sees just its last 4 characters in Settings, so it cannot be recovered. Either the user revokes it at openalex.org/settings/api and you request again, or the user copies their own account key from the same page into the key file.
     - *activation_pending*: a key is already waiting for the user to click the emailed link. OpenAlex resends the email at most once a day.
     - *429*: too many requests today. Use the manual route.

     **Where the key is stored**: `SKILL_DIR/config/openalex.json`, with file mode 600, inside a folder whose `.gitignore` excludes everything. If the skill folder is read-only, the key goes to `$LITCHECK_HOME/config.json` instead. An `OPENALEX_API_KEY` environment variable takes precedence over both. Never echo the key in chat, and remind the user not to share or commit the skill folder's `config/` directory. Don't open or read the key file yourself, not even in your own scripts: the skill's scripts use the key, and your own extra lookups (Step 3) go without it.
   - **Missing PDF/OCR packages** (`pdf_text`, `pdf_annotate` or `ocr` warnings): this only matters for PDF input or full-text page checks. Without pypdf (`pdf_annotate`), PDF manuscripts get no annotated copy. Ask the user before installing anything, then run `python3 SKILL_DIR/scripts/lc_onboard.py --install-deps`. It installs pypdf, rapidocr and onnxruntime, into a private venv if the system Python is locked, and then re-runs the full check.
   - **`update.behind` > 0** (check `skill_update`): a newer version of the skill has been published. Tell the user in one or two lines: the installed and the latest version, and the main points of `update.changes`. Ask whether to update now. If they agree, run the command in the check's `impact` (`git -C SKILL_DIR pull --ff-only`), then re-run onboarding, which does a full check with the new version. If `update.local_changes` is true, warn that the skill folder has local edits, and never discard them (no `reset`, no `stash` without asking). If they decline, continue with the installed version. An available update is not a problem and does not need confirmation to continue. The check runs at most once a day; `--check-update` forces it.
     For a skill installed from the **release package** (no git; `update.download` is set), the check compares with the latest GitHub release instead. To update, the user installs the new package the same way as the old one: give them the link in `update.download`, or download the zip and hand it to them as a file if you can, then tell them to upload or install it in place of the old version.
   - **No network to the databases**: tell the user which hosts must be allowed: `api.openalex.org`, `api.crossref.org`, `doi.org`, plus publisher sites for open-access PDFs.

## Step 1: Gather inputs

Ask only for what you don't already know:
- **The manuscript file**: .docx, .odt, .tex (with its .bib in the same folder), .pdf, .md or .txt. Legacy .doc files must be saved as .docx or .odt first.
- **The required citation style.** If the user doesn't say, assume APA 7 and say so. Automatic rules exist for APA 7, IEEE, Vancouver (NLM/ICMJE), ACL, Springer LNCS and Chicago author-date; pass the name with `--style` (common names work, e.g. "Chicago author-date", "springer lncs", "EMNLP"). If the run prints a NOTE that the entries look like another style, ask the user which one is required. For any other style, see step 3.
- **For page-number checks**:
  - a folder of PDFs of the cited works, if the user has one (`--fulltext-dir`)
  - whether open-access PDFs may be downloaded automatically (`--download-oa`). This is free, but publishers sometimes block it.

## Step 2: Run the check

```bash
python3 SKILL_DIR/scripts/lc_run.py <manuscript> [--style apa7|ieee|vancouver|acl|lncs|chicago|<other>] [--fulltext-dir <dir>] [--download-oa] [--out-dir <dir>]
```
The script writes `<manuscript-name>_litcheck/` next to the manuscript, or to `--out-dir`. That folder is for the user: it holds only the annotated copy and any report they ask for. The work files are in its hidden subfolder `.data/` (`<out-dir>/.data/`): `summary.txt` and the JSON results (document, citations, match, verify, style, pages). Below, `citations.json`, `verify.json` etc. mean the files in `.data/`. Don't point the user to these files; tell them what they say.

**Annotated copy.** The run also writes a copy of the manuscript with a note on every in-text citation and reference entry, in the manuscript's own format: `<name>.litcheck.docx|odt|tex|md|pdf` in the output folder. The original is never changed. Passed items get a "Check passed" note and no highlight. Problems are highlighted (red: problem, yellow: please check, blue: check by hand), and the note lists each issue. Word: real Word comments. OpenDocument (.odt): real comments too, via LibreOffice (see below). LaTeX: `% LITCHECK LCn` comment lines in the source, problems coloured and numbered `[LCn]` in the PDF, with a notes list at the end; `.bib` files get an annotated copy. Markdown: `<mark>` plus footnotes. PDF: highlight annotations with pop-up notes (needs pypdf). Use `--no-annotate` to skip it.

**Suggested corrections.** Where the correct text is known from a source, the annotated copy also carries the correction, which the user can accept or reject:
- **Word**: real tracked changes by "Literature check", next to the comments.
- **LaTeX**: `\lcrepl{new}{old}`, `\lcins{new}`, `\lcdel{old}` in the `.tex` copy (old struck through in red, new underlined in green; macros defined in the added preamble block). Changes to `.bib` entries are made in the annotated `.bib` copy, with the old value in a `% LITCHECK suggested change` comment above the entry.
- **OpenDocument (.odt)**: comments and tracked changes in `<name>.litcheck.odt`, which opens in LibreOffice. This needs LibreOffice (`soffice`) installed: the skill converts the .odt to Word, annotates it, and converts it back. Without LibreOffice, the .odt is still read and checked in full, but the annotated copy is Word (.docx) with the text only (formatting not kept); tell the user so.
- **Markdown**: CriticMarkup (`{~~old~>new~~}`, `{++new++}`, `{--old--}`).
- **PDF**: a PDF can't hold tracked changes. The corrections are listed in the notes. For tracked changes, the agent can write a **Word version** of the PDF's text: `python3 SKILL_DIR/scripts/lc_annotate.py <out-dir> --docx` (or `lc_run.py … --docx`), with the same comments and the corrections as tracked changes. Layout, figures and tables are not kept, so the user makes the accepted changes in their own source.

Sources, written into each note: the matched **database record** (a wrong DOI, a missing DOI, volume and issue when the year agrees), an unambiguous **style rule** (en dash in page ranges, DOI as a link, no period after a URL, '&' before the last author, italics in Word, …), or the **reference list** (a misspelled name or wrong year in a citation, a misspelled LaTeX key, 'et al.' for one or two authors). Year and page differences from the databases are never changed automatically: online-first years and article pagination often differ from print. Missing or uncited entries, wrong page numbers and unverified entries stay comments. `--no-suggestions` gives comments only.

**Output.** The run writes the annotated copy and `.data/summary.txt`, a short plain-text summary (also printed at the end of the run). No full report is written by default. On request, `python3 SKILL_DIR/scripts/lc_report.py <out-dir> --format auto` writes it in the manuscript's format (Word → Word, .odt → .odt, LaTeX → LaTeX, PDF → Word), or as `md docx odt tex html pdf`. PDF and .odt export need LaTeX or LibreOffice (.odt: LibreOffice; without it, Word). The JSON files in `.data/` (`citations.json`, `match.json`, `verify.json`, `style.json`, `pages.json`) hold every detail. The run is quick. Database responses are cached, so re-runs are free.

**Re-runs and earlier runs.** When the user revises the manuscript and asks for another check, run `lc_run.py` again as usual. The run finds the earlier run of the same document **by its content**, not by its file name: it compares the reference list and the body text with the previous run in the same output folder and with the earlier runs on this machine (a local registry, `LITCHECK_HOME/runs.json`; nothing is sent out). A revision saved under a new name (`paper_v2.docx`) is found too. The previous run's results are moved to `.data/history/<time>/` (the last 5 are kept). The summary then says what happened, in one of these lines:
- **"Compared with the run of … : N problems fixed, M still open, K new."** Lists the new problems. Items are matched by content (reference entries by first author and title, citations by their sentence), so renumbering doesn't matter. Your page judgements and your suggested corrections from the earlier run are carried over **only for items that are unchanged**, and only when the earlier run was of a manuscript in the same folder (the user's own revision) or the user named it; the rest need a fresh look. If the summary says the earlier work was not reused because the earlier run was of a copy in another folder, ask the user whether that copy is theirs before running the `lc_compare.py --with` command it gives.
- **"This may be a revision of X, checked on …"**: similar, but not similar enough to be sure (e.g. another paper by the same authors that shares many references). **Ask the user** whether it is a revision of X. If yes, run `python3 SKILL_DIR/scripts/lc_compare.py <out-dir> --with "<the path in that line>"`; it compares, carries over your earlier work and updates the annotated copy and the summary.
- **"The previous run in this folder was on a different document"**: a different paper with the same file name. Nothing is compared or carried over.

The user's word overrides the automatic choice: `lc_run.py … --compare-with <earlier output folder or earlier manuscript>`, or `--no-compare`. `lc_compare.py <out-dir> --list` shows the earlier runs and how similar they are.

The individual steps can also be run on their own. Each script has `--help`:
- `lc_convert.py`: format to JSON
- `lc_citations.py`: extract citations and parse references
- `lc_match.py`
- `lc_verify.py`
- `lc_style.py`: APA 7 rules; `lc_styles.py`: IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date rules
- `lc_pages.py`
- `lc_report.py`: write the detailed report on request (`--format auto md docx odt tex html pdf`); also builds `summary.txt`
- `lc_export.py`: convert `report.md` to another format
- `lc_annotate.py`: write the annotated copy of the manuscript from the results in an output folder (`--docx`: Word version of a PDF; `--no-suggestions`)
- `lc_suggest.py`: build the suggested corrections (`.data/suggestions.json`); run by `lc_annotate.py`
- `lc_compare.py`: compare with an earlier run (`--with PATH`, `--list`); run by `lc_run.py`
- `lc_ocr.py`

## Step 3: Review what the scripts cannot decide

Read `summary.txt`, and look up details in the JSON files as needed. Then do the parts that need judgement:

1. **Paraphrase page checks.** Each `needs_judgement` entry in `pages.json` has three parts:
   - `claim`: the manuscript sentence
   - `cited_page_text`: the text of the cited page
   - `best_matching_pages`: pages ranked by keyword overlap

   Read the claim and the page text, and decide whether the page supports the claim. Write your verdicts to `<out-dir>/.data/judgements.json` in this form, then update the annotated copy with `python3 SKILL_DIR/scripts/lc_annotate.py <out-dir>` (your verdicts appear in its notes, marked as the agent's judgement):
   ```json
   {"C12": {"verdict": "supported", "note": "p. 247 states sleep improves consolidation in older adults"}}
   ```
   Verdicts are `supported`, `not_supported` or `unclear`. If the claim is clearly on another page, name that page in the note.
2. **Red database results.** For each 🔴 item, look at the closest record in `verify.json` and tell the user what is most likely wrong. It is usually one of these:
   - wrong DOI
   - real title with the wrong authors
   - typo in the title
   - no such work at all

   Before calling an entry fabricated, check that the parsing in `citations.json` is right: title, authors and year. Say "not found in OpenAlex or Crossref", not "fake". Books, theses, reports, non-English works and very recent papers are covered less well.
3. **Extraction sanity check.** Skim the manuscript for citation forms the extractor may have missed. Examples are footnote citations, "Smith's 2019 study" with no parentheses, and numeric citations inside an author-date paper. Compare what you see with `citations.json`, and mention anything missing.
4. **Other styles** (Harvard, MLA, Chicago notes-bibliography, a journal's house style): no automatic rules exist for these. Review each entry in `citations.json` against the style guide yourself and report problems in the same table format. The matching, verification and page checks still run.
5. **LaTeX**: BibTeX or biber prints only cited entries, so unused `.bib` entries are listed as info, not errors. The style check covers the bibliography style (e.g. biblatex-apa for APA, IEEEtran, acl_natbib, splncs04) and the `.bib` fields, because BibTeX formats the entries. DOI fields from `verify.json` are suggested automatically in the annotated `.bib`.
6. **Your own corrections**: when your review finds a correction with a source, for example the right title from the database record of a 🔴 entry, or the full author list from the publisher's page, add it to `<out-dir>/.data/agent_suggestions.json` so it appears as a tracked change too. Never from memory: only with a record or page you have checked, named in `source`. Format (a list):
   ```json
   [{"target": "reference", "id": "R12", "find": "exact text in the entry", "replace": "corrected text",
     "reason": "Title as in the Crossref record", "source": "Crossref, https://doi.org/10..."},
    {"target": "bib", "id": "R7", "field": "year", "new": "2019", "reason": "...", "source": "..."}]
   ```
   `find` must occur exactly once in the entry (or citation; `"target": "citation"` with a C… id). Then re-run `python3 SKILL_DIR/scripts/lc_annotate.py <out-dir>` (add `--docx` for the Word version of a PDF).

## Step 4: Report to the user

Give a **brief summary in your own words**, about 5–10 lines, based on `summary.txt` and your review in Step 3:
- one line with the totals: citations and entries checked, how many passed
- for a re-run: what changed since the earlier run (fixed, still open, new), from the summary's "Compared with" line; name the new problems
- the most serious problems, most important first:
  - references that may be fabricated or wrong (with what is most likely wrong)
  - citations without an entry, and entries never cited
  - page numbers outside the cited work
- how many items need a look, and how many page numbers **the user must check by hand** (no full text). Always mention the hand checks.

Then point to the **annotated copy** of their manuscript (the first path the run printed). Every citation and entry carries a note there:
- passed items say "Check passed"
- problems are highlighted, with the reasons
- where the correction is known, it is there as a **suggested correction** (tracked change) to accept or reject. Say how many there are and where they come from (the summary's "Suggested corrections" line), and remind the user to review each one before accepting.

**For a PDF manuscript**, offer the Word version with tracked changes, e.g. "Your manuscript is a PDF, so the corrections are only listed in the notes. I can also give you a Word version of its text with the corrections as tracked changes." If they accept, run `python3 SKILL_DIR/scripts/lc_annotate.py <out-dir> --docx`.

Do not paste long tables or list every finding. The annotated copy holds the details.

**At the end, offer the full report**, e.g. "I can also give you a detailed report (Word, Markdown, LaTeX, HTML or PDF)." If they accept, run `python3 SKILL_DIR/scripts/lc_report.py <out-dir> --format <fmt>` (`auto` = the manuscript's format). Also offer to apply corrections to the original manuscript or .bib file. Corrections must come from the database records in `verify.json` or a page you have checked, never from memory. Do not edit any file without the user's go-ahead.

## Notes

- **Earlier runs**: kept on this machine only: `.data/history/` in the output folder and a registry of hashed fingerprints (`runs.json` in the skill's home folder), used to find the earlier run of a revised manuscript.
- **Data sent out**: the text of reference entries, plus titles and DOIs, goes to OpenAlex, Crossref and doi.org. The body of the manuscript is never sent. If `--download-oa` is used, PDFs are fetched from open-access hosts.
- **Costs (OpenAlex, Dec 2026)**: DOI lookups are free. A title search costs $0.001. One search is needed for each reference without a working DOI, so a 60-reference paper costs at most about $0.06. The budget resets at midnight UTC.
- **OCR**: pages without a text layer are read by RapidOCR. It runs PaddleOCR PP-OCR models (about 15 MB) with ONNX Runtime on the CPU, so no GPU is needed. Pages read by OCR are listed in the report, because OCR text can contain errors.
- **What the scripts check**: see `references/apa7-checks.md` (APA 7) and `references/other-styles-checks.md` (IEEE, Vancouver, ACL, LNCS, Chicago) for the rules that are automated and the ones left to the agent or the user.
