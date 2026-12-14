import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_runtime as runtime
import test_external_g7_only as fixtures


class PhoneViewTests(unittest.TestCase):
    def test_e66_failure_and_office_control_are_bound_to_creation_and_review(self):
        rules = runtime.rule_plan({})
        by_id = {row["id"]: row["content"] for row in rules}
        self.assertIn("不可见的照片、聊天记录、收件人", by_id["seedance-unified"])
        self.assertIn("肩后机位或独立屏幕特写", by_id["location-designer-core"])
        contracts = runtime.load_review_contracts()
        self.assertTrue(any("首帧、视线目标、动作、素材职责" in row["content"] for row in contracts))
        self.assertTrue(any("几何成立的镜头保留原机位" in row["content"] for row in contracts))

    def test_e66_post_assets_are_exported_outside_the_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            args, run, final, packet = fixtures.ExternalG7OnlyTests().prepare_episode(Path(temp), ["E99-05"])
            runtime.direct.write(run / "loaded_bindings.json", {})
            authored = {"execution_prompt": "S01 左前方只见背壳。S02 办公室时佑持机接文件。",
                        "postproduction_notes": "S01 7.2秒 B 新花照与收件人淡出。S02 C 用旧照及原回复。"}
            final.write_text(runtime.creation_outputs(json.dumps(authored), run), encoding="utf-8")
            sha = runtime.direct.digest(final)
            (run / "final_prompt.txt").write_bytes(final.read_bytes())
            runtime.direct.write(run / "check.json", {"bindings": {"final": sha}, "deterministic_pass": True})
            context = runtime.direct.load(run / "review_context.json")
            context["candidate_sha256"] = context["evidence_catalog"][0]["sha256"] = sha
            runtime.direct.write(run / "review_context.json", context)
            packet = "\n冻结候选正式执行词\n" + authored["execution_prompt"] + "\n"
            runtime.freeze_review_files(run, packet)
            catalog = runtime.build_evidence_catalog([], [], [], final, run / "check.json")
            self.assertIn("POSTPRODUCTION-NOTES", {row["id"] for row in catalog})
            package = runtime.export_external_review_package(args, run, final, packet, runtime.direct.digest(final))
            with zipfile.ZipFile(package["path"]) as archive:
                self.assertEqual(archive.read("候选/E99-05/E99-R1/正式执行词.txt").decode(), authored["execution_prompt"])
                self.assertEqual(archive.read("后期/E99-05/E99-R1/postproduction_notes.md").decode().strip(),
                                 authored["postproduction_notes"])
            (run / "postproduction_notes.md").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "frozen_postproduction_notes_changed"):
                runtime.bound_postproduction_notes(run)

    def test_clean_screen_shot_and_locked_speech_survive(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            visible = "镜01 肩后看手机屏面。台词：我看过那张照片。"
            actual = runtime.creation_outputs(json.dumps({"execution_prompt": visible, "postproduction_notes": ""}), run)
            self.assertEqual(actual, visible)
            self.assertIsNone(runtime.bound_postproduction_notes(run))
