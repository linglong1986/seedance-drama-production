"""Reproduce the source audit independently of the DIRECT prompt payload."""
import csv
import hashlib
import json
import re
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"


class DirectionSourceTests(unittest.TestCase):
    def test_source_map_reconstructs_five_copies(self):
        with (REF / "SOURCE_RULE_MAP.csv").open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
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

    def test_preserved_sources_match_historical_manifest(self):
        legacy = json.loads((REF / "v9.5.3_依赖与版本.json").read_text(encoding="utf-8"))
        # The legacy scripts evolved independently. Their old digests cannot attest the active tools.
        archives = [r for r in legacy["dependencies"] if not r["path"].startswith("tools/")]
        self.assertEqual(len(archives), 18)
        for row in archives:
            self.assertEqual(hashlib.sha256((ROOT / row["path"]).read_bytes()).hexdigest(), row["sha256"], row["id"])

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
                     ROOT / "seedance-director/references/scene-direction.md",
                     ROOT / "seedance-director/references/framing.md",
                     *ROOT.glob("examples/E04-01/*.md"),
                     ROOT / "seedance-g7-reviewer/references/review-pack-export.md",
                     *ROOT.glob("examples/E03/*.md")]:
            text = page.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if "://" not in target:
                    self.assertTrue((page.parent / unquote(target)).is_file(), (page, target))
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("场景图设计（默认文字布局） → 导演分镜", skill)
