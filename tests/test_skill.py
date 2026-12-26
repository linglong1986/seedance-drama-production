"""Static checks for the storyboard skill. Run python -B -m unittest discover -s tests."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
REFS = ROOT / "references"


def read(name):
    return (REFS / (name + ".md")).read_text(encoding="utf-8")


MAIN = (ROOT / "SKILL.md").read_text(encoding="utf-8")


class SkillTests(unittest.TestCase):
    def test_entrypoint_and_links(self):
        self.assertIn("name: ksr-style-dna\n", MAIN)
        self.assertIn("$ksr-style-dna", (ROOT / "agents/openai.yaml").read_text(encoding="utf-8"))
        pages = sorted(REFS.glob("*.md"))
        self.assertTrue(pages)
        for page in pages:
            self.assertIn("(references/" + page.name, MAIN)
        for page in [ROOT / "SKILL.md", *pages]:
            text = page.read_text(encoding="utf-8")
            self.assertEqual(text.count("```") % 2, 0, page)
            for href in re.findall(r"\]\(([^)]+)\)", text):
                if href.startswith(("https://", "http://")):
                    continue
                path, _, anchor = href.partition("#")
                target = (page.parent / path).resolve() if path else page
                self.assertIn(ROOT, target.parents)
                self.assertTrue(target.is_file(), (page, href))
                if anchor:
                    self.assertRegex(target.read_text(encoding="utf-8"),
                                     r"(?m)^#+ " + re.escape(anchor) + r"$", (page, href))

    def test_reference_sets(self):
        for name, pattern, count in [
            ("ksr_principles", r"^\| K(\d+) \|", 35),
            ("emotion_performance_map", r"^### (\d+)\.", 24),
            ("fix_cases", r"^### (\d+)\.", 23),
        ]:
            ids = re.findall(pattern, read(name), re.M)
            self.assertEqual(list(map(int, ids)), list(range(1, count + 1)), name)
        grammar = read("staging_grammar")
        for unit, nums in [("式", "一二三四五六七八九"), ("律", "一二三四五六")]:
            self.assertEqual(re.findall(r"^\*\*(.)" + unit + "·", grammar, re.M), list(nums))
        sections = read("style_dna").split("\n## ")[1:]
        self.assertEqual(len(sections), 4)
        for section, n in zip(sections, (12, 5, 4, 6)):
            self.assertEqual(len(re.findall(r"^### \d+\.", section, re.M)), n)

    def test_prose_examples(self):
        shots = re.findall(r"^(?:> )?镜头(\d+)　([^。]+)。",
                           MAIN + "\n" + read("penfa_template"), re.M)
        self.assertGreaterEqual(len(shots), 7)
        for number, sentence in shots:
            self.assertRegex(sentence, r"^.+，相机.+(近景|中景|全景|特写)$", number)

    def test_production_defaults(self):
        defaults = MAIN.split("### 默认模式、画幅与视觉风格", 1)[1].split("### 先核素材", 1)[0]
        self.assertIn("导演模式默认红果商业短剧模式", defaults)
        self.assertIn("成片画幅默认 9:16 竖屏", defaults)
        self.assertIn("视觉风格默认「都市高颜值精品短剧，偶像剧质感」", defaults)
        self.assertIn("只改一项不重置其余两项", defaults)
        self.assertIn("无原模式时沿用红果商业短剧模式", defaults)
        self.assertNotIn("DNA 原生模式 | 未另指定时默认", MAIN)

    def test_modes_and_handoffs(self):
        for key in ("DNA 原生模式", "红果商业短剧模式", "项目自定义模式",
                    "默认 9:16", "16:9 单幅全景", "估时", "待图段不排镜"):
            self.assertIn(key, MAIN)
        for boundary in ("同镜连续", "同段切镜", "独立片段", "跨集"):
            self.assertIn("| " + boundary + " |", read("continuity"))
        for name in ("storyboard", "penfa_template", "emotion_performance_map", "staging_grammar"):
            self.assertIn("(continuity.md#四级接戏)", read(name))
        self.assertNotIn("缺省不加晃动", read("ksr_principles"))
        self.assertNotIn("必过KSRSD", read("fix_cases"))
