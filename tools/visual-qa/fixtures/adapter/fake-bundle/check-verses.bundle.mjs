#!/usr/bin/env node
// TEST DOUBLE ONLY. Not the Product bundle. Mimics the documented CLI contract:
// node check-verses.bundle.mjs <file>; JSON on stdout; exit 1 on fail.
// Header records a commit and corpus hash, as the real bundle does.
// commit: 0000000test
// corpus_sha256: feedfacefeedfacefeedfacefeedfacefeedfacefeedfacefeedfacefeedface
import fs from "node:fs";
const text = fs.readFileSync(process.argv[2], "utf8").normalize("NFC");
const corpus = JSON.parse(fs.readFileSync(new URL("./fake-corpus.json", import.meta.url), "utf8"));
const norm = s => s.replace(/\s+/gu, " ").trim();
const bare = s => norm(s).replace(/[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]/g, "");
const lines = text.split(/\n| \/ | \.\.\. /).map(norm).filter(Boolean);
const cats = {};
const ids = [];
let fail = false;
for (const ln of lines) {
  if (!/[\u0600-\u06FF]/.test(ln)) continue;
  const words = ln.split(" ").length;
  if (words < 3) continue; // prose/labels ignored by this double
  const hit = corpus.find(v => v.halves.some(h => norm(h) === ln) || norm(v.text) === ln);
  if (hit) { if (!hit.allowed) { fail = true; ids.push(hit.id); (cats[hit.id] ||= []).push("not_in_allowlist"); } else { ids.push(hit.id); (cats[hit.id] ||= []).push("exact"); } continue; }
  const t = corpus.find(v => v.halves.some(h => bare(h) === bare(ln)));
  if (t) { fail = true; ids.push(t.id); (cats[t.id] ||= []).push(bare(ln).length === norm(ln).length ? "tashkeel_missing" : "tashkeel_mismatch"); continue; }
  if (/[\u064B-\u0652]/.test(ln)) { fail = true; cats["?"] = ["unrecognised"]; }
}
const out = { verdict: fail ? "FAIL" : "PASS", verse_ids: [...new Set(ids)], categories: cats };
console.log(JSON.stringify(out));
process.exit(fail ? 1 : 0);
