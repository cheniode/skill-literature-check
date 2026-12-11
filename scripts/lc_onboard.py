"""Onboarding: check that this environment (any agent harness) can run the literature check.

Run at every skill activation. The first run (or after the environment changes, or after 30 days)
does a FULL check including a smoke test (the real pipeline on one published PDF and one Word manuscript,
plus two live lookups); later runs do a QUICK check (network + API key + budget). The full test suite
(tests/run_tests.py) is for development; --test-suite runs it instead of the smoke test.

  python3 lc_onboard.py                      # auto: full or quick
  python3 lc_onboard.py --full               # force the full check incl. the smoke test
  python3 lc_onboard.py --full --test-suite  # ... with the whole development test suite instead
  python3 lc_onboard.py --expected-refs 80   # size of the manuscript, for the budget estimate
  python3 lc_onboard.py --set-key KEY        # store an OpenAlex API key (validated)
  python3 lc_onboard.py --request-key EMAIL  # ask OpenAlex to email the user an activation link
                                             #   (ONLY with the user's explicit consent to share their email)
  python3 lc_onboard.py --install-deps       # pip install the optional PDF/OCR packages
  python3 lc_onboard.py --json               # machine-readable output

Exit code: 0 ready, 1 ready with warnings, 2 not usable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lc_common import (SKILL_DIR, VERSION, Budget, HttpError, ensure_key_template, home_dir, http_get,  # noqa: E402
                       openalex_key, openalex_key_info, save_key, skill_key_path)

OA_PROBE = "https://api.openalex.org/works/doi:10.1037/h0043158?select=id"
MAX_AGE_DAYS = 30


def fingerprint() -> str:
    parts = [sys.executable, platform.python_version(), platform.system(), platform.node(), VERSION,
             str(bool(shutil.which("pdftotext"))), str(_has("pypdf")), str(_has("rapidocr") and _has("onnxruntime"))]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _has(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:  # noqa: BLE001
        return False


class Report:
    def __init__(self):
        self.checks = []

    def add(self, name, status, detail, impact=""):
        self.checks.append({"name": name, "status": status, "detail": detail, "impact": impact})

    @property
    def worst(self):
        s = [c["status"] for c in self.checks if c["name"] != "skill_update"]  # an update is news, not a problem
        return "fail" if "fail" in s else "warn" if "warn" in s else "ok"


# --------------------------------------------------------------------------- individual checks


UPDATE_EVERY_H = 24
REPO = "cheniode/skill-literature-check"
RELEASE_ZIP = f"https://github.com/{REPO}/releases/latest/download/literature-check.zip"


def _vtuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) if v else ()


def check_release(r: Report, force: bool = False) -> dict:
    """For installs from the release zip (no git): compare with the latest GitHub release, at most once a day.
    One anonymous request to api.github.com; nothing about the user is sent."""
    info = {"checked": False, "behind": 0, "kind": "release"}
    stamp = home_dir() / "update_check.json"
    last = json.loads(stamp.read_text()) if stamp.exists() else {}
    latest = last.get("latest_release")
    if force or not latest or time.time() - last.get("time", 0) > UPDATE_EVERY_H * 3600:
        try:
            import urllib.request

            req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "literature-check-skill"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            latest = (data.get("tag_name") or "").lstrip("v")
            stamp.write_text(json.dumps({"time": time.time(), "latest_release": latest,
                                         "notes": (data.get("body") or "")[:3000]}))
            last = json.loads(stamp.read_text())
        except Exception as e:  # noqa: BLE001
            msg = ("No release has been published yet" if getattr(e, "code", None) == 404
                   else "Could not reach GitHub to check for a newer release")
            r.add("skill_update", "pass", f"Version {VERSION}. {msg}.")
            return info
    info["checked"] = True
    if not latest or _vtuple(latest) <= _vtuple(VERSION):
        r.add("skill_update", "pass", f"Version {VERSION} is the latest release.")
        return info
    info.update(behind=1, latest=latest, changes=last.get("notes", ""), local_changes=False, download=RELEASE_ZIP)
    r.add("skill_update", "warn", f"Update available: version {latest} (installed: {VERSION}).",
          impact=f"Ask the user, then give them the new package to install the same way as before: {RELEASE_ZIP}")
    return info


def _git(*args, timeout=20):
    return subprocess.run(["git", "-C", str(SKILL_DIR), *args], capture_output=True, text=True, timeout=timeout)


def check_update(r: Report, force: bool = False) -> dict:
    """Tell the user when a newer version of the skill has been published.
    Works when the skill was installed with `git clone`: fetches (at most once a day) and compares with
    the upstream branch. Sends nothing about the user; only a normal `git fetch`. Never updates by itself."""
    info = {"checked": False, "behind": 0}
    if not (SKILL_DIR / ".git").exists() or not shutil.which("git"):
        return check_release(r, force)
    if _git("rev-parse", "--abbrev-ref", "@{u}").returncode != 0:
        r.add("skill_update", "pass", f"Version {VERSION}. No upstream repository configured; updates not checked.")
        return info
    stamp = home_dir() / "update_check.json"
    last = json.loads(stamp.read_text()) if stamp.exists() else {}
    if force or time.time() - last.get("time", 0) > UPDATE_EVERY_H * 3600:
        try:
            f = _git("fetch", "--quiet")
            if f.returncode != 0:
                r.add("skill_update", "pass", f"Version {VERSION}. Could not reach the repository to check for updates.")
                return info
        except subprocess.TimeoutExpired:
            r.add("skill_update", "pass", f"Version {VERSION}. Update check timed out.")
            return info
        stamp.write_text(json.dumps({"time": time.time()}))
    behind = int(_git("rev-list", "--count", "HEAD..@{u}").stdout.strip() or 0)
    info.update(checked=True, behind=behind)
    if not behind:
        r.add("skill_update", "pass", f"Version {VERSION} is the latest.")
        return info
    latest = (_git("show", "@{u}:VERSION").stdout.strip() or "?")
    log = _git("show", "@{u}:CHANGELOG.md").stdout
    new_sections, keep = [], False
    for ln in log.splitlines():
        if ln.startswith("## "):
            keep = not ln[3:].startswith(VERSION)
            if not keep:
                break
        if keep:
            new_sections.append(ln)
    dirty = bool(_git("status", "--porcelain", "--untracked-files=no").stdout.strip())
    info.update(latest=latest, changes="\n".join(new_sections).strip(), local_changes=dirty)
    r.add("skill_update", "warn",
          f"Update available: version {latest} (installed: {VERSION}, {behind} new commit(s)).",
          impact=f"Ask the user, then update with: git -C {SKILL_DIR} pull --ff-only"
                 + (" (the skill folder has local edits; pull may refuse, so do not discard them)" if dirty else ""))
    return info


def check_python(r: Report):
    ok = sys.version_info >= (3, 9)
    r.add("python", "pass" if ok else "fail", f"Python {platform.python_version()} at {sys.executable}",
          "" if ok else "The skill needs Python 3.9 or newer.")


def check_filesystem(r: Report):
    try:
        h = home_dir()
        p = h / f".probe_{uuid.uuid4().hex}"
        p.write_text("x")
        p.unlink()
        t = Path(tempfile.mkdtemp(prefix="litcheck_probe_"))
        shutil.rmtree(t)
        r.add("filesystem", "pass", f"State/cache directory writable: {h}")
    except Exception as e:  # noqa: BLE001
        r.add("filesystem", "fail", f"Cannot write state/cache directory: {e}",
              "Set LITCHECK_HOME to a writable folder (e.g. the working directory).")


def check_openalex(r: Report, expected_refs: int | None) -> dict:
    key, key_src = openalex_key_info()
    info = {"reachable": False, "key": bool(key), "key_source": key_src, "key_valid": None, "remaining_usd": None,
            "limit_usd": None, "needs_api_key": False, "reason": ""}
    key = openalex_key()
    hdr = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        _, h = http_get(OA_PROBE, headers=hdr, use_cache=False, retries=1, timeout=20)
        info["reachable"] = True
        if key:
            info["key_valid"] = True
            r.add("openalex_key", "pass", f"API key active (from {key_src})")
    except HttpError as e:
        if e.status in (401, 403) and key:
            info["reachable"] = True
            info["key_valid"] = False
            code = "key_not_activated" if "not_activated" in e.body else "invalid key"
            r.add("openalex_key", "warn", f"OpenAlex rejected the API key from {key_src} ({code}).",
                  "Activate the key via the emailed link, or set a new one with --set-key. Running without key meanwhile.")
            try:
                _, h = http_get(OA_PROBE, use_cache=False, retries=1, timeout=20)
            except Exception:  # noqa: BLE001
                h = {}
        elif e.status == 429:
            info["reachable"] = True
            h = e.headers
            Budget.exhausted = True
        else:
            r.add("network_openalex", "fail", f"OpenAlex answered HTTP {e.status}.", "Database verification will fall back to Crossref.")
            return info
    except Exception as e:  # noqa: BLE001
        r.add("network_openalex", "fail", f"Cannot reach api.openalex.org: {e}",
              "No internet access or blocked by the sandbox. Reference verification will not work here; "
              "allow outbound HTTPS to api.openalex.org, api.crossref.org and doi.org, or run the skill locally.")
        return info
    hl = {k.lower(): v for k, v in h.items()}
    try:
        info["remaining_usd"] = float(hl.get("x-ratelimit-remaining-usd")) if hl.get("x-ratelimit-remaining-usd") else None
        info["limit_usd"] = float(hl.get("x-ratelimit-limit-usd")) if hl.get("x-ratelimit-limit-usd") else None
    except ValueError:
        pass
    r.add("network_openalex", "pass", "api.openalex.org reachable"
          + (f"; daily budget ${info['limit_usd']}, remaining ${info['remaining_usd']}" if info["limit_usd"] is not None else ""))
    # budget assessment. Worst case: one $0.001 search per reference (DOI lookups are free) + 1 for the live smoke test.
    n = expected_refs or 60
    need = 0.001 * (n + 5)
    rem = info["remaining_usd"]
    if key and info["key_valid"]:
        if rem is not None and rem < need:
            info["needs_api_key"] = False
            r.add("openalex_budget", "warn", f"Remaining OpenAlex budget ${rem:.3f} may not cover ~{n} references (≈${need:.3f}).",
                  "Budget resets at midnight UTC; prepaid credit can be added at openalex.org. Crossref is used as fallback.")
        else:
            r.add("openalex_budget", "pass", f"API key active; budget sufficient for ~{n} references (≈${need:.3f}).")
    else:
        if Budget.exhausted or (rem is not None and rem < need):
            info["needs_api_key"] = True
            info["reason"] = (f"Without a key the free OpenAlex budget is ${info['limit_usd'] or 0.10}/day "
                              f"(remaining ${rem if rem is not None else 0:.3f}); ~{n} references need up to ≈${need:.3f}.")
            r.add("openalex_budget", "warn", info["reason"],
                  "Ask the user for a free OpenAlex API key (10× budget): openalex.org → Settings → API key.")
        else:
            r.add("openalex_budget", "pass" if n <= 40 else "warn",
                  f"No API key: budget ${info['limit_usd']}/day, remaining ${rem}. Enough for ~{int((rem or 0) / 0.001) - 5} title searches today.",
                  "" if n <= 40 else "A free API key is recommended for manuscripts with many references.")
    return info


def check_aux_network(r: Report):
    for name, url in (("network_crossref", "https://api.crossref.org/works/10.1037/h0043158"),
                      ("network_doi_org", "https://doi.org/api/handles/10.1037/h0043158")):
        try:
            http_get(url, use_cache=False, retries=1, timeout=20)
            r.add(name, "pass", f"{url.split('/')[2]} reachable")
        except Exception as e:  # noqa: BLE001
            r.add(name, "warn", f"{url.split('/')[2]} not reachable: {e}",
                  "Fallback checks (Crossref search / DOI existence) unavailable; fabricated DOIs are harder to prove.")


def check_pdf_support(r: Report):
    if shutil.which("pdftotext"):
        r.add("pdf_text", "pass", "pdftotext (poppler) available")
    elif _has("pypdf"):
        r.add("pdf_text", "pass", "pypdf available")
    else:
        r.add("pdf_text", "warn", "No PDF text extractor.",
              "PDF manuscripts and full-text page checks will not work. Fix: `pip install pypdf` (or install poppler-utils).")
    if _has("pypdf"):
        r.add("pdf_annotate", "pass", "pypdf available (annotated copies of PDF manuscripts)")
    else:
        r.add("pdf_annotate", "warn", "pypdf not installed.",
              "For PDF manuscripts the annotated copy (highlights and notes in the PDF) cannot be written; "
              "the summary and the other checks still work. Fix: `lc_onboard.py --install-deps`.")
    from lc_ocr import available

    ok, msg = available()
    if ok:
        r.add("ocr", "pass", f"OCR model available: {msg}")
    else:
        r.add("ocr", "warn", msg, "Scanned PDFs (pages without a text layer) cannot be read; they will be reported, not skipped silently.")
    r.add("docx_latex", "pass", "Word/OpenDocument/LaTeX/Markdown readers use only the Python standard library")
    from lc_common import office_binary

    if office_binary():
        r.add("libreoffice", "pass", "LibreOffice available: .odt manuscripts get an annotated .odt copy")
    else:
        r.add("libreoffice", "pass", "LibreOffice not installed: .odt manuscripts are checked in full, but their "
              "annotated copy is Word (.docx). Install LibreOffice for .odt copies.")


def run_tests(r: Report, live: bool, suite: bool = False) -> dict:
    script = "run_tests.py" if suite else "smoke_test.py"
    if not (HERE.parent / "tests" / script).exists():
        r.add("tests", "warn" if not suite else "fail",
              f"tests/{script} is not in this installation." + (" The release package has only the smoke test; the "
                                                                 "full test suite is in the repository." if suite else ""),
              "The skill's behaviour in this environment is unverified.")
        return {}
    cmd = [sys.executable, str(HERE.parent / "tests" / script)] + (["--live"] if live else [])
    env = dict(os.environ)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=env)
        res = json.loads(p.stdout)
    except Exception as e:  # noqa: BLE001
        r.add("tests", "fail", f"Test suite could not run: {e}", "The skill's behaviour in this environment is unverified.")
        return {}
    for mod, f in res["features"].items():
        if f["fail"]:
            det = "; ".join(f"{p['test']}: {p['detail'].splitlines()[-1] if p['detail'] else p['status']}" for p in f["problems"] if p["status"] != "skip")
            r.add(f"tests:{mod}", "warn", f"{f['feature']}: {f['fail']} of {f['pass'] + f['fail']} tests FAILED. {det[:400]}",
                  f"Results for '{f['feature']}' may be unreliable in this environment.")
        elif f["skip"]:
            reasons = "; ".join(sorted({p["detail"] for p in f["problems"] if p["status"] == "skip"}))
            r.add(f"tests:{mod}", "warn", f"{f['feature']}: {f['pass']} passed, {f['skip']} skipped ({reasons[:200]}).",
                  "Skipped tests correspond to features that are unavailable here.")
        else:
            r.add(f"tests:{mod}", "pass", f"{f['feature']}: {f['pass']} tests passed")
    return res


# --------------------------------------------------------------------------- key management


def key_help() -> str:
    p = ensure_key_template() or skill_key_path()
    return f"""How to get a free OpenAlex API key yourself (about 1 minute):
  1. Go to https://openalex.org and sign up (top right), or log in if you already have an account.
  2. Confirm your email address via the link OpenAlex sends you.
  3. Open https://openalex.org/settings/api (Settings -> API key) and click Copy (or Show).
  4. Open this file in an editor and paste the key between the quotes of "api_key", then save:
       {p}
     (Do not paste the key into the chat.)
  5. Tell the agent you are done; it checks the key with:  lc_onboard.py --check-key"""


def check_key() -> tuple[bool, str]:
    key, src = openalex_key_info()
    if not key:
        return False, f"No key found. The file {skill_key_path()} has an empty api_key.\n" + key_help()
    try:
        http_get(OA_PROBE, headers={"Authorization": f"Bearer {key}"}, use_cache=False, retries=1, timeout=20)
    except HttpError as e:
        if e.status in (401, 403):
            if "not_activated" in e.body:
                return False, ("The key in " + src + " is not activated yet: click the link in the email "
                               "'Activate your OpenAlex API key', then check again.")
            return False, f"OpenAlex rejected the key in {src} (HTTP {e.status}). Check for copy/paste errors."
        return False, f"Could not validate the key: {e}"
    except Exception as e:  # noqa: BLE001
        return False, f"Could not validate the key (network): {e}"
    return True, f"Key in {src} works (value not shown)."


def set_key(key: str) -> tuple[bool, str]:
    try:
        http_get(OA_PROBE, headers={"Authorization": f"Bearer {key}"}, use_cache=False, retries=1, timeout=20)
    except HttpError as e:
        if e.status in (401, 403):
            if "not_activated" in e.body:
                p = save_key(key, status="pending_activation", saved=time.strftime("%Y-%m-%d"))
                return True, (f"Key saved to {p}, but it is not activated yet: click the link in the email "
                              "'Activate your OpenAlex API key'.")
            return False, f"OpenAlex rejected this key (HTTP {e.status}). Check for copy/paste errors."
        return False, f"Could not validate key: {e}"
    except Exception as e:  # noqa: BLE001
        return False, f"Could not validate key (network): {e}"
    p = save_key(key, status="active", saved=time.strftime("%Y-%m-%d"))
    return True, f"Key validated and saved to {p} (permissions 600, git-ignored)."


def request_key(email: str) -> tuple[bool, str]:
    """Ask OpenAlex to issue a key for the user. Only call with the user's explicit consent."""
    body = json.dumps({"email": email, "agent": "literature-check skill"}).encode()
    req = urllib.request.Request("https://api.openalex.org/api-keys", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Idempotency-Key": str(uuid.uuid4()),
                                          "User-Agent": f"literature-check-skill/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:  # type: ignore[attr-defined]
        txt = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(txt)
        except json.JSONDecodeError:
            err = {}
        code = err.get("code") or err.get("error") or ""
        if e.code == 409 and "agent_key_exists" in txt:
            return False, ("This OpenAlex account already has a key that an AI assistant requested earlier, and OpenAlex "
                           "only ever shows that key to the assistant that asked for it (Settings shows just its last "
                           "4 characters). Two ways forward:\n"
                           "  a) Revoke it at https://openalex.org/settings/api, then run --request-key again; or\n"
                           "  b) Copy your own account key from https://openalex.org/settings/api (Show/Copy) "
                           "and paste it into " + str(skill_key_path()) + ".")
        if e.code == 409 and "activation_pending" in txt:
            return False, ("A key for this address is waiting for activation: click the link in the email "
                           "'Activate your OpenAlex API key' (OpenAlex resends it at most once a day). If you no longer "
                           "have that email, wait a day and request again, or sign up on openalex.org instead.")
        if e.code == 400:
            return False, f"OpenAlex cannot use this address ({code or txt[:150]}). Please check the email address."
        if e.code == 429:
            return False, ("OpenAlex refused: too many key requests from this network/email today. "
                           "Get the key manually instead:\n" + key_help())
        return False, f"OpenAlex answered HTTP {e.code}: {txt[:300]}"
    except Exception as e:  # noqa: BLE001
        return False, f"Request failed: {e}"
    if not data.get("api_key"):
        return False, f"Unexpected answer from OpenAlex: {json.dumps(data)[:300]}"
    p = save_key(data["api_key"], status=data.get("status", "pending_activation"), email=email,
                 requested=time.strftime("%Y-%m-%d"))
    return True, (f"Key issued and saved to {p}. OpenAlex has emailed {email} a link titled "
                  "'Activate your OpenAlex API key' (valid 7 days). The key starts working once that link is "
                  "clicked; until then the skill runs without a key.")


def install_deps() -> tuple[bool, str]:
    """pip install the optional packages; if the system Python is externally managed, use a private venv
    in LITCHECK_HOME/venv (picked up automatically by lc_common)."""
    pkgs = ["pypdf", "rapidocr", "onnxruntime"]
    p = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", *pkgs], capture_output=True, text=True)
    if p.returncode == 0:
        return True, "Installed into the current Python environment."
    venv = home_dir() / "venv"
    try:
        if not venv.exists():
            subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True, text=True)
        pip = venv / ("Scripts/pip.exe" if os.name == "nt" else "bin/pip")
        q = subprocess.run([str(pip), "install", "--quiet", *pkgs], capture_output=True, text=True, timeout=900)
        if q.returncode == 0:
            return True, f"Installed into private venv {venv} (used automatically by the skill)."
        return False, f"pip install failed in {venv}: {(q.stderr or q.stdout)[-600:]}"
    except Exception as e:  # noqa: BLE001
        return False, f"Could not install ({e}). Original pip error: {(p.stderr or p.stdout)[-400:]}"


# --------------------------------------------------------------------------- main


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--test-suite", action="store_true", help="run the whole development test suite instead of the smoke test")
    ap.add_argument("--no-live-tests", action="store_true")
    ap.add_argument("--expected-refs", type=int)
    ap.add_argument("--set-key")
    ap.add_argument("--request-key", metavar="EMAIL")
    ap.add_argument("--install-deps", action="store_true")
    ap.add_argument("--key-help", action="store_true", help="print how to get a key manually (creates the key file)")
    ap.add_argument("--check-key", action="store_true", help="validate the key the user put in config/openalex.json")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check-update", action="store_true", help="check for a newer version now (normally once a day)")
    a = ap.parse_args(argv)

    if a.key_help:
        print(key_help())
        return 0
    if a.check_key:
        ok, msg = check_key()
        print(msg)
        return 0 if ok else 2
    if a.set_key:
        ok, msg = set_key(a.set_key.strip())
        print(msg)
        return 0 if ok else 2
    if a.request_key:
        ok, msg = request_key(a.request_key.strip())
        print(msg)
        return 0 if ok else 2
    if a.install_deps:
        ok, msg = install_deps()
        print(msg)
        if not ok:
            return 2
        import importlib

        import lc_common

        lc_common._add_private_venv()
        importlib.invalidate_caches()
        a.full = True

    state_p = home_dir() / "onboarding.json"
    prev = json.loads(state_p.read_text()) if state_p.exists() else None
    fp = fingerprint()
    fresh = prev and prev.get("fingerprint") == fp and time.time() - prev.get("time", 0) < MAX_AGE_DAYS * 86400 \
        and prev.get("tests_ran")
    mode = "quick" if (fresh and not a.full) else "full"

    r = Report()
    check_python(r)
    check_filesystem(r)
    oa = check_openalex(r, a.expected_refs)
    upd = check_update(r, force=a.check_update)
    tests = {}
    if mode == "full":
        check_aux_network(r)
        check_pdf_support(r)
        if not a.skip_tests:
            tests = run_tests(r, live=oa["reachable"] and not a.no_live_tests, suite=a.test_suite)
    else:
        r.add("previous_full_check", "pass" if prev.get("status") == "ok" else "warn",
              f"Full check on {time.strftime('%Y-%m-%d', time.localtime(prev['time']))}: status {prev.get('status')}"
              + (f"; known problems: {'; '.join(prev.get('problems', []))[:400]}" if prev.get("problems") else ""))

    problems = [f"{c['name']}: {c['detail']}" for c in r.checks if c["status"] in ("warn", "fail") and c["name"] != "skill_update"]
    if mode == "quick" and prev:
        problems += [p for p in prev.get("problems", []) if not p.startswith(("network_openalex", "openalex_", "skill_update"))]
    status = r.worst if mode == "full" else ("ok" if r.worst == "ok" and prev.get("status") == "ok" else r.worst if r.worst != "ok" else prev.get("status"))
    result = {"status": status, "mode": mode, "time": time.time(), "fingerprint": fp, "version": VERSION,
              "harness_hint": {"python": sys.executable, "platform": platform.platform(),
                               "litcheck_home": str(home_dir())},
              "checks": r.checks, "openalex": oa, "update": upd, "needs_api_key": oa["needs_api_key"],
              "tests_ran": bool(tests) or bool(prev and prev.get("tests_ran") and mode == "quick"),
              "tests": tests.get("total") if tests else (prev or {}).get("tests"), "problems": problems}
    state_p.write_text(json.dumps(result, indent=2))

    if a.json:
        print(json.dumps(result, indent=2))
    else:
        icon = {"pass": "✅", "warn": "⚠️ ", "fail": "❌"}
        print(f"Literature-check onboarding ({mode} check) — overall: {status.upper()}\n")
        for c in r.checks:
            print(f"{icon[c['status']]} {c['name']}: {c['detail']}")
            if c["impact"] and c["status"] != "pass":
                print(f"     → {c['impact']}")
        if oa["needs_api_key"]:
            print("\nACTION NEEDED: the free no-key budget is not enough. Offer the user, in this order:\n"
                  "  1. Request a key on their behalf: needs their email address (sent to OpenAlex) and their consent.\n"
                  "     Then: lc_onboard.py --request-key <email>   (they click the activation link in the email)\n"
                  "  2. Otherwise they get one manually and put it in the key file themselves:\n"
                  + "\n".join("     " + ln for ln in key_help().splitlines()))
        print(f"\nState saved to {state_p}")
    return {"ok": 0, "warn": 1, "fail": 2}[status if status in ("ok", "warn", "fail") else "warn"]


if __name__ == "__main__":
    sys.exit(main())
