# Other styles: what is checked automatically

Rules for IEEE, Vancouver, ACL, Springer LNCS and Chicago author-date live in `scripts/lc_styles.py`. Rules that can misfire are warnings.

For every style:
- **Entry pattern.** An entry that doesn't follow the style's pattern is an error, and the expected pattern is shown.
- **DOIs.** A missing DOI is suggested when the database has one.
- **Italics.** Checked for Word and Markdown only. A PDF or LaTeX source doesn't show them reliably.

## IEEE (IEEE Reference Guide)

| Rule | Severity |
|---|---|
| "[1]" numbering; list in order of first citation; consecutive numbers | warning / error |
| Initials before the surname ("J. A. Smith"); "and", not "&" | error |
| More than six authors: first author + "et al."; no "et al." for six or fewer (database count) | warning |
| Article and paper titles in quotation marks | error |
| Journals: "vol.", "no.", "pp." / "p."; italic journal name | error / warning |
| Conference papers: "in Proc. ..."; books: "City: Publisher, Year", italic title | warning |
| DOI as "doi: 10...." rather than a doi.org link | warning |
| In-text: numbers in square brackets | warning |

## Vancouver (NLM *Citing Medicine*, ICMJE)

| Rule | Severity |
|---|---|
| Authors "Smith JA": no comma, no periods in initials; commas only, no "and"/"&" | error |
| First six authors, then "et al." | warning |
| No quotation marks or italics for titles; sentence case (heuristic) | error / warning |
| Journals: "Year;Volume(Issue):Pages"; NLM abbreviations without periods | error / warning |
| Books: "Place: Publisher; Year." | warning |
| List in order of first citation; consecutive numbers | error |
| In-text: "[1]" or "(1)" both accepted | – |

## ACL (ACL Anthology, acl_natbib)

| Rule | Severity |
|---|---|
| "Authors. Year. Title. Venue." pattern | error |
| Full names, given name first; "and", not "&"; "A and B" / "A, B, and C" | error / warning |
| Proceedings: "pages 45–67"; journals: "Journal, 12(3):45–67"; italic venue | warning |
| Alphabetical list (particles, accents and double surnames accepted either way; PDF input: warning only); a/b suffixes for the same author and year | error |
| In-text: comma before the year "(Smith, 2019)"; "et al." from three authors | warning |
| LaTeX: acl_natbib bibliography style; .bib fields (pages for proceedings) | warning / error |

## Springer LNCS (splncs04)

| Rule | Severity |
|---|---|
| "Surname, I.:" — surname first, colon after the authors, commas only | error / warning |
| Year in parentheses at the end "(2019)" | error |
| Journals: no "pp."; proceedings and chapters: "In: ..." and "pp. 1–10" | warning |
| DOI as a link "https://doi.org/..." | warning |
| List in citation order or alphabetical; consecutive numbers | warning / error |
| In-text: numbers in square brackets | warning |

## Chicago author-date (*Chicago Manual of Style*, 17th ed.)

| Rule | Severity |
|---|---|
| Year after the authors without parentheses: "Smith, John. 2019." | error |
| Only the first author inverted; "and", not "&"; more than ten authors: first seven + "et al." | error / warning |
| Article and chapter titles in quotation marks; book titles italic, not quoted | error |
| Headline-style capitalization (heuristic) | warning |
| Journals: "Journal 12 (3): 45–67"; italic journal name | warning |
| DOI as a link; entry ends with a period | warning |
| Alphabetical list; a/b suffixes | error |
| In-text: no comma before the year "(Smith 2019, 45)"; "et al." from four authors; page number for quotations | warning / error |

## Left to the agent or the user

- Month abbreviations, publisher locations and editions.
- Journal abbreviations: whether an abbreviation is the official one (ISO 4 / NLM catalogue).
- Capitalisation of proper nouns in titles.
- Superscript citation numbers in Word.
- Journal-specific variants. Many journals use a "Vancouver-like" or "IEEE-like" house style. Treat findings that the journal's own instructions contradict as false alarms.
