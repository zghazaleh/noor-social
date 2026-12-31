#!/usr/bin/env python3
"""Eval set + unit tests for scripts/prepublish_gate.py and the verse-check adapter.

The shared Scholar verse check (Noor-Al-Hikmah-V1.1 shared/qa/check-verses-cli.ts)
is not installed yet, so the eval cases mock the adapter. Adapter behaviour
(missing CLI, timeout, non-JSON, diacritics mismatch) is tested with a fake runner.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))

import prepublish_gate as gate  # noqa: E402
import verse_check_adapter as adapter  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "prepublish"
MISVOWELLED = "وَكَأْسٌ شَرِبْتُ"


class FakeVerseCheck:
    """Stand-in for Scholar's check_verses: fails only the known mis-vowelled line."""

    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, text: str):
        self.calls.append(text)
        if MISVOWELLED in text:
            return adapter.VerseCheckResult(False, "verse_diacritics_mismatch",
                                            "mock: diacritics-only mismatch")
        return adapter.VerseCheckResult(True, "verse_check_passed")


def load_cases():
    return json.loads((FIX / "eval-cases.json").read_text(encoding="utf-8"))["cases"]


class EvalSetTests(unittest.TestCase):
    def test_eval_set_has_required_cases(self):
        cases = load_cases()
        names = " | ".join(c["name"] for c in cases)
        for needle in ("khabar card 1 as published", "English-captioned", "mis-vowelled",
                       "duplicate", "held poet", "Arberry", "pending correction"):
            self.assertIn(needle, names)
        self.assertGreaterEqual(sum(c["kind"] == "bad" for c in cases), 7)
        self.assertGreaterEqual(sum(c["kind"] == "good" for c in cases), 3)

    def test_every_eval_case_matches_expectation(self):
        ok, results = gate.run_eval(FIX, verse_checker=FakeVerseCheck())
        for r in results:
            with self.subTest(case=r["case"]):
                self.assertTrue(r["ok"], f"expected {r['expect']}, got {r['got']} {r['reasons']}")
        self.assertTrue(ok)

    def test_known_bad_cases_fail_closed_when_verse_check_missing(self):
        # Without the shared check installed, nothing may pass.
        missing = lambda text: adapter.VerseCheckResult(False, "verse_check_unavailable", "missing")
        for case in load_cases():
            post = json.loads((FIX / case["post"]).read_text(encoding="utf-8"))
            manifest = json.loads((FIX / case["manifest"]).read_text(encoding="utf-8")) if case.get("manifest") else None
            rep = gate.evaluate(post, manifest=manifest, base_dir=FIX, verse_checker=missing)
            with self.subTest(case=case["name"]):
                self.assertFalse(rep.passed)
                self.assertIn("verse_check_unavailable", {f["reason"] for f in rep.failures})


class HeldVerseTests(unittest.TestCase):
    """Scholar ruling, 31 Dec 2026: 206, 221, 987, 995, 1730 are not held;
    10, 612, 616 stay blocked pending citation fixes; 202 stays blocked."""

    def reasons(self, vid):
        kind = "bad-held" if vid in ("10", "612", "616") else "good-scholar-cleared"
        post = json.loads((FIX / f"{kind}-verse-{vid}.json").read_text(encoding="utf-8"))
        rep = gate.evaluate(post, base_dir=FIX, verse_checker=FakeVerseCheck())
        return rep.passed, {f["reason"] for f in rep.failures}

    def test_policy_held_verse_list(self):
        pol = json.loads((ROOT / "data" / "qa" / "gate-policy.json").read_text(encoding="utf-8"))
        held = {str(h["verse_id"]) for h in pol["held_verses"]["verses"] if h.get("status") == "held"}
        self.assertEqual(held, {"10", "612", "616"})
        self.assertFalse(held & {"206", "221", "987", "995", "1730"})
        pending = {str(p["verse_id"]) for p in pol["pending_corrections"] if p.get("status") == "pending_correction"}
        self.assertIn("202", pending)

    def test_held_verses_fail(self):
        for vid in ("10", "612", "616"):
            with self.subTest(verse=vid):
                passed, reasons = self.reasons(vid)
                self.assertFalse(passed)
                self.assertIn("held_verse", reasons)

    def test_scholar_cleared_verses_not_held(self):
        for vid in ("206", "221", "987", "995", "1730"):
            with self.subTest(verse=vid):
                passed, reasons = self.reasons(vid)
                self.assertNotIn("held_verse", reasons)
                self.assertTrue(passed, reasons)

    def test_verse_202_still_blocked(self):
        post = json.loads((FIX / "bad-verse-202-pending-correction.json").read_text(encoding="utf-8"))
        rep = gate.evaluate(post, base_dir=FIX, verse_checker=FakeVerseCheck())
        self.assertFalse(rep.passed)
        self.assertIn("pending_correction", {f["reason"] for f in rep.failures})


class DesignUploadHashTests(unittest.TestCase):
    """Design sign-off is bound to the exact bytes that will be uploaded.

    Fixtures are placeholders, not Design renders; sign-offs are eval fixtures only.
    """

    GOOD = FIX / "good-khabar-1-redo-signed.json"
    SIGNED = FIX / "manifest-khabar-1-redo-signed.json"
    NO_DESIGN = FIX / "manifest-khabar-1-no-design.json"

    def run_gate(self, post_extra=None, manifest=None):
        post = json.loads(self.GOOD.read_text(encoding="utf-8"))
        post.update(post_extra or {})
        rep = gate.evaluate(post, manifest=manifest, base_dir=FIX, verse_checker=FakeVerseCheck())
        return rep.passed, {f["reason"] for f in rep.failures}, rep

    def manifest(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_manifest_matching_hash_passes(self):
        passed, reasons, _ = self.run_gate(manifest=self.manifest(self.SIGNED))
        self.assertTrue(passed, reasons)

    def test_manifest_reencoded_file_fails(self):
        passed, reasons, _ = self.run_gate({"media_path": "placeholder-render-b-reencoded.png"},
                                           manifest=self.manifest(self.SIGNED))
        self.assertFalse(passed)
        self.assertIn("design_render_passed_hash_mismatch", reasons)

    def test_manifest_missing_design_signoff_fails(self):
        passed, reasons, _ = self.run_gate(manifest=self.manifest(self.NO_DESIGN))
        self.assertFalse(passed)
        self.assertIn("design_render_passed_missing", reasons)

    def test_signoff_file_matching_hash_passes_and_records_bundle(self):
        passed, reasons, rep = self.run_gate({"design_signoff_path": "design-signoff-pass.json"},
                                             manifest=self.manifest(self.NO_DESIGN))
        self.assertTrue(passed, reasons)
        joined = " ".join(rep.checks)
        self.assertIn("design-signoff.json", joined)
        self.assertIn("bundle_commit=d9d7616c24070790543d627a2bbfb6294a3bc4cb", joined)
        self.assertIn("corpus_hash=3a87d92585cadc10406d7c7b4cde115d7185ed419461a98e75027574f437ffb4", joined)

    def test_signoff_file_reencoded_file_fails(self):
        passed, reasons, _ = self.run_gate({"design_signoff_path": "design-signoff-pass.json",
                                            "media_path": "placeholder-render-b-reencoded.png"},
                                           manifest=self.manifest(self.NO_DESIGN))
        self.assertFalse(passed)
        self.assertIn("design_render_passed_hash_mismatch", reasons)

    def test_signoff_file_failed_verdict_fails(self):
        passed, reasons, _ = self.run_gate({"design_signoff_path": "design-signoff-fail.json"},
                                           manifest=self.manifest(self.NO_DESIGN))
        self.assertFalse(passed)
        self.assertIn("design_verdict_not_pass", reasons)

    def test_signoff_file_missing_fails(self):
        passed, reasons, _ = self.run_gate({"design_signoff_path": "does-not-exist.json"},
                                           manifest=self.manifest(self.NO_DESIGN))
        self.assertFalse(passed)
        self.assertIn("design_signoff_unreadable", reasons)

    def test_png_to_jpeg_upload_fails(self):
        # Signed PNG, but the publisher uploads a JPEG converted from it.
        passed, reasons, _ = self.run_gate({"upload_path": "placeholder-render-b-upload.jpg"},
                                           manifest=self.manifest(self.SIGNED))
        self.assertFalse(passed)
        self.assertTrue({"upload_transcoded", "design_render_passed_hash_mismatch"} & reasons, reasons)

    def test_declared_transcode_fails(self):
        passed, reasons, _ = self.run_gate({"transcode": "png->jpeg"}, manifest=self.manifest(self.SIGNED))
        self.assertFalse(passed)
        self.assertIn("upload_transcoded", reasons)

    def test_declared_hash_without_file_fails(self):
        post = json.loads(self.GOOD.read_text(encoding="utf-8"))
        post.pop("media_path")
        post["media_sha256"] = hashlib.sha256((FIX / "placeholder-render-b.png").read_bytes()).hexdigest()
        rep = gate.evaluate(post, manifest=self.manifest(self.SIGNED), base_dir=FIX,
                            verse_checker=FakeVerseCheck())
        self.assertFalse(rep.passed)
        self.assertIn("upload_file_missing", {f["reason"] for f in rep.failures})


class AdapterTests(unittest.TestCase):
    def test_missing_cli_fails_closed(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(
                "os.environ", {"NOOR_APP_REPO": td}):
            res = adapter.check_text("بيت")
        self.assertFalse(res.passed)
        self.assertEqual(res.reason, "verse_check_unavailable")

    def test_missing_repo_fails_closed(self):
        with mock.patch.dict("os.environ", {"NOOR_APP_REPO": "/nonexistent/noor-app"}):
            res = adapter.check_text("بيت")
        self.assertFalse(res.passed)
        self.assertEqual(res.reason, "verse_check_unavailable")

    def _with_cli(self, runner):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        cli = Path(td.name) / "shared" / "qa" / "check-verses-cli.ts"
        cli.parent.mkdir(parents=True)
        cli.write_text("// stub", encoding="utf-8")
        p = mock.patch.dict("os.environ", {"NOOR_APP_REPO": td.name})
        p.start()
        self.addCleanup(p.stop)
        return adapter.check_text("بيت", runner=runner)

    def test_pass(self):
        res = self._with_cli(lambda *a, **k: subprocess.CompletedProcess(a, 0, '{"pass": true}', ""))
        self.assertTrue(res.passed)

    def test_exit_1_fails(self):
        res = self._with_cli(lambda *a, **k: subprocess.CompletedProcess(a, 1, '{"pass": false}', ""))
        self.assertFalse(res.passed)

    def test_diacritics_mismatch_fails_even_if_exit_0(self):
        res = self._with_cli(lambda *a, **k: subprocess.CompletedProcess(
            a, 0, '{"pass": false, "diacriticsMismatch": true}', ""))
        self.assertFalse(res.passed)
        self.assertEqual(res.reason, "verse_diacritics_mismatch")

    def test_non_json_fails(self):
        res = self._with_cli(lambda *a, **k: subprocess.CompletedProcess(a, 0, "PASS", ""))
        self.assertEqual(res.reason, "verse_check_non_json")

    def test_ambiguous_json_fails(self):
        res = self._with_cli(lambda *a, **k: subprocess.CompletedProcess(a, 0, '{"verses": 3}', ""))
        self.assertEqual(res.reason, "verse_check_ambiguous")

    def test_timeout_fails(self):
        def boom(*a, **k):
            raise subprocess.TimeoutExpired("npx", 1)
        res = self._with_cli(boom)
        self.assertEqual(res.reason, "verse_check_timeout")

    def test_cli_command_shape(self):
        seen = {}
        def runner(cmd, **k):
            seen["cmd"] = cmd
            seen["cwd"] = k.get("cwd")
            return subprocess.CompletedProcess(cmd, 0, '{"status": "pass"}', "")
        res = self._with_cli(runner)
        self.assertTrue(res.passed)
        self.assertEqual(seen["cmd"][1], "tsx")
        self.assertTrue(seen["cmd"][2].endswith("shared/qa/check-verses-cli.ts"))


class GateRobustnessTests(unittest.TestCase):
    def test_malformed_post_fails_closed(self):
        rep = gate.evaluate(["not", "a", "post"], verse_checker=FakeVerseCheck())
        self.assertFalse(rep.passed)

    def test_checker_exception_fails_closed(self):
        def boom(text):
            raise RuntimeError("boom")
        post = json.loads((FIX / "good-daily-verse-58.json").read_text(encoding="utf-8"))
        rep = gate.evaluate(post, base_dir=FIX, verse_checker=boom)
        self.assertFalse(rep.passed)

    def test_unreadable_ledger_fails_closed(self):
        post = json.loads((FIX / "good-daily-verse-58.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "post-log.jsonl"
            bad.write_text('{"status": "posted"\n', encoding="utf-8")
            rep = gate.evaluate(post, base_dir=FIX, verse_checker=FakeVerseCheck(),
                                ledgers={"post_log": bad})
        self.assertFalse(rep.passed)
        self.assertIn("gate_error", {f["reason"] for f in rep.failures})

    def test_cli_exit_codes(self):
        ok = subprocess.run([sys.executable, str(ROOT / "scripts" / "prepublish_gate.py"),
                             str(FIX / "bad-khabar-1-as-published.json")],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 1)
        self.assertIn("PREPUBLISH GATE FAIL", ok.stdout)
        missing = subprocess.run([sys.executable, str(ROOT / "scripts" / "prepublish_gate.py"),
                                  "/nonexistent/post.json"], capture_output=True, text=True)
        self.assertEqual(missing.returncode, 1)


class PublisherHookTests(unittest.TestCase):
    def test_post_today_blocks_instagram_when_gate_fails(self):
        import post_today as pt
        if not hasattr(pt, "prepublish_gate_check"):
            self.skipTest("hook not installed")
        calls = {"ig": 0}

        def ig(*a):
            calls["ig"] += 1
            return 200, {"id": "m"}

        logp = Path(tempfile.mkdtemp()) / "post-log.jsonl"
        logp.write_text("", encoding="utf-8")
        with mock.patch.object(pt, "LOG", logp), mock.patch.object(
                pt, "prepublish_gate_check", return_value=(False, "PREPUBLISH GATE FAIL: test")):
            code = pt.run(target="2027-01-01", dry=False, card_base_url="https://nooralhikmah.com/",
                          token="T", ig_id="I", head_fn=lambda u: (200, "image/png"),
                          skip_live_caption=True, publish_fn=ig)
        self.assertEqual(code, 1)
        self.assertEqual(calls["ig"], 0)


if __name__ == "__main__":
    unittest.main()
