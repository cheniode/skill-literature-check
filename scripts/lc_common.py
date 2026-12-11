"""Shared helpers: paths, config, HTTP with caching, text normalisation, fuzzy matching.

Standard library only, so the core of the skill runs in any harness with Python >= 3.9.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
VERSION = (SKILL_DIR / "VERSION").read_text().strip() if (SKILL_DIR / "VERSION").exists() else "0"
USER_AGENT = f"literature-check-skill/{VERSION}"

# --------------------------------------------------------------------------- paths / config


def home_dir() -> Path:
    """Writable state dir. Override with LITCHECK_HOME (useful in sandboxes)."""
    env = os.environ.get("LITCHECK_HOME")
    if env:
        p = Path(env)
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        p = Path(base) / "literature-check"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = home_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> Path:
    return home_dir() / "config.json"


def load_config() -> dict:
    try:
        return json.loads(config_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_config(cfg: dict) -> None:
    p = config_path()
    p.write_text(json.dumps(cfg, indent=2))
    try:
        os.chmod(p, 0o600)  # the file may hold an API key
    except OSError:
        pass


def skill_key_path() -> Path:
    """The API key lives in the skill folder (git-ignored), so it travels with the skill."""
    return SKILL_DIR / "config" / "openalex.json"


def _read_key_file(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def openalex_key_info() -> tuple[str | None, str | None]:
    """(key, where it came from). Order: env var, skill folder, legacy state-folder config."""
    if os.environ.get("OPENALEX_API_KEY"):
        return os.environ["OPENALEX_API_KEY"], "environment variable OPENALEX_API_KEY"
    k = (_read_key_file(skill_key_path()).get("api_key") or "").strip()
    if k and not k.startswith("<"):
        return k, str(skill_key_path())
    k = load_config().get("openalex_api_key")
    if k:
        return k, str(config_path())
    return None, None


def openalex_key() -> str | None:
    return openalex_key_info()[0]


KEY_TEMPLATE = {
    "api_key": "",
    "_instructions": [
        "Paste your OpenAlex API key between the quotes of api_key above, then save this file.",
        "Get a free key: sign up at https://openalex.org, confirm your email,",
        "then copy the key from https://openalex.org/settings/api (Settings -> API key).",
        "This file is git-ignored and readable only by you. Do not share it.",
    ],
}


def ensure_key_template() -> Path | None:
    """Create SKILL_DIR/config/openalex.json with an empty api_key for the user to fill in."""
    p = skill_key_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        gi = p.parent / ".gitignore"
        if not gi.exists():
            gi.write_text("# never commit API keys\n*\n")
        if not p.exists():
            p.write_text(json.dumps(KEY_TEMPLATE, indent=2) + "\n")
            os.chmod(p, 0o600)
        return p
    except OSError:
        return None


def save_key(key: str, **meta) -> Path:
    """Save to the skill folder; fall back to the state folder if the skill folder is read-only."""
    data = {"api_key": key, **meta, "_instructions": KEY_TEMPLATE["_instructions"]}
    p = skill_key_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        gi = p.parent / ".gitignore"
        if not gi.exists():
            gi.write_text("# never commit API keys\n*\n")
        p.write_text(json.dumps(data, indent=2))
        os.chmod(p, 0o600)
        return p
    except OSError:
        cfg = load_config()
        cfg["openalex_api_key"] = key
        cfg.update({f"openalex_{k}": v for k, v in meta.items()})
        save_config(cfg)
        return config_path()


def _add_private_venv() -> None:
    """Make optional packages installed by `lc_onboard.py --install-deps` into LITCHECK_HOME/venv importable,
    without requiring the harness to use that interpreter (only if the Python versions match)."""
    import sys

    try:
        venv = home_dir() / "venv"
        tag = f"python{sys.version_info.major}.{sys.version_info.minor}"
        for sp in list(venv.glob(f"lib/{tag}/site-packages")) + list(venv.glob("Lib/site-packages")):
            if str(sp) not in sys.path:
                sys.path.append(str(sp))
    except OSError:
        pass


_add_private_venv()

# --------------------------------------------------------------------------- HTTP


class HttpError(Exception):
    def __init__(self, status: int, body: str, headers: dict | None = None):
        super().__init__(f"HTTP {status}: {body[:200]}")
        self.status = status
        self.body = body
        self.headers = headers or {}


class Budget:
    """Tracks the OpenAlex budget from response headers so a run can stop before it runs dry."""

    remaining_usd: float | None = None
    limit_usd: float | None = None
    spent_usd: float = 0.0
    exhausted: bool = False

    @classmethod
    def update(cls, headers: dict) -> None:
        h = {k.lower(): v for k, v in headers.items()}
        try:
            if "x-ratelimit-remaining-usd" in h:
                cls.remaining_usd = float(h["x-ratelimit-remaining-usd"])
            if "x-ratelimit-limit-usd" in h:
                cls.limit_usd = float(h["x-ratelimit-limit-usd"])
            if "x-ratelimit-cost-usd" in h:
                cls.spent_usd += float(h["x-ratelimit-cost-usd"])
        except ValueError:
            pass


# Tests replace this with a function(url) -> (status, headers, body_bytes) to run offline.
_transport = None


def set_transport(fn) -> None:
    global _transport
    _transport = fn


def is_cached(url: str, binary: bool = False) -> bool:
    """True if a response for this URL is in the disk cache (re-reading it costs nothing)."""
    if _transport is not None:
        return False
    key = hashlib.sha256(url.encode()).hexdigest()
    return (cache_dir() / ("http_" + key + (".bin" if binary else ".txt"))).exists()


def http_get(url: str, *, headers: dict | None = None, timeout: float = 30,
             use_cache: bool = True, binary: bool = False, retries: int = 2):
    """GET with a disk cache (successful responses only). Returns (body, headers)."""
    cache_key = hashlib.sha256(url.encode()).hexdigest()
    cpath = cache_dir() / ("http_" + cache_key + (".bin" if binary else ".txt"))
    if use_cache and _transport is None and cpath.exists():
        data = cpath.read_bytes()
        return (data if binary else data.decode("utf-8", "replace")), {"x-cache": "hit"}

    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    hdrs.update(headers or {})
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            if _transport is not None:
                status, rh, body = _transport(url)
            else:
                req = urllib.request.Request(url, headers=hdrs)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    status, rh, body = r.status, dict(r.headers.items()), r.read()
            if "openalex.org" in url:
                Budget.update(rh)
            if status >= 400:
                raise HttpError(status, body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body), rh)
            if use_cache and _transport is None:
                cpath.write_bytes(body)
            return (body if binary else body.decode("utf-8", "replace")), rh
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            rh = dict(e.headers.items()) if e.headers else {}
            if "openalex.org" in url:
                Budget.update(rh)
            last_exc = HttpError(e.code, body, rh)
            if e.code == 429:
                if "budget" in body.lower() or "daily" in body.lower():
                    Budget.exhausted = True
                    raise last_exc
                time.sleep(float(rh.get("Retry-After", 2 * (attempt + 1))))
                continue
            if e.code >= 500:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise last_exc
        except HttpError as e:
            last_exc = e
            if e.status == 429 or e.status >= 500:
                if e.status == 429 and "budget" in e.body.lower():
                    Budget.exhausted = True
                    raise
                if _transport is None:
                    time.sleep(1.5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_exc = e
            if _transport is None:
                time.sleep(1.0 * (attempt + 1))
    raise last_exc  # type: ignore[misc]


def http_get_json(url: str, **kw):
    body, h = http_get(url, **kw)
    return json.loads(body), h


# --------------------------------------------------------------------------- text helpers


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str) -> str:
    """Lowercase, no accents, punctuation -> space, collapsed whitespace."""
    s = strip_accents(s or "").lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_name(s: str) -> str:
    """Normalise a surname for comparison: 'O’Brien' -> 'obrien', 'van der Berg' -> 'vanderberg'."""
    s = strip_accents(s or "").lower()
    return re.sub(r"[^a-z]", "", s)


STOPWORDS = set("a an the of and or in on for to with by from at as is are be its into via".split())


def ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def token_set_ratio(a: str, b: str) -> float:
    """Order-insensitive similarity in [0,1], robust to subtitles and extra words."""
    ta = {t for t in norm(a).split() if t not in STOPWORDS}
    tb = {t for t in norm(b).split() if t not in STOPWORDS}
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    # Dice coefficient on content words, blended with sequence ratio
    dice = 2 * len(inter) / (len(ta) + len(tb))
    contain = len(inter) / min(len(ta), len(tb))
    return max(dice, 0.5 * dice + 0.5 * contain * (0.6 + 0.4 * ratio(a, b)), ratio(a, b))


def title_similarity(a: str, b: str) -> float:
    """Compare titles; also compares main titles (before a colon) to tolerate subtitle differences."""
    best = token_set_ratio(a, b)
    ma, mb = a.split(":")[0], b.split(":")[0]
    if len(norm(ma).split()) >= 3 and len(norm(mb).split()) >= 3:
        best = max(best, 0.95 * token_set_ratio(ma, mb))
    return best


DASHES = "‐‑‒–—―−"


def unify_dashes(s: str) -> str:
    return re.sub(f"[{DASHES}]", "-", s)


def clean_doi(s: str | None) -> str | None:
    if not s:
        return None
    m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", s, re.I)
    if not m:
        return None
    return m.group(0).rstrip(".,;)]}").lower()


def office_binary() -> str | None:
    import shutil

    if os.environ.get("LITCHECK_NO_OFFICE"):  # tests: behave as if LibreOffice were not installed
        return None
    return shutil.which("soffice") or shutil.which("libreoffice")


def office_convert(src: str | Path, fmt: str, outdir: str | Path, timeout: int = 240) -> Path:
    """Convert a document with LibreOffice (headless), e.g. fmt='docx' or 'odt'. Uses its own profile folder, so it
    works while the user has LibreOffice open. Raises RuntimeError when LibreOffice is missing or fails."""
    import subprocess

    office = office_binary()
    if not office:
        raise RuntimeError("LibreOffice (soffice) is not installed")
    src, outdir = Path(src), Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    profile = home_dir() / "lo_profile"
    dst = outdir / (src.stem + "." + fmt)
    if dst.exists():
        dst.unlink()
    try:
        p = subprocess.run([office, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless",
                            "--convert-to", fmt, "--outdir", str(outdir), str(src)],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"LibreOffice timed out converting {src.name} to {fmt}")
    if not dst.exists():
        raise RuntimeError(f"LibreOffice could not convert {src.name} to {fmt}: {(p.stderr or p.stdout)[-300:]}")
    return dst


DATA_SUBDIR = ".data"


def data_dir(out_dir: str | Path, create: bool = False) -> Path:
    """Where a run keeps its work files (JSON results, summary.txt, report.md): a hidden subfolder of the
    output folder, so that the user sees only the annotated copy and the reports they asked for.
    Output folders written by version 1.1.0 or earlier (files directly in OUT_DIR) are still read."""
    out_dir = Path(out_dir)
    d = out_dir / DATA_SUBDIR
    if create:
        d.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":  # dot folders are not hidden on Windows
            try:
                import subprocess

                subprocess.run(["attrib", "+h", str(d)], capture_output=True, check=False)
            except OSError:
                pass
        return d
    if not d.is_dir() and (out_dir / "document.json").exists():
        return out_dir
    return d


def write_json(path: str | Path, obj) -> None:
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False))


def read_json(path: str | Path):
    return json.loads(Path(path).read_text())
