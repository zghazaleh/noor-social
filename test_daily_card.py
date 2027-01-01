
"""Daily card collection template: filter, fixed positions, scrim, splits, pixel parity above y=900.

Rendering needs Node and the cards/ dependencies:
    npm ci --prefix cards
Pixel checks also need Pillow (pip install pillow).
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "cards"

# Stored verse text and Arabic poet names from the app corpus (poems-base.json, poets.json).
SAMPLES = {
    "62": ("رَأَى الْبَرْقَ شَرْقِيًّا فَحَنَّ إِلَى الشَّرْقِ\nوَلَوْ لاَحَ غَرْبِيًّا لَحَنَّ إِلَى الْغَرْبِ", "محيي الدين ابن عربي"),
    "618": ("وَدَفِينٍ عَلَى بَقَايَا دَفِينٍ\nفِي طَوِيلِ الأَزْمَانِ وَالآبَادِ", "أبو العلاء المعري"),
    "794": ("وَبِي مِنْكَ مَا لَوْ كَانَ بِالشَّمْسِ لَمْ تَلُحِ\nوَبِالبَدْرِ لَمْ يَطْلُعْ وَبِالنَّجْمِ لَمْ يَسِرْ", "ولادة بنت المستكفي"),
    "11": ("أَنَا الْهَجِينُ عَنْتَرَةَ\nكُلُّ امْرِئٍ يَحْمِي حُرَّهُ", "عنترة بن شداد"),
    "124": ("وَقَدْ رَابَنِي قَوْلُهَا يَا هَنَاهُ  وَيْحَكَ أَلْحَقْتَ شَرًّا بِشَرٍّ", "امرؤ القيس"),
    "612": ("وَشَبِيهٌ صَوْتُ النَّعِيِّ إِذَا قِيسَ بِصَوْتِ البَشِيرِ فِي كُلِّ نَادِ", "أبو العلاء المعري"),
    "616": ("وَقَبِيحٌ بِنَا وَإِنْ قَدُمَ العَهْدُ هَوَانُ الآبَاءِ وَالأَجْدَادِ", "أبو العلاء المعري"),
    "58": ("لَقَدْ صَارَ قَلْبِي قَابِلًا كُلَّ صُورَةٍ\nفَمَرْعًى لِغِزْلَانٍ وَدَيْرٌ لِرُهْبَانِ\nوَبَيْتٌ لِأَوْثَانٍ وَكَعْبَةُ طَائِفٍ\nوَأَلْوَاحُ تَوْرَاةٍ وَمُصْحَفُ قُرْآنِ", "محيي الدين ابن عربي"),
}

NODE = shutil.which("node")
HAVE_DEPS = (CARDS / "node_modules" / "@resvg" / "resvg-js").is_dir() and shutil.which("npx") is not None


def tsx(script: str) -> str:
    res = subprocess.run(["npx", "--yes", "tsx", "-e", script], cwd=CARDS, capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError(res.stderr)
    return res.stdout


@unittest.skipUnless(NODE and HAVE_DEPS, "needs Node and npm ci --prefix cards")
class CollectionFilterTests(unittest.TestCase):
    def lines(self, ids, data=None):
        arg = "" if data is None else ", " + json.dumps(data, ensure_ascii=False)
        out = tsx(
            "import { collectionLineFor } from './daily-card.ts';"
            f"const ids = {json.dumps(ids)};"
            f"console.log(JSON.stringify(ids.map((id: string) => collectionLineFor(id{arg}))));"
        )
        return json.loads(out.strip().splitlines()[-1])

    def test_named_works_get_a_line(self):
        data = json.loads((CARDS / "data" / "collection-lines.json").read_text(encoding="utf-8"))
        named = set(data["namedWorks"])
        self.assertEqual(named, {"المعلقات", "سقط الزند", "النونية", "البردة", "ترجمان الأشواق", "عنوان الحكم", "لزوم ما لا يلزم"})
        ids = list(data["collections"])
        got = self.lines(ids)
        for pid, line in zip(ids, got):
            self.assertEqual(line, data["collections"][pid], pid)
            self.assertIn(line, named)
        self.assertEqual(set(got), named)

    def test_diwan_labels_get_no_line(self):
        data = {"namedWorks": ["المعلقات"], "collections": {"1": "ديوانه", "2": "ديوانها"}}
        self.assertEqual(self.lines(["1", "2"], data), [None, None])

    def test_missing_key_gets_no_line(self):
        # 31, 1624 and 855 have no collectionAr in the Scholar handoff, so they are absent from the data.
        data = json.loads((CARDS / "data" / "collection-lines.json").read_text(encoding="utf-8"))
        for pid in ("31", "1624", "855"):
            self.assertNotIn(pid, data["collections"])
        self.assertEqual(self.lines(["31", "1624", "855", "no-such-id"]), [None, None, None, None])

    def test_unknown_label_gets_no_line(self):
        data = {"namedWorks": ["المعلقات"], "collections": {"9": "الخمرية"}}
        self.assertEqual(self.lines(["9"], data), [None])

    def test_data_file_holds_only_named_works(self):
        data = json.loads((CARDS / "data" / "collection-lines.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"source", "namedWorks", "collections"})
        self.assertTrue(all(isinstance(v, str) for v in data["collections"].values()))
        self.assertFalse({"ديوانه", "ديوانها"} & set(data["collections"].values()))


@unittest.skipUnless(NODE and HAVE_DEPS, "needs Node and npm ci --prefix cards")
class LayoutTests(unittest.TestCase):
    def svg(self, pid):
        arabic, poet = SAMPLES[pid]
        return tsx(
            "import { buildDailyCardSvg, displayTextFor } from './daily-card.ts';"
            f"const id = {json.dumps(pid)};"
            f"const stored = {json.dumps(arabic, ensure_ascii=False)};"
            f"const svg = buildDailyCardSvg(displayTextFor(id, stored), {json.dumps(poet, ensure_ascii=False)}, {{ poemId: id }});"
            "process.stdout.write(svg);"
        )

    def test_with_line_positions(self):
        for pid in ("62", "618", "612", "616", "58"):
            s = self.svg(pid)
            self.assertIn('<line x1="500" y1="1062" x2="580" y2="1062"', s, pid)
            self.assertIn('<text x="540" y="1122" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-weight="700" font-size="38"', s, pid)
            self.assertIn('<text x="540" y="1184" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-size="26" fill="#E8C47E" text-anchor="middle"', s, pid)
            self.assertNotIn('y1="1096"', s, pid)

    def test_no_line_positions(self):
        for pid in ("794", "11", "124"):
            s = self.svg(pid)
            self.assertIn('<line x1="500" y1="1100" x2="580" y2="1100"', s, pid)
            self.assertIn('<text x="540" y="1160" font-family="Amiri, \'Noto Naskh Arabic\', serif" font-weight="700" font-size="38"', s, pid)
            self.assertNotIn("#E8C47E", s, pid)
            self.assertNotIn('y1="1096"', s, pid)

    def test_scrim_definition_and_order(self):
        s = self.svg("62")
        self.assertIn('<linearGradient id="bottomscrim" gradientUnits="userSpaceOnUse" x1="0" y1="900" x2="0" y2="1350">', s)
        self.assertIn('<stop offset="100%" stop-color="#000000" stop-opacity="0.45"/>', s)
        scrim = s.index('fill="url(#bottomscrim)"')
        self.assertLess(s.index('fill="url(#igdots)"'), scrim)
        self.assertLess(scrim, s.index("<text"))

    def test_display_splits(self):
        s124 = self.svg("124")
        self.assertIn(">وَقَدْ رَابَنِي قَوْلُهَا يَا هَنَاهُ</text>", s124)
        self.assertIn(">وَيْحَكَ أَلْحَقْتَ شَرًّا بِشَرٍّ</text>", s124)
        s612 = self.svg("612")
        # Scholar correction: khafif verse, break inside قيس with a tatweel on both sides.
        self.assertIn(">وَشَبِيهٌ صَوْتُ النَّعِيِّ إِذَا قِيـ</text>", s612)
        self.assertIn(">ـسَ بِصَوْتِ البَشِيرِ فِي كُلِّ نَادِ</text>", s612)
        self.assertNotIn(">وَشَبِيهٌ صَوْتُ النَّعِيِّ إِذَا قِيسَ</text>", s612)
        s616 = self.svg("616")
        self.assertIn(">وَقَبِيحٌ بِنَا وَإِنْ قَدُمَ العَهْـ</text>", s616)
        self.assertIn(">ـدُ هَوَانُ الآبَاءِ وَالأَجْدَادِ</text>", s616)

    def test_bad_split_fails_closed(self):
        out = tsx(
            "import { displayTextFor } from './daily-card.ts';"
            "try { displayTextFor('612', 'نص مختلف'); console.log('NO_ERROR'); } catch (e) { console.log('THREW'); }"
        )
        self.assertIn("THREW", out)


@unittest.skipUnless(NODE and HAVE_DEPS, "needs Node and npm ci --prefix cards")
class PixelParityTests(unittest.TestCase):
    def test_above_y900_identical_to_main_renderer(self):
        try:
            from PIL import Image, ImageChops
        except ImportError:
            self.skipTest("needs Pillow")
        with tempfile.TemporaryDirectory() as td:
            for pid, (arabic, poet) in SAMPLES.items():
                a_path = Path(td) / f"{pid}.txt"
                a_path.write_text(arabic, encoding="utf-8")
                base = Path(td) / f"{pid}-base.png"
                new = Path(td) / f"{pid}-new.png"
                # Baseline: main's renderer with the same display text. For 124, 612 and 616
                # that is the Scholar display split, which is the intended change above y=900.
                tsx(
                    "import fs from 'node:fs';"
                    "import { renderInstagramCardPng } from './renderer/instagram-card-svg.ts';"
                    "import { displayTextFor } from './daily-card.ts';"
                    f"const id = {json.dumps(pid)};"
                    f"const shown = displayTextFor(id, {json.dumps(arabic, ensure_ascii=False)});"
                    f"fs.writeFileSync({json.dumps(str(base))}, renderInstagramCardPng(shown, {json.dumps(poet, ensure_ascii=False)}, {{ poemId: id, format: 'feed' }}));"
                )
                res = subprocess.run(
                    ["npx", "--yes", "tsx", "render-daily-card.ts", "--id", pid, "--arabic-file", str(a_path), "--poet", poet, "--out", str(new)],
                    cwd=CARDS, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                ia = Image.open(base).convert("RGB")
                ib = Image.open(new).convert("RGB")
                self.assertEqual(ia.size, (1080, 1350))
                self.assertEqual(ib.size, (1080, 1350))
                diff = ImageChops.difference(ia.crop((0, 0, 1080, 900)), ib.crop((0, 0, 1080, 900)))
                self.assertIsNone(diff.getbbox(), f"{pid}: pixels above y=900 differ from the renderer on main")
                below = ImageChops.difference(ia.crop((0, 900, 1080, 1350)), ib.crop((0, 900, 1080, 1350)))
                self.assertIsNotNone(below.getbbox(), f"{pid}: template did not change the lower part")


if __name__ == "__main__":
    unittest.main()
