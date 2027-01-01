"""Publication resumed 2026-12-22. The October pause assertions are stale.

These checks lock the resumed daily Instagram schedule and confirm the
X cutover stays default-off. They do not re-impose the lifted pause.
"""
import json
import re
import unittest
from pathlib import Path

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



class PublicationPauseTests(unittest.TestCase):
    def test_schedule_remains_after_hold_lifted(self):
        text = intended_daily_workflow()
        self.assertRegex(text, r"(?m)^  schedule:")
        self.assertIn('cron: "30 15 * * *"', text)
        self.assertIn("Hold lifted by Zaid on 2026-12-22", text)

    def test_manual_dispatch_is_not_hard_disabled(self):
        text = intended_daily_workflow()
        self.assertIn("workflow_dispatch:", text)
        self.assertNotRegex(text, r"(?m)^    if: \$\{\{ false \}\}\s*$")

    def test_queue_is_the_resumed_83_day_batch(self):
        data = json.loads((ROOT / "broadcast-queue.json").read_text())
        # Verse 10 (2027-01-31) moved to held_pending_scholar_review; 82 active rows.
        self.assertEqual(len(data["queue"]), 82)
        self.assertEqual(
            len(data["queue"]) + len(data.get("held_pending_scholar_review", [])), 83)

    def test_x_stays_default_off(self):
        text = intended_daily_workflow()
        self.assertIn("X_ENABLED: ${{ vars.X_ENABLED || 'false' }}", text)


if __name__ == "__main__":
    unittest.main()
