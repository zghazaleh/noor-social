// Adapter tests for check 8. Uses Scholar's cases file.
// Prefers Product's self-contained bundle when it is on disk; otherwise a TEST DOUBLE
// (fixtures/adapter/fake-bundle). The double is not the provider and can disagree.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { makeBundleProvider, makeStubProvider, checkVerseFidelity, loadCorpus, DEFAULT_REPO } from "../../src/verses.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CASES = process.env.CHECK_VERSES_CASES || "/workspace/noor-literary-audit/qa-gate/fixtures/check_verses_cases.json";
const rows = [];
const rec = (name, ok, detail) => { rows.push({ name, ok, detail }); console.log((ok ? "OK  " : "BAD ") + name + (detail ? " | " + detail : "")); };

// 1. missing bundle fails closed
{
  const p = makeBundleProvider({ bundle: "/nonexistent/check-verses.bundle.mjs", socialRoot: "/nonexistent" });
  const r = checkVerseFidelity([{ id: "212", text: "x" }], p.available() ? null : p, { kind: "card", hemCount: 2 });
  rec("missing bundle -> fail closed", r.status === "FAIL" && r.failures[0].reason === "check_verses() not available", r.failures?.[0]?.reason);
}

// 2. build fake corpus for the double from the app corpus
const { map, ids } = loadCorpus(DEFAULT_REPO);
const corpus = [...map].map(([id, t]) => ({ id, text: t, halves: t.split("\n"), allowed: !ids || ids.has(id) }));
const dir = path.join(HERE, "fake-bundle");
fs.writeFileSync(path.join(dir, "fake-corpus.json"), JSON.stringify(corpus));
const realCandidates = [
  process.env.NOOR_CHECK_VERSES_BUNDLE,
  "/workspace/noor-visual-qa/product-bundle/check-verses.bundle.mjs",
  path.resolve(HERE, "../../../../qa/dist/check-verses.bundle.mjs"),
  "/workspace/noor-social/qa/dist/check-verses.bundle.mjs",
  "/workspace/Noor-Al-Hikmah-V1.1/qa/dist/check-verses.bundle.mjs",
].filter(Boolean);
const realBundle = realCandidates.find(f => fs.existsSync(f)) || null;
const bundlePath = realBundle || path.join(dir, "check-verses.bundle.mjs");
const usingReal = !!realBundle;
const bundle = makeBundleProvider({ bundle: bundlePath });
console.log(usingReal ? "provider: Product bundle " + bundlePath : "provider: TEST DOUBLE " + bundlePath);

// 3. header parsing
bundle.check([{ id: "212", text: "x" }]);
if (usingReal) rec("bundle header commit + corpus hash recorded", /^[0-9a-f]{7,40}$/.test(bundle.meta.commit || "") && /^[0-9a-f]{16,64}$/.test(bundle.meta.corpusHash || ""), JSON.stringify(bundle.meta));
else rec("bundle header commit + corpus hash recorded", bundle.meta.commit === "0000000test" && bundle.meta.corpusHash === "feedfacefeedfacefeedfacefeedfacefeedfacefeedfacefeedfacefeedface", JSON.stringify(bundle.meta));

// 4. Scholar cases (text inputs only; the adapter sends rendered verse text)
if (fs.existsSync(CASES)) {
  const cases = JSON.parse(fs.readFileSync(CASES, "utf8")).cases.filter(c => typeof c.input === "string");
  for (const c of cases) {
    const r = bundle.checkText(c.input);
    const v = r.json?.verdict;
    const ok = v === c.expect.verdict && (c.expect.verdict === "PASS" ? r.exitCode === 0 : r.exitCode === 1);
    rec("case " + c.name, ok, "expected " + c.expect.verdict + ", got " + v + " exit " + r.exitCode);
  }
} else rec("Scholar cases file present", false, CASES);

// 5. adapter-level: rendered verses with ids
{
  const t212 = map.get("212");
  const ok = checkVerseFidelity([{ id: "212", text: t212 }], bundle, { kind: "card", hemCount: 2 });
  rec("adapter: correct verse 212 passes", ok.status === "PASS", ok.status);
  const wrongId = checkVerseFidelity([{ id: "214", text: t212 }], bundle, { kind: "card", hemCount: 2 });
  rec("adapter: verse 212 text tagged data-verse-id=214 fails as id_mismatch", wrongId.status === "FAIL" && wrongId.failures[0].kind === "id_mismatch", JSON.stringify(wrongId.failures));
  const oneHaraka = t212.replace("بِأَيِّ", "بَأَيِّ");
  const tk = checkVerseFidelity([{ id: "212", text: oneHaraka }], bundle, { kind: "card", hemCount: 2 });
  rec("adapter: one wrong haraka fails as vowel_marks_mismatch", tk.status === "FAIL" && tk.failures[0].kind === "vowel_marks_mismatch", JSON.stringify(tk.failures));
  const stubTk = checkVerseFidelity([{ id: "212", text: oneHaraka }], makeStubProvider(), { kind: "card", hemCount: 2 });
  rec("stub: one wrong haraka fails as vowel_marks_mismatch", stubTk.status === "FAIL" && stubTk.failures[0].kind === "vowel_marks_mismatch", JSON.stringify(stubTk.failures));
  const stubMiss = checkVerseFidelity([{ id: "99999", text: "بيت غير موجود هنا تماما" }], makeStubProvider(), { kind: "card", hemCount: 2 });
  rec("stub: unknown verse fails as not_in_corpus", stubMiss.status === "FAIL" && stubMiss.failures[0].kind === "not_in_corpus", JSON.stringify(stubMiss.failures));
  const noIds = checkVerseFidelity([], bundle, { kind: "card", hemCount: 4 });
  rec("card with hemistichs but no data-verse-id fails", noIds.status === "FAIL", noIds.failures?.[0]?.reason);
}
const allOk = rows.every(r => r.ok);
fs.writeFileSync(path.join(HERE, "adapter-test-results.json"), JSON.stringify({ status: allOk ? "PASS" : "FAIL", rows }, null, 2));
console.log(allOk ? "ADAPTER TESTS PASS" : "ADAPTER TESTS FAIL");
process.exit(allOk ? 0 : 1);
