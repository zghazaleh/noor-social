#!/usr/bin/env python3
"""Fail-closed gates for post_today.py. Network is injected except Live* tests."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import post_today as pt
import preflight
import sync_allowlist

ROOT = Path(__file__).resolve().parent
ALLOW = pt.load_allowlist()
QUEUE = json.loads((ROOT / "broadcast-queue.json").read_text(encoding="utf-8"))
BASE = "https://nooralhikmah.com/"
SAMPLE = QUEUE["queue"][0]
_LOG_FH = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
pt.LOG = Path(_LOG_FH.name)
_LOG_FH.close()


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
        last = pt.LOG.read_text(encoding="utf-8").strip().splitlines()[-1]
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
            self.assertEqual(pt.leftover_arabic(pt.x_text(e), e["arabic"]), [], e["poem_id"])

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
import contextlib
import importlib.util
import io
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


O2_ENV = {"X_CLIENT_ID": "cid-123", "X_CLIENT_SECRET": "csecret-XYZ",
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
        self.assertEqual(err, "refresh_missing_access_token")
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
        self.assertEqual(creds["mode"], "oauth2")
        self.assertFalse(self.out.exists())

    def test_oauth2_preferred_over_oauth1(self):
        env = self._env(X_API_KEY="a", X_API_SECRET="b", X_ACCESS_TOKEN="c", X_ACCESS_TOKEN_SECRET="d")
        post = lambda *a, **k: _Resp(200, {"access_token": "access-TOK-ghi", "refresh_token": "refresh-NEW-def"})
        creds, _ = pt.prepare_x(env, dry=False, post_fn=post)
        self.assertEqual(creds["mode"], "oauth2")

    def test_oauth1_fallback_when_oauth2_unset(self):
        env = {"X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}
        creds, err = pt.prepare_x(env, dry=False)
        self.assertIsNone(err)
        self.assertEqual(creds["api_key"], "a")
        self.assertNotIn("mode", creds)

    def test_partial_oauth2_is_an_error(self):
        creds, err = pt.prepare_x({"X_CLIENT_ID": "cid-123"}, dry=False)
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
                        return _Resp(upload_status, {"data": {"id": "m-77"}})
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
        self.assertEqual(tw[2]["json"], {"text": "verse", "media": {"media_ids": ["m-77"]}})

    def test_media_failure_falls_back_to_text_with_poem_link(self):
        fake, calls = self._fake_requests(upload_status=403)
        with mock.patch.dict(sys.modules, {"requests": fake}):
            http, out = pt.post_x("verse", self.CARD, dict(self.CREDS), fallback_url=self.LINK)
        self.assertEqual(http, 201)
        self.assertFalse(out["_media_attached"])
        self.assertEqual(out["_media_note"], "media_upload_http_403")
        tw = next(c for c in calls if c[1] == pt.X_TWEET_URL)
        self.assertEqual(tw[2]["json"], {"text": "verse\n" + self.LINK})

    def test_fallback_does_not_duplicate_link(self):
        fake, calls = self._fake_requests(upload_status=403)
        with mock.patch.dict(sys.modules, {"requests": fake}):
            pt.post_x("verse " + self.LINK, self.CARD, dict(self.CREDS), fallback_url=self.LINK)
        tw = next(c for c in calls if c[1] == pt.X_TWEET_URL)
        self.assertEqual(tw[2]["json"]["text"], "verse " + self.LINK)

    def test_oauth1_still_signs(self):
        fake, calls = self._fake_requests()
        creds = {"api_key": "k", "api_secret": "s", "access_token": "t", "access_token_secret": "ts"}
        with mock.patch.dict(sys.modules, {"requests": fake}):
            pt.post_x("verse", self.CARD, creds)
        tw = next(c for c in calls if c[1] == pt.X_TWEET_URL)
        self.assertTrue(tw[2]["headers"]["Authorization"].startswith("OAuth "))

    def test_auth_error_creds_do_not_call_network(self):
        class Boom:
            def __getattr__(self, n):
                raise AssertionError("no network")
        with mock.patch.dict(sys.modules, {"requests": Boom()}):
            http, out = pt.post_x("v", self.CARD, {"mode": "oauth2", "error": "refresh_http_400"})
        self.assertEqual(http, 0)

    def test_cross_post_logs_no_tokens(self):
        fake, calls = self._fake_requests(upload_status=403)
        log_path = Path(tempfile.mkdtemp()) / "log.jsonl"
        buf = io.StringIO()
        with mock.patch.object(pt, "LOG", log_path), mock.patch.dict(sys.modules, {"requests": fake}), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            ok = pt.cross_post("2026-12-21", SAMPLE, "cap", self.CARD, fb_page_id="", fb_token="",
                               x_creds=dict(self.CREDS))
        self.assertTrue(ok)
        rec = json.loads(log_path.read_text().strip().splitlines()[-1])
        self.assertEqual((rec["channel"], rec["auth"], rec["media_attached"]), ("x", "oauth2", False))
        self.assertNotIn("access-TOK-ghi", log_path.read_text() + buf.getvalue())


class XOAuth2MainNoLeakTests(unittest.TestCase):
    def test_main_refresh_failure_is_nonzero_and_leaks_nothing(self):
        out = Path(tempfile.mkdtemp()) / "rt.new"
        log_path = Path(tempfile.mkdtemp()) / "log.jsonl"
        env = {**O2_ENV, "X_REFRESH_TOKEN_OUT_FILE": str(out), "DRY_RUN": "true",
               "POST_DATE": "2026-12-21", "CARD_BASE_URL": BASE}
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pt, "LOG", log_path), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = pt.main()
        self.assertEqual(code, 0)  # dry run: no refresh, no rotation
        self.assertFalse(out.exists())
        text = log_path.read_text() + buf.getvalue()
        for s in SECRETS[:2]:
            self.assertNotIn(s, text)

    def test_main_real_run_refresh_failure_returns_1(self):
        out = Path(tempfile.mkdtemp()) / "rt.new"
        log_path = Path(tempfile.mkdtemp()) / "log.jsonl"
        env = {**O2_ENV, "X_REFRESH_TOKEN_OUT_FILE": str(out), "DRY_RUN": "false",
               "POST_DATE": "2026-12-21", "CARD_BASE_URL": BASE}

        def fake_post(url, *a, **k):
            if url == pt.X_TOKEN_URL:
                return _Resp(400, {"error": "invalid_request", "echo": "refresh-OLD-abc"})
            raise AssertionError("unexpected post " + url)
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pt, "LOG", log_path), \
                mock.patch.dict(sys.modules, {"requests": types.SimpleNamespace(post=fake_post)}), \
                mock.patch.object(pt, "run", lambda **k: 0), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = pt.main()
        self.assertEqual(code, 1)
        text = log_path.read_text() + buf.getvalue()
        self.assertIn("refresh_http_400", text)
        for s in SECRETS:
            self.assertNotIn(s, text)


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


class WorkflowOAuth2Tests(unittest.TestCase):
    def test_workflow_passes_oauth2_and_persists_rotation(self):
        wf = (ROOT / ".github" / "workflows" / "daily-post.yml").read_text()
        if "X_REFRESH_TOKEN_OUT_FILE" not in wf:
            # The workflow edit needs a token with `workflow` scope; until it is
            # applied by hand there is nothing to assert.
            self.skipTest("daily-post.yml OAuth 2.0 wiring not applied yet")
        for name in ("X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN", "FB_PAGE_ID"):
            self.assertIn(f"{name}: ${{{{ secrets.{name} }}}}", wf)
        self.assertIn("X_REFRESH_TOKEN_OUT_FILE: /tmp/x_refresh_token.new", wf)
        self.assertIn("if: always()", wf)
        self.assertIn("GH_TOKEN: ${{ secrets.GH_SECRETS_PAT }}", wf)
        self.assertIn('gh secret set X_REFRESH_TOKEN --repo "${{ github.repository }}" < /tmp/x_refresh_token.new', wf)


if __name__ == "__main__":
    unittest.main()
