# Pre-publish QA gate

Fail-closed QA/QC for everything the social pipeline publishes: Instagram feed,
Instagram Stories, Instagram Reels and X drafts. Added after khabar card 1 went
out on 31 Dec 2026 with verses (201/202, the Mu'allaqa wine opening) that do not
relate to the al-Aghani story, and off-spec formatting.

## Run it

    python3 scripts/prepublish_gate.py POST.json [--manifest MANIFEST.json] [--json]
    python3 scripts/prepublish_gate.py --eval      # eval fixture set
    python3 -m unittest test_prepublish_gate.py -v

Exit 0 = PASS, exit 1 = FAIL. Any error is a FAIL.

## Post descriptor (POST.json)

| field | meaning |
|---|---|
| channel | instagram_feed, instagram_story, instagram_reel, x |
| format | daily_verse_card, daily_reel (established) or any new format, e.g. khabar |
| verse_ids | verse ids shown or cited by the post |
| caption | caption text |
| card_text | optional text rendered on the card; its Arabic lines are checked too |
| poet / poet_id | optional |
| media_path | rendered image/video; required for new formats |
| media_sha256 | optional; must match media_path |
| card_id | story-card number (khabar) |
| manifest / manifest_path | sign-off manifest for new formats |
| dedup_ignore_dates | queue dates whose own log rows are ignored (same-day retry) |
| upload_path | optional; the exact file whose bytes will be uploaded when it differs from media_path. The Design hash is checked against this file |
| design_signoff_path | optional; Design's design-signoff.json, used when the manifest has no design_render_passed |
| design_signoff_file | optional; entry file name to pick inside design-signoff.json when it holds several renders |
| transcode / transcoded / will_transcode / convert_to / reencode | optional; any truthy value fails closed (upload_transcoded) |

## Checks

1. **Verse integrity**
   - every verse id is on the live verified allowlist of 333
     (data/qa/verified-allowlist-333.json, snapshot of
     content/poems/authenticated-ids.json in Noor-Al-Hikmah-V1.1) and not on the
     hard denylist;
   - verse ids under a pending correction fail until the flag is cleared. Verse
     202 («الْحُصُّ») is pending; any post using 202, or containing «الْحُصُّ», fails;
   - held verses (held_verses in data/qa/gate-policy.json): 10, 612 and 616 are held pending Scholar's corrected citations and fail with held_verse until cleared. Scholar ruled on 31 Dec 2026 that 206, 221, 987, 995 and 1730 are not held.
   - Arabic lines in the caption and card_text go to the shared Scholar check
     through scripts/verse_check_adapter.py. This repo does not match verse text
     itself.
2. **Caption rules**
   - Arabic only. URLs, @handles, #hashtags, digits and punctuation are allowed;
     any other Latin text fails (Latin poet names, "Genre:", English CTAs,
     English translations);
   - banned phrases: 1,800+ / 1800+, "modern", full-poem / «القصيدة كاملة»
     promises, "translation"/"translated", Arberry;
   - excluded / held / quarantined poets: Mahmoud Darwish (excluded), Ahmad
     Shawqi and Abu al-Qasim al-Shabi (modern_rights_hold), Zaynab
     bint al-Tathriyya (quarantined), Nizar Qabbani (withdrawn). Checked by
     verse id, poet field and name in the text.
3. **Dedup** (per channel)
   - instagram_feed: post-log.jsonl rows with status posted;
   - instagram_story: post-log.jsonl story rows + external ledger;
   - instagram_reel: external ledger;
   - x: x-publish-ledger.jsonl (posted, ambiguous, pending),
     data/x_posted_ids.json, post-log.jsonl X rows;
   - data/qa/external-publish-ledger.jsonl records posts made outside this repo
     (khabar card 1 feed + story on 31 Dec 2026, reels 33 and 731). Append to it
     after any out-of-repo publish;
   - a missing or unparseable ledger fails closed.
4. **New-format sign-offs** (any format other than daily_verse_card / daily_reel).
   The manifest must contain:
   - scholar_linkage_approved: approved, approver, date, verse_ids (must equal
     the post's verse ids). Means the story quotes or speaks directly to these
     exact verses;
   - design_render_passed: passed, approver, date, image_sha256 of the exact
     rendered image;
   - chief_of_staff_final_check: approved, approver, date, image_sha256;
   - owner_first_post_ok: approved, approver, date, for the first post of a
     format. A format counts as already posted if the external ledger or
     post-log has a published row with that format; the manifest can force it
     with "first_post_of_format": true/false.

   Missing manifest, missing field, or a hash that differs from the rendered
   file = FAIL.
### Design sign-off and the exact upload bytes (agreed contract)

- design_render_passed must carry the SHA-256 of the **exact file that will be
  uploaded**. The field is design_render_passed.image_sha256 (the gate also
  accepts sha256 in that object). The gate computes the SHA-256 of the upload
  file itself and fails closed on a mismatch
  (design_render_passed_hash_mismatch).
- The upload file is upload_path when the post gives one, otherwise media_path.
  A declared media_sha256 without the file is not accepted for this check
  (upload_file_missing).
- If the manifest has no design_render_passed, the gate reads Design's
  design-signoff.json from design_signoff_path (on the post or in the
  manifest). It uses the entry whose file matches the upload file name (or
  design_signoff_file), or the only entry if there is one. It requires verdict
  = PASS (design_verdict_not_pass otherwise), and takes the hash from the
  entry's sha256. If the entry also has design_render_passed.image_sha256, the
  two must be equal (design_signoff_inconsistent). When present,
  check_verses.commit, check_verses.corpus_hash and check_verses.bundle_sha256
  are recorded in the pass line of the report.
- The sign-off file path still needs Design's human sign-off: approver and date
  inside the entry's design_render_passed. The visual QA tool leaves them empty
  on purpose, so its raw output fails until Design fills them in.
- Transcoding after sign-off fails closed. If the publisher converts the file
  (for example PNG to JPEG), the uploaded bytes differ from the signed bytes
  and the hash check fails. A publisher that converts must either upload the
  signed file unchanged, or have Design sign off the final converted file and
  point upload_path at it. A post or manifest that declares transcode,
  transcoded, will_transcode, convert_to or reencode fails with
  upload_transcoded.
- Missing Design sign-off (no design_render_passed in the manifest and no
  design_signoff_path) fails with design_render_passed_missing.

Fields Design's visual QA tool (PR #25, tools/visual-qa/) writes today in
renders/design-signoff.json: top level tool, tool_version, signoffs[]; per
entry file, sha256, verdict, checks[], tool_version, timestamp,
check_verses.{provider, commit, corpus_hash, bundle_sha256}, and
design_render_passed.{passed, approver, date, image_sha256}.

5. **Story-card linkage list** (data/qa/gate-policy.json): khabar cards 5, 6, 8
   are rejected; khabar card 1 must cite verses 212 and 214; khabar card 2 must
   cite 226 only.

## Dependency: shared Scholar verse check

The verse text check is owned by Noor Literary Scholar and hosted by Noor
Product in zghazaleh/Noor-Al-Hikmah-V1.1:

    shared/qa/check-verses.ts
    npx tsx shared/qa/check-verses-cli.ts <file>   # JSON on stdout, exit 1 on fail

scripts/verse_check_adapter.py writes the NFC-normalised Arabic lines to a temp
file and runs that CLI. It fails closed if the repo or CLI is missing, the
process cannot start, times out, returns non-JSON, exits non-zero, does not
clearly say pass, or reports a diacritics-only mismatch.

Environment:
- NOOR_APP_REPO: app repo checkout (default /workspace/ng-reports/app)
- NOOR_VERSE_CHECK_CLI: CLI path relative to the app repo (default shared/qa/check-verses-cli.ts)
- NOOR_VERSE_CHECK_TIMEOUT: seconds (default 120)

As of this PR the CLI is not in the app repo yet, so every real gate run fails
with verse_check_unavailable. The eval tests mock the adapter.

The adapter sends every Arabic line, including Arabic attributions and story
prose. The CLI contract for non-verse Arabic lines and for input file format
still needs confirming with Scholar.

## Where it is hooked

- post_today.py run(): after the existing caption checks and before the
  already-posted skip, dry-run output, Instagram publish and X cross-post. A
  gate failure logs status miss / reason prepublish_gate_failed and returns 1.
  Instagram is checked as instagram_feed. If X is enabled, the X text is also
  checked as channel x, and an X failure blocks the run.
- Not hooked (outside this repo): the manual khabar publisher
  (noor-growth-drafts/khabar-cards/publish_khabar1.py) and the reel publishers
  (noor-growth-drafts/reels/publish/*.py). They must call
  python3 scripts/prepublish_gate.py POST.json before creating a container.
  Instagram Stories published by post_today.py are not a separate publish step
  today; a story descriptor should use channel instagram_story.

## Before merging

- The shared verse check must be installed and reachable from the runner.
  GitHub Actions does not have the private app repo checked out.
- Queued daily captions on main still carry Latin poet names, "Genre:" and
  English CTA lines, and several still say "Read the full qasida". The gate
  fails them under the Arabic-only rule (since 30 Dec). Captions must be
  rewritten in Arabic before this hook can ship, or daily posting stops.
- CI runs only test_post_today.py. docs/ci-prepublish-gate.patch adds
  test_prepublish_gate.py to .github/workflows/ci.yml (needs workflow scope).
