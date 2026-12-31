#!/usr/bin/env python3
"""prepublish_gate.py — fail-closed QA gate for everything the social pipeline publishes.

Covers Instagram feed, Instagram Stories, Instagram Reels and X drafts.

Checks (all must pass; any error is a FAIL):
  1. Verse integrity
     - every verse id referenced by the post is on the live verified allowlist
       (333; data/qa/verified-allowlist-333.json) and not on the hard denylist;
     - verse ids under a pending correction (e.g. 202, «الْحُصُّ») fail until cleared;
     - verse ids on the held-verse list (held_verses: 10, 612, 616 pending citation
       fixes) fail until the hold is cleared; 206, 221, 987, 995, 1730 were
       reviewed by Scholar on 31 Dec 2026 and are not held;
     - Arabic verse text on the card and in the caption is checked by the shared
       Scholar check_verses via scripts/verse_check_adapter.py (fails closed if
       that check is not installed, errors, times out, or reports a mismatch,
       including a diacritics-only mismatch).
  2. Caption rules: Arabic only (URLs, @handles, #hashtags, digits and
     punctuation allowed); banned phrases (1,800+, "modern", full-poem /
     «القصيدة كاملة» promises, English "translation" lines, Arberry);
     excluded / held / quarantined poets (Darwish, Shawqi, al-Shabi,
     Zaynab bint al-Tathriyya, Qabbani).
  3. Dedup: the same verse or media must not already be posted on that channel
     (post-log.jsonl, x-publish-ledger.jsonl, data/x_posted_ids.json,
     data/qa/external-publish-ledger.jsonl).
  4. New-format sign-offs: any format other than daily_verse_card / daily_reel
     needs a manifest with scholar_linkage_approved, design_render_passed and
     chief_of_staff_final_check (each with approver + date; design and CoS also
     carry the sha256 of the exact rendered image), plus owner_first_post_ok for
     the first post of a format. Story-card linkage list: khabar cards 5, 6, 8
     are rejected; khabar card 1 must cite verses 212 and 214; card 2 only 226.

Usage:
  python3 scripts/prepublish_gate.py POST.json [--manifest M.json] [--json]
  python3 scripts/prepublish_gate.py --eval          # run the eval fixture set

POST.json fields:
  channel        instagram_feed | instagram_story | instagram_reel | x
  format         daily_verse_card | daily_reel | khabar | ...
  verse_ids      list of verse ids shown/cited
  caption        caption text
  card_text      optional text rendered on the card (Arabic lines are checked)
  poet           optional poet name
  media_path     rendered image/video (required for new formats)
  media_sha256   optional; must match media_path if both are given
  upload_path    optional; the exact file whose bytes will be uploaded, if it is
                 not media_path (e.g. a JPEG made from the rendered PNG). The
                 Design hash is checked against these final bytes.
  design_signoff_path  optional; Design's design-signoff.json (tools/visual-qa),
                 used as the source of design_render_passed when the manifest
                 lacks that key
  transcode / transcoded / convert_to / reencode
                 optional; any truthy value means the publisher changes the
                 bytes after sign-off, which fails closed
  card_id        story-card number (khabar)
  manifest       optional inline manifest (or manifest_path, or --manifest)
  dedup_ignore_dates  optional queue dates whose own log rows are ignored
                      (a same-day retry that the publisher already skips)

Exit codes: 0 = PASS, 1 = FAIL (fail closed).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import verse_check_adapter  # noqa: E402

QA = ROOT / "data" / "qa"
ALLOWLIST_333 = QA / "verified-allowlist-333.json"
POLICY = QA / "gate-policy.json"
POST_LOG = ROOT / "post-log.jsonl"
X_LEDGER = ROOT / "x-publish-ledger.jsonl"
X_LAUNCH_IDS = ROOT / "data" / "x_posted_ids.json"
EXTERNAL_LEDGER = QA / "external-publish-ledger.jsonl"

# Same hard denylist as post_today.py (Qabbani shipping, generated cluster, off-list).
DENYLIST = frozenset(
    {str(i) for i in range(1370, 1374)}
    | {str(i) for i in range(1491, 1494)}
    | {"1607", "1608"}
    | {str(i) for i in range(1851, 1858)}
    | {"1507", "1543", "1858"}
)

_ARABIC_CHAR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_ARABIC_LETTER = re.compile(r"[\u0621-\u063A\u0641-\u064A\u066E-\u06D3\u06FA-\u06FF]")
_URL = re.compile(r"(?:https?://|www\.)\S+|(?:[\w-]+\.)+(?:com|net|org|app|io)\b(?:/\S*)?", re.I)
_HANDLE = re.compile(r"@[\w.]+")
_HASHTAG = re.compile(r"#[\w\u0600-\u06FF]+")
_LATIN = re.compile(r"[A-Za-z\u00C0-\u024F]")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_SHA = re.compile(r"^[0-9a-f]{64}$")


class GateError(Exception):
    pass


def nfc(s) -> str:
    return unicodedata.normalize("NFC", str(s or ""))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path, *, required: bool) -> list[dict]:
    if not path.is_file():
        if required:
            raise GateError(f"ledger missing: {path}")
        return []
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise GateError(f"{path.name} line {n} is unparseable ({exc}); "
                            "that line could be a posted row")
        if not isinstance(rec, dict):
            raise GateError(f"{path.name} line {n} is not an object")
        rows.append(rec)
    return rows


class Report:
    def __init__(self, post_label: str):
        self.post_label = post_label
        self.failures: list[dict] = []
        self.checks: list[str] = []

    def fail(self, check: str, reason: str, message: str) -> None:
        self.failures.append({"check": check, "reason": reason, "message": message})

    def ok(self, check: str) -> None:
        self.checks.append(check)

    @property
    def passed(self) -> bool:
        return not self.failures

    def as_dict(self) -> dict:
        return {"post": self.post_label, "status": "PASS" if self.passed else "FAIL",
                "failures": self.failures, "checks_passed": self.checks}

    def human(self) -> str:
        lines = [f"PREPUBLISH GATE {'PASS' if self.passed else 'FAIL'}: {self.post_label}"]
        for f in self.failures:
            lines.append(f"  ✗ [{f['check']}] {f['reason']}: {f['message']}")
        if self.passed:
            lines.append("  ✓ " + ", ".join(self.checks))
        else:
            lines.append(f"  {len(self.failures)} problem(s). Do not publish.")
        return "\n".join(lines)


def load_allowlist() -> dict[str, dict]:
    data = _read_json(ALLOWLIST_333)
    verses = data.get("verses")
    if not isinstance(verses, dict) or len(verses) != 333 or data.get("count") != 333:
        raise GateError(f"verified allowlist must hold exactly 333 verses: {ALLOWLIST_333}")
    return {str(k): v for k, v in verses.items()}


def arabic_lines(text: str) -> list[str]:
    """Lines that contain Arabic letters (verse lines, attributions, labels)."""
    return [ln.strip() for ln in nfc(text).splitlines() if _ARABIC_LETTER.search(ln)]


def strip_allowed_latin(text: str) -> str:
    t = nfc(text)
    t = _URL.sub(" ", t)
    t = _HASHTAG.sub(" ", t)
    t = _HANDLE.sub(" ", t)
    return t


def _signoff_ok(obj, *, need_hash: bool) -> tuple[bool, str, str]:
    """Return (ok, problem, image_sha256)."""
    if not isinstance(obj, dict):
        return False, "missing", ""
    flag = obj.get("approved", obj.get("passed", obj.get("ok")))
    if flag is not True:
        return False, "not approved (approved/passed must be true)", ""
    if not str(obj.get("approver") or obj.get("approved_by") or "").strip():
        return False, "approver missing", ""
    if not _DATE.match(str(obj.get("date") or "")):
        return False, "date missing or not ISO (YYYY-MM-DD)", ""
    sha = str(obj.get("image_sha256") or obj.get("sha256") or "").lower()
    if need_hash and not _SHA.match(sha):
        return False, "image_sha256 missing or not a sha256 hex digest", sha
    return True, "", sha


def evaluate(post: dict, *, manifest: dict | None = None, base_dir: Path | None = None,
             verse_checker=None, ledgers: dict | None = None) -> Report:
    label = str(post.get("id") or post.get("label") or "post") if isinstance(post, dict) else "post"
    rep = Report(label)
    try:
        _evaluate(post, rep, manifest=manifest, base_dir=base_dir or ROOT,
                  verse_checker=verse_checker, ledgers=ledgers or {})
    except GateError as exc:
        rep.fail("gate", "gate_error", str(exc))
    except Exception as exc:  # fail closed
        rep.fail("gate", "gate_exception", f"{type(exc).__name__}: {exc}")
    return rep


def _evaluate(post, rep: Report, *, manifest, base_dir: Path, verse_checker, ledgers) -> None:
    if not isinstance(post, dict):
        raise GateError("post descriptor must be a JSON object")
    policy = _read_json(POLICY)
    allow = load_allowlist()

    channel = str(post.get("channel") or "").strip()
    fmt = str(post.get("format") or "").strip()
    if channel not in policy["channels"]:
        rep.fail("input", "unknown_channel",
                 f"channel {channel!r} is not one of {policy['channels']}")
    if not fmt:
        rep.fail("input", "missing_format", "format is missing; cannot decide sign-off rules")
    caption = post.get("caption")
    if caption is None:
        rep.fail("input", "missing_caption", "caption is missing")
        caption = ""
    caption = nfc(caption)
    card_text = nfc(post.get("card_text") or "")
    raw_ids = post.get("verse_ids")
    if raw_ids is None and post.get("poem_id") is not None:
        raw_ids = [post.get("poem_id")]
    if not isinstance(raw_ids, list) or not raw_ids:
        rep.fail("verse_integrity", "missing_verse_ids",
                 "verse_ids is missing or empty; every post must name its verses")
        raw_ids = []
    verse_ids = [str(v).strip() for v in raw_ids]

    # ---- media hash -------------------------------------------------------
    media_sha = ""
    media_path = post.get("media_path")
    if media_path:
        mp = Path(media_path)
        if not mp.is_absolute():
            mp = base_dir / mp
        if not mp.is_file():
            rep.fail("media", "media_missing", f"media_path not found: {mp}")
        else:
            media_sha = sha256_file(mp)
            declared = str(post.get("media_sha256") or "").lower()
            if declared and declared != media_sha:
                rep.fail("media", "media_hash_mismatch",
                         f"declared media_sha256 {declared[:12]}… differs from file {media_sha[:12]}…")
    elif post.get("media_sha256"):
        media_sha = str(post.get("media_sha256")).lower()

    # ---- 1. verse integrity ----------------------------------------------
    pending = {str(p["verse_id"]): p for p in policy.get("pending_corrections", [])
               if str(p.get("status")) == "pending_correction"}
    bad_ids = False
    for vid in verse_ids:
        if vid in DENYLIST:
            bad_ids = True
            rep.fail("verse_integrity", "denylisted_verse", f"verse {vid} is on the hard denylist")
        elif vid not in allow:
            bad_ids = True
            rep.fail("verse_integrity", "verse_not_verified",
                     f"verse {vid} is not on the live verified allowlist (333)")
        if vid in pending:
            bad_ids = True
            p = pending[vid]
            rep.fail("verse_integrity", "pending_correction",
                     f"verse {vid} is flagged pending correction ({p.get('flag')}); "
                     "do not post it until the flag is cleared")
    for p in policy.get("pending_corrections", []):
        flag = nfc(p.get("flag") or "")
        if str(p.get("status")) == "pending_correction" and flag and (
                flag in caption or flag in card_text):
            bad_ids = True
            rep.fail("verse_integrity", "pending_correction",
                     f"text contains «{flag}» from verse {p.get('verse_id')}, "
                     "which is pending correction")
    held_verses = {str(h["verse_id"]): h for h in (policy.get("held_verses") or {}).get("verses", [])
                   if str(h.get("status")) == "held"}
    for vid in verse_ids:
        if vid in held_verses:
            bad_ids = True
            rep.fail("verse_integrity", "held_verse",
                     f"verse {vid} is held ({held_verses[vid].get('reason')}); "
                     "do not post it until the hold is cleared")
    if verse_ids and not bad_ids:
        rep.ok("verse ids on verified allowlist")

    lines = arabic_lines(caption) + arabic_lines(card_text)
    if not lines:
        rep.fail("verse_integrity", "no_arabic_verse_text",
                 "no Arabic text found in caption or card_text; cannot verify the verse")
    else:
        checker = verse_checker or verse_check_adapter.check_text
        res = checker("\n".join(lines))
        passed = getattr(res, "passed", None)
        if passed is True:
            rep.ok("shared verse check")
        else:
            rep.fail("verse_integrity", getattr(res, "reason", "verse_check_failed"),
                     getattr(res, "detail", "") or "shared verse check did not pass")

    # ---- 2. caption rules -------------------------------------------------
    stripped = strip_allowed_latin(caption)
    latin = sorted(set(_LATIN.findall(stripped)))
    if latin:
        sample = " ".join(w for w in re.split(r"\s+", stripped) if _LATIN.search(w))[:160]
        rep.fail("caption", "caption_not_arabic_only",
                 f"caption has non-Arabic text outside URLs/handles/hashtags: “{sample}”")
    else:
        rep.ok("caption Arabic only")

    haystacks = {"caption": caption, "card_text": card_text}
    banned_hit = False
    for rule in policy.get("banned_phrases", []):
        rx = re.compile(rule["pattern"], re.I)
        for where, text in haystacks.items():
            m = rx.search(strip_allowed_latin(text) if rule["id"] != "arberry" else text)
            if m:
                banned_hit = True
                rep.fail("caption", f"banned_phrase:{rule['id']}",
                         f"{where} contains “{m.group(0)}” — {rule['why']}")
    if not banned_hit:
        rep.ok("no banned phrases")

    poet_field = nfc(post.get("poet") or "")
    held_hit = False
    for hp in policy.get("held_poets", []):
        why = None
        for vid in verse_ids:
            if vid in {str(i) for i in hp.get("ids", [])}:
                why = f"verse {vid} is by {hp['poet_id']}"
            elif vid in allow and allow[vid].get("poet_id") == hp["poet_id"]:
                why = f"verse {vid} is by {hp['poet_id']}"
        for name in hp.get("names", []):
            n = nfc(name)
            if n and (n in caption or n in card_text or n in poet_field):
                why = why or f"names “{name}”"
        if str(post.get("poet_id") or "") == hp["poet_id"]:
            why = why or f"poet_id {hp['poet_id']}"
        if why:
            held_hit = True
            rep.fail("caption", "held_poet", f"{hp['poet_id']} ({hp['status']}): {why}")
    if not held_hit:
        rep.ok("no excluded/held/quarantined poets")

    # ---- 3. dedup ---------------------------------------------------------
    if channel in policy["channels"]:
        _dedup(post, rep, channel=channel, verse_ids=verse_ids, media_sha=media_sha,
               ledgers=ledgers)

    # ---- 4. new-format sign-offs + story-card linkage ---------------------
    if fmt and fmt not in policy["established_formats"]:
        _story_linkage(post, rep, policy, fmt, verse_ids)
        if manifest is None:
            manifest = post.get("manifest")
            if manifest is None and post.get("manifest_path"):
                mp = Path(post["manifest_path"])
                if not mp.is_absolute():
                    mp = base_dir / mp
                if not mp.is_file():
                    rep.fail("signoff", "manifest_missing", f"manifest_path not found: {mp}")
                    manifest = {}
                else:
                    manifest = _read_json(mp)
        _signoffs(post, rep, manifest, fmt=fmt, channel=channel, verse_ids=verse_ids,
                  media_sha=media_sha, ledgers=ledgers, base_dir=base_dir)
    elif fmt:
        rep.ok(f"established format {fmt}")


def _posted_rows(channel: str, ledgers: dict) -> list[dict]:
    rows: list[dict] = []
    if channel in ("instagram_feed", "instagram_story"):
        for rec in _read_jsonl(Path(ledgers.get("post_log", POST_LOG)), required=True):
            if rec.get("status") != "posted":
                continue
            ch = rec.get("channel")
            if channel == "instagram_feed" and ch in (None, "", "instagram", "instagram_feed"):
                rows.append({"verse_ids": [str(rec.get("poem_id"))], "date": rec.get("date"),
                             "media": rec.get("image_url"), "src": "post-log.jsonl"})
            elif channel == "instagram_story" and ch in ("instagram_story", "story", "stories"):
                rows.append({"verse_ids": [str(rec.get("poem_id"))], "date": rec.get("date"),
                             "media": rec.get("image_url"), "src": "post-log.jsonl"})
    if channel == "x":
        for rec in _read_jsonl(Path(ledgers.get("x_ledger", X_LEDGER)), required=True):
            if rec.get("status") in ("posted", "ambiguous", "pending"):
                rows.append({"verse_ids": [str(rec.get("poem_id"))], "date": rec.get("date"),
                             "src": f"x-publish-ledger.jsonl ({rec.get('status')})"})
        launch = Path(ledgers.get("x_launch", X_LAUNCH_IDS))
        if launch.is_file():
            for pid in _read_json(launch).get("poem_ids", []):
                rows.append({"verse_ids": [str(pid)], "date": None, "src": "data/x_posted_ids.json"})
        for rec in _read_jsonl(Path(ledgers.get("post_log", POST_LOG)), required=True):
            if rec.get("channel") == "x" and rec.get("status") in ("posted", "ambiguous"):
                rows.append({"verse_ids": [str(rec.get("poem_id"))], "date": rec.get("date"),
                             "src": "post-log.jsonl (x)"})
    for rec in _read_jsonl(Path(ledgers.get("external", EXTERNAL_LEDGER)), required=False):
        if rec.get("channel") == channel and rec.get("status") in ("published", "posted"):
            rows.append({"verse_ids": [str(v) for v in rec.get("verse_ids", [])],
                         "date": rec.get("date"), "sha": rec.get("media_sha256"),
                         "format": rec.get("format"), "src": "external-publish-ledger.jsonl"})
    return rows


def _dedup(post, rep: Report, *, channel, verse_ids, media_sha, ledgers) -> None:
    rows = _posted_rows(channel, ledgers)
    ignore = {str(d) for d in post.get("dedup_ignore_dates") or []}
    hit = False
    for row in rows:
        if row.get("date") and str(row["date"]) in ignore:
            continue
        same = sorted(set(verse_ids) & set(row["verse_ids"]))
        if same:
            hit = True
            rep.fail("dedup", "verse_already_posted",
                     f"verse {', '.join(same)} already posted on {channel} "
                     f"({row['src']}{', ' + str(row['date']) if row.get('date') else ''})")
        if media_sha and row.get("sha") and row["sha"].lower() == media_sha:
            hit = True
            rep.fail("dedup", "media_already_posted",
                     f"this exact media (sha256 {media_sha[:12]}…) was already posted on {channel}")
        media = str(post.get("media_url") or "")
        if media and row.get("media") and row["media"] == media:
            hit = True
            rep.fail("dedup", "media_already_posted",
                     f"media {media} was already posted on {channel}")
    if not hit:
        rep.ok(f"not a duplicate on {channel}")


def _story_linkage(post, rep: Report, policy, fmt, verse_ids) -> None:
    rules = (policy.get("story_card_linkage") or {}).get(fmt)
    if not rules:
        return
    card_id = str(post.get("card_id") or "").strip()
    if not card_id:
        rep.fail("linkage", "missing_card_id", f"{fmt} post has no card_id")
        return
    if card_id in rules.get("rejected_card_ids", {}):
        rep.fail("linkage", "story_card_rejected",
                 f"{fmt} card {card_id} is rejected: {rules['rejected_card_ids'][card_id]}")
    required = rules.get("required_verse_ids", {}).get(card_id)
    if required is not None and sorted(set(verse_ids)) != sorted(set(required)):
        rep.fail("linkage", "story_card_verse_mismatch",
                 f"{fmt} card {card_id} must cite verses {', '.join(required)}; "
                 f"this post cites {', '.join(verse_ids) or 'none'}")
    elif required is not None:
        rep.ok(f"{fmt} card {card_id} cites the linked verses")


def _format_posted_before(fmt: str, ledgers: dict) -> bool:
    for rec in _read_jsonl(Path(ledgers.get("external", EXTERNAL_LEDGER)), required=False):
        if rec.get("format") == fmt and rec.get("status") in ("published", "posted"):
            return True
    for rec in _read_jsonl(Path(ledgers.get("post_log", POST_LOG)), required=True):
        if rec.get("format") == fmt and rec.get("status") == "posted":
            return True
    return False


_TRANSCODE_FLAGS = ("transcode", "transcoded", "will_transcode", "convert_to", "reencode", "reencoded")


def _resolve(p, base_dir: Path) -> Path:
    path = Path(str(p))
    return path if path.is_absolute() else base_dir / path


def _upload_bytes(post, rep: Report, *, base_dir: Path, manifest) -> tuple[str, Path | None]:
    """Hash the exact bytes that will be uploaded. Returns (sha256, path).

    upload_path, when given, is the final upload file; otherwise media_path is.
    A declared hash is never accepted in place of the file itself.
    """
    upload_path = post.get("upload_path")
    media_path = post.get("media_path")
    chosen = upload_path or media_path
    label = "upload_path" if upload_path else "media_path"
    if not chosen:
        if post.get("media_sha256"):
            rep.fail("signoff", "upload_file_missing",
                     "only a declared media_sha256 was given; the Design hash must be checked "
                     "against the exact file that will be uploaded")
        return "", None
    up = _resolve(chosen, base_dir)
    if not up.is_file():
        rep.fail("signoff", "upload_file_missing", f"{label} not found: {up}")
        return "", None
    upload_sha = sha256_file(up)

    transcode = [k for k in _TRANSCODE_FLAGS
                 if post.get(k) or (isinstance(manifest, dict) and manifest.get(k))]
    if transcode:
        rep.fail("signoff", "upload_transcoded",
                 f"post declares {', '.join(transcode)}: the bytes change after sign-off; "
                 "sign off the final upload file instead")
    # A format change (PNG -> JPEG) is caught by the hash itself: the Design
    # hash must equal the final upload bytes. If Design signed the final JPEG,
    # the hashes agree and the post may pass.
    return upload_sha, up


def _design_from_signoff(post, manifest, rep: Report, *, base_dir: Path, upload_path: Path | None):
    """Build a design_render_passed object from Design's design-signoff.json.

    Returns the object, or None after recording a failure.
    """
    sp = post.get("design_signoff_path") or (manifest.get("design_signoff_path")
                                             if isinstance(manifest, dict) else None)
    if not sp:
        rep.fail("signoff", "design_render_passed_missing",
                 "design_render_passed: missing from the manifest and no design_signoff_path given")
        return None
    path = _resolve(sp, base_dir)
    if not path.is_file():
        rep.fail("signoff", "design_signoff_unreadable", f"design_signoff_path not found: {path}")
        return None
    try:
        data = _read_json(path)
    except Exception as exc:
        rep.fail("signoff", "design_signoff_unreadable", f"{path}: {type(exc).__name__}: {exc}")
        return None
    entries = data.get("signoffs") if isinstance(data, dict) else data
    if isinstance(data, dict) and entries is None and "sha256" in data:
        entries = [data]
    if not isinstance(entries, list) or not entries:
        rep.fail("signoff", "design_signoff_unreadable", f"{path}: no signoffs[] entries")
        return None
    entries = [e for e in entries if isinstance(e, dict)]

    want = post.get("design_signoff_file") or (manifest.get("design_signoff_file")
                                               if isinstance(manifest, dict) else None)
    names = set()
    if want:
        names.add(Path(str(want)).name)
    elif upload_path is not None:
        names.add(upload_path.name)
        if post.get("media_path"):
            names.add(Path(str(post["media_path"])).name)
    matches = [e for e in entries if Path(str(e.get("file") or "")).name in names] if names else []
    if not matches and not want and len(entries) == 1:
        matches = entries
    if len(matches) != 1:
        rep.fail("signoff", "design_signoff_no_entry",
                 f"{path}: expected exactly one sign-off entry for "
                 f"{', '.join(sorted(names)) or 'the upload file'}, found {len(matches)}")
        return None
    e = matches[0]

    verdict = str(e.get("verdict") or "").strip().upper()
    if verdict != "PASS":
        rep.fail("signoff", "design_verdict_not_pass",
                 f"design-signoff.json verdict for {e.get('file')!r} is {e.get('verdict')!r}, not PASS")
        return None
    sha = str(e.get("sha256") or "").strip().lower()
    nested = e.get("design_render_passed") if isinstance(e.get("design_render_passed"), dict) else {}
    nested_sha = str(nested.get("image_sha256") or "").strip().lower()
    if nested_sha and sha and nested_sha != sha:
        rep.fail("signoff", "design_signoff_inconsistent",
                 f"design-signoff.json sha256 {sha[:12]}… differs from its "
                 f"design_render_passed.image_sha256 {nested_sha[:12]}…")
        return None
    sha = sha or nested_sha
    if nested and nested.get("passed") is not True:
        rep.fail("signoff", "design_verdict_not_pass",
                 "design-signoff.json design_render_passed.passed is not true")
        return None
    cv = e.get("check_verses") if isinstance(e.get("check_verses"), dict) else {}
    return {
        "passed": True,
        "approver": nested.get("approver", ""),
        "date": nested.get("date", ""),
        "image_sha256": sha,
        "_source": "design-signoff.json",
        "_bundle_commit": cv.get("commit"),
        "_corpus_hash": cv.get("corpus_hash"),
        "_bundle_sha256": cv.get("bundle_sha256"),
    }


def _signoffs(post, rep: Report, manifest, *, fmt, channel, verse_ids, media_sha, ledgers, base_dir: Path | None = None) -> None:
    if not isinstance(manifest, dict) or not manifest:
        rep.fail("signoff", "manifest_missing",
                 f"format {fmt!r} is not an established daily verse card/reel; "
                 "a sign-off manifest is required")
        return
    base_dir = base_dir or ROOT
    # Design signs off the exact bytes that will be uploaded.
    upload_sha, upload_file = _upload_bytes(post, rep, base_dir=base_dir, manifest=manifest)
    if not upload_sha and not media_sha:
        rep.fail("signoff", "media_hash_unavailable",
                 "new-format posts must provide media_path (or upload_path) so the uploaded "
                 "file hash can be checked")
    checks = [
        ("scholar_linkage_approved", False,
         "Scholar must confirm the story quotes or speaks directly to these exact verses"),
        ("design_render_passed", True, "Design must pass the exact rendered image"),
        ("chief_of_staff_final_check", True, "Chief of Staff must check the finished card"),
    ]
    for key, need_hash, why in checks:
        obj = manifest.get(key)
        from_signoff = False
        if key == "design_render_passed" and obj is None:
            obj = _design_from_signoff(post, manifest, rep, base_dir=base_dir,
                                       upload_path=upload_file)
            if obj is None:
                continue
            from_signoff = True
        ok, problem, sha = _signoff_ok(obj, need_hash=need_hash)
        if not ok:
            rep.fail("signoff", f"{key}_missing", f"{key}: {problem}. {why}")
            continue
        if key == "design_render_passed":
            if not upload_sha:
                rep.fail("signoff", "design_render_passed_hash_mismatch",
                         "cannot hash the exact upload file; design_render_passed cannot be verified")
                continue
            if sha != upload_sha:
                rep.fail("signoff", "design_render_passed_hash_mismatch",
                         f"design_render_passed signed {sha[:12]}… but the file that will be "
                         f"uploaded ({upload_file}) is {upload_sha[:12]}…")
                continue
        elif need_hash and media_sha and sha != media_sha:
            rep.fail("signoff", f"{key}_hash_mismatch",
                     f"{key} signed image {sha[:12]}… but the rendered file is {media_sha[:12]}…")
            continue
        if key == "scholar_linkage_approved":
            signed = manifest[key].get("verse_ids")
            if not isinstance(signed, list) or sorted(str(v) for v in signed) != sorted(set(verse_ids)):
                rep.fail("signoff", "scholar_linkage_verse_mismatch",
                         "scholar_linkage_approved must list verse_ids equal to the post's verses")
                continue
        if key == "design_render_passed" and from_signoff:
            extra = [f"{n}={obj[k]}" for n, k in (("bundle_commit", "_bundle_commit"),
                                                  ("corpus_hash", "_corpus_hash"),
                                                  ("bundle_sha256", "_bundle_sha256")) if obj.get(k)]
            rep.ok("design_render_passed (from design-signoff.json, verdict PASS"
                   + ("; " + ", ".join(extra) if extra else "") + ")")
            continue
        rep.ok(key)

    first = manifest.get("first_post_of_format")
    if first is None:
        first = not _format_posted_before(fmt, ledgers)
    if first:
        ok, problem, _ = _signoff_ok(manifest.get("owner_first_post_ok"), need_hash=False)
        if not ok:
            rep.fail("signoff", "owner_first_post_ok_missing",
                     f"first post of format {fmt!r}: owner_first_post_ok {problem}")
        else:
            rep.ok("owner_first_post_ok")


def run_eval(fixtures_dir: Path, *, verse_checker=None) -> tuple[bool, list[dict]]:
    index = _read_json(fixtures_dir / "eval-cases.json")
    results = []
    all_ok = True
    for case in index["cases"]:
        post_path = fixtures_dir / case["post"]
        try:
            post = _read_json(post_path)
            manifest = _read_json(fixtures_dir / case["manifest"]) if case.get("manifest") else None
            rep = evaluate(post, manifest=manifest, base_dir=fixtures_dir,
                           verse_checker=verse_checker, ledgers=case.get("ledgers") or {})
            status = "PASS" if rep.passed else "FAIL"
            reasons = sorted({f["reason"] for f in rep.failures})
        except Exception as exc:
            status, reasons = "FAIL", [f"exception:{type(exc).__name__}"]
        expect = case["expect"]
        good = status == expect and all(r in reasons for r in case.get("expect_reasons", []))
        all_ok &= good
        results.append({"case": case["name"], "kind": case["kind"], "expect": expect,
                        "got": status, "reasons": reasons, "ok": good})
    return all_ok, results


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Fail-closed pre-publish QA gate.")
    ap.add_argument("post", nargs="?", help="post descriptor JSON")
    ap.add_argument("--manifest", help="sign-off manifest JSON (new formats)")
    ap.add_argument("--json", action="store_true", help="print JSON report")
    ap.add_argument("--eval", action="store_true", help="run tests/fixtures/prepublish eval set")
    args = ap.parse_args(argv)

    if args.eval:
        ok, results = run_eval(ROOT / "tests" / "fixtures" / "prepublish")
        for r in results:
            print(f"{'OK ' if r['ok'] else 'BAD'} {r['kind']:4} {r['case']}: "
                  f"expected {r['expect']}, got {r['got']}"
                  + (f" ({', '.join(r['reasons'])})" if r["reasons"] else ""))
        print("EVAL " + ("OK" if ok else "FAIL"))
        return 0 if ok else 1

    if not args.post:
        ap.error("post descriptor JSON is required (or --eval)")
    try:
        post_path = Path(args.post)
        post = _read_json(post_path)
        manifest = _read_json(Path(args.manifest)) if args.manifest else None
        rep = evaluate(post, manifest=manifest, base_dir=post_path.resolve().parent)
    except Exception as exc:
        rep = Report(str(args.post))
        rep.fail("gate", "gate_error", f"{type(exc).__name__}: {exc}")
    print(json.dumps(rep.as_dict(), ensure_ascii=False, indent=2) if args.json else rep.human())
    return 0 if rep.passed else 1


if __name__ == "__main__":
    sys.exit(main())
