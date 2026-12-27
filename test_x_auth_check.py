#!/usr/bin/env python3
"""Offline, synthetic tests for scripts/x_auth_check.py and
.github/workflows/x-auth-check.yml. No real secrets. Socket connect and
urlopen are blocked in this process; children this module starts reinstall
the same Python patches. That is not OS-level network isolation. X/GitHub
HTTP is replaced with a scripted fake. Nothing here performs the live check."""
from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "scripts" / "x_auth_check.py"
WF = ROOT / ".github" / "workflows" / "x-auth-check.yml"
DAILY = ROOT / ".github" / "workflows" / "daily-post.yml"


class NetworkBlocked(AssertionError):
    pass


def _blocked(*a, **k):
    raise NetworkBlocked("network access attempted in offline test")


_PATCHES = []
_REAL_SUBPROCESS_RUN = subprocess.run

# Children do not inherit this process's socket patches. Reinstall them
# before the child runs any test target. This is still not OS isolation.
_CHILD_BOOTSTRAP = r"""
import runpy, socket, sys, urllib.request

def _blocked(*a, **k):
    raise OSError("network blocked in offline child")

socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
urllib.request.urlopen = _blocked
script = sys.argv[1]
sys.argv = sys.argv[1:]
if script == "-c":
    exec(compile(sys.argv[1], "<offline-child>", "exec"), {"__name__": "__main__"})
else:
    runpy.run_path(script, run_name="__main__")
"""


def run_offline_child(py_args, env, timeout=30):
    """Start a Python child with the same in-process network block."""
    return _REAL_SUBPROCESS_RUN(
        [sys.executable, "-c", _CHILD_BOOTSTRAP, *py_args],
        capture_output=True, text=True, env=env, timeout=timeout)


def _guarded_subprocess_run(argv, *a, **k):
    cmd = argv[0] if isinstance(argv, (list, tuple)) and argv else argv
    raise AssertionError(f"unexpected subprocess in offline test: {cmd}")


def setUpModule():
    for target in ("socket.socket.connect", "socket.socket.connect_ex",
                   "socket.create_connection", "socket.getaddrinfo",
                   "urllib.request.urlopen"):
        p = mock.patch(target, _blocked)
        p.start()
        _PATCHES.append(p)
    p = mock.patch("subprocess.run", _guarded_subprocess_run)
    p.start()
    _PATCHES.append(p)


def tearDownModule():
    for p in _PATCHES:
        p.stop()


spec = importlib.util.spec_from_file_location("x_auth_check", SCRIPT)
xc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xc)

FAKE = {
    "X_CLIENT_ID": "FAKECLIENTID_q1w2",
    "X_CLIENT_SECRET": "FAKECLIENTSECRET_e3r4",
    "X_REFRESH_TOKEN": "FAKEOLDREFRESH_t5y6",
    "X_GH_SECRETS_PAT": "FAKEPAT_u7i8",
}
NEW_RT = "FAKENEWREFRESH_o9p0"
ACCESS = "FAKEACCESS_a1s2"
BODY_MARK = "BODYMARKER_d3f4"
SCOPE_STR = "tweet.read users.read media offline.access"
SENSITIVE = list(FAKE.values()) + [NEW_RT, ACCESS, BODY_MARK, "Basic ", "Bearer ",
                                   SCOPE_STR, "offline.access", "tweet.read", "users.read",
                                   "media.write", '"scope"', "1234567890", "nooralhikmaha"]


def base_env(**over):
    env = dict(FAKE, GITHUB_REPOSITORY="zghazaleh/noor-social",
               CHECK_IDENTITY="true", CHECK_MEDIA="false",
               X_AUTH_GUARD_PASSED="true", X_ENABLED_SNAPSHOT="false")
    env.update(over)
    return env


class FakeHTTP:
    def __init__(self, script, events):
        self.script = list(script)
        self.events = events
        self.calls = []

    def __call__(self, method, url, headers, body=None, timeout=None):
        base = url.split("?", 1)[0]
        if not xc._allowed(base) or (base == xc.X_ME_URL and method != "GET"):
            raise xc.NotAllowed()
        self.calls.append((method, base, dict(headers), body))
        self.events.append(("http", method, base))
        if not self.script:
            raise AssertionError(f"unexpected extra call {method} {base}")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        st, payload = item
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return st, raw


def tok_ok(**extra):
    d = {"token_type": "bearer", "access_token": ACCESS, "refresh_token": NEW_RT,
         "expires_in": 7200, "scope": SCOPE_STR}
    d.update(extra)
    return (200, d)


ME_OK = (200, {"data": {"id": "1234567890", "username": "nooralhikmaha", "name": BODY_MARK}})
MEDIA_OK = (200, {"data": {"id": "1880000000000000000", "media_key": "3_1"}})


GH_PRESENT = lambda name: "/usr/bin/gh"  # noqa: E731


def run(env, script, persist_result=(True, "ok"), persist_exc=None):
    events = []
    http = FakeHTTP(script, events)
    persisted = []

    def persist(v):
        events.append(("persist",))
        persisted.append(v)
        if persist_exc:
            raise persist_exc
        return persist_result

    out = io.StringIO()
    rc = xc.run_check(env, http=http, persist=persist, out=out, which=GH_PRESENT)
    return rc, out.getvalue(), http, events, persisted


def last_rec(out):
    lines = [l for l in out.splitlines() if l.startswith("X_AUTH_CHECK ")]
    return json.loads(lines[-1][len("X_AUTH_CHECK "):])


class NoLeakMixin:
    def assertNoLeak(self, out):
        for s in SENSITIVE:
            self.assertNotIn(s, out, f"leaked {s!r}")


class GateTests(unittest.TestCase, NoLeakMixin):
    def test_both_false_no_calls(self):
        rc, out, http, events, _ = run(base_env(CHECK_IDENTITY="false", CHECK_MEDIA="false"), [])
        self.assertEqual((http.calls, events), ([], []))
        self.assertEqual(last_rec(out)["reason"], "nothing_requested")

    def test_gate_reads_only_inputs(self):
        seen = []

        class Spy(dict):
            def get(self, k, d=None):
                seen.append(k)
                return super().get(k, d)
        xc.gate(Spy(base_env(CHECK_IDENTITY="false")))
        self.assertEqual(sorted(set(seen)), ["CHECK_IDENTITY", "CHECK_MEDIA"])

    def test_gate_writes_proceed_only_when_valid(self):
        with tempfile.TemporaryDirectory() as d:
            gho = Path(d) / "out"
            for ci, cm, want_rc, want in (("false", "false", 0, ""), ("false", "true", 1, ""),
                                          ("true", "false", 0, "proceed=true\n")):
                gho.write_text("")
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = xc.main(["gate"], env={"CHECK_IDENTITY": ci, "CHECK_MEDIA": cm,
                                                "GITHUB_OUTPUT": str(gho)})
                self.assertEqual((rc, gho.read_text()), (want_rc, want), (ci, cm))

    def test_media_without_identity_refused(self):
        rc, out, http, _, _ = run(base_env(CHECK_IDENTITY="false", CHECK_MEDIA="true"), [])
        self.assertEqual((rc, http.calls), (1, []))
        self.assertEqual(last_rec(out)["reason"], "media_requires_identity")

    def test_invalid_input_refused(self):
        rc, out, http, _, _ = run(base_env(CHECK_IDENTITY="yes"), [])
        self.assertEqual((rc, http.calls), (1, []))
        self.assertEqual(last_rec(out)["reason"], "invalid_input")

    def test_guard_not_passed_no_calls(self):
        for v in ("", "false", "yes"):
            rc, out, http, events, _ = run(base_env(X_AUTH_GUARD_PASSED=v), [])
            self.assertEqual((rc, events), (1, []))
            self.assertEqual(last_rec(out)["reason"], "guard_not_passed")

    def test_x_enabled_snapshot_true_no_calls(self):
        rc, out, http, events, _ = run(base_env(X_ENABLED_SNAPSHOT="True"), [])
        self.assertEqual((rc, events), (1, []))
        self.assertEqual(last_rec(out)["reason"], "x_enabled_must_be_off")

    def test_missing_persistence_prereqs_before_refresh(self):
        for k, reason in (("X_GH_SECRETS_PAT", "missing_X_GH_SECRETS_PAT"),
                          ("GITHUB_REPOSITORY", "missing_or_invalid_GITHUB_REPOSITORY"),
                          ("X_CLIENT_SECRET", "missing_x_oauth2_secrets")):
            rc, out, http, events, _ = run(base_env(**{k: ""}), [])
            self.assertEqual((rc, events), (1, []), k)
            self.assertEqual(last_rec(out)["reason"], reason)


class FlowTests(unittest.TestCase, NoLeakMixin):
    def test_identity_only(self):
        rc, out, http, events, persisted = run(base_env(), [tok_ok(), ME_OK])
        self.assertEqual(rc, 0)
        self.assertEqual(events, [("http", "POST", xc.X_TOKEN_URL), ("persist",),
                                  ("http", "GET", xc.X_ME_URL)])
        self.assertEqual(persisted, [NEW_RT])
        rec = last_rec(out)
        self.assertEqual((rec["identity"], rec["media"], rec["username_matches"], rec["persisted"]),
                         ("ok", "not_requested", True, True))
        self.assertEqual(set(rec), {"mode", "result", "reason", "identity", "media",
                                    "username_matches", "persisted"})
        self.assertFalse(any("tweets" in c[1] or "media" in c[1] for c in http.calls))
        m, url, h, body = http.calls[0]
        self.assertTrue(h["Authorization"].startswith("Basic "))
        self.assertIn(b"grant_type=refresh_token", body)
        self.assertEqual(http.calls[1][2]["Authorization"], "Bearer " + ACCESS)
        self.assertNoLeak(out)

    def test_media_after_identity_and_persist(self):
        rc, out, http, events, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok(), ME_OK, MEDIA_OK])
        self.assertEqual(rc, 0)
        self.assertEqual(events, [("http", "POST", xc.X_TOKEN_URL), ("persist",),
                                  ("http", "GET", xc.X_ME_URL), ("http", "POST", xc.X_MEDIA_URL)])
        m, url, h, body = http.calls[2]
        png = xc.tiny_png()
        self.assertIn(png, body)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLess(len(png), 100)
        self.assertIn(b'name="media_category"\r\n\r\ntweet_image', body)
        self.assertTrue(h["Content-Type"].startswith("multipart/form-data; boundary="))
        rec = last_rec(out)
        self.assertEqual((rec["media"], rec["media_id_present"]), ("ok", True))
        self.assertNotIn("1880000000000000000", out)
        self.assertNoLeak(out)

    def test_persist_failure_stops(self):
        rc, out, http, events, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok()],
                                       persist_result=(False, "gh_exit_1"))
        self.assertEqual(rc, 1)
        self.assertEqual(events, [("http", "POST", xc.X_TOKEN_URL), ("persist",)])
        self.assertEqual(last_rec(out)["reason"], "rotated_token_persist_failed:gh_exit_1")
        self.assertNoLeak(out)

    def test_persist_exception_stops_and_hides_message(self):
        rc, out, http, _, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok()],
                                  persist_exc=RuntimeError("boom " + NEW_RT))
        self.assertEqual((rc, len(http.calls)), (1, 1))
        self.assertEqual(last_rec(out)["reason"],
                         "rotated_token_persist_failed:persist_exception:RuntimeError")
        self.assertNoLeak(out)

    def test_200_without_rotated_token_stops(self):
        rc, out, http, _, persisted = run(base_env(CHECK_MEDIA="true"),
                                          [(200, {"access_token": ACCESS, "token_type": "bearer"})])
        self.assertEqual((rc, persisted, len(http.calls)), (1, [], 1))
        self.assertEqual(last_rec(out)["reason"], "refresh_no_rotated_token")
        self.assertNoLeak(out)

    def test_refresh_rejected_no_retry_and_no_body(self):
        rc, out, http, _, _ = run(base_env(), [(400, {"error": "invalid_grant",
                                                      "error_description": BODY_MARK})])
        self.assertEqual((rc, len(http.calls)), (1, 1))
        self.assertEqual(last_rec(out)["reason"], "refresh_http_400")
        self.assertNoLeak(out)

    def test_missing_gh_makes_zero_requests(self):
        for which in (lambda n: None, lambda n: ""):
            events, o = [], io.StringIO()
            fake = FakeHTTP([tok_ok(), ME_OK, MEDIA_OK], events)
            rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=fake, out=o, which=which,
                              persist=lambda v: (events.append(("persist",)), (True, "ok"))[1])
            self.assertEqual((rc, fake.calls, events), (1, [], []))
            self.assertEqual(last_rec(o.getvalue())["reason"], "missing_gh_binary")

    def test_missing_gh_default_lookup_makes_zero_requests(self):
        events, o = [], io.StringIO()
        fake = FakeHTTP([tok_ok()], events)
        with mock.patch.object(xc.shutil, "which", return_value=None):
            rc = xc.run_check(base_env(), http=fake, out=o)  # default persist + default which
        self.assertEqual((rc, fake.calls), (1, []))
        self.assertEqual(last_rec(o.getvalue())["reason"], "missing_gh_binary")

    def test_response_error_strings_never_emitted(self):
        secretish = "abcdefghijklmnop_qrstuv_wxyz"   # lowercase, matched the old [a-z_] filter
        bodies = {"error": secretish, "error_description": secretish + "_desc",
                  "title": secretish, "detail": secretish, "type": secretish}
        cases = [
            ([(400, bodies)], "refresh_http_400"),
            ([(401, bodies)], "refresh_http_401"),
            ([(500, b"not json " + secretish.encode())], "refresh_http_500"),
            ([tok_ok(), (403, bodies)], "identity_http_403"),
            ([tok_ok(), ME_OK, (403, bodies)], "media_http_403"),
            ([tok_ok(), ME_OK, (400, bodies)], "media_http_400"),
            ([("200 " + secretish, bodies)], "refresh_http_unknown"),
        ]
        for script, reason in cases:
            rc, out, _, _, _ = run(base_env(CHECK_MEDIA="true"), script)
            self.assertEqual((rc, last_rec(out)["reason"]), (1, reason))
            self.assertNotIn(secretish, out)
            self.assertNotIn("invalid_grant", out)
            self.assertNoLeak(out)

    def test_status_helper(self):
        for v, want in ((400, "400"), (599, "599"), (99, "unknown"), (600, "unknown"),
                        (True, "unknown"), ("400", "unknown"), (None, "unknown"), (4.0, "unknown")):
            self.assertEqual(xc._status(v), want, v)

    def test_refresh_persist_only_on_int_200(self):
        rt_body = lambda **kw: dict({"access_token": ACCESS, "refresh_token": NEW_RT,
                                     "token_type": "bearer"}, **kw)
        cases = [
            # (refresh response, expected rc, expected reason, persisted values, http calls)
            ((200, rt_body()), 0, "ok", [NEW_RT], 2),
            ((200, {"access_token": ACCESS}), 1, "refresh_no_rotated_token", [], 1),
            ((400, rt_body()), 1, "refresh_non_200_with_refresh_token:400", [], 1),
            ((401, rt_body()), 1, "refresh_non_200_with_refresh_token:401", [], 1),
            ((500, rt_body()), 1, "refresh_non_200_with_refresh_token:500", [], 1),
            ((400, {"error": "invalid_request"}), 1, "refresh_http_400", [], 1),
            ((400, rt_body(refresh_token=12345)), 1, "refresh_http_400", [], 1),
            ((401, rt_body(refresh_token={"t": NEW_RT})), 1, "refresh_http_401", [], 1),
            ((500, rt_body(refresh_token=["x"])), 1, "refresh_http_500", [], 1),
            ((400, rt_body(refresh_token="   ")), 1, "refresh_http_400", [], 1),
            ((201, rt_body()), 1, "refresh_non_200_with_refresh_token:201", [], 1),
            (("200", rt_body()), 1, "refresh_non_200_with_refresh_token:unknown", [], 1),
            ((True, rt_body()), 1, "refresh_non_200_with_refresh_token:unknown", [], 1),
        ]
        for resp, want_rc, want_reason, want_persisted, want_calls in cases:
            script = [resp, ME_OK] if want_rc == 0 else [resp]
            rc, out, http, events, persisted = run(base_env(), script)
            rec = last_rec(out)
            self.assertEqual((rc, rec["reason"], persisted, len(http.calls)),
                             (want_rc, want_reason, want_persisted, want_calls), resp[0])
            self.assertEqual(rec["persisted"], bool(want_persisted))
            if want_rc:
                self.assertNotIn(("persist",), events)
                self.assertEqual(rec["identity"], "not_run")
            self.assertNoLeak(out)
            self.assertNotIn("12345", out)

    def test_non_200_with_refresh_token_does_not_touch_stored_secret(self):
        # default persist path with a fake gh runner: gh must never be invoked
        gh_calls = []
        with mock.patch.object(xc.subprocess, "run", side_effect=lambda *a, **k: gh_calls.append(a) or mock.Mock(returncode=0)):
            for st in (400, 401, 500):
                events, o = [], io.StringIO()
                fake = FakeHTTP([(st, {"refresh_token": NEW_RT, "access_token": ACCESS})], events)
                rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=fake, out=o, which=GH_PRESENT)
                self.assertEqual((rc, len(fake.calls)), (1, 1))
                self.assertEqual(last_rec(o.getvalue())["reason"], f"refresh_non_200_with_refresh_token:{st}")
                self.assertNotIn(NEW_RT, o.getvalue())
        self.assertEqual(gh_calls, [])

    def test_ambiguous_refresh_not_retried(self):
        for exc in (TimeoutError("t " + FAKE["X_REFRESH_TOKEN"]), urllib.error.URLError("u"),
                    ConnectionResetError(), OSError("o")):
            rc, out, http, _, persisted = run(base_env(CHECK_MEDIA="true"), [exc])
            self.assertEqual((rc, len(http.calls), persisted), (1, 1, []), type(exc))
            self.assertTrue(last_rec(out)["reason"].startswith("refresh_ambiguous:"))
            self.assertNoLeak(out)

    def test_cancellation_during_refresh_not_retried(self):
        rc, out, http, _, persisted = run(base_env(CHECK_MEDIA="true"), [xc.Interrupted()])
        self.assertEqual((rc, len(http.calls), persisted), (1, 1, []))
        self.assertEqual(last_rec(out)["reason"], "refresh_interrupted_ambiguous")

    def test_cancellation_during_persist_stops(self):
        rc, out, http, _, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok()],
                                  persist_exc=xc.Interrupted())
        self.assertEqual((rc, len(http.calls)), (1, 1))
        rec = last_rec(out)
        self.assertEqual((rec["reason"], rec["persisted"]), ("persist_interrupted_ambiguous", False))

    def test_signal_handler_raises_interrupted(self):
        with self.assertRaises(xc.Interrupted):
            xc._on_signal(15, None)

    def test_username_mismatch_reported_no_media(self):
        me = (200, {"data": {"id": "42", "username": "someoneelse"}})
        rc, out, http, _, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok(), me])
        rec = last_rec(out)
        self.assertEqual(rc, 1)
        self.assertEqual((rec["identity"], rec["username_matches"], rec["reason"], rec["media"]),
                         ("mismatch", False, "identity_username_mismatch", "not_run"))
        self.assertEqual(len(http.calls), 2)

    def test_identity_failure_stops_before_media(self):
        rc, out, http, _, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok(), (401, {"detail": BODY_MARK})])
        self.assertEqual((rc, len(http.calls)), (1, 2))
        self.assertEqual(last_rec(out)["reason"], "identity_http_401")
        self.assertNoLeak(out)

    def test_media_failure_reported(self):
        rc, out, _, _, _ = run(base_env(CHECK_MEDIA="true"), [tok_ok(), ME_OK, (403, {"detail": BODY_MARK})])
        self.assertEqual(rc, 1)
        self.assertEqual(last_rec(out)["reason"], "media_http_403")
        self.assertNoLeak(out)

    def test_scope_never_emitted_any_shape(self):
        for scope in (SCOPE_STR, "tweet.read media.write", "", None, 5, ["media"],
                      "tweet.read " + ACCESS, "media " + FAKE["X_CLIENT_SECRET"]):
            tok = tok_ok()
            if scope is None:
                del tok[1]["scope"]
            else:
                tok[1]["scope"] = scope
            for media in ("false", "true"):
                script = [tok, ME_OK] + ([MEDIA_OK] if media == "true" else [])
                rc, out, _, _, _ = run(base_env(CHECK_MEDIA=media), script)
                rec = last_rec(out)
                self.assertEqual(rc, 0, (scope, media))
                self.assertNotIn("scope", out)
                self.assertNotIn("media_scope_reported", rec)
                self.assertNoLeak(out)
                if isinstance(scope, str):
                    for word in scope.split():
                        if word != "media":  # "media" is also an output key name
                            self.assertNotIn(word, out, word)

    def test_output_fields_are_minimal_for_every_outcome(self):
        allowed = {"mode", "result", "reason", "identity", "media", "username_matches",
                   "media_id_present", "persisted", "blocking_runs"}
        scenarios = [
            [tok_ok(), ME_OK],
            [tok_ok(), ME_OK, MEDIA_OK],
            [tok_ok(), (200, {"data": {"id": "42", "username": "someoneelse"}})],
            [tok_ok(), (401, {"detail": BODY_MARK, "scope": SCOPE_STR})],
            [tok_ok(), ME_OK, (403, {"detail": BODY_MARK})],
            [tok_ok(), ME_OK, (403, {
                "type": "https://api.x.com/2/problems/missing-scopes",
                "title": BODY_MARK, "detail": BODY_MARK,
                "missing_scopes": ["media"],
            })],
            [(400, {"error": "invalid_scope", "error_description": SCOPE_STR})],
            [TimeoutError(SCOPE_STR)],
        ]
        for sc in scenarios:
            rc, out, _, _, _ = run(base_env(CHECK_MEDIA="true"), sc)
            self.assertTrue(set(last_rec(out)) <= allowed, last_rec(out))
            self.assertNotIn("someoneelse", out)
            self.assertNoLeak(out)

    def test_hostile_values_redacted(self):
        buf = io.StringIO()
        xc.emit({"mode": "check", "result": "fail", "reason": "x " + NEW_RT,
                 "scope": SCOPE_STR, "username": "nooralhikmaha", "user_id": "1234567890",
                 "access_token": ACCESS}, buf)
        self.assertIn('"reason": "redacted"', buf.getvalue())
        for k in ("scope", "username\"", "user_id", "access_token"):
            self.assertNotIn(k, buf.getvalue())
        self.assertNoLeak(buf.getvalue())

    def test_unexpected_exception_prints_type_only(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(xc, "run_check", side_effect=ValueError(FAKE["X_CLIENT_SECRET"])):
            rc = xc.main(["check"], env=base_env())
        self.assertEqual(rc, 1)
        self.assertIn("unexpected:ValueError", out.getvalue())
        self.assertNotIn("Traceback", out.getvalue())
        self.assertNoLeak(out.getvalue())


MISSING_SCOPES_TYPE = "https://api.x.com/2/problems/missing-scopes"
MEDIA_403_SPECIFIC = "media_http_403_missing_media_scope"
MEDIA_403_GENERIC = "media_http_403"


def missing_scopes_body(scopes, **extra):
    body = {
        "type": MISSING_SCOPES_TYPE,
        "title": BODY_MARK,
        "detail": BODY_MARK + " " + SCOPE_STR,
        "status": 403,
        "missing_scopes": scopes,
        "access_token": ACCESS,
        "refresh_token": NEW_RT,
        "scope": SCOPE_STR,
    }
    body.update(extra)
    return body


class Media403ClassifierTests(unittest.TestCase, NoLeakMixin):
    """Synthetic media-upload 403 bodies only. No network, no real credentials."""

    def _run_media_403(self, payload):
        rc, out, http, events, persisted = run(
            base_env(CHECK_MEDIA="true"), [tok_ok(), ME_OK, (403, payload)])
        rec = last_rec(out)
        return rc, out, http, events, persisted, rec

    def _assert_fixed_fail(self, out, rec, reason):
        self.assertEqual(rec["reason"], reason)
        self.assertIn(reason, (MEDIA_403_GENERIC, MEDIA_403_SPECIFIC))
        self.assertEqual(rec["media"], "failed")
        self.assertEqual(rec["identity"], "ok")
        self.assertTrue(rec["persisted"])
        self.assertNotIn("missing_scopes", out)
        self.assertNotIn("missing-scopes", out)
        self.assertNotIn(MISSING_SCOPES_TYPE, out)
        self.assertNotIn("client-forbidden", out)
        self.assertNotIn("unsupported-authentication", out)
        self.assertNotIn("not-authorized-for-resource", out)
        self.assertNotIn("media.write", out)
        self.assertNoLeak(out)

    def test_classifier_accepts_only_media_family_lists(self):
        cases = [
            (missing_scopes_body(["media"]), MEDIA_403_SPECIFIC),
            (missing_scopes_body(["media.write"]), MEDIA_403_SPECIFIC),
            (missing_scopes_body(["media", "media.write"]), MEDIA_403_SPECIFIC),
            (missing_scopes_body(["media.write", "media"]), MEDIA_403_SPECIFIC),
            (missing_scopes_body(["media", "media"]), MEDIA_403_SPECIFIC),
            (json.dumps(missing_scopes_body(["media"])).encode(), MEDIA_403_SPECIFIC),
        ]
        for payload, want in cases:
            raw = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload).encode()
            self.assertEqual(xc.classify_media_http_403(raw), want, payload)

    def test_classifier_rejects_malformed_and_malicious_shapes(self):
        generic_payloads = [
            None,
            "not-bytes",
            403,
            b"",
            b"not json " + BODY_MARK.encode(),
            b"\xff\xfe" + BODY_MARK.encode(),
            b"[]",
            b'"' + BODY_MARK.encode() + b'"',
            b"null",
            {"detail": BODY_MARK},
            missing_scopes_body([]),
            missing_scopes_body(["tweet.write"]),
            missing_scopes_body(["users.read"]),
            missing_scopes_body(["media", "users.read"]),
            missing_scopes_body(["media.write", "tweet.read"]),
            missing_scopes_body(["Media"]),
            missing_scopes_body([" media"]),
            missing_scopes_body(["media "]),
            missing_scopes_body(["media\n"]),
            missing_scopes_body(["media.write "]),
            missing_scopes_body([ACCESS]),
            missing_scopes_body([BODY_MARK]),
            missing_scopes_body([1]),
            missing_scopes_body([None]),
            missing_scopes_body([True]),
            missing_scopes_body([["media"]]),
            missing_scopes_body([{"scope": "media"}]),
            missing_scopes_body("media"),
            missing_scopes_body({"0": "media"}),
            {"type": MISSING_SCOPES_TYPE, "detail": BODY_MARK},
            {"type": MISSING_SCOPES_TYPE, "missing_scopes": None, "detail": BODY_MARK},
            {"type": MISSING_SCOPES_TYPE + "/", "missing_scopes": ["media"], "detail": BODY_MARK},
            {"type": "https://api.twitter.com/2/problems/missing-scopes",
             "missing_scopes": ["media"], "detail": BODY_MARK},
            {"type": "https://api.x.com/2/problems/missing-scopes ",
             "missing_scopes": ["media"], "detail": BODY_MARK},
            {"type": "HTTPS://API.X.COM/2/problems/missing-scopes",
             "missing_scopes": ["media"], "detail": BODY_MARK},
            {"type": ["https://api.x.com/2/problems/missing-scopes"],
             "missing_scopes": ["media"], "detail": BODY_MARK},
            {"type": "https://api.x.com/2/problems/client-forbidden",
             "missing_scopes": ["media"], "detail": BODY_MARK, "reason": BODY_MARK},
            {"type": "https://api.x.com/2/problems/unsupported-authentication",
             "provided_auth_type": BODY_MARK, "supported_auth_types": [BODY_MARK],
             "detail": BODY_MARK},
            {"type": "https://api.x.com/2/problems/not-authorized-for-resource",
             "detail": "client IP not allowed: 203.0.113.9 " + BODY_MARK},
            {"type": "about:blank", "title": "Forbidden",
             "detail": "missing media.write " + BODY_MARK, "missing_scopes": ["media"]},
            {"title": BODY_MARK, "detail": "Your credentials do not allow access to this resource",
             "missing_scopes": ["media"]},
        ]
        for payload in generic_payloads:
            raw = json.dumps(payload).encode() if isinstance(payload, dict) else payload
            self.assertEqual(xc.classify_media_http_403(raw), MEDIA_403_GENERIC, payload)

    def test_media_403_specific_reason_and_no_leak(self):
        for scopes in (["media"], ["media.write"], ["media", "media.write"]):
            rc, out, http, events, persisted, rec = self._run_media_403(missing_scopes_body(scopes))
            self.assertEqual(rc, 1)
            self._assert_fixed_fail(out, rec, MEDIA_403_SPECIFIC)
            self.assertEqual(len(http.calls), 3)
            self.assertEqual(http.calls[-1][0:2], ("POST", xc.X_MEDIA_URL))
            self.assertEqual(persisted, [NEW_RT])
            self.assertEqual(events.count(("persist",)), 1)
            self.assertEqual([e for e in events if e[0] == "http"].__len__(), 3)

    def test_media_403_generic_for_other_and_malicious_bodies(self):
        payloads = [
            {"detail": BODY_MARK},
            missing_scopes_body(["tweet.write"]),
            missing_scopes_body(["media", "offline.access"]),
            missing_scopes_body([]),
            missing_scopes_body("media"),
            {"type": MISSING_SCOPES_TYPE, "title": BODY_MARK, "detail": BODY_MARK},
            {"type": "https://api.x.com/2/problems/client-forbidden",
             "detail": BODY_MARK, "registration_url": "https://example.invalid/" + BODY_MARK},
            {"type": "https://api.x.com/2/problems/not-authorized-for-resource",
             "detail": "client IP not allowed: 203.0.113.9"},
            {"type": "about:blank", "detail": "missing media.write " + BODY_MARK},
            b"<html>" + BODY_MARK.encode() + b" missing-scopes media.write</html>",
            b'{"type":"' + MISSING_SCOPES_TYPE.encode() + b'","missing_scopes":["media"]',
        ]
        for payload in payloads:
            rc, out, http, _, persisted, rec = self._run_media_403(payload)
            self.assertEqual((rc, len(http.calls), persisted), (1, 3, [NEW_RT]), payload)
            self._assert_fixed_fail(out, rec, MEDIA_403_GENERIC)
            self.assertNotIn("203.0.113.9", out)
            self.assertNotIn("example.invalid", out)
            self.assertNotIn("tweet.write", out)
            self.assertNotIn("<html>", out)

    def test_classifier_not_used_for_non_403_or_identity(self):
        body = missing_scopes_body(["media"])
        cases = [
            ([tok_ok(), (403, body)], "identity_http_403", 2, "not_run"),
            ([tok_ok(), ME_OK, (401, body)], "media_http_401", 3, "failed"),
            ([tok_ok(), ME_OK, (400, body)], "media_http_400", 3, "failed"),
            ([tok_ok(), ME_OK, (429, body)], "media_http_429", 3, "failed"),
            ([tok_ok(), ME_OK, (500, body)], "media_http_500", 3, "failed"),
            ([(403, {"type": MISSING_SCOPES_TYPE, "missing_scopes": ["media"],
                     "detail": BODY_MARK})], "refresh_http_403", 1, "not_run"),
        ]
        for script, reason, n_calls, media in cases:
            rc, out, http, _, persisted = run(base_env(CHECK_MEDIA="true"), script)
            rec = last_rec(out)
            self.assertEqual((rc, rec["reason"], rec["media"], len(http.calls)),
                             (1, reason, media, n_calls), reason)
            self.assertNotEqual(rec["reason"], MEDIA_403_SPECIFIC)
            self.assertNotIn("missing_scopes", out)
            self.assertNotIn(MISSING_SCOPES_TYPE, out)
            self.assertNoLeak(out)
            if reason.startswith("refresh_"):
                self.assertEqual(persisted, [])
                self.assertEqual(rec["identity"], "not_run")

    def test_media_403_does_not_retry_or_add_calls(self):
        rc, out, http, events, persisted, rec = self._run_media_403(
            missing_scopes_body(["media.write"]))
        self.assertEqual(rc, 1)
        self.assertEqual(rec["reason"], MEDIA_403_SPECIFIC)
        self.assertEqual([c[1] for c in http.calls],
                         [xc.X_TOKEN_URL, xc.X_ME_URL, xc.X_MEDIA_URL])
        self.assertEqual(len(http.calls), 3)
        self.assertEqual(events, [("http", "POST", xc.X_TOKEN_URL), ("persist",),
                                  ("http", "GET", xc.X_ME_URL),
                                  ("http", "POST", xc.X_MEDIA_URL)])
        self.assertEqual(persisted, [NEW_RT])
        self._assert_fixed_fail(out, rec, MEDIA_403_SPECIFIC)

    def test_injected_reason_and_headers_never_emitted(self):
        payload = missing_scopes_body(
            ["media"],
            reason=ACCESS,
            authorization="Bearer " + ACCESS,
            **{"x-request-id": BODY_MARK, "www-authenticate": "Bearer " + ACCESS},
        )
        rc, out, http, _, _, rec = self._run_media_403(payload)
        self.assertEqual((rc, rec["reason"], len(http.calls)), (1, MEDIA_403_SPECIFIC, 3))
        self.assertNotIn("x-request-id", out)
        self.assertNotIn("www-authenticate", out)
        self.assertNotIn("authorization", out.lower())
        self._assert_fixed_fail(out, rec, MEDIA_403_SPECIFIC)

    def _assert_generic_media_403_body(self, raw):
        try:
            reason = xc.classify_media_http_403(raw)
        except Exception as exc:  # pragma: no cover - audit requires no raise
            self.fail(f"classifier raised {type(exc).__name__}")
        self.assertEqual(reason, MEDIA_403_GENERIC)
        rc, out, http, _, persisted, rec = self._run_media_403(raw)
        self.assertEqual((rc, rec["reason"], len(http.calls), persisted),
                         (1, MEDIA_403_GENERIC, 3, [NEW_RT]))
        self._assert_fixed_fail(out, rec, MEDIA_403_GENERIC)
        self.assertNotIn("duplicate_json_key", out)
        self.assertNotIn("RecursionError", out)
        self.assertNotIn("BODYMARKER_d3f4", out)

    def test_duplicate_json_keys_are_generic_403(self):
        specific_tail = (
            '"type":"https://api.x.com/2/problems/missing-scopes",'
            '"missing_scopes":["media"],"detail":"' + BODY_MARK + '"'
        )
        cases = [
            b'{"type":"https://api.x.com/2/problems/client-forbidden",' + specific_tail.encode() + b"}",
            b'{"type":"https://api.x.com/2/problems/missing-scopes","missing_scopes":["tweet.write"],'
            b'"missing_scopes":["media"],"detail":"' + BODY_MARK.encode() + b'"}',
            b'{"type":"https://api.x.com/2/problems/missing-scopes","type":"https://api.x.com/2/problems/missing-scopes",'
            b'"missing_scopes":["media"],"detail":"' + BODY_MARK.encode() + b'"}',
            b'{"type":"https://api.x.com/2/problems/missing-scopes","missing_scopes":["media"],'
            b'"detail":"' + BODY_MARK.encode() + b'","detail":"other"}',
            b'{"\\u0074ype":"https://api.x.com/2/problems/client-forbidden",' + specific_tail.encode() + b"}",
            b'{"outer":{"k":1,"k":2},"type":"https://api.x.com/2/problems/missing-scopes",'
            b'"missing_scopes":["media"],"detail":"' + BODY_MARK.encode() + b'"}',
        ]
        for raw in cases:
            self._assert_generic_media_403_body(raw)

    def test_pathological_nesting_is_generic_403_without_raise(self):
        nested_arr = b"[" * 10000 + b"]" * 10000
        nested_obj = b'{"a":' * 10000 + b"1" + b"}" * 10000
        prefix = (b'{"type":"https://api.x.com/2/problems/missing-scopes",'
                  b'"missing_scopes":["media"],"detail":"' + BODY_MARK.encode() + b'","x":')
        for raw in (nested_arr, nested_obj, prefix + nested_arr + b"}", prefix + nested_obj + b"}"):
            self._assert_generic_media_403_body(raw)

    def test_malformed_bodies_are_generic_403_without_raise(self):
        cases = [
            b"",
            b"{",
            b'{"type":',
            b"{'type':'https://api.x.com/2/problems/missing-scopes'}",
            b'{"type":"https://api.x.com/2/problems/missing-scopes","missing_scopes":["media"],}',
            b"\xff\xfe{" + BODY_MARK.encode(),
            b'["https://api.x.com/2/problems/missing-scopes"]',
            b"null",
            b"true",
            BODY_MARK.encode(),
        ]
        for raw in cases:
            self._assert_generic_media_403_body(raw)

    def test_non_json_nan_and_infinities_are_generic_403(self):
        type_uri = MISSING_SCOPES_TYPE
        matching = (
            '"type":"' + type_uri + '","missing_scopes":["media"],'
            '"detail":"' + BODY_MARK + '"'
        )
        cases = [
            ("{" + matching + ',"status":NaN}').encode(),
            ("{" + matching + ',"status":Infinity}').encode(),
            ("{" + matching + ',"status":-Infinity}').encode(),
            ("{" + matching + ',"extra":[NaN]}').encode(),
            ("{" + matching + ',"extra":{"n":Infinity}}').encode(),
            ("{" + matching + ',"extra":{"n":-Infinity}}').encode(),
        ]
        for raw in cases:
            self._assert_generic_media_403_body(raw)
            rc, out, http, _, persisted, rec = self._run_media_403(raw)
            self.assertEqual((rc, rec["reason"], len(http.calls), persisted),
                             (1, MEDIA_403_GENERIC, 3, [NEW_RT]))
            self.assertNotIn("NaN", out)
            self.assertNotIn("Infinity", out)
            self.assertNotIn("non_json_constant", out)


class NoPostTests(unittest.TestCase):
    def test_http_allowlist_blocks_post_endpoints_without_network(self):
        for url in ("https://api.x.com/2/tweets", "https://api.twitter.com/2/tweets",
                    "https://graph.facebook.com/v21.0/1/media_publish",
                    "https://api.github.com/repos/a/b/actions/secrets/X",
                    "http://api.x.com/2/oauth2/token"):
            with self.assertRaises(xc.NotAllowed):
                xc.http_request("POST", url, {})

    def test_allowlisted_url_still_never_touches_network_here(self):
        with self.assertRaises(NetworkBlocked):
            xc.http_request("GET", xc.X_ME_URL, {})

    def test_source_has_no_posting_paths(self):
        src = SCRIPT.read_text()
        for bad in ("2/tweets", "graph.facebook", "IG_ACCESS_TOKEN", "IG_USER_ID",
                    "FB_", "media_publish", "post-log", "x-publish-ledger", "git push"):
            self.assertNotIn(bad, src, bad)
        mods = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                mods |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                mods.add(node.module)
        self.assertNotIn("post_today", mods)
        self.assertNotIn("requests", mods)
        self.assertTrue(mods <= {"__future__", "base64", "json", "os", "re", "shutil", "signal",
                                 "struct", "subprocess", "sys", "urllib.error", "urllib.parse",
                                 "urllib.request", "zlib", "datetime"}, mods)

    def test_bare_execution_has_no_side_effects(self):
        env = {"PATH": os.environ.get("PATH", "")}
        r = run_offline_child([str(SCRIPT)], env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown_mode", r.stdout)
        r = run_offline_child([str(SCRIPT), "gate"], env)
        self.assertEqual(r.returncode, 0)
        self.assertIn("nothing_requested", r.stdout)

    def test_offline_children_cannot_use_network(self):
        env = {"PATH": os.environ.get("PATH", "")}
        probe = "import urllib.request; urllib.request.urlopen('https://example.invalid')"
        r = run_offline_child(["-c", probe], env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("network blocked in offline child", r.stderr)
        # Bare and gate children receive only PATH, so they cannot inherit a
        # runner GITHUB_TOKEN, and those modes never call HTTP or gh.
        src = SCRIPT.read_text()
        self.assertIn('if mode == "gate":', src)
        self.assertIn("Reads ONLY the two input vars.", src)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("GH_TOKEN", env)

    def test_persist_paths_do_not_spawn_gh(self):
        with self.assertRaises(AssertionError):
            subprocess.run(["gh", "secret", "set", "X_REFRESH_TOKEN"])
        self.assertEqual(xc.gh_secret_persist(NEW_RT, base_env(), which=lambda n: None),
                         (False, "missing_gh_binary"))

    def test_no_repo_log_files_written(self):
        paths = [p for p in (ROOT / "post-log.jsonl", ROOT / "x-publish-ledger.jsonl") if p.exists()]
        before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in paths}
        run(base_env(CHECK_MEDIA="true"), [tok_ok(), ME_OK, MEDIA_OK])
        self.assertEqual(before, {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in paths})


class PersistTests(unittest.TestCase):
    def test_gh_secret_set_stdin_minimal_env(self):
        seen = {}

        def runner(argv, **kw):
            seen.update(argv=argv, **kw)
            return mock.Mock(returncode=0)
        with mock.patch.dict(os.environ, {"X_CLIENT_SECRET": "LEAKME", "GH_TOKEN": "OTHER"}):
            ok = xc.gh_secret_persist(NEW_RT, base_env(), runner=runner, which=lambda n: "/usr/bin/gh")
        self.assertEqual(ok, (True, "ok"))
        self.assertEqual(seen["argv"], ["/usr/bin/gh", "secret", "set", "X_REFRESH_TOKEN",
                                        "--repo", "zghazaleh/noor-social"])
        self.assertEqual(seen["input"], NEW_RT)
        self.assertEqual(seen["env"]["GH_TOKEN"], FAKE["X_GH_SECRETS_PAT"])
        self.assertNotIn("X_CLIENT_SECRET", seen["env"])
        self.assertNotIn("LEAKME", json.dumps(seen["env"]))

    def test_no_gh_token_fallback(self):
        env = base_env(X_GH_SECRETS_PAT="", GH_TOKEN="SOMETOKEN")
        self.assertEqual(xc.gh_secret_persist(NEW_RT, env, runner=mock.Mock(), which=lambda n: "/x"),
                         (False, "missing_X_GH_SECRETS_PAT"))

    def test_gh_failures(self):
        def boom(*a, **k):
            raise subprocess.TimeoutExpired("gh", 60)
        self.assertEqual(xc.gh_secret_persist(NEW_RT, base_env(), runner=boom, which=lambda n: "/x"),
                         (False, "gh_timeout"))
        self.assertEqual(xc.gh_secret_persist(NEW_RT, base_env(),
                                              runner=lambda *a, **k: mock.Mock(returncode=1),
                                              which=lambda n: "/x"), (False, "gh_exit_1"))
        self.assertEqual(xc.gh_secret_persist(NEW_RT, base_env(), which=lambda n: None),
                         (False, "missing_gh_binary"))


class CopyParityTests(unittest.TestCase):
    """Drift guard: copied helpers keep post_today.py's contract. Importing
    post_today only defines constants and functions; network is blocked."""

    @classmethod
    def setUpClass(cls):
        import post_today
        cls.pt = post_today

    def test_basic_auth_same(self):
        for cid, sec in (("a", "b"), ("id:with/odd", "s&e=c+r t"), (FAKE["X_CLIENT_ID"], FAKE["X_CLIENT_SECRET"])):
            self.assertEqual(xc.x_basic_auth(cid, sec), self.pt.x_basic_auth(cid, sec))

    def test_resolve_media_id_same(self):
        cases = [{}, {"data": {"id": "1"}}, {"media_id": 5}, {"media_id_string": "7", "data": {"id": "7"}},
                 {"data": {"id": "1"}, "media_id": "2"}, {"data": {"id": "x1"}}, {"media_ids": ["9"]},
                 {"media_ids": [1, 2]}, {"data": {"id": True}}, {"id": 1.5}, {"data": {"media_key": "3_1"}}]
        for c in cases:
            self.assertEqual(xc.resolve_media_id(c), self.pt.resolve_media_id(c), c)

    def test_gh_argv_and_stdin_same(self):
        a, b = {}, {}
        env = base_env()
        with mock.patch("shutil.which", return_value="/usr/bin/gh"):
            self.pt.gh_secret_persist(NEW_RT, env, runner=lambda argv, **kw: a.update(argv=argv, input=kw["input"]) or mock.Mock(returncode=0))
            xc.gh_secret_persist(NEW_RT, env, runner=lambda argv, **kw: b.update(argv=argv, input=kw["input"]) or mock.Mock(returncode=0))
        self.assertEqual(a, b)

    def test_endpoints_same(self):
        self.assertEqual(xc.X_TOKEN_URL, self.pt.X_TOKEN_URL)
        self.assertEqual(xc.X_MEDIA_URL, self.pt.X_MEDIA_URL)


NOW_OK = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)  # 12:00 Dubai


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


SELF = {"id": 1000, "created_at": iso(NOW_OK - timedelta(minutes=1)), "status": "in_progress"}


def g(**over):
    kw = dict(phase="pre", x_enabled_snapshot="false", run_attempt="1", self_run=SELF,
              consumer_runs=[SELF], lists_complete=True, now=NOW_OK)
    kw.update(over)
    return xc.evaluate_guard(**kw)


def other(rid, status, created, updated=None):
    return {"id": rid, "status": status, "created_at": iso(created), "updated_at": iso(updated or created)}


class GuardTests(unittest.TestCase):
    def test_alone_passes(self):
        old = other(1, "completed", NOW_OK - timedelta(days=1), NOW_OK - timedelta(hours=20))
        self.assertEqual(g(consumer_runs=[SELF, old]), (True, "ok", []))

    def test_x_enabled_refused(self):
        for v in ("true", "TRUE", " true "):
            self.assertEqual(g(x_enabled_snapshot=v)[:2], (False, "x_enabled_must_be_off"))

    def test_rerun_refused(self):
        for a in ("2", "", None, "01"):
            self.assertEqual(g(run_attempt=a)[:2], (False, "rerun_refused"))

    def test_active_consumers_block(self):
        for st in ("queued", "pending", "waiting", "requested", "in_progress", "action_required"):
            r = other(7, st, NOW_OK - timedelta(hours=1))
            self.assertEqual(g(consumer_runs=[SELF, r]), (False, "other_token_consumer_active", [7]), st)

    def test_overlap_while_we_were_queued_blocks(self):
        r = other(8, "completed", NOW_OK - timedelta(minutes=30), NOW_OK - timedelta(seconds=30))
        self.assertEqual(g(consumer_runs=[SELF, r])[:2], (False, "other_token_consumer_active"))

    def test_rerun_of_old_daily_run_blocks(self):
        # a re-run keeps the old created_at but is active again
        r = other(9, "in_progress", NOW_OK - timedelta(days=3), NOW_OK)
        self.assertEqual(g(consumer_runs=[SELF, r]), (False, "other_token_consumer_active", [9]))

    def test_daily_window_refused_pre_only(self):
        win = datetime(2026, 12, 27, 15, 30, tzinfo=timezone.utc)
        s = dict(SELF, created_at=iso(win - timedelta(minutes=1)))
        self.assertEqual(g(now=win, self_run=s, consumer_runs=[s])[:2], (False, "inside_daily_post_window"))
        self.assertTrue(g(now=win, self_run=s, consumer_runs=[s], phase="post")[0])

    def test_incomplete_or_bad_data_fails_closed(self):
        self.assertEqual(g(lists_complete=False)[:2], (False, "run_list_incomplete"))
        self.assertEqual(g(self_run={"id": "x"})[:2], (False, "self_run_unknown"))
        bad = {"id": 9, "status": "queued", "created_at": "nope", "updated_at": None}
        self.assertEqual(g(consumer_runs=[SELF, bad])[:2], (False, "run_record_unparseable"))


class GuardRaceTests(unittest.TestCase):
    """What the guard CANNOT do. Repository secrets are read when a run is
    queued; a run queued between guard-pre and the rotated-token save holds
    the OLD token. guard-pre is a point-in-time read and cannot see it."""

    def test_guard_pre_cannot_see_a_run_queued_after_it(self):
        ok_pre = g(consumer_runs=[SELF])
        self.assertEqual(ok_pre, (True, "ok", []))
        late = other(2001, "pending", NOW_OK + timedelta(seconds=20))
        # guard-pre's decision stands; the late run (stale snapshot) slips past it
        self.assertEqual(ok_pre, (True, "ok", []))
        post = g(phase="post", consumer_runs=[SELF, late], now=NOW_OK + timedelta(minutes=2))
        self.assertEqual(post, (False, "consumer_queued_during_check", [2001]))
        # detection happens after rotation: run 2001 still holds the old token

    def test_run_queued_after_guard_post_is_invisible(self):
        self.assertEqual(g(phase="post", consumer_runs=[SELF], now=NOW_OK + timedelta(minutes=2)),
                         (True, "ok", []))

    def test_check_step_never_rereads_github(self):
        rc, out, http, _, _ = run(base_env(), [tok_ok(), ME_OK])
        self.assertEqual(rc, 0)
        self.assertFalse(any("api.github.com" in c[1] for c in http.calls))

    def test_post_guard_flags_runs_that_already_finished_during_check(self):
        done = other(2002, "completed", NOW_OK + timedelta(seconds=10), NOW_OK + timedelta(seconds=50))
        self.assertEqual(g(phase="post", consumer_runs=[SELF, done], now=NOW_OK + timedelta(minutes=2))[:2],
                         (False, "consumer_queued_during_check"))


class GuardFetchTests(unittest.TestCase):
    def env(self, **o):
        e = {"GITHUB_REPOSITORY": "zghazaleh/noor-social", "GITHUB_RUN_ID": "1000",
             "GUARD_GITHUB_TOKEN": "FAKEGHTOKEN_z1", "GITHUB_RUN_ATTEMPT": "1", "X_ENABLED_SNAPSHOT": "false",
             "GITHUB_REF": "refs/heads/main"}
        e.update(o)
        return e

    def fake(self, daily, total=None):
        calls = []

        def http(method, url, headers, body=None, timeout=None):
            if not xc._allowed(url.split("?", 1)[0]):
                raise xc.NotAllowed()
            calls.append((method, url, headers))
            if url.endswith("/actions/runs/1000"):
                return 200, json.dumps(SELF).encode()
            runs = daily if "daily-post.yml" in url else [SELF]
            return 200, json.dumps({"total_count": total or len(runs), "workflow_runs": runs}).encode()
        return http, calls

    def test_urls_methods_and_token_only(self):
        http, calls = self.fake([])
        _, _, complete = xc.fetch_guard_inputs(self.env(), http=http)
        self.assertTrue(complete)
        self.assertEqual([c[0] for c in calls], ["GET"] * 3)
        self.assertEqual([c[1] for c in calls], [
            "https://api.github.com/repos/zghazaleh/noor-social/actions/runs/1000",
            "https://api.github.com/repos/zghazaleh/noor-social/actions/workflows/daily-post.yml/runs?per_page=100&page=1",
            "https://api.github.com/repos/zghazaleh/noor-social/actions/workflows/x-auth-check.yml/runs?per_page=100&page=1"])
        self.assertTrue(all(c[2]["Authorization"] == "Bearer FAKEGHTOKEN_z1" for c in calls))

    def test_short_page_below_total_is_incomplete(self):
        http, _ = self.fake([other(5, "completed", NOW_OK - timedelta(days=2))], total=500)
        self.assertFalse(xc.fetch_guard_inputs(self.env(), http=http)[2])

    def test_run_guard_pre_outputs_ok_only_on_pass(self):
        with tempfile.TemporaryDirectory() as d:
            gho = Path(d) / "o"
            for daily, want_rc, want in (([], 0, "ok=true\n"), ([other(3, "queued", NOW_OK)], 1, "")):
                gho.write_text("")
                http, _ = self.fake(daily)
                out = io.StringIO()
                rc = xc.run_guard("pre", self.env(GITHUB_OUTPUT=str(gho)), http=http, now=NOW_OK, out=out)
                self.assertEqual((rc, gho.read_text()), (want_rc, want))
                self.assertNotIn("FAKEGHTOKEN_z1", out.getvalue())

    def test_guard_pre_requires_main_ref_before_any_request(self):
        for ref in ("refs/heads/feature", "refs/tags/v1", "", "refs/heads/main2"):
            calls = []
            out = io.StringIO()
            rc = xc.run_guard("pre", self.env(GITHUB_REF=ref), http=lambda *a, **k: calls.append(a) or (200, b"{}"),
                              now=NOW_OK, out=out)
            self.assertEqual((rc, calls), (1, []), ref)
            self.assertEqual(last_rec(out.getvalue())["reason"], "ref_not_main")

    def test_guard_errors_fail_closed(self):
        out = io.StringIO()
        self.assertEqual(xc.run_guard("pre", self.env(GUARD_GITHUB_TOKEN=""), now=NOW_OK, out=out), 1)
        self.assertIn("guard_env_missing", out.getvalue())

        def down(*a, **k):
            raise TimeoutError()
        out = io.StringIO()
        self.assertEqual(xc.run_guard("pre", self.env(), http=down, now=NOW_OK, out=out), 1)
        self.assertIn("guard_request_failed:TimeoutError", out.getvalue())

        def e403(*a, **k):
            return 403, b'{"message":"' + BODY_MARK.encode() + b'"}'
        out = io.StringIO()
        self.assertEqual(xc.run_guard("pre", self.env(), http=e403, now=NOW_OK, out=out), 1)
        self.assertIn("guard_self_http_403", out.getvalue())
        self.assertNotIn(BODY_MARK, out.getvalue())


MISSING = object()


def _paged(pages_by_wf, totals=None):
    """Fake GitHub API serving explicit pages. pages_by_wf[wf] = [page1, page2, ...]
    totals[wf] = total_count value per page (list) or a single value; key absent
    from the page dict when the value is the sentinel MISSING."""
    calls = []

    def http(method, url, headers, body=None, timeout=None):
        base, _, q = url.partition("?")
        if not xc._allowed(base):
            raise xc.NotAllowed()
        calls.append(url)
        if base.endswith("/actions/runs/1000"):
            return 200, json.dumps(SELF).encode()
        wf = "daily-post.yml" if "daily-post.yml" in base else "x-auth-check.yml"
        page = int(dict(p.split("=") for p in q.split("&"))["page"])
        pages = pages_by_wf.get(wf, [[SELF]] if wf == "x-auth-check.yml" else [[]])
        runs = pages[page - 1] if page <= len(pages) else []
        tot = (totals or {}).get(wf, sum(len(p) for p in pages))
        tot = tot[page - 1] if isinstance(tot, list) else tot
        doc = {"workflow_runs": runs}
        if tot is not MISSING:
            doc["total_count"] = tot
        return 200, json.dumps(doc).encode()
    return http, calls


def _done(start, n):
    return [other(start + i, "completed", NOW_OK - timedelta(days=5, minutes=i),
                  NOW_OK - timedelta(days=5, minutes=i)) for i in range(n)]


class GuardPaginationTests(unittest.TestCase):
    def env(self, **o):
        e = {"GITHUB_REPOSITORY": "zghazaleh/noor-social", "GITHUB_RUN_ID": "1000",
             "GUARD_GITHUB_TOKEN": "FAKEGHTOKEN_z1", "GITHUB_RUN_ATTEMPT": "1", "X_ENABLED_SNAPSHOT": "false",
             "GITHUB_REF": "refs/heads/main"}
        e.update(o)
        return e

    def test_older_active_run_beyond_page_one_blocks(self):
        # page 1: 100 completed runs (oldest shown is completed); page 2: an old QUEUED run
        stuck = other(77777, "queued", NOW_OK - timedelta(days=9))
        http, calls = _paged({"daily-post.yml": [_done(1, 100), [stuck]]})
        self_run, runs, complete = xc.fetch_guard_inputs(self.env(), http=http)
        self.assertTrue(complete)
        self.assertIn(77777, [r["id"] for r in runs])
        self.assertTrue(any("daily-post.yml/runs?per_page=100&page=2" in c for c in calls))
        out = io.StringIO()
        rc = xc.run_guard("pre", self.env(), http=http, now=NOW_OK, out=out)
        self.assertEqual(rc, 1)
        rec = last_rec(out.getvalue())
        self.assertEqual((rec["reason"], rec["blocking_runs"]), ("other_token_consumer_active", [77777]))

    def test_exact_multi_page_list_complete_and_passes(self):
        http, _ = _paged({"daily-post.yml": [_done(1, 100), _done(200, 100), _done(400, 3)]})
        self.assertTrue(xc.fetch_guard_inputs(self.env(), http=http)[2])
        self.assertEqual(xc.run_guard("pre", self.env(), http=http, now=NOW_OK, out=io.StringIO()), 0)

    def test_missing_or_invalid_total_count_fails_closed(self):
        for bad in (MISSING, None, "1", -1, True, 1.0, {"n": 1}):
            http, _ = _paged({"daily-post.yml": [_done(1, 1)]}, totals={"daily-post.yml": bad})
            self.assertFalse(xc.fetch_guard_inputs(self.env(), http=http)[2], repr(bad))
            out = io.StringIO()
            self.assertEqual(xc.run_guard("pre", self.env(), http=http, now=NOW_OK, out=out), 1)
            self.assertEqual(last_rec(out.getvalue())["reason"], "run_list_incomplete")

    def test_inconsistent_lists_fail_closed(self):
        cases = {
            "total_changes_between_pages": ({"daily-post.yml": [_done(1, 100), _done(200, 1)]},
                                            {"daily-post.yml": [101, 102]}),
            "more_runs_than_total": ({"daily-post.yml": [_done(1, 3)]}, {"daily-post.yml": 2}),
            "empty_page_before_total": ({"daily-post.yml": [_done(1, 100), []]}, {"daily-post.yml": 150}),
            "duplicate_ids": ({"daily-post.yml": [_done(1, 100), _done(1, 1)]}, {"daily-post.yml": 101}),
            "bad_run_id": ({"daily-post.yml": [[{"id": "x", "status": "completed"}]]}, {"daily-post.yml": 1}),
        }
        for name, (pages, totals) in cases.items():
            http, _ = _paged(pages, totals)
            self.assertFalse(xc.fetch_guard_inputs(self.env(), http=http)[2], name)

    def test_page_cap_fails_closed(self):
        pages = [_done(i * 1000, 100) for i in range(xc.MAX_RUN_PAGES + 1)]
        http, calls = _paged({"daily-post.yml": pages}, {"daily-post.yml": 100 * len(pages)})
        self.assertFalse(xc.fetch_guard_inputs(self.env(), http=http)[2])
        self.assertEqual(sum("daily-post.yml" in c for c in calls), xc.MAX_RUN_PAGES)


import http.client
import urllib.response


class FakeTransport(urllib.request.BaseHandler):
    """Offline HTTPS transport for a real urllib opener. Records every request
    (URL, method, headers) and answers from a script; never opens a socket."""
    handler_order = 100  # before the stock HTTPSHandler

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def https_open(self, req):
        self.requests.append((req.full_url, req.get_method(), {k.lower(): v for k, v in req.header_items()}))
        code, location, body = self.script.pop(0) if self.script else (599, None, b"")
        hdrs = http.client.HTTPMessage()
        hdrs["Content-Type"] = "application/json"
        if location:
            hdrs["Location"] = location
        resp = urllib.response.addinfourl(io.BytesIO(body), hdrs, req.full_url, code)
        resp.msg = "fake"
        return resp


def redirect_to(location, code=302):
    return (code, location, b'{"x":"' + BODY_MARK.encode() + b'"}')


class RedirectTests(unittest.TestCase, NoLeakMixin):
    def via(self, transport):
        opener = xc.build_opener(transport)
        return lambda *a, **k: xc.http_request(*a, opener=opener, **k)

    def test_opener_has_no_following_redirect_handler(self):
        op = xc.build_opener()
        redirs = [h for h in op.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
        self.assertEqual([type(h) for h in redirs], [xc._NoRedirect])
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.invalid:1", "https_proxy": "http://proxy.invalid:1"}):
            op2 = xc.build_opener()
        for o in (op, op2):
            self.assertFalse([h for h in o.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies])

    def test_control_stock_urllib_would_follow_and_resend_credentials(self):
        # Shows the hazard being fixed: urllib's default opener follows the 3xx.
        tr = FakeTransport([redirect_to("https://api.x.com/2/tweets"), (200, None, b"{}")])
        urllib.request.build_opener(tr).open(urllib.request.Request(
            xc.X_ME_URL, headers={"Authorization": "Bearer " + ACCESS}), timeout=5)
        self.assertEqual([r[0] for r in tr.requests], [xc.X_ME_URL, "https://api.x.com/2/tweets"])
        self.assertEqual(tr.requests[1][2].get("authorization"), "Bearer " + ACCESS)

    def test_every_3xx_refused_with_single_request(self):
        for code in (301, 302, 303, 307, 308):
            for method, url, hdr in (("POST", xc.X_TOKEN_URL, "Basic Zm9vOmJhcg=="),
                                     ("GET", xc.X_ME_URL, "Bearer " + ACCESS),
                                     ("POST", xc.X_MEDIA_URL, "Bearer " + ACCESS),
                                     ("GET", "https://api.github.com/repos/zghazaleh/noor-social/actions/runs/1000",
                                      "Bearer FAKEGHTOKEN_z1")):
                tr = FakeTransport([redirect_to("https://api.x.com/2/tweets", code), (200, None, b"{}")])
                with self.assertRaises(xc.RedirectRefused):
                    self.via(tr)(method, url, {"Authorization": hdr}, b"x" if method == "POST" else None)
                self.assertEqual(len(tr.requests), 1, (code, url))
                self.assertEqual(tr.requests[0][0], url)
                self.assertFalse(any("/2/tweets" in r[0] for r in tr.requests))

    def test_refresh_redirect_to_post_endpoint_not_followed(self):
        tr = FakeTransport([redirect_to("https://api.x.com/2/tweets", 307)])
        persisted = []
        o = io.StringIO()
        rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=self.via(tr), which=GH_PRESENT,
                          persist=lambda v: (persisted.append(v), (True, "ok"))[1], out=o)
        self.assertEqual(rc, 1)
        self.assertEqual(last_rec(o.getvalue())["reason"], "refresh_ambiguous:RedirectRefused")
        self.assertEqual([r[0] for r in tr.requests], [xc.X_TOKEN_URL])
        self.assertEqual(persisted, [])
        self.assertNoLeak(o.getvalue())

    def test_identity_redirect_stops_before_media(self):
        tok = json.dumps(tok_ok()[1]).encode()
        tr = FakeTransport([(200, None, tok), redirect_to("https://evil.example/collect")])
        persisted = []
        o = io.StringIO()
        rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=self.via(tr), which=GH_PRESENT,
                          persist=lambda v: (persisted.append(v), (True, "ok"))[1], out=o)
        rec = last_rec(o.getvalue())
        self.assertEqual((rc, rec["reason"], rec["media"]), (1, "identity_request_failed:RedirectRefused", "not_run"))
        self.assertEqual([r[0] for r in tr.requests], [xc.X_TOKEN_URL, xc.X_ME_URL])
        self.assertEqual(persisted, [NEW_RT])
        self.assertNoLeak(o.getvalue())

    def test_media_redirect_to_post_endpoint_not_followed(self):
        tok = json.dumps(tok_ok()[1]).encode()
        me = json.dumps(ME_OK[1]).encode()
        tr = FakeTransport([(200, None, tok), (200, None, me), redirect_to("https://api.x.com/2/tweets", 308)])
        o = io.StringIO()
        rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=self.via(tr), which=GH_PRESENT, persist=lambda v: (True, "ok"), out=o)
        self.assertEqual((rc, last_rec(o.getvalue())["reason"]), (1, "media_request_failed:RedirectRefused"))
        self.assertEqual([r[0] for r in tr.requests], [xc.X_TOKEN_URL, xc.X_ME_URL, xc.X_MEDIA_URL])

    def test_full_success_through_real_opener(self):
        tr = FakeTransport([(200, None, json.dumps(tok_ok()[1]).encode()),
                            (200, None, json.dumps(ME_OK[1]).encode()),
                            (200, None, json.dumps(MEDIA_OK[1]).encode())])
        o = io.StringIO()
        rc = xc.run_check(base_env(CHECK_MEDIA="true"), http=self.via(tr), which=GH_PRESENT, persist=lambda v: (True, "ok"), out=o)
        self.assertEqual(rc, 0, o.getvalue())
        self.assertEqual(len(tr.requests), 3)
        self.assertNoLeak(o.getvalue())

    def test_guard_redirect_fails_closed(self):
        tr = FakeTransport([redirect_to("https://api.github.com/repos/zghazaleh/noor-social/actions/secrets", 302)])
        env = {"GITHUB_REPOSITORY": "zghazaleh/noor-social", "GITHUB_RUN_ID": "1000",
               "GUARD_GITHUB_TOKEN": "FAKEGHTOKEN_z1", "GITHUB_RUN_ATTEMPT": "1",
               "GITHUB_REF": "refs/heads/main"}
        o = io.StringIO()
        self.assertEqual(xc.run_guard("pre", env, http=self.via(tr), now=NOW_OK, out=o), 1)
        self.assertIn("guard_request_failed:RedirectRefused", o.getvalue())
        self.assertEqual(len(tr.requests), 1)
        self.assertNotIn("FAKEGHTOKEN_z1", o.getvalue())

    def test_docstring_no_longer_claims_ci(self):
        src = SCRIPT.read_text()
        self.assertNotIn("drift fails CI", src)
        self.assertIn("ci.yml runs that offline suite in a", src)
        self.assertIn("separate job; it does not run this live check", src)



def _steps(text):
    body = text.split("    steps:\n", 1)[1]
    return [c for c in re.split(r"\n      - ", "\n" + body) if c.strip()]


class WorkflowShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WF.read_text()
        cls.code = "\n".join(l for l in cls.text.splitlines() if not l.lstrip().startswith("#")) + "\n"

    def test_triggers_workflow_dispatch_only(self):
        on = self.code.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(re.findall(r"^  ([a-z_]+):", on, re.M), ["workflow_dispatch"])
        for bad in ("schedule", "push", "pull_request", "workflow_run", "repository_dispatch", "cron"):
            self.assertNotRegex(self.code, rf"(?m)^\s*{bad}\s*:")

    def test_inputs_default_false(self):
        for name in ("check_identity", "check_media"):
            blk = re.search(rf"      {name}:\n((?:        .*\n)+)", self.code).group(1)
            self.assertIn("type: boolean", blk)
            self.assertIn("default: false", blk)

    def test_permissions_read_only(self):
        perms = re.search(r"\npermissions:\n((?:  .*\n)+)", self.code).group(1)
        self.assertEqual(sorted(re.findall(r"^  ([a-z-]+): (\S+)", perms, re.M)),
                         [("actions", "read"), ("contents", "read")])
        self.assertNotIn("write", perms)

    def test_concurrency_matches_daily_exactly(self):
        def conc(t):
            return re.search(r"\nconcurrency:\n  group: (\S+)\n  cancel-in-progress: (\S+)\n", t).groups()
        self.assertEqual(conc(self.code), ("daily-post", "false"))
        self.assertEqual(conc(self.code), conc(DAILY.read_text()))
        self.assertNotIn("queue:", self.code)

    def test_no_instagram_or_posting(self):
        for bad in ("IG_", "FB_", "post_today", "git push", "git commit", "contents: write",
                    "post-log", "x-publish-ledger", "secrets.GITHUB_TOKEN"):
            self.assertNotIn(bad, self.code, bad)

    def test_secrets_only_in_check_step_and_token_only_in_guards(self):
        for st in _steps(self.code):
            has_secret, has_token = "secrets." in st, "github.token" in st
            if "x_auth_check.py check" in st:
                self.assertTrue(has_secret and not has_token)
                self.assertIn("steps.guard.outputs.ok == 'true'", st)
                self.assertIn("X_AUTH_GUARD_PASSED", st)
                self.assertEqual(sorted(re.findall(r"secrets\.(\w+)", st)),
                                 ["GH_SECRETS_PAT", "X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN"])
            elif "guard-pre" in st or "guard-post" in st:
                self.assertTrue(has_token and not has_secret)
            else:
                self.assertFalse(has_secret or has_token, st[:60])
        self.assertIn("persist-credentials: false", self.code)

    def test_job_skipped_when_both_inputs_false(self):
        self.assertIn("if: ${{ github.ref == 'refs/heads/main' && "
                      "(inputs.check_identity || inputs.check_media) }}", self.code)

    def test_human_preflight_and_pending_replacement_documented(self):
        self.assertIn("BEFORE DISPATCH a person must", self.text)
        self.assertIn("cancels an existing PENDING run", self.text)
        doc = (ROOT / "docs" / "x-auth-check-review.md").read_text()
        self.assertIn("Refresh returned a non-success status and included a refresh_token field.", doc)
        for needle in ("will be canceled and the new queued job or workflow will take its place",
                       "Before dispatch", "Last commit on the", "same `GITHUB_SHA`"):
            self.assertIn(needle, doc)

    def test_step_order(self):
        self.assertEqual(re.findall(r"x_auth_check\.py (\S+)", self.code),
                         ["gate", "guard-pre", "check", "guard-post"])
        self.assertIn("rm -f /tmp/x_refresh_token.new", self.code)

    def test_ci_does_not_run_live_check(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        self.assertIn("  test:\n", ci)
        self.assertIn("  offline-x-auth-check:\n", ci)
        existing, offline = ci.split("  offline-x-auth-check:\n", 1)
        self.assertNotIn("test_x_auth_check.py", existing)
        self.assertNotIn("scripts/x_auth_check.py", ci)
        self.assertNotIn("x-auth-check.yml", ci)
        self.assertIn("persist-credentials: false", offline)
        self.assertIn("python3 -m unittest test_x_auth_check.py -v", offline)
        self.assertNotIn("setup-python", offline)
        self.assertIn("python3 --version", offline)
        self.assertIn("v >= (3, 12)", offline)
        self.assertIn("python3 unavailable", offline)
        self.assertNotIn("secrets.", offline)
        self.assertNotIn("github.token", offline)
        self.assertNotIn("X_CLIENT_ID", offline)
        self.assertNotIn("X_REFRESH_TOKEN", offline)
        self.assertNotIn("no secrets", offline.lower())
        self.assertIn("GITHUB_TOKEN", ci)
        self.assertIn("not OS-level network isolation", ci)

    def test_non_atomic_warning_documented(self):
        self.assertIn("NOT atomic", self.text)
        self.assertIn("NOT ATOMIC", SCRIPT.read_text())
        doc = (ROOT / "docs" / "x-auth-check-review.md").read_text()
        for needle in ("read when a workflow run is queued", "not atomic", "X_ENABLED", "re-run"):
            self.assertIn(needle, doc)


class DailyPostUntouchedTests(unittest.TestCase):
    def test_daily_post_shape_preserved(self):
        t = DAILY.read_text()
        self.assertIn('cron: "30 15 * * *"', t)
        self.assertIn("run: python post_today.py", t)
        self.assertIn("IG_ACCESS_TOKEN: ${{ secrets.IG_ACCESS_TOKEN }}", t)
        self.assertNotIn("x_auth_check", t)


if __name__ == "__main__":
    unittest.main()
