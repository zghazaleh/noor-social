// Pass/fail rules for checks 1-7, 9 and 10. Check 8 lives in verses.mjs.
const r2 = (x) => Math.round(x * 100) / 100;
const ARABIC_FONT_OK = (ff) => /amiri/i.test(ff || "");
const lsZero = (ls) => ls === "normal" || Math.abs(parseFloat(ls)) < 0.01;

export const CHECKS = {
  1: "hemistich-wrap",
  2: "tashkeel-clipping",
  3: "contrast",
  4: "arabic-typography",
  5: "watermark-opacity",
  6: "overflow",
  7: "safe-zones",
  8: "verse-fidelity",
  9: "alignment",
  10: "controls",
};

export function evaluate(m, ctx) {
  const card = ctx.kind === "card";
  const out = [];
  const add = (id, status, failures = [], extra = {}) => out.push({ id, name: CHECKS[id], status, failures, ...extra });

  // 1 hemistich wrap
  {
    const f = m.hemistichs.filter(h => h.lines !== 1).map(h => ({ sel: h.sel, text: h.text, lines: h.lines, lineTexts: h.lineTexts }));
    add(1, f.length ? "FAIL" : "PASS", f, { hemistichs: m.hemistichs.length, source: m.hemSource, note: m.hemistichs.length ? undefined : "no hemistich elements found" });
  }

  // 2 tashkeel clipping + verse line-height >= 1.9
  {
    const f = [];
    for (const c of m.clipping) for (const i of c.issues) f.push({ sel: c.sel, text: c.text, ...i, ink: c.ink });
    for (const h of m.hemistichs) {
      const ratio = h.lineHeight == null ? null : h.lineHeight / h.fontSize;
      if (ratio == null || ratio < 1.9 - 0.005) f.push({ sel: h.sel, text: h.text, reason: "verse line-height below 1.9", lineHeight: h.lineHeightRaw, fontSize: h.fontSize, ratio: ratio == null ? "normal" : r2(ratio) });
    }
    add(2, f.length ? "FAIL" : "PASS", f, { arabicElements: m.clipping.length });
  }

  // 3 contrast
  {
    const f = [];
    const uncertain = [];
    for (const t of m.textSamples) {
      const offscreen = t.rects.length && t.rects.every(r => r.r <= 0 || r.l >= (t.vw || 1e9) || r.b <= 0);
      if (offscreen) continue;
      if (t.ratio + 0.005 < t.required) {
        const item = { sel: t.sel, text: t.text, ratio: t.ratio, required: t.required, fg: t.fg, bg: t.bg, fontSize: t.fontSize, rects: t.rects };
        if (t.bgCertain) f.push(item); else uncertain.push({ ...item, bgNote: t.bgNote });
      } else if (!t.bgCertain && t.inViewport) uncertain.push({ sel: t.sel, text: t.text, ratioDom: t.ratio, bgNote: t.bgNote, rects: t.rects, fg: t.fg, required: t.required, needsPixel: true });
    }
    add(3, f.length ? "FAIL" : "PASS", f, { textNodes: m.textSamples.length, uncertain });
  }

  // 4 Arabic letter-spacing 0 and verse font Amiri
  {
    const f = [];
    const seen = new Set();
    for (const t of m.textSamples) {
      if (!t.arabic) continue;
      if (!lsZero(t.letterSpacing)) { const k = t.sel + t.letterSpacing; if (!seen.has(k)) { seen.add(k); f.push({ sel: t.sel, text: t.text, reason: "Arabic letter-spacing is not 0", letterSpacing: t.letterSpacing }); } }
    }
    for (const h of m.hemistichs) {
      if (!lsZero(h.letterSpacing)) f.push({ sel: h.sel, reason: "hemistich letter-spacing is not 0", letterSpacing: h.letterSpacing });
      if (!ARABIC_FONT_OK(h.fontFamily)) f.push({ sel: h.sel, text: h.text, reason: "verse font-family does not include Amiri", fontFamily: h.fontFamily });
    }
    add(4, f.length ? "FAIL" : "PASS", f);
  }

  // 5 watermark opacity <= 0.06
  {
    const f = m.watermarks.filter(w => w.display !== "none" && w.visibility !== "hidden" && w.opacity > 0.06 + 1e-6).map(w => ({ sel: w.sel, opacity: w.opacity, limit: 0.06 }));
    add(5, f.length ? "FAIL" : "PASS", f, { source: m.wmSource, watermarks: m.watermarks });
  }

  // 6 overflow
  {
    const f = [];
    if (m.scroll.scrollWidth > m.scroll.clientWidth + 1) f.push({ reason: "horizontal scroll", scrollWidth: m.scroll.scrollWidth, clientWidth: m.scroll.clientWidth });
    for (const o of m.outside) f.push({ reason: "element outside viewport", ...o });
    add(6, f.length ? "FAIL" : "PASS", f);
  }

  // 7 safe zones (cards)
  if (!card) add(7, "SKIP", [], { note: "cards only" });
  else {
    const f = [];
    const W = m.viewport.w, H = m.viewport.h;
    const is916 = H / W > 1.5;
    const safe = is916 ? { l: 0, r: W, t: (H - 1420 * (W / 1080)) / 2, b: H - (H - 1420 * (W / 1080)) / 2, label: "central 1080x1420" } : { l: 96 * (W / 1080), r: W - 96 * (W / 1080), t: 96 * (W / 1080), b: H - 96 * (W / 1080), label: "96px margins" };
    const ink = ctx.pixelContentBounds || m.content?.ink;
    if (ink) {
      const tol = 0.5;
      if (ink.l < safe.l - tol) f.push({ side: "left", ink: ink.l, limit: r2(safe.l) });
      if (ink.r > safe.r + tol) f.push({ side: "right", ink: ink.r, limit: r2(safe.r) });
      if (ink.t < safe.t - tol) f.push({ side: "top", ink: ink.t, limit: r2(safe.t) });
      if (ink.b > safe.b + tol) f.push({ side: "bottom", ink: ink.b, limit: r2(safe.b) });
    }
    add(7, f.length ? "FAIL" : "PASS", f, { format: is916 ? "9:16" : "4:5", safe: { ...safe, t: r2(safe.t), b: r2(safe.b) }, contentInk: ink, domContentInk: m.content?.ink ?? null, source: ctx.pixelContentBounds ? "pixels" : "dom" });
  }

  // 9 alignment (cards)
  if (!card) add(9, "SKIP", [], { note: "cards only" });
  else {
    const f = [];
    const stack = (m.stack || []).filter(s => s.cx != null);
    if (stack.length) {
      const verses = stack.find(s => s.isVerses);
      const axis = verses ? verses.cx : m.viewport.w / 2;
      for (const s of stack) {
        if (Math.abs(s.cx - axis) > 2) f.push({ kind: "centre-axis", sel: s.sel, cx: s.cx, axis: r2(axis), delta: r2(s.cx - axis) });
        if (!s.isVerses) for (const L of s.lines) {
          if (Math.abs(L.cx - axis) > 2 && !f.some(x => x.sel === s.sel && x.kind === "centre-axis")) f.push({ kind: "centre-axis", sel: s.sel, line: L.text, lineCx: L.cx, axis: r2(axis), delta: r2(L.cx - axis), textAlign: s.textAlign });
        }
      }
    }
    // stagger
    const tol = 6;
    const sadrs = [], ajuzs = [];
    for (const h of m.hemistichs) {
      const e2 = h.adv || h.ink;
      if (!e2) continue;
      const bl = h.blockBox.l, br = h.blockBox.r;
      if (h.part === "sadr") {
        sadrs.push(e2.r);
        if (br - e2.r > tol) f.push({ kind: "stagger", sel: h.sel, part: "sadr", reason: "sadr is not right-aligned within its block", textRight: e2.r, blockRight: br, gap: r2(br - e2.r) });
      } else if (h.part === "ajuz") {
        ajuzs.push(e2.l);
        if (e2.l - bl > tol) f.push({ kind: "stagger", sel: h.sel, part: "ajuz", reason: "ajuz is not left-aligned within its block", textLeft: e2.l, blockLeft: bl, gap: r2(e2.l - bl) });
      } else {
        f.push({ kind: "stagger", sel: h.sel, reason: "hemistich is not identifiable as sadr or ʿajuz" });
      }
    }
    if (sadrs.length > 1 && Math.max(...sadrs) - Math.min(...sadrs) > tol) f.push({ kind: "stagger", reason: "sadr right edges do not line up across bayts", edges: sadrs });
    if (ajuzs.length > 1 && Math.max(...ajuzs) - Math.min(...ajuzs) > tol) f.push({ kind: "stagger", reason: "ʿajuz left edges do not line up across bayts", edges: ajuzs });
    // story colour mix
    for (const s of m.storyMix || []) {
      if (s.colors.length > 1) f.push({ kind: "story-colour-mix", sel: s.sel, reason: "story text mixes " + s.colors.length + " colours", colors: s.colors });
    }
    add(9, f.length ? "FAIL" : "PASS", f, { stack });
  }

  // 10 controls (web/app)
  if (card) add(10, "SKIP", [], { note: "web and app only" });
  else {
    const f = [];
    for (const d of m.controls?.dups || []) f.push({ kind: "duplicate-control", ...d });
    for (const c of m.controls?.list || []) {
      if (c.inline) continue; // inline text links are exempt from target size (WCAG 2.5.8 inline exception)
      if (c.w < 44 - 0.5 || c.h < 44 - 0.5) f.push({ kind: "tap-target", sel: c.sel, name: c.name, w: c.w, h: c.h, inView: c.inView });
    }
    add(10, f.length ? "FAIL" : "PASS", f, { controls: m.controls?.list?.length ?? 0 });
  }
  return out;
}
