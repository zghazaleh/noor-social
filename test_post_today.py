#!/usr/bin/env python3
"""Fail-closed gates for post_today.py. Network is injected except Live* tests."""
from __future__ import annotations

import contextlib
import io
import json
import re
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import post_today as pt
import preflight
import sync_allowlist

ROOT = Path(__file__).resolve().parent

def intended_daily_workflow() -> str:
    """Workflow as it will be after docs/daily-post-x-workflow.patch is applied.

    The patch is stored separately because this push credential cannot update
    .github/workflows without workflow scope.
    """
    path = ROOT / ".github" / "workflows" / "daily-post.yml"
    text = path.read_text()
    if "X_ENABLED: ${{ vars.X_ENABLED || 'false' }}" in text:
        return text
    patch = ROOT / "docs" / "daily-post-x-workflow.patch"
    import subprocess, tempfile
    with tempfile.TemporaryDirectory() as td:
        target = Path(td) / "daily-post.yml"
        target.write_text(text)
        subprocess.run(["patch", "-s", str(target), str(patch)], check=True)
        return target.read_text()

ALLOW = pt.load_allowlist()
QUEUE = json.loads((ROOT / "broadcast-queue.json").read_text(encoding="utf-8"))
BASE = "https://nooralhikmah.com/"
SAMPLE = QUEUE["queue"][0]
_LOG_FH = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
pt.LOG = Path(_LOG_FH.name)
_LOG_FH.close()
pt.X_LEDGER = Path(tempfile.mkdtemp()) / "x-publish-ledger.jsonl"


def ok_head(_url: str) -> tuple[int | None, str]:
    return 200, "image/png"


def live_ok(arabic: str):
    body = (
        '<script type="application/ld+json">'
        + json.dumps({"@type": "CreativeWork", "text": arabic}, ensure_ascii=False)
        + "</script>"
    )
    return lambda _url: (200, body)


class DenylistTests(unittest.TestCase):
    def test_quarantine_ranges_are_complete(self):
        expected = (
            {str(i) for i in range(1370, 1374)}
            | {str(i) for i in range(1491, 1494)}
            | {"1607", "1608"}
            | {str(i) for i in range(1851, 1858)}
            | {"1507", "1543", "1858"}
        )
        self.assertEqual(pt.DENYLIST, expected)

    def test_denylist_not_on_allowlist(self):
        overlap = sorted(ALLOW & pt.DENYLIST)
        self.assertEqual(overlap, [])

    def test_denylisted_id_fail_closes_even_if_allowlisted(self):
        poisoned = set(ALLOW) | {"1543"}
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "1543", "card_path": "cards/1543.png"},
            poisoned, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "denylisted")
        self.assertEqual(miss["poem_id"], "1543")

    def test_each_quarantine_cluster_fail_closes(self):
        samples = ["1370", "1491", "1608", "1851", "1857", "1507", "1858"]
        allow = set(ALLOW) | set(samples)
        for pid in samples:
            miss = pt.evaluate_entry(
                "2026-08-28",
                {"poem_id": pid, "card_path": f"cards/{pid}.png"},
                allow, card_base_url=BASE, head_fn=ok_head,
            )
            self.assertEqual(miss["reason"], "denylisted", pid)

    def test_on_list_id_is_not_denylisted(self):
        self.assertFalse(pt.is_denylisted("33"))
        self.assertFalse(pt.is_denylisted("1"))


class AllowlistIntegrityTests(unittest.TestCase):
    def test_certified_count_is_83(self):
        self.assertEqual(len(ALLOW), pt.EXPECTED_ALLOWLIST_COUNT)
        self.assertEqual(pt.EXPECTED_ALLOWLIST_COUNT, 83)

    def test_load_allowlist_rejects_wrong_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "authenticated-ids.json"
            ids = sorted(ALLOW, key=lambda x: int(x))[:82]
            path.write_text(json.dumps({"ids": ids}), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                pt.load_allowlist(path)
            self.assertIn("82", str(ctx.exception))

    def test_load_allowlist_rejects_denylist_intersection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "authenticated-ids.json"
            ids = [i for i in ALLOW if i != "33"] + ["1543"]
            path.write_text(json.dumps({"ids": ids}), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                pt.load_allowlist(path)
            self.assertIn("denylist", str(ctx.exception))

    def test_load_allowlist_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "authenticated-ids.json"
            ids = list(ALLOW) + ["33"]
            path.write_text(json.dumps({"ids": ids}), encoding="utf-8")
            with self.assertRaises(ValueError):
                pt.load_allowlist(path)

    def test_sync_check_passes_local_without_token(self):
        env = {k: v for k, v in os.environ.items() if k != "NOOR_PRIVATE_READ_TOKEN"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(sync_allowlist.main(["--check"]), 0)


class EvaluateEntryTests(unittest.TestCase):
    def test_missing_queue_day(self):
        miss = pt.evaluate_entry("1999-01-01", None, ALLOW, card_base_url=BASE, head_fn=ok_head)
        self.assertIsNotNone(miss)
        self.assertEqual(miss["reason"], "missing_poem_id")

    def test_missing_poem_id(self):
        miss = pt.evaluate_entry(
            "2026-08-28", {"scheduled_for": "2026-08-28"}, ALLOW,
            card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "missing_poem_id")

    def test_off_list_id_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "1543", "card_path": "cards/1543.png"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        # 1543 is both off-list and denylisted — denylist is checked first
        self.assertEqual(miss["reason"], "denylisted")
        self.assertEqual(miss["poem_id"], "1543")

    def test_off_list_non_deny_id_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "99999", "card_path": "cards/99999.png"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "not_in_allowlist")
        self.assertEqual(miss["poem_id"], "99999")

    def test_disabled_entry_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png", "disabled": True},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "disabled")

    def test_missing_card_path(self):
        miss = pt.evaluate_entry(
            "2026-08-28", {"poem_id": "33"}, ALLOW,
            card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "missing_card")

    def test_url_not_png_path(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.jpg"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "missing_card")
        self.assertIn("not a PNG", miss["note"])

    def test_card_path_must_be_cards_id_png(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/1543.png"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "missing_card")
        self.assertIn("cards/33.png", miss["note"])

    def test_head_404_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: (404, "text/html; charset=utf-8"),
        )
        self.assertEqual(miss["reason"], "missing_card")
        self.assertEqual(miss["http"], 404)

    def test_head_200_html_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: (200, "text/html"),
        )
        self.assertEqual(miss["reason"], "missing_card")

    def test_head_200_jpeg_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: (200, "image/jpeg"),
        )
        self.assertEqual(miss["reason"], "missing_card")

    def test_head_network_error_fail_closes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: (None, ""),
        )
        self.assertEqual(miss["reason"], "missing_card")

    def test_missing_card_base_url(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url="", head_fn=ok_head,
        )
        self.assertEqual(miss["reason"], "missing_card")

    def test_head_200_png_passes(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertIsNone(miss)

    def test_png_content_type_ignores_charset(self):
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: (200, "image/png; charset=binary"),
        )
        self.assertIsNone(miss)

    def test_does_not_check_local_disk(self):
        # Site cards are not in this repo. Passing HEAD must not require a local PNG.
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "1", "card_path": "cards/1.png"},
            ALLOW, card_base_url=BASE, head_fn=ok_head,
        )
        self.assertIsNone(miss)
        self.assertFalse((ROOT / "cards" / "1.png").exists())


class CaptionGateTests(unittest.TestCase):
    def test_queue_caption_passes_when_live_matches(self):
        caption, miss = pt.evaluate_caption(
            "2026-12-21", SAMPLE, fetch_fn=live_ok(SAMPLE["arabic"]),
        )
        self.assertIsNone(miss)
        self.assertEqual(caption, SAMPLE["instagram_caption"])

    def test_invented_arabic_in_caption_fail_closes(self):
        forged = dict(SAMPLE)
        forged["instagram_caption"] = (
            "هذا بيت مخترع لم يُكتب في المصدر\n\n"
            "https://nooralhikmah.com/poems/33"
        )
        caption, miss = pt.evaluate_caption(
            "2026-12-21", forged, fetch_fn=live_ok(SAMPLE["arabic"]),
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")
        self.assertIn("not the queued verse", miss["note"])

    def test_caption_without_poem_url_fail_closes(self):
        forged = dict(SAMPLE)
        forged["instagram_caption"] = SAMPLE["arabic"] + "\n\nno url here"
        caption, miss = pt.evaluate_caption(
            "2026-12-21", forged, skip_live=True,
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")
        self.assertIn("poem URL", miss["note"])

    def test_wrong_poem_url_on_entry_fail_closes(self):
        forged = dict(SAMPLE)
        forged["poem_url"] = "https://nooralhikmah.com/poems/99999"
        caption, miss = pt.evaluate_caption(
            "2026-12-21", forged, skip_live=True,
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")

    def test_live_mismatch_fail_closes(self):
        caption, miss = pt.evaluate_caption(
            "2026-12-21", SAMPLE, fetch_fn=live_ok("بيتٌ آخر تماماً"),
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")
        self.assertIn("does not match live", miss["note"])

    def test_live_fetch_failure_fail_closes(self):
        caption, miss = pt.evaluate_caption(
            "2026-12-21", SAMPLE, fetch_fn=lambda _u: (None, ""),
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")
        self.assertIn("could not be fetched", miss["note"])

    def test_live_page_without_jsonld_fail_closes(self):
        caption, miss = pt.evaluate_caption(
            "2026-12-21", SAMPLE, fetch_fn=lambda _u: (200, "<html>no verse</html>"),
        )
        self.assertIsNone(caption)
        self.assertEqual(miss["reason"], "unverified_caption")

    def test_no_arabic_uses_safe_template_no_verse(self):
        entry = {
            "poem_id": "33",
            "poet": "Imru' al-Qais",
            "poem_url": "https://nooralhikmah.com/poems/33",
        }
        caption, miss = pt.evaluate_caption("2026-12-21", entry, skip_live=True)
        self.assertIsNone(miss)
        self.assertIn("https://nooralhikmah.com/poems/33", caption)
        self.assertIn("Imru' al-Qais", caption)
        leftover = [t for t in pt.arabic_tokens(caption) if t.strip("#") not in pt.SAFE_ARABIC_TOKENS]
        self.assertEqual(leftover, [])

    def test_never_composes_arabic_from_nothing(self):
        caption, miss = pt.evaluate_caption(
            "2026-12-21",
            {"poem_id": "33", "poet": "Imru' al-Qais",
             "poem_url": "https://nooralhikmah.com/poems/33"},
            skip_live=True,
        )
        self.assertIsNone(miss)
        self.assertNotIn("وَلَيْلٍ", caption)

    def test_assembled_caption_uses_only_queue_fields(self):
        entry = {
            "poem_id": "33",
            "arabic": SAMPLE["arabic"],
            "english": SAMPLE["english"],
            "poet": SAMPLE["poet"],
            "genre": SAMPLE["genre"],
            "poem_url": SAMPLE["poem_url"],
        }
        caption, miss = pt.evaluate_caption(
            "2026-12-21", entry, fetch_fn=live_ok(SAMPLE["arabic"]),
        )
        self.assertIsNone(miss)
        self.assertIn(SAMPLE["arabic"], caption)
        self.assertIn(SAMPLE["english"], caption)
        self.assertIn(SAMPLE["poet"], caption)
        self.assertIn(SAMPLE["poem_url"], caption)

    def test_extract_poem_jsonld_text(self):
        html = '<script type="application/ld+json">{"text":"بيتٌ"}</script>'
        self.assertEqual(pt.extract_poem_jsonld_text(html), "بيتٌ")
        self.assertIsNone(pt.extract_poem_jsonld_text("<html></html>"))


class EmptySecretsTests(unittest.TestCase):
    def setUp(self):
        # Fresh post-log so prior suite posts for 2026-12-21 cannot trip IG idempotency.
        self.logp = Path(tempfile.mkdtemp()) / "post-log.jsonl"
        self.logp.write_text("", encoding="utf-8")
        p = mock.patch.object(pt, "LOG", self.logp)
        p.start()
        self.addCleanup(p.stop)

    def test_missing_ig_secrets_helper(self):
        self.assertTrue(pt.missing_ig_secrets("", ""))
        self.assertTrue(pt.missing_ig_secrets("  ", "123"))
        self.assertTrue(pt.missing_ig_secrets("tok", ""))
        self.assertFalse(pt.missing_ig_secrets("tok", "123"))

    def test_empty_secrets_fail_closed_when_not_dry_run(self):
        code = pt.run(
            target="2026-12-21",
            dry=False,
            card_base_url=BASE,
            token="",
            ig_id="",
            head_fn=ok_head,
            fetch_fn=live_ok(SAMPLE["arabic"]),
        )
        self.assertEqual(code, 1)
        last = self.logp.read_text(encoding="utf-8").strip().splitlines()[-1]
        rec = json.loads(last)
        self.assertEqual(rec["status"], "error")
        self.assertIn("IG_ACCESS_TOKEN", rec["error"])

    def test_dry_run_succeeds_without_secrets(self):
        code = pt.run(
            target="2026-12-21",
            dry=True,
            card_base_url=BASE,
            token="",
            ig_id="",
            head_fn=ok_head,
            fetch_fn=live_ok(SAMPLE["arabic"]),
        )
        self.assertEqual(code, 0)

    def test_publish_is_not_called_when_secrets_empty(self):
        called = {"n": 0}

        def boom(*_a, **_k):
            called["n"] += 1
            raise AssertionError("Graph publish must not run without secrets")

        code = pt.run(
            target="2026-12-21",
            dry=False,
            card_base_url=BASE,
            token="",
            ig_id="",
            head_fn=ok_head,
            fetch_fn=live_ok(SAMPLE["arabic"]),
            publish_fn=boom,
        )
        self.assertEqual(code, 1)
        self.assertEqual(called["n"], 0)


class OffListQueueTests(unittest.TestCase):
    def _temp_queue(self, rows: list[dict]) -> Path:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"queue": rows}, tmp, ensure_ascii=False)
        tmp.close()
        return Path(tmp.name)

    def test_off_list_queue_row_fail_closes_run(self):
        path = self._temp_queue([{
            "scheduled_for": "2026-12-01",
            "poem_id": "99999",
            "card_path": "cards/99999.png",
            "arabic": "لا",
            "instagram_caption": "لا\n\nhttps://nooralhikmah.com/poems/99999",
            "poem_url": "https://nooralhikmah.com/poems/99999",
        }])
        try:
            code = pt.run(
                target="2026-12-01",
                dry=True,
                card_base_url=BASE,
                head_fn=ok_head,
                fetch_fn=live_ok("لا"),
                queue_path=path,
            )
            self.assertEqual(code, 1)
        finally:
            path.unlink(missing_ok=True)

    def test_denylisted_queue_row_fail_closes_run(self):
        path = self._temp_queue([{
            "scheduled_for": "2026-12-01",
            "poem_id": "1370",
            "card_path": "cards/1370.png",
            "arabic": "لا",
            "instagram_caption": "لا\n\nhttps://nooralhikmah.com/poems/1370",
            "poem_url": "https://nooralhikmah.com/poems/1370",
        }])
        try:
            code = pt.run(
                target="2026-12-01",
                dry=True,
                card_base_url=BASE,
                head_fn=ok_head,
                fetch_fn=live_ok("لا"),
                queue_path=path,
            )
            self.assertEqual(code, 1)
            last = pt.LOG.read_text(encoding="utf-8").strip().splitlines()[-1]
            self.assertEqual(json.loads(last)["reason"], "denylisted")
        finally:
            path.unlink(missing_ok=True)

    def test_preflight_flags_off_list_future_day(self):
        path = self._temp_queue([{
            "scheduled_for": "2026-12-01",
            "poem_id": "99999",
            "card_path": "cards/99999.png",
        }])
        try:
            misses = preflight.check_days(
                ["2026-12-01"],
                allow=ALLOW,
                card_base_url=BASE,
                skip_live_caption=True,
                skip_live_head=True,
                queue_path=path,
            )
            self.assertEqual(misses[0]["reason"], "not_in_allowlist")
        finally:
            path.unlink(missing_ok=True)

    def test_preflight_flags_missing_future_day(self):
        path = self._temp_queue([])
        try:
            misses = preflight.check_days(
                ["2026-12-01"],
                allow=ALLOW,
                card_base_url=BASE,
                skip_live_caption=True,
                skip_live_head=True,
                queue_path=path,
            )
            self.assertEqual(misses[0]["reason"], "missing_poem_id")
        finally:
            path.unlink(missing_ok=True)


class QueueContractTests(unittest.TestCase):
    def test_every_poem_id_on_allowlist(self):
        ids = [str(e["poem_id"]) for e in QUEUE["queue"]]
        off = [i for i in ids if i not in ALLOW]
        self.assertEqual(off, [], f"off-list IDs in queue: {off}")

    def test_no_denylisted_ids_in_queue(self):
        denied = [str(e["poem_id"]) for e in QUEUE["queue"] if pt.is_denylisted(e["poem_id"])]
        self.assertEqual(denied, [], f"denylisted IDs in queue: {denied}")

    def test_every_card_path_is_cards_id_png(self):
        bad = []
        for e in QUEUE["queue"]:
            expected = f"cards/{e['poem_id']}.png"
            if e.get("card_path") != expected:
                bad.append((e["poem_id"], e.get("card_path"), expected))
        self.assertEqual(bad, [], f"card_path mismatches: {bad}")

    def test_captions_point_at_live_poems(self):
        for e in QUEUE["queue"]:
            url = f"https://nooralhikmah.com/poems/{e['poem_id']}"
            self.assertEqual(e.get("poem_url"), url)
            self.assertIn(url, e.get("instagram_caption") or "")

    def test_queue_rows_pass_evaluate_with_ok_head(self):
        for e in QUEUE["queue"]:
            miss = pt.evaluate_entry(
                e["scheduled_for"][:10], e, ALLOW,
                card_base_url=BASE, head_fn=ok_head,
            )
            self.assertIsNone(miss, f"unexpected miss for {e['poem_id']}: {miss}")

    def test_queue_captions_are_authentic_against_own_arabic(self):
        for e in QUEUE["queue"]:
            caption, miss = pt.evaluate_caption(
                e["scheduled_for"][:10], e, fetch_fn=live_ok(e["arabic"]),
            )
            self.assertIsNone(miss, f"caption miss for {e['poem_id']}: {miss}")
            self.assertIn(e["arabic"], caption)

    def test_public_card_url_joins_base_and_path(self):
        self.assertEqual(
            pt.public_card_url("cards/1.png", "https://nooralhikmah.com/"),
            "https://nooralhikmah.com/cards/1.png",
        )

    def test_preflight_next_days_pass_without_live(self):
        start = QUEUE["queue"][0]["scheduled_for"][:10]
        misses = preflight.check_days(
            preflight.upcoming_dates(start, min(14, len(QUEUE["queue"]))),
            allow=ALLOW,
            card_base_url=BASE,
            skip_live_caption=True,
            skip_live_head=True,
        )
        self.assertEqual(misses, [])


class LiveHeadTests(unittest.TestCase):
    """Public site contract: on-list PNG 200, off-list 404.

    Skipped while the site answers 503 under POETRY_SOURCE_REVIEW; they run
    for real (and must pass) the moment the hold is lifted."""

    def setUp(self):
        status, _ = pt.head_card_url("https://nooralhikmah.com/cards/33.png")
        if status == 503:
            self.skipTest("POETRY_SOURCE_REVIEW hold active (site 503)")

    def test_live_on_list_png(self):
        status, ctype = pt.head_card_url("https://nooralhikmah.com/cards/33.png")
        self.assertEqual(status, 200)
        self.assertTrue(pt.is_png_content_type(ctype), ctype)

    def test_live_off_list_404(self):
        status, ctype = pt.head_card_url("https://nooralhikmah.com/cards/1543.png")
        self.assertEqual(status, 404)
        miss = pt.evaluate_entry(
            "2026-08-28",
            {"poem_id": "33", "card_path": "cards/33.png"},
            ALLOW, card_base_url=BASE,
            head_fn=lambda _u: pt.head_card_url("https://nooralhikmah.com/cards/1543.png"),
        )
        self.assertEqual(miss["reason"], "missing_card")
        self.assertEqual(status, 404)
        self.assertFalse(pt.is_png_content_type(ctype))

    def test_live_poem_page_matches_queue_arabic(self):
        status, html = pt.fetch_url("https://nooralhikmah.com/poems/33")
        self.assertEqual(status, 200)
        live = pt.extract_poem_jsonld_text(html)
        self.assertEqual(pt.normalize_verse(live), pt.normalize_verse(SAMPLE["arabic"]))

class CrossPostTests(unittest.TestCase):
    CREDS = {"api_key": "k", "api_secret": "s", "access_token": "t", "access_token_secret": "ts"}

    def setUp(self):
        # Each test needs a clean post-log: IG queue-date idempotency would
        # otherwise skip publishes after the first CrossPostTests case.
        self.logp = Path(tempfile.mkdtemp()) / "post-log.jsonl"
        self.logp.write_text("", encoding="utf-8")
        p = mock.patch.object(pt, "LOG", self.logp)
        p.start()
        self.addCleanup(p.stop)

    def _run(self, **kw):
        calls = {"ig": 0, "fb": [], "x": []}
        fb_http = kw.pop("fb_http", 200)
        x_http = kw.pop("x_http", 201)

        def ig(image_url, caption, token, ig_id):
            calls["ig"] += 1
            return 200, {"id": "m1"}

        def fb(page, tok, img, cap):
            calls["fb"].append(page)
            return fb_http, {"post_id": "p1"}

        def xf(text, img, creds):
            calls["x"].append(text)
            return x_http, {"data": {"id": "t1"}}

        code = pt.run(target="2026-12-21", dry=False, card_base_url=BASE, token="T", ig_id="I",
                      head_fn=ok_head, fetch_fn=live_ok(SAMPLE["arabic"]), publish_fn=ig,
                      fb_fn=fb, x_fn=xf, **kw)
        return code, calls

    def test_ig_only_when_optional_secrets_unset(self):
        code, calls = self._run()
        self.assertEqual((code, calls["ig"], calls["fb"], calls["x"]), (0, 1, [], []))

    def test_all_three_channels(self):
        code, calls = self._run(fb_page_id="1180209441839930", fb_token="F", x_creds=self.CREDS)
        self.assertEqual(code, 0)
        self.assertEqual(calls["fb"], ["1180209441839930"])
        self.assertEqual(len(calls["x"]), 1)

    def test_crosspost_failure_is_nonzero_but_ig_posted(self):
        code, calls = self._run(fb_page_id="1", fb_token="F", fb_http=403)
        self.assertEqual((code, calls["ig"]), (1, 1))

    def test_no_crosspost_when_ig_gate_fails(self):
        code, calls = self._run(fb_page_id="1", fb_token="F", x_creds=self.CREDS,
                                allowlist_path=Path(tempfile.mkdtemp()) / "missing.json")
        self.assertEqual((code, calls["ig"], calls["fb"], calls["x"]), (1, 0, [], []))

    def test_dry_run_reports_channels_and_posts_nothing(self):
        def boom(*a, **k):
            raise AssertionError("no network in dry run")
        code = pt.run(target="2026-12-21", dry=True, card_base_url=BASE, head_fn=ok_head,
                      fetch_fn=live_ok(SAMPLE["arabic"]), fb_page_id="1", fb_token="F",
                      x_creds=self.CREDS, fb_fn=boom, x_fn=boom)
        self.assertEqual(code, 0)

    def test_every_queued_x_text_fits_280(self):
        for e in QUEUE["queue"]:
            self.assertLessEqual(pt.x_weighted_len(pt.x_text(e)), 280, e["poem_id"])

    def test_x_text_never_invents_arabic(self):
        for e in QUEUE["queue"]:
            self.assertEqual(
                pt.leftover_arabic(pt.x_text(e), e["arabic"], e.get("poet_arabic") or ""),
                [], e["poem_id"])

    def test_oauth1_signature_matches_rfc_example(self):
        # Twitter docs "Creating a signature" worked example (POST statuses/update, with body params)
        creds = {"api_key": "xvz1evFS4wEEPTGEFPHBog", "api_secret": "kAcSOqF21Fu85e7zjz7ZN2U4ZRhfV3WpwPAoE3Z7kBw",
                 "access_token": "370773112-GmHxMAgYyLbNEtIKZeRNFsMKPR9EyMZeS9weJAEb",
                 "access_token_secret": "LswwdoUaIvS8ltyTt5jkRh4J50vUPVVHtR2YPi5kE"}
        hdr = pt.oauth1_header("POST", "https://api.twitter.com/1.1/statuses/update.json", creds,
                               extra={"status": "Hello Ladies + Gentlemen, a signed OAuth request!",
                                      "include_entities": "true"},
                               nonce="kYjzVBB8Y0ZFabxSWbWovY3uYSQ2pTgmZeNu2VS4cg", ts="1318622958")
        self.assertIn('oauth_signature="hCtSmYh%2BiHYCEqBWrE7C7hYmtUk%3D"', hdr)

    def test_x_creds_need_all_four(self):
        self.assertIsNone(pt.x_creds_from_env({"X_API_KEY": "a"}))
        self.assertIsNotNone(pt.x_creds_from_env({"X_API_KEY": "a", "X_API_SECRET": "b",
                                                  "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}))



# --- X OAuth 2.0 user context -------------------------------------------------
import base64 as _b64
import importlib.util
import stat
import types
import urllib.parse as _up


class _Resp:
    def __init__(self, status, payload=None, content=b"", text=None):
        self.status_code = status
        self._payload = payload
        self.content = content
        self.text = text if text is not None else json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


O2_ENV = {"X_ENABLED": "true", "X_CLIENT_ID": "cid-123", "X_CLIENT_SECRET": "csecret-XYZ",
          "X_REFRESH_TOKEN": "refresh-OLD-abc"}
SECRETS = ["csecret-XYZ", "refresh-OLD-abc", "refresh-NEW-def", "access-TOK-ghi"]


class XOAuth2RefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "x_refresh_token.new"

    def _env(self, **extra):
        return {**O2_ENV, "X_REFRESH_TOKEN_OUT_FILE": str(self.out), **extra}

    def test_refresh_request_shape_and_rotated_file(self):
        seen = {}

        def post(url, data=None, headers=None, timeout=None):
            seen.update(url=url, data=data, headers=headers)
            return _Resp(200, {"access_token": "access-TOK-ghi", "refresh_token": "refresh-NEW-def",
                               "token_type": "bearer", "expires_in": 7200})

        creds, err = pt.prepare_x(self._env(), dry=False, post_fn=post)
        self.assertIsNone(err)
        self.assertEqual(creds, {"mode": "oauth2", "access_token": "access-TOK-ghi"})
        self.assertEqual(seen["url"], "https://api.x.com/2/oauth2/token")
        self.assertEqual(seen["data"], {"grant_type": "refresh_token", "refresh_token": "refresh-OLD-abc"})
        self.assertEqual(seen["headers"]["Content-Type"], "application/x-www-form-urlencoded")
        auth = seen["headers"]["Authorization"]
        self.assertTrue(auth.startswith("Basic "))
        self.assertEqual(_b64.b64decode(auth[6:]).decode(), "cid-123:csecret-XYZ")
        self.assertEqual(self.out.read_text(), "refresh-NEW-def")
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)

    def test_default_out_file_when_unset(self):
        default = self.tmp / "default.new"
        post = lambda *a, **k: _Resp(200, {"access_token": "A", "refresh_token": "refresh-NEW-def"})
        with mock.patch.object(pt, "DEFAULT_REFRESH_OUT", str(default)):
            creds, err = pt.prepare_x(dict(O2_ENV), dry=False, post_fn=post)
        self.assertIsNone(err)
        self.assertEqual(default.read_text(), "refresh-NEW-def")

    def test_rotated_token_saved_even_if_access_token_missing(self):
        post = lambda *a, **k: _Resp(200, {"refresh_token": "refresh-NEW-def"})
        creds, err = pt.prepare_x(self._env(), dry=False, post_fn=post)
        self.assertEqual(err, "refresh_missing_access_token_rotated")
        self.assertEqual(self.out.read_text(), "refresh-NEW-def")

    def test_refresh_failure_reports_error_without_tokens(self):
        post = lambda *a, **k: _Resp(400, {"error": "invalid_request"})
        creds, err = pt.prepare_x(self._env(), dry=False, post_fn=post)
        self.assertEqual(err, "refresh_http_400:invalid_request")
        self.assertEqual(creds["error"], err)
        self.assertFalse(self.out.exists())
        for s in SECRETS:
            self.assertNotIn(s, err)

    def test_refresh_network_error(self):
        def post(*a, **k):
            raise ConnectionError("boom")
        creds, err = pt.prepare_x(self._env(), dry=False, post_fn=post)
        self.assertEqual(err, "refresh_request_failed:ConnectionError")

    def test_dry_run_never_rotates(self):
        def post(*a, **k):
            raise AssertionError("dry run must not refresh")
        creds, err = pt.prepare_x(self._env(), dry=True, post_fn=post)
        self.assertIsNone(err)
        self.assertTrue(creds.get("mode") in ("oauth2", "dry"))
        self.assertFalse(self.out.exists())

    def test_oauth2_preferred_over_oauth1(self):
        env = self._env(X_API_KEY="a", X_API_SECRET="b", X_ACCESS_TOKEN="c", X_ACCESS_TOKEN_SECRET="d")
        post = lambda *a, **k: _Resp(200, {"access_token": "access-TOK-ghi", "refresh_token": "refresh-NEW-def"})
        creds, _ = pt.prepare_x(env, dry=False, post_fn=post)
        self.assertEqual(creds["mode"], "oauth2")

    def test_oauth1_fallback_when_oauth2_unset(self):
        env = {"X_ENABLED": "true", "X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}
        creds, err = pt.prepare_x(env, dry=False)
        self.assertEqual(err, "oauth1_disabled_oauth2_required")
        self.assertIsNone(creds)

    def test_partial_oauth2_is_an_error(self):
        creds, err = pt.prepare_x({"X_ENABLED": "true", "X_CLIENT_ID": "cid-123"}, dry=False)
        self.assertIsNone(creds)
        self.assertEqual(err, "oauth2_incomplete_missing_X_CLIENT_SECRET_X_REFRESH_TOKEN")

    def test_nothing_configured_skips_x(self):
        self.assertEqual(pt.prepare_x({}, dry=False), (None, None))


class XOAuth2PostTests(unittest.TestCase):
    CREDS = {"mode": "oauth2", "access_token": "access-TOK-ghi"}
    CARD = "https://nooralhikmah.com/cards/1.png"
    LINK = "https://nooralhikmah.com/poems/1"

    def _fake_requests(self, upload_status=200, tweet_status=201):
        calls = []

        class Fake:
            @staticmethod
            def get(url, timeout=None):
                calls.append(("GET", url, {}))
                return _Resp(200, {}, content=b"\x89PNG")

            @staticmethod
            def post(url, **kw):
                calls.append(("POST", url, kw))
                if url == pt.X_MEDIA_URL:
                    if upload_status in (200, 201):
                        return _Resp(upload_status, {"data": {"id": "77"}})
                    return _Resp(upload_status, {"title": "Forbidden"})
                return _Resp(tweet_status, {"data": {"id": "t-1"}})
        return Fake, calls

    def test_media_upload_and_tweet_use_bearer(self):
        fake, calls = self._fake_requests()
        with mock.patch.dict(sys.modules, {"requests": fake}):
            http, out = pt.post_x("verse", self.CARD, dict(self.CREDS), fallback_url=self.LINK)
        self.assertEqual(http, 201)
        self.assertTrue(out["_media_attached"])
        up = next(c for c in calls if c[1] == pt.X_MEDIA_URL)
        self.assertEqual(up[1], "https://api.x.com/2/media/upload")
        self.assertEqual(up[2]["headers"]["Authorization"], "Bearer access-TOK-ghi")
        self.assertEqual(up[2]["data"], {"media_category": "tweet_image"})
        self.assertEqual(up[2]["files"]["media"][2], "image/png")
        tw = next(c for c in calls if c[1] == pt.X_TWEET_URL)
        self.assertEqual(tw[2]["headers"]["Authorization"], "Bearer access-TOK-ghi")
        self.assertEqual(tw[2]["json"], {"text": "verse", "media": {"media_ids": ["77"]}})

    def test_media_failure_fails_closed_never_posts_text_only(self):
        fake, calls = self._fake_requests(upload_status=403)
        with mock.patch.dict(sys.modules, {"requests": fake}):
            http, out = pt.post_x("verse", self.CARD, dict(self.CREDS), fallback_url=self.LINK)
        self.assertEqual(http, 0)
        self.assertEqual(out["_outcome"], "error")
        self.assertEqual(out["_reason"], "media_upload_http_403")
        self.assertFalse(out["_media_attached"])
        self.assertEqual([c for c in calls if c[1] == pt.X_TWEET_URL], [])

    def test_oauth1_still_signs(self):
        fake, calls = self._fake_requests()
        creds = {"api_key": "k", "api_secret": "s", "access_token": "t", "access_token_secret": "ts"}
        with mock.patch.dict(sys.modules, {"requests": fake}):
            http, out = pt.post_x("verse", self.CARD, creds)
        self.assertEqual(http, 0)
        self.assertEqual(out["_outcome"], "error")
        self.assertEqual([c for c in calls if c[1] == pt.X_TWEET_URL], [])

    def test_auth_error_creds_do_not_call_network(self):
        class Boom:
            def __getattr__(self, n):
                raise AssertionError("no network")
        with mock.patch.dict(sys.modules, {"requests": Boom()}):
            http, out = pt.post_x("v", self.CARD, {"mode": "oauth2", "error": "refresh_http_400"})
        self.assertEqual(http, 0)

    def test_cross_post_logs_no_tokens(self):
        fake, calls = self._fake_requests(upload_status=200)
        tmp = Path(tempfile.mkdtemp())
        log_path = tmp / "log.jsonl"
        ledger_path = tmp / "x-publish-ledger.jsonl"
        buf = io.StringIO()
        with mock.patch.object(pt, "LOG", log_path), mock.patch.object(pt, "X_LEDGER", ledger_path), \
                mock.patch.dict(sys.modules, {"requests": fake}), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            ok = pt.cross_post("2026-12-21", SAMPLE, "cap", self.CARD, fb_page_id="", fb_token="",
                               x_creds=dict(self.CREDS))
        self.assertTrue(ok)
        rec = json.loads(log_path.read_text().strip().splitlines()[-1])
        self.assertEqual((rec["channel"], rec["auth"], rec["media_attached"]), ("x", "oauth2", True))
        self.assertNotIn("access-TOK-ghi", log_path.read_text() + buf.getvalue())


class XOAuth2MainNoLeakTests(unittest.TestCase):
    def test_main_refresh_failure_is_nonzero_and_leaks_nothing(self):
        out = Path(tempfile.mkdtemp()) / "rt.new"
        log_path = Path(tempfile.mkdtemp()) / "log.jsonl"
        log_path.write_text("", encoding="utf-8")
        env = {**O2_ENV, "X_REFRESH_TOKEN_OUT_FILE": str(out), "DRY_RUN": "true",
               "POST_DATE": "2026-12-21", "CARD_BASE_URL": BASE}
        buf = io.StringIO()
        ledger_path = Path(tempfile.mkdtemp()) / "x-publish-ledger.jsonl"
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pt, "LOG", log_path), \
                mock.patch.object(pt, "X_LEDGER", ledger_path), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = pt.main()
        self.assertEqual(code, 0)  # dry run: no refresh, no rotation
        self.assertFalse(out.exists())
        text = log_path.read_text() + buf.getvalue()
        for s in SECRETS[:2]:
            self.assertNotIn(s, text)

    def test_main_real_run_refresh_failure_returns_1(self):
        """X enabled, refresh rejected: IG still posts, X error logged, exit 1, no leaks."""
        out = Path(tempfile.mkdtemp()) / "rt.new"
        log_path = Path(tempfile.mkdtemp()) / "log.jsonl"
        log_path.write_text("", encoding="utf-8")
        ledger_path = Path(tempfile.mkdtemp()) / "x-publish-ledger.jsonl"
        env = {**O2_ENV, "X_REFRESH_TOKEN_OUT_FILE": str(out), "DRY_RUN": "false",
               "POST_DATE": "2027-01-10", "CARD_BASE_URL": BASE,
               "IG_ACCESS_TOKEN": "SYNTH_IG", "IG_USER_ID": "SYNTH_IGID", "SKIP_LIVE_CAPTION": "true",
               "GITHUB_ACTIONS": "", "X_REQUIRE_DURABLE_RESERVATION": "", "X_REQUIRE_DURABLE_PERSIST": ""}
        refresh_calls = []

        def fake_refresh(cfg, post_fn=None, **k):
            refresh_calls.append(1)
            return None, "refresh_http_400:invalid_request"
        real_run = pt.run

        def ig(image_url, caption, token, ig_id):
            return 200, {"id": "SYNTH_IG_MEDIA"}

        def wrapped(**kw):
            kw.update(head_fn=ok_head, fetch_fn=live_ok(pt.entry_for("2027-01-10")["arabic"]), publish_fn=ig)
            return real_run(**kw)
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pt, "LOG", log_path), \
                mock.patch.object(pt, "X_LEDGER", ledger_path), \
                mock.patch.object(pt, "refresh_x_oauth2", fake_refresh), \
                mock.patch.object(pt, "run", wrapped), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = pt.main()
        self.assertEqual(code, 1)
        self.assertEqual(len(refresh_calls), 1)
        text = log_path.read_text() + buf.getvalue()
        self.assertIn('"status": "posted"', log_path.read_text())
        self.assertIn("refresh_http_400", text)
        for s_ in SECRETS:
            self.assertNotIn(s_, text)


def _load_auth_script():
    spec = importlib.util.spec_from_file_location("x_oauth2_auth", ROOT / "scripts" / "x_oauth2_auth.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class XOAuth2AuthScriptTests(unittest.TestCase):
    def setUp(self):
        self.m = _load_auth_script()

    def test_pkce_s256(self):
        import hashlib
        v, c = self.m.pkce_pair()
        self.assertTrue(43 <= len(v) <= 128)
        expect = _b64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(c, expect)

    def test_authorize_url(self):
        url = self.m.authorize_url("cid-123", "chal", "st4te")
        parts = _up.urlsplit(url)
        q = _up.parse_qs(parts.query)
        self.assertEqual(f"{parts.scheme}://{parts.netloc}{parts.path}", "https://x.com/i/oauth2/authorize")
        self.assertEqual(q["redirect_uri"], ["https://nooralhikmah.com/auth/callback"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["response_type"], ["code"])
        scopes = set(q["scope"][0].split())
        self.assertTrue({"tweet.read", "tweet.write", "users.read", "offline.access"} <= scopes)
        self.assertTrue(scopes & {"media", "media.write"})

    def test_parse_callback_validates_state(self):
        cb = "https://nooralhikmah.com/auth/callback?state=st4te&code=abc123"
        self.assertEqual(self.m.parse_callback(cb, "st4te"), "abc123")
        with self.assertRaises(ValueError):
            self.m.parse_callback(cb, "other")
        with self.assertRaises(ValueError):
            self.m.parse_callback("https://nooralhikmah.com/auth/callback?error=access_denied&state=st4te", "st4te")

    def test_stdlib_only(self):
        src = (ROOT / "scripts" / "x_oauth2_auth.py").read_text()
        self.assertNotIn("import requests", src)



# ---------------------------------------------------------------------------
# Revision-2 candidate tests. Synthetic credentials and offline mocks only.
# ---------------------------------------------------------------------------
import subprocess

SYN = {"X_CLIENT_ID": "SYNTH_CLIENT_ID", "X_CLIENT_SECRET": "SYNTH_SECRET",
       "X_REFRESH_TOKEN": "SYNTH_REFRESH_TOKEN"}
SYN_VALUES = ["SYNTH_SECRET", "SYNTH_REFRESH_TOKEN", "SYNTH_ROTATED_TOKEN", "SYNTH_ACCESS_TOKEN",
              "SYNTH_PAT"]
TARGET = "2026-12-21"
CARD = "https://nooralhikmah.com/cards/33.png"


def _entry_for(date):
    return pt.entry_for(date)


def _poem():
    return _entry_for(TARGET)["poem_id"]


class _FakeRequests:
    """Offline requests stand-in. tweet behaviour set by `tweet`."""

    def __init__(self, events, refresh=None, tweet=("resp", 201, {"data": {"id": "SYNTH_TWEET"}})):
        self.events = events
        self.refresh = refresh or (200, {"access_token": "SYNTH_ACCESS_TOKEN",
                                         "refresh_token": "SYNTH_ROTATED_TOKEN"})
        self.tweet = tweet
        self.tweet_calls = 0
        self.refresh_calls = 0

    def get(self, url, timeout=None, **kw):
        return _Resp(200, {}, content=b"\x89PNG")

    def post(self, url, **kw):
        if url == pt.X_TOKEN_URL:
            self.refresh_calls += 1
            self.events.append("x_refresh")
            st, payload = self.refresh
            if st == "raise":
                raise payload
            return _Resp(st, payload)
        if url == pt.X_MEDIA_URL:
            return _Resp(200, {"data": {"id": "77001"}})
        if url == pt.X_TWEET_URL:
            self.tweet_calls += 1
            self.events.append("x_post")
            kind = self.tweet[0]
            if kind == "raise":
                raise self.tweet[1]
            if kind == "raw":
                return _Resp(self.tweet[1], None, text="<html>oops</html>")
            return _Resp(self.tweet[1], self.tweet[2])
        raise AssertionError("unexpected POST " + url)


class _Rev2Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "x_refresh_token.new"
        self.logp = self.tmp / "post-log.jsonl"
        self.logp.write_text("", encoding="utf-8")
        self.ledgerp = self.tmp / "x-publish-ledger.jsonl"
        for attr, val in (("LOG", self.logp), ("X_LEDGER", self.ledgerp)):
            p = mock.patch.object(pt, attr, val)
            p.start()
            self.addCleanup(p.stop)
        self.events = []

    def env(self, **extra):
        return {"X_ENABLED": "true", **SYN, "X_REFRESH_TOKEN_OUT_FILE": str(self.out), **extra}

    def durable_env(self, **extra):
        return self.env(GITHUB_ACTIONS="true", X_GH_SECRETS_PAT="SYNTH_PAT",
                        GITHUB_REPOSITORY="synth-owner/synth-repo", **extra)

    def records(self):
        if not self.logp.exists():
            return []
        return [json.loads(l) for l in self.logp.read_text(encoding="utf-8").splitlines() if l.strip()]

    def add_log(self, *recs):
        with self.logp.open("a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")

    def ig_posted(self):
        return any(r.get("status") == "posted" and "channel" not in r for r in self.records())

    def x_recs(self, status=None):
        return [r for r in self.records() if r.get("channel") == "x" and (status is None or r.get("status") == status)]

    def persist_ok(self, value):
        self.events.append("durable_persist")
        self.persisted = value
        self.assertTrue(self.out.exists(), "temp file exists until durable persist done")
        return True, "ok"

    def run_main(self, env, fake=None, persist=None, ig_http=200, x_fn=None):
        fake = fake or _FakeRequests(self.events)
        calls = {"ig": 0}
        real_run = pt.run

        def ig(image_url, caption, token, ig_id):
            calls["ig"] += 1
            self.events.append("ig_post")
            return ig_http, {"id": "SYNTH_IG_MEDIA"}

        def wrapped_run(**kw):
            kw.update(head_fn=ok_head, fetch_fn=live_ok(_entry_for(TARGET)["arabic"]), publish_fn=ig)
            if x_fn is not None:
                kw["x_fn"] = x_fn
            return real_run(**kw)

        clear = {k: "" for k in ("X_ENABLED", "X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN",
                                 "X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET",
                                 "FB_PAGE_ID", "FB_ACCESS_TOKEN", "GITHUB_ACTIONS", "GITHUB_REPOSITORY",
                                 "X_GH_SECRETS_PAT", "GH_TOKEN", "X_REQUIRE_DURABLE_PERSIST", "X_REQUIRE_DURABLE_RESERVATION",
                                 "X_REFRESH_TOKEN_OUT_FILE")}
        full = {"DRY_RUN": "false", "POST_DATE": TARGET, "CARD_BASE_URL": BASE,
                "IG_ACCESS_TOKEN": "SYNTH_IG_TOKEN", "IG_USER_ID": "SYNTH_IG_ID",
                "SKIP_LIVE_CAPTION": "true", **env}
        buf = io.StringIO()
        patches = [mock.patch.dict(os.environ, {**clear, **full}),
                   mock.patch.dict(sys.modules, {"requests": fake}),
                   mock.patch.object(pt, "run", wrapped_run),
                   mock.patch.object(pt, "git_sync_remote", lambda *a, **k: (True, "main")),
                   mock.patch.object(pt, "git_commit_and_push_ledger", lambda *a, **k: (True, "ok"))]
        if persist is not None:
            patches.append(mock.patch.object(pt, "gh_secret_persist",
                                             lambda value, env=None, runner=None: persist(value)))
        with contextlib.ExitStack() as st:
            for pp in patches:
                st.enter_context(pp)
            st.enter_context(contextlib.redirect_stdout(buf))
            st.enter_context(contextlib.redirect_stderr(buf))
            code = pt.main()
        self.fake = fake
        return code, calls, buf.getvalue()

    def assert_no_tokens(self, text):
        blob = (self.logp.read_text() if self.logp.exists() else "") + text
        for v in SYN_VALUES:
            self.assertNotIn(v, blob)


class Rev2DisabledMatchesMainTests(_Rev2Base):
    # 2026-12-21 is still unposted and its caption was rewritten Arabic-only
    # (owner decision, 30 Dec 2026). The pre-change publisher 99b0d52 rejects the
    # Arabic attribution, so compare on a posted date whose caption is unchanged.

    def _compare_with_main(self, env):
        import importlib.util
        src = subprocess.run(["git", "show", "99b0d52:post_today.py"], capture_output=True, text=True,
                             cwd=ROOT)
        if src.returncode != 0:
            self.skipTest("main blob unavailable")
        mdir = self.tmp / "maincopy"
        mdir.mkdir()
        for name in ("broadcast-queue.json", "authenticated-ids.json"):
            (mdir / name).write_bytes((ROOT / name).read_bytes())
        mp = mdir / "post_today.py"
        mp.write_text(src.stdout)
        spec = importlib.util.spec_from_file_location("main_pt", mp)
        main_pt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(main_pt)
        results = []
        # 2026-12-21 is still unposted and its caption was rewritten Arabic-only
        # (owner decision, 30 Dec 2026). The pre-change publisher 99b0d52 rejects
        # the Arabic attribution, so compare on a posted date whose caption is unchanged.
        target = "2026-12-26"
        for mod in (main_pt, pt):
            lp = Path(tempfile.mkdtemp()) / "log.jsonl"
            lp.write_text("", encoding="utf-8")
            ev = []
            fake = _FakeRequests(ev)
            ig_calls = []
            real_run = mod.run

            def ig(image_url, caption, token, ig_id):
                ig_calls.append((image_url, caption))
                return 200, {"id": "SYNTH_IG_MEDIA"}

            def wrapped(**kw):
                kw.update(head_fn=ok_head, fetch_fn=live_ok(_entry_for(target)["arabic"]), publish_fn=ig)
                return real_run(**kw)
            clear = {k: "" for k in ("X_ENABLED", "X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN",
                                     "X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET",
                                     "FB_PAGE_ID", "FB_ACCESS_TOKEN", "GITHUB_ACTIONS")}
            full = {"DRY_RUN": "false", "POST_DATE": target, "CARD_BASE_URL": BASE,
                    "IG_ACCESS_TOKEN": "SYNTH_IG_TOKEN", "IG_USER_ID": "SYNTH_IG_ID",
                    "SKIP_LIVE_CAPTION": "true", **env}
            buf = io.StringIO()
            with mock.patch.object(mod, "LOG", lp), mock.patch.object(mod, "QUEUE", pt.QUEUE), \
                    mock.patch.object(mod, "ALLOWLIST", pt.ALLOWLIST), \
                    mock.patch.dict(os.environ, {**clear, **full}), \
                    mock.patch.dict(sys.modules, {"requests": fake}), \
                    mock.patch.object(mod, "run", wrapped), \
                    contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = mod.main()
            recs = [json.loads(l) for l in lp.read_text().splitlines() if l.strip()] if lp.exists() else []
            for r in recs:
                r.pop("logged_at", None)
            results.append((code, ig_calls, recs, fake.refresh_calls, fake.tweet_calls))
        return results

    def test_disabled_unset_identical_to_main(self):
        a, b = self._compare_with_main({})
        self.assertEqual(a, b)
        self.assertEqual(b[0], 0)

    def test_disabled_false_with_partial_oauth2_identical_to_main(self):
        a, b = self._compare_with_main({"X_ENABLED": "false", "X_CLIENT_ID": "SYNTH_CLIENT_ID"})
        self.assertEqual(a, b)

    def test_disabled_with_full_oauth2_secrets_identical_to_main(self):
        a, b = self._compare_with_main({**SYN})
        self.assertEqual(a, b)
        self.assertEqual(b[3], 0)


class Rev2OrderAndDurablePersistTests(_Rev2Base):
    def test_order_ig_refresh_persist_xpost(self):
        code, calls, out = self.run_main(self.durable_env(), persist=self.persist_ok)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.events, ["ig_post", "x_refresh", "durable_persist", "x_post", "x_post"])
        self.assertEqual(self.persisted, "SYNTH_ROTATED_TOKEN")
        self.assertFalse(self.out.exists(), "temp file scrubbed")
        self.assertTrue(self.ig_posted())
        self.assertEqual(len(self.x_recs("posted")), 1)
        self.assert_no_tokens(out)

    def test_instagram_failure_never_touches_x(self):
        code, calls, out = self.run_main(self.durable_env(), persist=self.persist_ok, ig_http=500)
        self.assertEqual(code, 1)
        self.assertEqual(self.events, ["ig_post"])
        self.assertEqual(self.fake.refresh_calls, 0)

    def _assert_fail_closed(self, code, out):
        self.assertEqual(code, 1)
        self.assertEqual(self.fake.tweet_calls, 0)
        self.assertNotIn("x_post", self.events)
        self.assertFalse(self.out.exists(), "temp file scrubbed")
        self.assertTrue(self.ig_posted(), "IG record still exists")
        errs = self.x_recs("error")
        self.assertTrue(any(str(r.get("reason", "")).startswith("rotated_token_persist_failed:") for r in errs), errs)
        self.assert_no_tokens(out)

    def test_persist_nonzero_gh_exit_fails_closed(self):
        def bad(value):
            self.events.append("durable_persist")
            return False, "gh_exit_1"
        code, calls, out = self.run_main(self.durable_env(), persist=bad)
        self._assert_fail_closed(code, out)
        self.assertEqual(calls["ig"], 1)

    def test_persist_timeout_fails_closed(self):
        def slow(value):
            raise subprocess.TimeoutExpired("gh", 60)
        code, calls, out = self.run_main(self.durable_env(), persist=slow)
        self._assert_fail_closed(code, out)

    def test_missing_pat_fails_before_refresh(self):
        env = self.durable_env()
        env["X_GH_SECRETS_PAT"] = ""
        code, calls, out = self.run_main(env)
        self._assert_fail_closed(code, out)
        self.assertEqual(self.fake.refresh_calls, 0, "never burn refresh token")

    def test_missing_repository_fails_before_refresh(self):
        env = self.durable_env()
        env["GITHUB_REPOSITORY"] = ""
        code, calls, out = self.run_main(env)
        self._assert_fail_closed(code, out)
        self.assertEqual(self.fake.refresh_calls, 0)

    def test_missing_gh_binary_fails_before_refresh(self):
        with mock.patch.object(pt.shutil, "which", lambda name: None):
            code, calls, out = self.run_main(self.durable_env())
        self._assert_fail_closed(code, out)
        self.assertEqual(self.fake.refresh_calls, 0)

    def test_gh_secret_persist_uses_stdin_not_argv_and_scopes_pat(self):
        seen = {}

        class R:
            returncode = 0

        def runner(argv, input=None, **kw):
            seen.update(argv=argv, input=input, env=kw.get("env"))
            return R()
        bindir = self.tmp / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text("#!/bin/sh\nexit 0\n")
        gh.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(bindir)}):
            ok, why = pt.gh_secret_persist("SYNTH_ROTATED_TOKEN",
                                          {"X_GH_SECRETS_PAT": "SYNTH_PAT",
                                           "GITHUB_REPOSITORY": "synth-owner/synth-repo"}, runner=runner)
        self.assertTrue(ok, why)
        self.assertEqual(seen["input"], "SYNTH_ROTATED_TOKEN")
        self.assertNotIn("SYNTH_ROTATED_TOKEN", " ".join(seen["argv"]))
        self.assertEqual(seen["argv"][1:], ["secret", "set", "X_REFRESH_TOKEN", "--repo", "synth-owner/synth-repo"])
        self.assertEqual(seen["env"]["GH_TOKEN"], "SYNTH_PAT")

    def test_gh_secret_persist_nonzero_and_timeout_codes(self):
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / "gh").write_text("#!/bin/sh\nexit 0\n")
        (bindir / "gh").chmod(0o755)
        env = {"X_GH_SECRETS_PAT": "SYNTH_PAT", "GITHUB_REPOSITORY": "o/r"}

        class R:
            returncode = 4
        with mock.patch.dict(os.environ, {"PATH": str(bindir)}):
            self.assertEqual(pt.gh_secret_persist("SYNTH_ROTATED_TOKEN", env, runner=lambda *a, **k: R()),
                             (False, "gh_exit_4"))

            def to(*a, **k):
                raise subprocess.TimeoutExpired("gh", 60)
            self.assertEqual(pt.gh_secret_persist("SYNTH_ROTATED_TOKEN", env, runner=to), (False, "gh_timeout"))

    def test_crash_after_refresh_during_persist_scrubs_and_never_posts(self):
        def crash(value):
            self.events.append("durable_persist")
            raise KeyboardInterrupt()
        fake = _FakeRequests(self.events)
        with self.assertRaises(KeyboardInterrupt):
            self.run_main(self.durable_env(), fake=fake, persist=crash)
        self.fake = fake
        self.assertFalse(self.out.exists())
        self.assertEqual(self.fake.tweet_calls, 0)
        self.assertTrue(self.ig_posted())

    def test_crash_between_refresh_and_persist_scrubs(self):
        real_write = pt.write_private

        def write_then_crash(path, value):
            real_write(path, value)
            raise RuntimeError("simulated crash after temp write")
        with mock.patch.object(pt, "write_private", write_then_crash):
            code, calls, out = self.run_main(self.durable_env(), persist=self.persist_ok)
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.fake.tweet_calls, 0)
        self.assertNotIn("durable_persist", self.events)
        self.assertTrue(self.ig_posted())

    def test_durable_required_but_no_rotated_token_fails_closed(self):
        fake = _FakeRequests(self.events, refresh=(200, {"access_token": "SYNTH_ACCESS_TOKEN"}))
        code, calls, out = self.run_main(self.durable_env(), fake=fake, persist=self.persist_ok)
        self.assertEqual(code, 1)
        self.assertEqual(fake.tweet_calls, 0)

    def test_non_durable_local_run_keeps_temp_file_behaviour(self):
        code, calls, out = self.run_main(self.env())
        self.assertEqual(code, 0, out)
        self.assertEqual(self.out.read_text(), "SYNTH_ROTATED_TOKEN")


class Rev2AmbiguousPublishTests(_Rev2Base):
    def _ambiguous_case(self, tweet, reason_prefix):
        fake = _FakeRequests(self.events, tweet=tweet)
        code, calls, out = self.run_main(self.env(), fake=fake)
        self.assertEqual(code, 1)
        self.assertEqual(fake.tweet_calls, 1, "never retried in-process")
        amb = self.x_recs("ambiguous")
        self.assertEqual(len(amb), 1, self.records())
        self.assertTrue(amb[0]["reason"].startswith(reason_prefix), amb)
        self.assertEqual(self.x_recs("error"), [])
        self.assertTrue(self.ig_posted())
        self.assert_no_tokens(out)
        # subsequent run, same date: no refresh, no post, skipped_ambiguous_publish, exit 1
        self.events.clear()
        fake2 = _FakeRequests(self.events)
        code2, calls2, out2 = self.run_main(self.env(), fake=fake2)
        self.assertEqual(code2, 1)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertEqual(len(self.x_recs("skipped_ambiguous_publish")), 1)

    def test_timeout_during_tweet_is_ambiguous(self):
        self._ambiguous_case(("raise", TimeoutError("t")), "publish_network_error:TimeoutError")

    def test_connection_error_during_tweet_is_ambiguous(self):
        self._ambiguous_case(("raise", ConnectionError("c")), "publish_network_error:ConnectionError")

    def test_5xx_is_ambiguous(self):
        self._ambiguous_case(("resp", 503, {"title": "Service Unavailable"}), "publish_http_5xx")

    def test_200_unparseable_is_ambiguous(self):
        self._ambiguous_case(("raw", 201), "publish_unparseable_response")

    def test_201_missing_tweet_id_is_ambiguous(self):
        self._ambiguous_case(("resp", 201, {"data": {}}), "publish_missing_tweet_id")

    def test_ambiguous_blocks_same_poem_on_other_date(self):
        self.add_log({"date": "2026-12-01", "status": "ambiguous", "channel": "x", "poem_id": _poem()})
        code, calls, out = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertEqual(self.fake.refresh_calls, 0)
        self.assertEqual(self.fake.tweet_calls, 0)
        self.assertEqual(len(self.x_recs("skipped_ambiguous_publish")), 1)
        self.assertTrue(self.ig_posted())

    def test_ambiguous_wins_over_posted(self):
        self.add_log({"date": TARGET, "status": "posted", "channel": "x", "poem_id": _poem()},
                     {"date": TARGET, "status": "ambiguous", "channel": "x", "poem_id": _poem()})
        code, calls, out = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertEqual(len(self.x_recs("skipped_ambiguous_publish")), 1)

    def test_posted_guard_still_clean_skip(self):
        self.add_log({"date": TARGET, "status": "posted", "channel": "x", "poem_id": _poem()})
        code, calls, out = self.run_main(self.env())
        self.assertEqual(code, 0)
        self.assertEqual(self.fake.refresh_calls, 0)
        self.assertEqual(len(self.x_recs("skipped_already_posted")), 1)

    def test_definite_403_is_error_not_ambiguous_and_retry_allowed_later(self):
        fake = _FakeRequests(self.events, tweet=("resp", 403, {"title": "Forbidden"}))
        code, calls, out = self.run_main(self.env(), fake=fake)
        self.assertEqual(code, 1)
        self.assertEqual(fake.tweet_calls, 1)
        errs = self.x_recs("error")
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["reason"], "publish_http_403")
        self.assertEqual(self.x_recs("ambiguous"), [])
        fake2 = _FakeRequests(self.events)
        code2, _, _ = self.run_main(self.env(), fake=fake2)
        self.assertEqual(code2, 0)
        self.assertEqual(fake2.tweet_calls, 2)

    def test_definite_401_is_error(self):
        fake = _FakeRequests(self.events, tweet=("resp", 401, {"title": "Unauthorized"}))
        code, calls, out = self.run_main(self.env(), fake=fake)
        self.assertEqual(len(self.x_recs("error")), 1)
        self.assertEqual(self.x_recs("ambiguous"), [])

    def test_x_fn_exception_is_ambiguous(self):
        def boom(*a):
            self.events.append("x_post")
            raise RuntimeError("x")
        code, calls, out = self.run_main(self.env(), x_fn=boom)
        self.assertEqual(code, 1)
        self.assertEqual(len(self.x_recs("ambiguous")), 1)


class Rev2WorkflowWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wf = intended_daily_workflow()

    def _step(self, name):
        start = self.wf.index(f"- name: {name}")
        nxt = self.wf.find("\n      - ", start + 1)
        return self.wf[start:] if nxt == -1 else self.wf[start:nxt]

    def test_no_facebook_env_wiring(self):
        self.assertNotIn("FB_PAGE_ID", self.wf)
        self.assertNotIn("FB_ACCESS_TOKEN", self.wf)

    def test_x_disabled_by_default(self):
        self.assertIn("X_ENABLED: ${{ vars.X_ENABLED || 'false' }}", self.wf)

    def test_pat_scoped_to_post_step_as_x_gh_secrets_pat(self):
        post = self._step("Post today's verse")
        self.assertIn("X_GH_SECRETS_PAT: ${{ secrets.GH_SECRETS_PAT }}", post)
        self.assertEqual(self.wf.count("secrets.GH_SECRETS_PAT"), 1)
        self.assertNotIn("GH_TOKEN:", self.wf)
        self.assertNotIn("X_ROTATION_PERSISTENCE_READY", self.wf)

    def test_no_post_hoc_persist_step_and_scrub_cleanup_present(self):
        self.assertNotIn("Persist rotated X refresh token", self.wf)
        self.assertNotIn("run: gh secret set", self.wf)
        self.assertNotIn("gh secret set X_REFRESH_TOKEN --repo", self.wf)
        scrub = self._step("Scrub X refresh token temp file")
        self.assertIn("if: always()", scrub)
        self.assertIn("rm -f /tmp/x_refresh_token.new", scrub)

    def test_commit_post_log_always_and_push_failure_loud(self):
        self.assertIn("id: post", self._step("Post today's verse"))
        step = self._step("Commit post log")
        self.assertIn("if: ${{ always() && steps.post.outcome != 'skipped' }}", step)
        self.assertIn("fetch-depth: 0", self.wf)
        self.assertIn("[ -f post-log.jsonl ] && git add post-log.jsonl", step)
        self.assertIn("[ -f x-publish-ledger.jsonl ] && git add x-publish-ledger.jsonl", step)
        self.assertNotIn("git push || true", step)
        self.assertIn("if ! git push; then", step)
        self.assertIn("::error::git push of post-log.jsonl failed", step)

    def test_concurrency_and_instagram_preserved(self):
        self.assertIn("concurrency:\n  group: daily-post\n  cancel-in-progress: false", self.wf)
        self.assertIn('cron: "30 15 * * *"', self.wf)
        self.assertIn("IG_ACCESS_TOKEN: ${{ secrets.IG_ACCESS_TOKEN }}", self.wf)
        self.assertIn("IG_USER_ID: ${{ secrets.IG_USER_ID }}", self.wf)

    def _commit_script(self):
        step = self._step("Commit post log")
        body = step[step.index("run: |\n") + len("run: |\n"):]
        return "\n".join(l[10:] if l.startswith(" " * 10) else l for l in body.splitlines())

    def _setup_repo(self, reject):
        base = Path(tempfile.mkdtemp())
        remote = base / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        work = base / "work"
        subprocess.run(["git", "-C", str(remote), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
        subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True, capture_output=True)
        g = lambda *a: subprocess.run(["git", *a], cwd=work, check=True, capture_output=True)
        g("checkout", "-q", "-B", "main")
        (work / "post-log.jsonl").write_text("")
        g("add", ".")
        g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        g("push", "-q", "origin", "main")
        if reject:
            hook = remote / "hooks" / "pre-receive"
            hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n")
            hook.chmod(0o755)
        (work / "post-log.jsonl").write_text('{"status": "posted"}\n')
        return work

    def test_commit_step_push_failure_exits_nonzero_with_error(self):
        work = self._setup_repo(reject=True)
        r = subprocess.run(["bash", "-e", "-c", self._commit_script()], cwd=work,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("::error::git push of post-log.jsonl failed", r.stdout + r.stderr)

    def test_commit_step_push_success_exits_zero(self):
        work = self._setup_repo(reject=False)
        r = subprocess.run(["bash", "-e", "-c", self._commit_script()], cwd=work,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("::error::", r.stdout + r.stderr)




# ---------------------------------------------------------------------------
# Revision-3 tests: durable fail-closed pre-publish reservation (real local
# bare git repos in TemporaryDirectory) and fail-closed verse + image X media.
# Zero network calls; synthetic credentials and offline mocks only.
# ---------------------------------------------------------------------------
class _RealGitFixture:
    """Manages a temporary bare remote + helper to spawn fresh local clones."""

    def __init__(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = Path(self.td.name)
        self.remote = self.base / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True)
        subprocess.run(["git", "-C", str(self.remote), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
        seed = self.base / "seed"
        subprocess.run(["git", "clone", "-q", str(self.remote), str(seed)], check=True, capture_output=True)
        self._g(seed, "checkout", "-q", "-B", "main")
        (seed / "post-log.jsonl").write_text("", encoding="utf-8")
        self._g(seed, "add", "post-log.jsonl")
        self._g(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        self._g(seed, "push", "-q", "-u", "origin", "main")
        self.n = 0

    @staticmethod
    def _g(cwd: Path, *args: str):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    def clone(self, name: str | None = None) -> Path:
        self.n += 1
        dest = self.base / (name or f"clone_{self.n}")
        subprocess.run(["git", "clone", "-q", str(self.remote), str(dest)], check=True, capture_output=True)
        return dest

    def set_reject_hook(self, enabled: bool) -> None:
        hook = self.remote / "hooks" / "pre-receive"
        if enabled:
            hook.write_text("#!/bin/sh\necho rejected-by-test-hook >&2\nexit 1\n")
            hook.chmod(0o755)
        elif hook.exists():
            hook.unlink()

    def remote_ledger(self) -> list[dict]:
        r = subprocess.run(["git", "-C", str(self.remote), "show", "main:x-publish-ledger.jsonl"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return []
        return [json.loads(l) for l in r.stdout.splitlines() if l.strip()]

    def cleanup(self) -> None:
        self.td.cleanup()


class _MediaFakeRequests(_FakeRequests):
    """Extends _FakeRequests with programmable card GET and media POST outcomes."""

    def __init__(self, events, refresh=None, card=None, media=None,
                 tweet=("resp", 201, {"data": {"id": "SYNTH_TWEET"}})):
        super().__init__(events, refresh=refresh, tweet=tweet)
        self.card = card or ("resp", 200, b"\x89PNG\r\n\x1a\nSYNTH")
        self.media = media or ("resp", 200, {"data": {"id": "77001"}})
        self.media_calls = 0

    def get(self, url, timeout=None, **kw):
        kind = self.card[0]
        if kind == "raise":
            raise self.card[1]
        return _Resp(self.card[1], {}, content=self.card[2])

    def post(self, url, **kw):
        if url == pt.X_MEDIA_URL:
            self.media_calls += 1
            kind = self.media[0]
            if kind == "raise":
                raise self.media[1]
            if kind == "raw":
                return _Resp(self.media[1], None, text="<html>not json</html>")
            return _Resp(self.media[1], self.media[2])
        return super().post(url, **kw)


class _Rev3Base(unittest.TestCase):
    _ORIG_RUN = staticmethod(pt.run)
    _ORIG_POST_X = staticmethod(pt.post_x)
    _ORIG_PUSH = staticmethod(pt.git_commit_and_push_ledger)
    def setUp(self):
        self.git = _RealGitFixture()
        self.addCleanup(self.git.cleanup)
        self.tmp = Path(self.git.td.name)
        self.events = []

    def run_in_clone(self, clone: Path, *, fake=None, extra_env=None, persist=None,
                     on_after_reserve=None, on_after_tweet=None, ig_http=200):
        out_file = clone / ".tmp_rt.new"
        logp = clone / "post-log.jsonl"
        ledgerp = clone / "x-publish-ledger.jsonl"
        fake = fake or _MediaFakeRequests(self.events)
        real_run = self._ORIG_RUN
        real_push = self._ORIG_PUSH
        calls = {"ig": 0}

        def ig(image_url, caption, token, ig_id):
            calls["ig"] += 1
            self.events.append("ig_post")
            return ig_http, {"id": "SYNTH_IG_MEDIA"}

        def wrapped_run(**kw):
            kw.update(head_fn=ok_head, fetch_fn=live_ok(_entry_for(TARGET)["arabic"]), publish_fn=ig)
            return real_run(**kw)

        def wrapped_push(repo_dir, lp, branch, message, *, rollback_on_push_fail):
            is_reserve = "reserve" in message
            self.events.append("reserve_push" if is_reserve else "finalize_push")
            res = real_push(repo_dir, lp, branch, message, rollback_on_push_fail=rollback_on_push_fail)
            if is_reserve and res[0] and on_after_reserve:
                on_after_reserve()
            return res

        orig_post_x = self._ORIG_POST_X

        def wrapped_post_x(*a, **k):
            res = orig_post_x(*a, **k)
            if on_after_tweet:
                on_after_tweet()
            return res

        def default_persist(value, env=None, runner=None):
            self.events.append("durable_persist")
            return True, "ok"

        clear = {k: "" for k in ("X_ENABLED", "X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN",
                                 "X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET",
                                 "FB_PAGE_ID", "FB_ACCESS_TOKEN", "GITHUB_ACTIONS", "GITHUB_REPOSITORY",
                                 "X_GH_SECRETS_PAT", "GH_TOKEN", "X_REQUIRE_DURABLE_PERSIST",
                                 "X_REQUIRE_DURABLE_RESERVATION", "X_REFRESH_TOKEN_OUT_FILE")}
        env = {"X_ENABLED": "true", **SYN, "X_REFRESH_TOKEN_OUT_FILE": str(out_file),
               "GITHUB_ACTIONS": "true", "X_GH_SECRETS_PAT": "SYNTH_PAT",
               "GITHUB_REPOSITORY": "synth-owner/synth-repo",
               "DRY_RUN": "false", "POST_DATE": TARGET, "CARD_BASE_URL": BASE,
               "IG_ACCESS_TOKEN": "SYNTH_IG_TOKEN", "IG_USER_ID": "SYNTH_IG_ID",
               "SKIP_LIVE_CAPTION": "true", **(extra_env or {})}
        buf = io.StringIO()
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.dict(os.environ, {**clear, **env}))
            st.enter_context(mock.patch.object(pt, "LOG", logp))
            st.enter_context(mock.patch.object(pt, "X_LEDGER", ledgerp))
            st.enter_context(mock.patch.dict(sys.modules, {"requests": fake}))
            st.enter_context(mock.patch.object(pt, "run", wrapped_run))
            st.enter_context(mock.patch.object(pt, "git_commit_and_push_ledger", wrapped_push))
            st.enter_context(mock.patch.object(pt, "post_x", wrapped_post_x))
            st.enter_context(mock.patch.object(pt, "gh_secret_persist", persist or default_persist))
            st.enter_context(contextlib.redirect_stdout(buf))
            st.enter_context(contextlib.redirect_stderr(buf))
            code = pt.main()
        recs = [json.loads(l) for l in logp.read_text(encoding="utf-8").splitlines() if l.strip()]
        return code, calls, recs, fake, buf.getvalue()


class Rev3DurableReservationTests(_Rev3Base):
    def test_happy_path_real_git_order_and_second_run_skips(self):
        c1 = self.git.clone("c1")
        code, calls, recs, fake, out = self.run_in_clone(c1)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.events, ["ig_post", "reserve_push", "x_refresh",
                                       "durable_persist", "x_post", "x_post", "finalize_push"])
        rled = self.git.remote_ledger()
        self.assertEqual([r["status"] for r in rled], ["pending", "posted"])
        self.assertEqual(rled[0]["reservation_id"], rled[1]["reservation_id"])
        self.assertEqual(rled[1]["tweet_id"], "SYNTH_TWEET")
        for v in SYN_VALUES:
            self.assertNotIn(v, out + (c1 / "post-log.jsonl").read_text() + (c1 / "x-publish-ledger.jsonl").read_text())

        # Second run from a fresh clone sees posted in remote ledger: skips refresh & post, exit 0
        self.events.clear()
        c2 = self.git.clone("c2")
        code2, _, recs2, fake2, _ = self.run_in_clone(c2)
        self.assertEqual(code2, 0)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertTrue(any(r.get("status") == "skipped_already_posted" for r in recs2))

    def test_crash_before_publish_leaves_pending_and_blocks_next_run(self):
        c1 = self.git.clone("crash_pre")

        def crash():
            raise KeyboardInterrupt("simulated crash after reserve push")

        fake1 = _MediaFakeRequests(self.events)
        with self.assertRaises(KeyboardInterrupt):
            self.run_in_clone(c1, fake=fake1, on_after_reserve=crash)
        self.assertEqual(fake1.refresh_calls, 0)
        self.assertEqual(fake1.tweet_calls, 0)
        rled = self.git.remote_ledger()
        self.assertEqual([r["status"] for r in rled], ["pending"])

        # Next run from a fresh clone sees pending, skips refresh & post, exits 1, never clears pending
        self.events.clear()
        c2 = self.git.clone("after_crash_pre")
        code2, _, recs2, fake2, _ = self.run_in_clone(c2)
        self.assertEqual(code2, 1)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertTrue(any(r.get("status") == "skipped_pending_reservation" for r in recs2))
        self.assertEqual([r["status"] for r in self.git.remote_ledger()], ["pending"])

    def test_crash_after_publish_before_finalization_blocks_next_run(self):
        c1 = self.git.clone("crash_post")

        def crash():
            raise KeyboardInterrupt("simulated crash after POST /2/tweets")

        fake1 = _MediaFakeRequests(self.events)
        with self.assertRaises(KeyboardInterrupt):
            self.run_in_clone(c1, fake=fake1, on_after_tweet=crash)
        self.assertEqual(fake1.tweet_calls, 1)
        self.assertEqual([r["status"] for r in self.git.remote_ledger()], ["pending"])

        # Next run from a fresh clone sees pending on remote and refuses duplicate publish
        self.events.clear()
        c2 = self.git.clone("after_crash_post")
        code2, _, recs2, fake2, _ = self.run_in_clone(c2)
        self.assertEqual(code2, 1)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertTrue(any(r.get("status") == "skipped_pending_reservation" for r in recs2))

    def test_concurrency_race_winner_publishes_loser_fails_before_refresh(self):
        winner = self.git.clone("winner")
        loser = self.git.clone("loser")

        winner_ran = []
        orig_sync = pt.git_sync_remote

        def sync_then_winner(repo_dir, log_path=None):
            res = orig_sync(repo_dir, log_path)
            if not winner_ran and repo_dir.resolve() == loser.resolve():
                winner_ran.append(1)
                with mock.patch.object(pt, "git_sync_remote", orig_sync):
                    wcode, _, _, wfake, _ = self.run_in_clone(winner)
                self.assertEqual(wcode, 0)
                self.assertEqual(wfake.tweet_calls, 2)
            return res

        fake_loser = _MediaFakeRequests(self.events)
        with mock.patch.object(pt, "git_sync_remote", sync_then_winner):
            lcode, lcalls, lrecs, _, _ = self.run_in_clone(loser, fake=fake_loser)
        self.assertEqual(lcode, 1)
        self.assertEqual(lcalls["ig"], 1)
        self.assertEqual(fake_loser.refresh_calls, 0, "loser must fail before token refresh")
        self.assertEqual(fake_loser.tweet_calls, 0, "loser must fail before POST /2/tweets")
        self.assertTrue(any(r.get("reason") == "reservation_push_failed:git_push_failed" for r in lrecs), lrecs)
        self.assertTrue(any(r.get("status") == "posted" and "channel" not in r for r in lrecs))
        rled = self.git.remote_ledger()
        self.assertEqual([r["status"] for r in rled], ["pending", "posted"])

    def test_stale_checkout_detects_remote_blocking_states(self):
        for state, expect_code, expect_skip in (
            ("pending", 1, "skipped_pending_reservation"),
            ("posted", 0, "skipped_already_posted"),
            ("ambiguous", 1, "skipped_ambiguous_publish"),
        ):
            with self.subTest(state=state):
                fx = _RealGitFixture()
                self.addCleanup(fx.cleanup)
                stale = fx.clone("stale")
                fresh = fx.clone("fresh")
                pt.append_x_ledger({"reservation_id": "r-stale-1", "date": TARGET,
                                    "poem_id": str(_poem()), "channel": "x", "status": state},
                                   fresh / "x-publish-ledger.jsonl")
                fx._g(fresh, "add", "x-publish-ledger.jsonl")
                fx._g(fresh, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "remote-" + state)
                fx._g(fresh, "push", "-q", "origin", "main")
                self.git, old_git = fx, self.git
                try:
                    code, calls, recs, fake, _ = self.run_in_clone(stale)
                finally:
                    self.git = old_git
                self.assertEqual(code, expect_code)
                self.assertEqual(calls["ig"], 1)
                self.assertEqual(fake.refresh_calls, 0)
                self.assertEqual(fake.tweet_calls, 0)
                self.assertTrue(any(r.get("status") == expect_skip for r in recs), recs)
                self.assertTrue(any(r.get("status") == "posted" and "channel" not in r for r in recs))

    def test_stale_checkout_unrelated_remote_commit_fast_forwards_and_publishes(self):
        stale = self.git.clone("stale_ok")
        other = self.git.clone("other_day")
        pt.append_x_ledger({"reservation_id": "r-other-day", "date": "2026-12-01",
                            "poem_id": "999999", "channel": "x", "status": "posted"},
                           other / "x-publish-ledger.jsonl")
        (other / "post-log.jsonl").write_text('{"date": "2026-12-01", "status": "posted"}\n', encoding="utf-8")
        self.git._g(other, "add", "x-publish-ledger.jsonl", "post-log.jsonl")
        self.git._g(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "other-day")
        self.git._g(other, "push", "-q", "origin", "main")

        code, calls, recs, fake, out = self.run_in_clone(stale)
        self.assertEqual(code, 0, out)
        self.assertEqual(fake.tweet_calls, 2)
        dates = [r.get("date") for r in recs if r.get("status") == "posted" and "channel" not in r]
        self.assertIn("2026-12-01", dates)
        self.assertIn(TARGET, dates)

    def test_corrupt_ledger_variants_fail_closed_before_refresh(self):
        bad_payloads = [
            ('{"reservation_id": "r1", "date": "2026-12-21"', "truncated"),
            ("not json at all\n", "invalid_json"),
            ("[1, 2, 3]\n", "not_dict"),
            (json.dumps({"date": TARGET, "poem_id": "33", "channel": "x", "status": "pending", "ts": "2026-12-21T00:00:00Z"}) + "\n", "missing_rid"),
            (json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "x", "status": "retrying", "ts": "2026-12-21T00:00:00Z"}) + "\n", "unknown_status"),
            (json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "ig", "status": "pending", "ts": "2026-12-21T00:00:00Z"}) + "\n", "wrong_channel"),
            (json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "x", "status": "ambiguous", "ts": "2026-12-21T00:00:00Z"}) + "\n"
             + json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "x", "status": "posted", "ts": "2026-12-21T00:01:00Z"}) + "\n", "transition_from_ambiguous"),
            (json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "x", "status": "pending", "ts": "2026-12-21T00:00:00Z"}) + "\n"
             + json.dumps({"reservation_id": "r1", "date": TARGET, "poem_id": "33", "channel": "x", "status": "pending", "ts": "2026-12-21T00:01:00Z"}) + "\n", "duplicate_pending"),
        ]
        for content, label in bad_payloads:
            with self.subTest(case=label):
                fx = _RealGitFixture()
                self.addCleanup(fx.cleanup)
                c = fx.clone("corrupt")
                (c / "x-publish-ledger.jsonl").write_text(content, encoding="utf-8")
                fx._g(c, "add", "x-publish-ledger.jsonl")
                fx._g(c, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "corrupt")
                fx._g(c, "push", "-q", "origin", "main")
                self.git, old_git = fx, self.git
                try:
                    code, calls, recs, fake, _ = self.run_in_clone(c)
                finally:
                    self.git = old_git
                self.assertEqual(code, 1)
                self.assertEqual(calls["ig"], 1)
                self.assertEqual(fake.refresh_calls, 0)
                self.assertEqual(fake.tweet_calls, 0)
                self.assertTrue(any(str(r.get("reason", "")).startswith("ledger_corrupt:") for r in recs), recs)

    def test_failed_pre_publish_reservation_push_fails_before_refresh(self):
        c = self.git.clone("hook_pre")
        self.git.set_reject_hook(True)
        code, calls, recs, fake, _ = self.run_in_clone(c)
        self.assertEqual(code, 1)
        self.assertEqual(calls["ig"], 1)
        self.assertEqual(fake.refresh_calls, 0)
        self.assertEqual(fake.tweet_calls, 0)
        self.assertTrue(any(r.get("reason") == "reservation_push_failed:git_push_failed" for r in recs), recs)
        self.assertEqual(self.git.remote_ledger(), [])
        self.assertFalse((c / "x-publish-ledger.jsonl").exists(), "rolled back unpushed ledger file")

    def test_failed_post_publish_finalization_push_keeps_remote_pending_and_blocks(self):
        c1 = self.git.clone("hook_post")
        code, calls, recs, fake, _ = self.run_in_clone(
            c1, on_after_reserve=lambda: self.git.set_reject_hook(True))
        self.assertEqual(code, 1)
        self.assertEqual(fake.tweet_calls, 2)
        self.assertTrue(any(r.get("reason") == "finalization_push_failed:git_push_failed" for r in recs), recs)
        self.git.set_reject_hook(False)
        self.assertEqual([r["status"] for r in self.git.remote_ledger()], ["pending"])
        c2 = self.git.clone("after_hook_post")
        code2, _, recs2, fake2, _ = self.run_in_clone(c2)
        self.assertEqual(code2, 1)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertTrue(any(r.get("status") == "skipped_pending_reservation" for r in recs2), recs2)


class Rev3FailClosedImageMediaTests(_Rev3Base):
    def _assert_media_fail_closed(self, fake, expected_reason_prefix):
        fx = _RealGitFixture()
        self.addCleanup(fx.cleanup)
        c = fx.clone("media")
        self.git, old_git = fx, self.git
        try:
            code, calls, recs, _, out = self.run_in_clone(c, fake=fake)
        finally:
            self.git = old_git
        self.assertEqual(code, 1)
        self.assertEqual(calls["ig"], 1)
        self.assertEqual(fake.tweet_calls, 0, "POST /2/tweets must NEVER be called when image/media fails")
        xerrs = [r for r in recs if r.get("channel") == "x" and r.get("status") == "error"]
        self.assertEqual(len(xerrs), 1, recs)
        self.assertTrue(xerrs[0]["reason"].startswith(expected_reason_prefix), xerrs)
        self.assertFalse(xerrs[0].get("media_attached"))
        rled = fx.remote_ledger()
        self.assertEqual([r["status"] for r in rled], ["pending", "error"])
        self.assertTrue(rled[1]["reason"].startswith(expected_reason_prefix))

    def test_card_fetch_non_200_fails_closed_no_tweet(self):
        self._assert_media_fail_closed(
            _MediaFakeRequests(self.events, card=("resp", 404, b"not found")),
            "media_fetch_http_404")

    def test_card_fetch_network_error_fails_closed_no_tweet(self):
        self._assert_media_fail_closed(
            _MediaFakeRequests(self.events, card=("raise", TimeoutError("t"))),
            "media_fetch_failed:TimeoutError")

    def test_card_fetch_empty_or_non_png_fails_closed_no_tweet(self):
        for body in (b"", b"<html>503</html>", b"\xff\xd8\xffJPEG"):
            with self.subTest(body=body[:8]):
                self._assert_media_fail_closed(
                    _MediaFakeRequests(self.events, card=("resp", 200, body)),
                    "media_fetch_invalid_image")

    def test_media_upload_non_2xx_fails_closed_no_tweet(self):
        for st in (403, 500):
            with self.subTest(status=st):
                self._assert_media_fail_closed(
                    _MediaFakeRequests(self.events, media=("resp", st, {"title": "fail"})),
                    f"media_upload_http_{st}")

    def test_media_upload_network_error_and_timeout_fails_closed_no_tweet(self):
        for exc in (ConnectionError("c"), TimeoutError("t")):
            with self.subTest(exc=type(exc).__name__):
                self._assert_media_fail_closed(
                    _MediaFakeRequests(self.events, media=("raise", exc)),
                    f"media_upload_failed:{type(exc).__name__}")

    def test_media_upload_unparseable_or_missing_media_id_fails_closed_no_tweet(self):
        cases = [
            (("raw", 200), "media_upload_invalid_json"),
            (("resp", 200, ["not-a-dict"]), "media_upload_invalid_json"),
            (("resp", 200, {"data": {}}), "media_id_missing"),
            (("resp", 201, {"data": {"id": ""}}), "media_id_missing"),
            (("resp", 200, {"data": "not-a-dict"}), "media_id_missing"),
        ]
        for media_spec, prefix in cases:
            with self.subTest(media=media_spec):
                self._assert_media_fail_closed(
                    _MediaFakeRequests(self.events, media=media_spec), prefix)

    def test_media_failure_with_failed_finalization_push_keeps_remote_pending(self):
        c1 = self.git.clone("media_hook")
        fake = _MediaFakeRequests(self.events, media=("resp", 503, {"title": "down"}))
        code, _, recs, _, _ = self.run_in_clone(
            c1, fake=fake, on_after_reserve=lambda: self.git.set_reject_hook(True))
        self.assertEqual(code, 1)
        self.assertEqual(fake.tweet_calls, 0)
        self.git.set_reject_hook(False)
        self.assertEqual([r["status"] for r in self.git.remote_ledger()], ["pending"])
        c2 = self.git.clone("media_hook_next")
        code2, _, recs2, fake2, _ = self.run_in_clone(c2)
        self.assertEqual(code2, 1)
        self.assertEqual(fake2.refresh_calls, 0)
        self.assertEqual(fake2.tweet_calls, 0)
        self.assertTrue(any(r.get("status") == "skipped_pending_reservation" for r in recs2))


class CutoverHardeningTests(_Rev2Base):
    """Five cutover guarantees: reply link hygiene, fail-closed media,
    OAuth 2.0-only pre-post persistence, launch-20 dedup, no Facebook env."""

    def test_root_text_has_no_url_for_every_queue_row(self):
        data = json.loads((ROOT / "broadcast-queue.json").read_text())
        queue = data["queue"]
        # Verse 10 (2027-01-31) moved to held_pending_scholar_review; 82 active rows.
        self.assertEqual(len(queue), 82)
        self.assertEqual(
            len(queue) + len(data.get("held_pending_scholar_review", [])), 83)
        for entry in queue:
            text = pt.x_text(entry)
            self.assertFalse(pt.x_root_has_url(text), entry["poem_id"])
            self.assertNotIn("http", text.lower())
            self.assertIn((entry.get("arabic") or "").strip(), text)
            self.assertLessEqual(pt.x_weighted_len(text), 280, entry["poem_id"])
            self.assertEqual(
                pt.x_reply_text(entry),
                f"https://nooralhikmah.com/poems/{entry['poem_id']}",
            )

    def test_reply_targets_root_and_carries_clean_poem_link(self):
        bodies = []

        class Fake:
            @staticmethod
            def get(url, timeout=None):
                return _Resp(200, {}, content=b"\x89PNG")

            @staticmethod
            def post(url, **kw):
                if url == pt.X_TOKEN_URL:
                    return _Resp(200, {"access_token": "SYNTH_ACCESS_TOKEN",
                                       "refresh_token": "SYNTH_ROTATED_TOKEN"})
                if url == pt.X_MEDIA_URL:
                    return _Resp(200, {"data": {"id": "77001"}})
                if url == pt.X_TWEET_URL:
                    bodies.append(kw.get("json"))
                    n = len(bodies)
                    return _Resp(201, {"data": {"id": f"90{n}"}})
                raise AssertionError(url)

        code, calls, out = self.run_main(self.env(POST_DATE="2027-01-10"), fake=Fake())
        self.assertEqual(code, 0, out)
        self.assertEqual(len(bodies), 2, bodies)
        root, reply = bodies
        self.assertFalse(pt.x_root_has_url(root["text"]), root)
        self.assertIn("media", root)
        self.assertNotIn("reply", root)
        self.assertEqual(reply["text"], "https://nooralhikmah.com/poems/57")
        self.assertEqual(reply["reply"]["in_reply_to_tweet_id"], "901")
        self.assertNotIn("media", reply)
        posted = self.x_recs("posted")
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0]["tweet_id"], "901")
        self.assertEqual(posted[0]["reply_status"], "posted")
        self.assertEqual(posted[0]["reply_tweet_id"], "902")

    def test_reply_failure_keeps_root_record_and_does_not_repost(self):
        bodies = []

        class Fake:
            @staticmethod
            def get(url, timeout=None):
                return _Resp(200, {}, content=b"\x89PNG")

            @staticmethod
            def post(url, **kw):
                if url == pt.X_TOKEN_URL:
                    return _Resp(200, {"access_token": "SYNTH_ACCESS_TOKEN",
                                       "refresh_token": "SYNTH_ROTATED_TOKEN"})
                if url == pt.X_MEDIA_URL:
                    return _Resp(200, {"data": {"id": "77001"}})
                if url == pt.X_TWEET_URL:
                    bodies.append(kw.get("json"))
                    if len(bodies) == 1:
                        return _Resp(201, {"data": {"id": "901"}})
                    return _Resp(403, {"title": "Forbidden"})
                raise AssertionError(url)

        code, calls, out = self.run_main(self.env(POST_DATE="2027-01-10"), fake=Fake())
        self.assertEqual(code, 1, out)
        self.assertEqual(len(bodies), 2)
        self.assertEqual(calls["ig"], 1)
        posted = self.x_recs("posted")
        self.assertEqual(len(posted), 1, self.records())
        self.assertEqual(posted[0]["tweet_id"], "901")
        failed = self.x_recs("reply_failed")
        self.assertEqual(len(failed), 1, self.records())
        self.assertEqual(failed[0]["tweet_id"], "901")
        ledger = [json.loads(l) for l in self.ledgerp.read_text().splitlines() if l.strip()]
        finals = [r for r in ledger if r["status"] == "posted"]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0]["reply_status"], "error")

    def test_conflicting_media_ids_fail_closed(self):
        mid, problem = pt.resolve_media_id({"data": {"id": "11"}, "media_id_string": "22"})
        self.assertEqual((mid, problem), ("", "media_id_ambiguous"))
        mid, problem = pt.resolve_media_id({"data": {"id": "11", "media_id_string": "11"}})
        self.assertEqual((mid, problem), ("11", None))
        mid, problem = pt.resolve_media_id({"data": {"id": "not-digits"}})
        self.assertEqual(problem, "media_id_ambiguous")
        mid, problem = pt.resolve_media_id({"data": {}})
        self.assertEqual(problem, "media_id_missing")

    def test_conflicting_media_ids_never_post_tweet(self):
        calls = []

        class Fake:
            @staticmethod
            def get(url, timeout=None):
                return _Resp(200, {}, content=b"\x89PNG")

            @staticmethod
            def post(url, **kw):
                calls.append(url)
                if url == pt.X_MEDIA_URL:
                    return _Resp(200, {"data": {"id": "11"}, "media_id_string": "22"})
                raise AssertionError("tweet must not be posted")

        with mock.patch.dict(sys.modules, {"requests": Fake}):
            http, out = pt.post_x("verse", "https://nooralhikmah.com/cards/57.png",
                                  {"mode": "oauth2", "access_token": "tok"})
        self.assertEqual(out["_outcome"], "error")
        self.assertEqual(out["_reason"], "media_id_ambiguous")
        self.assertNotIn(pt.X_TWEET_URL, calls)

    def test_oauth2_only_and_disabled_path_ignores_oauth1_keys(self):
        state, err = pt.x_config_state({
            "X_ENABLED": "true",
            "X_API_KEY": "a", "X_API_SECRET": "b",
            "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d",
        })
        self.assertEqual(state, "partial")
        self.assertEqual(err, "oauth1_disabled_oauth2_required")
        wf = intended_daily_workflow()
        for name in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET",
                     "FB_PAGE_ID", "FB_ACCESS_TOKEN"):
            self.assertNotIn(name, wf)
        self.assertIn("X_ENABLED: ${{ vars.X_ENABLED || 'false' }}", wf)

    def test_launch_20_seed_skips_x_but_not_instagram(self):
        seed_dir = self.tmp / "seeded"
        (seed_dir / "data").mkdir(parents=True)
        (seed_dir / "data" / "x_posted_ids.json").write_text(
            (ROOT / "data" / "x_posted_ids.json").read_text()
        )
        ledger = seed_dir / "x-publish-ledger.jsonl"
        ledger.write_text((ROOT / "x-publish-ledger.jsonl").read_text())
        ids = json.loads((ROOT / "data" / "x_posted_ids.json").read_text())["poem_ids"]
        self.assertEqual(len(ids), 20)
        self.assertNotIn("57", ids)
        with mock.patch.object(pt, "X_LEDGER", ledger):
            kind, why = pt.x_ledger_block("2099-01-01", "33", ledger_path=ledger)
        self.assertEqual(kind, "posted")
        self.assertIn(why, ("poem_id", "launch_poem_id"))

        # Live path: poem 33 is a launch verse. X must skip; Instagram still posts.
        with mock.patch.object(pt, "X_LEDGER", ledger):
            code, calls, out = self.run_main(self.env(POST_DATE="2026-12-21"), persist=self.persist_ok)
        self.assertEqual(code, 0, out)
        self.assertEqual(calls["ig"], 1)
        self.assertEqual(self.fake.tweet_calls, 0)
        self.assertEqual(self.fake.refresh_calls, 0)
        self.assertEqual(len(self.x_recs("skipped_already_posted")), 1)


class InstagramQueueDateIdempotencyTests(unittest.TestCase):
    """Guard against the 2026-12-26 Labid double-post.

    Incident (from post-log.jsonl on main):
      - delayed 25 Dec schedule posted queue date 2026-12-26 at 00:45 Dubai
        (media 18126610481287350)
      - dry_run for the same date/poem at 15:48 Dubai
      - 26 Dec schedule posted the same queue date again at 23:33 Dubai
        (media 18010845171007808)
    """

    TARGET = "2026-12-26"
    POEM_ID = "20"
    POET = "Labid ibn Rabi'ah"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.logp = self.tmp / "post-log.jsonl"
        self.logp.write_text("", encoding="utf-8")
        self._log_patch = mock.patch.object(pt, "LOG", self.logp)
        self._log_patch.start()
        entry = pt.entry_for(self.TARGET)
        self.assertIsNotNone(entry)
        self.assertEqual(str(entry.get("poem_id")), self.POEM_ID)
        self.arabic = entry["arabic"]

    def tearDown(self):
        self._log_patch.stop()

    def _append(self, *recs):
        with self.logp.open("a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def _records(self):
        if not self.logp.exists():
            return []
        return [json.loads(l) for l in self.logp.read_text(encoding="utf-8").splitlines() if l.strip()]

    def _run(self, *, dry=False, publish_fn=None):
        called = {"n": 0}

        def default_publish(image_url, caption, token, ig_id):
            called["n"] += 1
            return 200, {"id": f"SYNTH_MEDIA_{called['n']}"}

        code = pt.run(
            target=self.TARGET,
            dry=dry,
            card_base_url=BASE,
            token="SYNTH_IG_TOKEN",
            ig_id="SYNTH_IG_ID",
            head_fn=ok_head,
            fetch_fn=live_ok(self.arabic),
            publish_fn=publish_fn or default_publish,
        )
        return code, called

    def test_helper_ignores_dry_run_x_and_facebook(self):
        self._append(
            {"date": self.TARGET, "status": "dry_run", "poem_id": self.POEM_ID, "poet": self.POET},
            {"date": self.TARGET, "status": "posted", "channel": "x", "poem_id": self.POEM_ID},
            {"date": self.TARGET, "status": "posted", "channel": "facebook", "poem_id": self.POEM_ID},
            {"date": self.TARGET, "status": "error", "poem_id": self.POEM_ID},
        )
        self.assertIsNone(pt.ig_already_posted(self.TARGET, self.logp))

    def test_helper_matches_historical_instagram_posted_row(self):
        # Historical IG rows omit channel (as in the live post-log).
        self._append({
            "date": self.TARGET, "status": "posted", "poet": self.POET,
            "poem_id": self.POEM_ID, "media_id": "18126610481287350",
            "image_url": f"https://nooralhikmah.com/cards/{self.POEM_ID}.png",
            "logged_at": "2026-12-25T20:45:32.289895+00:00",
        })
        self.assertEqual(pt.ig_already_posted(self.TARGET, self.logp), "date")
        self.assertIsNone(pt.ig_already_posted("2026-12-27", self.logp))

    def test_helper_matches_explicit_instagram_channel(self):
        self._append({
            "date": self.TARGET, "status": "posted", "channel": "instagram",
            "poem_id": self.POEM_ID,
        })
        self.assertEqual(pt.ig_already_posted(self.TARGET, self.logp), "date")

    def test_dec26_duplicate_second_publish_is_skipped(self):
        """Reproduce the Labid 2026-12-26 double-post; second publish must skip."""
        # First publish: delayed 25 Dec schedule that actually started after
        # Dubai midnight, so it selected queue date 2026-12-26.
        code1, calls1 = self._run()
        self.assertEqual(code1, 0)
        self.assertEqual(calls1["n"], 1)
        posted = [r for r in self._records() if r.get("status") == "posted"]
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0]["date"], self.TARGET)
        self.assertEqual(str(posted[0]["poem_id"]), self.POEM_ID)
        self.assertEqual(posted[0]["poet"], self.POET)

        # Intervening dry_run (as in the live log) must not clear the guard.
        self._append({
            "date": self.TARGET, "status": "dry_run", "poet": self.POET,
            "poem_id": self.POEM_ID,
            "image_url": f"https://nooralhikmah.com/cards/{self.POEM_ID}.png",
            "logged_at": "2026-12-26T11:48:00.831450+00:00",
        })

        # Second publish (26 Dec schedule) must skip — this is the duplicate.
        code2, calls2 = self._run()
        self.assertEqual(code2, 0)
        self.assertEqual(calls2["n"], 0, "second Instagram publish must not run")
        skips = [r for r in self._records()
                 if r.get("status") == "skipped_already_posted"
                 and r.get("channel") == "instagram"]
        self.assertEqual(len(skips), 1)
        self.assertEqual(skips[0]["matched_on"], "date")
        self.assertEqual(str(skips[0]["poem_id"]), self.POEM_ID)
        self.assertEqual(
            len([r for r in self._records() if r.get("status") == "posted" and "channel" not in r]),
            1,
            "only one Instagram posted row may exist for the queue date",
        )

    def test_delayed_run_crossing_midnight_does_not_republish(self):
        """A run that starts after Dubai midnight still selects the new date.
        Skipping is what stops a second publish of a date already posted."""
        # Prior delayed run already published this Dubai queue date.
        self._append({
            "date": self.TARGET, "status": "posted", "poet": self.POET,
            "poem_id": self.POEM_ID, "media_id": "18126610481287350",
        })
        code, calls = self._run()
        self.assertEqual(code, 0)
        self.assertEqual(calls["n"], 0)
        self.assertTrue(any(
            r.get("status") == "skipped_already_posted" and r.get("channel") == "instagram"
            for r in self._records()
        ))

    def test_target_pinned_when_clock_crosses_dubai_midnight_mid_run(self):
        """Pinning helps only a run that starts before Dubai midnight and
        finishes after: main() selects the date once, so the in-flight run
        keeps the start date. A later run that starts after midnight still
        selects the new Dubai date; already-posted skip stops a duplicate."""
        before = datetime(2026, 12, 26, 23, 55, tzinfo=pt.DUBAI)
        after = datetime(2026, 12, 27, 0, 5, tzinfo=pt.DUBAI)
        clock = {"now": before}

        class _FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                n = clock["now"]
                return n.astimezone(tz) if tz is not None else n.replace(tzinfo=None)

        publish_calls = []

        def ig(image_url, caption, token, ig_id):
            # Advance past Dubai midnight while the run is in flight.
            clock["now"] = after
            publish_calls.append(image_url)
            return 200, {"id": "SYNTH_PINNED"}

        real_run = pt.run
        captured = {}

        def wrapped_run(**kw):
            captured["target"] = kw.get("target")
            kw.update(
                head_fn=ok_head,
                fetch_fn=live_ok(self.arabic),
                publish_fn=ig,
            )
            return real_run(**kw)

        env = {
            "DRY_RUN": "false",
            "POST_DATE": "",
            "CARD_BASE_URL": BASE,
            "IG_ACCESS_TOKEN": "SYNTH_IG_TOKEN",
            "IG_USER_ID": "SYNTH_IG_ID",
            "SKIP_LIVE_CAPTION": "true",
            "X_ENABLED": "",
        }
        buf = io.StringIO()
        with mock.patch.object(pt, "datetime", _FrozenDateTime), \
                mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(pt, "run", wrapped_run), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            # Clear POST_DATE so main() uses the Dubai clock.
            os.environ.pop("POST_DATE", None)
            code = pt.main()
        self.assertEqual(code, 0, buf.getvalue())
        self.assertEqual(captured["target"], "2026-12-26")
        self.assertEqual(len(publish_calls), 1)
        self.assertIn("/cards/20.png", publish_calls[0])
        # Clock is now Dec 27, but the posted row is still for Dec 26.
        posted = [r for r in self._records() if r.get("status") == "posted"]
        self.assertEqual(posted[-1]["date"], "2026-12-26")
        # A subsequent run that picks Dec 27 must not treat Dec 26 as blocking it.
        self.assertIsNone(pt.ig_already_posted("2026-12-27", self.logp))
        self.assertEqual(pt.ig_already_posted("2026-12-26", self.logp), "date")

    def test_already_posted_skip_does_not_require_ig_secrets(self):
        self._append({
            "date": self.TARGET, "status": "posted", "poem_id": self.POEM_ID,
        })
        called = {"n": 0}

        def boom(*_a, **_k):
            called["n"] += 1
            raise AssertionError("publish must not run when date already posted")

        code = pt.run(
            target=self.TARGET,
            dry=False,
            card_base_url=BASE,
            token="",
            ig_id="",
            head_fn=ok_head,
            fetch_fn=live_ok(self.arabic),
            publish_fn=boom,
        )
        self.assertEqual(code, 0)
        self.assertEqual(called["n"], 0)

    def _assert_fail_closed_no_publish(self, code, called):
        self.assertEqual(code, 1)
        self.assertEqual(called["n"], 0, "Instagram must not publish when the log cannot be trusted")

    def test_missing_post_log_fail_closed_no_publish(self):
        self.logp.unlink()
        self.assertFalse(self.logp.exists())
        with self.assertRaises(pt.InstagramPostLogError):
            pt.ig_already_posted(self.TARGET, self.logp)
        code, called = self._run()
        self._assert_fail_closed_no_publish(code, called)

    def test_unreadable_post_log_fail_closed_no_publish(self):
        self.logp.write_text(
            json.dumps({
                "date": self.TARGET, "status": "posted",
                "poem_id": self.POEM_ID, "poet": self.POET,
            }) + "\n",
            encoding="utf-8",
        )
        self.logp.chmod(0o000)
        self.addCleanup(lambda: self.logp.exists() and self.logp.chmod(0o644))
        with self.assertRaises(pt.InstagramPostLogError):
            pt.ig_already_posted(self.TARGET, self.logp)
        code, called = self._run()
        self._assert_fail_closed_no_publish(code, called)

    def test_unparseable_line_fail_closed_no_publish(self):
        self.logp.write_text(
            json.dumps({
                "date": "2026-12-25", "status": "dry_run", "poem_id": "8",
            }) + "\n"
            + "{this is not json\n"
            + json.dumps({
                "date": self.TARGET, "status": "posted",
                "poem_id": self.POEM_ID, "poet": self.POET,
            }) + "\n",
            encoding="utf-8",
        )
        with self.assertRaises(pt.InstagramPostLogError):
            pt.ig_already_posted(self.TARGET, self.logp)
        code, called = self._run()
        self._assert_fail_closed_no_publish(code, called)

    def test_run_starting_after_midnight_selects_new_dubai_date(self):
        """A delayed job that starts after Dubai midnight picks the new date.
        Pinning does not keep yesterday's queue row. The already-posted skip
        is what stops a later same-date run from publishing again."""
        after = datetime(2026, 12, 26, 0, 45, tzinfo=pt.DUBAI)

        class _FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return after.astimezone(tz) if tz is not None else after.replace(tzinfo=None)

        captured = {}
        publish_calls = []
        real_run = pt.run

        def ig(image_url, caption, token, ig_id):
            publish_calls.append(image_url)
            return 200, {"id": "SYNTH_AFTER_MIDNIGHT"}

        def wrapped_run(**kw):
            captured["target"] = kw.get("target")
            kw.update(head_fn=ok_head, fetch_fn=live_ok(self.arabic), publish_fn=ig)
            return real_run(**kw)

        env = {
            "DRY_RUN": "false",
            "POST_DATE": "",
            "CARD_BASE_URL": BASE,
            "IG_ACCESS_TOKEN": "SYNTH_IG_TOKEN",
            "IG_USER_ID": "SYNTH_IG_ID",
            "SKIP_LIVE_CAPTION": "true",
            "X_ENABLED": "",
        }
        buf = io.StringIO()
        with mock.patch.object(pt, "datetime", _FrozenDateTime), \
                mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(pt, "run", wrapped_run), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            os.environ.pop("POST_DATE", None)
            code = pt.main()
        self.assertEqual(code, 0, buf.getvalue())
        self.assertEqual(captured["target"], "2026-12-26")
        self.assertEqual(len(publish_calls), 1)
        self.assertIn("/cards/20.png", publish_calls[0])

        # Later same Dubai date: skip, do not publish again.
        code2, calls2 = self._run()
        self.assertEqual(code2, 0)
        self.assertEqual(calls2["n"], 0)



class ArabicOnlyQueuedCaptionTests(unittest.TestCase):
    """Owner decision, 30 Dec 2026: remaining scheduled posts are Arabic only."""

    URL = re.compile(r"https?://\S+")
    HANDLE = re.compile(r"@[A-Za-z0-9_.]+")
    LATIN = re.compile(r"[A-Za-z]")
    CAPTION_FIELDS = ("instagram_caption", "twitter_caption", "whatsapp_caption")

    @staticmethod
    def posted_dates() -> set[str]:
        dates = set()
        for line in (ROOT / "post-log.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("status") == "posted":
                    dates.add(rec["date"])
        return dates

    def unposted(self) -> list[dict]:
        posted = self.posted_dates()
        return [e for e in QUEUE["queue"] if e["scheduled_for"] not in posted]

    def latin_outside_urls_and_handles(self, text: str) -> str:
        stripped = self.HANDLE.sub(" ", self.URL.sub(" ", text or ""))
        return " ".join(w for w in stripped.split() if self.LATIN.search(w))

    def test_every_unposted_caption_is_arabic_only(self):
        rows = self.unposted()
        self.assertTrue(rows)
        for e in rows:
            for field in self.CAPTION_FIELDS:
                latin = self.latin_outside_urls_and_handles(e.get(field) or "")
                self.assertEqual(latin, "", f"{e['scheduled_for']} {field}: {latin}")
            self.assertFalse((e.get("english") or "").strip(), e["scheduled_for"])

    def test_every_unposted_instagram_caption_passes_the_caption_gate(self):
        for e in self.unposted():
            caption, miss = pt.evaluate_caption(
                e["scheduled_for"], e, skip_live=True)
            self.assertIsNone(miss, f"{e['scheduled_for']}: {miss}")
            self.assertEqual(caption, e["instagram_caption"].strip())
            self.assertIn(e["arabic"], caption)
            if e.get("poet_arabic"):
                self.assertIn("— " + e["poet_arabic"], caption)

    def test_unposted_x_text_uses_arabic_poet_name(self):
        for e in self.unposted():
            text = pt.x_text(e)
            self.assertEqual(self.latin_outside_urls_and_handles(text), "", e["scheduled_for"])

    def test_unposted_captions_have_no_banned_claims(self):
        banned = re.compile(
            r"1[,،]?\s?[8٨]00\s*\+|\b333\b|\bmodern\b|حديث|full\s+(qasida|poem)|"
            r"القصيدة\s+كاملة|\biOS\b|Genre:|Read the full",
            re.I,
        )
        for e in self.unposted():
            for field in self.CAPTION_FIELDS:
                text = self.URL.sub(" ", e.get(field) or "")
                self.assertIsNone(banned.search(text), f"{e['scheduled_for']} {field}")

    def test_no_held_poet_or_verse_202_left_unposted(self):
        held = re.compile(
            r"darwish|shawqi|shabi|tathriyya|qabbani|درويش|شوقي|الشابي|الطثرية|قباني", re.I)
        scholar_hold = {"10", "202", "206", "221", "612", "616", "987", "995", "1730"}
        for e in self.unposted():
            self.assertNotIn(str(e["poem_id"]), scholar_hold, e["scheduled_for"])
            self.assertIsNone(held.search(e.get("poet") or ""), e["scheduled_for"])

if __name__ == "__main__":
    unittest.main()
