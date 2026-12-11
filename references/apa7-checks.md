# APA 7 checks: automated or not

## Automated in `lc_style.py` (reference list)

| Rule | Severity |
|---|---|
| Entry follows "Author, A. A. (Year). Title. Source." (parseable) | error |
| Initials, not full given names; space between initials | error / warning |
| "&" before the final author; no "and"; no "et al." in the list | error |
| 21+ authors: first 19, ellipsis, last author | error |
| "(Year)." followed by a period; "n.d." spelling | error / warning |
| Article and book titles in sentence case (heuristic, since proper nouns trigger it) | warning |
| Journal: no "Vol."/"No."/"pp."; "12(3)" with no space; en dash in page ranges; volume present | error / warning |
| Issue number present when the database has one | error |
| DOI given as `https://doi.org/...`; no period after a DOI/URL; no "Retrieved from" before a DOI | error / warning |
| DOI missing although the database has one | error |
| Italics (DOCX/Markdown only): journal name and volume italic, issue not italic, book title italic, article title not italic | warning |
| List in alphabetical order; a/b suffixes for the same authors in the same year | error |
| Hanging indent present (DOCX only) | warning |
| LaTeX: biblatex `style=apa`; required .bib fields; DOI field; braces protecting acronyms; `--` in page ranges | error / warning |

## Automated in `lc_match.py` (in-text)

| Rule |
|---|
| Every citation has an entry, and every entry is cited |
| One or two authors: name them all. Three or more: "First et al." from the first citation |
| "&" inside parentheses, "and" in narrative citations |
| Several works in one parenthesis: alphabetical order |
| Direct quotation needs a page or paragraph number; "p." for one page, "pp." for a range |
| Ambiguous "et al." (two entries collapse to the same short form) |
| Group-author abbreviations: "American Psychological Association [APA], 2020" defines the abbreviation, then "(APA, 2020)" |

## Not automated (agent or user)

- Capitalisation of proper nouns in titles (the sentence-case rule is only a heuristic)
- Rules for specific reference types: conference papers, preprints, datasets, software, social media, translated or republished works, chapters in edited books
- Retrieval dates for pages that change over time
- Secondary sources ("as cited in"): only the secondary source belongs in the list
- Personal communications: cited in the text only, with no list entry. If one appears as "missing", tell the user that this is correct.
- Formatting that only shows in the rendered PDF (italics, indentation) for LaTeX and PDF input
