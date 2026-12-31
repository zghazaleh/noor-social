export const measurePage = // Browser-side measurement for noor-visual-qa. Runs inside the page via page.evaluate.
// Returns raw measurements; pass/fail decisions are made in Node (checks.mjs).
(opts) => {
  const ARABIC = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/;
  const cv = document.createElement("canvas").getContext("2d");
  cv.direction = "ltr";
  const r2 = (x) => Math.round(x * 100) / 100;
  const rectOf = (r) => ({ l: r2(r.left), t: r2(r.top), r: r2(r.right), b: r2(r.bottom) });

  function srOnly(el) {
    let n = el;
    while (n && n instanceof Element) {
      if (n.classList && (n.classList.contains("sr-only") || n.classList.contains("visually-hidden"))) return true;
      const cs = getComputedStyle(n);
      if (cs.clip && cs.clip !== "auto" && /rect\(0(px)?,? 0(px)?,? 0(px)?,? 0(px)?\)/.test(cs.clip)) return true;
      if (cs.clipPath && /inset\(50%\)/.test(cs.clipPath)) return true;
      n = n.parentElement;
    }
    return false;
  }
  function visible(el) {
    if (!(el instanceof Element)) return false;
    if (srOnly(el)) return false;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") return false;
    if (el.closest("[hidden]")) return false;
    let o = 1, n = el;
    while (n && n instanceof Element) { o *= parseFloat(getComputedStyle(n).opacity); n = n.parentElement; }
    if (o < 0.02) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0;
  }
  function effOpacity(el) {
    let o = 1, n = el;
    while (n && n instanceof Element) { o *= parseFloat(getComputedStyle(n).opacity); n = n.parentElement; }
    return o;
  }
  function selectorOf(el) {
    if (!el || !(el instanceof Element)) return "";
    const parts = [];
    let n = el;
    while (n && n instanceof Element && parts.length < 4) {
      let s = n.tagName.toLowerCase();
      if (n.id) { s += "#" + n.id; parts.unshift(s); break; }
      const cls = [...n.classList].filter(c => !/^css-/.test(c)).slice(0, 3);
      if (cls.length) s += "." + cls.join(".");
      const p = n.parentElement;
      if (p) { const same = [...p.children].filter(c => c.tagName === n.tagName); if (same.length > 1) s += ":nth-of-type(" + (same.indexOf(n) + 1) + ")"; }
      parts.unshift(s);
      n = p;
    }
    return parts.join(" > ");
  }
  const fontOf = (cs) => cs.fontStyle + " " + cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;

  // Split a text node into line fragments using per-character rects.
  function fragments(node) {
    const text = node.textContent;
    const chars = [];
    // Fast path: whole node on one line -> every char is on that line.
    const whole = document.createRange(); whole.selectNodeContents(node);
    const wr = [...whole.getClientRects()].filter(x => x.width > 0 && x.height > 0);
    const oneLine = wr.length <= 1;
    for (let i = 0; i < text.length; i++) {
      if (oneLine) { chars.push(wr[0] || null); continue; }
      const rg = document.createRange(); rg.setStart(node, i); rg.setEnd(node, i + 1);
      const rs = [...rg.getClientRects()].filter(x => x.width > 0 || x.height > 0);
      chars.push(rs.length ? rs[0] : null);
    }
    const lines = [];
    for (let i = 0; i < text.length; i++) {
      const rc = chars[i];
      if (!rc) continue;
      const c = (rc.top + rc.bottom) / 2;
      let line = lines.find(L => Math.abs(L.c - c) < Math.max(4, rc.height * 0.5));
      if (!line) { line = { c, idx: [] }; lines.push(line); }
      line.idx.push(i);
    }
    const out = [];
    for (const L of lines) {
      const a = Math.min(...L.idx), b = Math.max(...L.idx) + 1;
      const rg = document.createRange(); rg.setStart(node, a); rg.setEnd(node, b);
      const rects = [...rg.getClientRects()].filter(x => x.width > 0 && x.height > 0);
      // pick rect on this line
      let rr = rects.find(x => Math.abs((x.top + x.bottom) / 2 - L.c) < Math.max(4, x.height * 0.5)) || rects[0];
      if (!rr) continue;
      const frag = text.slice(a, b);
      out.push({ node, a, b, text: frag, rect: rr, hasInk: /\S/.test(frag) });
    }
    return out;
  }

  function fragInk(f) {
    const cs = getComputedStyle(f.node.parentElement);
    cv.font = fontOf(cs);
    const m = cv.measureText(f.text);
    const rr = f.rect;
    const baseline = rr.top + m.fontBoundingBoxAscent;
    return {
      l: rr.left - m.actualBoundingBoxLeft,
      r: rr.left + m.actualBoundingBoxRight,
      t: baseline - m.actualBoundingBoxAscent,
      b: baseline + m.actualBoundingBoxDescent,
      baseline,
    };
  }

  function textNodesOf(el) {
    const out = [];
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim()) continue;
      const p = n.parentElement;
      if (!p || ["SCRIPT", "STYLE", "NOSCRIPT", "TITLE"].includes(p.tagName)) continue;
      if (!visible(p)) continue;
      out.push(n);
    }
    return out;
  }

  // Ink bounds and line count for an element's text (+ descendant svg boxes).
  function measure(el) {
    const frags = [];
    for (const n of textNodesOf(el)) for (const f of fragments(n)) if (f.hasInk) frags.push(f);
    const lines = [];
    const inkLines = [];
    let ink = null;
    for (const f of frags) {
      const k = fragInk(f);
      if (!ink) ink = { ...k }; else { ink.l = Math.min(ink.l, k.l); ink.r = Math.max(ink.r, k.r); ink.t = Math.min(ink.t, k.t); ink.b = Math.max(ink.b, k.b); }
      const c = (f.rect.top + f.rect.bottom) / 2;
      let L = lines.find(x => Math.abs(x.c - c) < Math.max(4, f.rect.height * 0.5));
      if (!L) { L = { c, h: f.rect.height, l: k.l, r: k.r, t: k.t, b: k.b, text: "" }; lines.push(L); inkLines.push(L); }
      L.l = Math.min(L.l, k.l); L.r = Math.max(L.r, k.r); L.t = Math.min(L.t, k.t); L.b = Math.max(L.b, k.b); L.text += f.text;
      L.al = Math.min(L.al ?? Infinity, f.rect.left); L.ar = Math.max(L.ar ?? -Infinity, f.rect.right);
    }
    for (const s of el.querySelectorAll("svg")) {
      if (!visible(s)) continue;
      const r = s.getBoundingClientRect();
      if (!ink) ink = { l: r.left, r: r.right, t: r.top, b: r.bottom }; else { ink.l = Math.min(ink.l, r.left); ink.r = Math.max(ink.r, r.right); ink.t = Math.min(ink.t, r.top); ink.b = Math.max(ink.b, r.bottom); }
    }
    if (!ink && !el.textContent.trim()) { const r = el.getBoundingClientRect(); ink = { l: r.left, r: r.right, t: r.top, b: r.bottom }; }
    for (const s of el.querySelectorAll("svg")) {
      if (!visible(s)) continue;
      const r = s.getBoundingClientRect();
      const c = (r.top + r.bottom) / 2;
      let L = lines.find(x => Math.abs(x.c - c) < Math.max(4, r.height * 0.6));
      if (!L) { L = { c, h: r.height, l: r.left, r: r.right, t: r.top, b: r.bottom, text: "" }; lines.push(L); }
      L.al = Math.min(L.al ?? Infinity, r.left); L.ar = Math.max(L.ar ?? -Infinity, r.right);
    }
    let adv = null;
    for (const L of lines) { if (L.al == null) continue; if (!adv) adv = { l: L.al, r: L.ar }; else { adv.l = Math.min(adv.l, L.al); adv.r = Math.max(adv.r, L.ar); } }
    lines.sort((a, b) => a.c - b.c);
    return { ink, adv, lines, fragCount: frags.length };
  }

  // ---------- text nodes (contrast, letter-spacing) ----------
  function parseColor(s) {
    if (!s) return null;
    s = s.trim();
    let m = s.match(/^rgba?\(([^)]+)\)$/);
    if (m) {
      const parts = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    }
    m = s.match(/^color\(srgb\s+([^)]+)\)$/);
    if (m) {
      const parts = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
      return { r: parts[0] * 255, g: parts[1] * 255, b: parts[2] * 255, a: parts.length > 3 ? parts[3] : 1 };
    }
    if (s === "transparent") return { r: 0, g: 0, b: 0, a: 0 };
    return null;
  }
  const over = (top, bot) => {
    const a = top.a + bot.a * (1 - top.a);
    if (a === 0) return { r: 0, g: 0, b: 0, a: 0 };
    return { r: (top.r * top.a + bot.r * bot.a * (1 - top.a)) / a, g: (top.g * top.a + bot.g * bot.a * (1 - top.a)) / a, b: (top.b * top.a + bot.b * bot.a * (1 - top.a)) / a, a };
  };
  function bgBehind(el) {
    // returns {color, certain:boolean, chain:[...]}
    const layers = [];
    let n = el, certain = true, note = [];
    while (n && n instanceof Element) {
      const cs = getComputedStyle(n);
      const op = parseFloat(cs.opacity);
      const bgi = cs.backgroundImage;
      if (bgi && bgi !== "none") {
        if (/gradient/.test(bgi) && !/url\(/.test(bgi)) { certain = false; note.push("gradient background on " + selectorOf(n)); }
        else { certain = false; note.push("image background on " + selectorOf(n)); }
      }
      const bc = parseColor(cs.backgroundColor);
      if (bc && bc.a > 0) {
        layers.push({ ...bc, a: bc.a * op, sel: selectorOf(n) });
      }
      if (op < 1 && layers.length) { /* opacity applies to bg too; handled below approximately */ }
      n = n.parentElement;
    }
    let acc = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = layers.length - 1; i >= 0; i--) acc = over(layers[i], acc);
    return { color: acc, certain, note, layers: layers.map(l => l.sel) };
  }
  function lum(c) {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  }
  function contrast(a, b) { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); }
  const hex = (c) => "#" + [c.r, c.g, c.b].map(v => Math.round(v).toString(16).padStart(2, "0")).join("") + (c.a < 1 ? "@" + r2(c.a) : "");

  const textSamples = [];
  {
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim()) continue;
      const p = n.parentElement;
      if (!p || ["SCRIPT", "STYLE", "NOSCRIPT", "TITLE"].includes(p.tagName)) continue;
      if (!visible(p)) continue;
      const cs = getComputedStyle(p);
      if (cs.webkitTextFillColor && cs.webkitTextFillColor === "rgba(0, 0, 0, 0)") continue;
      const frs = fragments(n).filter(f => f.hasInk);
      if (!frs.length) continue;
      // skip text fully outside horizontal viewport? keep, overflow check handles it
      const fg0 = parseColor(cs.color) || { r: 0, g: 0, b: 0, a: 1 };
      const op = effOpacity(p);
      const bg = bgBehind(p);
      const fg = over({ ...fg0, a: fg0.a * op }, bg.color);
      const fs = parseFloat(cs.fontSize);
      const bold = parseInt(cs.fontWeight, 10) >= 700;
      const large = fs >= 24 || (bold && fs >= 18.66);
      const ratio = contrast(fg, bg.color);
      const rects = frs.map(f => rectOf(f.rect));
      const arabic = ARABIC.test(n.textContent);
      textSamples.push({
        sel: selectorOf(p), text: n.textContent.trim().slice(0, 60), arabic,
        fg: hex(fg), bg: hex(bg.color), bgCertain: bg.certain, bgNote: bg.note,
        ratio: r2(ratio), fontSize: fs, bold, large, required: large ? 3 : 4.5,
        letterSpacing: cs.letterSpacing, fontFamily: cs.fontFamily, vw: innerWidth,
        rects, inViewport: rects.some(r => r.b > 0 && r.t < innerHeight && r.r > 0 && r.l < innerWidth),
      });
    }
  }

  // ---------- hemistichs ----------
  const HEM_FALLBACK = ".hemistich, .hem, .sadr, .ajuz, [class~='hemistich']";
  let hemEls = [...document.querySelectorAll("[data-hemistich]")];
  let hemSource = "data-hemistich";
  if (!hemEls.length) { hemEls = [...document.querySelectorAll(HEM_FALLBACK)]; hemSource = "fallback"; }
  hemEls = hemEls.filter(e => visible(e) && e.textContent.trim());
  // drop nested duplicates
  hemEls = hemEls.filter(e => !hemEls.some(o => o !== e && o.contains(e)));
  const hemistichs = hemEls.map(e => {
    const m = measure(e);
    const cs = getComputedStyle(e);
    const cls = [...e.classList];
    let part = e.getAttribute("data-hemistich") || "";
    if (!/sadr|ajuz|ʿajuz/.test(part)) part = cls.includes("sadr") ? "sadr" : (cls.includes("ajuz") ? "ajuz" : "");
    const block = e.closest("[data-verse-id], .couplet, .bayt") || e.parentElement;
    const bm = measure(block);
    const lh = cs.lineHeight === "normal" ? null : parseFloat(cs.lineHeight);
    return {
      sel: selectorOf(e), part, text: e.textContent.trim(),
      lines: m.lines.length, lineTexts: m.lines.map(L => L.text.trim()),
      ink: m.ink ? { l: r2(m.ink.l), t: r2(m.ink.t), r: r2(m.ink.r), b: r2(m.ink.b) } : null,
      adv: m.adv ? { l: r2(m.adv.l), r: r2(m.adv.r) } : null,
      box: rectOf(e.getBoundingClientRect()),
      blockSel: selectorOf(block), blockBox: rectOf(block.getBoundingClientRect()),
      blockInk: bm.ink ? { l: r2(bm.ink.l), r: r2(bm.ink.r) } : null,
      textAlign: cs.textAlign, direction: cs.direction,
      fontSize: parseFloat(cs.fontSize), lineHeight: lh, lineHeightRaw: cs.lineHeight,
      fontFamily: cs.fontFamily, letterSpacing: cs.letterSpacing,
      whiteSpace: cs.whiteSpace, verseId: (e.closest("[data-verse-id]") || {}).dataset?.verseId ?? null,
    };
  });

  // ---------- clipping ----------
  function clipAncestors(el) {
    const out = [];
    let n = el;
    while (n && n instanceof Element) {
      const cs = getComputedStyle(n);
      const ox = cs.overflowX, oy = cs.overflowY;
      const clipX = ox !== "visible", clipY = oy !== "visible";
      const cp = cs.clipPath && cs.clipPath !== "none";
      if (clipX || clipY || cp) {
        const r = n.getBoundingClientRect();
        const bl = parseFloat(cs.borderLeftWidth) || 0, br = parseFloat(cs.borderRightWidth) || 0;
        const bt = parseFloat(cs.borderTopWidth) || 0, bb = parseFloat(cs.borderBottomWidth) || 0;
        out.push({ sel: selectorOf(n), l: r.left + bl, r: r.right - br, t: r.top + bt, b: r.bottom - bb, clipX: clipX || cp, clipY: clipY || cp, overflow: ox + "/" + oy, self: n === el });
      }
      n = n.parentElement;
    }
    return out;
  }
  const arabicEls = new Set();
  {
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!ARABIC.test(n.textContent)) continue;
      const p = n.parentElement;
      if (!p || !visible(p)) continue;
      // climb to the nearest block-ish container that holds this text run
      let e = p;
      while (e.parentElement && e.parentElement !== document.body && getComputedStyle(e).display === "inline") e = e.parentElement;
      arabicEls.add(e);
    }
  }
  for (const h of hemEls) arabicEls.add(h);
  const clipping = [];
  for (const e of arabicEls) {
    const m = measure(e);
    if (!m.ink) continue;
    const clips = clipAncestors(e);
    const issues = [];
    const ebox = e.getBoundingClientRect();
    for (const c of clips) {
      const tol = 1.0;
      // Content parked outside a clipping container (off-screen carousel slides, closed drawers)
      // is not "clipped text"; only partially visible text can lose tashkeel.
      if (ebox.right <= c.l + tol || ebox.left >= c.r - tol || ebox.bottom <= c.t + tol || ebox.top >= c.b - tol) continue;
      if (c.clipY && m.ink.t < c.t - tol) issues.push({ by: c.sel, side: "top", px: r2(c.t - m.ink.t), overflow: c.overflow });
      if (c.clipY && m.ink.b > c.b + tol) issues.push({ by: c.sel, side: "bottom", px: r2(m.ink.b - c.b), overflow: c.overflow });
      if (c.clipX && m.ink.l < c.l - tol) issues.push({ by: c.sel, side: "left", px: r2(c.l - m.ink.l), overflow: c.overflow });
      if (c.clipX && m.ink.r > c.r + tol) issues.push({ by: c.sel, side: "right", px: r2(m.ink.r - c.r), overflow: c.overflow });
    }
    // text-overflow ellipsis / line clamp
    const cs = getComputedStyle(e);
    if (cs.textOverflow === "ellipsis" && e.scrollWidth > e.clientWidth + 1) issues.push({ by: selectorOf(e), side: "ellipsis", px: e.scrollWidth - e.clientWidth });
    if (cs.webkitLineClamp && cs.webkitLineClamp !== "none") issues.push({ by: selectorOf(e), side: "line-clamp", px: 0 });
    clipping.push({ sel: selectorOf(e), text: e.textContent.trim().slice(0, 60), ink: { l: r2(m.ink.l), t: r2(m.ink.t), r: r2(m.ink.r), b: r2(m.ink.b) }, clipAncestors: clips.length, issues });
  }

  // ---------- watermarks ----------
  const wmEls = new Set([...document.querySelectorAll("[data-watermark]")]);
  let wmSource = "data-watermark";
  if (!wmEls.size) { wmSource = "fallback"; for (const e of document.querySelectorAll(".khatam, .grain, .watermark, [class*='watermark']")) wmEls.add(e); }
  const watermarks = [...wmEls].map(e => {
    const cs = getComputedStyle(e);
    return { sel: selectorOf(e), opacity: r2(effOpacity(e)), ownOpacity: parseFloat(cs.opacity), display: cs.display, visibility: cs.visibility, rendered: visible(e) || (cs.display !== "none" && cs.visibility !== "hidden") , marked: e.hasAttribute("data-watermark") };
  });

  // ---------- overflow ----------
  const docEl = document.documentElement;
  const scrollW = Math.max(docEl.scrollWidth, document.body ? document.body.scrollWidth : 0);
  const vw = innerWidth, vh = innerHeight;
  const outside = [];
  {
    const all = document.body ? document.body.querySelectorAll("*") : [];
    for (const e of all) {
      if (["SCRIPT", "STYLE", "LINK", "META", "NOSCRIPT"].includes(e.tagName)) continue;
      if (!visible(e)) continue;
      const r = e.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      // ignore if an ancestor is a horizontal scroller (carousel) — still report separately
      let scroller = null, n = e.parentElement;
      while (n && n !== document.body) { const cs = getComputedStyle(n); if ((cs.overflowX === "auto" || cs.overflowX === "scroll") && n.scrollWidth > n.clientWidth + 1) { scroller = n; break; } n = n.parentElement; }
      const cs = getComputedStyle(e);
      if (cs.position === "fixed" && (r.right <= 0 || r.left >= vw)) continue; // off-canvas drawers
      const outL = r.left < -1, outR = r.right > vw + 1;
      const outV = opts.kind === "card" && (r.top < -1 || r.bottom > vh + 1);
      if (!(outL || outR || outV)) continue;
      // only report elements that paint something: text, replaced, background or border
      const hasText = [...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim());
      const paints = hasText || ["IMG", "SVG", "CANVAS", "VIDEO", "BUTTON", "INPUT"].includes(e.tagName.toUpperCase()) || (parseColor(cs.backgroundColor) || { a: 0 }).a > 0 || cs.backgroundImage !== "none" || parseFloat(cs.borderTopWidth) > 0;
      if (!paints) continue;
      // skip if fully clipped by an ancestor (not visible)
      let clippedAway = false; n = e.parentElement;
      while (n && n instanceof Element) { const c = getComputedStyle(n); if (c.overflowX !== "visible" || c.overflowY !== "visible") { const cr = n.getBoundingClientRect(); if (r.left >= cr.right || r.right <= cr.left || r.top >= cr.bottom || r.bottom <= cr.top) { clippedAway = true; break; } } n = n.parentElement; }
      if (clippedAway) continue;
      outside.push({ sel: selectorOf(e), box: rectOf(r), text: e.textContent.trim().slice(0, 40), inScroller: scroller ? selectorOf(scroller) : null, sides: [outL && "left", outR && "right", outV && "vertical"].filter(Boolean) });
    }
  }

  // ---------- card content bounds ----------
  const BG_SEL = ".khatam, .grain, [data-watermark], .watermark, [class*='watermark']";
  let content = null;
  if (opts.kind === "card") {
    let ink = null; const items = [];
    const consider = (e, k) => {
      if (!ink) ink = { l: k.l, r: k.r, t: k.t, b: k.b }; else { ink.l = Math.min(ink.l, k.l); ink.r = Math.max(ink.r, k.r); ink.t = Math.min(ink.t, k.t); ink.b = Math.max(ink.b, k.b); }
    };
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim()) continue;
      const p = n.parentElement;
      if (!p || ["SCRIPT", "STYLE"].includes(p.tagName) || !visible(p) || p.closest(BG_SEL)) continue;
      for (const f of fragments(n)) { if (!f.hasInk) continue; const k = fragInk(f); consider(p, k); items.push({ sel: selectorOf(p), l: r2(k.l), t: r2(k.t), r: r2(k.r), b: r2(k.b) }); }
    }
    for (const e of document.querySelectorAll("svg, img, hr, .rule, [class~='rule']")) {
      if (!visible(e) || e.closest(BG_SEL) || e.closest("svg") !== null && e.tagName.toLowerCase() !== "svg") continue;
      const r = e.getBoundingClientRect();
      if (r.width >= vw * 0.98 && r.height >= vh * 0.98) continue; // full-bleed decoration
      consider(e, { l: r.left, r: r.right, t: r.top, b: r.bottom }); items.push({ sel: selectorOf(e), l: r2(r.left), t: r2(r.top), r: r2(r.right), b: r2(r.bottom) });
    }
    content = { ink: ink ? { l: r2(ink.l), t: r2(ink.t), r: r2(ink.r), b: r2(ink.b) } : null, items };
  }

  // ---------- alignment (cards) ----------
  let stack = null;
  if (opts.kind === "card") {
    const STACK = "#kicker, .kicker, #story, .story, #bridge, .bridge, #rule, .rule, #rule-end, #verses, .verses, #poet, .poet, #source, .source, #footer, .footer, .wordmark, #wordmark, .topstar, #topstar, [data-stack]";
    let els = [...document.querySelectorAll(STACK)].filter(e => visible(e) && !e.closest(BG_SEL));
    els = els.filter(e => !els.some(o => o !== e && o.contains(e) && !o.matches("#verses, .verses")));
    els = els.filter(e => !(e.matches("#verses, .verses") === false && e.closest("#verses, .verses")));
    stack = els.map(e => {
      const m = measure(e);
      const isVerses = e.matches("#verses, .verses");
      let cx;
      if (isVerses) { const b = e.getBoundingClientRect(); cx = (b.left + b.right) / 2; }
      else cx = m.adv ? (m.adv.l + m.adv.r) / 2 : null;
      return {
        sel: selectorOf(e), isVerses, textAlign: getComputedStyle(e).textAlign,
        ink: m.ink ? { l: r2(m.ink.l), r: r2(m.ink.r) } : null, cx: cx == null ? null : r2(cx),
        adv: m.adv ? { l: r2(m.adv.l), r: r2(m.adv.r) } : null,
        lines: isVerses ? [] : m.lines.filter(L => L.al != null).map(L => ({ cx: r2((L.al + L.ar) / 2), l: r2(L.al), r: r2(L.ar), text: L.text.trim().slice(0, 40) })),
        box: rectOf(e.getBoundingClientRect()),
      };
    });
  }
  // story colour mix
  const storyMix = [];
  if (opts.kind === "card") {
    for (const s of document.querySelectorAll("#story, .story, [data-story]")) {
      if (!visible(s)) continue;
      const colors = new Map();
      for (const n of textNodesOf(s)) {
        const c = parseColor(getComputedStyle(n.parentElement).color);
        if (!c) continue;
        const key = [c.r, c.g, c.b].map(Math.round).join(",");
        if (!colors.has(key)) colors.set(key, { color: hex(c), samples: [] });
        colors.get(key).samples.push(n.textContent.trim().slice(0, 30));
      }
      storyMix.push({ sel: selectorOf(s), colors: [...colors.values()] });
    }
  }

  // ---------- verse ids ----------
  const verseEls = [...document.querySelectorAll("[data-verse-id]")].filter(e => visible(e));
  const verses = verseEls.filter(e => !verseEls.some(o => o !== e && o.contains(e))).map(e => {
    const hems = [...e.querySelectorAll("[data-hemistich], .hemistich, .hem")].filter(h => h.textContent.trim());
    let text;
    if (hems.length) text = hems.map(h => h.textContent.trim()).join("\n");
    else {
      // use innerText line breaks
      text = (e.innerText || e.textContent).trim();
    }
    return { id: e.getAttribute("data-verse-id"), text, sel: selectorOf(e), hemistichs: hems.length };
  });
  const hemCount = hemEls.length;

  // ---------- controls ----------
  let controls = null;
  if (opts.kind !== "card") {
    const CTRL = "a[href], button, input:not([type='hidden']), select, textarea, summary, [role='button'], [role='link'], [role='tab'], [role='switch'], [role='checkbox'], [role='radio'], [role='menuitem'], [tabindex]:not([tabindex='-1'])";
    let els = [...document.querySelectorAll(CTRL)].filter(e => visible(e) && !e.disabled);
    els = els.filter(e => !els.some(o => o !== e && o.contains(e) && o.matches("a[href], button, [role='button']")));
    const name = (e) => (e.getAttribute("aria-label") || e.getAttribute("title") || e.innerText || e.value || "").replace(/\s+/g, " ").trim();
    const list = els.map(e => {
      const r = e.getBoundingClientRect();
      // expand hit area for inline links? use the element box
      const inView = r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw;
      const inline = getComputedStyle(e).display === "inline" && e.tagName === "A" && e.closest("p, li");
      return { el: e, sel: selectorOf(e), tag: e.tagName.toLowerCase(), role: e.getAttribute("role") || "", name: name(e).slice(0, 50), href: e.getAttribute("href") || "", testid: e.getAttribute("data-testid") || "", box: rectOf(r), w: r2(r.width), h: r2(r.height), inView, inline, cx: (r.left + r.right) / 2, cy: (r.top + r.bottom) / 2 + scrollY };
    });
    // duplicates
    const dups = [];
    for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
      const a = list[i], b = list[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const sameTest = a.testid && a.testid === b.testid;
      const sameName = a.name && a.name === b.name && a.href === b.href && a.tag === b.tag;
      if (!sameTest && !sameName) continue;
      // same rendered position (stacked duplicates) or same testid
      const overlap = !(a.box.r <= b.box.l || b.box.r <= a.box.l || a.box.b <= b.box.t || b.box.b <= a.box.t);
      if (sameTest || overlap) dups.push({ a: a.sel, b: b.sel, name: a.name, testid: a.testid, reason: sameTest ? "same data-testid" : "same control rendered twice in the same place" });
    }
    controls = { list: list.map(({ el, ...x }) => x), dups };
  }

  return {
    viewport: { w: vw, h: vh },
    scroll: { scrollWidth: scrollW, clientWidth: docEl.clientWidth, scrollHeight: docEl.scrollHeight },
    fonts: [...document.fonts].map(f => f.family + ":" + f.status),
    hemSource, hemistichs, clipping, watermarks, wmSource, outside, content, stack, storyMix, verses, hemCount, textSamples, controls,
    theme: document.documentElement.getAttribute("data-theme") || document.body.className,
    ready: document.body.dataset.ready ?? null, error: document.body.dataset.error ?? null,
  };
}
;
