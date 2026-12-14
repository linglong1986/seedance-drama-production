import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "validators")]
import direct_pipeline as direct
import direct_runtime as runtime
import g7_revision as revision
from direct_dialogue import HEADINGS, sections_of, shots_of, dialogue_records
from fov_validator import classify_shot, compare_fov_files
from g7_assemble import assemble_revision
import test_external_g7_only as fixtures
import episode_fixture


class OptimizedEpisodeTests(unittest.TestCase):
    def test_wait_does_not_read_frozen_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, directory, final, packet = fixtures.ExternalG7OnlyTests().prepare_episode(
                Path(tmp), ["E99-01", "E99-02"])
            with direct.closing(direct.connect(args.registry)) as db:
                db.execute("UPDATE direct_tasks SET state='QUEUED' WHERE clip='E99-02'")
            with patch.object(Path, "read_text", side_effect=AssertionError("read before scope ready")):
                self.assertIsNone(runtime._episode_task_bundles(args, directory, final, packet)[1])

    def test_legacy_rule_dedup_preserves_distinct_snapshots(self):
        def packet(content):
            return '统一审核合同\n' + json.dumps([{"content": content}]) + '\n冻结候选正式执行词\n逐行正文'
        bundles = [{"packet": packet(v)} for v in ("A", "A", "B")]
        shared = runtime.shared_packet_sections(bundles)
        self.assertEqual(len(shared), 2)
        self.assertEqual(bundles[0], bundles[1])
        self.assertNotEqual(bundles[0], bundles[2])
        self.assertTrue(all(b["packet"].endswith("逐行正文") for b in bundles))

    def test_scoped_round_trip_and_full_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks, text = episode_fixture.register(root)
            with episode_fixture.author(text):
                for task in tasks:
                    result = runtime.run_direct(task)
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
            original = tasks[0]
            frozen = (root / "E99-02-E99-R1.txt").read_bytes()
            cmd = [sys.executable, str(ROOT / "tools/direct_pipeline.py"), "export-episode",
                   str(original.registry), "--episode", "E99"]
            base = Path(json.loads(subprocess.check_output(cmd))["path"])
            report, decisions = root / "report.json", root / "decisions.json"
            finding = dict(issue_id="I1", clip_id="E99-01", revision="E99-R1", review_level="SCOPED_G7",
                           candidate_excerpt="室内底噪", allowed_scope="镜01", regression_checks=["接缝"])
            report.write_text(json.dumps({"findings": [finding]}))
            decisions.write_text(json.dumps([dict(issue_id="I1", clip_id="E99-01", status="OPEN", disposition="待外审")]))
            candidates = root / "edits"
            candidates.mkdir()
            (candidates / "E99-01.txt").write_bytes(frozen)
            args = SimpleNamespace(package=base, response=report, candidates=candidates, dispositions=decisions,
                      revision="R2", scope=None, impact_clip=[], evidence=[], output_dir=root / "R2")
            scoped = Path(assemble_revision(args)["zip"])
            with zipfile.ZipFile(scoped) as archive:
                members, bound, _ = revision.inspect_archive(archive)
                self.assertEqual(set(bound), {("E99-01", "R2")})
                index = json.loads(archive.read("00_集审查索引.json"))
                self.assertEqual(index["unchanged_clips"][0]["clip_id"], "E99-02")
                self.assertIn("schemas/g7_scoped_response.schema.json", members)
            args.package = scoped
            args.output_dir = root / "R3"
            args.revision = "R3"
            finding.update(revision="R2", candidate_excerpt="室内底噪", review_level="FULL_G7")
            report.write_text(json.dumps({"findings": [finding]}))
            with self.assertRaisesRegex(ValueError, "missing candidates"):
                assemble_revision(args)
            args.scope = "SCOPED_G7"
            with self.assertRaisesRegex(ValueError, "requires FULL"):
                assemble_revision(args)
            args.scope = None
            (candidates / "E99-02.txt").write_bytes(frozen)
            with zipfile.ZipFile(assemble_revision(args)["zip"]) as archive:
                self.assertEqual(len(revision.inspect_archive(archive)[1]), 2)
                self.assertEqual(archive.read("修订资料/差异/E99-02.diff"), b"")

    def test_format_and_decimal_timing(self):
        titles = ["当前参考素材" if s == "参考素材" else s for s in HEADINGS]
        parts = sections_of("\n".join("【" + title + "】正文" for title in titles))
        self.assertEqual([s for s, _ in parts], HEADINGS)
        self.assertEqual(shots_of("镜01，0–2秒\nS02　2–5.5秒"),
                         [dict(id="01", time=[0, 2]), dict(id="02", time=[2, 5.5])])
        line = "【动作与对白时间轴】\n1–2秒 甲走一步。2.1–3.5秒 现场对白｜甲台词（轻声）：「好。」"
        for records in (revision.timeline(line), dialogue_records(line)):
            self.assertEqual((records[0]["speaker"], records[0]["time"]), ("甲", [2.1, 3.5]))
        self.assertTrue(revision.compare(line, line.replace("2.1", "2.2"))["differences"])

    def test_split_utterance_requires_exact_content_and_window(self):
        prefix = "【动作与对白时间轴】\n9—14秒 "
        locked = prefix + '周婆婆使用苍老沙哑的普通话，在画内完整说一次：{像…… 太像了。终于等到你了。}'
        rows = ['周婆婆台词（难以置信）：“像……”', '周婆婆台词（声音发颤）：“太像了。”',
                '周婆婆台词（惊喜）：“终于等到你了。”']
        revised = prefix + "\n" + "\n".join(rows)
        self.assertFalse(revision.compare(locked, revised)["differences"])
        for changed in (revised.replace("9—14", "9—13"), revised.replace(rows[1], ""),
                        revised.replace("终于", "就"), revised.replace(rows[2], rows[1]),
                        revised.replace(rows[0], rows[0].replace("周婆婆", "小林"))):
            self.assertTrue(revision.compare(locked, changed)["differences"])

    def test_nested_quotes_and_symmetric_split(self):
        header = "【动作与对白时间轴】\n"
        row = "1–2秒 甲台词（画内）："
        single = header + row + "「你说“再见”了吗？」"
        split = header + row + "「你说“再见”」\n" + row + "「了吗？」"
        for parse in (revision.timeline, dialogue_records):
            self.assertEqual(parse(single)[0]["text"], "你说“再见”了吗？")
        self.assertFalse(revision.compare(single, split)["differences"])
        self.assertFalse(revision.compare(split, single)["differences"])
        with self.assertRaisesRegex(ValueError, "missing dialogue time"):
            revision.timeline(single.replace("1–2秒 ", "1–2秒 甲开口。\n"))

    def test_numeric_fov_spelling_and_scope(self):
        field = dict(status="CONFIRMED", value=47)
        shot = dict(shot_id="shot-01", fov=field, fov_rationale=dict(status="CONFIRMED", value="取景"))
        self.assertEqual(classify_shot({**shot, "fov": dict(value=84)})["status"], "FAIL")
        with tempfile.TemporaryDirectory() as tmp:
            ir, packet, prompt = [Path(tmp) / s for s in ("ir.json", "packet.json", "prompt.txt")]
            data = dict(shots=[shot])
            ir.write_text(json.dumps(data))
            packet.write_text(json.dumps(dict(normalized_shot_ir=data)))
            for line, expected in [("镜01，0–2秒\nFOV 47°", "PASS"), ("S01　0–2秒\n47° FOV", "PASS"),
                                   ("SHOT shot-01\n47° FOV 和 FOV 84°", "FAIL"),
                                   ("S01｜FOV 29°", "FAIL")]:
                prompt.write_text(line)
                checks = compare_fov_files(ir, packet, prompt_path=prompt)["checks"]
                self.assertEqual(next(c["status"] for c in checks if c["check"] == "Shot_IR_vs_final_prompt"), expected)
