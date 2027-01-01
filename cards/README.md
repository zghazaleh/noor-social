# Daily card: collection line + bottom scrim

Design-passed template for the daily Instagram feed card (1080x1350).

`renderer/` is a vendored copy of the live site renderer from
`zghazaleh/Noor-Al-Hikmah-V1.1` (`server/utils/instagram-card-svg.ts`,
`server/utils/og-svg.ts`). The only change to the vendored code is the font
directory in `og-svg.ts`, which now points at `cards/fonts` next to the
renderer instead of `<cwd>/server/assets/fonts`. `seo-content.ts` is reduced
to `escapeXml` and `truncate`, the only helpers the card uses.

`daily-card.ts` starts from that SVG and applies the template:

- bottom scrim from transparent at y=900 to rgba(0,0,0,0.45) at y=1350, above the background and below the frame and text;
- named collection: rule y=1062, poet baseline 1122, collection baseline 1184, #E8C47E at 100%;
- no collection line: rule y=1100, poet baseline 1160.

`data/collection-lines.json` holds only the poem ids whose `collectionAr` is a
named work (المعلقات، سقط الزند، النونية، البردة، ترجمان الأشواق، عنوان الحكم، لزوم ما لا يلزم),
taken from the Literary Scholar handoff. ديوانه, ديوانها, any other label and a
missing id all get no line.

`data/display-splits.json` holds the Scholar display-only hemistich splits for
124, 612 and 616. They are applied at render time only and checked against the
stored text; stored verse text is not changed.

## Render

    npm ci --prefix cards
    cd cards && npx tsx render-daily-card.ts --id <poem_id> --arabic-file <stored verse text> --poet <Arabic poet name> --out <card.png>

## Tests

    npm ci --prefix cards
    pip install pillow
    python3 -m unittest test_daily_card.py -v

Without Node or the cards dependencies, the card tests are skipped.

## Not wired to publishing

Instagram fetches `https://nooralhikmah.com/cards/{id}.png`, which the site
renders. `post_today.py` is unchanged, so merging this does not change the
posted image until the site serves cards rendered with this template (or the
publisher is pointed at images produced here).
