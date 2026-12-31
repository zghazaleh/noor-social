#!/usr/bin/env python3
"""verse_check_adapter.py — thin adapter to the shared Scholar verse check.

The social pipeline does NOT implement its own verse-text matching. Verse
integrity (every Arabic verse on a card/caption must be one of the 333 verified
verses, diacritics included, after Unicode NFC) is owned by Noor Literary
Scholar's shared check_verses(text), hosted by Noor Product in the private app
repo zghazaleh/Noor-Al-Hikmah-V1.1:

    shared/qa/check-verses.ts
    CLI: npx tsx shared/qa/check-verses-cli.ts <file>
         -> JSON on stdout, exit 1 on fail
         (a diacritics-only mismatch is reported separately from a missing verse)

This adapter runs that CLI as a subprocess and FAILS CLOSED when:
  - the app repo or the CLI file is missing,
  - npx/tsx is missing or the process cannot start,
  - the process times out,
  - stdout is not a JSON object,
  - the exit code is not 0, or the JSON does not clearly say "pass",
  - the JSON reports a diacritics-only mismatch (always a FAIL),
  - the JSON is ambiguous (no recognisable pass/fail verdict).

Configuration (environment):
  NOOR_APP_REPO             app repo checkout (default /workspace/ng-reports/app)
  NOOR_VERSE_CHECK_CLI      CLI path relative to the app repo
                            (default shared/qa/check-verses-cli.ts)
  NOOR_VERSE_CHECK_TIMEOUT  seconds (default 120)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_APP_REPO = "/workspace/ng-reports/app"
DEFAULT_CLI = "shared/qa/check-verses-cli.ts"
DEFAULT_TIMEOUT = 120

_PASS_WORDS = {"pass", "passed", "ok", "success"}
_FAIL_WORDS = {"fail", "failed", "error", "mismatch", "missing"}


@dataclass
class VerseCheckResult:
    passed: bool
    reason: str
    detail: str = ""
    raw: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"passed": self.passed, "reason": self.reason, "detail": self.detail}


def app_repo() -> Path:
    return Path(os.environ.get("NOOR_APP_REPO") or DEFAULT_APP_REPO)


def cli_path() -> Path:
    rel = os.environ.get("NOOR_VERSE_CHECK_CLI") or DEFAULT_CLI
    p = Path(rel)
    return p if p.is_absolute() else app_repo() / p


def _timeout() -> float:
    try:
        return float(os.environ.get("NOOR_VERSE_CHECK_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        return float(DEFAULT_TIMEOUT)


def _walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def _mentions_diacritics(obj) -> bool:
    for k, v in _walk(obj):
        kl = str(k).lower()
        if ("diacritic" in kl or "tashkeel" in kl) and v not in (False, None, 0, "", [], {}):
            return True
        if isinstance(v, str) and ("diacritic" in v.lower() or "tashkeel" in v.lower()):
            return True
    return False


def interpret(exit_code: int, stdout: str) -> VerseCheckResult:
    """Turn the CLI's exit code + stdout into a fail-closed verdict."""
    try:
        data = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return VerseCheckResult(False, "verse_check_non_json",
                                f"CLI exit {exit_code}; stdout is not JSON")
    if not isinstance(data, dict):
        return VerseCheckResult(False, "verse_check_non_json", "CLI JSON is not an object")
    if _mentions_diacritics(data):
        return VerseCheckResult(False, "verse_diacritics_mismatch",
                                "shared check reported a diacritics-only mismatch", data)
    verdict = None
    for key in ("pass", "passed", "ok", "success"):
        if isinstance(data.get(key), bool):
            verdict = data[key]
            break
    if verdict is None:
        for key in ("status", "result", "verdict"):
            v = data.get(key)
            if isinstance(v, str):
                vl = v.strip().lower()
                if vl in _PASS_WORDS:
                    verdict = True
                elif vl in _FAIL_WORDS or "mismatch" in vl or "missing" in vl:
                    verdict = False
                break
    if exit_code != 0:
        return VerseCheckResult(False, "verse_check_failed",
                                f"shared check exited {exit_code}", data)
    if verdict is True:
        return VerseCheckResult(True, "verse_check_passed", "", data)
    if verdict is False:
        return VerseCheckResult(False, "verse_check_failed",
                                "shared check returned fail with exit 0", data)
    return VerseCheckResult(False, "verse_check_ambiguous",
                            "shared check JSON has no recognisable pass/fail verdict", data)


def check_text(text: str, *, runner=None) -> VerseCheckResult:
    """Check Arabic verse text with the shared Scholar CLI. Fails closed."""
    try:
        cli = cli_path()
        repo = app_repo()
        if not repo.is_dir():
            return VerseCheckResult(False, "verse_check_unavailable",
                                    f"app repo not found: {repo} (set NOOR_APP_REPO)")
        if not cli.is_file():
            return VerseCheckResult(False, "verse_check_unavailable",
                                    f"shared verse check CLI not found: {cli}")
        npx = shutil.which("npx")
        if runner is None and not npx:
            return VerseCheckResult(False, "verse_check_unavailable", "npx not found on PATH")
        normalized = unicodedata.normalize("NFC", text or "")
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "verse.txt"
            f.write_text(normalized, encoding="utf-8")
            cmd = [npx or "npx", "tsx", str(cli), str(f)]
            run = runner or subprocess.run
            try:
                proc = run(cmd, cwd=str(repo), capture_output=True, text=True,
                           timeout=_timeout())
            except subprocess.TimeoutExpired:
                return VerseCheckResult(False, "verse_check_timeout",
                                        f"shared check timed out after {_timeout()}s")
            except OSError as exc:
                return VerseCheckResult(False, "verse_check_unavailable",
                                        f"could not start shared check: {exc}")
        return interpret(proc.returncode, proc.stdout or "")
    except Exception as exc:  # fail closed on anything unexpected
        return VerseCheckResult(False, "verse_check_error", f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    import sys
    src = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else sys.stdin.read()
    res = check_text(src)
    print(json.dumps(res.as_dict(), ensure_ascii=False))
    sys.exit(0 if res.passed else 1)
