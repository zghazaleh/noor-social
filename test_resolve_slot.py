"""Tests for scripts/resolve_slot.py and the reliable 19:30 GST schedule.

No network, no posting.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
import resolve_slot as rs  # noqa: E402

def intended_daily_workflow() -> str:
    """daily-post.yml as it will be once docs/daily-post-reliable-slot.patch
    is applied. The patch is stored separately because the push credential
    cannot update .github/workflows without the workflow scope."""
    text = (ROOT / ".github" / "workflows" / "daily-post.yml").read_text()
    if "scripts/resolve_slot.py" in text:
        return text
    with tempfile.TemporaryDirectory() as td:
        target = Path(td) / "daily-post.yml"
        target.write_text(text)
        subprocess.run(["patch", "-s", str(target),
                        str(ROOT / "docs" / "daily-post-reliable-slot.patch")], check=True)
        return target.read_text()


WF = intended_daily_workflow()


def utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class SlotDateTests(unittest.TestCase):
    def test_early_trigger_on_time_waits_until_slot(self):
        r = rs.resolve_slot("0 14 * * *", utc("2026-12-31T14:00:30Z"))
        self.assertEqual(r["post_date"], "2026-12-31")
        self.assertEqual(r["wait_seconds"], 90 * 60 - 30)
        r = rs.resolve_slot("30 14 * * *", utc("2026-12-31T14:31:00Z"))
        self.assertEqual(r["post_date"], "2026-12-31")
        self.assertEqual(r["wait_seconds"], 59 * 60)

    def test_early_trigger_delayed_past_slot_posts_same_date_now(self):
        r = rs.resolve_slot("0 14 * * *", utc("2026-12-31T17:10:00Z"))
        self.assertEqual((r["post_date"], r["wait_seconds"]), ("2026-12-31", 0))

    def test_slot_cron_on_time(self):
        r = rs.resolve_slot("30 15 * * *", utc("2026-12-31T15:30:05Z"))
        self.assertEqual((r["post_date"], r["wait_seconds"]), ("2026-12-31", 0))

    def test_late_runs_after_midnight_gst_keep_previous_evening(self):
        # Real late runs from post-log / Actions history.
        cases = [
            ("2026-12-29T00:15:42Z", "2026-12-28"),  # 04:15 GST 29 Dec
            ("2026-12-29T21:53:10Z", "2026-12-29"),  # 01:53 GST 30 Dec
            ("2026-12-30T21:33:20Z", "2026-12-30"),  # 01:33 GST 31 Dec
        ]
        for started, expected in cases:
            with self.subTest(started=started):
                r = rs.resolve_slot("30 15 * * *", started and utc(started))
                self.assertEqual(r["post_date"], expected)
                self.assertEqual(r["wait_seconds"], 0)

    def test_fallback_delayed_past_midnight_gst(self):
        # 19:00 UTC fallback for 31 Dec delayed to 02:00 UTC 1 Jan (06:00 GST).
        r = rs.resolve_slot("0 19 * * *", utc("2027-01-01T02:00:00Z"))
        self.assertEqual((r["post_date"], r["wait_seconds"]), ("2026-12-31", 0))
        r = rs.resolve_slot("0 17 * * *", utc("2026-12-31T20:30:00Z"))
        self.assertEqual(r["post_date"], "2026-12-31")

    def test_fallback_on_time_same_evening(self):
        for cron in ("0 16 * * *", "0 17 * * *", "0 19 * * *"):
            with self.subTest(cron=cron):
                hour = int(cron.split()[1])
                r = rs.resolve_slot(cron, utc(f"2026-12-31T{hour:02d}:00:10Z"))
                self.assertEqual((r["post_date"], r["wait_seconds"]), ("2026-12-31", 0))

    def test_early_trigger_delayed_past_midnight_gst_does_not_jump_ahead(self):
        # 14:00 UTC 31 Dec trigger delayed to 01:00 UTC 1 Jan.
        r = rs.resolve_slot("0 14 * * *", utc("2027-01-01T01:00:00Z"))
        self.assertEqual((r["post_date"], r["wait_seconds"]), ("2026-12-31", 0))

    def test_just_before_slot_rounds_wait_up(self):
        r = rs.resolve_slot("30 14 * * *", utc("2026-12-31T15:29:59.400Z"))
        self.assertEqual(r["wait_seconds"], 1)

    def test_unknown_or_empty_cron_fails_closed(self):
        for cron in ("", "5 5 * * *", "0 14 * * 1", "garbage"):
            with self.subTest(cron=cron):
                with self.assertRaises(rs.SlotError):
                    rs.resolve_slot(cron, utc("2026-12-31T14:00:00Z"))

    def test_cli_writes_github_output_and_fails_on_unknown_cron(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            env = {**os.environ, "GITHUB_OUTPUT": str(out)}
            p = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "resolve_slot.py"),
                 "--cron", "0 14 * * *", "--now", "2026-12-31T14:05:00Z"],
                env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(out.read_text(), "post_date=2026-12-31\nwait_seconds=5100\n")
            p = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "resolve_slot.py"), "--cron", ""],
                env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 1)
            self.assertIn("No post", p.stderr)


class WorkflowScheduleTests(unittest.TestCase):
    def test_crons_match_resolver(self):
        crons = re.findall(r'(?m)^\s+- cron: "([^"]+)"', WF)
        self.assertEqual(sorted(crons), sorted(rs.SCHEDULED_CRONS))

    def test_concurrency_serializes_runs(self):
        self.assertIn("concurrency:\n  group: daily-post\n  cancel-in-progress: false", WF)

    def test_dispatch_inputs_kept(self):
        self.assertIn("workflow_dispatch:", WF)
        self.assertIn("post_date:", WF)
        self.assertIn("dry_run:", WF)

    def test_schedule_pins_slot_date_and_dispatch_keeps_input(self):
        self.assertIn(
            "POST_DATE: ${{ github.event_name == 'schedule' && steps.slot.outputs.post_date || github.event.inputs.post_date }}",
            WF)
        self.assertIn("if: github.event_name == 'schedule'", WF)

    def test_refresh_happens_after_wait_and_before_post(self):
        i_slot = WF.index("- name: Resolve intended 7:30 PM GST slot")
        i_wait = WF.index("- name: Wait until 7:30 PM GST")
        i_refresh = WF.index("- name: Refresh post-log from latest main")
        i_post = WF.index("- name: Post today's verse")
        self.assertLess(i_slot, i_wait)
        self.assertLess(i_wait, i_refresh)
        self.assertLess(i_refresh, i_post)
        refresh = WF[i_refresh:i_post]
        self.assertIn("git fetch origin main", refresh)
        self.assertIn("git checkout origin/main -- post-log.jsonl", refresh)

    def test_refresh_step_sees_a_post_committed_during_the_wait(self):
        start = WF.index("- name: Refresh post-log from latest main")
        end = WF.index("- name: Post today's verse")
        body = WF[start:end]
        body = body[body.index("run: |\n") + len("run: |\n"):]
        script = "\n".join(l[10:] if l.startswith(" " * 10) else l for l in body.splitlines())
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            remote = base / "remote.git"
            subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
            subprocess.run(["git", "-C", str(remote), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)

            def clone(name):
                d = base / name
                subprocess.run(["git", "clone", "-q", str(remote), str(d)], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(d), "checkout", "-q", "-B", "main"], check=True)
                return d

            def g(d, *a):
                subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True)

            first = clone("first")
            (first / "post-log.jsonl").write_text("")
            g(first, "add", ".")
            g(first, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
            g(first, "push", "-q", "origin", "main")
            waiting = clone("waiting")  # checked out before the other run posted
            (first / "post-log.jsonl").write_text(json.dumps(
                {"date": "2026-12-31", "status": "posted", "media_id": "1"}) + "\n")
            g(first, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "log")
            g(first, "push", "-q", "origin", "main")
            r = subprocess.run(["bash", "-e", "-c", script], cwd=waiting, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('"status": "posted"', (waiting / "post-log.jsonl").read_text())
            staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=waiting,
                                    capture_output=True, text=True).stdout
            self.assertEqual(staged.strip(), "")


if __name__ == "__main__":
    unittest.main()
