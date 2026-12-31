#!/usr/bin/env python3
"""Resolve the queue date and wait for a scheduled Daily Instagram Post run.

The daily slot is 19:30 Asia/Dubai (GST, UTC+4) == 15:30 UTC.

GitHub often starts a scheduled run hours late, sometimes after midnight
GST. With no POST_DATE, post_today.py picks the Dubai calendar date at the
moment the run starts. After midnight GST that is the next day, so a late
run posts tomorrow's verse early and that evening's verse is skipped.
This happened on the runs logged at 2026-12-29T00:16Z (posted 2026-12-29),
2026-12-29T21:53Z (posted 2026-12-30) and 2026-12-30T21:33Z (posted
2026-12-31).

Rule for scheduled runs
-----------------------
The queue date is the GST calendar date of the intended 19:30 GST slot.

1. Take the cron GitHub reports for this run (github.event.schedule) and
   find its most recent occurrence at or before the time the job starts.
   That occurrence is when the run was meant to start, however late it is.
2. Every cron in daily-post.yml (14:00, 14:30, 15:30, 16:00, 17:00 and
   19:00 UTC) falls on the same UTC date as the 15:30 UTC slot it serves,
   and 15:30 UTC is 19:30 GST on that same calendar date. So the slot date
   is the UTC date of that occurrence.
3. If the job starts before 15:30 UTC on the slot date (an early trigger),
   wait_seconds is the time left until 15:30 UTC. Otherwise it is 0.

Using the cron, not the start clock, keeps a fallback that GitHub delays
past midnight GST on the previous evening's slot.

workflow_dispatch is not handled here. Manual runs keep their own
POST_DATE input, or the Dubai date at start when that input is empty.

A run delayed 24 hours or more could be matched to the wrong occurrence.
Observed delays are under 9 hours. An unknown cron fails (exit 1) so the
run never guesses a date.

Output (also appended to GITHUB_OUTPUT when set):
  post_date=YYYY-MM-DD
  wait_seconds=N
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

DUBAI = timezone(timedelta(hours=4))
SLOT_UTC_HOUR = 15
SLOT_UTC_MINUTE = 30

# cron -> "early" (starts before the slot and waits) or "slot"/"fallback".
SCHEDULED_CRONS = {
    "0 14 * * *": "early",
    "30 14 * * *": "early",
    "30 15 * * *": "slot",
    "0 16 * * *": "fallback",
    "0 17 * * *": "fallback",
    "0 19 * * *": "fallback",
}

# An early trigger is at most 90 minutes before the slot. Anything longer
# means the inputs are wrong; refuse rather than hold a runner for hours.
MAX_WAIT_SECONDS = 3 * 60 * 60


class SlotError(ValueError):
    pass


def resolve_slot(cron: str, started: datetime) -> dict:
    """Return the slot decision for a scheduled run.

    ``started`` is the job start time (aware datetime).
    """
    if started.tzinfo is None:
        raise SlotError("started must be timezone-aware")
    normalized = " ".join((cron or "").split())
    if normalized not in SCHEDULED_CRONS:
        raise SlotError(f"cron is not a daily-post schedule: {cron!r}")
    minute_s, hour_s = normalized.split(" ")[:2]
    minute, hour = int(minute_s), int(hour_s)
    now = started.astimezone(timezone.utc)
    occurrence = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if occurrence > now:
        occurrence -= timedelta(days=1)
    slot = occurrence.replace(hour=SLOT_UTC_HOUR, minute=SLOT_UTC_MINUTE,
                              second=0, microsecond=0)
    remaining = (slot - now).total_seconds()
    wait = 0
    if remaining > 0:
        wait = int(remaining)
        if remaining > wait:
            wait += 1  # round up so we never wake just before the slot
    if wait > MAX_WAIT_SECONDS:
        raise SlotError(f"wait of {wait}s is longer than {MAX_WAIT_SECONDS}s")
    post_date = slot.astimezone(DUBAI).date().isoformat()
    return {
        "post_date": post_date,
        "wait_seconds": wait,
        "kind": SCHEDULED_CRONS[normalized],
        "cron_occurrence_utc": occurrence.isoformat(),
        "slot_utc": slot.isoformat(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cron", default=os.environ.get("SCHEDULE_CRON", ""),
                    help="github.event.schedule of this run")
    ap.add_argument("--now", default="",
                    help="ISO start time (default: now, UTC)")
    args = ap.parse_args(argv)
    if args.now:
        started = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
    else:
        started = datetime.now(timezone.utc)
    try:
        result = resolve_slot(args.cron, started)
    except SlotError as exc:
        print(f"::error::Cannot resolve the 19:30 GST slot: {exc}. No post.",
              file=sys.stderr)
        return 1
    lines = [f"post_date={result['post_date']}",
             f"wait_seconds={result['wait_seconds']}"]
    print(f"cron={args.cron!r} kind={result['kind']} "
          f"occurrence={result['cron_occurrence_utc']} slot={result['slot_utc']} "
          f"post_date={result['post_date']} wait_seconds={result['wait_seconds']}",
          file=sys.stderr)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
