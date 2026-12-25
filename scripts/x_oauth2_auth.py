#!/usr/bin/env python3
"""
x_oauth2_auth.py — one-time X OAuth 2.0 (PKCE) authorization for @nooralhikmaha.

Python 3 standard library only. Run it once, signed in to X as @nooralhikmaha:

    python3 scripts/x_oauth2_auth.py

Reads X_CLIENT_ID / X_CLIENT_SECRET from the environment, or asks for them with
a hidden prompt. Prints the X authorize URL, then asks you to paste the URL the
browser was redirected to (https://nooralhikmah.com/auth/callback?state=...&code=...).
It checks `state`, exchanges the code for tokens, and stores the refresh token:
  * with `gh secret set X_REFRESH_TOKEN` if the GitHub CLI is logged in, or
  * in a local file with mode 0600, plus instructions to add it by hand.
No token, secret, or authorization code is ever printed.
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
REDIRECT_URI = "https://nooralhikmah.com/auth/callback"
# `media` is the current upload scope; `media.write` is its deprecated alias,
# which X says existing tokens keep working with. Both are requested so the
# card upload works whichever name the app accepts.
SCOPES = "tweet.read tweet.write users.read media.write media offline.access"
REPO = "zghazaleh/noor-social"
SECRET_NAME = "X_REFRESH_TOKEN"
DEFAULT_OUT = Path.home() / ".noor_x_refresh_token"


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(client_id: str, challenge: str, state: str) -> str:
    q = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }, quote_via=urllib.parse.quote)
    return f"{AUTHORIZE_URL}?{q}"


def parse_callback(pasted: str, expected_state: str) -> str:
    """Return the authorization code from the pasted redirect URL."""
    pasted = pasted.strip()
    if not pasted:
        raise ValueError("nothing pasted")
    query = urllib.parse.urlsplit(pasted).query if "?" in pasted else pasted.lstrip("?")
    params = urllib.parse.parse_qs(query)
    if "error" in params:
        raise ValueError("X returned an error: " + params["error"][0])
    state = (params.get("state") or [""])[0]
    if not hmac.compare_digest(state, expected_state):
        raise ValueError("state mismatch — the redirect did not come from this authorization; start again")
    code = (params.get("code") or [""])[0]
    if not code:
        raise ValueError("no 'code' parameter in the pasted URL")
    return code


def basic_auth(client_id: str, client_secret: str) -> str:
    q = lambda v: urllib.parse.quote(v, safe="")
    return "Basic " + base64.b64encode(f"{q(client_id)}:{q(client_secret)}".encode()).decode()


def exchange_code(code: str, verifier: str, client_id: str, client_secret: str) -> dict:
    body = urllib.parse.urlencode({
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": basic_auth(client_id, client_secret),
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read().decode())
            detail = err.get("error_description") or err.get("error") or ""
        except Exception:
            detail = ""
        raise RuntimeError(f"token exchange failed: HTTP {exc.code} {detail}".strip()) from None


def write_private(path: Path, value: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, value.encode())
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def gh_logged_in() -> bool:
    if not shutil.which("gh"):
        return False
    return subprocess.run(["gh", "auth", "status"], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def store_with_gh(refresh: str) -> bool:
    r = subprocess.run(["gh", "secret", "set", SECRET_NAME, "--repo", REPO],
                       input=refresh.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return r.returncode == 0


def read_credential(name: str, label: str) -> str:
    val = (os.environ.get(name) or "").strip()
    if val:
        return val
    return getpass.getpass(f"{label} (hidden): ").strip()


def main() -> int:
    client_id = read_credential("X_CLIENT_ID", "X OAuth 2.0 Client ID")
    client_secret = read_credential("X_CLIENT_SECRET", "X OAuth 2.0 Client Secret")
    if not client_id or not client_secret:
        print("Client ID and Client Secret are required.", file=sys.stderr)
        return 1

    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    print("\n1. Make sure this browser is signed in to X as @nooralhikmaha.")
    print("2. Open this URL and click Authorize:\n")
    print(authorize_url(client_id, challenge, state))
    print("\n3. X redirects to https://nooralhikmah.com/auth/callback?state=...&code=...")
    print("   (the page itself may show a notice; that is fine). Copy the FULL address-bar URL.\n")
    pasted = input("Paste the redirected URL here: ")
    try:
        code = parse_callback(pasted, state)
    except ValueError as exc:
        print(f"Could not use that URL: {exc}", file=sys.stderr)
        return 1
    try:
        tok = exchange_code(code, verifier, client_id, client_secret)
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else f"token exchange failed: {type(exc).__name__}",
              file=sys.stderr)
        return 1

    refresh = tok.get("refresh_token")
    granted = tok.get("scope", "")
    if not refresh:
        print("X did not return a refresh token (was offline.access granted?). Nothing stored.", file=sys.stderr)
        return 1
    print(f"\nAuthorized. Granted scopes: {granted or '(not reported)'}")
    if granted and "offline.access" not in granted.split():
        print("Warning: offline.access was not granted; the refresh token may not work.", file=sys.stderr)

    if gh_logged_in():
        ans = input(f"Save it as the {SECRET_NAME} Actions secret in {REPO} now? [Y/n] ").strip().lower()
        if ans in ("", "y", "yes") and store_with_gh(refresh):
            print(f"Saved {SECRET_NAME} to {REPO} Actions secrets.")
            return 0
        print("Not saved with gh.")
    out = Path(os.environ.get("X_REFRESH_TOKEN_FILE") or DEFAULT_OUT)
    write_private(out, refresh)
    print(f"Refresh token written to {out} (mode 0600, not shown).")
    print("Add it to GitHub without displaying it:")
    print(f"  gh secret set {SECRET_NAME} --repo {REPO} < {out} && rm -f {out}")
    print(f"Or paste its contents into GitHub → {REPO} → Settings → Secrets and variables → Actions → {SECRET_NAME}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
