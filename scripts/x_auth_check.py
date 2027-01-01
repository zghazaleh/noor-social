#!/usr/bin/env python3
"""
x_auth_check.py - one-time, manual, NON-POSTING X auth + media check.

Run only by .github/workflows/x-auth-check.yml (workflow_dispatch only).
Python 3 standard library only. Deliberately does NOT import post_today.py:
the few helpers it needs are copied below (see "Copied from post_today.py").
test_x_auth_check.py (CopyParityTests) compares the copies with post_today.py;
drift is caught when that file is run. ci.yml runs that offline suite in a
separate job; it does not run this live check.

Modes (argv[1]):
  gate        Validate inputs only. Reads no secrets, makes no network call.
  guard-pre   Fail closed unless X_ENABLED is off, this is attempt 1, we are
              outside the daily-post window, and no other daily-post or
              x-auth-check run is queued, pending, running, or overlapped
              this run. Uses GITHUB_TOKEN (actions: read) only. No X call.
  check       Refresh once -> persist rotated refresh token -> GET /2/users/me
              -> optional single tiny-PNG POST /2/media/upload. Never posts.
  guard-post  After check: report any daily-post / x-auth-check run queued
              during this run (it may hold the pre-rotation secret snapshot).

THE GUARD IS NOT ATOMIC. GitHub reads repository secrets when a run is
queued. A daily-post (or any other) run queued after guard-pre and before the
rotated refresh token is saved snapshots the OLD X_REFRESH_TOKEN, and nothing
here can stop that enqueue. guard-post only DETECTS such runs afterwards and
fails the job; it cannot refresh their snapshot. Therefore X_ENABLED must stay
off for the whole check and until every run flagged by guard-post has finished
(or been cancelled by a human), and old runs must never be re-run.

Outbound HTTP is restricted to an allowlist of exact URLs, and redirects are
never followed (any 3xx fails closed with no second request). X's create-post
endpoint is not on it, so this script cannot create a post even if mis-called. There is
no Instagram/Facebook code, URL or secret here.

Output: one line per mode, "X_AUTH_CHECK " + JSON of fixed, sanitised fields,
plus a "::error::<reason_code>" line on failure. No token, secret,
Authorization header, response body or exception message is ever printed.
On media HTTP 403 only, a documented missing-scopes body whose missing_scopes
list is solely media and/or media.write yields the fixed reason
media_http_403_missing_media_scope; every other media 403 stays media_http_403.
Duplicate JSON keys, pathological nesting, NaN/Infinity constants and malformed
bodies are generic. The body, type URI, scope list and other server strings
are never logged.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone

# --- endpoints (exact allowlist) --------------------------------------------
X_TOKEN_URL = "https://api.x.com/2/oauth2/token"
X_ME_URL = "https://api.x.com/2/users/me"
X_MEDIA_URL = "https://api.x.com/2/media/upload"
GITHUB_API = "https://api.github.com"
X_ALLOWED = frozenset({X_TOKEN_URL, X_ME_URL, X_MEDIA_URL})
EXPECTED_USERNAME = "nooralhikmaha"
CONSUMER_WORKFLOWS = ("daily-post.yml", "x-auth-check.yml")
# Daily cron is 15:30 UTC (19:30 Dubai). GitHub can start scheduled runs late,
# so refuse a generous window around it: 14:30-18:30 UTC.
DAILY_WINDOW_UTC = (14 * 60 + 30, 18 * 60 + 30)
HTTP_TIMEOUT = 30
REASON_RE = re.compile(r"[A-Za-z0-9_:.\-]{1,80}")
USERNAME_RE = re.compile(r"[A-Za-z0-9_]{1,15}")
USER_ID_RE = re.compile(r"[0-9]{1,25}")
# Exact documented problem type. Classification never copies this URI to output.
MISSING_SCOPES_TYPE = "https://api.x.com/2/problems/missing-scopes"
MEDIA_SCOPE_FAMILY = frozenset({"media", "media.write"})
MEDIA_HTTP_403 = "media_http_403"
MEDIA_HTTP_403_MISSING_MEDIA_SCOPE = "media_http_403_missing_media_scope"


class Interrupted(BaseException):
    """Raised from SIGTERM/SIGINT (workflow cancel)."""


class NotAllowed(Exception):
    """Outbound URL not on the allowlist."""


def _on_signal(signum, frame):  # pragma: no cover - exercised via raise in tests
    raise Interrupted()


# --- output ------------------------------------------------------------------
# Minimum pass/fail output only. Deliberately NOT emitted: OAuth scope string,
# username, user id, media id, tokens, credentials, headers, response bodies.
_FIELDS = ("mode", "result", "reason", "identity", "media", "username_matches",
           "media_id_present", "persisted", "blocking_runs")


def emit(rec: dict, out=None) -> None:
    out = out or sys.stdout
    clean = {}
    for k in _FIELDS:
        if k not in rec:
            continue
        v = rec[k]
        if isinstance(v, bool) or v is None:
            clean[k] = v
        elif k == "blocking_runs" and isinstance(v, list):
            clean[k] = [x for x in v if isinstance(x, int)][:20]
        elif isinstance(v, str):
            clean[k] = v if (len(v) <= 80 and REASON_RE.fullmatch(v)) else "redacted"
    print("X_AUTH_CHECK " + json.dumps(clean, sort_keys=True), file=out, flush=True)
    reason = clean.get("reason")
    if clean.get("result") != "ok" and isinstance(reason, str):
        print(f"::error::x_auth_check {reason}", file=out, flush=True)


def _bool_input(v) -> bool | None:
    s = (v or "").strip().lower()
    if s in ("true",):
        return True
    if s in ("false", ""):
        return False
    return None


def gate(env: dict) -> tuple[bool, str, bool, bool]:
    """(proceed, reason, identity, media). Reads ONLY the two input vars."""
    ident = _bool_input(env.get("CHECK_IDENTITY"))
    media = _bool_input(env.get("CHECK_MEDIA"))
    if ident is None or media is None:
        return False, "invalid_input", False, False
    if not ident and not media:
        return False, "nothing_requested", False, False
    if media and not ident:
        return False, "media_requires_identity", False, False
    return True, "ok", ident, media


# --- HTTP (stdlib, allowlisted) ----------------------------------------------
def _allowed(url: str) -> bool:
    if url in X_ALLOWED:
        return True
    p = urllib.parse.urlsplit(url)
    return (p.scheme == "https" and p.netloc == "api.github.com"
            and re.fullmatch(r"/repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/"
                             r"(runs/[0-9]+|workflows/(daily-post|x-auth-check)\.yml/runs)",
                             p.path) is not None)


class RedirectRefused(Exception):
    """A 3xx was returned. Never followed: no second request is made, so no
    Authorization / Basic header can reach a redirect target."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Replaces urllib's default redirect handler. Returning None from
    redirect_request makes urllib raise HTTPError(3xx) instead of following."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def build_opener(*extra_handlers) -> urllib.request.OpenerDirector:
    """Opener with redirects disabled and environment proxies ignored.
    extra_handlers exists only so offline tests can inject a fake transport."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect,
                                       *extra_handlers)


def http_request(method: str, url: str, headers: dict, body: bytes | None = None,
                 timeout: float = HTTP_TIMEOUT, opener=None) -> tuple[int, bytes]:
    """Single attempt, redirects never followed. Returns (status, body) for
    non-3xx statuses. Raises RedirectRefused on any 3xx, and raises on network
    error/timeout (callers treat both as failure and never retry)."""
    if not _allowed(url.split("?", 1)[0]):
        raise NotAllowed()
    if method == "POST" and url.split("?", 1)[0] == X_ME_URL:
        raise NotAllowed()
    opener = opener or build_opener()
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with opener.open(req, timeout=timeout) as r:
            status = getattr(r, "status", None) or r.getcode()
            if 300 <= int(status) < 400 or r.geturl() != url:
                raise RedirectRefused()
            return int(status), r.read(1_000_000)
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise RedirectRefused() from None
        try:
            data = e.read(100_000)
        except Exception:
            data = b""
        return e.code, data


def _status(v) -> str:
    """HTTP status for a reason code: a 3-digit int or 'unknown'. Nothing
    response-derived other than this number is ever placed in output."""
    return str(v) if isinstance(v, int) and not isinstance(v, bool) and 100 <= v <= 599 else "unknown"


def _json(raw: bytes):
    try:
        v = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    return v if isinstance(v, dict) else None


# A documented missing-scopes body nests two levels (object, then the
# missing_scopes array). Anything deeper than this is not that body. The bound
# is checked on the raw bytes because Python 3.14's json decoder no longer
# raises RecursionError on very deep nesting, so deep input must be rejected
# explicitly rather than relying on the parser to fail.
MAX_JSON_NESTING = 32


def _nesting_exceeds(raw, limit: int) -> bool:
    """True if containers nest deeper than limit. Brackets inside strings are ignored."""
    depth = 0
    in_string = False
    escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quote
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x7B, 0x5B):  # { [
            depth += 1
            if depth > limit:
                return True
        elif byte in (0x7D, 0x5D):  # } ]
            depth -= 1
    return False


def _json_object_no_duplicate_keys(raw):
    """Parse a JSON object, rejecting duplicate keys at any object level.

    json.loads keeps the last duplicate key, which would make a 403 body
    ambiguous. json.loads also accepts NaN, Infinity and -Infinity, which are
    not JSON. Any parse error, including RecursionError from deep nesting,
    returns None so the caller can fail closed to the generic status reason.
    """
    def no_dupes(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("duplicate_json_key")
            out[key] = value
        return out

    def reject_non_json_constant(name):
        raise ValueError("non_json_constant")

    try:
        if not isinstance(raw, (bytes, bytearray)):
            return None
        if _nesting_exceeds(raw, MAX_JSON_NESTING):
            return None
        v = json.loads(raw.decode("utf-8"), object_pairs_hook=no_dupes,
                       parse_constant=reject_non_json_constant)
    except Exception:
        return None
    return v if isinstance(v, dict) else None


def classify_media_http_403(raw) -> str:
    """Map a media-upload HTTP 403 body to a fixed reason. Never returns body text.

    Specific reason only when type is the exact documented missing-scopes URI
    and missing_scopes is a non-empty list of strings drawn only from
    {media, media.write}. Duplicate keys, deep nesting, NaN/Infinity constants,
    malformed JSON and any other shape keep the generic status reason.
    """
    payload = _json_object_no_duplicate_keys(raw)
    if payload is None:
        return MEDIA_HTTP_403
    if payload.get("type") != MISSING_SCOPES_TYPE:
        return MEDIA_HTTP_403
    missing = payload.get("missing_scopes")
    if not isinstance(missing, list) or not missing:
        return MEDIA_HTTP_403
    for item in missing:
        if not isinstance(item, str) or item not in MEDIA_SCOPE_FAMILY:
            return MEDIA_HTTP_403
    return MEDIA_HTTP_403_MISSING_MEDIA_SCOPE


# --- Copied from post_today.py (pinned by test_x_auth_check.CopyParityTests) --
def x_basic_auth(client_id: str, client_secret: str) -> str:
    """RFC 6749 §2.3.1: Basic base64(urlencode(id) : urlencode(secret))."""
    q = lambda v: urllib.parse.quote(v, safe="")
    raw = f"{q(client_id)}:{q(client_secret)}".encode()
    return "Basic " + base64.b64encode(raw).decode()


def resolve_media_id(payload: dict) -> tuple[str, str | None]:
    """Same contract as post_today.resolve_media_id."""
    found: list[str] = []
    containers = [payload]
    data_obj = payload.get("data")
    if isinstance(data_obj, dict):
        containers.append(data_obj)
    for container in containers:
        for key in ("id", "media_id", "media_id_string"):
            if key not in container:
                continue
            raw = container.get(key)
            if isinstance(raw, bool) or raw is None:
                continue
            if isinstance(raw, int):
                found.append(str(raw))
            elif isinstance(raw, str):
                if raw.strip():
                    found.append(raw.strip())
            else:
                return "", "media_id_ambiguous"
        if "media_ids" in container:
            raw_ids = container.get("media_ids")
            if not isinstance(raw_ids, list) or len(raw_ids) != 1:
                return "", "media_id_ambiguous"
            raw = raw_ids[0]
            if isinstance(raw, bool) or not isinstance(raw, (str, int)):
                return "", "media_id_ambiguous"
            found.append(str(raw).strip())
    uniq = []
    for item in found:
        if item and item not in uniq:
            uniq.append(item)
    if not uniq:
        return "", "media_id_missing"
    if len(uniq) > 1:
        return "", "media_id_ambiguous"
    media_id = uniq[0]
    if not re.fullmatch(r"[0-9]+", media_id):
        return "", "media_id_ambiguous"
    return media_id, None


def gh_secret_persist(value: str, env: dict, runner=None, which=None) -> tuple[bool, str]:
    """Store value as repo secret X_REFRESH_TOKEN via 'gh secret set' (stdin).

    Same argv/stdin contract as post_today.gh_secret_persist, but stricter:
    only X_GH_SECRETS_PAT (no GH_TOKEN fallback) and a minimal subprocess
    environment, so the X client secret / tokens never reach gh."""
    pat = (env.get("X_GH_SECRETS_PAT") or "").strip()
    repo = (env.get("GITHUB_REPOSITORY") or "").strip()
    if not pat:
        return False, "missing_X_GH_SECRETS_PAT"
    if not repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        return False, "missing_or_invalid_GITHUB_REPOSITORY"
    gh = (which or shutil.which)("gh")
    if not gh:
        return False, "missing_gh_binary"
    run = runner or subprocess.run
    sub_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "HOME": os.environ.get("HOME", "/tmp"),
               "GH_TOKEN": pat, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
    try:
        r = run([gh, "secret", "set", "X_REFRESH_TOKEN", "--repo", repo],
                input=value, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=sub_env, timeout=60)
    except subprocess.TimeoutExpired:
        return False, "gh_timeout"
    except Exception as exc:
        return False, f"gh_exception:{type(exc).__name__}"
    rc = getattr(r, "returncode", None)
    if rc != 0:
        return False, f"gh_exit_{rc}"
    return True, "ok"
# --- end copied helpers -------------------------------------------------------


def tiny_png() -> bytes:
    """Fixed 1x1 opaque white PNG, built locally. Never fetched."""
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\xff\xff", 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _multipart(fields: dict, file_field: str, filename: str, data: bytes, ctype: str):
    boundary = "noorxauthcheck7d1c"
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
                  f'filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n').encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# --- guard: secret-snapshot / concurrency ------------------------------------
def _ts(s) -> datetime | None:
    if not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def in_daily_window(now: datetime) -> bool:
    m = now.astimezone(timezone.utc).hour * 60 + now.astimezone(timezone.utc).minute
    return DAILY_WINDOW_UTC[0] <= m <= DAILY_WINDOW_UTC[1]


def evaluate_guard(*, phase: str, x_enabled_snapshot, run_attempt, self_run: dict,
                   consumer_runs: list, lists_complete: bool, now: datetime) -> tuple[bool, str, list]:
    """Pure decision, offline-testable.

    Point-in-time only: a run queued after this evaluation is invisible to it
    (see module docstring; the race cannot be closed here).
    Repository secrets are read when a workflow run is QUEUED (GitHub docs).
    A run of daily-post/x-auth-check that was queued before our rotation holds
    the old X_REFRESH_TOKEN; one that ran while we were queued may have rotated
    the token our snapshot holds. So fail closed unless we are provably alone.
    """
    if (str(x_enabled_snapshot or "").strip().lower()) == "true":
        return False, "x_enabled_must_be_off", []
    if str(run_attempt or "").strip() != "1":
        return False, "rerun_refused", []
    if not lists_complete:
        return False, "run_list_incomplete", []
    self_id = self_run.get("id")
    self_created = _ts(self_run.get("created_at"))
    if not isinstance(self_id, int) or self_created is None:
        return False, "self_run_unknown", []
    if phase == "pre" and in_daily_window(now):
        return False, "inside_daily_post_window", []
    blocking = []
    for r in consumer_runs:
        if not isinstance(r, dict) or r.get("id") == self_id:
            continue
        rid = r.get("id") if isinstance(r.get("id"), int) else -1
        status = r.get("status")
        created = _ts(r.get("created_at"))
        updated = _ts(r.get("updated_at"))
        if created is None or updated is None or not isinstance(status, str):
            return False, "run_record_unparseable", [rid]
        if status != "completed":
            blocking.append(rid)          # queued/pending/waiting/requested/in_progress
        elif updated >= self_created - timedelta(minutes=2):
            blocking.append(rid)          # finished after we were queued: overlap
    if blocking:
        reason = "other_token_consumer_active" if phase == "pre" else "consumer_queued_during_check"
        return False, reason, sorted(set(blocking))
    return True, "ok", []


MAX_RUN_PAGES = 10  # 1,000 runs per workflow; beyond that fail closed


def _list_all_runs(http, repo: str, wf: str, h: dict) -> tuple[list, bool]:
    """Fetch EVERY run of one workflow, 100 per page, and validate the list.
    Returns (runs, complete). complete is False (caller fails closed) when
    total_count is missing/invalid or changes between pages, a page is short
    or empty before total_count is reached, more runs than total_count come
    back, ids repeat, or MAX_RUN_PAGES is hit. HTTP/JSON errors raise."""
    runs: list = []
    seen: set = set()
    total = None
    for page in range(1, MAX_RUN_PAGES + 1):
        st, raw = http("GET", f"{GITHUB_API}/repos/{repo}/actions/workflows/{wf}/runs"
                              f"?per_page=100&page={page}", h)
        j = _json(raw) if st == 200 else None
        if j is None or not isinstance(j.get("workflow_runs"), list):
            raise ValueError(f"guard_list_http_{_status(st)}")
        t = j.get("total_count")
        if isinstance(t, bool) or not isinstance(t, int) or t < 0:
            return runs, False
        if total is None:
            total = t
        elif t != total:
            return runs, False
        batch = j["workflow_runs"]
        for r in batch:
            rid = r.get("id") if isinstance(r, dict) else None
            if not isinstance(rid, int) or isinstance(rid, bool) or rid in seen:
                return runs, False
            seen.add(rid)
            runs.append(r)
        if len(runs) > total:
            return runs, False
        if len(runs) == total:
            return runs, True
        if len(batch) < 100:
            return runs, False   # short page before total reached: inconsistent
    return runs, False


def fetch_guard_inputs(env: dict, http=http_request) -> tuple[dict, list, bool]:
    """LIVE only (workflow guard steps): GitHub REST reads with GITHUB_TOKEN.
    Never contacts X. Tests inject 'http'."""
    repo = (env.get("GITHUB_REPOSITORY") or "").strip()
    run_id = (env.get("GITHUB_RUN_ID") or "").strip()
    tok = (env.get("GUARD_GITHUB_TOKEN") or "").strip()
    if not (tok and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) and run_id.isdigit()):
        raise ValueError("guard_env_missing")
    h = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "noor-x-auth-check"}
    st, raw = http("GET", f"{GITHUB_API}/repos/{repo}/actions/runs/{run_id}", h)
    self_run = _json(raw) if st == 200 else None
    if not self_run:
        raise ValueError(f"guard_self_http_{_status(st)}")
    runs, complete = [], True
    for wf in CONSUMER_WORKFLOWS:
        page_runs, ok = _list_all_runs(http, repo, wf, h)
        runs.extend(page_runs)
        complete = complete and ok
    return self_run, runs, complete


def run_guard(phase: str, env: dict, *, http=http_request, now=None, out=None) -> int:
    if phase == "pre" and (env.get("GITHUB_REF") or "").strip() != "refs/heads/main":
        emit({"mode": "guard-pre", "result": "fail", "reason": "ref_not_main"}, out)
        return 1
    try:
        self_run, runs, complete = fetch_guard_inputs(env, http=http)
    except NotAllowed:
        emit({"mode": f"guard-{phase}", "result": "fail", "reason": "url_not_allowlisted"}, out); return 1
    except ValueError as e:
        code = str(e) if REASON_RE.fullmatch(str(e)) else "guard_error"
        emit({"mode": f"guard-{phase}", "result": "fail", "reason": code}, out); return 1
    except Exception as e:
        emit({"mode": f"guard-{phase}", "result": "fail", "reason": f"guard_request_failed:{type(e).__name__}"}, out); return 1
    ok, reason, blocking = evaluate_guard(
        phase=phase, x_enabled_snapshot=env.get("X_ENABLED_SNAPSHOT"),
        run_attempt=env.get("GITHUB_RUN_ATTEMPT"), self_run=self_run,
        consumer_runs=runs, lists_complete=complete,
        now=now or datetime.now(timezone.utc))
    emit({"mode": f"guard-{phase}", "result": "ok" if ok else "fail",
          "reason": reason, "blocking_runs": blocking}, out)
    if ok and phase == "pre" and env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("ok=true\n")
    return 0 if ok else 1


# --- the check ---------------------------------------------------------------
def run_check(env: dict, *, http=http_request, persist=None, out=None, which=None) -> int:
    rec = {"mode": "check", "identity": "not_run", "media": "not_requested", "persisted": False}

    def done(result: str, reason: str) -> int:
        rec.update(result=result, reason=reason)
        emit(rec, out)
        return 0 if result == "ok" else 1

    proceed, why, want_ident, want_media = gate(env)
    if not proceed:
        return done("fail" if why != "nothing_requested" else "skipped", why)
    if want_media:
        rec["media"] = "not_run"
    if (env.get("X_AUTH_GUARD_PASSED") or "").strip() != "true":
        return done("fail", "guard_not_passed")
    if (str(env.get("X_ENABLED_SNAPSHOT") or "").strip().lower()) == "true":
        return done("fail", "x_enabled_must_be_off")
    cid = (env.get("X_CLIENT_ID") or "").strip()
    csec = (env.get("X_CLIENT_SECRET") or "").strip()
    rtok = (env.get("X_REFRESH_TOKEN") or "").strip()
    if not (cid and csec and rtok):
        return done("fail", "missing_x_oauth2_secrets")
    which = which or shutil.which
    persist = persist or (lambda v: gh_secret_persist(v, env, which=which))
    # Local persistence prerequisites BEFORE any X request (the refresh token is
    # single-use). This cannot prove the PAT can actually write the secret;
    # if gh secret set fails after refresh, X needs a fresh authorization.
    if not (env.get("X_GH_SECRETS_PAT") or "").strip():
        return done("fail", "missing_X_GH_SECRETS_PAT")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", (env.get("GITHUB_REPOSITORY") or "").strip()):
        return done("fail", "missing_or_invalid_GITHUB_REPOSITORY")
    if not which("gh"):
        return done("fail", "missing_gh_binary")

    # 1) Refresh: exactly one attempt, never retried.
    body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": rtok}).encode()
    try:
        status, raw = http("POST", X_TOKEN_URL,
                           {"Authorization": x_basic_auth(cid, csec),
                            "Content-Type": "application/x-www-form-urlencoded"}, body)
    except Interrupted:
        return done("fail", "refresh_interrupted_ambiguous")
    except NotAllowed:
        return done("fail", "url_not_allowlisted")
    except Exception as exc:
        return done("fail", f"refresh_ambiguous:{type(exc).__name__}")
    payload = _json(raw) or {}
    new_rt = payload.get("refresh_token")
    has_rt = isinstance(new_rt, str) and bool(new_rt.strip())
    is_200 = isinstance(status, int) and not isinstance(status, bool) and status == 200
    if not is_200:
        # Never persist on a non-200, whatever the body says, and never retry.
        if has_rt:
            # Ambiguous: X may or may not have rotated. The stored secret is left
            # unchanged. Recovery guidance is in docs/x-auth-check-review.md.
            return done("fail", f"refresh_non_200_with_refresh_token:{_status(status)}")
        # Status only. The response's "error"/"error_description" are never used.
        return done("fail", f"refresh_http_{_status(status)}")
    if not has_rt:
        return done("fail", "refresh_no_rotated_token")
    # 2) HTTP 200 with a rotated token: durable persistence BEFORE any other X call.
    try:
        ok, pwhy = persist(new_rt.strip())
    except Interrupted:
        return done("fail", "persist_interrupted_ambiguous")
    except Exception as exc:
        ok, pwhy = False, f"persist_exception:{type(exc).__name__}"
    if not ok:
        pwhy = pwhy if REASON_RE.fullmatch(str(pwhy)) else "unknown"
        return done("fail", f"rotated_token_persist_failed:{pwhy}")
    rec["persisted"] = True
    access = payload.get("access_token")
    if not isinstance(access, str) or not access.strip():
        return done("fail", "refresh_missing_access_token")
    # The refresh response's "scope" is intentionally ignored and never logged.
    # Media permission is shown only by the optional upload result below.

    auth = {"Authorization": f"Bearer {access.strip()}", "User-Agent": "noor-x-auth-check"}
    # 3) Identity.
    try:
        st, raw = http("GET", X_ME_URL, auth)
    except Interrupted:
        rec["identity"] = "failed"; return done("fail", "identity_interrupted")
    except Exception as exc:
        rec["identity"] = "failed"; return done("fail", f"identity_request_failed:{type(exc).__name__}")
    if st != 200:
        rec["identity"] = "failed"; return done("fail", f"identity_http_{_status(st)}")
    data = (_json(raw) or {}).get("data")
    uname = data.get("username") if isinstance(data, dict) else None
    uid = data.get("id") if isinstance(data, dict) else None
    if not (isinstance(uname, str) and USERNAME_RE.fullmatch(uname)
            and isinstance(uid, str) and USER_ID_RE.fullmatch(uid)):
        rec["identity"] = "failed"; return done("fail", "identity_response_invalid")
    rec["username_matches"] = (uname.lower() == EXPECTED_USERNAME)
    if not rec["username_matches"]:
        rec["identity"] = "mismatch"; return done("fail", "identity_username_mismatch")
    rec["identity"] = "ok"
    if not want_media:
        return done("ok", "ok")

    # 4) Media: one fixed tiny PNG, one attempt, no post.
    mbody, ctype = _multipart({"media_category": "tweet_image"}, "media", "check.png",
                              tiny_png(), "image/png")
    try:
        st, raw = http("POST", X_MEDIA_URL, dict(auth, **{"Content-Type": ctype}), mbody)
    except Interrupted:
        rec["media"] = "failed"; return done("fail", "media_interrupted")
    except Exception as exc:
        rec["media"] = "failed"; return done("fail", f"media_request_failed:{type(exc).__name__}")
    if st not in (200, 201):
        rec["media"] = "failed"
        if isinstance(st, int) and not isinstance(st, bool) and st == 403:
            return done("fail", classify_media_http_403(raw))
        return done("fail", f"media_http_{_status(st)}")
    j = _json(raw)
    if j is None:
        rec["media"] = "failed"; return done("fail", "media_invalid_json")
    _, problem = resolve_media_id(j)
    if problem:
        rec["media"] = "failed"; return done("fail", problem)
    rec.update(media="ok", media_id_present=True)
    return done("ok", "ok")


def main(argv=None, env=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = dict(os.environ) if env is None else env
    mode = argv[0] if argv else ""
    try:
        if mode == "gate":
            proceed, why, _, _ = gate(env)
            emit({"mode": "gate", "result": "ok" if proceed else ("skipped" if why == "nothing_requested" else "fail"),
                  "reason": why})
            if proceed and env.get("GITHUB_OUTPUT"):
                with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                    f.write("proceed=true\n")
            return 0 if why in ("ok", "nothing_requested") else 1
        if mode == "guard-pre":
            return run_guard("pre", env)
        if mode == "guard-post":
            return run_guard("post", env)
        if mode == "check":
            return run_check(env)
        emit({"mode": "unknown", "result": "fail", "reason": "unknown_mode"})
        return 2
    except BaseException as exc:  # never print a traceback (could echo values)
        emit({"mode": "unknown", "result": "fail", "reason": f"unexpected:{type(exc).__name__}"})
        return 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    sys.exit(main())
