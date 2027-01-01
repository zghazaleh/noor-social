
/**
 * Daily Instagram feed card with the Design-passed collection template.
 *
 * Base: the live site renderer (renderer/instagram-card-svg.ts, vendored from
 * zghazaleh/Noor-Al-Hikmah-V1.1 server/utils/instagram-card-svg.ts). This module
 * starts from that SVG and applies only the passed template:
 *   - bottom scrim: transparent at y=900 -> rgba(0,0,0,0.45) at y=1350, drawn
 *     above the background layers and below the frame, rules and all text;
 *   - named collection: rule y=1062, poet baseline 1122, collection baseline
 *     1184, collection line #E8C47E at 100%;
 *   - no collection line: rule y=1100, poet baseline 1160.
 * Feed (4:5) only.
 */
import fs from "node:fs";
import path from "node:path";
import { buildInstagramCardSvg } from "./renderer/instagram-card-svg.ts";
import { renderSvgToPng } from "./renderer/og-svg.ts";

const DATA = path.resolve(__dirname, "data");

export const NAMED_COLLECTIONS: readonly string[] = [
  "المعلقات",
  "سقط الزند",
  "النونية",
  "البردة",
  "ترجمان الأشواق",
  "عنوان الحكم",
  "لزوم ما لا يلزم",
];

export const LAYOUT = {
  scrimStartY: 900,
  scrimEndY: 1350,
  scrimEndOpacity: 0.45,
  withLine: { ruleY: 1062, poetY: 1122, collectionY: 1184 },
  noLine: { ruleY: 1100, poetY: 1160 },
  collectionColor: "#E8C47E",
} as const;

type CollectionData = { namedWorks: string[]; collections: Record<string, string> };
type SplitData = { splits: Record<string, [string, string]> };

export function loadCollections(file = path.join(DATA, "collection-lines.json")): CollectionData {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

export function loadSplits(file = path.join(DATA, "display-splits.json")): SplitData {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

/** Collection line for a poem, or null. Only named works get a line. */
export function collectionLineFor(poemId: string, data: CollectionData = loadCollections()): string | null {
  const c = data.collections[String(poemId)];
  if (!c) return null;
  if (c === "ديوانه" || c === "ديوانها") return null;
  return NAMED_COLLECTIONS.includes(c) && data.namedWorks.includes(c) ? c : null;
}

const norm = (s: string) => s.replace(/\u0640/g, "").replace(/\s+/g, " ").trim();

/**
 * Display text for rendering. For ids with a Scholar split, returns the two
 * hemistichs separated by a newline, after checking the split matches the
 * stored text (tatweels removed, whitespace normalised). Throws on mismatch.
 */
export function displayTextFor(poemId: string, storedText: string, data: SplitData = loadSplits()): string {
  const split = data.splits[String(poemId)];
  if (!split) return storedText;
  const [a, b] = split;
  const midWord = a.endsWith("\u0640") && b.startsWith("\u0640");
  const joined = norm(a + (midWord ? "" : " ") + b);
  if (joined !== norm(storedText)) {
    throw new Error("display split for " + poemId + " does not match the stored text");
  }
  return a + "\n" + b;
}

const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

export function buildDailyCardSvg(
  arabic: string,
  poetName: string,
  options: { poemId: string; collection?: string | null },
): string {
  const collection = options.collection === undefined ? collectionLineFor(options.poemId) : options.collection;
  let svg = buildInstagramCardSvg(arabic, poetName, { poemId: options.poemId, format: "feed" });

  const dots = '  <rect width="1080" height="1350" fill="url(#igdots)"/>\n';
  if (!svg.includes(dots) || !svg.includes("  </defs>")) throw new Error("unexpected base SVG structure");
  const scrimDefs =
    '    <linearGradient id="bottomscrim" gradientUnits="userSpaceOnUse" x1="0" y1="' + LAYOUT.scrimStartY + '" x2="0" y2="' + LAYOUT.scrimEndY + '">\n' +
    '      <stop offset="0%" stop-color="#000000" stop-opacity="0"/>\n' +
    '      <stop offset="100%" stop-color="#000000" stop-opacity="' + LAYOUT.scrimEndOpacity + '"/>\n' +
    "    </linearGradient>\n  </defs>";
  svg = svg.replace("  </defs>", scrimDefs);
  svg = svg.replace(dots, dots + '  <rect width="1080" height="1350" fill="url(#bottomscrim)"/>\n');

  const ruleOld = '<line x1="500" y1="1096" x2="580" y2="1096"';
  if (!svg.includes(ruleOld)) throw new Error("footer rule missing");
  const ruleY = collection ? LAYOUT.withLine.ruleY : LAYOUT.noLine.ruleY;
  svg = svg.replace(ruleOld, '<line x1="500" y1="' + ruleY + '" x2="580" y2="' + ruleY + '"');

  const poetOld = '<text x="540" y="1156" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-weight="700" font-size="38"';
  if (!svg.includes(poetOld)) throw new Error("poet line missing");
  if (collection) {
    svg = svg.replace(poetOld, '<text x="540" y="' + LAYOUT.withLine.poetY + '" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-weight="700" font-size="38"');
    const marker = '<text x="540" y="' + LAYOUT.withLine.poetY + '"';
    const end = svg.indexOf("</text>", svg.indexOf(marker)) + "</text>".length;
    svg =
      svg.slice(0, end) +
      '\n  <text x="540" y="' + LAYOUT.withLine.collectionY + '" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-size="26" fill="' + LAYOUT.collectionColor + '" text-anchor="middle" direction="rtl">' +
      esc(collection) +
      "</text>" +
      svg.slice(end);
  } else {
    svg = svg.replace(poetOld, '<text x="540" y="' + LAYOUT.noLine.poetY + '" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-weight="700" font-size="38"');
  }
  return svg;
}

export function renderDailyCardPng(arabic: string, poetName: string, options: { poemId: string; collection?: string | null }): Buffer {
  return renderSvgToPng(buildDailyCardSvg(arabic, poetName, options), 1080);
}


