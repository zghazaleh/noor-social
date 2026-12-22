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
  X_REFRESH_TOKEN_OUT_FILE — where to write the rotated refresh token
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


def x_weighted_len(text: str) -> int:
    return len(re.sub(r"https?://\S+", "x" * X_URL_WEIGHT, text))


def x_text(entry: dict) -> str:
    """Queued twitter_caption if it fits X's 280 limit, else a compact form
    built only from queue fields (verse + poet + poem URL + one tag)."""
    queued = (entry.get("twitter_caption") or "").strip()
    if queued and x_weighted_len(queued) <= X_LIMIT:
        return queued
    parts = [entry.get("arabic", "").strip(), "— " + entry.get("poet", "").strip(),
             entry.get("poem_url", "").strip(), "#NoorAlHikmah"]
    text = "\n".join(p for p in parts if p and p != "—")
    if x_weighted_len(text) > X_LIMIT:
        text = "\n".join(p for p in parts[1:] if p and p != "—")  # no verse: link card only
    return text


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
            "out_file": (env.get("X_REFRESH_TOKEN_OUT_FILE") or "").strip()}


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


def refresh_x_oauth2(cfg: dict, post_fn=None) -> tuple[str | None, str]:
    """Exchange the refresh token for an access token.

    Returns (access_token or None, status). The rotated refresh token, when X
    returns one, is written to cfg['out_file'] (or DEFAULT_REFRESH_OUT) with
    mode 0600 BEFORE this function returns, so a later post failure can never
    lose it. No token value is ever printed or logged.
    """
    if post_fn is None:
        import requests
        post_fn = requests.post
    try:
        r = post_fn(X_TOKEN_URL,
                    data={"grant_type": "refresh_token", "refresh_token": cfg["refresh_token"]},
                    headers={"Authorization": x_basic_auth(cfg["client_id"], cfg["client_secret"]),
                             "Content-Type": "application/x-www-form-urlencoded"},
                    timeout=60)
    except Exception as exc:  # network error: old refresh token still valid
        return None, f"refresh_request_failed:{type(exc).__name__}"
    try:
        payload = r.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    new_refresh = payload.get("refresh_token")
    if isinstance(new_refresh, str) and new_refresh.strip():
        try:
            write_private(cfg.get("out_file") or DEFAULT_REFRESH_OUT, new_refresh.strip())
        except OSError as exc:
            # Rotated token could not be persisted: do not post, surface loudly.
            return None, f"rotated_token_write_failed:{type(exc).__name__}"
    if r.status_code != 200:
        err = payload.get("error") if isinstance(payload.get("error"), str) else ""
        return None, f"refresh_http_{r.status_code}{':' + err if err else ''}"
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        return None, "refresh_missing_access_token"
    return access, "ok"


def prepare_x(env: dict | None = None, *, dry: bool, post_fn=None) -> tuple[dict | None, str | None]:
    """Pick the X auth mode. OAuth 2.0 wins when all three vars are set.

    Returns (creds_for_post_x or None, error_status or None). On dry runs the
    refresh token is NOT exchanged (that would rotate and invalidate it).
    """
    env = os.environ if env is None else env
    o2 = x_oauth2_from_env(env)
    if o2:
        if dry:
            return {"mode": "oauth2", "dry": True}, None
        access, status = refresh_x_oauth2(o2, post_fn=post_fn)
        if not access:
            return {"mode": "oauth2", "error": status}, status
        return {"mode": "oauth2", "access_token": access}, None
    partial = [k for k in X_OAUTH2_ENV if (env.get(k) or "").strip()]
    o1 = x_creds_from_env(env)
    if partial and not o1:
        missing = [k for k in X_OAUTH2_ENV if k not in partial]
        return None, "oauth2_incomplete_missing_" + "_".join(missing)
    return o1, None


def x_auth_header(method: str, url: str, creds: dict) -> str:
    if creds.get("mode") == "oauth2":
        return "Bearer " + creds["access_token"]
    return oauth1_header(method, url, creds)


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


def post_x(text: str, image_url: str, creds: dict, fallback_url: str = "") -> tuple[int, dict]:
    if creds.get("error"):
        return 0, {"error": "x_auth_failed", "detail": creds["error"]}
    import requests
    media_id = None
    media_note = ""
    try:  # image is best-effort; text-only tweet is the fallback
        img = requests.get(image_url, timeout=60)
        if img.status_code == 200:
            up = requests.post(X_MEDIA_URL, files={"media": ("card.png", img.content, "image/png")},
                               data={"media_category": "tweet_image"},
                               headers={"Authorization": x_auth_header("POST", X_MEDIA_URL, creds)}, timeout=60)
            if up.status_code in (200, 201):
                j = up.json()
                media_id = (j.get("data") or j).get("id") or j.get("media_id_string")
            if not media_id:
                media_note = f"media_upload_http_{up.status_code}"
        else:
            media_note = f"card_fetch_http_{img.status_code}"
    except Exception as exc:
        media_id = None
        media_note = f"media_upload_failed:{type(exc).__name__}"
    body: dict = {"text": text}
    if media_id:
        body["media"] = {"media_ids": [str(media_id)]}
    elif fallback_url and fallback_url not in text:
        # text-only fallback: make sure the poem page link is present
        candidate = f"{text}\n{fallback_url}"
        if x_weighted_len(candidate) <= X_LIMIT:
            body["text"] = candidate
    r = requests.post(X_TWEET_URL, json=body,
                      headers={"Authorization": x_auth_header("POST", X_TWEET_URL, creds)}, timeout=60)
    try:
        out = r.json()
    except ValueError:
        out = {"body": r.text[:200]}
    if not isinstance(out, dict):
        out = {"body": str(out)[:200]}
    out = dict(out)
    out["_media_attached"] = bool(media_id)
    if media_note:
        out["_media_note"] = media_note
    return r.status_code, out


def cross_post(target: str, entry: dict, caption: str, image_url: str, *,
               fb_page_id: str, fb_token: str, x_creds: dict | None,
               fb_fn=None, x_fn=None) -> bool:
    """Returns True if every ENABLED cross-channel succeeded."""
    ok = True
    if fb_page_id and fb_token:
        http, payload = (fb_fn or post_facebook_page)(fb_page_id, fb_token, image_url, caption)
        good = http == 200
        log({"date": target, "status": "posted" if good else "error", "channel": "facebook",
             "poem_id": entry.get("poem_id"), "http": http,
             "post_id": payload.get("post_id") or payload.get("id"),
             **({} if good else {"body": str(payload)[:300]})})
        ok &= good
    if x_creds:
        text = x_text(entry)
        poem_link = (entry.get("poem_url") or "").strip() or f"{SITE_ORIGIN}/poems/{entry.get('poem_id')}"
        if x_fn is not None:
            http, payload = x_fn(text, image_url, x_creds)
        else:
            http, payload = post_x(text, image_url, x_creds, fallback_url=poem_link)
        good = http in (200, 201)
        media_attached = payload.pop("_media_attached", None) if isinstance(payload, dict) else None
        media_note = payload.pop("_media_note", None) if isinstance(payload, dict) else None
        log({"date": target, "status": "posted" if good else "error", "channel": "x",
             "poem_id": entry.get("poem_id"), "http": http,
             "auth": "oauth2" if x_creds.get("mode") == "oauth2" else "oauth1",
             "tweet_id": (payload.get("data") or {}).get("id"),
             **({} if media_attached is None else {"media_attached": media_attached}),
             **({} if not media_note else {"media_note": media_note}),
             **({} if good else {"body": str(payload)[:300]})})
        ok &= good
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
                               fb_token=fb_token, x_creds=x_creds, fb_fn=fb_fn, x_fn=x_fn) else 1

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
                           fb_token=fb_token, x_creds=x_creds, fb_fn=fb_fn, x_fn=x_fn) else 1


def main() -> int:
    target = os.environ.get("POST_DATE") or datetime.now(DUBAI).date().isoformat()
    dry = os.environ.get("DRY_RUN", "").lower() == "true"
    base = os.environ.get("CARD_BASE_URL", "")
    skip_live = os.environ.get("SKIP_LIVE_CAPTION", "").lower() == "true"
    # Refresh happens here, before any posting, and the rotated refresh token is
    # persisted immediately (see refresh_x_oauth2).
    x_creds, x_err = prepare_x(dry=dry)
    if x_err:
        log({"date": target, "status": "error", "channel": "x", "reason": x_err,
             "note": "X auth not usable; no token values are logged"})
    code = run(
        target=target,
        dry=dry,
        card_base_url=base,
        token=os.environ.get("IG_ACCESS_TOKEN", ""),
        ig_id=os.environ.get("IG_USER_ID", ""),
        fb_page_id=os.environ.get("FB_PAGE_ID", ""),
        fb_token=os.environ.get("FB_ACCESS_TOKEN") or os.environ.get("IG_ACCESS_TOKEN", ""),
        x_creds=x_creds,
        skip_live_caption=skip_live,
    )
    if x_err and not dry:
        return 1  # X configured but unusable: make the Actions run visibly red
    return code


if __name__ == "__main__":
    sys.exit(main())
