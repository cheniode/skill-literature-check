# literature-check

An agent skill that checks a manuscript's citations and reference list before submission. See `SKILL.md` for what it does and how the agent runs it.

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
