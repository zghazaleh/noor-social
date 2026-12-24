# Noor Al Hikmah — Design Spec v1.1

**نور الحكمة · iOS App v1.0.5 + nooralhikmah.com**

One source of truth for both products. The web prototype in this repository is the reference implementation; every web value below is taken from it. iOS values are the same tokens expressed in points.

**How to read this document**

| Mark | Meaning |
| --- | --- |
| (no mark) | Brand-supplied value or a value live in the web prototype. |
| † | Derived value: computed from brand tokens (OKLab mix) to fill a gap the app tokens did not cover. Review once, then treat as final. |
| ◇ | Proposed for iOS v1.0.5 or for web routes not built yet. Not validated on a device. |

Units: web in CSS `px`, iOS in `pt`. Colours are sRGB hex. `rgba()` alphas are exact.

**Non-negotiable content rules** (apply to every surface, share card and test fixture)

1. Never invent or paraphrase Arabic verse. Only verses from the verified archive ship. The web prototype holds exactly four (ids in §3.9).
2. Statistics are exactly: **889** qasidas, **30,742** verses, **133** poets, **4** studio voices. Never "1,800+".
3. No personal author or founder name anywhere.
4. Contacts: `hello@nooralhikmah.com` · Instagram `@Nooralhikmahapp` · X `@nooralhikmaha` · App Store `https://apps.apple.com/app/id6758536403`.

---

## 1. Design tokens

### 1.1 Theme ids

| Canonical id | Arabic | English | Tone | Selectable in |
| --- | --- | --- | --- | --- |
| `default` | الافتراضي | Default | light | Reading theme row |
| `andalusian-parchment` | رقّ أندلسي | Andalusian Parchment | light | Reading theme row |
| `damascus-night` | ليل دمشق | Damascus Night | dark | Reading theme row |
| `cordoba-emerald` | زمرد قرطبة | Córdoba Emerald | dark | Reading theme row |
| `dawn-rosewater` | ورد شيراز | Dawn Rosewater | light | Reading theme row |
| `default-dark` | الداكن | Dark | dark | Separate Dark toggle, not a sixth swatch |

Persist the choice under one key (`noor-theme`): `localStorage` on web, `AsyncStorage` on iOS. An unknown stored value falls back to `default`.

### 1.2 Colour roles

| Role | Used for |
| --- | --- |
| `background` | Page / screen root |
| `card` | Verse card, sheets, popovers |
| `raised` | Quiet fills: voice pill, chips, segmented track |
| `border` | Card and control outline (neutral hairline) |
| `input` | Text field outline |
| `rule` | Gold hairline: citation rules, dividers, progress track |
| `ink` | Arabic verse, headings |
| `inkSoft` | Body text, translation, quiet action labels |
| `inkMuted` | Metadata, captions, clock |
| `primary` / `onPrimary` | Selected segment, teal buttons |
| `brand` | Coloured text (poet name as title). Differs from `primary` only in `default-dark`, where teal on charcoal fails contrast |
| `gold` / `onGold` | Filled Share pill, play button, progress fill, saved bookmark |
| `goldInk` | Gold used **as text** (eyebrows, chevron). Darker than `gold` on light themes for AA contrast |
| `goldLight` | Hover / pressed state of gold fills |
| `destructive` | Form errors |

### 1.3 Token JSON

```json
{
  "$schema": "noor-tokens/1.1",
  "themes": {
    "default": {
      "tone": "light",
      "background": "#F7F5F0",
      "card": "#FFFFFF",
      "raised": "#F0EDE6",
      "border": "#E0DDD6",
      "input": "#CECAC2",
      "rule": "rgba(212,160,84,0.50)",
      "ink": "#1C1C1E",
      "inkSoft": "#3D3D3F",
      "inkMuted": "#6B6B6B",
      "primary": "#1A5F5F",
      "onPrimary": "#F7F5F0",
      "brand": "#1A5F5F",
      "gold": "#D4A054",
      "goldInk": "#8C6528",
      "goldLight": "#DCB175",
      "onGold": "#1C1C1E",
      "destructive": "#B02B27",
      "grain": { "opacity": 0.032, "baseFrequency": "0.85", "numOctaves": 2 },
      "watermarkOpacity": 0.045
    },
    "default-dark": {
      "tone": "dark",
      "background": "#1C1C1E",
      "card": "#2C2C2E",
      "raised": "#38383A",
      "border": "#38383A",
      "input": "#555557",
      "rule": "rgba(212,160,84,0.38)",
      "ink": "#F7F5F0",
      "inkSoft": "#D9D7D3",
      "inkMuted": "#ABABAB",
      "primary": "#1A5F5F",
      "onPrimary": "#F7F5F0",
      "brand": "#6FBAB9",
      "gold": "#D4A054",
      "goldInk": "#D4A054",
      "goldLight": "#DCB175",
      "onGold": "#1C1C1E",
      "destructive": "#F47B74",
      "grain": { "opacity": 0.035, "baseFrequency": "1.05", "numOctaves": 2 },
      "watermarkOpacity": 0.045
    },
    "andalusian-parchment": {
      "tone": "light",
      "background": "#F3E6C8",
      "card": "#F8F1DE",
      "raised": "#E3D5B8",
      "border": "rgba(59,42,26,0.14)",
      "input": "rgba(59,42,26,0.30)",
      "rule": "rgba(184,134,11,0.55)",
      "ink": "#3B2A1A",
      "inkSoft": "#52412F",
      "inkMuted": "#6E5D49",
      "primary": "#6B4A1B",
      "onPrimary": "#F8F1DE",
      "brand": "#6B4A1B",
      "gold": "#B8860B",
      "goldInk": "#6B4A1B",
      "goldLight": "#C59C4D",
      "onGold": "#F8F1DE",
      "destructive": "#B02B27",
      "grain": { "opacity": 0.024, "baseFrequency": "0.03 0.8", "numOctaves": 3 },
      "watermarkOpacity": 0.045
    },
    "damascus-night": {
      "tone": "dark",
      "background": "#0B1220",
      "card": "#141C2E",
      "raised": "#1A202C",
      "border": "rgba(243,230,200,0.14)",
      "input": "rgba(243,230,200,0.30)",
      "rule": "rgba(201,162,39,0.36)",
      "ink": "#F3E6C8",
      "inkSoft": "#CEC4AE",
      "inkMuted": "#A59F92",
      "primary": "#C9A227",
      "onPrimary": "#0B1220",
      "brand": "#C9A227",
      "gold": "#C9A227",
      "goldInk": "#C9A227",
      "goldLight": "#D3B35B",
      "onGold": "#0B1220",
      "destructive": "#F47B74",
      "grain": { "opacity": 0.036, "baseFrequency": "1.3", "numOctaves": 1 },
      "watermarkOpacity": 0.045
    },
    "cordoba-emerald": {
      "tone": "dark",
      "background": "#0F2A22",
      "card": "#16382E",
      "raised": "#20372F",
      "border": "rgba(244,237,224,0.14)",
      "input": "rgba(244,237,224,0.30)",
      "rule": "rgba(196,163,90,0.42)",
      "ink": "#F4EDE0",
      "inkSoft": "#D1CFC2",
      "inkMuted": "#A9ADA1",
      "primary": "#C4A35A",
      "onPrimary": "#0F2A22",
      "brand": "#C4A35A",
      "gold": "#C4A35A",
      "goldInk": "#C4A35A",
      "goldLight": "#CFB379",
      "onGold": "#0F2A22",
      "destructive": "#F47B74",
      "grain": { "opacity": 0.036, "baseFrequency": "0.7 0.09", "numOctaves": 3 },
      "watermarkOpacity": 0.045
    },
    "dawn-rosewater": {
      "tone": "light",
      "background": "#F6E6DC",
      "card": "#FBF3EE",
      "raised": "#E8D4CC",
      "border": "rgba(74,28,40,0.14)",
      "input": "rgba(74,28,40,0.30)",
      "rule": "rgba(139,69,87,0.32)",
      "ink": "#4A1C28",
      "inkSoft": "#61363E",
      "inkMuted": "#7C5458",
      "primary": "#4A1C28",
      "onPrimary": "#FBF3EE",
      "brand": "#4A1C28",
      "gold": "#8C6A4A",
      "goldInk": "#754D36",
      "goldLight": "#A08369",
      "onGold": "#FBF3EE",
      "destructive": "#B02B27",
      "grain": { "opacity": 0.030, "baseFrequency": "0.55", "numOctaves": 3 },
      "watermarkOpacity": 0.045
    }
  },
  "fixed": {
    "brandTeal": "#1A5F5F",
    "brandGold": "#D4A054",
    "brandGoldMid": "#B8863E",
    "brandGoldDark": "#8C6528",
    "onGradient": "#F7F5F0"
  },
  "gradients": {
    "angle": 165,
    "mystical": ["#1A5F5F", "#2E3A59"],
    "love": ["#8B4557", "#D4A054"],
    "wisdom": ["#D4A054", "#1A5F5F"],
    "devotion": ["#2E5A4E", "#1A5F5F"],
    "nature": ["#4A7C59", "#2E5A4E"]
  },
  "themeGradient": {
    "fakhr": "nature",
    "hikmah": "wisdom",
    "ghazal": "love",
    "ritha": "mystical",
    "zuhd": "devotion"
  },
  "radius": { "sm": 8, "md": 10, "lg": 12, "xl": 16, "2xl": 20, "3xl": 24, "pill": 9999 },
  "space": [0, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64],
  "elevation": {
    "soft": {
      "web": "0 1px 2px rgba(INK,0.06), 0 18px 40px -22px rgba(INK,0.28)",
      "ios": { "shadowColor": "INK", "shadowOpacity": 0.10, "shadowRadius": 20, "shadowOffset": [0, 10] }
    },
    "none": "border only"
  },
  "limits": { "grainOpacityMax": 0.04, "watermarkOpacityMax": 0.06 }
}
```

Notes

- † Derived: every `inkSoft`, `input`, `goldLight`, `destructive`; `raised`, `inkMuted`, `border` for the four curated themes; `brand` in `default-dark`; `goldInk` in `dawn-rosewater`; all `rule` alphas; all grain settings. Formulae (OKLab): `raised = mix(background 92%, ink)`, `inkMuted = mix(ink 70%, background)`, `inkSoft = mix(ink 86%, background)`, `goldLight = mix(gold 82%, white)`.
- `INK` in the shadow is the theme's `ink`. On dark-tone themes the shadow is nearly invisible by design; the 1px `border` carries the card edge.
- Watermark is `0.045` on the verse card and `0.05` on share cards. Both stay under the `0.06` ceiling. Never raise either to "make it visible" — tashkeel legibility wins.
- Gradients are fixed brand colours in every theme. Text on a gradient is always `onGradient` with `brandGold` accents, never theme ink.

### 1.4 CSS variables (web)

The prototype stores these in OKLCH in `src/styles.css`; the hex below is the sRGB equivalent. Theme is the `data-theme` attribute on `<html>`; dark-tone themes also set the `.dark` class.

```css
:root,
[data-theme="default"] {
  --background: #F7F5F0;
  --foreground: #1C1C1E;
  --card: #FFFFFF;
  --raised: #F0EDE6;
  --border: #E0DDD6;
  --input: #CECAC2;
  --rule: rgba(212, 160, 84, 0.5);
  --ink-soft: #3D3D3F;
  --muted-foreground: #6B6B6B;
  --primary: #1A5F5F;
  --primary-foreground: #F7F5F0;
  --brand: #1A5F5F;
  --gold: #D4A054;
  --gold-ink: #8C6528;
  --gold-light: #DCB175;
  --gold-foreground: #1C1C1E;
  --grain-opacity: 0.032;
  --radius: 0.75rem;

  --brand-gold: #D4A054;
  --on-gradient: #F7F5F0;
  --gradient-mystical: linear-gradient(165deg, #1A5F5F, #2E3A59);
  --gradient-love: linear-gradient(165deg, #8B4557, #D4A054);
  --gradient-wisdom: linear-gradient(165deg, #D4A054, #1A5F5F);
  --gradient-devotion: linear-gradient(165deg, #2E5A4E, #1A5F5F);
  --gradient-nature: linear-gradient(165deg, #4A7C59, #2E5A4E);
  --shadow-soft:
    0 1px 2px color-mix(in oklab, var(--foreground) 6%, transparent),
    0 18px 40px -22px color-mix(in oklab, var(--foreground) 28%, transparent);
}

[data-theme="default-dark"] {
  --background: #1C1C1E; --foreground: #F7F5F0; --card: #2C2C2E; --raised: #38383A;
  --border: #38383A; --input: #555557; --rule: rgba(212, 160, 84, 0.38);
  --ink-soft: #D9D7D3; --muted-foreground: #ABABAB;
  --primary: #1A5F5F; --primary-foreground: #F7F5F0; --brand: #6FBAB9;
  --gold: #D4A054; --gold-ink: #D4A054; --gold-light: #DCB175; --gold-foreground: #1C1C1E;
  --grain-opacity: 0.035;
}

[data-theme="andalusian-parchment"] {
  --background: #F3E6C8; --foreground: #3B2A1A; --card: #F8F1DE; --raised: #E3D5B8;
  --border: rgba(59, 42, 26, 0.14); --input: rgba(59, 42, 26, 0.3); --rule: rgba(184, 134, 11, 0.55);
  --ink-soft: #52412F; --muted-foreground: #6E5D49;
  --primary: #6B4A1B; --primary-foreground: #F8F1DE; --brand: #6B4A1B;
  --gold: #B8860B; --gold-ink: #6B4A1B; --gold-light: #C59C4D; --gold-foreground: #F8F1DE;
  --grain-opacity: 0.024;
}

[data-theme="damascus-night"] {
  --background: #0B1220; --foreground: #F3E6C8; --card: #141C2E; --raised: #1A202C;
  --border: rgba(243, 230, 200, 0.14); --input: rgba(243, 230, 200, 0.3); --rule: rgba(201, 162, 39, 0.36);
  --ink-soft: #CEC4AE; --muted-foreground: #A59F92;
  --primary: #C9A227; --primary-foreground: #0B1220; --brand: #C9A227;
  --gold: #C9A227; --gold-ink: #C9A227; --gold-light: #D3B35B; --gold-foreground: #0B1220;
  --grain-opacity: 0.036;
}

[data-theme="cordoba-emerald"] {
  --background: #0F2A22; --foreground: #F4EDE0; --card: #16382E; --raised: #20372F;
  --border: rgba(244, 237, 224, 0.14); --input: rgba(244, 237, 224, 0.3); --rule: rgba(196, 163, 90, 0.42);
  --ink-soft: #D1CFC2; --muted-foreground: #A9ADA1;
  --primary: #C4A35A; --primary-foreground: #0F2A22; --brand: #C4A35A;
  --gold: #C4A35A; --gold-ink: #C4A35A; --gold-light: #CFB379; --gold-foreground: #0F2A22;
  --grain-opacity: 0.036;
}

[data-theme="dawn-rosewater"] {
  --background: #F6E6DC; --foreground: #4A1C28; --card: #FBF3EE; --raised: #E8D4CC;
  --border: rgba(74, 28, 40, 0.14); --input: rgba(74, 28, 40, 0.3); --rule: rgba(139, 69, 87, 0.32);
  --ink-soft: #61363E; --muted-foreground: #7C5458;
  --primary: #4A1C28; --primary-foreground: #FBF3EE; --brand: #4A1C28;
  --gold: #8C6A4A; --gold-ink: #754D36; --gold-light: #A08369; --gold-foreground: #FBF3EE;
  --grain-opacity: 0.03;
}
```

### 1.5 React Native — `theme.ts`

```ts
// theme.ts — theme-independent tokens
export const fonts = {
  arabic: "Amiri_400Regular",
  arabicBold: "Amiri_700Bold",
  serif: "Lora_400Regular",
  serifItalic: "Lora_400Regular_Italic",
  serifMedium: "Lora_500Medium",
  serifSemiBold: "Lora_600SemiBold",
  serifBold: "Lora_700Bold",
  ui: "IBMPlexSansArabic_400Regular",
  uiMedium: "IBMPlexSansArabic_500Medium",
} as const;

export const radius = { sm: 8, md: 10, lg: 12, xl: 16, xxl: 20, card: 24, pill: 9999 } as const;
export const space = { 0: 0, 1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 8: 32, 10: 40, 12: 48, 16: 64 } as const;
export const hairline = 1; // always 1pt; never StyleSheet.hairlineWidth for gold rules (too faint at @3x)
export const minTouch = 44;

export const fixed = {
  brandTeal: "#1A5F5F",
  brandGold: "#D4A054",
  brandGoldMid: "#B8863E",
  brandGoldDark: "#8C6528",
  onGradient: "#F7F5F0",
} as const;

// expo-linear-gradient: 165deg ≈ start {x:0.37,y:0} end {x:0.63,y:1}
export const gradientAxis = { start: { x: 0.37, y: 0 }, end: { x: 0.63, y: 1 } } as const;
export const gradients = {
  mystical: ["#1A5F5F", "#2E3A59"],
  love: ["#8B4557", "#D4A054"],
  wisdom: ["#D4A054", "#1A5F5F"],
  devotion: ["#2E5A4E", "#1A5F5F"],
  nature: ["#4A7C59", "#2E5A4E"],
} as const;
export const themeGradient = {
  fakhr: "nature", hikmah: "wisdom", ghazal: "love", ritha: "mystical", zuhd: "devotion",
} as const;

/** Multi-line Arabic always uses this. Never hand-type an Arabic lineHeight. */
export const arabicLineHeight = (fontSize: number) => Math.round(fontSize * 2.1);

export const motion = {
  themeFade: 250,
  press: 120,
  settle: 500,
  revealEach: 420,
  revealGap: 180,
  reciteDim: 500,
  sheet: 320,
  coachIn: 400,
  coachOut: 600,
} as const;
```

### 1.6 React Native — `readingThemes.ts`

```ts
export type ReadingThemeId =
  | "default" | "default-dark"
  | "andalusian-parchment" | "damascus-night" | "cordoba-emerald" | "dawn-rosewater";

export type ReadingTheme = {
  id: ReadingThemeId;
  nameAr: string;
  nameEn: string;
  tone: "light" | "dark";
  background: string; card: string; raised: string;
  border: string; input: string; rule: string;
  ink: string; inkSoft: string; inkMuted: string;
  primary: string; onPrimary: string; brand: string;
  gold: string; goldInk: string; goldLight: string; onGold: string;
  destructive: string;
  grainOpacity: number;      // <= 0.04
  watermarkOpacity: number;  // <= 0.06
  grainAsset: "grain-default" | "grain-dark" | "grain-andalusian" | "grain-damascus" | "grain-cordoba" | "grain-rosewater";
};

export const readingThemes: Record<ReadingThemeId, ReadingTheme> = {
  default: {
    id: "default", nameAr: "الافتراضي", nameEn: "Default", tone: "light",
    background: "#F7F5F0", card: "#FFFFFF", raised: "#F0EDE6",
    border: "#E0DDD6", input: "#CECAC2", rule: "rgba(212,160,84,0.50)",
    ink: "#1C1C1E", inkSoft: "#3D3D3F", inkMuted: "#6B6B6B",
    primary: "#1A5F5F", onPrimary: "#F7F5F0", brand: "#1A5F5F",
    gold: "#D4A054", goldInk: "#8C6528", goldLight: "#DCB175", onGold: "#1C1C1E",
    destructive: "#B02B27", grainOpacity: 0.032, watermarkOpacity: 0.045, grainAsset: "grain-default",
  },
  "default-dark": {
    id: "default-dark", nameAr: "الداكن", nameEn: "Dark", tone: "dark",
    background: "#1C1C1E", card: "#2C2C2E", raised: "#38383A",
    border: "#38383A", input: "#555557", rule: "rgba(212,160,84,0.38)",
    ink: "#F7F5F0", inkSoft: "#D9D7D3", inkMuted: "#ABABAB",
    primary: "#1A5F5F", onPrimary: "#F7F5F0", brand: "#6FBAB9",
    gold: "#D4A054", goldInk: "#D4A054", goldLight: "#DCB175", onGold: "#1C1C1E",
    destructive: "#F47B74", grainOpacity: 0.035, watermarkOpacity: 0.045, grainAsset: "grain-dark",
  },
  "andalusian-parchment": {
    id: "andalusian-parchment", nameAr: "رقّ أندلسي", nameEn: "Andalusian Parchment", tone: "light",
    background: "#F3E6C8", card: "#F8F1DE", raised: "#E3D5B8",
    border: "rgba(59,42,26,0.14)", input: "rgba(59,42,26,0.30)", rule: "rgba(184,134,11,0.55)",
    ink: "#3B2A1A", inkSoft: "#52412F", inkMuted: "#6E5D49",
    primary: "#6B4A1B", onPrimary: "#F8F1DE", brand: "#6B4A1B",
    gold: "#B8860B", goldInk: "#6B4A1B", goldLight: "#C59C4D", onGold: "#F8F1DE",
    destructive: "#B02B27", grainOpacity: 0.024, watermarkOpacity: 0.045, grainAsset: "grain-andalusian",
  },
  "damascus-night": {
    id: "damascus-night", nameAr: "ليل دمشق", nameEn: "Damascus Night", tone: "dark",
    background: "#0B1220", card: "#141C2E", raised: "#1A202C",
    border: "rgba(243,230,200,0.14)", input: "rgba(243,230,200,0.30)", rule: "rgba(201,162,39,0.36)",
    ink: "#F3E6C8", inkSoft: "#CEC4AE", inkMuted: "#A59F92",
    primary: "#C9A227", onPrimary: "#0B1220", brand: "#C9A227",
    gold: "#C9A227", goldInk: "#C9A227", goldLight: "#D3B35B", onGold: "#0B1220",
    destructive: "#F47B74", grainOpacity: 0.036, watermarkOpacity: 0.045, grainAsset: "grain-damascus",
  },
  "cordoba-emerald": {
    id: "cordoba-emerald", nameAr: "زمرد قرطبة", nameEn: "Córdoba Emerald", tone: "dark",
    background: "#0F2A22", card: "#16382E", raised: "#20372F",
    border: "rgba(244,237,224,0.14)", input: "rgba(244,237,224,0.30)", rule: "rgba(196,163,90,0.42)",
    ink: "#F4EDE0", inkSoft: "#D1CFC2", inkMuted: "#A9ADA1",
    primary: "#C4A35A", onPrimary: "#0F2A22", brand: "#C4A35A",
    gold: "#C4A35A", goldInk: "#C4A35A", goldLight: "#CFB379", onGold: "#0F2A22",
    destructive: "#F47B74", grainOpacity: 0.036, watermarkOpacity: 0.045, grainAsset: "grain-cordoba",
  },
  "dawn-rosewater": {
    id: "dawn-rosewater", nameAr: "ورد شيراز", nameEn: "Dawn Rosewater", tone: "light",
    background: "#F6E6DC", card: "#FBF3EE", raised: "#E8D4CC",
    border: "rgba(74,28,40,0.14)", input: "rgba(74,28,40,0.30)", rule: "rgba(139,69,87,0.32)",
    ink: "#4A1C28", inkSoft: "#61363E", inkMuted: "#7C5458",
    primary: "#4A1C28", onPrimary: "#FBF3EE", brand: "#4A1C28",
    gold: "#8C6A4A", goldInk: "#754D36", goldLight: "#A08369", onGold: "#FBF3EE",
    destructive: "#B02B27", grainOpacity: 0.030, watermarkOpacity: 0.045, grainAsset: "grain-rosewater",
  },
};

/** Order of the five swatches. `default-dark` is a separate toggle. */
export const READING_THEME_ORDER: ReadingThemeId[] = [
  "default", "andalusian-parchment", "damascus-night", "cordoba-emerald", "dawn-rosewater",
];
```

---

## 2. Typography and RTL

### 2.1 Families

| Role | Family | Weights | Source |
| --- | --- | --- | --- |
| Arabic verse, Arabic titles, wordmark | **Amiri** (fallback Scheherazade New) | 400, 700 | Google Fonts / `@expo-google-fonts/amiri` |
| English display, translation, essays | **Lora** | 400, 400 italic, 500, 600, 700 | Google Fonts / `@expo-google-fonts/lora` |
| UI labels, buttons, chips (both scripts) | **IBM Plex Sans Arabic** (fallback Inter, system) | 400, 500 | Google Fonts / `@expo-google-fonts/ibm-plex-sans-arabic` |

Web loads fonts with a `<link>` in the document head, never a CSS `@import` of a remote URL.

### 2.2 Arabic scale (Amiri)

`lineHeight = Math.round(fontSize * 2.1)` for anything that can wrap. Letter-spacing is **always 0** on Arabic — tracking breaks joining. Never synthesise italic or small caps on Arabic.

| Token | Size | Line height | Weight | Use |
| --- | --- | --- | --- | --- |
| `ar.verse.xl` | 40 | 84 | 400 | Reading room, web ≥ 1024px |
| `ar.verse.lg` | 36 | 76 | 400 | Reading room, web 640–1023px |
| `ar.verse.promax` ◇ | 30 | 63 | 400 | iOS feed and reader, width ≥ 430pt |
| `ar.verse.md` | 28 | 59 | 400 | Web card ≥ 640px · iOS width 390–429pt ◇ |
| `ar.verse.base` | 26 | 55 | 400 | Web reading room < 640px · iOS width 375–389pt ◇ |
| `ar.verse.sm` | 24 | 50 | 400 | Web card < 640px · qasida list ≥ 640px |
| `ar.verse.xs` | 20 | 42 | 400 | Qasida list < 640px, starter verses |
| `ar.title` | 24 | 50 | 400 | Poet name as page title |
| `ar.citation` | 18 | 38 | 400 | Citation line in AR-only mode |
| `ar.voice` | 18 | 18 (single line) | 400 | Voice name in the pill |
| `ar.wordmark` | 22 | 22 (single line) | 700 | نور الحكمة in header |

Font feature settings on web: `"kern", "liga"`. Do not enable stylistic sets on verse.

### 2.3 Latin scale (Lora) and UI scale (Plex)

| Token | Family | Size / line height | Weight | Letter-spacing | Use |
| --- | --- | --- | --- | --- | --- |
| `en.display` | Lora | 44 / 50 (web ≥ 1024), 32 / 38 (mobile) | 500 | 0 | Page H1 |
| `en.h2` | Lora | 28 / 36 | 500 | 0 | Section heading |
| `en.h3` | Lora | 24 / 30 | 500 | 0 | Dialog title, card title |
| `en.translation.lg` | Lora italic | 24 / 39 (≥ 640), 20 / 32 (< 640) | 400 | 0 | Reading room translation |
| `en.translation` | Lora italic | 18 / 29 | 400 | 0 | Card translation |
| `en.translit` | Lora italic | 18 / 28 | 400 | 0 | Transliteration |
| `en.body` | Lora | 18 / 29 | 400 | 0 | Commentary, essays |
| `ui.body` | Plex | 14 / 20 | 400 | 0 | Citation (AR+EN mode), toggles |
| `ui.button` | Plex | 14 / 20 | 500 | 0 | Pills |
| `ui.segment` | Plex | 12 / 16 | 500 | 0 | AR / AR + EN segments |
| `ui.action` | Plex | 11 / 14 | 400 | 0 | Labels under action icons, clock |
| `ui.eyebrow` | Plex | 11 / 14, uppercase | 500 | 0.22em (web) · 2.4pt (iOS) | Latin eyebrows only |

Eyebrow tracking and uppercase apply to Latin only. The Arabic half of a bilingual eyebrow is Plex 14, no tracking.

### 2.4 RTL / LTR mixing rules

1. **Document direction is LTR on web** (`<html lang="en" dir="ltr">`). Arabic is an island: every Arabic run carries `lang="ar" dir="rtl"`. iOS follows the device language; do not call `I18nManager.forceRTL`. Set `writingDirection: "rtl"` on each Arabic `Text`.
2. **Never rely on the bidi algorithm for separators.** Build bilingual strings as separate elements: `[Arabic span] · [Latin span]`, with the middle dot `·` (U+00B7) in its own neutral element coloured `gold`.
3. **Use logical properties only** (`padding-inline-start/end`, `text-align: start/end`, `marginStart/End`). Physical `left/right` is allowed only for the exceptions in rule 6.
4. **Numerals:** Latin digits (0–9) for statistics, clocks, counts and dates in both languages, with tabular figures on clocks. Arabic-Indic digits only where they are part of a verified source text.
5. **Icons:** directional icons mirror with their container (chevrons, back arrows). Play, pause, share, bookmark, heart, speaker and progress direction do **not** mirror. The progress bar always fills left to right (time, not text).
6. **Deliberate physical alignment:** in an LTR English section, a standalone Arabic label that sits under an English heading is left-aligned to share the heading's edge (footer, dialog subtitle). It keeps `dir="rtl"` for shaping.
7. **Punctuation:** Arabic text uses `،` `؛` `؟`. English translations use curly quotes “ ”. Never wrap Arabic verse in quotation marks.
8. **Selection and copy:** verse text is selectable on web. A copied verse yields sadr, a newline, ʿajuz — no decorative characters.

### 2.5 Sadr / ʿajuz stagger geometry

A bayt is two paragraphs inside one `dir="rtl"` block. **Staggered** (default, classical): the sadr starts at the right margin, the ʿajuz ends at the left margin. **Stacked** (toggle): both centred.

```text
Staggered, text block width W, inset I, gap G

 right margin                                   left margin
 |<------------------ W ------------------->|
 |            sadr text, right-aligned  ####|   <- sadr: start edge, end inset I
 |<-- I -->|                                |
 |                                          |   <- gap G
 |####  ʿajuz text, left-aligned            |   <- ʿajuz: end edge, start inset I
 |                                |<-- I -->|
```

| Viewport | Card margin | Card padding (inline) | Text width W | Verse size / LH | Inset I | Gap G |
| --- | --- | --- | --- | --- | --- | --- |
| iPhone SE, 375pt ◇ | 16 | 20 | 303 | 26 / 55 | 0 | 0 |
| iPhone 15/16, 393pt ◇ | 16 | 20 | 321 | 28 / 59 | 0 | 0 |
| iPhone Pro Max, 430pt ◇ | 16 | 24 | 350 | 30 / 63 | 28 (8% of W) | 4 |
| Web < 640px | 16–20 | 20 | viewport − 72 | 26 / 55 (reader) · 24 / 50 (card) | 0 | 0 |
| Web 640–1023px | — | 48 | min(768, card − 96) | 36 / 76 · 28 / 59 | 20% of W | 12 |
| Web ≥ 1024px | — | 48 | 768 max | 40 / 84 · 28 / 59 | 20% of W | 12 |

Rules

- With `I = 0` the stagger is carried by alignment alone (right edge vs left edge). Do not add inset on narrow screens: it forces a third line.
- **Wrap guard (iOS ◇):** measure both hemistichs with `onTextLayout`. If either exceeds 2 lines at the viewport's size, step the size down by 2pt (floor 22pt, LH 46). If it still exceeds 2 lines, render that verse stacked. Never truncate verse, never use `adjustsFontSizeToFit` (it breaks the 2.1 rhythm).
- A hemistich never breaks mid-word; no hyphenation; `text-wrap: balance` is **off** for verse (it fights the stagger) and on for the citation line.
- Stacked view: both lines `text-align: center`, gap 0, same size.
- The layout toggle is per card instance and resets to staggered on a new verse. ◇ iOS: persist the reader's last choice.

---

## 3. Component library

All measurements: web px = iOS pt unless a row says otherwise.

### 3.1 Verse Card

Reference: `src/components/site/verse-card.tsx`, `verse.tsx`.

**Anatomy, top to bottom (optical groups)**

```text
┌───────────────────────────────────────────────┐  radius 24, 1px border, soft shadow
│ EYEBROW | عربي            [AR|AR + EN]  (≡)    │  A  header row
│ ───────────────────────────────────────────── │     gold rule, 16 below header
│                                               │
│                      sadr  ####               │  B  verse (the only large element)
│               ####  ʿajuz                     │
│                                               │
│                   ──────                      │     short gold rule, 80 wide
│        “Lora italic translation”              │  C  translation (AR + EN only)
│              Trans. Name                      │
│                                               │
│ ───────────────────────────────────────────── │
│      Poet · Qasida · Bahr                   › │  D  citation line (button)
│ ───────────────────────────────────────────── │
│ (▶) الراوي · Al-Rawi  ▬▬▬▬───────  ●○○○ 0:04  │  E  voice pill
│                                               │
│ ───────────────────────────────────────────── │
│  Save     Listen    [  Share  ]   Full qasida │  F  action row
└───────────────────────────────────────────────┘
```

| Property | `md` (home, lists) | `lg` (reading room) | iOS feed ◇ |
| --- | --- | --- | --- |
| Radius | 24 | 24 | 24 |
| Border | 1px `border` | 1px `border` | 1pt `border` |
| Background | `card` + grain + watermark | same | same |
| Elevation | `soft` | `soft` | `soft` |
| Padding | 20 (< 640) · 32 | 20 / 24 top-bottom (< 640) · 48 inline, 32 top, 36 bottom | 20 inline (24 at ≥ 430), 20 top, 16 bottom |
| Header → rule | 16 | 16 | 12 |
| Rule → verse | 24 | 32 | 24 |
| Verse → short rule | 24 | 32 | 20 |
| Short rule → translation | 20 | 28 | 16 |
| Translation → citation | 28 | 36 | 24 |
| Citation → voice pill | 16 | 16 | 12 |
| Voice pill → action row | 24 | 24 | 20 |
| Inner column max width (D–F) | 576 | 576 | full |
| Verse block max width | card | 768 | full |

Optical grouping rule: space **inside** a group (B–C, D–E) is always smaller than space **between** groups (A→B, C→D, E→F). Keep the ratio at least 1 : 1.5.

**Layers** (bottom to top): `card` fill → grain (ink colour, theme opacity, §5.2) → khatam watermark (`gold`, opacity 0.045, full bleed, clipped to radius) → content. Grain and watermark are `pointer-events: none` / `pointerEvents="none"` and hidden from assistive tech.

**Header row**

- Left: eyebrow (`ui.eyebrow`, `goldInk`), a 1×12 `rule` divider, Arabic label (Plex 14, `goldInk`). Gap 12.
- Right: language segmented control + layout toggle, gap 8.
- Language control: track radius pill, 1px `border`, 2px inner padding; two segments `AR` and `AR + EN`, each height 28, padding-inline 12, `ui.segment`. Selected: `primary` fill, `onPrimary` text. Unselected: `inkSoft`. Role `radiogroup` "Reading language", each segment `radio` with `aria-checked`. **iOS ◇:** segment height 32, with `hitSlop` 6 on all sides to reach 44.
- Layout toggle: 32×32 circle, 1px `border`, icon 16 (`AlignCenter`). Pressed (stacked): `primary` fill. `aria-pressed`, label "Stacked view". **iOS ◇:** 36 visual + hitSlop 4.

**Verse** — see §2.5. Colour `ink`. While reciting, the inactive hemistich drops to opacity 0.4 over 500ms (§3.2).

**Translation** (AR + EN only): centred, max width 672. Short rule 80×1 `rule`. Text `en.translation` / `.lg`, `inkSoft`, wrapped in “ ”. Translator credit `Trans. {name}`, Plex 12, `inkMuted`, 8 below; omit the line when there is no named translator.

**Citation line** (group D)

- A full-width **button**: 1px `rule` top and bottom, padding 10 block / 4 inline, min height 44.
- Grid: `[text, centred, 1fr] [chevron 16, goldInk]`, gap 8.
- AR + EN mode: `ui.body`, `inkSoft`: `{poetEn} · {qasidaTitleEn} · {meterEn}`.
- AR mode: `ar.citation`, `dir="rtl"`: `{poetAr} · {qasidaTitleAr} · {meterAr}`.
- Wraps to two balanced lines when long; never truncates.
- Action: opens the Full Qasida sheet (§3.5). Hover/press: text → `ink`, chevron translates 2px in reading direction (not under reduced motion).
- Accessible name: `Open the full qasida: {citation}`.

**Double-tap Like ◇ (iOS and web touch)**

- Target: the verse block (group B) only. Not the translation or the controls.
- Recognise two taps within 300ms and 24pt of each other. Single tap on the verse does nothing (so the gesture never delays another control).
- Effect: toggles `liked`. On like, a 56pt gold heart (`heart.fill`, `gold`) appears centred over the verse: scale 0.6 → 1.15 → 1.0 and opacity 0 → 1 → 0 over 700ms, easing `cubic-bezier(0.3, 0.7, 0.3, 1)`. Haptic: `impact(Light)`. Unlike has no burst; haptic `selection`.
- Like has **no button** in the action row, so it must stay reachable without the gesture. iOS: `accessibilityActions: [{ name: "like", label: "Like" }]` on the verse block, plus a "Like" item in its long-press context menu. Web: a "Like" button that is visually hidden until it receives keyboard focus, placed directly after the verse in tab order.
- Web status: not built in the prototype.

**Props**

```ts
type VerseCardProps = {
  item: Qasida;                 // verified record only
  eyebrow: string;              // e.g. "Today's Verse"
  eyebrowAr: string;            // e.g. "بيت اليوم"
  size?: "md" | "lg";           // default "md"
  title?: boolean;              // poet name becomes the page H1 (reading room)
  study?: boolean;              // adds Transliteration and Commentary switches
  footer?: ReactNode;           // e.g. WhatsApp + App Store buttons
};
```

**States:** default · reciting (one hemistich dimmed) · saved · liked ◇ · AR / AR + EN · staggered / stacked · loading ◇ (skeleton: two verse-height bars at `raised`, no shimmer under reduced motion).

**Accessibility:** card is an `article`. Verse block has `lang="ar"`. VoiceOver reads the bayt as one element: sadr, pause, ʿajuz. Focus order follows visual order A → F. All focus rings: 2px `gold`, offset 2.

### 3.2 On-card 4-Voice Studio Play Pill

Reference: `src/components/site/voice-pill.tsx`, `reading.tsx`.

**Voices** (order is fixed; cycling wraps)

| # | id | Arabic | English |
| --- | --- | --- | --- |
| 1 | `al-rawi` | الراوي | Al-Rawi |
| 2 | `andalusiyyah` | أندلسية | Andalusiyyah |
| 3 | `al-waqar` | الوقار | Al-Waqar |
| 4 | `al-sukun` | السكون | Al-Sukun |

**Geometry**

```text
┌────────────────────────────────────────────────────────┐ height 54 (web) / 58 (iOS)
│ (▶)  الراوي · Al-Rawi                    ● ○ ○ ○        │ radius pill, 1px rule
│ 40   ▬▬▬▬▬▬▬▬▬───────────────────────    0:04 / 0:12   │ fill raised @ 60%
└────────────────────────────────────────────────────────┘
  6 pad · gap 12 · name block flex 1 · gap 12 · meta · 16 end pad
```

| Part | Spec |
| --- | --- |
| Container | Full width of the inner column. Radius pill. 1px `rule`. Fill `raised` at 60% alpha. Padding 6, end padding 16. Gap 12. |
| Play button | Circle 40 (web) / **44 (iOS)**. Fill `gold`, glyph `onGold`, 16. Play glyph nudged 1px toward its point for optical centring. Hover: scale 1.05. |
| Voice name | Row, baseline-aligned, gap 8: Arabic `ar.voice` `ink` · dot `gold` · English Plex 14/500 `ink`, single line, truncates with ellipsis (English only). |
| Progress | 6 below the name. Track 2 high, radius pill, `rule`. Fill `gold`. Always left to right. |
| Voice dots | 4 dots, 6 diameter, gap 4. Active `gold`, others `rule`. Decorative (hidden from assistive tech). |
| Clock | Plex 11, tabular figures, `inkMuted`: `m:ss / m:ss`. 6 below the dots, end-aligned. |

Touch targets: play button 44 on iOS; the voice-name block is one button spanning the full pill height (≥ 44); the pill itself is the swipe surface.

**States**

| State | Play glyph | Progress | Verse | Notes |
| --- | --- | --- | --- | --- |
| `idle` | Play | 0% | all lines full ink | Clock `0:00 / duration` (duration hidden until known ◇) |
| `loading` ◇ | 16pt spinner in `onGold`, 800ms linear rotation (static ring under reduced motion) | Indeterminate: track pulses opacity 1 ↔ 0.5 at 1.2s | unchanged | Enter only if audio is not ready within **150ms**; otherwise go straight to `playing` so cached audio never flashes a spinner |
| `playing` | Pause | Linear, driven by playback position | Inactive hemistich at opacity 0.4, 500ms ease | Play button `accessibilityLabel` "Pause {voice}" |
| `paused` | Play | Frozen | **Highlight stays** on the hemistich where it paused | Resume continues from position |
| `ended` | Play | Resets to 0 after 300ms | both lines full ink | — |
| `error` ◇ | Play | 0% | unchanged | Clock replaced by "تعذّر التشغيل · Retry"; tap retries. Haptic `notification(Error)` |

**Active hemistich:** hemistich 0 (sadr) is active from 0 to `sadrEnd`, hemistich 1 (ʿajuz) after. ◇ `sadrEnd` comes from per-voice timing metadata (`{ voiceId, sadrEndMs }`) shipped with each recording. The web prototype uses the midpoint of a 12-second simulated preview and plays no audio; the pill says so in a caption.

**Voice cycling**

- **Tap the voice name** → next voice (wraps 4 → 1).
- **Swipe the pill** horizontally ≥ 36px/pt: swipe toward the start of the pill's reading direction = next; the other way = previous. In the LTR web layout: swipe left = next, right = previous. Vertical scroll is never captured (`touch-action: pan-y`; iOS: activate the pan only when `|dx| > |dy|` and `|dx| > 10`).
- A swipe never also triggers a tap on the play button or the name.
- On change: the outgoing name fades and slides 8 in the swipe direction over 120ms; the incoming one arrives from the opposite side over 160ms. Haptic `selection`. Under reduced motion: instant swap.
- The chosen voice is global and persisted; every card shows the same voice.

**Instant hand-off ◇:** changing voice while `playing` does not restart the verse. Compute `ratio = position / duration(old)`; start the new voice at `ratio × duration(new)`, snapped back to the start of the current hemistich if within 400ms of it; cross-fade 120ms (old out, new in). Changing voice while `paused` or `idle` only swaps the source. To make this instant, preload the other three voices for the visible card once playback starts (iOS: `expo-audio` players created paused; web: `<audio preload="auto">`).

**One player rule:** only one card plays at a time. Starting another card stops the first and resets its progress. The Listen action (§3.3) and the play button are the same toggle.

**Accessibility:** play button label `Play {voice}` / `Pause {voice}`. Voice button label `Recitation voice: {voice}. Change voice`; iOS also gets `accessibilityRole="adjustable"` with increment/decrement mapped to next/previous voice, so swipe is never the only way. Announce voice changes politely (`aria-live="polite"` / `AccessibilityInfo.announceForAccessibility`).

### 3.3 Share-first 4-action row

Reference: `src/components/site/verse-actions.tsx`.

```text
───────────────────────────────────────────────  1px rule, 16 above the row
  ⌑          🔈        ┌──────────────┐     📖
 Save      Listen      │  ↗  Share    │   Full qasida
                       └──────────────┘
```

| Item | Order | Style | Size | Icon (24) | Label |
| --- | --- | --- | --- | --- | --- |
| Save | 1 | Quiet: icon over label | min 56 wide × 52 high | `bookmark` → filled `gold` when saved | "Save" → "Saved" · حفظ |
| Listen | 2 | Quiet | min 56 × 52 | `volume-2` → `pause` while this card plays | "Listen" · استماع |
| **Share** | 3 | **Filled `gold` pill**, the only filled control on the card | height **44**, padding-inline 20 (< 640) / 28, radius pill, `soft` shadow | `share-2`, 16, leading | "Share" · مشاركة, `ui.button`, `onGold` |
| Full qasida | 4 | Quiet | min 56 × 52 | `book-open` | "Full qasida" · القصيدة كاملة |

- Row: `justify-content: space-between`, gap 4, full width of the inner column (max 576). Order is visual left → right on web; on an RTL iOS device the row mirrors.
- Quiet button: padding 6, radius 12, gap 4 between icon and label, `ui.action`, colour `inkSoft`; hover/press fill `raised`, text `ink`. Saved state text `goldInk`.
- Every target is at least 44×44. On iOS add `hitSlop` so adjacent targets meet without gaps.
- Group has `role="group"` and label "Verse actions". Save and Listen expose `aria-pressed` / `accessibilityState.selected`.
- Save: bookmark runs the settle animation (§4.2) on save only; none on remove. Haptic `impact(Medium)` on save, `selection` on remove.
- Share opens the Share Card Studio. It never calls the system share sheet directly.
- There is no Like, no Nadim, no overflow in this row. Like is double-tap (§3.1); Nadim lives in the Full Qasida view.

### 3.4 Share Card Studio and export templates

Reference: `src/components/site/share-studio.tsx`. The prototype renders the live preview and shares text + link; **image export is not built** (§6).

**Studio layout**

- Web: dialog, max width 768, radius 24, two columns ≥ 768px (`1.15fr 1fr`): preview on a `raised` panel (padding 32), controls (padding 32). One column below 768px, preview first.
- iOS ◇: sheet at the large detent, grabber visible; preview on top at 60% of sheet height, controls below, actions pinned above the home indicator.
- Controls, in order: eyebrow "Share card" · title `en.h3` · **Size** radiogroup (three pills, height 36 web / 44 iOS, each with a tiny outline of its ratio) · **English translation** switch between two `rule` hairlines · one-line note that the card follows the reading theme · actions: **WhatsApp** (filled `gold`) and **Copy link** (outline). iOS ◇ adds **Save image** and **More…** (system share sheet).
- The English switch defaults to the card's current AR / AR + EN state.
- The preview always renders in the reader's **active reading theme** using the same tokens as the page.

**Export canvas rules**

- Render at exact pixel size, sRGB, PNG. iOS: `react-native-view-shot` on an off-screen view of `width 360pt` at `pixelRatio 3` (= 1080px), so every px below is `px / 3` pt. Web ◇: render the same component at 1080 CSS px width off-screen and rasterise.
- Background `background` + theme grain (same opacity token) + khatam watermark in `gold` at **0.05**, tile 216px (2× the on-screen 96 tile scaled for 1080).
- All text is live text in Amiri / Lora, never a screenshot of the app chrome.
- Arabic line height is `round(size × 2.1)`.
- **Fit rule:** each hemistich must fit on one line at the template size; if not, step the verse size down by 4px to the listed minimum; if it still does not fit, allow two lines per hemistich at the minimum size. Never truncate, never drop tashkeel.

**Template A — 1:1 Square, `1080 × 1080`**

| Element | Geometry |
| --- | --- |
| Safe margin | 86 on all sides (content width 908) |
| Content stack | Vertically centred in the canvas, centre-aligned |
| Star ornament | 65 × 65, `gold` |
| Verse | 43 below star. Amiri 400, **68 / 143**, min 52 / 109, `ink`. Sadr aligned to the right safe edge, ʿajuz to the left safe edge, gap 0 |
| Short rule (EN on) | 43 below verse, 194 × 2, `rule` |
| English (EN on) | 43 below rule. Lora italic **38 / 52**, `inkSoft`, max 3 lines, in “ ” |
| Citation | 54 below. Amiri **36 / 76**, `goldInk`: `{poetAr} · {meterAr}`. EN on: second line Plex 28 / 36, `inkMuted`, letter-spacing 0.7: `{poetEn} · {meterEn}` |
| Wordmark | Centred, baseline block **54 from the bottom edge**: star 37 + gap 16 + `نور الحكمة` Amiri 400, 37, `ink` |

**Template B — 9:16 Story, `1080 × 1920`**

| Element | Geometry |
| --- | --- |
| Safe margins | Inline 86. **Top 250 and bottom 250 kept clear of all text** (platform UI overlays these bands) ◇ |
| Content stack | Vertically centred in the canvas |
| Star ornament | 65 × 65 |
| Verse | 43 below star. Amiri **77 / 162**, min 60 / 126. Gap between hemistichs 32 |
| Short rule | 43 below, 194 × 2 |
| English | 43 below. Lora italic **46 / 64**, max 4 lines |
| Citation | 54 below. Amiri **48 / 101**; EN line Plex 37 / 48 |
| Wordmark | Centred, **bottom edge of the block 280 from the canvas bottom** ◇: star 48 + gap 16 + Amiri 48 |

**Template C — WhatsApp Status, `1080 × 1920`**

Same canvas as Story, but the verse sits on an inner framed card so it reads as an object and stays clear of WhatsApp's header (avatar, name, progress bars) and reply bar.

| Element | Geometry |
| --- | --- |
| Outer canvas | `background` + grain + watermark, as above |
| Inner card | x 65 → 1015 (width 950), y **281 → 1639** (height 1358). Fill `card`, 2px `rule` border, radius 54, `soft` shadow |
| Inner padding | 65 inline |
| Content stack | Vertically centred in the inner card |
| Star ornament | 65 × 65 |
| Verse | Amiri **64 / 134**, min 52 / 109. Gap between hemistichs 32 |
| English | Lora italic **46 / 64**, max 4 lines |
| Citation | Amiri **48 / 101**; EN line Plex 37 / 48 |
| Wordmark | Centred in the lower band, **bottom edge of the block 190 from the canvas bottom** ◇ (inside the 281 band, above the reply bar): star 48 + Amiri 48 |

**Across the five themes** — the templates never change geometry; only tokens change.

| Theme | Canvas | Inner card (C) | Verse | Citation | Rule / border | Star + watermark |
| --- | --- | --- | --- | --- | --- | --- |
| default | `#F7F5F0` | `#FFFFFF` | `#1C1C1E` | `#8C6528` | `rgba(212,160,84,0.50)` | `#D4A054` |
| andalusian-parchment | `#F3E6C8` | `#F8F1DE` | `#3B2A1A` | `#6B4A1B` | `rgba(184,134,11,0.55)` | `#B8860B` |
| damascus-night | `#0B1220` | `#141C2E` | `#F3E6C8` | `#C9A227` | `rgba(201,162,39,0.36)` | `#C9A227` |
| cordoba-emerald | `#0F2A22` | `#16382E` | `#F4EDE0` | `#C4A35A` | `rgba(196,163,90,0.42)` | `#C4A35A` |
| dawn-rosewater | `#F6E6DC` | `#FBF3EE` | `#4A1C28` | `#754D36` | `rgba(139,69,87,0.32)` | `#8C6A4A` |

`default-dark` exports with its own tokens when it is the active theme.

**Share payloads**

- WhatsApp: `https://wa.me/?text=` + URL-encoded text: sadr, newline, ʿajuz, blank line, `— {poetAr}`, blank line, the verse URL. iOS ◇ shares the PNG through the share sheet with the same text as the caption.
- Copy link: the canonical verse URL — `https://nooralhikmah.com/today?verse={id}` in the prototype, `https://nooralhikmah.com/poems/{id}` once verse pages ship (§3.7), with the old form redirecting. Confirmation: button label becomes "Copied" for 2s; haptic `notification(Success)`.
- The wordmark is the only branding on the card. No URL, QR code, App Store badge or handle on the image.

**QA matrix (required before release):** 3 templates × 6 themes × EN on/off × the longest and shortest verified verse = 72 renders, checked for clipped tashkeel, fit-rule behaviour, and wordmark position. Verify B and C on a device inside Instagram and WhatsApp: the 250 / 280 / 281 / 190 values are conservative working numbers, not published platform constants.

### 3.5 Full Qasida sheet

Reference: `src/components/site/qasida-sheet.tsx`. Opened by the citation line and by the Full qasida action.

- Web: right-side drawer, full width below 640px, max width 576 above. Fill `background`. Padding 40 block, 24 inline (< 640) / 40. iOS ◇: full-height sheet with grabber, same padding scale (24 inline).
- Khatam watermark across the top 192 only, `gold` at 0.05.
- Header: eyebrow "Full qasida · القصيدة" (`goldInk`); title in Arabic, Amiri 36 / 76, `ink`; then `{titleEn} — {poetEn}, {poetDates}` in Lora 20, `inkSoft`.
- Facts row: three equal columns between two `rule` hairlines, padding 16 block: Era · Meter · Verses. Label `ui.eyebrow` `inkMuted`, value `ui.body`.
- Body (web, live): the verified verse (`ar.verse.sm` / `.md`, staggered), a 64-wide rule, the translation (Lora italic 20), translator credit, then the commentary with a 1px `gold` start border and 16 start padding (Lora 18, `inkSoft`).
- Body (iOS ◇, full text): numbered bayts, staggered, 1pt `rule` between bayts; the bayt the reader came from carries a 2pt `gold` start border and is scrolled into view.
- Footer: web states that one verified verse is shown and all `{verseCount}` are in the iOS archive, then "Open in the reading room" (teal pill) and "Read it all on iOS" (outline pill). iOS ◇: Nadim entry point.

### 3.6 iOS v1.0.5 layout fixes ◇

**(a) Swipe coach mark replaces the header instruction**

- Remove the persistent heading "تصفح القصائد بالسحب" from the feed. The filter and speaker buttons keep the top row to themselves: 44×44 each, 16 from the screen edges, top = safe-area top + 8.
- First run only (flag `coach.swipe.v1` unset): 600ms after the first verse settles, show a pill centred horizontally, 24 above the tab bar: height 40, padding-inline 16, radius pill, fill `rgba(28,28,30,0.72)` with background blur 20, text Plex 14 `#F7F5F0` "اسحب لتصفّح القصائد", leading chevron-up 16 that nudges up 6pt and back, 1200ms loop.
- Fade in 400ms. Dismiss on the first vertical swipe or after 4s, whichever comes first: fade out 600ms. Set the flag on dismiss; never show again.
- Reduced motion: no nudge; opacity fades only. VoiceOver: do not show the pill; add the hint "Swipe up or down for the next poem" to the feed's accessibility hint instead.
- It never overlaps a control and never intercepts touches (`pointerEvents="none"`).

**(b) Tab bar safe area**

- Bar height = `56 + insets.bottom` (use `useSafeAreaInsets`; never a hard-coded 34 or 83).
- Item: icon 24, gap 4, label Plex 500 11 / 14, `numberOfLines={1}`, `allowFontScaling` capped at `maxFontSizeMultiplier={1.3}`.
- Padding: 8 above the icon; label baseline at least 6 above the safe-area inset. No fixed item height that can clip Arabic descenders — "الرئيسة" and "المحفوظات" must show full glyphs including the tāʾ marbūṭa dots and the ḥāʾ/ẓāʾ ascenders at Dynamic Type XL.
- Fill `card`, 1pt `border` on top, no shadow. Active `primary` (`brand` in default-dark), inactive `inkMuted`.
- Each item's touch area is the full column, minimum 44 high.
- Test on iPhone SE (inset 0), 15 (34), and with Display Zoom on.

**(c) Saved header: one title**

- Exactly one title: the large navigation title "المحفوظات". Delete the second gold heading "مجموعتك الخاصة" and the divider that crossed it.
- "مجموعتك الخاصة" may survive only as a one-line subtitle under the title: Plex 14, `inkMuted`, 4 below, no rule.
- Segmented control (القصائد / الشعراء / المحادثات) sits 16 below, height 36, full width minus 32, radius 10, track `raised`, selected `card` + `soft` shadow. Screen-edge spacing 16.

**(d) Saved empty state**

```text
        (transparent line illustration, 120pt)
            لا توجد قصائد محفوظة بعد
     احفظ بيتًا ليبقى هنا متى عدتَ إليه
          ┌──────────────────────┐
          │    استكشف القصائد     │   primary pill, height 48
          └──────────────────────┘
   ─────────  ابدأ من هنا  ─────────
   ┌──────────────────────────────────┐
   │ sadr … ʿajuz            ⌑ Save   │  × 3–4 starter verses
   └──────────────────────────────────┘
```

- Illustration: **transparent background**, single-weight line art (1.5pt stroke) in `gold` with `inkMuted` secondary strokes, 120×120. No cream square, no drop shadow. Decorative.
- Title: Amiri 22 / 46, `ink`. Body: Plex 14 / 22, `inkMuted`, max width 280. Gap 8.
- CTA "استكشف القصائد": `primary` fill, `onPrimary`, height 48, padding-inline 28, radius pill, 24 below the body. Navigates to the Library tab.
- Starter verses: 32 below the CTA, a centred label between two `rule` hairlines, then 3 rows (4 on screens ≥ 800pt tall). Each row: `card`, radius 16, 1pt `border`, padding 16; verse Amiri 20 / 42 staggered; poet · bahr Plex 12 `inkMuted`; trailing 44×44 bookmark button. One tap saves the verse with the settle animation; the row then moves into the saved list (300ms layout transition) and the empty state gives way once the first item exists.
- Starter verses come from a curated list of verified archive ids — never generated. The web prototype uses three of the four verified sample verses.
- Each segment has its own empty copy; الشعراء and المحادثات reuse the layout without starter verses.

**(e) Library tab replaces Settings**

- Tab order: الرئيسة (Home) · المكتبة (Library) · المحفوظات (Saved). Further tabs keep their current place. Settings moves behind a 44×44 gear in the Library header's trailing corner.
- Library screen, top to bottom:
  1. Large title "المكتبة" with the counts line: `889 قصيدة · 30,742 بيتًا · 133 شاعرًا` (Plex 13, `inkMuted`).
  2. Search field: height 44, radius pill, `card`, 1pt `input`, leading magnifier 18. Matches Arabic with and without tashkeel, and Latin poet names.
  3. Era chips, one horizontally scrolling row: الجاهلي · الأموي · العباسي · الأندلسي.
  4. Theme chips, second row: الفخر · الحكمة · الغزل · الرثاء · الزهد, each with a 10pt dot filled with its gradient (§1.3 `themeGradient`).
  5. Section "الشعراء": poet index rows — name Amiri 20, dates Plex 12 `inkMuted`, trailing `{n} قصيدة · {n} بيتًا` Plex 12 tabular, chevron. Row min height 56, 1pt `border` separators. Sorted by era, then death date; an alphabetical index rail is optional.
  6. Qasida results list when a search or chip is active.
- Chip: height 36 visual (hitSlop to 44), padding-inline 14, radius pill, 1pt `border`, Plex 13. Selected: `primary` fill, `onPrimary`. Gap 8. Single-select within a row; era and theme combine.
- **Dismissible feed filter chip:** when the feed is filtered from the Library (era, theme or poet), a chip appears top-centre on the feed, 8 below the safe area, between the two header buttons: height 32, radius pill, fill `rgba(28,28,30,0.55)` + blur, text `#F7F5F0` Plex 13 e.g. "الحكمة · العباسي", trailing `xmark` 14 inside a 44×44 hit area. Tap ✕ clears the filter and returns the feed to all poems (haptic `selection`); tap the label opens the Library with the filter preselected. It appears with a 200ms fade + 6pt drop.

### 3.7 Web conversion and SEO surfaces

Status column: **Live** = in the prototype; **Planned** ◇ = specified here, not built.

| Surface | Path | Status | Purpose | Primary CTA |
| --- | --- | --- | --- | --- |
| Home | `/` | Live | Editorial hero on `gradient-mystical`, Today's Verse card, four pillars, themes strip, signup card | App Store + Share |
| Reading room | `/today` | Live | Theme picker, large verse card with study toggles, signup bar | Share |
| Library | `/library` | Live | Counts header, bilingual search, era/theme chips, poet index, Saved shelf (`#saved`) | Open sample → App Store |
| Journal | `/blog`, `/blog/$slug` | Live | Essays with verdict badges (verified / misattributed) | Daily Verse signup |
| Theme pages | `/themes/$theme` | Planned ◇ | One page per theme (`fakhr`, `hikmah`, `ghazal`, `ritha`, `zuhd`): gradient header, gloss, verified verses of that theme | App Store |
| Verse pages | `/poems/$id` | Planned ◇ | One verified bayt: the share-link landing page; verse card `lg`, citation, Full Qasida link | Share + App Store |
| Qasida pages | `/qasidas/$id` | Planned ◇ | Poet, bahr, era, verified excerpt, link into the app for the full text | App Store |

**Head rules (every route)**

- Unique `<title>` (≤ 60 chars) and meta description (≤ 155). Pattern for verse pages: `{poetEn} — {first words of translation} | Noor Al Hikmah`.
- `og:title`, `og:description`, `og:type`, `twitter:card=summary_large_image`. `og:image` only where a real absolute image URL exists; for verse pages this is the 1:1 share card rendered in the `default` theme ◇.
- `<link rel="canonical">` self-referencing; share links always use the canonical verse URL.
- `<html lang="en">`; Arabic content marked `lang="ar"`. ◇ When an Arabic-first locale ships, add `hreflang` pairs.
- Structured data ◇: `/poems/*` and `/qasidas/*` as `CreativeWork` with `inLanguage: "ar"`, `author` (the poet as `Person`, with birth/death dates only when sourced), `isPartOf`; `/blog/*` as `Article` with **`author` and `publisher` set to the Organization "Noor Al Hikmah"** — never a person.
- Sitemap and `robots.txt` list every live route. Programmatic pages are generated only from verified records; publishing limit is 50,000 files, comfortably above 889 qasidas + 133 poets, but do not emit one static file per verse (30,742) without checking that budget.

**Smart App Banner ◇**

```html
<meta name="apple-itunes-app" content="app-id=6758536403, app-argument=https://nooralhikmah.com/today" />
```

- Set in the root head; on `/poems/*` and `/qasidas/*` override `app-argument` with that page's canonical URL so the app can open the same verse.
- It is shown by Safari on iOS only; the page must not render a second custom banner on iOS Safari. Other browsers get the in-page App Store button only.
- The app must handle the URL as a universal link (`/today`, `/poems/:id`, `/qasidas/:id`).

**Daily Verse and Android waitlist card** (Live: `src/components/site/signup.tsx`)

- Card: `card` + grain, radius 24, 1px `border`, padding 24 (< 640) / 40.
- Bilingual heading (Lora `en.h2` + Amiri line), one sentence of body.
- Form row: email field (height 44, radius pill, `card`, 1px `input`, Plex 16 to prevent iOS zoom) + submit (teal pill, height 44). Stacks below 640px.
- Checkbox: "Notify me when the Android app launches · أعلمني عند إطلاق تطبيق أندرويد".
- States: idle · submitting (button disabled, label "Joining…") · success (form replaced by a confirmation line, `role="status"`) · error (inline, `destructive`, `role="alert"`). A repeat email is treated as success.
- Hidden honeypot field; server-side validation; submissions stored and the owner notified by email.
- No pop-ups, no exit-intent, no countdowns.

### 3.8 Supporting components (both platforms)

| Component | Spec |
| --- | --- |
| Pill button | Height 40 (web default) / 44 (primary, iOS all). Radius pill. Padding-inline 20. `ui.button`. Variants: `gold` (fill `gold`, text `onGold`, hover `goldLight`), `teal` (fill `primary`, text `onPrimary`), `outline` (1px `border`, text `ink`, hover border `gold`). Disabled: opacity 0.5. Focus: 2px `gold` ring, offset 2. |
| Chip | Height 36, padding-inline 14, radius pill, 1px `border`, `card`. Selected `primary`. Active-filter chip adds a trailing ✕ in a 24 circle (44 hit area). |
| Theme picker | Row of 36 circular buttons (iOS: 36 + hitSlop 4), each holding a 24 swatch split between that theme's `background` and `gold`, 1px `input` outline; the selected button gets the `gold` border. Active theme name beside the row: Amiri + Plex. Role `radiogroup`. Header variant: a 36-high pill that opens a 288-wide menu (radius 20) listing the themes. Dark is offered separately from the five curated swatches. |
| Divider | 1px `rule`, optionally with a centred 16 star. |
| Verdict badge | Height 24, radius pill, Plex 11/500. Verified: `primary` @ 12% fill, `brand` text. Misattributed: `destructive` @ 12% fill, `destructive` text. Always with a text label, never colour alone. |
| Theme card | Radius 20, `gradient-*` fill, star-field at 0.10 in `onGradient`, text `onGradient`, Arabic name Amiri 28, English Lora 18, gloss Plex 13 @ 80%. |

### 3.9 Data contract

```ts
type Qasida = {
  id: string;                 // stable slug, used in URLs
  poetAr: string; poetEn: string; poetDates: string;
  titleAr: string; titleEn: string;
  meterAr: string; meterEn: string;      // bahr
  era: "pre-islamic" | "umayyad" | "abbasid" | "andalusian";
  theme: "fakhr" | "hikmah" | "ghazal" | "ritha" | "zuhd";
  sadr: string; ajuz: string;            // verified text with tashkeel
  translation: string; translator?: string;
  translit: [string, string];
  commentary: string;
  verseCount: number;
};
```

Verified verses in the web prototype (`src/lib/poetry.ts` — the only file that may contain Arabic verse): the opening of Imruʾ al-Qays's Muʿallaqah (**RIGHTS FLAG — DO NOT SHIP A. J. Arberry 1957 translation in `Noor-Al-Hikmah-V1.1`; swap for our verified archive translation or pre-1923 public-domain Blunt 1903**); al-Mutanabbī "الخيل والليل"; al-Mutanabbī "على قدر أهل العزم"; al-Khansāʾ "أعينيّ جودا" (`المتقارب`, 8 verses in `Diwan al-Khansa'` `JK007532`). Bind all verse counts dynamically from the live archive API when porting; never hardcode prototype fixture counts. Every fixture, screenshot, share-card QA render and starter verse draws from verified records only.

---

## 4. Motion, haptics and tactile craft

### 4.1 Easing curves

| Name | Curve | Use |
| --- | --- | --- |
| `ease.standard` | `ease` = `cubic-bezier(0.25, 0.1, 0.25, 1)` | Colour cross-fades |
| `ease.rise` | `cubic-bezier(0.2, 0.7, 0.2, 1)` | Entrances, reveals |
| `ease.settle` | `cubic-bezier(0.3, 0.7, 0.3, 1)` | Bookmark settle, like burst |
| `ease.linear` | `linear` | Audio progress only |

React Native: `Easing.bezier(...)` with the same control points (Reanimated).

### 4.2 Motion table

| Motion | Duration | Easing | Properties | Reduced-motion fallback |
| --- | --- | --- | --- | --- |
| **Theme cross-fade** | **250ms** | `ease.standard` | `background-color`, `color`, `border-color`, `fill`, `stroke`, `box-shadow` on every element at once. Web: add class `theme-fade` to `<html>` just before changing `data-theme`, remove it 300ms later. iOS: animate one shared value 0 → 1 and `interpolateColor` each token; the grain image cross-fades by opacity. | Instant swap, no transition |
| **Bookmark gold settle** | 500ms | `ease.settle` | Keyframes: 0% `translateY(0) scale(1)` → 35% `translateY(-5) scale(1.28)` → 70% `translateY(1) scale(0.94)` → 100% `translateY(0) scale(1)`. Fill switches to `gold` at 0%. Runs on save only. | Fill change only |
| **Hemistich staggered reveal** ◇ | 420ms each, ʿajuz starts **180ms** after sadr (total 600ms) | `ease.rise` | Each hemistich: opacity 0 → 1, `translateY(8 → 0)`. Runs when a verse becomes the current one (feed snap, page load). Translation follows 120ms after the ʿajuz starts: opacity only, 300ms. | All text visible immediately |
| Page entrance (web, live) | 900ms | `ease.rise` | Hero blocks: opacity 0 → 1, `translateY(10 → 0)` | None |
| Reciting dim | 500ms | `ease.standard` | Inactive hemistich opacity 1 → 0.4 | Kept (opacity only, no movement) |
| Audio progress | 100ms steps | `ease.linear` | Width | Kept |
| Voice name swap | 120ms out / 160ms in | `ease.rise` | Opacity + 8 translateX | Instant swap |
| Voice cross-fade (audio) | 120ms | linear | Volume | Kept |
| Like burst ◇ | 700ms | `ease.settle` | Scale 0.6 → 1.15 → 1.0, opacity 0 → 1 → 0 | Heart fill appears for 400ms, opacity only |
| Press feedback | 120ms | `ease.standard` | Quiet buttons: fill; pills: scale 0.98 (iOS) / colour (web) | Colour only |
| Sheet / drawer | 320ms in, 240ms out | `ease.rise` | Translate + scrim opacity 0 → 0.4 | Opacity only, 150ms |
| Chip / filter chip | 200ms | `ease.rise` | Opacity + 6 translateY | Opacity only |
| Coach mark ◇ | 400ms in, 600ms out; nudge 1200ms loop | `ease.rise` | Opacity; chevron translateY 6 | Opacity only, no nudge |
| Saved row → list ◇ | 300ms | `ease.rise` | Layout transition | Instant |

Rules: nothing loops except the loading spinner and the coach chevron. No parallax, no spring overshoot beyond the settle, no motion longer than 900ms. Never animate verse `font-size` or `line-height`.

### 4.3 Haptics (iOS, `expo-haptics`)

| Trigger | Call |
| --- | --- |
| Save a verse | `Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium)` — fired at the 35% peak of the settle (175ms) |
| Remove from Saved | `Haptics.selectionAsync()` |
| Like (double-tap) | `Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)` |
| Unlike | `Haptics.selectionAsync()` |
| Play / pause | `Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)` |
| Change voice (tap or swipe) | `Haptics.selectionAsync()` |
| Change reading theme | `Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Soft)` — at the start of the cross-fade |
| AR / AR + EN, stacked toggle, chips, share-size pills | `Haptics.selectionAsync()` |
| Feed snaps to a new verse | `Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Soft)` |
| Share image saved / link copied | `Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)` |
| Audio or export error | `Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error)` |
| Open Share studio / Full Qasida sheet | none (the sheet motion is the feedback) |

Never fire more than one haptic per user action. Haptics are independent of Reduce Motion (they follow the system haptics setting); offer one in-app switch "الاهتزاز" in Settings. The web has no haptics.

### 4.4 Reduced motion

```css
/* Web */
@media (prefers-reduced-motion: reduce) {
  html.theme-fade, html.theme-fade *, html.theme-fade *::before, html.theme-fade *::after {
    transition: none !important;
  }
  .animate-rise, .animate-settle { animation: none; }
}
```

```ts
// iOS
import { AccessibilityInfo } from "react-native";
import { useEffect, useState } from "react";

export function useReduceMotion() {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    void AccessibilityInfo.isReduceMotionEnabled().then(setReduce);
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduce);
    return () => sub.remove();
  }, []);
  return reduce;
}
// Reanimated alternative: useReducedMotion()
```

Every row of §4.2 names its fallback. The principle: keep state changes and opacity, drop translation, scale and loops.

### 4.5 Tactile craft checklist

- Each theme has its **own** grain texture and hairline colour (§1.3, §5.2); grain is never above 4%, watermark never above 6%.
- Grain and watermark are drawn in the theme's ink/gold through a mask, so they re-tint during the cross-fade instead of popping.
- Gold is used three ways only: hairlines, one filled control per card (Share; the play button is its partner inside the pill), and small text in `goldInk`.
- Cards: 24 radius, 1px border, one soft shadow. No inner shadows, no glass, no glow.
- Gradients appear only on theme cards, the home hero and the theme dots.

---

## 5. Asset and icon inventory

### 5.1 Icon mapping

Stroke 1.75–2, sizes 16 (inline), 20 (controls), 24 (action row, tab bar). Web uses `lucide-react`; iOS uses SF Symbols via `expo-symbols`, weight `regular`, with `lucide-react-native` as the fallback where noted.

| Purpose | Lucide | Feather | SF Symbol |
| --- | --- | --- | --- |
| Save | `Bookmark` | `bookmark` | `bookmark` |
| Saved | `Bookmark` (filled) | `bookmark` (filled) | `bookmark.fill` |
| Listen | `Volume2` | `volume-2` | `speaker.wave.2` |
| Play | `Play` | `play` | `play.fill` |
| Pause | `Pause` | `pause` | `pause.fill` |
| Share | `Share2` | `share-2` | `square.and.arrow.up` |
| Full qasida | `BookOpen` | `book-open` | `book` |
| Like (burst, context menu) | `Heart` | `heart` | `heart` / `heart.fill` |
| Citation chevron | `ChevronRight` | `chevron-right` | `chevron.forward` (auto-mirrors) |
| Stacked view | `AlignCenter` | `align-center` | `text.aligncenter` |
| Search | `Search` | `search` | `magnifyingglass` |
| Dismiss / clear filter | `X` | `x` | `xmark` |
| Confirm / copied | `Check` | `check` | `checkmark` |
| Copy link | `Link2` | `link-2` | `link` |
| Reading themes | `Palette` | — (use Lucide) | `paintpalette` |
| Dark toggle | `Moon` / `Sun` | `moon` / `sun` | `moon` / `sun.max` |
| Feed filter | `SlidersHorizontal` | `sliders` | `line.3.horizontal.decrease` |
| Tab: Home | `Home` | `home` | `house` |
| Tab: Library | `Library` | — (use Lucide) | `books.vertical` |
| Tab: Saved | `Bookmark` | `bookmark` | `bookmark` |
| Nadim (companion) | `MessagesSquare` | `message-square` | `bubble.left.and.bubble.right` |
| Settings | `Settings` | `settings` | `gearshape` |
| Email | `Mail` | `mail` | `envelope` |
| Coach mark | `ChevronUp` | `chevron-up` | `chevron.up` |
| WhatsApp | `MessageCircle` in the prototype; replace with the official single-colour brand glyph (custom SVG) | `message-circle` | — (custom SVG) |

Selected tab icons use the `.fill` variant on iOS. Icons inherit text colour; never colour an icon independently of its label except the saved bookmark (`gold`).

### 5.2 SVG pattern specs

**Khatam lattice — watermark** (verse card, share cards, sheet headers)

- Tile 96 × 96, stroke 1, no fill, drawn as an alpha mask and coloured by the layer's colour (`gold`).
- Opacity: **0.045** on verse cards, **0.05** on share cards. Ceiling 0.06.
- Position centred, repeat both axes, clipped to the card radius.

```svg
<svg xmlns='http://www.w3.org/2000/svg' width='96' height='96' viewBox='0 0 96 96'><path fill='none' stroke='black' stroke-width='1' d='M26 26H70V70H26ZM48 17L79 48L48 79L17 48ZM48 0V17M48 79V96M0 48H17M79 48H96M0 22L22 0M74 0L96 22M96 74L74 96M22 96L0 74M26 26L11 11M70 26L85 11M70 70L85 85M26 70L11 85'/></svg>
```

**Eight-point star — ornament**

- Used at 16 (dividers), 24 (card title), 65px (share card). Colour `gold`. Source of truth: `Star` in `src/components/site/ornament.tsx`.

```tsx
export function Star({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={cn("size-4 text-gold", className)}>
      <g fill="none" stroke="currentColor" strokeWidth="1">
        <rect x="5" y="5" width="14" height="14" />
        <rect x="5" y="5" width="14" height="14" transform="rotate(45 12 12)" />
      </g>
    </svg>
  );
}
```

**Star field** (home hero and theme cards only)

- Tile 120 × 120, stroke 1, mask coloured `onGradient`, opacity 0.10. Never on reading surfaces. Source: `pattern-stars` in `src/styles.css`.

**Paper grain** (page and every paper surface)

- SVG `feTurbulence type="fractalNoise"`, tile 240 × 240, `stitchTiles="stitch"`, used as an alpha mask over the theme's `ink` at the theme's `grainOpacity`.

```svg
<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 3 0 0 0 -1'/></filter><rect width='100%' height='100%' filter='url(#n)'/></svg>
```

| Theme | `baseFrequency` | `numOctaves` | Opacity | Character |
| --- | --- | --- | --- | --- |
| default | `0.85` | 2 | 0.032 | Fine laid paper |
| default-dark | `1.05` | 2 | 0.035 | Fine, slightly denser |
| andalusian-parchment | `0.03 0.8` | 3 | 0.024 | Horizontal vellum fibre |
| damascus-night | `1.3` | 1 | 0.036 | Sharp, starry speckle |
| cordoba-emerald | `0.7 0.09` | 3 | 0.036 | Vertical silk weave |
| dawn-rosewater | `0.55` | 3 | 0.030 | Soft cotton rag |

iOS: pre-render each grain as a 240pt tileable PNG (@2x, @3x, 8-bit alpha) named by `grainAsset` (§1.6) and draw it with `resizeMode="repeat"` and `tintColor: ink`, `opacity: grainOpacity`. Do not run turbulence filters at runtime on device.

### 5.3 Raster and illustration assets

| Asset | Format | Sizes | Notes |
| --- | --- | --- | --- |
| Grain tiles × 6 | PNG, alpha | 240pt @2x/@3x | iOS only; web uses inline SVG |
| Saved empty illustration | SVG (web) / PDF vector or SVG (iOS) | 120 × 120 | Transparent, 1.5 stroke, `gold` + `inkMuted`; one file, tinted at runtime |
| Favicon / app mark | SVG | 32, 180, 512 | Star on `brandTeal` |
| Share card exports | PNG, sRGB | 1080×1080, 1080×1920 | Generated, never bundled |
| Fonts | TTF via Expo Google Fonts | Amiri 400/700, Lora 400/400i/500/600/700, Plex Sans Arabic 400/500 | Load before first render; hold the splash until ready |

### 5.4 Reusable component list

| Component | Web (this repo) | React Native (Expo) ◇ | Notes |
| --- | --- | --- | --- |
| Theme provider + boot | `site/theme.tsx` | `ReadingThemeProvider.tsx` | Same ids, same storage key |
| Theme picker / menu | `site/theme.tsx` | `ThemePicker.tsx` | Five swatches + Dark toggle |
| Reading state (saved, voice, playback) | `site/reading.tsx` | `ReadingStore.ts` | iOS persists saved + liked |
| Verse lines | `site/verse.tsx` | `VerseLines.tsx` | Stagger / stacked, wrap guard |
| Verse card | `site/verse-card.tsx` | `VerseCard.tsx` | §3.1 |
| Voice pill | `site/voice-pill.tsx` | `VoicePill.tsx` | §3.2 |
| Action row | `site/verse-actions.tsx` | `VerseActions.tsx` | §3.3 |
| Share card + studio | `site/share-studio.tsx` | `ShareCard.tsx`, `ShareStudio.tsx` | One `ShareCard` renders preview and export |
| Full qasida sheet | `site/qasida-sheet.tsx` | `QasidaSheet.tsx` | §3.5 |
| Saved shelf / empty state | `site/saved-shelf.tsx` | `SavedEmptyState.tsx` | §3.6 d |
| Ornaments (Star, Divider, Eyebrow) | `site/ornament.tsx` | `Ornament.tsx` | react-native-svg |
| Paper (grain + watermark layer) | `paper`, `pattern-arabesque` utilities | `Paper.tsx` | Wraps any surface |
| Pills, chips | `site/share.tsx` | `Pill.tsx`, `Chip.tsx` | §3.8 |
| Signup card | `site/signup.tsx` | — | Web only |
| Header / footer | `site/chrome.tsx` | — | Web only |
| Coach mark | — | `SwipeCoachMark.tsx` | iOS only |
| Tab bar | — | `TabBar.tsx` | iOS only |
| Feed filter chip | — | `FeedFilterChip.tsx` | iOS only |
| Library screen | `routes/library.tsx` | `LibraryScreen.tsx` | Same sections |
| Data | `lib/poetry.ts`, `lib/journal.ts` | archive API | Only source of verse |

---

## 6. Gaps between this spec and the live web prototype

Work to schedule; nothing here is hidden behaviour.

| # | Area | Prototype today | Spec |
| --- | --- | --- | --- |
| 1 | Theme ids | `andalusian`, `damascus`, `cordoba`, `rosewater`, `dark`; Dark appears as a sixth swatch | `andalusian-parchment`, `damascus-night`, `cordoba-emerald`, `dawn-rosewater`, `default-dark` (migrate the stored value); Dark as a separate toggle |
| 2 | Audio | 12-second simulated progress, no sound, captioned as a preview | Real recordings, `loading` / `error` states, timing metadata, instant hand-off |
| 3 | Share export | Live preview; shares text + link | PNG export of the three templates |
| 4 | Story / Status wordmark | 97px from the bottom at 1080 scale | 280px (Story) and 190px (Status) to clear platform UI |
| 5 | Play button, web | 40px | 44px on touch layouts |
| 6 | Double-tap Like | Not built | §3.1 |
| 7 | Hemistich reveal | Whole block rises over 900ms | Per-hemistich 420ms + 180ms offset |
| 8 | Saved verses | Kept for the visit only | Persisted on iOS; web stays session-only until reader accounts exist |
| 9 | Routes | `/`, `/today`, `/library`, `/blog` | Add `/themes/*`, `/poems/*`, `/qasidas/*`, Smart App Banner, structured data |
| 10 | Voice swap animation | Instant text swap | 120 / 160ms slide |

## 7. Open items to confirm

1. **RESOLVED (Scholar sign-off 2026-12-24):** Al-Khansāʾ (`أعينيّ جودا ولا تجمدا`) is `المتقارب` (`متقارب تام`), **8 verses** in `Diwan al-Khansa'` (`JK007532`, `PageV01P019`–`P020`); Imruʾ al-Qays's *Muʿallaqah* is **81 verses** (`الطويل`). All verse counts must bind dynamically from the live archive API. Also **do not ship Arberry 1957** (post-1923 copyrighted) — swap to our verified archive translation or pre-1923 public-domain Blunt 1903.
2. Titles, transliterations and commentary in the prototype are working drafts; the journal essay is a draft.
3. All † derived colours (§1.3 notes) — one design review.
4. Story and Status safe-zone values — one device pass inside Instagram and WhatsApp.
5. iOS tab set after Library replaces Settings, and where Nadim's entry point sits.
6. **RESOLVED (Scholar sign-off 2026-12-24):** Exclude unattributed `مثل عربي` proverbs from the poetry feed (zero remain in the verified clean allowlist); never attach a `Poet · Qasida · Bahr` citation to an unattributed proverb.
