#!/usr/bin/env python3
"""
post_today.py — fail-closed daily Instagram verse publisher for GitHub Actions.

Reads today's entry from broadcast-queue.json (Asia/Dubai unless POST_DATE is
set). Posts only if every gate passes. Never substitutes another poem ID,
never invents verse text, never posts a missing card.

Fail-closed gates (any miss → exit 1, no post):
  - no queue entry for today (poem_id missing)
  - entry has no poem_id, or is disabled
  - poem_id is on the hard denylist (even if also on the allowlist)
  - poem_id is not in authenticated-ids.json
  - allowlist fails integrity (count != 83 or denylist intersection)
  - card_path is missing, is not cards/{id}.png, or HEAD of
    CARD_BASE_URL + card_path is not HTTP 200 with an image/png content-type
  - caption cannot be authenticated (verse not on the queue entry and/or
    not present on the live poem page)

Idempotency (exit 0, no second post):
  - Instagram already has a status=='posted' row in post-log.jsonl for
    today's queue date (channel omitted or 'instagram'). dry_run / error /
    X / Facebook rows do not count. A delayed run that starts after Dubai
    midnight still selects the new Dubai date; skipping an already-posted
    queue date is what stops a second publish. Pinning the date at start
    only helps a run that begins before Dubai midnight and finishes after.

Fail-closed post-log (exit 1, no Instagram publish):
  - post-log.jsonl is missing or unreadable
  - any line in post-log.jsonl cannot be parsed (that line could be the
    posted row)

Caption policy (safer option: fail closed, never invent Arabic):
  - Captions may only reuse fields already on the queue entry.
  - If the entry has Arabic, it must appear on
    https://nooralhikmah.com/poems/{id} (JSON-LD ``text``). Mismatch or
    fetch failure → no post. Do not fall back to /today (that page is a
    different daily verse).
  - Extra Arabic in the caption that is not the queued verse or a known
    hashtag/label → no post.
  - If there is no Arabic on the queue, post the image with a safe
    template (poet + live poem URL + hashtags) that contains no verse.

Site cards are not in this repo. A local-file check would block every post.
The card gate is a HEAD of the public URL.

Config via environment (GitHub Actions secrets / workflow env):
  IG_ACCESS_TOKEN  — Instagram Graph API long-lived token        (secret)
  IG_USER_ID       — Instagram business account id               (secret)
  CARD_BASE_URL    — public site base with trailing slash, e.g.
                     https://nooralhikmah.com/
  FB_PAGE_ID       — Facebook Page id for cross-post (optional; needs a token
                     with pages_manage_posts — IG-only tokens cannot post)
  FB_ACCESS_TOKEN  — token with pages_manage_posts (defaults to IG_ACCESS_TOKEN)
  X_CLIENT_ID, X_CLIENT_SECRET, X_REFRESH_TOKEN
                   — X (@nooralhikmaha) OAuth 2.0 user context (preferred when
                     all three are set). The refresh token is exchanged for a
                     2-hour access token; X rotates the refresh token, so the
                     new one is written (mode 0600) to X_REFRESH_TOKEN_OUT_FILE
                     immediately after refresh, before any post.
  X_ENABLED        — "true" to enable X at all (default: disabled; no refresh,
                     no X post, missing/partial X secrets ignored)
  X_REFRESH_TOKEN_OUT_FILE — where to write the rotated refresh token
                     (default /tmp/x_refresh_token.new; must be writable)
  X_GH_SECRETS_PAT — fine-grained PAT (this repo, Secrets: read and write) used
                     ONLY for the gh secret set X_REFRESH_TOKEN subprocess that
                     durably stores a rotated refresh token before any X post.
                     Required when GITHUB_ACTIONS=true or
                     X_REQUIRE_DURABLE_PERSIST=true (falls back to GH_TOKEN).
  X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET
                   — X (@nooralhikmaha) OAuth 1.0a user keys (fallback)
  DRY_RUN          — "true" to resolve + print without posting    (optional)
  POST_DATE        — ISO date override (default: today, Asia/Dubai) (optional)
  SKIP_LIVE_CAPTION — "true" to skip the live poem-page check     (tests only)

Exit codes: 0 = posted or successful dry-run;
            1 = miss, misconfig, or API failure.
"""
from __future__ import annotations

import json
import os
import base64
import hashlib
import hmac
import re
import sys
import shutil
import subprocess
import time
import uuid
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Callable

DUBAI = timezone(timedelta(hours=4))
ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "broadcast-queue.json"
ALLOWLIST = ROOT / "authenticated-ids.json"
LOG = ROOT / "post-log.jsonl"
X_LEDGER = ROOT / "x-publish-ledger.jsonl"
GRAPH = os.environ.get("IG_GRAPH_BASE", "https://graph.facebook.com/v21.0")
SITE_ORIGIN = "https://nooralhikmah.com"
HEAD_TIMEOUT = 20
HEAD_UA = "noor-social-post-today/1.0"
PNG_TYPES = frozenset({"image/png", "image/x-png"})
EXPECTED_ALLOWLIST_COUNT = 83

# Hard denylist — never post, even if the ID is on the allowlist or queue.
# Qabbani shipping leaks, generated cluster, and known off-list IDs.
DENYLIST: frozenset[str] = frozenset(
    {str(i) for i in range(1370, 1374)}  # Qabbani shipping 1370–1373
    | {str(i) for i in range(1491, 1494)}  # Qabbani shipping 1491–1493
    | {"1607", "1608"}  # Qabbani shipping
    | {str(i) for i in range(1851, 1858)}  # generated cluster 1851–1857
    | {"1507", "1543", "1858"}  # known off-list
)

# Arabic tokens allowed in a caption besides the queued verse itself.
SAFE_ARABIC_TOKENS = frozenset({
    "نور_الحكمة",
    "الشعر_العربي",
    "شعر",
    "بيت",
    "اليوم",
    "النوع",
})

_ARABIC_TOKEN = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF_]+"
)
_JSONLD_RE = re.compile(
    r'<script type="application/ld\+json">(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)

HeadFn = Callable[[str], tuple[int | None, str]]
FetchFn = Callable[[str], tuple[int | None, str]]


def log(rec: dict) -> None:
    rec["logged_at"] = datetime.now(timezone.utc).isoformat()
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in rec.items() if k != "caption"}, ensure_ascii=False))


def expected_card_path(poem_id: str) -> str:
    return f"cards/{poem_id}.png"


def poem_page_url(poem_id: str) -> str:
    return f"{SITE_ORIGIN}/poems/{poem_id}"


def is_denylisted(poem_id: str) -> bool:
    return str(poem_id).strip() in DENYLIST


def normalize_verse(text: str) -> str:
    return " ".join((text or "").split())


def arabic_tokens(text: str) -> list[str]:
    return _ARABIC_TOKEN.findall(text or "")


def allowlist_integrity_error(ids: set[str]) -> str | None:
    """Return a reason if the allowlist is not the 83-ID Batch 0 pre-1923 certified set."""
    if len(ids) != EXPECTED_ALLOWLIST_COUNT:
        return (
            f"allowlist count is {len(ids)}, expected {EXPECTED_ALLOWLIST_COUNT} "
            "— refuse to post rather than invent or drop IDs"
        )
    overlap = sorted(ids & DENYLIST)
    if overlap:
        return f"allowlist intersects denylist: {overlap}"
    return None


def load_allowlist(path: Path = ALLOWLIST) -> set[str]:
    if not path.is_file():
        raise FileNotFoundError(f"allowlist missing: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("ids")
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"allowlist empty or malformed: {path}")
    ids = {str(i).strip() for i in raw if str(i).strip()}
    if len(ids) != len(raw):
        raise ValueError(f"allowlist has blank or duplicate IDs: {path}")
    err = allowlist_integrity_error(ids)
    if err:
        raise ValueError(err)
    return ids


def entry_for(target: str, queue_path: Path = QUEUE) -> dict | None:
    data = json.loads(queue_path.read_text(encoding="utf-8"))
    for e in data.get("queue", []):
        if (e.get("scheduled_for") or "")[:10] == target:
            return e
    return None


def load_queue(queue_path: Path = QUEUE) -> list[dict]:
    data = json.loads(queue_path.read_text(encoding="utf-8"))
    rows = data.get("queue", [])
    if not isinstance(rows, list):
        raise ValueError(f"queue malformed: {queue_path}")
    return rows


def public_card_url(card_path: str, base: str | None = None) -> str:
    if base is None:
        base = os.environ.get("CARD_BASE_URL", "")
    return base.rstrip("/") + "/" + card_path.lstrip("./")


def is_png_content_type(content_type: str) -> bool:
    mime = (content_type or "").split(";")[0].strip().lower()
    return mime in PNG_TYPES


def head_card_url(url: str, timeout: float = HEAD_TIMEOUT) -> tuple[int | None, str]:
    """HEAD a public card URL. Returns (status, content-type). Never raises."""
    req = urllib.request.Request(
        url,
        method="HEAD",
        headers={"User-Agent": HEAD_UA},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.headers.get("Content-Type", "") or ""
    except urllib.error.HTTPError as exc:
        ctype = ""
        if exc.headers is not None:
            ctype = exc.headers.get("Content-Type", "") or ""
        return int(exc.code), ctype
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, ""


def fetch_url(url: str, timeout: float = HEAD_TIMEOUT) -> tuple[int | None, str]:
    """GET a public URL. Returns (status, body text). Never raises."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": HEAD_UA},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return int(resp.status), body
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return int(exc.code), body
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, ""


def extract_poem_jsonld_text(html: str) -> str | None:
    for match in _JSONLD_RE.finditer(html or ""):
        raw = match.group(1).strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            text = data.get("text")
            if isinstance(text, str) and text.strip():
                return text
    return None


def missing_ig_secrets(token: str | None, ig_id: str | None) -> bool:
    return not (token or "").strip() or not (ig_id or "").strip()


# ---------------------------------------------------------------------------
# Cross-posting (Facebook Page, X). Runs only AFTER Instagram succeeded, uses
# only fields already on the queue row, and is skipped when its secrets are
# unset. A failure here never un-posts Instagram; it is logged and the run
# exits non-zero so the Actions job is visibly red.
# ---------------------------------------------------------------------------
X_LIMIT = 280
X_URL_WEIGHT = 23
X_TWEET_URL = "https://api.x.com/2/tweets"
X_MEDIA_URL = "https://api.x.com/2/media/upload"

URL_IN_TEXT = re.compile(r"https?://|www\.|nooralhikmah\.com", re.I)


def x_weighted_len(text: str) -> int:
    return len(re.sub(r"https?://\S+", "x" * X_URL_WEIGHT, text))


def x_text(entry: dict) -> str:
    """Root-tweet text: Arabic verse + poet, plus the English translation only
    when it fits. Never includes a URL. The poem link belongs in the reply."""
    arabic = (entry.get("arabic") or "").strip()
    poet = (entry.get("poet") or "").strip()
    english = (entry.get("english") or "").strip()
    attribution = ("— " + poet) if poet else ""
    compact = "\n".join(p for p in (arabic, attribution) if p)
    full = "\n\n".join(p for p in (arabic, english, attribution) if p)
    text = full if english and x_weighted_len(full) <= X_LIMIT else compact
    if URL_IN_TEXT.search(text):
        text = URL_IN_TEXT.sub("", text)
        text = re.sub(r"[ \t]+", " ", text).strip()
    return text


def x_root_has_url(text: str) -> bool:
    return bool(URL_IN_TEXT.search(text or ""))


def x_reply_text(entry: dict) -> str:
    """Clean poem link for the reply tweet. No tracking query."""
    pid = str(entry.get("poem_id") or "").strip()
    return f"https://nooralhikmah.com/poems/{pid}"


def oauth1_header(method: str, url: str, creds: dict, extra: dict | None = None,
                  nonce: str | None = None, ts: str | None = None) -> str:
    """RFC 5849 HMAC-SHA1 header. 'extra' = body/query params that must be signed
    (empty for JSON and multipart bodies)."""
    oauth = {
        "oauth_consumer_key": creds["api_key"],
        "oauth_nonce": nonce or uuid.uuid4().hex,
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": ts or str(int(time.time())),
        "oauth_token": creds["access_token"],
        "oauth_version": "1.0",
    }
    q = lambda v: urllib.parse.quote(str(v), safe="~")
    params = {**oauth, **(extra or {})}
    norm = "&".join(f"{q(k)}={q(v)}" for k, v in sorted(params.items()))
    base = "&".join([method.upper(), q(url), q(norm)])
    key = f"{q(creds['api_secret'])}&{q(creds['access_token_secret'])}"
    sig = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    oauth["oauth_signature"] = sig
    return "OAuth " + ", ".join(f'{q(k)}="{q(v)}"' for k, v in sorted(oauth.items()))


def x_creds_from_env(env: dict | None = None) -> dict | None:
    env = os.environ if env is None else env
    c = {"api_key": env.get("X_API_KEY", ""), "api_secret": env.get("X_API_SECRET", ""),
         "access_token": env.get("X_ACCESS_TOKEN", ""),
         "access_token_secret": env.get("X_ACCESS_TOKEN_SECRET", "")}
    return c if all(v.strip() for v in c.values()) else None


# --- X OAuth 2.0 user context (PKCE + refresh token) -------------------------
X_TOKEN_URL = "https://api.x.com/2/oauth2/token"
X_OAUTH2_ENV = ("X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN")
DEFAULT_REFRESH_OUT = "/tmp/x_refresh_token.new"


def x_oauth2_from_env(env: dict | None = None) -> dict | None:
    env = os.environ if env is None else env
    c = {k: (env.get(k) or "").strip() for k in X_OAUTH2_ENV}
    if not all(c.values()):
        return None
    return {"client_id": c["X_CLIENT_ID"], "client_secret": c["X_CLIENT_SECRET"],
            "refresh_token": c["X_REFRESH_TOKEN"],
            "out_file": (env.get("X_REFRESH_TOKEN_OUT_FILE") or "").strip() or DEFAULT_REFRESH_OUT}


def x_basic_auth(client_id: str, client_secret: str) -> str:
    """RFC 6749 §2.3.1: Basic base64(urlencode(id) : urlencode(secret))."""
    q = lambda v: urllib.parse.quote(v, safe="")
    raw = f"{q(client_id)}:{q(client_secret)}".encode()
    return "Basic " + base64.b64encode(raw).decode()


def write_private(path: str, value: str) -> None:
    """Atomically write value to path with mode 0600."""
    p = Path(path)
    if p.parent and not p.parent.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, value.encode())
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    os.replace(tmp, p)
    os.chmod(p, 0o600)


def scrub_file(path: str) -> None:
    """Best-effort removal of a temp token file. Never raises."""
    if not path:
        return
    try:
        Path(path).unlink()
    except OSError:
        pass


def durable_persistence_required(env: dict) -> bool:
    """On GitHub Actions (or X_REQUIRE_DURABLE_PERSIST=true) a rotated refresh
    token must be saved to the repository secret before any X post."""
    return ((env.get("GITHUB_ACTIONS") or "").strip().lower() == "true"
            or (env.get("X_REQUIRE_DURABLE_PERSIST") or "").strip().lower() == "true")


def gh_secret_persist(value: str, env: dict | None = None, runner=None) -> tuple[bool, str]:
    """Durably store value as repository secret X_REFRESH_TOKEN via gh.

    The value is piped on stdin (never argv) and never printed or logged.
    The PAT is passed only to the gh subprocess environment as GH_TOKEN.
    Returns (ok, reason_code)."""
    env = os.environ if env is None else env
    pat = (env.get("X_GH_SECRETS_PAT") or env.get("GH_TOKEN") or "").strip()
    repo = (env.get("GITHUB_REPOSITORY") or "").strip()
    if not pat:
        return False, "missing_X_GH_SECRETS_PAT"
    if not repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        return False, "missing_or_invalid_GITHUB_REPOSITORY"
    gh = shutil.which("gh")
    if not gh:
        return False, "missing_gh_binary"
    run = runner or subprocess.run
    sub_env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    sub_env["GH_TOKEN"] = pat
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


def refresh_x_oauth2(cfg: dict, post_fn=None, *, persist_fn=None,
                     durable_required: bool = False) -> tuple[str | None, str]:
    """Exchange the refresh token for an access token.

    If X returns a rotated refresh token it is written (0600, atomically) to
    cfg['out_file'] and then, when durable persistence is required or a
    persist_fn is given, stored durably via persist_fn BEFORE this returns and
    therefore before any X post. The temp file is always scrubbed in a finally
    block once durable persistence was attempted. If durable persistence fails,
    returns (None, 'rotated_token_persist_failed:<reason>') and the caller must
    not post. No token value is ever printed or logged.
    """
    out_file = (cfg.get("out_file") or "").strip()
    if not out_file:
        return None, "rotation_out_file_missing"
    if post_fn is None:
        import requests
        post_fn = requests.post
    try:
        r = post_fn(X_TOKEN_URL,
                    data={"grant_type": "refresh_token", "refresh_token": cfg["refresh_token"]},
                    headers={"Authorization": x_basic_auth(cfg["client_id"], cfg["client_secret"]),
                             "Content-Type": "application/x-www-form-urlencoded"},
                    timeout=60)
    except Exception as exc:  # network error: outcome unknown, never post
        return None, f"refresh_request_failed:{type(exc).__name__}"

    rotated_written = False
    try:
        invalid_json = False
        try:
            payload = r.json()
        except Exception:
            payload, invalid_json = None, True
        if not invalid_json and not isinstance(payload, dict):
            invalid_json = True
        if invalid_json:
            payload = {}

        status_code = getattr(r, "status_code", None)
        rotated = False
        new_refresh = payload.get("refresh_token")
        if isinstance(new_refresh, str) and new_refresh.strip():
            try:
                write_private(out_file, new_refresh.strip())
            except OSError as exc:
                return None, f"rotated_token_write_failed:{type(exc).__name__}"
            rotated = rotated_written = True
            if durable_required or persist_fn is not None:
                if persist_fn is None:
                    ok, why = False, "no_persist_fn"
                else:
                    try:
                        ok, why = persist_fn(new_refresh.strip())
                    except Exception as exc:
                        ok, why = False, f"persist_exception:{type(exc).__name__}"
                if not ok:
                    return None, f"rotated_token_persist_failed:{why}"
        elif durable_required and status_code == 200:
            # Cannot tell whether X rotated server-side; do not risk posting
            # while the stored token may already be stale.
            return None, "refresh_no_rotated_token_when_durable_required"

        if invalid_json:
            return None, "refresh_invalid_json"
        if status_code != 200:
            err = payload.get("error") if isinstance(payload.get("error"), str) else ""
            err = err if re.fullmatch(r"[a-z_]{1,40}", err or "") else ""
            code = status_code if isinstance(status_code, int) else "unknown"
            return None, f"refresh_http_{code}{':' + err if err else ''}" + ("_rotated" if rotated else "")
        access = payload.get("access_token")
        if not isinstance(access, str) or not access.strip():
            return None, "refresh_missing_access_token" + ("_rotated" if rotated else "")
        return access, "ok"
    finally:
        if rotated_written and (durable_required or persist_fn is not None):
            scrub_file(out_file)


def rotation_output_problem(out_file: str) -> str | None:
    """Return a reason if the rotated refresh token could not be written to
    out_file, else None. Probes by creating and removing a 0600 temp file in
    the target directory; never touches the token itself."""
    if not out_file:
        return "rotation_out_file_missing"
    p = Path(out_file)
    if p.exists() and p.is_dir():
        return "rotation_out_file_is_directory"
    parent = p.parent if str(p.parent) else Path(".")
    if not parent.is_dir():
        return "rotation_out_dir_missing"
    probe = parent / f".{p.name}.probe{os.getpid()}"
    try:
        fd = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
    except OSError as exc:
        return f"rotation_out_not_writable:{type(exc).__name__}"
    finally:
        scrub_file(str(probe))
    if p.exists() and not os.access(p, os.W_OK):
        return "rotation_out_not_writable:ExistingFileReadOnly"
    return None


def x_enabled(env: dict | None = None) -> bool:
    """X posting is opt-in: only X_ENABLED=true (case-insensitive) enables it."""
    env = os.environ if env is None else env
    return (env.get("X_ENABLED") or "").strip().lower() == "true"


def is_instagram_log_record(rec: dict) -> bool:
    """True for Instagram channel rows.

    Historical Instagram posts omit ``channel``; newer rows may set
    ``channel`` to ``instagram``. X and Facebook rows always set theirs.
    """
    if not isinstance(rec, dict):
        return False
    ch = rec.get("channel")
    return ch in (None, "", "instagram")


class InstagramPostLogError(ValueError):
    """post-log.jsonl cannot be trusted for Instagram idempotency.

    Missing, unreadable, or unparseable — the caller must fail closed and
    must not publish to Instagram.
    """


def ig_instagram_log_status(
    target: str, log_path: Path | None = None,
) -> tuple[str | None, str]:
    """Inspect post-log.jsonl for Instagram queue-date idempotency.

    Returns ``(kind, why)``:
      - ``(\"posted\", \"date\")`` — an Instagram posted row matches ``target``
      - ``(None, \"\")`` — log is readable and this date is not posted
      - ``(\"unreadable\", reason)`` — missing, unreadable, or a line cannot
        be parsed. Callers must fail closed; that line could be the posted
        row, so treating it as \"not posted\" would allow a duplicate.

    dry_run / error / miss / X / Facebook rows do not count as posted.
    Empty lines are skipped. A parsed JSON value that is not an object is
    treated as unparseable for the same fail-closed reason.
    """
    path = LOG if log_path is None else log_path
    if not path.is_file():
        return "unreadable", "missing"
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "unreadable", f"unreadable:{type(exc).__name__}"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "unreadable", "unreadable:UnicodeDecodeError"
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            rec = json.loads(stripped)
        except ValueError:
            return "unreadable", f"unparseable_line:{lineno}"
        if not isinstance(rec, dict):
            return "unreadable", f"unparseable_line:{lineno}"
        if not is_instagram_log_record(rec):
            continue
        if rec.get("status") != "posted":
            continue
        if rec.get("date") == target:
            return "posted", "date"
    return None, ""


def ig_already_posted(target: str, log_path: Path | None = None) -> str | None:
    """Instagram queue-date idempotency from post-log.jsonl.

    Returns ``\"date\"`` if any Instagram ``status=='posted'`` row matches
    ``date==target``; else None when the log is readable and the date is
    free. Raises InstagramPostLogError if the file is missing, unreadable,
    or contains an unparseable line — never treat those cases as
    \"not posted\".

    This is the guard against a delayed scheduled run that starts after
    Dubai midnight and would otherwise republish a queue date an earlier
    delayed run already posted.
    """
    kind, why = ig_instagram_log_status(target, log_path)
    if kind == "unreadable":
        raise InstagramPostLogError(why)
    return "date" if kind == "posted" else None


def x_log_block(target: str, poem_id=None, log_path: Path | None = None) -> tuple[str | None, str | None]:
    """Per-channel X idempotency from post-log.jsonl.

    Returns (kind, matched_on). kind is 'ambiguous' if any channel=='x',
    status=='ambiguous' entry matches date==target or poem_id; else 'posted'
    if a status=='posted' X entry matches; else (None, None).
    Unparseable lines are ignored."""
    path = LOG if log_path is None else log_path
    if not path.is_file():
        return None, None
    pid = str(poem_id).strip() if poem_id not in (None, "") else None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None, None
    posted = None
    ambiguous = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("channel") != "x":
            continue
        st = rec.get("status")
        if st not in ("posted", "ambiguous"):
            continue
        if rec.get("date") == target:
            why = "date"
        elif pid is not None and str(rec.get("poem_id") or "").strip() == pid:
            why = "poem_id"
        else:
            continue
        if st == "ambiguous":
            ambiguous = ambiguous or why
        else:
            posted = posted or why
    if ambiguous:
        return "ambiguous", ambiguous
    if posted:
        return "posted", posted
    return None, None


def x_already_posted(target: str, poem_id=None, log_path: Path | None = None) -> str | None:
    """Back-compat helper: matched_on if a posted X entry exists, else None."""
    kind, why = x_log_block(target, poem_id, log_path)
    return why if kind == "posted" else None


def poem_id_for(target: str, queue_path: Path = QUEUE):
    try:
        entry = entry_for(target, queue_path)
    except Exception:
        return None
    return entry.get("poem_id") if isinstance(entry, dict) else None


def x_config_state(env: dict | None = None) -> tuple[str, str | None]:
    """Classify X configuration without network or token exchange.
    Returns (state, error); state in disabled|unconfigured|oauth2|oauth1|partial."""
    env = os.environ if env is None else env
    if not x_enabled(env):
        return "disabled", None
    o2 = x_oauth2_from_env(env)
    partial = [k for k in X_OAUTH2_ENV if (env.get(k) or "").strip()]
    o1 = x_creds_from_env(env)
    if o2:
        return "oauth2", None
    if partial:
        missing = [k for k in X_OAUTH2_ENV if k not in partial]
        return "partial", "oauth2_incomplete_missing_" + "_".join(missing)
    if o1:
        return "partial", "oauth1_disabled_oauth2_required"
    return "unconfigured", None


def x_dry_marker(env: dict | None = None) -> dict | None:
    """Dry-run only: report whether X would be attempted, never refreshing."""
    state, err = x_config_state(env)
    if state in ("disabled", "unconfigured"):
        return None
    return {"mode": "dry", "state": state, **({"error": err} if err else {})}


def prepare_x(env: dict | None = None, *, dry: bool, post_fn=None,
              target: str | None = None, poem_id=None,
              log_path: Path | None = None, persist_fn=None) -> tuple[dict | None, str | None]:
    """Pick the X auth mode and obtain credentials. X is OFF unless X_ENABLED=true.

    Called only AFTER Instagram has finished (see run()). On live OAuth 2.0 runs
    the refresh happens here and a rotated refresh token is durably persisted
    before this returns, i.e. strictly before post_x().
    Order: disabled/unconfigured -> log guard (posted/ambiguous; no refresh)
    -> config completeness -> output writable -> durable persistence possible
    -> refresh (+ durable persist).
    """
    env = os.environ if env is None else env
    state, cfg_err = x_config_state(env)
    if state in ("disabled", "unconfigured"):
        return None, None
    if dry:
        return x_dry_marker(env), None
    if target is not None:
        kind, why = x_log_block(target, poem_id, log_path)
        if kind:
            return {"mode": "skip", "skip": kind, "why": why}, None
    if state == "partial":
        return None, cfg_err
    o2 = x_oauth2_from_env(env)
    problem = rotation_output_problem(o2["out_file"])
    if problem:
        return {"mode": "oauth2", "error": problem}, problem
    durable = durable_persistence_required(env)
    if durable and persist_fn is None:
        pat = (env.get("X_GH_SECRETS_PAT") or env.get("GH_TOKEN") or "").strip()
        repo = (env.get("GITHUB_REPOSITORY") or "").strip()
        why = None
        if not pat:
            why = "missing_X_GH_SECRETS_PAT"
        elif not repo:
            why = "missing_or_invalid_GITHUB_REPOSITORY"
        elif not shutil.which("gh"):
            why = "missing_gh_binary"
        if why:
            err = f"rotated_token_persist_failed:{why}"
            return {"mode": "oauth2", "error": err}, err
        persist_fn = lambda value: gh_secret_persist(value, env)
    try:
        access, status = refresh_x_oauth2(o2, post_fn=post_fn, persist_fn=persist_fn,
                                          durable_required=durable)
    finally:
        if durable:
            scrub_file(o2["out_file"])
    if not access:
        return {"mode": "oauth2", "error": status}, status
    return {"mode": "oauth2", "access_token": access}, None


# --- Durable X pre-publish reservation ledger --------------------------------
X_LEDGER_STATUSES = frozenset({"pending", "posted", "ambiguous", "error"})
X_LEDGER_TERMINAL = frozenset({"posted", "ambiguous", "error"})


class LedgerCorruptError(ValueError):
    """Raised when x-publish-ledger.jsonl is truncated, malformed, or violates
    reservation state-machine rules. Always fail closed."""


def durable_reservation_required(env: dict | None = None) -> bool:
    """On GitHub Actions (or X_REQUIRE_DURABLE_RESERVATION=true), X must sync
    with origin and durably push a pending reservation before refresh/publish."""
    env = os.environ if env is None else env
    return ((env.get("GITHUB_ACTIONS") or "").strip().lower() == "true"
            or (env.get("X_REQUIRE_DURABLE_RESERVATION") or "").strip().lower() == "true")


def read_x_ledger(ledger_path: Path | None = None) -> dict[str, dict]:
    """Strictly parse x-publish-ledger.jsonl and collapse by reservation_id.

    Every non-empty line must be valid UTF-8 JSON dict with required fields:
      reservation_id, date, poem_id (non-empty str), channel == 'x',
      status in {'pending', 'posted', 'ambiguous', 'error'}, ts (non-empty str).
    Transition rules per reservation_id:
      - pending -> posted | ambiguous | error (same date & poem_id)
      - posted, ambiguous, error are terminal (no further transitions allowed)
    Any violation raises LedgerCorruptError.
    """
    path = X_LEDGER if ledger_path is None else ledger_path
    if not path.exists():
        return {}
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LedgerCorruptError(f"unreadable:{type(exc).__name__}") from exc
    reservations: dict[str, dict] = {}
    for lineno, line in enumerate(raw.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            rec = json.loads(stripped)
        except ValueError as exc:
            raise LedgerCorruptError(f"line_{lineno}:invalid_json") from exc
        if not isinstance(rec, dict):
            raise LedgerCorruptError(f"line_{lineno}:not_dict")
        for field in ("reservation_id", "date", "poem_id", "ts"):
            val = rec.get(field)
            if not isinstance(val, str) or not val.strip():
                raise LedgerCorruptError(f"line_{lineno}:missing_{field}")
        if rec.get("channel") != "x":
            raise LedgerCorruptError(f"line_{lineno}:invalid_channel")
        st = rec.get("status")
        if st not in X_LEDGER_STATUSES:
            raise LedgerCorruptError(f"line_{lineno}:unknown_status")
        rid = rec["reservation_id"].strip()
        prev = reservations.get(rid)
        if prev is not None:
            if prev["status"] != "pending":
                raise LedgerCorruptError(f"line_{lineno}:transition_from_{prev['status']}")
            if st == "pending":
                raise LedgerCorruptError(f"line_{lineno}:duplicate_pending")
            if rec["date"].strip() != prev["date"].strip() or rec["poem_id"].strip() != prev["poem_id"].strip():
                raise LedgerCorruptError(f"line_{lineno}:reservation_identity_mismatch")
        reservations[rid] = rec
    return reservations


def append_x_ledger(rec: dict, ledger_path: Path | None = None) -> dict:
    """Append one validated record to x-publish-ledger.jsonl and fsync."""
    path = X_LEDGER if ledger_path is None else ledger_path
    out = dict(rec)
    out.setdefault("channel", "x")
    out.setdefault("ts", datetime.now(timezone.utc).isoformat())
    out["poem_id"] = str(out.get("poem_id") or "").strip()
    for field in ("reservation_id", "date", "poem_id", "ts"):
        if not isinstance(out.get(field), str) or not out[field].strip():
            raise ValueError(f"ledger record missing {field}")
    if out.get("channel") != "x" or out.get("status") not in X_LEDGER_STATUSES:
        raise ValueError("ledger record invalid channel/status")
    line = json.dumps(out, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())
    return out



LAUNCH_POSTED_IDS = ROOT / "data" / "x_posted_ids.json"


def launch_posted_match(poem_id, ledger_path: Path | None = None) -> str | None:
    """Skip X when poem_id is one of the 20 launch verses already live on X.

    The seed lives beside the ledger's directory at data/x_posted_ids.json so a
    test ledger in a temp directory is not affected, while the repo-tracked
    file protects production even if the ledger is empty. A corrupt seed fails
    closed by raising LedgerCorruptError.
    """
    if poem_id in (None, ""):
        return None
    base = (X_LEDGER if ledger_path is None else Path(ledger_path)).parent
    path = base / "data" / "x_posted_ids.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LedgerCorruptError(f"launch_seed_unreadable:{type(exc).__name__}") from exc
    ids = payload.get("poem_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list) or not ids:
        raise LedgerCorruptError("launch_seed_invalid")
    wanted = {str(i).strip() for i in ids if str(i).strip()}
    if str(poem_id).strip() in wanted:
        return "launch_poem_id"
    return None


def x_ledger_block(target: str, poem_id=None, *, ledger_path: Path | None = None,
                   log_path: Path | None = None) -> tuple[str | None, str | None]:
    """Authoritative X blocking check: x-publish-ledger.jsonl (strict) plus
    post-log.jsonl as a secondary read-only safety net for legacy entries.

    Precedence: ambiguous > pending > posted > None.
    Raises LedgerCorruptError if x-publish-ledger.jsonl is corrupt."""
    reservations = read_x_ledger(ledger_path)
    pid = str(poem_id).strip() if poem_id not in (None, "") else None
    found: dict[str, str] = {}
    for rec in reservations.values():
        st = rec["status"]
        if st not in ("ambiguous", "pending", "posted"):
            continue
        if rec["date"].strip() == target:
            why = "date"
        elif pid is not None and rec["poem_id"].strip() == pid:
            why = "poem_id"
        else:
            continue
        found.setdefault(st, why)
    log_kind, log_why = x_log_block(target, poem_id, log_path)
    if log_kind in ("ambiguous", "posted") and log_kind not in found:
        found[log_kind] = log_why or "log"
    launch_why = launch_posted_match(pid, ledger_path)
    if launch_why and "posted" not in found:
        found["posted"] = launch_why
    for st in ("ambiguous", "pending", "posted"):
        if st in found:
            return st, found[st]
    return None, None


def _git(repo_dir: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(repo_dir),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout,
    )


def git_sync_remote(repo_dir: Path, log_path: Path | None = None) -> tuple[bool, str]:
    """Fetch origin/<branch> and fast-forward if behind, preserving any local
    appends to post-log.jsonl (e.g. from the Instagram post just completed).
    Fails closed if detached, fetch fails, local is ahead/diverged, or another
    tracked file is dirty. Returns (True, branch) or (False, reason)."""
    try:
        br = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD")
    except Exception as exc:
        return False, f"git_exception:{type(exc).__name__}"
    branch = (br.stdout or "").strip()
    if br.returncode != 0 or not branch or branch == "HEAD":
        return False, "detached_or_no_branch"
    try:
        fe = _git(repo_dir, "fetch", "origin", branch)
    except Exception as exc:
        return False, f"fetch_exception:{type(exc).__name__}"
    if fe.returncode != 0:
        return False, "fetch_failed"
    rl = _git(repo_dir, "rev-list", "--left-right", "--count", f"HEAD...origin/{branch}")
    if rl.returncode != 0:
        return False, "rev_list_failed"
    parts = (rl.stdout or "").strip().split()
    if len(parts) != 2:
        return False, "rev_list_parse_failed"
    ahead, behind = int(parts[0]), int(parts[1])
    if ahead > 0:
        return False, "local_ahead_or_diverged"
    if behind == 0:
        return True, branch

    # Behind remote (stale checkout): preserve local post-log.jsonl appends across ff.
    lp = LOG if log_path is None else log_path
    try:
        log_rel = str(lp.resolve().relative_to(repo_dir.resolve()))
    except ValueError:
        log_rel = ""
    dirty = _git(repo_dir, "diff", "--name-only")
    if dirty.returncode != 0:
        return False, "diff_failed"
    dirty_files = [l.strip() for l in (dirty.stdout or "").splitlines() if l.strip()]
    unexpected = [f for f in dirty_files if f != log_rel]
    if unexpected:
        return False, "dirty_worktree"
    saved_lines: list[str] = []
    if log_rel and log_rel in dirty_files:
        d = _git(repo_dir, "diff", "-U0", "--", log_rel)
        for line in (d.stdout or "").splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                saved_lines.append(line[1:])
        co = _git(repo_dir, "checkout", "--", log_rel)
        if co.returncode != 0:
            return False, "checkout_log_failed"
    mg = _git(repo_dir, "merge", "--ff-only", f"origin/{branch}")
    if saved_lines and lp:
        with lp.open("a", encoding="utf-8") as f:
            for line in saved_lines:
                f.write(line + "\n")
    if mg.returncode != 0:
        return False, "ff_failed"
    return True, branch


def git_commit_and_push_ledger(repo_dir: Path, ledger_path: Path, branch: str, message: str,
                               *, rollback_on_push_fail: bool) -> tuple[bool, str]:
    """Commit ONLY ledger_path and push HEAD:<branch>. On push failure, roll
    back the local commit when rollback_on_push_fail=True (pre-publish reserve)
    without touching post-log.jsonl."""
    try:
        rel = str(ledger_path.resolve().relative_to(repo_dir.resolve()))
    except ValueError:
        return False, "ledger_outside_repo"
    try:
        if _git(repo_dir, "add", "--", rel).returncode != 0:
            return False, "git_add_failed"
        cm = _git(repo_dir, "-c", "user.name=noor-social-bot",
                  "-c", "user.email=actions@users.noreply.github.com",
                  "commit", "-m", message, "--", rel)
        if cm.returncode != 0:
            return False, "git_commit_failed"
        ps = _git(repo_dir, "push", "origin", f"HEAD:{branch}")
    except Exception as exc:
        return False, f"git_exception:{type(exc).__name__}"
    if ps.returncode != 0:
        if rollback_on_push_fail:
            _git(repo_dir, "reset", "--mixed", "HEAD~1")
            if _git(repo_dir, "ls-files", "--error-unmatch", "--", rel).returncode == 0:
                _git(repo_dir, "checkout", "--", rel)
            else:
                scrub_file(str(ledger_path))
        return False, "git_push_failed"
    return True, "ok"


def _x_oauth2_preflight_problem(env: dict, o2: dict, persist_fn=None) -> str | None:
    """Check local rotation output and durable persistence prereqs BEFORE
    burning a reservation or refresh token."""
    problem = rotation_output_problem(o2["out_file"])
    if problem:
        return problem
    if durable_persistence_required(env) and persist_fn is None:
        pat = (env.get("X_GH_SECRETS_PAT") or env.get("GH_TOKEN") or "").strip()
        repo = (env.get("GITHUB_REPOSITORY") or "").strip()
        if not pat:
            return "rotated_token_persist_failed:missing_X_GH_SECRETS_PAT"
        if not repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            return "rotated_token_persist_failed:missing_or_invalid_GITHUB_REPOSITORY"
        if not shutil.which("gh"):
            return "rotated_token_persist_failed:missing_gh_binary"
    return None


def publish_x_reserved(target: str, entry: dict, image_url: str, *,
                       env: dict | None = None, post_fn=None, persist_fn=None,
                       x_fn=None, ledger_path: Path | None = None,
                       log_path: Path | None = None, sync_fn=None, push_fn=None) -> bool:
    """Durable, fail-closed X publishing flow (runs strictly after Instagram).

    Order:
      1. Config check (disabled/unconfigured -> True; partial -> error, False).
      2. Remote git sync (when durable reservation is required).
      3. Strict ledger parse + block check (ambiguous > pending > posted).
         Pending and ambiguous outcomes are NEVER auto-retried or auto-cleared.
      4. OAuth 2.0 persistence preflight (fail before reserving or refreshing).
      5. Append 'pending' reservation to x-publish-ledger.jsonl and durably push
         to origin BEFORE refreshing the token and BEFORE calling POST /2/tweets.
      6. Obtain X credentials (refresh + durable gh secret set before post_x).
         On definite pre-publish auth failure (POST /2/tweets never called),
         finalize this run's own reservation to 'error' and return False.
      7. Call POST /2/tweets ONCE (never retried).
      8. Append final outcome ('posted'|'ambiguous'|'error') to ledger and log,
         and push ledger finalization (if push fails, remote still holds
         'pending' and blocks retries, and we return False).
    """
    env = os.environ if env is None else env
    lp = X_LEDGER if ledger_path is None else ledger_path
    logp = LOG if log_path is None else log_path
    pid = str(entry.get("poem_id") or "").strip()

    state, cfg_err = x_config_state(env)
    if state in ("disabled", "unconfigured"):
        return True
    if state == "partial":
        log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
             "reason": cfg_err, "note": "X auth incomplete; POST /2/tweets not attempted"})
        return False

    durable_res = durable_reservation_required(env)
    branch = ""
    if durable_res:
        ok_sync, sync_res = (sync_fn or git_sync_remote)(lp.parent, logp)
        if not ok_sync:
            log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
                 "reason": f"reservation_sync_failed:{sync_res}",
                 "note": "Remote sync failed; X refresh and publish aborted"})
            return False
        branch = sync_res

    try:
        kind, why = x_ledger_block(target, pid, ledger_path=lp, log_path=logp)
    except LedgerCorruptError as exc:
        log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
             "reason": f"ledger_corrupt:{exc}",
             "note": "x-publish-ledger.jsonl is corrupt; fail closed before refresh or publish"})
        return False
    if kind == "ambiguous":
        log({"date": target, "status": "skipped_ambiguous_publish", "channel": "x",
             "poem_id": entry.get("poem_id"), "matched_on": why,
             "note": "a previous X publish outcome is ambiguous; never auto-retry or auto-clear. "
                     "Inspect @nooralhikmaha and reconcile x-publish-ledger.jsonl and post-log.jsonl manually"})
        return False
    if kind == "pending":
        log({"date": target, "status": "skipped_pending_reservation", "channel": "x",
             "poem_id": entry.get("poem_id"), "matched_on": why,
             "note": "an unfinalized X pending reservation exists; never auto-retry or auto-clear. "
                     "Inspect @nooralhikmaha and reconcile x-publish-ledger.jsonl manually"})
        return False
    if kind == "posted":
        log({"date": target, "status": "skipped_already_posted", "channel": "x",
             "poem_id": entry.get("poem_id"), "matched_on": why,
             "note": "X already has a posted entry for this date or poem; not posting again"})
        return True

    if state == "oauth2":
        o2 = x_oauth2_from_env(env)
        pre_err = _x_oauth2_preflight_problem(env, o2, persist_fn=persist_fn)
        if pre_err:
            log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
                 "reason": pre_err,
                 "note": "X rotation persistence preflight failed; reservation, refresh and publish aborted"})
            return False

    rid = uuid.uuid4().hex
    append_x_ledger({"reservation_id": rid, "date": target, "poem_id": pid,
                     "channel": "x", "status": "pending"}, lp)
    if durable_res:
        ok_push, push_why = (push_fn or git_commit_and_push_ledger)(
            lp.parent, lp, branch,
            f"x-ledger: reserve {target} poem {pid} ({rid[:8]})",
            rollback_on_push_fail=True,
        )
        if not ok_push:
            log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
                 "reservation_id": rid, "reason": f"reservation_push_failed:{push_why}",
                 "note": "Could not durably push pending reservation; X refresh and publish aborted"})
            return False

    # Now that this run owns the durable 'pending' reservation, obtain X creds
    # (for OAuth 2.0: refresh + durable gh secret set strictly before post_x).
    try:
        x_creds, x_err = prepare_x(env, dry=False, post_fn=post_fn, persist_fn=persist_fn)
    except Exception as exc:
        x_creds, x_err = None, f"x_prepare_exception:{type(exc).__name__}"
    if x_err or not x_creds or x_creds.get("error"):
        reason = x_err or (x_creds.get("error") if isinstance(x_creds, dict) else "x_auth_failed")
        log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
             "reservation_id": rid, "reason": reason,
             "note": "X auth/persistence failed before POST /2/tweets; no token values are logged"})
        append_x_ledger({"reservation_id": rid, "date": target, "poem_id": pid,
                         "channel": "x", "status": "error",
                         "reason": f"pre_publish_auth_failed:{reason}"}, lp)
        if durable_res:
            (push_fn or git_commit_and_push_ledger)(
                lp.parent, lp, branch,
                f"x-ledger: finalize {target} poem {pid} error ({rid[:8]})",
                rollback_on_push_fail=False,
            )
        return False

    text = x_text(entry)
    if x_root_has_url(text):
        http, payload = 0, {"_outcome": "error", "_reason": "root_contains_url",
                            "_media_attached": False}
    else:
        try:
            if x_fn is not None:
                http, payload = x_fn(text, image_url, x_creds)
            else:
                http, payload = post_x(text, image_url, x_creds)
        except Exception as exc:
            http, payload = 0, {"_outcome": "ambiguous",
                                "_reason": f"publish_exception:{type(exc).__name__}"}
    outcome, reason, tid, payload = _classify_x_result(http, payload)
    media_attached = payload.pop("_media_attached", None)
    media_note = payload.pop("_media_note", None)

    reply_status = None
    reply_id = None
    reply_reason = None
    if outcome == "posted" and tid:
        reply_status, reply_id, reply_reason = post_x_reply(
            x_reply_text(entry), x_creds, str(tid))

    ledger_rec = {"reservation_id": rid, "date": target, "poem_id": pid,
                  "channel": "x", "status": outcome}
    if tid:
        ledger_rec["tweet_id"] = str(tid)
    if outcome != "posted" and reason:
        ledger_rec["reason"] = reason
    if reply_status:
        ledger_rec["reply_status"] = reply_status
        ledger_rec["reply_url"] = x_reply_text(entry)
        if reply_id:
            ledger_rec["reply_tweet_id"] = str(reply_id)
        if reply_reason:
            ledger_rec["reply_reason"] = reply_reason
    append_x_ledger(ledger_rec, lp)

    rec = {"date": target,
           "status": {"posted": "posted", "error": "error", "ambiguous": "ambiguous"}[outcome],
           "channel": "x", "poem_id": entry.get("poem_id"), "reservation_id": rid, "http": http,
           "auth": "oauth2" if x_creds.get("mode") == "oauth2" else "oauth1",
           "tweet_id": tid}
    if media_attached is not None:
        rec["media_attached"] = media_attached
    if media_note:
        rec["media_note"] = media_note
    if outcome != "posted":
        rec["reason"] = reason
    if outcome == "error":
        rec["body"] = str(payload)[:300]
    if outcome == "ambiguous":
        rec["note"] = "publish outcome unknown; do not auto-retry; reconcile manually"
    if reply_status:
        rec["reply_status"] = reply_status
        if reply_id:
            rec["reply_tweet_id"] = str(reply_id)
    log(rec)
    if outcome == "posted" and reply_status != "posted":
        log({"date": target, "status": "reply_failed", "channel": "x",
             "poem_id": entry.get("poem_id"), "reservation_id": rid,
             "tweet_id": tid, "reply_status": reply_status or "missing",
             "reason": reply_reason or "reply_not_posted",
             "note": "Root tweet is recorded as posted. Do not repost the root. Reconcile the reply manually."})

    if durable_res:
        ok_fin, fin_why = (push_fn or git_commit_and_push_ledger)(
            lp.parent, lp, branch,
            f"x-ledger: finalize {target} poem {pid} {outcome} ({rid[:8]})",
            rollback_on_push_fail=False,
        )
        if not ok_fin:
            log({"date": target, "status": "error", "channel": "x", "poem_id": entry.get("poem_id"),
                 "reservation_id": rid, "reason": f"finalization_push_failed:{fin_why}",
                 "note": "Ledger finalization push failed; pending reservation remains on remote and blocks retries until reconciled"})
            return False
    if outcome == "posted" and reply_status != "posted":
        return False
    return outcome == "posted"


def x_auth_header(method: str, url: str, creds: dict) -> str:
    """OAuth 2.0 bearer only. OAuth 1.0a credentials are never used to post."""
    if creds.get("mode") != "oauth2" or not creds.get("access_token"):
        raise ValueError("oauth2_required")
    return "Bearer " + creds["access_token"]


def post_facebook_page(page_id: str, token: str, image_url: str, caption: str) -> tuple[int, dict]:
    import requests
    pg = requests.get(f"{GRAPH}/{page_id}", params={"fields": "access_token", "access_token": token}, timeout=60)
    page_token = pg.json().get("access_token") if pg.status_code == 200 else None
    if not page_token:
        return pg.status_code, {"error": "no page access token"}
    r = requests.post(f"{GRAPH}/{page_id}/photos",
                      params={"url": image_url, "caption": caption, "published": "true",
                              "access_token": page_token}, timeout=60)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"body": r.text[:200]}


X_DEFINITE_REJECT = frozenset({400, 401, 403, 404, 422, 429})



def resolve_media_id(payload: dict) -> tuple[str, str | None]:
    """Return (media_id, problem). Fail closed when the id is missing,
    not a digit string, or contradicted by another id field."""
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



def post_x_reply(text: str, creds: dict, in_reply_to_tweet_id: str) -> tuple[str, str | None, str | None]:
    """Post the poem link as a reply to the root tweet. Never reposts the root.

    Returns (status, reply_tweet_id, reason) where status is posted|error|ambiguous.
    """
    import requests
    body = {"text": text, "reply": {"in_reply_to_tweet_id": str(in_reply_to_tweet_id)}}
    try:
        r = requests.post(
            X_TWEET_URL, json=body,
            headers={"Authorization": x_auth_header("POST", X_TWEET_URL, creds)},
            timeout=60,
        )
    except Exception as exc:
        return "ambiguous", None, f"reply_network_error:{type(exc).__name__}"
    http = getattr(r, "status_code", None)
    try:
        out = r.json()
    except Exception:
        out = None
    data = out.get("data") if isinstance(out, dict) else None
    rid = data.get("id") if isinstance(data, dict) else None
    if http in (200, 201) and rid:
        return "posted", str(rid), None
    if http in (200, 201):
        return "ambiguous", None, "reply_missing_tweet_id"
    if http in X_DEFINITE_REJECT:
        return "error", None, f"reply_http_{http}"
    if isinstance(http, int) and 500 <= http <= 599:
        return "ambiguous", None, "reply_http_5xx"
    return "ambiguous", None, f"reply_unexpected_http_{http}"


def post_x(text: str, image_url: str, creds: dict, fallback_url: str = "") -> tuple[int, dict]:
    """Publish one verse + image post to X. Never retries POST /2/tweets.

    Fail-closed on image/media: NEVER silently falls back to text-only if card
    fetch fails, the image is empty/invalid, media upload fails, or media_id is
    missing/ambiguous. Returns definite pre-publish 'error' without calling
    POST /2/tweets.

    The returned payload carries '_outcome' in posted|error|ambiguous and, for
    non-posted outcomes, a safe '_reason' code:
      - error creds (auth/persistence failed earlier): error, tweet never attempted
      - card fetch / media upload / missing media_id failure: error, tweet never attempted
      - 4xx from POST /2/tweets: error (definite rejection)
      - exception/timeout during POST /2/tweets: ambiguous (publish_network_error)
      - 5xx: ambiguous (publish_http_5xx)
      - 2xx with unparseable JSON / missing tweet id: ambiguous
      - any other status: ambiguous (publish_unexpected_http)
    """
    if creds.get("error"):
        return 0, {"error": "x_auth_failed", "detail": creds["error"],
                   "_outcome": "error", "_reason": "x_auth_failed", "_media_attached": False}
    import requests

    def pre_tweet_err(reason: str) -> tuple[int, dict]:
        return 0, {"error": reason, "_outcome": "error", "_reason": reason,
                   "_media_attached": False, "_media_note": reason}

    if x_root_has_url(text):
        return pre_tweet_err("root_contains_url")

    # Step 1 — fetch card PNG (required; fail closed, never text-only)
    try:
        img = requests.get(image_url, timeout=60)
    except Exception as exc:
        return pre_tweet_err(f"media_fetch_failed:{type(exc).__name__}")
    if getattr(img, "status_code", None) != 200:
        return pre_tweet_err(f"media_fetch_http_{getattr(img, 'status_code', 'unknown')}")
    raw_img = getattr(img, "content", None)
    if not isinstance(raw_img, (bytes, bytearray)) or len(raw_img) < 4 or not bytes(raw_img).startswith(b"\x89PNG"):
        return pre_tweet_err("media_fetch_invalid_image")

    # Step 2 — upload media to X (required; fail closed, never text-only)
    try:
        up = requests.post(X_MEDIA_URL, files={"media": ("card.png", bytes(raw_img), "image/png")},
                           data={"media_category": "tweet_image"},
                           headers={"Authorization": x_auth_header("POST", X_MEDIA_URL, creds)}, timeout=60)
    except Exception as exc:
        return pre_tweet_err(f"media_upload_failed:{type(exc).__name__}")
    up_status = getattr(up, "status_code", None)
    if up_status not in (200, 201):
        return pre_tweet_err(f"media_upload_http_{up_status}")
    try:
        j = up.json()
    except Exception:
        return pre_tweet_err("media_upload_invalid_json")
    if not isinstance(j, dict):
        return pre_tweet_err("media_upload_invalid_json")
    data_obj = j.get("data")
    if data_obj is not None and not isinstance(data_obj, dict):
        return pre_tweet_err("media_id_missing")
    media_id, media_problem = resolve_media_id(j)
    if media_problem:
        return pre_tweet_err(media_problem)

    body: dict = {"text": text, "media": {"media_ids": [media_id]}}

    def finish(http: int, out: dict, outcome: str, reason: str = "") -> tuple[int, dict]:
        out = dict(out)
        out["_media_attached"] = True
        out["_outcome"] = outcome
        if reason:
            out["_reason"] = reason
        return http, out

    try:  # Step 3 — publish tweet: exactly one attempt, never retried
        r = requests.post(X_TWEET_URL, json=body,
                          headers={"Authorization": x_auth_header("POST", X_TWEET_URL, creds)}, timeout=60)
    except Exception as exc:
        return finish(0, {}, "ambiguous", f"publish_network_error:{type(exc).__name__}")
    http = r.status_code
    parsed_ok = True
    try:
        out = r.json()
    except Exception:
        out, parsed_ok = None, False
    if not isinstance(out, dict):
        parsed_ok = False
        out = {}
    if http in (200, 201):
        if not parsed_ok:
            return finish(http, {}, "ambiguous", "publish_unparseable_response")
        data = out.get("data")
        tid = data.get("id") if isinstance(data, dict) else None
        if not tid:
            return finish(http, out, "ambiguous", "publish_missing_tweet_id")
        return finish(http, out, "posted")
    if http in X_DEFINITE_REJECT:
        return finish(http, out if parsed_ok else {}, "error", f"publish_http_{http}")
    if isinstance(http, int) and 500 <= http <= 599:
        return finish(http, {}, "ambiguous", "publish_http_5xx")
    return finish(http if isinstance(http, int) else 0, {}, "ambiguous", "publish_unexpected_http")


def _classify_x_result(http, payload) -> tuple[str, str, str | None, dict]:
    """Return (outcome, reason, tweet_id, payload_dict) for a post_x/x_fn result."""
    payload = dict(payload) if isinstance(payload, dict) else {}
    data = payload.get("data")
    tid = data.get("id") if isinstance(data, dict) else None
    outcome = payload.pop("_outcome", None)
    reason = payload.pop("_reason", "")
    if outcome not in ("posted", "error", "ambiguous"):
        if http in (200, 201):
            outcome, reason = ("posted", "") if tid else ("ambiguous", "publish_missing_tweet_id")
        elif http in X_DEFINITE_REJECT or http == 0:
            outcome, reason = "error", f"publish_http_{http}"
        elif isinstance(http, int) and 500 <= http <= 599:
            outcome, reason = "ambiguous", "publish_http_5xx"
        else:
            outcome, reason = "ambiguous", "publish_unexpected_http"
    return outcome, reason, tid, payload


def cross_post(target: str, entry: dict, caption: str, image_url: str, *,
               fb_page_id: str, fb_token: str, x_creds: dict | None,
               fb_fn=None, x_fn=None, x_prepare=None, x_publish=None) -> bool:
    """Returns True if every ENABLED cross-channel succeeded (or was a clean
    skip because X already posted). Runs only after Instagram succeeded.

    If x_publish is given, it owns the full durable X reservation + auth +
    publish + finalization flow after Instagram succeeded.
    """
    ok = True
    if fb_page_id and fb_token:
        http, payload = (fb_fn or post_facebook_page)(fb_page_id, fb_token, image_url, caption)
        good = http == 200
        log({"date": target, "status": "posted" if good else "error", "channel": "facebook",
             "poem_id": entry.get("poem_id"), "http": http,
             "post_id": payload.get("post_id") or payload.get("id"),
             **({} if good else {"body": str(payload)[:300]})})
        ok &= good
    if x_publish is not None:
        return ok and bool(x_publish(target, entry, image_url, x_fn))
    if x_prepare is not None:
        try:
            x_creds, x_err = x_prepare(target, entry)
        except Exception as exc:
            x_creds, x_err = None, f"x_prepare_exception:{type(exc).__name__}"
        if x_err:
            log({"date": target, "status": "error", "channel": "x", "reason": x_err,
                 "poem_id": entry.get("poem_id"),
                 "note": "X auth/persistence not usable; POST /2/tweets not attempted; no token values are logged"})
            return False
    if x_creds:
        kind, why = None, None
        if x_creds.get("skip") in ("posted", "ambiguous", "pending", "already_posted"):
            kind = "posted" if x_creds.get("skip") == "already_posted" else x_creds.get("skip")
            why = x_creds.get("why") or "log"
        else:
            try:
                kind, why = x_ledger_block(target, entry.get("poem_id"))
            except LedgerCorruptError as exc:
                log({"date": target, "status": "error", "channel": "x",
                     "poem_id": entry.get("poem_id"), "reason": f"ledger_corrupt:{exc}"})
                return False
        if kind == "posted":
            log({"date": target, "status": "skipped_already_posted", "channel": "x",
                 "poem_id": entry.get("poem_id"), "matched_on": why,
                 "note": "X already has a posted entry for this date or poem; not posting again"})
            return ok
        if kind == "pending":
            log({"date": target, "status": "skipped_pending_reservation", "channel": "x",
                 "poem_id": entry.get("poem_id"), "matched_on": why,
                 "note": "an unfinalized X pending reservation exists; never auto-retry or auto-clear"})
            return False
        if kind == "ambiguous":
            log({"date": target, "status": "skipped_ambiguous_publish", "channel": "x",
                 "poem_id": entry.get("poem_id"), "matched_on": why,
                 "note": "a previous X publish outcome is ambiguous; never auto-retry. "
                         "Inspect @nooralhikmaha and reconcile post-log.jsonl manually"})
            return False
        if x_creds.get("error"):
            log({"date": target, "status": "error", "channel": "x",
                 "poem_id": entry.get("poem_id"), "reason": x_creds.get("error"),
                 "note": "X auth failed; POST /2/tweets not attempted"})
            return False
        text = x_text(entry)
        poem_link = (entry.get("poem_url") or "").strip() or f"{SITE_ORIGIN}/poems/{entry.get('poem_id')}"
        try:
            if x_fn is not None:
                http, payload = x_fn(text, image_url, x_creds)
            else:
                http, payload = post_x(text, image_url, x_creds, fallback_url=poem_link)
        except Exception as exc:
            http, payload = 0, {"_outcome": "ambiguous",
                                "_reason": f"publish_exception:{type(exc).__name__}"}
        outcome, reason, tid, payload = _classify_x_result(http, payload)
        media_attached = payload.pop("_media_attached", None)
        media_note = payload.pop("_media_note", None)
        rec = {"date": target,
               "status": {"posted": "posted", "error": "error", "ambiguous": "ambiguous"}[outcome],
               "channel": "x", "poem_id": entry.get("poem_id"), "http": http,
               "auth": "oauth2" if x_creds.get("mode") == "oauth2" else "oauth1",
               "tweet_id": tid}
        if media_attached is not None:
            rec["media_attached"] = media_attached
        if media_note:
            rec["media_note"] = media_note
        if outcome != "posted":
            rec["reason"] = reason
        if outcome == "error":
            rec["body"] = str(payload)[:300]
        if outcome == "ambiguous":
            rec["note"] = "publish outcome unknown; do not auto-retry; reconcile manually"
        log(rec)
        ok &= outcome == "posted"
    return ok


def _miss(target: str, reason: str, **extra) -> dict:
    rec = {
        "date": target,
        "status": "miss",
        "reason": reason,
        "note": extra.pop("note", "fail closed, no substitute"),
    }
    rec.update(extra)
    return rec


def evaluate_entry(
    target: str,
    entry: dict | None,
    allow: set[str],
    card_base_url: str = "",
    head_fn: HeadFn | None = None,
) -> dict | None:
    """Return a miss record to log, or None if the ID/card gates pass.

    Fail closed: never pick a substitute ID. Card presence is a HEAD of
    CARD_BASE_URL + card_path (site cards are not in this repo).
    Denylist wins even if the ID is also on the allowlist.
    """
    if not entry:
        return _miss(
            target,
            "missing_poem_id",
            note="no queue entry for today — fail closed, no substitute",
        )

    if entry.get("disabled") is True or str(entry.get("status") or "").lower() == "disabled":
        return _miss(
            target,
            "disabled",
            poem_id=str(entry.get("poem_id") or ""),
            note="queue entry is disabled — fail closed, no substitute",
        )

    poem_id = str(entry.get("poem_id") or "").strip()
    if not poem_id:
        return _miss(
            target,
            "missing_poem_id",
            note="queue entry has no poem_id — fail closed, no substitute",
        )

    if is_denylisted(poem_id):
        return _miss(
            target,
            "denylisted",
            poem_id=poem_id,
            note="poem_id is on the hard denylist — fail closed, no substitute",
        )

    if poem_id not in allow:
        return _miss(
            target,
            "not_in_allowlist",
            poem_id=poem_id,
            note="poem_id is not on authenticated-ids.json — fail closed, no substitute",
        )

    card_path = str(entry.get("card_path") or "").strip()
    if not card_path:
        return _miss(
            target,
            "missing_card",
            poem_id=poem_id,
            note="queue entry has no card_path — fail closed, no substitute",
        )

    if not card_path.lower().endswith(".png"):
        return _miss(
            target,
            "missing_card",
            poem_id=poem_id,
            card_path=card_path,
            note="card URL is not a PNG — fail closed, no substitute",
        )

    expected = expected_card_path(poem_id)
    if card_path != expected:
        return _miss(
            target,
            "missing_card",
            poem_id=poem_id,
            card_path=card_path,
            note=f"card_path must be {expected} — fail closed, no substitute",
        )

    base = (card_base_url or "").strip()
    if not base:
        return _miss(
            target,
            "missing_card",
            poem_id=poem_id,
            card_path=card_path,
            note="CARD_BASE_URL is not set — fail closed, no substitute",
        )

    image_url = public_card_url(card_path, base)
    fn = head_fn or head_card_url
    status, content_type = fn(image_url)
    if status != 200 or not is_png_content_type(content_type):
        return _miss(
            target,
            "missing_card",
            poem_id=poem_id,
            card_path=card_path,
            image_url=image_url,
            http=status,
            content_type=content_type,
            note="card PNG is not a public image/png (HEAD) — fail closed, no substitute",
        )

    return None


def leftover_arabic(caption: str, verse: str) -> list[str]:
    """Arabic tokens in caption that are not the queued verse or safe labels."""
    remainder = normalize_verse(caption)
    verse_norm = normalize_verse(verse)
    if verse_norm:
        remainder = remainder.replace(verse_norm, " ")
    leftover = []
    for token in arabic_tokens(remainder):
        cleaned = token.strip("#").strip()
        if cleaned and cleaned not in SAFE_ARABIC_TOKENS:
            leftover.append(cleaned)
    return leftover


def safe_template_caption(entry: dict) -> str:
    """Image-only caption: no Arabic verse, only queued poet + live URL."""
    poem_id = str(entry.get("poem_id") or "").strip()
    poet = str(entry.get("poet") or "").strip()
    url = poem_page_url(poem_id)
    byline = f"— {poet}\n\n" if poet else ""
    return (
        f"{byline}{url}\n\n"
        "#نور_الحكمة #الشعر_العربي #شعر #NoorAlHikmah "
        "#ClassicalArabicPoetry #ArabicPoetry"
    )


def caption_from_queue_fields(entry: dict) -> str:
    """Assemble a caption only from fields already on the queue entry."""
    arabic = str(entry.get("arabic") or "").strip()
    english = str(entry.get("english") or "").strip()
    poet = str(entry.get("poet") or "").strip()
    genre = str(entry.get("genre") or "").strip()
    poem_id = str(entry.get("poem_id") or "").strip()
    url = str(entry.get("poem_url") or "").strip() or poem_page_url(poem_id)
    parts: list[str] = []
    if arabic:
        parts.append(arabic)
    if english:
        parts.append(english)
    footer = []
    if poet:
        footer.append(f"— {poet}")
    if genre:
        footer.append(f"Genre: {genre.split('—')[0].strip()}")
    if footer:
        parts.append("\n".join(footer))
    parts.append(url)
    parts.append(
        "#نور_الحكمة #الشعر_العربي #شعر #NoorAlHikmah "
        "#ClassicalArabicPoetry #ArabicPoetry"
    )
    return "\n\n".join(parts)


def evaluate_caption(
    target: str,
    entry: dict,
    fetch_fn: FetchFn | None = None,
    skip_live: bool = False,
) -> tuple[str | None, dict | None]:
    """Return (caption, None) or (None, miss). Never invents verse text.

    Safer option: if Arabic cannot be verified against the live poem page,
    fail closed. Image-only safe template is used only when the queue entry
    itself has no Arabic (so there is no verse to invent or mis-attribute).
    """
    poem_id = str(entry.get("poem_id") or "").strip()
    expected_url = poem_page_url(poem_id)
    queued_url = str(entry.get("poem_url") or "").strip()
    if queued_url and queued_url != expected_url:
        return None, _miss(
            target,
            "unverified_caption",
            poem_id=poem_id,
            note="poem_url is not the live /poems/{id} page — fail closed",
        )

    arabic = str(entry.get("arabic") or "").strip()
    provided = str(entry.get("instagram_caption") or "").strip()

    if provided:
        if expected_url not in provided:
            return None, _miss(
                target,
                "unverified_caption",
                poem_id=poem_id,
                note="caption is missing the live poem URL — fail closed",
            )
        if arabic and normalize_verse(arabic) not in normalize_verse(provided):
            return None, _miss(
                target,
                "unverified_caption",
                poem_id=poem_id,
                note="caption Arabic is not the queued verse — fail closed, no invented lines",
            )
        extra = leftover_arabic(provided, arabic)
        if extra:
            return None, _miss(
                target,
                "unverified_caption",
                poem_id=poem_id,
                extra_arabic=extra[:8],
                note="caption contains Arabic that is not on the queue entry — fail closed",
            )
        caption = provided
    elif arabic:
        caption = caption_from_queue_fields(entry)
    else:
        # No verse on the queue: do not compose one. Image + link only.
        return safe_template_caption(entry), None

    if skip_live:
        return caption, None

    fn = fetch_fn or fetch_url
    status, body = fn(expected_url)
    if status != 200 or not body:
        return None, _miss(
            target,
            "unverified_caption",
            poem_id=poem_id,
            poem_url=expected_url,
            http=status,
            note="live poem page could not be fetched — fail closed, no invented verse",
        )

    live_text = extract_poem_jsonld_text(body)
    if not live_text:
        return None, _miss(
            target,
            "unverified_caption",
            poem_id=poem_id,
            poem_url=expected_url,
            note="live poem page has no JSON-LD verse — fail closed",
        )

    if normalize_verse(arabic) != normalize_verse(live_text):
        return None, _miss(
            target,
            "unverified_caption",
            poem_id=poem_id,
            poem_url=expected_url,
            note="queued Arabic does not match live /poems/{id} — fail closed, no substitute",
        )

    return caption, None


def evaluate_post(
    target: str,
    entry: dict | None,
    allow: set[str],
    card_base_url: str = "",
    head_fn: HeadFn | None = None,
    fetch_fn: FetchFn | None = None,
    skip_live_caption: bool = False,
) -> tuple[str | None, dict | None]:
    """ID + card + caption gates. Returns (caption, None) or (None, miss)."""
    miss = evaluate_entry(
        target, entry, allow, card_base_url=card_base_url, head_fn=head_fn,
    )
    if miss:
        return None, miss
    assert entry is not None
    return evaluate_caption(
        target, entry, fetch_fn=fetch_fn, skip_live=skip_live_caption,
    )


def prepublish_gate_check(target: str, entry: dict, caption: str, *,
                         gate_fn=None) -> tuple[bool, str]:
    """Pre-publish QA gate (scripts/prepublish_gate.py) for the daily verse card
    and its X cross-post. Returns (ok, human_report). Fails closed on any error.

    Instagram is checked as channel instagram_feed. When X is enabled, the X
    text (root tweet + reply link) is checked as channel x. A verse already
    posted on the SAME queue date is left to the existing idempotent skip;
    the same verse posted on another date is a duplicate and fails.
    """
    try:
        scripts_dir = str(ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import prepublish_gate as gate

        poem_id = str(entry.get("poem_id") or "").strip()
        base = {
            "format": "daily_verse_card",
            "verse_ids": [poem_id],
            "poet": entry.get("poet"),
            "dedup_ignore_dates": [target],
        }
        posts = [dict(base, id=f"{target} instagram_feed {poem_id}",
                      channel="instagram_feed", caption=caption,
                      media_url=public_card_url(entry.get("card_path") or ""))]
        if x_enabled():
            x_caption = x_text(entry) + "\n" + x_reply_text(entry)
            posts.append(dict(base, id=f"{target} x {poem_id}", channel="x",
                              caption=x_caption))
        reports = []
        ok = True
        for post in posts:
            rep = (gate_fn or gate.evaluate)(post)
            if not rep.passed:
                ok = False
            reports.append(rep.human())
        return ok, "\n".join(reports)
    except Exception as exc:  # fail closed
        return False, f"PREPUBLISH GATE FAIL: gate error {type(exc).__name__}: {exc}"


def run(
    *,
    target: str,
    dry: bool,
    card_base_url: str,
    token: str = "",
    ig_id: str = "",
    head_fn: HeadFn | None = None,
    fetch_fn: FetchFn | None = None,
    skip_live_caption: bool = False,
    queue_path: Path = QUEUE,
    allowlist_path: Path = ALLOWLIST,
    publish_fn: Callable[[str, str, str, str], tuple[int, dict]] | None = None,
    fb_page_id: str = "",
    fb_token: str = "",
    x_creds: dict | None = None,
    fb_fn=None,
    x_fn=None,
    x_prepare=None,
    x_publish=None,
) -> int:
    try:
        allow = load_allowlist(allowlist_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        log({"date": target, "status": "miss", "reason": "allowlist_unreadable",
             "error": str(exc), "note": "cannot fail-close without authenticated-ids.json"})
        return 1

    if not queue_path.is_file():
        log({"date": target, "status": "miss", "reason": "missing_poem_id",
             "note": "broadcast-queue.json is missing — fail closed, no substitute"})
        return 1

    try:
        entry = entry_for(target, queue_path)
    except (OSError, json.JSONDecodeError) as exc:
        log({"date": target, "status": "miss", "reason": "queue_unreadable",
             "error": str(exc)})
        return 1

    caption, miss = evaluate_post(
        target,
        entry,
        allow,
        card_base_url=card_base_url,
        head_fn=head_fn,
        fetch_fn=fetch_fn,
        skip_live_caption=skip_live_caption,
    )
    if miss:
        log(miss)
        return 1

    assert entry is not None
    assert caption is not None
    image_url = public_card_url(entry["card_path"], card_base_url)

    # Pre-publish QA gate: verse integrity (shared Scholar check), caption
    # rules, dedup, new-format sign-offs. Runs for dry runs too. Fail closed.
    gate_ok, gate_report = prepublish_gate_check(target, entry, caption)
    if not gate_ok:
        print(gate_report, file=sys.stderr)
        log({"date": target, "status": "miss", "reason": "prepublish_gate_failed",
             "poet": entry.get("poet"), "poem_id": entry.get("poem_id"),
             "gate_report": gate_report[:2000],
             "note": "pre-publish QA gate failed — fail closed, no post"})
        return 1

    # Queue-date selection uses the Dubai clock at start (or POST_DATE).
    # Pinning that target only helps a run that starts before Dubai midnight
    # and finishes after: it keeps posting the start date. A run that starts
    # after midnight still selects the new Dubai date. The skip below is
    # what stops a second Instagram publish of a queue date already posted
    # (e.g. the 25 Dec schedule slipped past midnight, posted 2026-12-26,
    # then the 26 Dec schedule would have posted it again).
    # Cross-posts still run after a skip: X/Facebook keep their own
    # idempotency guards, so a same-day retry can recover a failed X
    # publish without re-posting Instagram.
    kind, why = ig_instagram_log_status(target)
    if kind == "unreadable":
        miss = {
            "date": target,
            "status": "error",
            "reason": "post_log_unreadable",
            "error": why,
            "note": "post-log.jsonl is missing, unreadable, or contains an "
                    "unparseable line — fail closed, no Instagram publish",
        }
        try:
            log(miss)
        except OSError:
            print(json.dumps({k: v for k, v in miss.items() if k != "caption"},
                             ensure_ascii=False))
        return 1
    if kind == "posted":
        log({"date": target, "status": "skipped_already_posted",
             "channel": "instagram", "poet": entry.get("poet"),
             "poem_id": entry.get("poem_id"), "matched_on": why,
             "image_url": image_url,
             "note": "Instagram already has a posted entry for this queue date; "
                     "not posting again"})
        if dry:
            return 0
        return 0 if cross_post(target, entry, caption, image_url, fb_page_id=fb_page_id,
                               fb_token=fb_token, x_creds=x_creds, fb_fn=fb_fn, x_fn=x_fn,
                               x_prepare=x_prepare, x_publish=x_publish) else 1

    if dry:
        log({"date": target, "status": "dry_run", "poet": entry.get("poet"),
             "poem_id": entry.get("poem_id"), "image_url": image_url,
             "caption_len": len(caption), "caption": caption,
             "channels": {"instagram": True, "facebook": bool(fb_page_id and fb_token),
                          "x": bool(x_creds)},
             "x_text_len": x_weighted_len(x_text(entry))})
        return 0

    if missing_ig_secrets(token, ig_id):
        log({"date": target, "status": "error",
             "error": "missing IG_ACCESS_TOKEN / IG_USER_ID",
             "note": "secrets are empty — fail closed. Do not Enable the "
                     "schedule until CoS mints tokens. Never invent tokens."})
        return 1

    if publish_fn is not None:
        http, payload = publish_fn(image_url, caption, token, ig_id)
        if http != 200:
            log({"date": target, "status": "error", "step": "publish",
                 "http": http, "body": str(payload)[:300]})
            return 1
        log({"date": target, "status": "posted", "poet": entry.get("poet"),
             "poem_id": entry.get("poem_id"), "genre": entry.get("genre"),
             "media_id": payload.get("id"), "image_url": image_url})
        return 0 if cross_post(target, entry, caption, image_url, fb_page_id=fb_page_id,
                               fb_token=fb_token, x_creds=x_creds, fb_fn=fb_fn, x_fn=x_fn,
                               x_prepare=x_prepare, x_publish=x_publish) else 1

    import requests

    # Step 1 — create media container
    create = requests.post(f"{GRAPH}/{ig_id}/media",
                           params={"image_url": image_url, "caption": caption,
                                   "access_token": token}, timeout=60)
    if create.status_code != 200:
        log({"date": target, "status": "error", "step": "create",
             "http": create.status_code, "body": create.text[:300], "image_url": image_url})
        return 1
    creation_id = create.json().get("id")

    # Step 2 — wait for the container to finish, then publish
    for _ in range(10):
        st = requests.get(f"{GRAPH}/{creation_id}",
                          params={"fields": "status_code", "access_token": token}, timeout=60)
        if st.json().get("status_code") == "FINISHED":
            break
        time.sleep(5)

    pub = requests.post(f"{GRAPH}/{ig_id}/media_publish",
                        params={"creation_id": creation_id, "access_token": token}, timeout=60)
    if pub.status_code != 200:
        log({"date": target, "status": "error", "step": "publish",
             "http": pub.status_code, "body": pub.text[:300]})
        return 1

    log({"date": target, "status": "posted", "poet": entry.get("poet"),
         "poem_id": entry.get("poem_id"), "genre": entry.get("genre"),
         "media_id": pub.json().get("id"), "image_url": image_url})
    return 0 if cross_post(target, entry, caption, image_url, fb_page_id=fb_page_id,
                           fb_token=fb_token, x_creds=x_creds, fb_fn=fb_fn, x_fn=x_fn,
                               x_prepare=x_prepare, x_publish=x_publish) else 1


def main() -> int:
    target = os.environ.get("POST_DATE") or datetime.now(DUBAI).date().isoformat()
    dry = os.environ.get("DRY_RUN", "").lower() == "true"
    base = os.environ.get("CARD_BASE_URL", "")
    skip_live = os.environ.get("SKIP_LIVE_CAPTION", "").lower() == "true"
    # Facebook is not wired for this cutover. Ignore FB_* even if present.
    fb_page_id = ""
    fb_token = ""

    if not x_enabled():
        # X disabled (default): behave identically to main — Instagram plus the
        # optional OAuth 1.0a X cross-post only if those keys are present.
        # No OAuth 2.0 refresh, no ledger write, no partial-config failure.
        return run(
            target=target,
            dry=dry,
            card_base_url=base,
            token=os.environ.get("IG_ACCESS_TOKEN", ""),
            ig_id=os.environ.get("IG_USER_ID", ""),
            fb_page_id=fb_page_id,
            fb_token=fb_token,
            x_creds=None,  # OAuth 1.0a is not a posting path
            skip_live_caption=skip_live,
        )

    # X enabled: Instagram runs first; X remote sync, strict ledger check,
    # durable pre-publish reservation, OAuth 2.0 refresh + durable secret
    # persistence, verse+image publish, and ledger finalization all run after
    # Instagram succeeds (via x_publish), so X can never block Instagram.
    if dry:
        x_creds = x_dry_marker()
        x_publish = None
    else:
        x_creds = None

        def x_publish(t: str, entry: dict, image_url: str, x_fn=None) -> bool:
            return publish_x_reserved(t, entry, image_url, x_fn=x_fn)

    return run(
        target=target,
        dry=dry,
        card_base_url=base,
        token=os.environ.get("IG_ACCESS_TOKEN", ""),
        ig_id=os.environ.get("IG_USER_ID", ""),
        fb_page_id=fb_page_id,
        fb_token=fb_token,
        x_creds=x_creds,
        skip_live_caption=skip_live,
        x_publish=x_publish,
    )


if __name__ == "__main__":
    sys.exit(main())
