"""Check the standalone Skill against its upstream numbering and DIRECT example."""
import json
import posixpath
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import model_prompt
import package_skill
from direct_dialogue import HEADINGS


def reference(name):
    return (ROOT / "references" / name).read_text(encoding="utf-8")


class SkillFusionTests(unittest.TestCase):
    def test_archive_is_self_contained_and_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lite.zip"
            copy = Path(directory) / "copy.zip"
            package_skill.export_skill(path)
            package_skill.export_skill(copy)
            self.assertEqual(path.read_bytes(), copy.read_bytes())
            with self.assertRaises(FileExistsError):
                package_skill.export_skill(path)
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertEqual(len(names), 6)
                prefix = "seedance-drama-production/"
                entry = archive.read(prefix + "SKILL.md").decode()
                self.assertTrue(entry.startswith("---\nname: seedance-drama-production\ndescription: "))
                refs = re.findall(r"\]\((references/[^)]+\.md)\)", entry)
                self.assertEqual(set(names), {prefix + f for f in ["SKILL.md", *refs]})
                for name in names:
                    body = archive.read(name)
                    self.assertEqual(body, (ROOT / name.removeprefix(prefix)).read_bytes())
                    self.assertNotIn(b"## Idea bank:", body)
                    for link in re.findall(r"\]\(([^)]+)\)", body.decode()):
                        target = posixpath.join(posixpath.dirname(name), link)
                        self.assertIn(posixpath.normpath(target), names)
                for path in re.findall(r"`([^`\n]+\.md)`", entry):
                    self.assertTrue((ROOT / path).is_file(), path)

    def test_ideas_are_separate_and_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idea-bank.md"
            package_skill.export_ideas(path)
            body = path.read_text(encoding="utf-8")
            self.assertTrue(body.startswith("## Idea bank:"))
            self.assertTrue(reference("编剧+分镜- Short Drama Screenwriter.md").endswith(body))
            self.assertEqual([int(n) for n in re.findall(r"^(\d+)\. ", body, re.M)], list(range(1, 101)))
            with self.assertRaises(FileExistsError):
                package_skill.export_ideas(path)

    def test_ksr_numbers_and_shot_timing(self):
        ledger = json.loads(reference("KSR_DIRECTOR_PLUS_V5_SOURCE.json"))
        ids = [r["id"] for r in ledger["records"] if r["id"].startswith("K")]
        self.assertEqual(re.findall(r"^\| (K\d+) \|", reference("ksr_principles.md"), re.M), ids)
        story = reference("short_drama.md")
        rows = dict(re.findall(r"^\| ([^|\n]+) \| ([^|\n]+) \|", story, re.M))
        for role, window in {"开篇视觉冲击": "0.8–2 秒", "动作快剪": "0.6–1.5 秒",
                             "常规叙事": "2–4 秒", "对话交锋": "2–5 秒", "关键反应": "1.5–4 秒",
                             "情绪重场": "4–8 秒", "复杂连续表演": "按实际表演需要"}.items():
            self.assertEqual(rows[role], window)

    def test_writer_example_against_locked_clip(self):
        writer = reference("prompt_writer.md")
        self.assertEqual(re.findall(r"^\| \d+ \| 【([^】]+)】", writer, re.M), HEADINGS)
        example, = re.findall(r"```text\n(.*?)\n```", writer, re.S)
        folder = ROOT / "examples/E03"
        manifest = json.loads((folder / "E03-01.json").read_text(encoding="utf-8"))
        original = (folder / manifest["final"]).read_text(encoding="utf-8")
        report = model_prompt.inspect_pair(manifest, original, example)
        self.assertEqual(report["errors"], [])
        self.assertNotIn("钥匙", example)
        self.assertIn(manifest["dialogue"][0]["voice_ref"], example)
        self.assertEqual(example.count(manifest["dialogue"][0]["text"]), 1)
        self.assertIn("右手仍在台下", example)
        self.assertFalse(report["production_release"])
