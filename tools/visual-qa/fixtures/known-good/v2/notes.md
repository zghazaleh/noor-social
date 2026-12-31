# Khabar cards v2

Local renders only. Original files are unchanged. All rendered verse text and tashkeel match \`/workspace/Noor-Al-Hikmah-V1.1/content/poems/poems-base.json\`.

- **Card 1:** uses the Scholar's trimmed excerpt from al-Aghani, vol. 11, exactly as supplied, including brackets, quotation marks and ellipses. The approved bridge «ففي ذلك يقول عمرو بن كلثوم:», verses 212 and 214, poet and source line are unchanged.
- **Card 3:** uses the Scholar's bridge «فأنشد مدحتَه التي يقول فيها:» and only verse 341. Its original story and footer are unchanged.
- **Card 3b:** identical to card 3 except that it shows verse 341 followed by verse 356.

## Measured typography

The 1080×1350 and 1080×1920 exports of each card use the same font sizes.

| Element | Font | Card 1 | Card 3 | Card 3b |
| --- | --- | --- | --- | --- |
| Kicker «خبر» | IBM Plex Sans Arabic 400 | 30px | 30px | 30px |
| Story | IBM Plex Sans Arabic 400, width 860px, centred | 37px / 66.6px (1.8), 3 lines | 40px / 72px (1.8), 2 lines | 40px / 72px (1.8), 2 lines |
| Bridge | Amiri 400 | 36px | 36px | 36px |
| Verse | Amiri 400, line-height 2.1 | 72px / 151.2px | 76px / 159.6px | 72px / 151.2px |
| Poet | Amiri 400 | 40px | 40px | 40px |
| Source | IBM Plex Sans Arabic 400 | 26px | 26px | 26px |
| «نور الحكمة» mark | Amiri 400 | 30px | 30px | 30px |

Card 1's story needs four lines at 40px within the existing column width and safe margins. It therefore uses 37px, the largest size measured in 0.5px steps that fits the target of three lines. The optional data field \`storyTargetLines\` sets this target. Stories otherwise start at 40px and support up to five lines, shrinking as needed to a minimum of 32px. Square-bracket glosses, including their brackets, use the same ink at 75% opacity.

Arabic letter-spacing is 0. A single bayt starts at 76px, two bayts at 72px; both can shrink to 60px if needed. Three bayts use 56px. If content cannot fit, the template reports an error rather than truncating or wrapping a hemistich.

## Layout

- All sections share the centre axis x=540. The verse block is 880px wide (x=100–980); sadr text ends flush at x=980 and ʿajuz text begins flush at x=100.
- Gold rule: 200×2px. Single-bayt cards frame the verse with this rule above it and a shorter centred 80×2px gold rule below it, with slightly more space between sections.
- Verse gaps are measured between visible glyphs, including tashkeel: **8px** between hemistichs (20px for a single bayt) and **56px** between bayts. The verse CSS line-height remains 2.1; negative layout margins remove unused leading, while overflow remains visible so no glyphs are clipped.
- Stacks are vertically centred. The 9:16 dark cards have a full-bleed #1C1C1E background and no inner card or border.
- Gold geometric watermark: **5% opacity** in both themes.

## Contrast

| Text | Parchment #F7F5F0 | Dark #1C1C1E |
| --- | --- | --- |
| Verse and wordmark (#1C1C1E / #F7F5F0) | 15.62:1 | 15.62:1 |
| Story (#1C1C1E / #F2F0EB at 85%) | 10.02:1 | 11.06:1 |
| Story gloss (#1C1C1E / #F2F0EB at 75%) | 7.13:1 | 8.87:1 |
| Kicker, bridge and poet (#8C6528 / #D4A054) | 4.81:1 | 7.26:1 |
| Source (#6B6B6B / #ABABAB) | 4.89:1 | 7.41:1 |

Over the watermark, the lowest contrast is 4.64:1. All text meets at least 4.5:1.

## Safe zones and clipping

Bounds below are actual pixels from transparent content layers.

| Render | Canvas | Visible content (left, top, right, bottom) | Top / bottom margin | Safe area | Result |
| --- | --- | --- | --- | --- | --- |
| Card 1, 4:5 parchment | 1080×1350 | 103, 109, 979, 1241 | 109 / 109 | x 96–984, y 96–1254 | Pass |
| Card 1, 9:16 dark | 1080×1920 | 103, 362, 979, 1558 | 362 / 362 | x 0–1080, y 250–1670 | Pass |
| Card 3, 4:5 parchment | 1080×1350 | 104, 220, 978, 1130 | 220 / 220 | x 96–984, y 96–1254 | Pass |
| Card 3, 9:16 dark | 1080×1920 | 104, 454, 978, 1466 | 454 / 454 | x 0–1080, y 250–1670 | Pass |
| Card 3b, 4:5 parchment | 1080×1350 | 104, 115, 978, 1235 | 115 / 115 | x 96–984, y 96–1254 | Pass |
| Card 3b, 9:16 dark | 1080×1920 | 104, 368, 978, 1552 | 368 / 368 | x 0–1080, y 250–1670 | Pass |

All 20 hemistichs across the six renders occupy exactly one line. Pixel checks confirm that adjacent verse lines and their tashkeel do not overlap or clip, and rendered text matches the data. Additional tests in both sizes and both themes passed for a five-line story at 40px, a long test hemistich reduced to 66.5px, whitespace normalisation and an absent bridge.

All six renders were visually reviewed at 390px wide. The stories, including card 1's gloss, and the verse text are legible in both themes. The source line is the smallest text but remains readable.

## Rebuild

Run `node /workspace/noor-growth-drafts/khabar-cards/v2/render-v2.js`. It reads `data-v2.json`, including the optional `bridge` field. Opening either HTML template directly shows card 1; append `?theme=dark` or `?theme=parchment` to switch themes. If a bridge is absent, `?bridgePlaceholder=1` shows a clearly labelled placeholder.

The before image in `before-after-card1.png` is the screenshot of the posted card supplied by the owner.
