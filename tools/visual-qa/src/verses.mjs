// Check 8 adapter: verse text fidelity.
// Product's self-contained bundle is the default provider:
//   node qa/dist/check-verses.bundle.mjs <file>
// It exits 1 on fail; its header records the commit and the corpus hash.
// In noor-social a pinned copy sits at the same qa/dist/ path.
// The adapter only extracts [data-verse-id] text and calls the provider.
// If the provider is missing or errors, the check FAILS CLOSED.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import crypto from "node:crypto";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const DEFAULT_REPO = process.env.NOOR_APP_REPO || "/workspace/Noor-Al-Hikmah-V1.1";
export const BUNDLE_REL = "qa/dist/check-verses.bundle.mjs";

export const norm = (s) => String(s ?? "").normalize("NFC").replace(/\s+/gu, " ").trim();
const stripMarks = (s) => norm(s).replace(/[\u064B-\u065F\u0670\u06D6-\u06ED]/g, "").replace(/\u0640/g, "");

export function loadCorpus(repo = DEFAULT_REPO) {
  const map = new Map();
  for (const f of ["poems-base.json", "poems-extended.json"]) {
    const p = path.join(repo, "content/poems", f);
    if (!fs.existsSync(p)) continue;
    const d = JSON.parse(fs.readFileSync(p, "utf8"));
    const arr = Array.isArray(d) ? d : (d.poems || d.items || []);
    for (const v of arr) if (v && v.id != null && v.arabicText) map.set(String(v.id), v.arabicText);
  }
  const idsP = path.join(repo, "content/poems/authenticated-ids.json");
  let ids = null;
  if (fs.existsSync(idsP)) { const d = JSON.parse(fs.readFileSync(idsP, "utf8")); ids = new Set((d.ids || d).map(String)); }
  return { map, ids };
}

// FIXTURE-ONLY stub. Mimics the Scholar's contract locally so the adapter can be tested.
export function makeStubProvider(repo = DEFAULT_REPO) {
  const { map, ids } = loadCorpus(repo);
  const byBare = new Map();
  for (const [id, t] of map) { const k = stripMarks(t); if (!byBare.has(k)) byBare.set(k, []); byBare.get(k).push(id); }
  return {
    name: "fixture-stub",
    meta: { provider: "fixture-stub", commit: null, corpusHash: null },
    available() { return true; },
    check(verses) {
      const results = verses.map(v => {
        const ref = map.get(String(v.id));
        const inSet = !ids || ids.has(String(v.id));
        if (ref != null && inSet && norm(ref) === norm(v.text)) return { id: v.id, ok: true, status: "match" };
        if (ref != null && stripMarks(ref) === stripMarks(v.text)) return { id: v.id, ok: false, status: "vowel_marks_mismatch", detail: inSet ? "same letters, different tashkeel" : "id not in the 333; tashkeel also differs or matches" };
        const bareHit = byBare.get(stripMarks(v.text)) || [];
        if (bareHit.length) return { id: v.id, ok: false, status: "vowel_marks_mismatch", detail: "text matches id " + bareHit.join(",") + " except vowel marks" };
        return { id: v.id, ok: false, status: "not_in_corpus", detail: ref == null ? "id not in corpus" : "text differs from corpus entry" };
      });
      return { ok: results.every(r => r.ok), results };
    },
  };
}

// Read commit + corpus hash from the bundle header (first ~40 lines).
export function readBundleHeader(file) {
  const txt = fs.readFileSync(file, "utf8").split(/\r?\n/).slice(0, 40).join("\n");
  const commit = (txt.match(/commit\W+([0-9a-z]{7,40})/i) || [])[1] || null;
  const corpusHash = (txt.match(/corpus[\s_-]*(?:sha256|hash)\W+(?:sha256:)?([0-9a-f]{8,64})/i) || txt.match(/corpus\W+(?:sha256:)?([0-9a-f]{16,64})/i) || [])[1] || null;
  const sha256 = crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
  return { commit, corpusHash, bundleSha256: sha256 };
}

function walk(obj, fn) {
  if (Array.isArray(obj)) { for (const v of obj) walk(v, fn); }
  else if (obj && typeof obj === "object") { for (const [k, v] of Object.entries(obj)) { fn(k, v); walk(v, fn); } }
}

export function classifyFailure(json) {
  const cats = [];
  walk(json, (k, v) => { if (typeof v === "string") cats.push(v.toLowerCase()); if (typeof k === "string") cats.push(k.toLowerCase() + (v === false || v == null ? "" : "=" + String(v).toLowerCase())); });
  const s = cats.join(" ");
  if (/tashkeel|diacritic|vowel|haraka|orphan_diacritic/.test(s)) return "vowel_marks_mismatch";
  if (/not[_ -]?in|missing|unknown|unrecognised|unrecognized|withdrawn|not_allowed|allowlist|333/.test(s)) return "not_in_corpus";
  return "fail";
}

function verdictOf(json) {
  if (!json || typeof json !== "object") return undefined;
  for (const k of ["pass", "passed", "ok", "success"]) if (typeof json[k] === "boolean") return json[k];
  for (const k of ["verdict", "status", "result"]) if (typeof json[k] === "string") {
    const v = json[k].trim().toLowerCase();
    if (["pass", "passed", "ok", "success"].includes(v)) return true;
    if (["fail", "failed", "error", "mismatch"].includes(v) || v.includes("mismatch")) return false;
  }
  return undefined;
}

function idsOf(json) {
  if (!json || typeof json !== "object") return null;
  const ids = json.verse_ids ?? json.verseIds ?? json.ids;
  return Array.isArray(ids) ? ids.map(String) : null;
}

export function findBundle({ bundle = null, socialRoot = null, appRepo = DEFAULT_REPO } = {}) {
  const cands = [];
  if (bundle) cands.push(path.resolve(bundle));
  if (process.env.NOOR_CHECK_VERSES_BUNDLE) cands.push(path.resolve(process.env.NOOR_CHECK_VERSES_BUNDLE));
  // tool installed at <noor-social>/tools/visual-qa/src -> <noor-social>/qa/dist
  cands.push(path.resolve(HERE, "../../..", BUNDLE_REL));
  if (socialRoot) cands.push(path.resolve(socialRoot, BUNDLE_REL));
  cands.push(path.resolve("/workspace/noor-social", BUNDLE_REL));
  cands.push(path.resolve(appRepo, BUNDLE_REL));
  for (const c of cands) if (fs.existsSync(c)) return { path: c, candidates: cands };
  return { path: null, candidates: cands };
}

// verses: [{id, text}] — each verse is sent as its own plain-text file (NFC),
// because the bundle checks text and reports the verse ids it recognised.
export function makeBundleProvider(opts = {}) {
  const found = findBundle(opts);
  const p = {
    name: "check-verses-bundle",
    path: found.path,
    candidates: found.candidates,
    meta: { provider: "check-verses-bundle", path: found.path, commit: null, corpusHash: null, bundleSha256: null },
    available() { return !!found.path && fs.existsSync(found.path); },
    checkText(text) {
      if (!p.available()) return { unavailable: true, message: "check_verses() not available" };
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "noor-vqa-"));
      const file = path.join(dir, "verse.txt");
      fs.writeFileSync(file, String(text).normalize("NFC"), "utf8");
      const res = spawnSync("node", [found.path, file], { encoding: "utf8", timeout: 120000 });
      fs.rmSync(dir, { recursive: true, force: true });
      if (res.error) return { unavailable: true, message: "check_verses() not available", detail: String(res.error.message) };
      let json = null;
      try { json = JSON.parse(res.stdout); } catch { const m = (res.stdout || "").match(/[\[{][\s\S]*[\]}]/); if (m) { try { json = JSON.parse(m[0]); } catch {} } }
      return { exitCode: res.status, json, stdout: (res.stdout || "").slice(0, 2000), stderr: (res.stderr || "").slice(0, 500) };
    },
    check(verses) {
      if (!p.available()) return { unavailable: true, message: "check_verses() not available" };
      try { Object.assign(p.meta, readBundleHeader(found.path)); } catch {}
      const results = [];
      for (const v of verses) {
        const r = p.checkText(v.text);
        if (r.unavailable) return r;
        if (r.json == null) { results.push({ id: v.id, ok: false, status: r.exitCode === 0 ? "fail" : classifyFailure(r.stdout), detail: "non-JSON output: " + r.stdout.slice(0, 200) }); continue; }
        const verdict = verdictOf(r.json);
        let ok = r.exitCode === 0 && verdict === true;
        let status = ok ? "match" : classifyFailure(r.json);
        let detail = null;
        const ids = idsOf(r.json);
        if (ok && ids && v.id != null && !ids.includes(String(v.id))) {
          ok = false; status = "id_mismatch"; detail = "data-verse-id " + v.id + " but check_verses recognised " + JSON.stringify(ids);
        }
        if (!ok && verdict === undefined && r.exitCode === 0) detail = "ambiguous provider verdict";
        results.push({ id: v.id, ok, status, recognisedIds: ids, exitCode: r.exitCode, detail, provider: r.json });
      }
      return { ok: results.every(r => r.ok), results };
    },
  };
  return p;
}

// verses: [{id, text, sel}] extracted from the render.
export function checkVerseFidelity(verses, provider, { kind, hemCount }) {
  const base = { id: 8, name: "verse-fidelity", extracted: verses, provider: provider ? { ...provider.meta, name: provider.name } : null };
  if (!verses.length) {
    // Still record which bundle would have checked fidelity, when it is present.
    if (provider?.available?.() && provider.path) {
      try { Object.assign(provider.meta, readBundleHeader(provider.path)); base.provider = { ...provider.meta, name: provider.name }; } catch {}
    }
    if (kind === "card" && hemCount > 0) return { ...base, status: "FAIL", failures: [{ reason: "card shows verse hemistichs but no element carries data-verse-id, so fidelity cannot be verified" }] };
    return { ...base, status: "SKIP", note: "no [data-verse-id] elements" };
  }
  if (!provider || (provider.available && !provider.available())) return { ...base, status: "FAIL", failures: [{ reason: "check_verses() not available" }] };
  let res;
  try { res = provider.check(verses); } catch (e) { return { ...base, status: "FAIL", failures: [{ reason: "check_verses() not available", detail: String(e.message) }] }; }
  if (provider.meta) base.provider = { ...provider.meta, name: provider.name };
  if (!res || res.unavailable) return { ...base, status: "FAIL", failures: [{ reason: "check_verses() not available", detail: res?.detail }] };
  const failures = (res.results || []).filter(r => !r.ok).map(r => ({ verseId: r.id, kind: r.status, recognisedIds: r.recognisedIds ?? null, detail: r.detail ?? null }));
  if (!res.ok && !failures.length) failures.push({ reason: "provider reported failure" });
  return { ...base, status: res.ok ? "PASS" : "FAIL", results: res.results, failures };
}
