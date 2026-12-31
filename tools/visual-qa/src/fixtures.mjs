// Regression fixtures for noor-visual-qa.
// Known-bad fixtures must FAIL (and fail on the expected checks); known-good fixtures must PASS.
// Fixtures use the local check_verses stub (--check-verses stub) because the Scholar's module is not merged yet.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { runCards, writeReport, launch } from "./cli.mjs";
import { makeStubProvider, makeBundleProvider, DEFAULT_REPO } from "./verses.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FIX = path.resolve(HERE, "../fixtures");

export const FIXTURES = [
  { name: "known-bad/original-card1", expect: "FAIL", expectChecks: [9], template: "known-bad/original-card1/khabar-4x5.html", data: "known-bad/original-card1/card1-data.json", cards: "1",
    note: "posted card 1: expect alignment, stagger and story colour mix failures where detectable (all reported under check 9)" },
  { name: "known-bad/wrapped-hemistich", expect: "FAIL", expectChecks: [1], template: "synthetic/wrapped-hemistich/card.html", data: "synthetic/wrapped-hemistich/data.json" },
  { name: "known-bad/clipped-tashkeel", expect: "FAIL", expectChecks: [2], template: "synthetic/clipped-tashkeel/card.html", data: "synthetic/clipped-tashkeel/data.json" },
  { name: "known-bad/low-contrast-pills", expect: "FAIL", expectChecks: [3], template: "synthetic/low-contrast-pills/card.html", data: "synthetic/low-contrast-pills/data.json" },
  { name: "known-bad/watermark-10pct", expect: "FAIL", expectChecks: [5], template: "synthetic/watermark-10pct/card.html", data: "synthetic/watermark-10pct/data.json" },
  { name: "control/synthetic-good", expect: "PASS", expectChecks: [], template: "synthetic/good-control/card.html", data: "synthetic/good-control/data.json", note: "unmodified synthetic base; sanity control" },
  { name: "known-good/v2-cards", expect: "PASS", expectChecks: [], template: "known-good/v2/khabar-4x5-v2.html", template916: "known-good/v2/khabar-9x16-v2.html", data: "known-good/v2/data-v2.json" },
];

export async function runFixtures(a) {
  const outDir = path.resolve(a.out && a.out !== true ? a.out : path.join(HERE, "../fixture-results"));
  fs.mkdirSync(outDir, { recursive: true });
  const repo = a["app-repo"] || DEFAULT_REPO;
  const stub = makeStubProvider(repo);
  const scholar = makeBundleProvider({ repo });
  const browser = await launch();
  const rows = [];
  try {
    for (const f of FIXTURES) {
      const dir = path.join(outDir, f.name.replace(/\//g, "__"));
      fs.mkdirSync(dir, { recursive: true });
      const args = { template: path.join(FIX, f.template), data: path.join(FIX, f.data), cards: f.cards };
      if (f.template916) args["template-9x16"] = path.join(FIX, f.template916);
      const renders = await runCards(browser, args, dir, stub);
      const report = writeReport(dir, "card", renders, { fixture: f.name, checkVersesProvider: "fixture-stub" });
      const failed = new Set();
      for (const r of renders) for (const c of r.checks) if (c.status === "FAIL") failed.add(c.id);
      const missing = f.expectChecks.filter(id => !failed.has(id));
      const ok = report.status === f.expect && !missing.length;
      // check 9 sub-kinds for the original card
      const kinds = new Set();
      for (const r of renders) for (const c of r.checks) if (c.id === 9) for (const x of c.failures) kinds.add(x.kind);
      rows.push({ fixture: f.name, expected: f.expect, actual: report.status, expectedFailingChecks: f.expectChecks, actualFailingChecks: [...failed].sort((x, y) => x - y), check9Kinds: [...kinds], renders: renders.map(r => ({ label: r.label, status: r.status, failed: r.failedChecks })), ok, out: dir, note: f.note || "" });
    }
    // Adapter behaviour with the real provider path: must fail closed while the Scholar module is absent.
    {
      const dir = path.join(outDir, "adapter__scholar-provider");
      fs.mkdirSync(dir, { recursive: true });
      const f = FIXTURES.find(x => x.name === "known-good/v2-cards");
      const renders = await runCards(browser, { template: path.join(FIX, f.template), "template-9x16": path.join(FIX, f.template916), data: path.join(FIX, f.data), cards: "1", matrix: "4x5-parchment" }, dir, scholar);
      const c8 = renders[0].checks.find(c => c.id === 8);
      const avail = scholar.available();
      rows.push({ fixture: "adapter/scholar-provider (v2 card 1, 4x5 parchment)", expected: avail ? "check 8 decided by check_verses()" : "check 8 FAIL: check_verses() not available", actual: "check 8 " + c8.status + (c8.failures?.[0]?.reason ? ": " + c8.failures[0].reason : ""), ok: avail ? true : (c8.status === "FAIL" && c8.failures?.[0]?.reason === "check_verses() not available"), bundlePresent: avail, bundlePath: scholar.path, bundleCandidates: scholar.candidates, results: c8.results ?? null, out: dir });
    }
  } finally { await browser.close(); }
  const allOk = rows.every(r => r.ok);
  fs.writeFileSync(path.join(outDir, "fixtures-summary.json"), JSON.stringify({ status: allOk ? "PASS" : "FAIL", rows }, null, 2));
  for (const r of rows) console.log((r.ok ? "OK  " : "BAD ") + r.fixture + " | expected " + r.expected + " | actual " + r.actual + " | failing checks " + JSON.stringify(r.actualFailingChecks ?? "") + (r.check9Kinds ? " | check9 " + JSON.stringify(r.check9Kinds) : ""));
  console.log(allOk ? "FIXTURES PASS" : "FIXTURES FAIL", path.join(outDir, "fixtures-summary.json"));
  return allOk ? 0 : 1;
}
