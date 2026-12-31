# noor-visual-qa

Automated visual QA gate (v1) for Noor Al Hikmah cards, Reels, the website and the Expo web export. The full description is in `docs/VISUAL_QA_GATE_v1.md` (the "Visual QA gate (v1)" section for NOOR_DESIGN_SPEC.md).

```bash
npm ci
node src/cli.mjs --help
node src/cli.mjs fixtures
node fixtures/adapter/adapter-test.mjs
```

Outputs, written to `--out`: `report.json` (includes each PNG's SHA-256), `contact-sheet.png`, `renders/`, `renders/design-signoff.json`, `failures/` and `meaning-check/`.

Check 8 calls Product's `qa/dist/check-verses.bundle.mjs` and fails closed if it is missing. Needs review before it is wired into CI.
