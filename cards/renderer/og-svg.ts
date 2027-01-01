import { Resvg } from "@resvg/resvg-js";
import path from "path";
import fs from "fs";
import { escapeXml, truncate } from "./seo-content";

const FONT_DIR = path.resolve(__dirname, "..", "fonts");
const EXPECTED_FONT_FILES = [
  path.join(FONT_DIR, "Lora-VF.ttf"),
  path.join(FONT_DIR, "Amiri-Regular.ttf"),
  path.join(FONT_DIR, "Amiri-Bold.ttf"),
];
const FONT_FILES = EXPECTED_FONT_FILES.filter((p) => fs.existsSync(p));
const MISSING_FONT_FILES = EXPECTED_FONT_FILES.filter((p) => !fs.existsSync(p));
if (MISSING_FONT_FILES.length > 0) {
  console.warn(
    `[og-svg] Missing brand font file(s); social-share PNGs will fall back to system fonts: ${MISSING_FONT_FILES.join(", ")}`,
  );
}

const TEAL = "#1A5F5F";
const GOLD = "#D4A054";
const CREAM = "#F8F3E9";
const DARK = "#0F2F2F";

export function buildBlogOg(
  title: string,
  dateLabel: string,
  readingTime: number,
): string {
  const safe = escapeXml(truncate(title, 90));
  const titleSize = safe.length > 60 ? 52 : safe.length > 40 ? 60 : 72;
  return svgFrame(
    `<text x="80" y="200" font-family="Lora, Georgia, serif" font-weight="700" font-size="${titleSize}" fill="${CREAM}" lengthAdjust="spacing">
       ${wrapText(safe, titleSize, 1040)}
     </text>
     <text x="80" y="540" font-family="Lora, Georgia, serif" font-size="28" fill="${GOLD}" opacity="0.9">
       ${escapeXml(dateLabel)} · ${readingTime} min read
     </text>`,
  );
}

export function buildPoetOg(
  nameArabic: string,
  nameEn: string,
  subtitle?: string,
): string {
  const ar = escapeXml(truncate(nameArabic, 40));
  const en = escapeXml(truncate(nameEn, 52));
  const sub = subtitle ? escapeXml(truncate(subtitle, 64)) : "";
  const arSize = ar.length > 18 ? 76 : 100;
  return svgFrame(
    `<text x="600" y="290" font-family="Amiri, 'Noto Naskh Arabic', serif" font-weight="700" font-size="${arSize}" fill="${CREAM}" text-anchor="middle" direction="rtl">${ar}</text>
     <text x="600" y="365" font-family="Lora, Georgia, serif" font-weight="700" font-size="42" fill="${GOLD}" text-anchor="middle">${en}</text>
     ${
       sub
         ? `<text x="600" y="420" font-family="Lora, Georgia, serif" font-size="26" fill="${CREAM}" opacity="0.75" text-anchor="middle">${sub}</text>`
         : ""
     }`,
  );
}

export function buildPoemOg(arabic: string, poetName: string): string {
  const lines = arabic.split(/\n+/).slice(0, 4);
  const safeLines = lines.map((l) => escapeXml(truncate(l, 60)));
  const lineSize = safeLines.some((l) => l.length > 40) ? 44 : 56;
  const startY = 200;
  const lineH = lineSize + 18;
  const versesSvg = safeLines
    .map(
      (l, i) =>
        `<text x="1120" y="${startY + i * lineH}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-size="${lineSize}" fill="${CREAM}" text-anchor="end" direction="rtl">${l}</text>`,
    )
    .join("\n");
  return svgFrame(
    `${versesSvg}
     <text x="1120" y="540" font-family="Amiri, serif" font-size="30" fill="${GOLD}" text-anchor="end" direction="rtl">— ${escapeXml(poetName)}</text>`,
  );
}

function svgFrame(inner: string): string {
  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="${TEAL}"/>
      <stop offset="100%" stop-color="${DARK}"/>
    </linearGradient>
    <pattern id="dots" width="60" height="60" patternUnits="userSpaceOnUse">
      <circle cx="30" cy="30" r="1.5" fill="${GOLD}" opacity="0.15"/>
    </pattern>
  </defs>
  <rect width="1200" height="630" fill="url(#bg)"/>
  <rect width="1200" height="630" fill="url(#dots)"/>
  <rect x="60" y="60" width="1080" height="510" fill="none" stroke="${GOLD}" stroke-width="1.5" opacity="0.55" rx="8"/>
  ${inner}
  <g transform="translate(80, 580)">
    <circle cx="0" cy="-8" r="14" fill="${GOLD}"/>
    <text x="28" y="-2" font-family="Lora, Georgia, serif" font-weight="700" font-size="22" fill="${CREAM}">Noor Al Hikmah</text>
    <text x="28" y="22" font-family="Lora, Georgia, serif" font-size="16" fill="${CREAM}" opacity="0.7">nooralhikmah.com</text>
  </g>
</svg>`;
}

export function renderSvgToPng(svg: string, width = 1200): Buffer {
  const resvg = new Resvg(svg, {
    fitTo: { mode: "width", value: width },
    background: TEAL,
    font: {
      loadSystemFonts: true,
      fontFiles: FONT_FILES,
      defaultFontFamily: "Lora",
      serifFamily: "Lora",
      sansSerifFamily: "Lora",
    },
  });
  return Buffer.from(resvg.render().asPng());
}

// Naïve word wrap for SVG text — splits on spaces into <tspan> rows.
function wrapText(text: string, fontSize: number, maxWidth: number): string {
  // 0.62 leaves slack for serif glyphs and substitution fonts when the SVG is
  // rasterised by social-card crawlers / our own PNG renderer.
  const charsPerLine = Math.floor(maxWidth / (fontSize * 0.62));
  const words = text.split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if ((cur + " " + w).trim().length <= charsPerLine) {
      cur = (cur + " " + w).trim();
    } else {
      if (cur) lines.push(cur);
      cur = w;
    }
  }
  if (cur) lines.push(cur);
  const max = lines.slice(0, 4);
  return max
    .map(
      (l, i) =>
        `<tspan x="80" dy="${i === 0 ? 0 : fontSize + 16}">${l}</tspan>`,
    )
    .join("");
}
