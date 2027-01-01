
/**
 * Render one daily feed card with the collection template.
 *   npx tsx cards/render-daily-card.ts --id <poem_id> --arabic-file <utf8 file> --poet <arabic name> --out <file.png>
 * The Arabic text file holds the stored verse text byte-for-byte; display-only
 * splits (124, 612, 616) are applied here.
 */
import fs from "node:fs";
import { buildDailyCardSvg, collectionLineFor, displayTextFor } from "./daily-card.ts";
import { renderSvgToPng } from "./renderer/og-svg.ts";

const args = process.argv.slice(2);
const get = (k: string) => {
  const i = args.indexOf(k);
  return i >= 0 ? args[i + 1] : undefined;
};
const id = get("--id");
const arabicFile = get("--arabic-file");
const poet = get("--poet");
const out = get("--out");
if (!id || !arabicFile || !poet || !out) {
  console.error("usage: --id <poem_id> --arabic-file <file> --poet <arabic name> --out <file.png>");
  process.exit(2);
}
const stored = fs.readFileSync(arabicFile, "utf8").replace(/\n$/, "");
const display = displayTextFor(id, stored);
const collection = collectionLineFor(id);
const svg = buildDailyCardSvg(display, poet, { poemId: id, collection });
fs.writeFileSync(out.replace(/\.png$/, ".svg"), svg);
fs.writeFileSync(out, renderSvgToPng(svg, 1080));
console.log(JSON.stringify({ id, poet, collection, splitApplied: display !== stored, out }));

