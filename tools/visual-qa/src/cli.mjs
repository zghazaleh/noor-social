#!/usr/bin/env node
// noor-visual-qa — automated visual QA gate for Noor Al Hikmah cards, Reels, website and Expo web export.
// Exit code 0 = PASS, 1 = FAIL, 2 = usage/runtime error.
import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import { spawnSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";
import { measurePage } from "./measure.js";
import { evaluate, CHECKS } from "./checks.mjs";
import crypto from "node:crypto";
import { checkVerseFidelity, makeBundleProvider, makeStubProvider, DEFAULT_REPO } from "./verses.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CHROME = process.env.CHROME_PATH || "/usr/bin/google-chrome";

const USAGE = [
  "noor-visual-qa — visual QA gate (v1)",
  "",
  "Usage:",
  "  noor-visual-qa card --template T.html [--template-9x16 T2.html] --data D.json [--cards 1,3] [options]",
  "  noor-visual-qa web  --url URL [--url URL ...] [--pages pages.txt] [options]",
  "  noor-visual-qa app  --export DIR [--routes /,/saved] [options]",
  "  noor-visual-qa fixtures [--out DIR]          run the regression fixtures",
  "",
  "Options:",
  "  --out DIR                 output directory (default ./visual-qa-out/<timestamp>)",
  "  --check-verses MODE       bundle (default) | stub | none",
  "                            bundle:  node qa/dist/check-verses.bundle.mjs <file>; fails closed if missing",
  "                            stub:    local fixture-only stub (never for sign-off)",
  "  --app-repo DIR            Noor-Al-Hikmah-V1.1 checkout (default " + DEFAULT_REPO + ")",
  "  --check-verses-bundle FILE  override the check-verses bundle path",
  "  --reference PNG           previous approved render; adds side-by-side images for the meaning check",
  "  --meaning FILE            text file with one line per render: how the story/caption links to these verses",
  "  --matrix LIST             cards: subset like 4x5-parchment,9x16-dark",
  "  --full-page               web/app: screenshot full page instead of viewport",
].join("\n");

function parseArgs(argv) {
  const a = { _: [], url: [] };
  for (let i = 0; i < argv.length; i++) {
    const t = argv[i];
    if (t.startsWith("--")) {
      const k = t.slice(2);
      const v = argv[i + 1] !== undefined && !argv[i + 1].startsWith("--") ? argv[++i] : true;
      if (k === "url") a.url.push(v); else a[k] = v;
    } else a._.push(t);
  }
  return a;
}

const ts = () => new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const slug = (s) => String(s).replace(/^https?:\/\//, "").replace(/[^a-zA-Z0-9._-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 80) || "page";

function pixel(job) {
  const dir = fs.mkdtempSync("/tmp/nvqa-");
  const jf = path.join(dir, "job.json");
  fs.writeFileSync(jf, JSON.stringify(job));
  const r = spawnSync("python3", [path.join(HERE, "pixels.py"), jf], { encoding: "utf8", maxBuffer: 64 << 20 });
  fs.rmSync(dir, { recursive: true, force: true });
  if (r.status !== 0) throw new Error("pixels.py failed: " + r.stderr);
  return JSON.parse(r.stdout || "null");
}

export async function launch() {
  return puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox", "--allow-file-access-from-files", "--font-render-hinting=none", "--hide-scrollbars"] });
}

async function settle(page) {
  await page.evaluate(() => document.fonts && document.fonts.ready).catch(() => {});
  await new Promise(r => setTimeout(r, 250));
}

const MIME = { ".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2", ".otf": "font/otf", ".map": "application/json" };
function serveDir(dir) {
  const root = path.resolve(dir);
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const u = decodeURIComponent(new URL(req.url, "http://x").pathname);
      let p = path.join(root, u);
      if (!p.startsWith(root)) { res.writeHead(403); return res.end(); }
      if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
      if (!fs.existsSync(p) && fs.existsSync(p + ".html")) p = p + ".html";
      if (!fs.existsSync(p)) p = path.join(root, "index.html");
      res.writeHead(200, { "content-type": MIME[path.extname(p)] || "application/octet-stream" });
      fs.createReadStream(p).pipe(res);
    });
    srv.listen(0, "127.0.0.1", () => resolve({ srv, port: srv.address().port }));
  });
}

function cardEntries(data, only) {
  let entries;
  if (Array.isArray(data)) entries = data.map((d, i) => [String(d.rank ?? i + 1), d]);
  else if (data && typeof data === "object" && !data.verses && Object.values(data).every(v => v && typeof v === "object" && (v.verses || v.story))) entries = Object.entries(data);
  else entries = [[String(data.rank ?? "card"), data]];
  if (only && only !== true) { const set = new Set(String(only).split(",")); entries = entries.filter(([k]) => set.has(k)); }
  return entries;
}

export async function runCards(browser, a, outDir, provider) {
  const template = path.resolve(a.template);
  const t916 = a["template-9x16"] && a["template-9x16"] !== true ? path.resolve(a["template-9x16"]) : template;
  const data = JSON.parse(fs.readFileSync(path.resolve(a.data), "utf8"));
  const entries = cardEntries(data, a.cards);
  let matrix = [["4x5", "parchment"], ["4x5", "dark"], ["9x16", "parchment"], ["9x16", "dark"]];
  if (a.matrix && a.matrix !== true) { const want = new Set(String(a.matrix).split(",")); matrix = matrix.filter(([f, t]) => want.has(f + "-" + t)); }
  const renders = [];
  for (const [key, d] of entries) for (const [fmt, theme] of matrix) {
    const tpl = fmt === "9x16" ? t916 : template;
    const W = 1080, H = fmt === "9x16" ? 1920 : 1350;
    const q = "?theme=" + theme + "&d=" + encodeURIComponent(JSON.stringify(d));
    const label = "card" + key + "-" + fmt + "-" + theme;
    renders.push(await renderOne(browser, { kind: "card", url: pathToFileURL(tpl).href + q + "&layer=all", contentUrl: pathToFileURL(tpl).href + q + "&layer=content", W, H, label, outDir, provider, cardKey: key, format: fmt, theme }));
  }
  return renders;
}

async function renderOne(browser, job) {
  const { kind, url, W, H, label, outDir } = job;
  const dir = path.join(outDir, "renders");
  fs.mkdirSync(dir, { recursive: true });
  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(String(e.message || e)));
  await page.setViewport({ width: W, height: H, deviceScaleFactor: 1, isMobile: kind !== "card" && W < 768, hasTouch: kind !== "card" && W < 768 });
  if (job.themeSetup) {
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }, { name: "prefers-color-scheme", value: job.themeSetup.dark ? "dark" : "light" }]);
    await page.evaluateOnNewDocument(job.themeSetup.fn, job.themeSetup.arg);
  } else {
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
  }
  let navError = null;
  try {
    await page.goto(url, { waitUntil: "networkidle0", timeout: 60000 });
  } catch (e) { navError = String(e.message); }
  if (kind === "card") {
    await page.waitForFunction(() => document.body.dataset.ready === "1" || document.body.dataset.error, { timeout: 20000 }).catch(() => {});
  } else {
    await new Promise(r => setTimeout(r, 1500));
  }
  await settle(page);
  const png = path.join(dir, label + ".png");
  await page.screenshot({ path: png, fullPage: !!job.fullPage });
  let m = null;
  try { m = await page.evaluate(measurePage, { kind }); } catch (e) { navError = navError || String(e.message); }
  const result = { label, kind, url: url.replace(/\?.*$/, ""), width: W, height: H, theme: job.theme ?? null, format: job.format ?? null, png, pageErrors: errors };
  if (!m) {
    result.checks = Object.entries(CHECKS).map(([id, name]) => ({ id: +id, name, status: "FAIL", failures: [{ reason: "render failed", detail: navError }] }));
    result.status = "FAIL";
    result.failedChecks = ["render"];
    await ctx.close();
    return result;
  }
  let pixelBounds = null;
  if (kind === "card") {
    try {
      const cp = path.join(dir, label + ".content.png");
      await page.goto(job.contentUrl, { waitUntil: "networkidle0", timeout: 60000 });
      await page.waitForFunction(() => document.body.dataset.ready === "1" || document.body.dataset.error, { timeout: 20000 }).catch(() => {});
      await settle(page);
      await page.screenshot({ path: cp, omitBackground: true });
      const cb = pixel({ op: "content_bounds", content: cp });
      if (cb && cb.r > cb.l) pixelBounds = cb;
      result.contentPng = cp;
    } catch (e) { result.contentLayerError = String(e.message); }
  }
  const checks = evaluate(m, { kind, pixelContentBounds: pixelBounds });

  const c3 = checks.find(c => c.id === 3);
  if (c3 && c3.uncertain && c3.uncertain.length) {
    const items = c3.uncertain;
    if (items.length) {
      const sampled = pixel({ op: "contrast", png, items });
      items.forEach((u, i) => {
        const s = sampled[i];
        if (s) {
          if (s.ratio + 0.005 < u.required) c3.failures.push({ sel: u.sel, text: u.text, ratio: s.ratio, required: u.required, source: "pixels", fg: s.fg, bg: s.bg, bgNote: u.bgNote, rects: u.rects });
        } else if (!u.needsPixel) {
          c3.failures.push({ ...u, source: "dom-uncertain-bg", note: "background is a gradient/image and pixels could not be sampled" });
        }
      });
    }
    c3.status = c3.failures.length ? "FAIL" : "PASS";
  }
  if (c3) { c3.uncertainCount = c3.uncertain?.length ?? 0; delete c3.uncertain; }
  // Pixel confirmation: a DOM failure can be wrong when the visible background is painted by a
  // sibling layer (e.g. an absolutely positioned gradient behind the text). Re-sample those.
  if (c3 && c3.failures.length) {
    const items = c3.failures.filter(f => f.rects && f.rects.length && f.source !== "pixels");
    if (items.length) {
      try {
        const sampled = pixel({ op: "contrast", png, items });
        const cleared = [];
        items.forEach((f, i) => {
          const s = sampled[i];
          if (s && s.ratio + 0.005 >= f.required) { f.clearedByPixels = s; cleared.push(f); }
          else if (s) { f.pixelRatio = s.ratio; }
        });
        if (cleared.length) {
          c3.clearedByPixels = cleared.map(f => ({ sel: f.sel, text: f.text, domRatio: f.ratio, pixelRatio: f.clearedByPixels.ratio }));
          c3.failures = c3.failures.filter(f => !cleared.includes(f));
        }
        c3.status = c3.failures.length ? "FAIL" : "PASS";
      } catch (e) { c3.pixelConfirmError = String(e.message); }
    }
  }

  const c8 = checkVerseFidelity(m.verses, job.provider, { kind, hemCount: m.hemCount });
  checks.push(c8);
  checks.sort((x, y) => x.id - y.id);
  if (m.error) checks.unshift({ id: 0, name: "render", status: "FAIL", failures: [{ reason: "template reported an error", detail: m.error }] });
  result.checks = checks;
  result.themeApplied = m.theme;
  result.status = checks.some(c => c.status === "FAIL") ? "FAIL" : "PASS";
  result.failedChecks = checks.filter(c => c.status === "FAIL").map(c => c.id + ":" + c.name);

  if (result.status === "FAIL") {
    const fdir = path.join(outDir, "failures");
    fs.mkdirSync(fdir, { recursive: true });
    result.failureShots = [];
    for (const c of checks.filter(c => c.status === "FAIL")) {
      const boxes = [];
      for (const f of c.failures || []) {
        if (f.rects) for (const r of f.rects) boxes.push([r.l, r.t, r.r, r.b]);
        else if (f.ink && f.ink.l != null) boxes.push([f.ink.l, f.ink.t, f.ink.r, f.ink.b]);
        else if (f.box) boxes.push([f.box.l, f.box.t, f.box.r, f.box.b]);
      }
      const dst = path.join(fdir, label + "--check" + c.id + "-" + c.name + ".png");
      try { pixel({ op: "annotate", src: png, dst, boxes: boxes.slice(0, 60), label: "FAIL check " + c.id + " " + c.name + " - " + label }); }
      catch (e) { fs.copyFileSync(png, dst); }
      result.failureShots.push(dst);
    }
  }
  await ctx.close();
  return result;
}

const WEB_THEMES = [
  { id: "light", stored: "default", dark: false },
  { id: "dark", stored: "default-dark", dark: true },
  { id: "andalusian-parchment", stored: "andalusian-parchment", dark: false },
  { id: "damascus-night", stored: "damascus-night", dark: true },
  { id: "cordoba-emerald", stored: "cordoba-emerald", dark: true },
  { id: "dawn-rosewater", stored: "dawn-rosewater", dark: false },
];

export async function runWeb(browser, a, outDir, provider) {
  const urls = [...a.url];
  if (a.pages && a.pages !== true) for (const l of fs.readFileSync(a.pages, "utf8").split(/\r?\n/)) if (l.trim() && !l.startsWith("#")) urls.push(l.trim());
  if (!urls.length) throw new Error("web: give --url or --pages");
  const widths = [320, 360, 375, 390, 430, 1440];
  const renders = [];
  for (const u of urls) for (const w of widths) for (const t of WEB_THEMES) {
    const url = /^https?:|^file:/.test(u) ? u : "https://nooralhikmah.com" + (u.startsWith("/") ? u : "/" + u);
    const label = "web-" + slug(u) + "-" + w + "-" + t.id;
    renders.push(await renderOne(browser, {
      kind: "web", url, W: w, H: w >= 1440 ? 900 : 844, label, outDir, provider, theme: t.id, fullPage: !!a["full-page"],
      themeSetup: { dark: t.dark, arg: t.stored, fn: (v) => { try { localStorage.setItem("noor-theme", v); } catch {} } },
    }));
  }
  return renders;
}

export async function runApp(browser, a, outDir, provider) {
  const dir = path.resolve(a.export);
  const { srv, port } = await serveDir(dir);
  const routes = String(a.routes && a.routes !== true ? a.routes : "/").split(",").map(s => s.trim()).filter(Boolean);
  const widths = [375, 393, 430];
  const renders = [];
  try {
    for (const r of routes) for (const w of widths) for (const mode of ["light", "dark"]) {
      const url = "http://127.0.0.1:" + port + (r.startsWith("/") ? r : "/" + r);
      const label = "app-" + slug(r) + "-" + w + "-" + mode;
      renders.push(await renderOne(browser, {
        kind: "app", url, W: w, H: 852, label, outDir, provider, theme: mode, fullPage: !!a["full-page"],
        themeSetup: { dark: mode === "dark", arg: mode, fn: (v) => { try { const k = "noor_hikmah_settings"; const cur = JSON.parse(localStorage.getItem(k) || "{}"); cur.darkMode = v; localStorage.setItem(k, JSON.stringify(cur)); } catch {} } },
      }));
    }
  } finally { srv.close(); }
  return renders;
}

function providerFrom(a) {
  const mode = a["check-verses"] || "bundle";
  if (mode === "stub") return makeStubProvider(a["app-repo"] || DEFAULT_REPO);
  if (mode === "none") return null;
  return makeBundleProvider({ bundle: a["check-verses-bundle"] && a["check-verses-bundle"] !== true ? a["check-verses-bundle"] : null, appRepo: a["app-repo"] || DEFAULT_REPO });
}

const sha256File = (f) => crypto.createHash("sha256").update(fs.readFileSync(f)).digest("hex");
const TOOL_VERSION = JSON.parse(fs.readFileSync(path.join(HERE, "../package.json"), "utf8")).version;

// SHA-256 of every rendered PNG, plus design-signoff.json beside the renders.
export function writeSignoffs(outDir, renders) {
  const dir = path.join(outDir, "renders");
  fs.mkdirSync(dir, { recursive: true });
  const entries = [];
  for (const r of renders) {
    r.sha256 = fs.existsSync(r.png) ? sha256File(r.png) : null;
    const checks = r.checks.map(c => ({ id: c.id, name: c.name, status: c.status, failures: (c.failures || []).length }));
    const verdict = r.status === "PASS" && checks.length > 0 && checks.every(c => c.status !== "FAIL") ? "PASS" : "FAIL";
    const c8 = r.checks.find(c => c.id === 8);
    const prov = c8?.provider || {};
    entries.push({
      file: path.relative(dir, r.png),
      sha256: r.sha256,
      verdict,
      checks,
      tool_version: TOOL_VERSION,
      timestamp: new Date().toISOString(),
      // tie to the verse checker that decided check 8
      check_verses: { provider: prov.name ?? prov.provider ?? null, commit: prov.commit ?? null, corpus_hash: prov.corpusHash ?? null, bundle_sha256: prov.bundleSha256 ?? null },
      // shape expected by noor-social PR #23 manifest key design_render_passed.
      // passed is the automated verdict only; approver/date must be filled by Noor Design.
      design_render_passed: { passed: verdict === "PASS", approver: "", date: "", image_sha256: r.sha256 },
    });
  }
  const out = { tool: "noor-visual-qa", tool_version: TOOL_VERSION, signoffs: entries };
  fs.writeFileSync(path.join(dir, "design-signoff.json"), JSON.stringify(out, null, 2));
  return path.join(dir, "design-signoff.json");
}

export function writeReport(outDir, mode, renders, extra = {}) {
  const signoffPath = writeSignoffs(outDir, renders);
  const status = renders.length && renders.every(r => r.status === "PASS") ? "PASS" : "FAIL";
  const report = { tool: "noor-visual-qa", version: 1, mode, generatedAt: new Date().toISOString(), status, renders, designSignoff: signoffPath, ...extra };
  fs.writeFileSync(path.join(outDir, "report.json"), JSON.stringify(report, null, 2));
  const items = renders.map(r => ({ png: r.png, label: r.label, status: r.status, failed: (r.failedChecks || []).map(s => String(s).split(":")[0]).join(",") }));
  const cols = mode === "card" ? 4 : 6;
  try { pixel({ op: "contact", items, dst: path.join(outDir, "contact-sheet.png"), title: "noor-visual-qa " + mode + ": " + status, cols }); } catch (e) { report.contactSheetError = String(e.message); }
  return report;
}

export function meaningCheck(outDir, renders, a) {
  const dir = path.join(outDir, "meaning-check");
  fs.mkdirSync(dir, { recursive: true });
  const lines = a.meaning && a.meaning !== true ? fs.readFileSync(a.meaning, "utf8").split(/\r?\n/).filter(Boolean) : [];
  const rows = renders.map((r, i) => {
    let side = null;
    if (a.reference && a.reference !== true) {
      side = path.join(dir, r.label + "--side-by-side.png");
      try { pixel({ op: "side", a: path.resolve(a.reference), b: r.png, dst: side, la: "reference", lb: r.label }); } catch { side = null; }
    }
    return { render: r.label, png: r.png, sideBySide: side, linkLine: lines[i] || "", reviewedBy: "", verdict: "" };
  });
  fs.writeFileSync(path.join(dir, "meaning-check.json"), JSON.stringify({ note: "Human step for Chief of Staff's final review: for each render, view the side-by-side and write one line on how the story or caption links to these exact verses.", rows }, null, 2));
  return dir;
}

async function main() {
  const a = parseArgs(process.argv.slice(2));
  const mode = a._[0];
  if (!mode || a.help) { console.log(USAGE); process.exit(mode ? 0 : 2); }
  if (mode === "fixtures") {
    const { runFixtures } = await import("./fixtures.mjs");
    const code = await runFixtures(a);
    process.exit(code);
  }
  const outDir = path.resolve(a.out && a.out !== true ? a.out : path.join("visual-qa-out", ts()));
  fs.mkdirSync(outDir, { recursive: true });
  const provider = providerFrom(a);
  const browser = await launch();
  let renders;
  try {
    if (mode === "card") {
      if (!a.template || !a.data) throw new Error("card: --template and --data are required");
      renders = await runCards(browser, a, outDir, provider);
    } else if (mode === "web") renders = await runWeb(browser, a, outDir, provider);
    else if (mode === "app") { if (!a.export) throw new Error("app: --export DIR is required"); renders = await runApp(browser, a, outDir, provider); }
    else throw new Error("unknown mode " + mode);
  } finally { await browser.close(); }
  const report = writeReport(outDir, mode, renders, { checkVersesProvider: provider ? provider.name : "none" });
  meaningCheck(outDir, renders, a);
  for (const r of renders) console.log(r.status, r.label, (r.failedChecks || []).join(" "));
  console.log(report.status, "report:", path.join(outDir, "report.json"));
  process.exit(report.status === "PASS" ? 0 : 1);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(e => { console.error("ERROR", e.stack || e); process.exit(2); });
}
