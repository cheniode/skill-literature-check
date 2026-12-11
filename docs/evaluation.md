# Does the skill help? Agents with and without it

December 2026. Question: does an agent find more problems in a manuscript's citations and references, and
find them more accurately, with the literature-check skill than without it?

## Setup

**Manuscripts.** Four test manuscripts with planted problems (answer key in each `case.json`, see
[tests/papers/CHANGES.md](../tests/papers/CHANGES.md)). Problems of the kind "page number that only the source can
confirm" were left out of the scoring: they are not detectable errors.

| | Paper | Format | Style | Planted problems |
|---|---|---|---|---|
| A | kim24ssla | Word | APA 7 | 13 |
| B | beukman25 | Markdown | Springer LNCS | 9 |
| C | chen16bea | LaTeX | ACL | 9 |
| D | ludewig23, held out | Word | APA 7 | 19 |

The skill was developed on these test papers. Manuscript D therefore also has 6 problems of kinds the skill was
never tuned on: a real article listed with the wrong journal, two co-authors swapped, a missing author, a wrong year
changed consistently in the entry and both citations, a wrong volume, and a duplicated entry.

**Agents.** For each manuscript, one agent with the skill and one without it (told not to use it; everything else
allowed: reading the file, its own Python, web search, Crossref and OpenAlex). Each agent worked in its own folder
with a copy of the manuscript and could not see the answer key or the other agents' work. The transcripts were
checked afterwards: no agent broke these rules.

**Scoring.** The findings of the two agents were anonymised (random X/Y labels, mentions of the skill removed) and
scored by blind judge agents against the answer key. The judges checked every other finding against the published
original and Crossref/OpenAlex and classed it as a real error (also in the original paper, or a PDF-conversion error
in the manuscript), a false alarm, trivial/debatable, or unverified.

## Round 1: detailed prompt (Claude Code, Opus 5.5)

Both agents got a detailed task with a checklist of problem kinds ("citations without an entry, … wrong metadata
(authors, author order, title, year, journal, volume, issue, pages, DOI); duplicate entries; page numbers …"), were
encouraged to check references against databases, and were told that false alarms and misses both count.

| | With skill | Without skill |
|---|---|---|
| Planted problems found | **49 / 50** | 48 / 50 |
| Other real errors found (in the published papers) | **50** | 43 |
| False alarms | 0 | 0 |
| Trivial / unverified | 11 | 9 |
| Tokens | 352k | 280k |

Missed with the skill: swapped co-authors (D). Missed without: an altered title word (A), a hyphen in a page range (D).

The checklist did much of the skill's work: it told the agent without the skill what to look for and to look it up.

## Round 2: plain request (Claude Code, Opus 5.5)

Both agents got only what a user would typically write:

> Please check my manuscript before I submit it: check that the in-text citations and the reference list match, and
> make sure there are no fabricated references.

plus the file path and style, "I'm not available for questions", the instruction to use or not use the skill, and
where to write the findings.

| | With skill | Without skill |
|---|---|---|
| **Requested** problems (citation ↔ list, fabricated references) | **28 / 28** | **28 / 28** |
| **Other** planted problems (wrong DOI, title, author, year, journal, volume, pages, style) | **19 / 22** | 15 / 22 (+1 partial) |
| Other real errors found (in the published papers) | **34** | 21 |
| False alarms | 0 | 0 |
| Trivial / unverified | 13 | 2 |
| Tokens | 355k | 241k |
| Time (4 manuscripts) | 8 min | 5.6 min |

| Manuscript | With skill | Without skill |
|---|---|---|
| A | 12/13 | 11/13 |
| B | 9/9 | 9/9 |
| C | 9/9 | 9/9 |
| D (held out) | **17/19** | 14/19 (+1 partial) |

- On what was asked for, Opus 5.5 is reliable without the skill: every citation without an entry, uncited entry,
  misspelled name or key, and fabricated or misattributed reference was found, with no false alarms.
- The difference is in what was not asked for. The skill checks every entry against the databases by default; the
  agent without it looked up only the references that seemed doubtful ("the rest from my own knowledge"), and so
  missed a DOI with two swapped digits, a changed title word and a missing author. The gap is largest on the held-out
  manuscript.
- The skill's trivial notes are mostly "check by hand" items (old works the databases don't index), which are fair to
  raise but not errors.
- Cost: about 50% more tokens, a little more time.

A first attempt at round 2 was discarded: the skill runs shared the skill's home folder with round 1, so the new
comparison with earlier runs (1.5.0) recognised the manuscripts and reused the round-1 agent's judgements. Round 2
was rerun with a fresh home folder. The skill now reuses earlier agent work only for the user's own revision (see 1.5.1).

## Problems found in the skill, fixed in 1.5.1

| Problem | Fix |
|---|---|
| Volume/issue "corrections" from 5 to "05" and 7 to "07" | numbers compared as numbers |
| "Journal, 1–21" (online first, no volume) parsed as volume 1, then "corrected" to the database's volume | a number that starts a page range is not a volume |
| A book's unregistered DOI "corrected" to the DOI of a review of the book | review records are never taken as the work itself |
| A DOI broken by a space replaced only up to the space | the whole broken DOI is replaced |
| A period suggested after URLs without "http" or broken by a space (APA 7: no period after a URL) | such URLs are recognised; same in the style rule |
| "Ruiz and colleagues (2019)" not recognised as a citation, so the entry was reported as never cited | "X and colleagues/co-workers (year)" is an et al. citation |
| Swapped co-authors not detected | full author order compared with the database record; differences in author order, authors, journal or volume are now warnings, not "minor differences" |
| A copy of the same manuscript in another folder picked up the earlier agent's work | compared, but earlier agent work is reused only for a revision in the same folder, or when the user names the earlier run |

Not a skill problem: the hyphenated page ranges were flagged by the skill (comment and tracked change); the agents
left them out of their findings as "pure formatting".

## Limits

Four manuscripts, one run per agent and model. Planted problems are cleaner than real ones. Real-world
use, where the user reads the annotated copy rather than a findings list, was not measured; neither were the
annotated copy itself, the re-run comparison, or consistency between runs.

## Round 3: plain request, OpenCode with an open model

The same plain request and manuscripts, run in [OpenCode](https://opencode.ai) (v2.2.5) with
DeepSeek-V4.1-Flash, served by a university's OpenAI-compatible LLM service. OpenCode found the skill in Claude's
skills folder. This round used the skill with the 1.5.1 fixes. Each run had 40 minutes; both runs on manuscript D
ran out of time and were resumed once with the same message ("Time is up … write findings.json now"). A short
connection drop hit all eight runs at the same moment; OpenCode retried and every run continued.

| | With skill | Without skill |
|---|---|---|
| **Requested** problems (citation ↔ list, fabricated references) | **28 / 28** | **28 / 28** |
| **Other** planted problems | **22 / 22** | 16 / 22 (+1 partial) |
| Other real errors found (in the published papers) | **32** | 14 |
| False alarms | 0 | 0 |
| Trivial / unverified | 7 | 2 |
| Time (sum of 4 runs) | 139 min | 105 min |
| Tokens processed (all model calls) | 23 M | 9 M |

| Manuscript | With skill | Without skill |
|---|---|---|
| A | 13/13 | 11/13 (+1 partial) |
| B | 9/9 | 9/9 |
| C | 9/9 | 9/9 |
| D (held out) | **19/19** | 15/19 |

- The pattern of round 2 holds with a smaller open model, and the gap is wider: without the skill, the agent missed
  a page outside the cited article, a changed title word, quotations without a page number (one missed, one only half found) and the page-range
  dashes; with the skill (1.5.1), it found every planted problem, including the swapped co-authors that 1.5.0 missed.
- The skill run on A loaded the user's OpenAlex API key from the skill's config file in its own script, to send its
  extra queries with the key. The key never appeared in any transcript or model message, but SKILL.md now tells
  agents to leave the key file to the scripts.
- OpenCode runs are slower than Claude Code runs (about 30 minutes per manuscript) and use more tokens, because every
  model call resends the whole conversation. The skill doubles the tokens here: its review step makes the agent look
  up the flagged items again.

## Summary

| Round | Agent | Requested problems | Other planted problems | Other real errors | False alarms |
|---|---|---|---|---|---|
| 1, detailed prompt | Claude Code, Opus 5.5 | 50/50 with vs 48/50 without (all kinds together) | | 50 vs 43 | 0 vs 0 |
| 2, plain request | Claude Code, Opus 5.5 | 28/28 vs 28/28 | 19/22 vs 15/22 | 34 vs 21 | 0 vs 0 |
| 3, plain request | OpenCode, DeepSeek-V4.1-Flash | 28/28 vs 28/28 | 22/22 vs 16/22 | 32 vs 14 | 0 vs 0 |

With a plain request, the agents found what they were asked to find on their own, with or without the skill. The
skill adds what nobody asked for but a careful reviewer checks: every entry against the databases, page numbers,
quotations and style. It found more real errors in every round and never produced a false alarm.
