## Visual QA gate (v1)

Tool: `noor-visual-qa` in `zghazaleh/noor-social`, at `tools/visual-qa/`. Node + puppeteer-core driving the box/CI Chrome, with Pillow for pixel checks. It renders a fixed matrix and returns a JSON report, exit code 0 (PASS) or 1 (FAIL), a contact sheet PNG, per-check screenshots of every failure, and `renders/design-signoff.json`.

### Render matrix

| Surface | Sizes | Themes |
| --- | --- | --- |
| Cards / Reels (HTML template + data JSON) | 1080×1350 (4:5), 1080×1920 (9:16) | parchment, dark |
| Website (URL or list of pages) | 320, 360, 375, 390, 430, 1440 wide | light (`default`), dark (`default-dark`), andalusian-parchment, damascus-night, cordoba-emerald, dawn-rosewater (set through `localStorage["noor-theme"]`) |
| Expo web export | 375, 393, 430 wide | light, dark (set through `noor_hikmah_settings.darkMode`) |

Card data reaches the template as `?theme=…&d=<encodeURIComponent(JSON)>`, the convention of the khabar templates. `--template-9x16` gives a separate 9:16 template. Data may be one card, an array of cards (keyed by `rank`), or an object keyed by card id.

### Checks and thresholds

| # | Check | Rule | Applies to |
| --- | --- | --- | --- |
| 1 | Hemistich wrap | Every element with `data-hemistich` (value `sadr` or `ajuz`) renders on exactly one line box. Fallback selectors when nothing is marked: `.hemistich`, `.hem`, `.sadr`, `.ajuz`. | all |
| 2 | Tashkeel clipping | The ink box of every Arabic text element (glyph bounds from canvas text metrics) must not cross an ancestor with `overflow` other than `visible`, `clip-path`, ellipsis or line clamp. Elements parked fully outside a clipping container (off-screen carousel slides) are ignored. Verse line-height must be at least 1.9 × font size. | all |
| 3 | Contrast | Every text node is at least 4.5:1 against its computed background. Large text (24px or more, or bold 18.66px or more) needs 3:1. When the background is a gradient, an image, or painted by a sibling layer, the ratio is confirmed from pixels. | all |
| 4 | Arabic typography | Arabic letter-spacing is 0 (`normal` counts as 0). Every hemistich's font-family includes Amiri. | all |
| 5 | Watermark | Elements marked `data-watermark` have effective opacity of 0.06 or less. Fallback: `.khatam`, `.grain`, `.watermark`. | all |
| 6 | Overflow | No horizontal scroll. No visible painted element extends past the left or right viewport edge. On cards, none extends past the top or bottom either. | all |
| 7 | Safe zones | 4:5: content ink stays inside 96px margins on all sides. 9:16: content stays inside the central 1080×1420 zone (250px clear at top and bottom). Content bounds come from a content-only render (`?layer=content`, transparent background) when the template supports it, otherwise from DOM ink. | cards |
| 8 | Verse text fidelity | Text and `data-verse-id` are read from each `[data-verse-id]` element (hemistichs joined by newlines) and passed to the injectable `checkVerses` provider. See below. | cards (and any page with `data-verse-id`) |
| 9 | Alignment | Card stack elements (kicker, story, bridge, rules, verse block, poet, source, wordmark, ornaments) share one centre axis within 2px. The axis is the verse block's centre. Each line of a stack element is checked too. The stagger is exempt from centring, but each sadr must be right-aligned and each ʿajuz left-aligned within its block (6px tolerance), and the edges must line up across bayts. A story whose text runs use more than one colour fails as `story-colour-mix`. | cards |
| 10 | Controls | Duplicate controls (same `data-testid`, or the same control rendered twice in the same place) fail. Tap targets smaller than 44×44px fail. Inline text links, and visually hidden `.sr-only` links, are exempt. | web, app |

Alignment uses the text layout boxes (advance boxes), not glyph ink, because side bearings move ink edges by several pixels without any layout error.

### Check 8: verse fidelity adapter

Design does not match verse text itself. The Literary Scholar owns `check_verses()`, shipped by Product as a self-contained bundle. The default provider runs `node qa/dist/check-verses.bundle.mjs <file>`. It looks for the bundle in this order: `--check-verses-bundle`, `$NOOR_CHECK_VERSES_BUNDLE`, `<noor-social>/qa/dist/` (the pinned copy), then `<Noor-Al-Hikmah-V1.1>/qa/dist/`.

- Each extracted verse is written as NFC plain text to a temp file and checked on its own. A non-zero exit, a verdict that is not a clear pass, or non-JSON output is a FAIL. If the provider reports verse ids, they must include the element's `data-verse-id`.
- Failures are reported by kind: `vowel_marks_mismatch` (tashkeel/diacritics) is kept separate from `not_in_corpus` (not in the 333), plus `id_mismatch` and `fail`.
- If the bundle is missing or cannot run, check 8 **fails closed** with `check_verses() not available`. A card that shows hemistichs but has no `data-verse-id` also fails check 8.
- `--check-verses stub` uses a local stub. It is only for the regression fixtures and is never a sign-off.

### Design sign-off and image hash

Every rendered PNG's SHA-256 is stored in `report.json`. `renders/design-signoff.json` holds one entry per render:

`{file, sha256, verdict, checks[], tool_version, timestamp, check_verses: {provider, commit, corpus_hash, bundle_sha256}, design_render_passed: {passed, approver, date, image_sha256}}`

`verdict` is PASS only if every check passes. The hash covers the exact PNG bytes, so any change to the image breaks the match.

Gap with noor-social PR #23: its pre-publish gate does not read `design-signoff.json`. It reads `design_render_passed` inside the post's sign-off manifest, and requires `passed: true`, a non-empty `approver`, an ISO `date`, and an `image_sha256` equal to the media file's hash. The nested `design_render_passed` object above matches that shape, but `approver` and `date` are left empty on purpose: the automated verdict is not Design's human sign-off. Design copies the entry into the manifest and adds approver and date after reviewing it. Also, the gate hashes the published media file. If that is a JPEG converted from the PNG, its hash will differ from the PNG hash recorded here.

### How to run

```bash
cd tools/visual-qa && npm ci
node src/cli.mjs card --template khabar-4x5-v2.html --template-9x16 khabar-9x16-v2.html --data data-v2.json --out out/cards
node src/cli.mjs web --url https://nooralhikmah.com/ --url https://nooralhikmah.com/today --out out/web
node src/cli.mjs web --pages pages.txt --out out/web
node src/cli.mjs app --export path/to/web-export --routes / --out out/app
node src/cli.mjs fixtures          # regression fixtures; exit 0 only if every expectation holds
node fixtures/adapter/adapter-test.mjs   # check 8 adapter tests
```

### Human meaning check

The gate cannot tell whether a story or caption belongs with the verses on the card. For Chief of Staff's final review, every render gets:

1. a side-by-side image: the render next to the previously approved render (`--reference`), or next to the posted version;
2. one line, written by a person, explaining how the story or caption links to these exact verses.

Both are collected in `meaning-check/meaning-check.json` (`--meaning` pre-fills the lines). A render is not ready for review until that line is filled in and the Scholar has confirmed the linkage.

### Regression fixtures

Known bad, which must FAIL: the original posted card 1 template and data; a wrapped hemistich; clipped tashkeel (overflow hidden, line-height 1.2); 2.4:1 contrast pills; a 10% watermark. Known good, which must PASS: the v2 khabar cards (1, 3, 3b × 4 formats/themes), plus an unmodified synthetic control.
