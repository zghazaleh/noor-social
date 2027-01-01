import { escapeXml } from "./seo-content";
import { renderSvgToPng } from "./og-svg";

/**
 * Public Instagram share cards for Growth (`noor-social` `post_today.py`).
 *
 * CARD_BASE_URL=https://nooralhikmah.com/
 * card_path=cards/{id}.png
 *
 * Default feed card is 4:5 (1080×1350), Arabic-first app art. Optional Story
 * variant is 9:16 (1080×1920) via `?format=story` or `/cards/{id}/story.png`.
 * Palettes rotate through the authentic two-color PoemCard / ShareCard /
 * theme.ts gradients, with a warm accent glow. Brand only: verse, poet,
 * "Noor Al Hikmah", nooralhikmah.com — no personal byline.
 */
export const INSTAGRAM_CARD_WIDTH = 1080;
export const INSTAGRAM_FEED_HEIGHT = 1350;
export const INSTAGRAM_STORY_HEIGHT = 1920;
/** @deprecated Square size kept only so older imports fail loudly in tests. */
export const INSTAGRAM_CARD_SIZE = INSTAGRAM_CARD_WIDTH;

export type InstagramCardFormat = "feed" | "story";

export interface InstagramPalette {
  id: string;
  colors: [string, string];
  mid: string;
  glow: string;
}

/**
 * Eight rotating two-color palettes taken from the iOS app:
 * theme.ts Gradients, PoemCard genre pairs, and ShareCard styleOptions.
 * Each pair is intentionally high-contrast so cards never read as mono.
 */
export const INSTAGRAM_CARD_PALETTES: readonly InstagramPalette[] = [
  {
    id: "wisdom_gold_teal",
    colors: ["#D4A054", "#1A5F5F"],
    mid: "#8A6B3A",
    glow: "#F2D08A",
  },
  {
    id: "love_rose_gold",
    colors: ["#8B4557", "#D4A054"],
    mid: "#A86A4A",
    glow: "#F2D08A",
  },
  {
    id: "mystical_teal_indigo",
    colors: ["#1A5F5F", "#2E3A59"],
    mid: "#243F5C",
    glow: "#D4A054",
  },
  {
    id: "nature_sage_deep",
    colors: ["#4A7C59", "#1A3A4A"],
    mid: "#2E5A4E",
    glow: "#D4A054",
  },
  {
    id: "ritha_plum_rose",
    colors: ["#4A3C5C", "#8B4557"],
    mid: "#6A4058",
    glow: "#D4A054",
  },
  {
    id: "fakhr_burgundy_gold",
    colors: ["#5C3A3A", "#C79A52"],
    mid: "#8A5A3A",
    glow: "#F2D08A",
  },
  {
    id: "madih_slate_gold",
    colors: ["#3A4A5C", "#D4A054"],
    mid: "#7A6A4A",
    glow: "#F2D08A",
  },
  {
    id: "share_modern_navy_teal",
    colors: ["#1E3A5F", "#7FA9A9"],
    mid: "#3A6A78",
    glow: "#D4A054",
  },
];

const GOLD = "#D4A054";
const CREAM = "#F8F3E9";
/** Warm off-white so brand and poet stay readable on gold-heavy palettes. */
const IVORY = "#FBF6EA";

const BORDER = 40;
const INNER_PAD = 36;
/** Measured Amiri advance after stripping tashkeel (poem 1 hemistich at 80px ≈ 812px). */
const ARABIC_ADVANCE = 0.39;
/** Keep each hemistich inside ~86% of the gold inner frame. */
const HEMISTICH_FRAME_RATIO = 0.86;

export function paletteForPoemId(poemId: string): InstagramPalette {
  const n = Number.parseInt(poemId, 10);
  const idx = Number.isFinite(n)
    ? Math.abs(n) % INSTAGRAM_CARD_PALETTES.length
    : 0;
  return INSTAGRAM_CARD_PALETTES[idx]!;
}

export function cardDimensions(format: InstagramCardFormat = "feed"): {
  width: number;
  height: number;
} {
  return {
    width: INSTAGRAM_CARD_WIDTH,
    height: format === "story" ? INSTAGRAM_STORY_HEIGHT : INSTAGRAM_FEED_HEIGHT,
  };
}

/** Combining marks do not take a full glyph cell in Amiri. */
function visualLength(s: string): number {
  return s.replace(/[\u064B-\u065F\u0670\u0640]/g, "").length;
}

function wrapLine(line: string, maxChars: number): string[] {
  if (visualLength(line) <= maxChars) return [line];
  const words = line.split(/\s+/).filter(Boolean);
  const rows: string[] = [];
  let cur = "";
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (visualLength(next) <= maxChars) {
      cur = next;
    } else {
      if (cur) rows.push(cur);
      cur = w;
    }
  }
  if (cur) rows.push(cur);
  return rows.length > 0 ? rows : [line];
}

function verseBand(format: InstagramCardFormat): { top: number; bottom: number } {
  if (format === "story") {
    return { top: 400, bottom: 1500 };
  }
  return { top: 260, bottom: 1060 };
}

function maxHemistichWidth(): number {
  const innerFrame = INSTAGRAM_CARD_WIDTH - BORDER * 2;
  const padded = INSTAGRAM_CARD_WIDTH - (BORDER + INNER_PAD) * 2;
  return Math.min(padded, Math.round(innerFrame * HEMISTICH_FRAME_RATIO));
}

function hemistichFits(line: string, fontSize: number): boolean {
  return visualLength(line) * fontSize * ARABIC_ADVANCE <= maxHemistichWidth();
}

function charsPerLine(fontSize: number): number {
  return Math.max(8, Math.floor(maxHemistichWidth() / (fontSize * ARABIC_ADVANCE)));
}

export function fitVerse(
  arabic: string,
  format: InstagramCardFormat,
): {
  lines: string[];
  fontSize: number;
  lineHeight: number;
} {
  const hemistichs = arabic
    .split(/\n+/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);
  const band = verseBand(format);
  const maxHeight = band.bottom - band.top;
  const startSize = format === "story" ? 86 : 80;
  const floorSize = 36;

  // Prefer one balanced line per classical hemistich (shatr).
  for (let size = startSize; size >= floorSize; size -= 2) {
    const lineHeight = Math.round(size * 2.25);
    if (
      hemistichs.every((line) => hemistichFits(line, size)) &&
      hemistichs.length * lineHeight <= maxHeight
    ) {
      return { lines: hemistichs, fontSize: size, lineHeight };
    }
  }

  // Only wrap if a hemistich still cannot fit at the floor size.
  for (let size = startSize; size >= floorSize; size -= 2) {
    const lines = hemistichs.flatMap((l) => wrapLine(l, charsPerLine(size)));
    const lineHeight = Math.round(size * 2.25);
    if (lines.length * lineHeight <= maxHeight) {
      return { lines, fontSize: size, lineHeight };
    }
  }

  const fontSize = floorSize;
  return {
    lines: hemistichs.flatMap((l) => wrapLine(l, charsPerLine(fontSize))),
    fontSize,
    lineHeight: Math.round(fontSize * 2.25),
  };
}

export function buildInstagramCardSvg(
  arabic: string,
  poetName: string,
  options: { poemId?: string; format?: InstagramCardFormat } = {},
): string {
  const format = options.format ?? "feed";
  const { width, height } = cardDimensions(format);
  const palette = paletteForPoemId(options.poemId ?? "0");
  const { lines, fontSize, lineHeight } = fitVerse(arabic, format);
  const band = verseBand(format);
  const verseBlockHeight = lines.length * lineHeight;
  const verseStartY =
    band.top + Math.max(0, (band.bottom - band.top - verseBlockHeight) / 2);
  const versesSvg = lines
    .map((l, i) => {
      const y = Math.round(verseStartY + i * lineHeight);
      return `<text x="540" y="${y}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-size="${fontSize}" fill="${CREAM}" text-anchor="middle" direction="rtl">${escapeXml(l)}</text>`;
    })
    .join("\n     ");
  const poet = escapeXml(poetName.trim());
  const brandSize = format === "story" ? 44 : 42;
  const poetSize = format === "story" ? 40 : 38;
  const footerNameSize = format === "story" ? 30 : 28;
  const footerUrlSize = format === "story" ? 24 : 22;
  const brandY = format === "story" ? 258 : 176;
  const ruleY = format === "story" ? 200 : 118;
  const poetY = format === "story" ? 1608 : 1156;
  const nameY = format === "story" ? 1696 : 1234;
  const urlY = format === "story" ? 1742 : 1274;
  const footerRuleY = format === "story" ? 1548 : 1096;

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <defs>
    <linearGradient id="igbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="${palette.colors[0]}"/>
      <stop offset="46%" stop-color="${palette.mid}"/>
      <stop offset="100%" stop-color="${palette.colors[1]}"/>
    </linearGradient>
    <radialGradient id="igglow" cx="82%" cy="16%" r="58%">
      <stop offset="0%" stop-color="${palette.glow}" stop-opacity="0.58"/>
      <stop offset="55%" stop-color="${palette.glow}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="${palette.glow}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="igglow2" cx="18%" cy="84%" r="50%">
      <stop offset="0%" stop-color="${palette.colors[0]}" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="${palette.colors[0]}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="igdots" width="60" height="60" patternUnits="userSpaceOnUse">
      <circle cx="30" cy="30" r="1.5" fill="${GOLD}" opacity="0.14"/>
    </pattern>
  </defs>
  <rect width="${width}" height="${height}" fill="url(#igbg)"/>
  <rect width="${width}" height="${height}" fill="url(#igglow)"/>
  <rect width="${width}" height="${height}" fill="url(#igglow2)"/>
  <rect width="${width}" height="${height}" fill="url(#igdots)"/>
  <rect x="${BORDER}" y="${BORDER}" width="${width - BORDER * 2}" height="${height - BORDER * 2}" fill="none" stroke="${GOLD}" stroke-width="1.5" opacity="0.55" rx="12"/>
  <line x1="490" y1="${ruleY}" x2="590" y2="${ruleY}" stroke="${GOLD}" stroke-width="2" opacity="0.4"/>
  <text x="540" y="${brandY}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-weight="700" font-size="${brandSize}" fill="${IVORY}" text-anchor="middle" direction="rtl">نور الحكمة</text>
     ${versesSvg}
  <line x1="500" y1="${footerRuleY}" x2="580" y2="${footerRuleY}" stroke="${GOLD}" stroke-width="1.5" opacity="0.4"/>
  <text x="540" y="${poetY}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-weight="700" font-size="${poetSize}" fill="${IVORY}" text-anchor="middle" direction="rtl">${poet}</text>
  <text x="540" y="${nameY}" font-family="Lora, Georgia, serif" font-weight="700" font-size="${footerNameSize}" fill="${CREAM}" text-anchor="middle">Noor Al Hikmah</text>
  <text x="540" y="${urlY}" font-family="Lora, Georgia, serif" font-size="${footerUrlSize}" fill="${CREAM}" opacity="0.82" text-anchor="middle">nooralhikmah.com</text>
</svg>`;
}

export function renderInstagramCardPng(
  arabic: string,
  poetName: string,
  options: { poemId?: string; format?: InstagramCardFormat } = {},
): Buffer {
  return renderSvgToPng(
    buildInstagramCardSvg(arabic, poetName, options),
    INSTAGRAM_CARD_WIDTH,
  );
}

export const SHARE_CARD_THEMES = [
  "classic",
  "minimal",
  "elegant",
  "modern",
  "dark",
  "andalusian",
  "damascus",
  "cordoba",
  "rosewater",
  "default",
] as const;

export type ShareCardTheme = (typeof SHARE_CARD_THEMES)[number];
export type ShareCardFormat = "4x5" | "1x1" | "9x16";

export interface ShareCardPalette {
  id: ShareCardTheme;
  colors: [string, string];
  textColor: string;
  accentColor: string;
}

/** Exact palettes from client/components/ShareCardModal.tsx. */
export const SHARE_CARD_PALETTES: Record<
  Exclude<ShareCardTheme, "default">,
  ShareCardPalette
> = {
  classic: {
    id: "classic",
    colors: ["#1A5F5F", "#0D3B3B"],
    textColor: "#FFFFFF",
    accentColor: "#D4A054",
  },
  minimal: {
    id: "minimal",
    colors: ["#FAF8F5", "#F0EDE8"],
    textColor: "#1A1A1A",
    accentColor: "#1A5F5F",
  },
  elegant: {
    id: "elegant",
    colors: ["#2C1810", "#1A0F0A"],
    textColor: "#F5E6D3",
    accentColor: "#D4A054",
  },
  modern: {
    id: "modern",
    colors: ["#1E3A5F", "#0D1B2A"],
    textColor: "#FFFFFF",
    accentColor: "#7FA9A9",
  },
  dark: {
    id: "dark",
    colors: ["#121212", "#000000"],
    textColor: "#FFFFFF",
    accentColor: "#D4A054",
  },
  andalusian: {
    id: "andalusian",
    colors: ["#F3E6C8", "#E8D7B0"],
    textColor: "#3B2A1A",
    accentColor: "#B8860B",
  },
  damascus: {
    id: "damascus",
    colors: ["#0B1220", "#141C2E"],
    textColor: "#F3E6C8",
    accentColor: "#C9A227",
  },
  cordoba: {
    id: "cordoba",
    colors: ["#0F2A22", "#16382E"],
    textColor: "#F4EDE0",
    accentColor: "#C4A35A",
  },
  rosewater: {
    id: "rosewater",
    colors: ["#F6E6DC", "#EED9CE"],
    textColor: "#4A1C28",
    accentColor: "#8C6A4A",
  },
};

export function genreShareGradient(genre: string | null | undefined): [string, string] {
  switch (String(genre || "").trim().toLowerCase()) {
    case "ghazal":
    case "nasib":
      return ["#8B4557", "#D4A054"];
    case "tasawwuf":
      return ["#1A5F5F", "#2E3A59"];
    case "hikma":
      return ["#D4A054", "#1A5F5F"];
    case "zuhd":
      return ["#2E5A4E", "#1A5F5F"];
    case "wasf":
    case "tardiyyat":
      return ["#4A7C59", "#2E5A4E"];
    case "ritha":
      return ["#4A3C5C", "#2C2440"];
    case "fakhr":
    case "hamasa":
      return ["#5C3A3A", "#3C2424"];
    case "khamriyyat":
      return ["#6B3A3A", "#4A2828"];
    case "madih":
      return ["#3A4A5C", "#24303C"];
    default:
      return ["#1A5F5F", "#133840"];
  }
}

export function isShareCardTheme(value: string): value is ShareCardTheme {
  return (SHARE_CARD_THEMES as readonly string[]).includes(value);
}

export function parseShareCardFormat(
  value: string | null | undefined,
): ShareCardFormat | "story" | "feed" | null {
  const raw = String(value || "").trim().toLowerCase();
  if (!raw) return null;
  if (raw === "4x5" || raw === "feed") return raw === "feed" ? "feed" : "4x5";
  if (raw === "1x1" || raw === "square") return "1x1";
  if (raw === "9x16") return "9x16";
  if (raw === "story") return "story";
  return null;
}

export function shareCardDimensions(format: ShareCardFormat): {
  width: number;
  height: number;
} {
  if (format === "1x1") return { width: 1080, height: 1080 };
  if (format === "9x16") return { width: 1080, height: 1920 };
  return { width: 1080, height: 1350 };
}

function shareVerseBand(
  format: ShareCardFormat,
  height: number,
): { top: number; bottom: number } {
  if (format === "9x16") return { top: 250 + 90, bottom: height - 300 - 90 };
  if (format === "1x1") return { top: 220, bottom: 820 };
  return { top: 260, bottom: 1060 };
}

export function resolveShareCardPalette(
  theme: ShareCardTheme,
  genre?: string | null,
): ShareCardPalette {
  if (theme === "default") {
    return {
      id: "default",
      colors: genreShareGradient(genre),
      textColor: "#F7F5F0",
      accentColor: "#D4A054",
    };
  }
  return SHARE_CARD_PALETTES[theme];
}

export function buildThemedShareCardSvg(
  arabic: string,
  poetName: string,
  options: {
    theme?: ShareCardTheme;
    format?: ShareCardFormat;
    genre?: string | null;
  } = {},
): string {
  const theme = options.theme ?? "default";
  const format = options.format ?? "4x5";
  const { width, height } = shareCardDimensions(format);
  const palette = resolveShareCardPalette(theme, options.genre);
  const band = shareVerseBand(format, height);
  const hemistichs = arabic
    .split(/\n+/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);
  const maxHeight = band.bottom - band.top;
  let fontSize = format === "1x1" ? 64 : 76;
  let lineHeight = Math.round(fontSize * 2.15);
  while (
    fontSize > 32 &&
    (hemistichs.some((line) => !hemistichFits(line, fontSize)) ||
      hemistichs.length * lineHeight > maxHeight)
  ) {
    fontSize -= 2;
    lineHeight = Math.round(fontSize * 2.15);
  }
  const verseBlockHeight = hemistichs.length * lineHeight;
  const verseStartY =
    band.top + Math.max(0, (band.bottom - band.top - verseBlockHeight) / 2);
  const versesSvg = hemistichs
    .map((line, i) => {
      const y = Math.round(verseStartY + i * lineHeight);
      return `<text x="540" y="${y}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-size="${fontSize}" fill="${palette.textColor}" text-anchor="middle" direction="rtl">${escapeXml(line)}</text>`;
    })
    .join("\n     ");
  const poet = escapeXml(poetName.trim());
  const safeTop = format === "9x16" ? 250 : 48;
  const safeBottom = format === "9x16" ? 300 : 48;
  const brandY = safeTop + 72;
  const poetY = height - safeBottom - 118;
  const footerY = height - safeBottom - 64;
  const inner = 28;

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <defs>
    <linearGradient id="sharebg" x1="0.37" y1="0" x2="0.63" y2="1">
      <stop offset="0%" stop-color="${palette.colors[0]}"/>
      <stop offset="100%" stop-color="${palette.colors[1]}"/>
    </linearGradient>
    <pattern id="sharepattern" width="96" height="96" patternUnits="userSpaceOnUse">
      <path d="M26 26H70V70H26ZM48 17L79 48L48 79L17 48Z" fill="none" stroke="${palette.accentColor}" stroke-width="1" opacity="0.06"/>
    </pattern>
  </defs>
  <rect width="${width}" height="${height}" fill="url(#sharebg)"/>
  <rect width="${width}" height="${height}" fill="url(#sharepattern)"/>
  <rect x="${inner}" y="${inner}" width="${width - inner * 2}" height="${height - inner * 2}" fill="none" stroke="${palette.accentColor}" stroke-width="1" opacity="0.45" rx="18"/>
  <rect x="${inner + 10}" y="${inner + 10}" width="${width - (inner + 10) * 2}" height="${height - (inner + 10) * 2}" fill="none" stroke="${palette.textColor}" stroke-width="1" opacity="0.18" rx="14"/>
  <text x="540" y="${brandY}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-weight="700" font-size="42" fill="${palette.textColor}" text-anchor="middle" direction="rtl">نور الحكمة</text>
     ${versesSvg}
  <text x="540" y="${poetY}" font-family="Amiri, 'Noto Naskh Arabic', serif" font-weight="700" font-size="36" fill="${palette.textColor}" text-anchor="middle" direction="rtl">${poet}</text>
  <text x="540" y="${footerY}" font-family="Lora, Georgia, serif" font-size="24" fill="${palette.textColor}" opacity="0.86" text-anchor="middle">Noor Al Hikmah · nooralhikmah.com</text>
</svg>`;
}

export function renderThemedShareCardPng(
  arabic: string,
  poetName: string,
  options: {
    theme?: ShareCardTheme;
    format?: ShareCardFormat;
    genre?: string | null;
  } = {},
): Buffer {
  return renderSvgToPng(
    buildThemedShareCardSvg(arabic, poetName, options),
    INSTAGRAM_CARD_WIDTH,
  );
}
