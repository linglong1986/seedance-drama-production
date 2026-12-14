import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import g7_review_pack


class ReviewPackExportTests(unittest.TestCase):
    def make_spec(self, root, output_zip, files, text_only=True):
        source = root / "source.txt"
        source.write_text("locked source", encoding="utf-8")
        normalized_files = [{
            "source": str(source),
            "archive_path": "依据/锁稿.txt",
            "purpose": "原始锁稿，用于因果和台词核验",
            "required": True,
            "kind": "locked_script",
        }]
        manual_input = root / "g7_input_manual.txt"
        manual_input.write_text("frozen candidate and bound review evidence", encoding="utf-8")
        normalized_files.append({
            "source": str(manual_input),
            "archive_path": "g7_input_manual.txt",
            "purpose": "ChatGPT 外审的完整手动输入",
            "required": True,
            "kind": "g7_manual_input",
        })
        candidate = root / "candidate.txt"
        candidate.write_text("frozen candidate", encoding="utf-8")
        normalized_files.append(dict(source=str(candidate), archive_path="候选/E99-01/R1/正式执行词.txt",
                                     purpose="冻结候选", required=True, kind="candidate"))
        normalized_files.extend(files)
        spec_path = root / "spec.json"
        spec_path.write_text(json.dumps({
            "writing_block": str(ROOT / "G7审查writing-block.md"),
            "output_zip": str(output_zip),
            "episode_id": "E99",
            "clip_ids": ["E99-01"],
            "episode_complete": True,
            "text_only": text_only,
            "files": normalized_files,
        }, ensure_ascii=False), encoding="utf-8")
        return spec_path

    def test_video_attachment_rejects_text_only_and_is_listed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "E99_G7_轻量独立审查包.zip"
            source = root / "sample.MP4"
            source.write_bytes(b"attachment for testing the export label")
            files = [dict(source=str(source), archive_path="依据/sample.MP4", purpose="回片", required=True,
                          kind="attachment")]
            with self.assertRaisesRegex(ValueError, "text_only_spec_contains_video"):
                g7_review_pack.load_spec(self.make_spec(root, target, files))
            g7_review_pack.export(self.make_spec(root, target, files, text_only=False))
            with zipfile.ZipFile(target) as archive:
                entry = archive.read("00_审查入口.md").decode()
                self.assertIn("视频", entry)
                self.assertIn("依据/sample.MP4", entry)
                self.assertNotIn("纯文字审查包", entry)

    def test_manual_alone_is_not_a_frozen_candidate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "E99_G7_轻量独立审查包.zip"
            path = self.make_spec(root, target, [])
            spec = json.loads(path.read_bytes())
            spec["files"] = [f for f in spec["files"] if f["kind"] != "candidate"]
            path.write_text(json.dumps(spec), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected frozen candidates"):
                g7_review_pack.export(path)
            self.assertFalse(target.exists())

    def test_export_includes_bound_rules_and_verifies_every_zip_member(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output_zip = root / "E99_G7_轻量独立审查包.zip"
            spec_path = self.make_spec(root, output_zip, [])

            result = g7_review_pack.export(spec_path)

            self.assertEqual(result["verified"]["members_checked"], 18)
            self.assertEqual(result["records"], 14)
            with zipfile.ZipFile(output_zip) as archive:
                names = set(archive.namelist())
                required = {
                    "G7审查writing-block.md", "00_审查入口.md", "FILE_MANIFEST.csv",
                    "SHA256SUMS.txt", "references/G7_RULE_BINDINGS.json",
                    "schemas/g7_coverage.json",
                    "schemas/g7_response.schema.json",
                    "schemas/g7_episode_response.schema.json",
                    "g7_input_manual.txt",
                    "seedance-g7-reviewer/references/stage-contract.md",
                    "direct-core/导演分镜与摄影核心规范.md",
                    "direct-core/Acting与表演规范.md",
                    "direct-core/Seedance统一执行规范.md",
                    "direct-core/自然语言表达规范.md",
                    "direct-core/项目锁稿与批量质量合同.md",
                    "seedance-location-designer/references/stage-contract.md",
                    "依据/锁稿.txt", "候选/E99-01/R1/正式执行词.txt",
                }
                self.assertEqual(names, required)
                entry = archive.read("00_审查入口.md").decode("utf-8")
                self.assertIn("G7=NOT_RUN", entry)
                self.assertIn("等待 ChatGPT 独立审查", entry)
                self.assertIn("实际图片绑定未验证", entry)
                manifest = archive.read("FILE_MANIFEST.csv").decode("utf-8-sig")
                self.assertIn("原始锁稿，用于因果和台词核验", manifest)
                self.assertIn(str(root / "source.txt"), manifest)
                self.assertIn("location-designer-core", manifest)
                timing = (root / "PACK_TIMING.md").read_text(encoding="utf-8")
                for stage in (
                    "打包前准备与文件清单", "文件复制", "图片处理", "SHA256 清单生成",
                    "压缩", "哈希与 CRC 核验",
                ):
                    self.assertIn(stage, timing)

    def test_nested_historical_checksum_is_covered_by_root_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original = root / "historical-sums.txt"
            original.write_bytes(b"# Original manifest\r\n")
            nested = "历史/原审查包/clips/E99-01/SHA256SUMS.txt"
            output_zip = root / "E99_G7_轻量独立审查包.zip"
            spec = self.make_spec(root, output_zip, [{
                "source": str(original), "archive_path": nested,
                "purpose": "冻结原审查包清单", "required": True, "kind": "history",
            }])
            result = g7_review_pack.export(spec)
            with zipfile.ZipFile(output_zip) as archive:
                self.assertEqual(archive.read(nested), original.read_bytes())
                self.assertIn(f"{g7_review_pack.sha256(original)}  {nested}  ",
                              archive.read("SHA256SUMS.txt").decode())
                self.assertEqual(result["verified"]["members_checked"], len(archive.namelist()))

    def test_only_explicit_images_are_copied_and_text_only_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image_path = root / "selected.png"
            image_path.write_bytes(b"explicit image payload")
            output_zip = root / "E99_G7_轻量独立审查包.zip"
            spec_path = self.make_spec(root, output_zip, [{
                "source": str(image_path),
                "archive_path": "素材/selected.png",
                "purpose": "核对本次明确绑定的人物参考图",
                "required": True,
                "kind": "image",
            }], text_only=False)

            g7_review_pack.export(spec_path)

            with zipfile.ZipFile(output_zip) as archive:
                entry = archive.read("00_审查入口.md").decode("utf-8")
                self.assertIn("素材/selected.png", entry)
                self.assertIn("绑定仍等待本次独立 G7 验证", entry)
                self.assertEqual(archive.read("素材/selected.png"), image_path.read_bytes())

            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            spec["text_only"] = True
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "text_only_spec_contains_image"):
                g7_review_pack.export(spec_path)

    def test_bound_rule_archive_path_cannot_be_overridden(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            conflicting_rule = root / "changed-rule.md"
            conflicting_rule.write_text("different rule bytes", encoding="utf-8")
            output_zip = root / "E99_G7_轻量独立审查包.zip"
            spec_path = self.make_spec(root, output_zip, [{
                "source": str(conflicting_rule),
                "archive_path": "direct-core/导演分镜与摄影核心规范.md",
                "purpose": "错误覆盖绑定规则的负例",
                "required": True,
                "kind": "rule",
            }])

            with self.assertRaisesRegex(ValueError, "caller_file_conflicts_with_bound_review_rule"):
                g7_review_pack.export(spec_path)

    def test_export_rejects_incomplete_scope_clip_zip_and_cross_episode_clips(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = self.make_spec(root, root / "E99_G7_轻量独立审查包.zip", [])
            original = json.loads(path.read_text(encoding="utf-8"))
            cases = [
                ({"episode_complete": False}, "complete_episode_scope_required"),
                ({"output_zip": str(root / "E99-01_G7.zip")}, "episode_zip_name_required"),
                ({"clip_ids": ["E99-01", "E98-02"]}, "episode_clip_ids_invalid"),
            ]
            for changes, error in cases:
                with self.subTest(changes=changes):
                    path.write_text(json.dumps({**original, **changes}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, error):
                        g7_review_pack.export(path)


if __name__ == "__main__":
    unittest.main()
