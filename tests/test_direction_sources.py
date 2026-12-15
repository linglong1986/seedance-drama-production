"""Reproduce the source audit independently of the DIRECT prompt payload."""
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"


class DirectionSourceTests(unittest.TestCase):
    def test_v12_english_template_matches_full_original_and_bilingual_notes(self):
        templates = ROOT / "seedance-prompt-compiler/references"
        original = (templates / "template-v1.2-en.txt").read_bytes()
        expected = "57d7eb4e35d5fc76b4aea3cf9b123338c6adb66d8b766e2fd9cc4a845b97c293"
        self.assertEqual(hashlib.sha256(original).hexdigest(), expected)
        notes = (templates / "template-v1.2-en-notes.md").read_text(encoding="utf-8")
        self.assertIn(expected, notes)
        self.assertIn("(template-v1.2-en.txt)", notes)
        self.assertIn("(template-v1.2.txt)", notes)
        en = original.decode().splitlines()
        zh = (templates / "template-v1.2.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual((len(en), len(zh)), (418, 634))
        for english, chinese, phrase in [(258, 419, "LOCATION MAP"), (268, 428, "FIRST FRAME"),
                                        (344, 511, "MOVEMENT RULE"), (416, 617, "POSITIVE LOCKS")]:
            self.assertIn(phrase, en[english - 1])
            self.assertIn(phrase, zh[chinese - 1])

    def test_source_map_reconstructs_five_copies(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "audit" / "rules.csv"
            subprocess.run([sys.executable, str(ROOT / "tools/source_rule_map.py"), str(output)],
                           cwd=temp, check=True)
            csv_data = output.read_bytes()
        # Pin the entire original export, including sections, row IDs, BOM and line endings.
        self.assertEqual(hashlib.sha256(csv_data).hexdigest(),
                         "53224c20c9c94328c52a4e7abb79852072e6e94958aa9930963cff4288c25c30")
        rows = list(csv.DictReader(io.StringIO(csv_data.decode("utf-8-sig"), newline="")))
        self.assertEqual(len(rows), 1251)
        targets = {row["目标文件"] for row in rows}
        self.assertEqual(len(targets), 5)
        for name in targets:
            originals = [row for row in rows if row["目标文件"] == name]
            raw = (ROOT / name).read_bytes()
            lines = raw.decode("utf-8-sig").splitlines()
            self.assertEqual(len(originals), len(lines))
            digest = hashlib.sha256(raw).hexdigest()
            for n, (row, line) in enumerate(zip(originals, lines), 1):
                self.assertEqual(row["SHA256"], digest)
                self.assertEqual((int(row["原始行号"]), int(row["目标位置"])), (n, n))
                self.assertEqual(row["原始规则内容"], line, row["Rule ID"])

    def test_preserved_sources_and_writer_link(self):
        index = json.loads((REF / "SOURCE_MANIFEST.json").read_bytes())
        self.assertEqual(len(index["reference_sha256"]), 10)
        for path, sha in index["reference_sha256"].items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), sha, path)
        # The historical Writer differs from the current one. Only the template link moved.
        writer = (REF / "提示词编译 - Seedance 2.5 Prompt Writer.md").read_bytes()
        original = writer.replace(b"(../seedance-prompt-compiler/references/template-v1.2.txt)",
                                  "(提示词模板_v1.2_模型约束修正版.txt)".encode())
        self.assertEqual(hashlib.sha256(original).hexdigest(),
                         "7341c06113ef12f4032d533fb27733aa8652868b78e576b8892d603b4130a736")

    def test_one_copy_of_each_core_rule_and_mapped_source(self):
        manifest = json.loads((REF / "G7_RULE_BINDINGS.json").read_bytes())
        core = {ROOT / row["path"] for row in manifest["rules"] if row["path"].startswith("direct-core/")}
        self.assertEqual(len(core), 5)
        self.assertEqual(core, set((ROOT / "direct-core").glob("*.md")))
        for path in core:
            self.assertFalse((REF / "direct-core" / path.name).exists(), path.name)
        index = json.loads((REF / "SOURCE_MANIFEST.json").read_bytes())
        originals = {row["sha256"] for row in index["mapped_sources"]}
        for path in REF.iterdir():
            if path.is_file() and path.suffix in (".md", ".txt"):
                self.assertNotIn(hashlib.sha256(path.read_bytes()).hexdigest(), originals, path)

    def test_screenwriter_and_stage_audit_ranges_cover_sources(self):
        text = (REF / "DIRECTION_AUDIT.md").read_text(encoding="utf-8")
        source = REF / "编剧+分镜- Short Drama Screenwriter.md"
        self.assertIn(hashlib.sha256(source.read_bytes()).hexdigest(), text)
        for section, marker, path in [
            ("一", "", source),
            ("二", "场景", ROOT / "seedance-location-designer/references/higgsfield-locations.source.md"),
            ("二", "导演", ROOT / "seedance-director/references/directing-workflow.source.md"),
            ("二", "表演", ROOT / "seedance-acting/references/acting-skill.source.md"),
            ("二", "Writer", ROOT / "seedance-prompt-compiler/references/seedance-prompt-writer.source.md"),
            ("二", "模板", ROOT / "seedance-prompt-compiler/references/template-v1.2.txt"),
            ("三", "v9.4", next(REF.glob("00_*v9.4*.md"))),
        ]:
            block = text.split("## " + section + "　", 1)[1].split("\n## ", 1)[0]
            block = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", block)
            prefix = re.escape(marker + " " if marker else "")
            ranges = re.findall(r"^\| " + prefix + r"(\d+)–(\d+) \|", block, re.M)
            positions = [i for first, last in ranges for i in range(int(first), int(last) + 1)]
            count = len(path.read_text(encoding="utf-8-sig").splitlines())
            self.assertEqual(positions, list(range(1, count + 1)), marker)

    def test_guidance_links_and_stage_order(self):
        for page in [ROOT / "README.md", ROOT / "SKILL.md", REF / "DIRECTION_AUDIT.md",
                     ROOT / "direct-core-contract.md", REF / "提示词编译 - Seedance 2.5 Prompt Writer.md",
                     ROOT / "seedance-director/references/scene-direction.md",
                     ROOT / "seedance-director/references/framing.md",
                     *ROOT.glob("examples/E04-01/*.md"),
                     ROOT / "seedance-g7-reviewer/references/review-pack-export.md",
                     *ROOT.glob("examples/E03/*.md")]:
            text = page.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if "://" not in target:
                    self.assertTrue((page.parent / unquote(target.partition("#")[0])).is_file(), (page, target))
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("场景图设计（默认文字布局） → 导演分镜", skill)
