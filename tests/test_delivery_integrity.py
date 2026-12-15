"""Regression cases for the boundaries between locked dialogue, media and delivery."""
import json
import shutil
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
from fov_validator import compare_fov_files


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def example(self, clip, folder=None):
        base = self.root / (folder or clip)
        source = ROOT / "examples" / clip
        shutil.copytree(source, base)
        path = base / ("manifest.json" if source.name != "E03" else folder + ".json")
        data = direct.load(path)
        text = (source / data["final"]).read_text(encoding="utf-8")
        data["final"] = "generated.txt"
        return path, data, text

    def freeze(self, cases, registry="registry.sqlite"):
        db = self.root / registry
        responses = {}
        for path, data, text, model in cases:
            out = {"execution_prompt": text, "postproduction_notes": ""}
            if model is not None:
                out["model_prompt"] = model
                data["delivery"] = "model_prompt"
            direct.write(path, data)
            responses[data["clip_id"]] = json.dumps(out, ensure_ascii=False)

        def author(codex, role, packet, directory, timeout, **kwargs):
            clip = direct.load(directory / "manifest.json")["clip_id"]
            return responses[clip], {"context_id": directory.name}, directory / "mock"

        direct.dispatch(SimpleNamespace(action="register", registry=db, group="test",
                                        episode_complete=True, manifests=[c[0] for c in cases]))
        with patch.object(runtime, "launch", side_effect=author) as launch:
            for _, data, _, _ in cases:
                args = SimpleNamespace(registry=db, clip=data["clip_id"], revision=data["revision"],
                                       parallel=1, timeout=1, codex="unused")
                result = runtime.run_direct(args)
        return result, launch, args

    def test_window_dialogue_preserves_onset_order_but_allows_overlaps(self):
        path, data, text = self.example("E02-01")
        model = (path.parent / "model_prompt.txt").read_text(encoding="utf-8")
        for row in data["dialogue"]:
            row.update(time_mode="window", time=[0, 8])
        direct.write(path, data)
        for onset in (2, 3):
            overlap = text.replace("5–6秒 林夏", f"{onset}–6秒 林夏")
            (path.parent / data["final"]).write_text(overlap, encoding="utf-8")
            self.assertFalse(direct.check(path)["errors"])
            self.assertFalse(model_prompt.inspect_pair(
                data, overlap, model.replace("5–6秒 林夏", f"{onset}–6秒 林夏"))["errors"])

        def reverse(body):
            return body.replace("2–4秒 周远", "5–6秒 周远").replace("5–6秒 林夏", "2–4秒 林夏")

        self.assertIn("model_dialogue_onset_order_changed",
                      model_prompt.inspect_pair(data, reverse(text), reverse(model))["errors"])
        data["final"] = "freeze.txt"
        result, _, _ = self.freeze([(path, data, reverse(text), reverse(model))])
        self.assertEqual(result["state"], "FAILED")
        self.assertIn("dialogue_onset_order_changed", {e["code"] for e in direct.check(path)["errors"]})
        self.assertFalse(list(self.root.rglob("*.zip")))

    def test_duplicate_shot_aliases_fail_before_launch(self):
        path, data, text = self.example("E04-01")
        data["shots"][1]["id"] = "S01"
        result, launch, _ = self.freeze([(path, data, text.replace("镜02，", "镜01，"), None)])
        self.assertEqual(result["state"], "FAILED")
        self.assertIn("shot_coverage_or_duplicate_id", result["error"])
        launch.assert_not_called()
        for alias in ("镜01", "shot_1", "01", "s001"):
            data["shots"][1]["id"] = alias
            with self.subTest(alias=alias), self.assertRaisesRegex(ValueError, "shot_coverage_or_duplicate_id"):
                direct.validate_manifest(data)

    @unittest.skipUnless(shutil.which("ffmpeg"), "typed audio requires FFmpeg")
    def test_audio_without_images_is_not_a_text_only_package(self):
        path, data, text = self.example("E04-01")
        audio = path.parent / "room.bin"
        with wave.open(str(audio), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(8000)
            stream.writeframes(bytes(16000))
        data["external_evidence"] = [dict(id="底噪", kind="audio", path=audio.name, sha256=direct.digest(audio))]
        result, _, _ = self.freeze([(path, data, text, None)])
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            entry = archive.read("00_审查入口.md").decode()
            self.assertIn("音频", entry)
            self.assertIn("room.bin", entry)
            self.assertNotIn("纯文字审查包", entry)

    def test_extra_speech_time_and_overlay_block_copy_ready_text_only(self):
        path, data, text = self.example("E04-01")
        model = (path.parent / "model_prompt.txt").read_text(encoding="utf-8")
        for extra, error in (
            ("女儿低声说「谢谢」。", "model_unrecognized_speech"),
            ("女儿（画内）：「谢谢。」", "model_unrecognized_speech"),
            ('Daughter says, "Thank you."', "model_unrecognized_speech"),
            ("片尾加上白色字幕。", "model_subtitle_policy_missing"),
            ("但生成额外文字。", "model_subtitle_policy_missing"),
            ("右下角显示演员姓名条。", "model_subtitle_policy_missing"),
            ("34–37秒 女儿摆手。", "model_timeline_time_outside_clip"),
            ("5–6秒 女儿摆手。", "model_timeline_start_outside_shot"),
        ):
            with self.subTest(extra=extra):
                prompt = model.replace("母亲仍看镜头", extra + "母亲仍看镜头")
                self.assertIn(error, model_prompt.inspect_pair(data, text, prompt)["errors"])
        for phrase in ("手机显示照片，无字幕。", "手机屏幕显示「谢谢」。", "不添加白色字幕。"):
            self.assertFalse(model_prompt.inspect_pair(data, text, model + phrase)["errors"])
        result, _, _ = self.freeze([(path, data, text, model + "女儿低声说「谢谢」。")])
        self.assertEqual(result["model_delivery"]["status"], "BLOCKED")
        self.assertFalse(result["production_release"])
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            self.assertFalse(any(n.endswith("/model_prompt.txt") for n in archive.namelist()))
            report, = [n for n in archive.namelist() if n.endswith("/model_check.json")]
            self.assertIn("model_unrecognized_speech", json.loads(archive.read(report))["errors"])

    def test_numeric_content_is_not_timing_or_a_camera_instruction(self):
        for phrase in ("45–50岁的母亲望着镜头。", "手机显示2025-08-06。", "日历上写「19–21秒」。"):
            self.assertFalse(direct.timeline_errors("镜01，0–4秒\n0–4秒 " + phrase, 4))
        self.assertTrue(direct.timeline_errors("镜01，0–4秒\n6–8秒 母亲抬头。", 4))
        ir = self.root / "ir.json"
        packet = self.root / "packet.json"
        prompt = self.root / "prompt.txt"
        data = {"shots": [{"shot_id": "shot-01", "fov": {"value": 47}}]}
        direct.write(ir, data)
        direct.write(packet, {"normalized_shot_ir": data})
        for angle, expected in [(47, "PASS"), (29, "FAIL")]:
            prompt.write_text(f"【光学与景别】镜01，FOV {angle}°。\n【动作与对白时间轴】\n"
                              "镜01，0–4秒\n1–3秒 甲台词（画内，轻声）：「FOV 29°？」", encoding="utf-8")
            result = compare_fov_files(ir, packet, None, prompt)
            comparison, = [c for c in result["checks"] if c["check"] == "Shot_IR_vs_final_prompt"]
            self.assertEqual(comparison["status"], expected)

    def test_sibling_registries_same_clip_same_revision_independent_reexport(self):
        exports = []
        for label in ("first", "second"):
            case = self.example("E04-01", label)
            result, _, args = self.freeze([(*case, None)], label + ".sqlite")
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
            exports.append((args, result["g7_review_package"]))
        self.assertNotEqual(exports[0][1]["path"], exports[1][1]["path"])
        for args, package in exports:
            self.assertEqual(package, runtime.export_episode_review_package(args, None, None, None, None))

    def test_asset_hash_disagreement_fails_before_authoring(self):
        path, data, text = self.example("E04-01")
        item = dict(id="v1", kind="video", owner="摄影师", reference="@video1",
                    upload_slot=1, mapping_status="CONFIRMED", sha256="b" * 64)
        index = path.parent / "index.json"
        direct.write(index, {"assets": [dict(item, sha256="a" * 64)]})
        data.update(assets=[item], asset_index=dict(path=index.name, sha256=direct.digest(index)))
        text = text.replace("纯文字生成。", "摄影师视频参考：@video1")
        result, launch, _ = self.freeze([(path, data, text, None)])
        self.assertIn("asset_index_hash_mismatch", result["error"])
        launch.assert_not_called()
        (path.parent / data["final"]).write_text(text, encoding="utf-8")
        self.assertIn("asset_index_hash_mismatch", {e["code"] for e in direct.check(path)["errors"]})

    def test_one_mixed_audio_not_two_uploads(self):
        path, data, text = self.example("E02-01")
        spans = [dict(speaker="周远", time_range_s=[0, 2], source_refs=["SOURCE-01#L5"]),
                 dict(speaker="林夏", time_range_s=[11, 12.5], source_refs=["SOURCE-01#L6"])]
        data["assets"] = [dict(id="sample", reference="@audio1", kind="audio", upload_slot=1,
                               mapping_status="CONFIRMED", voice_bindings=spans)]
        mapping = "周远音色参考：@audio1；仅取0–2秒\n林夏音色参考：@audio1；仅取11–12.5秒"
        original = text.replace("纯文字生成。", mapping)

        def check(body):
            (path.parent / "preview.txt").write_text(body, encoding="utf-8")
            preview = path.parent / "preview.json"
            direct.write(preview, dict(data, final="preview.txt"))
            return {e["code"] for e in direct.check(preview)["errors"]}

        self.assertFalse(check(original))
        self.assertIn("mixed_voice_interval_changed", check(original.replace("11–12.5", "0–2")))
        self.assertIn("asset_wrong_binding", check(original.replace("林夏音色", "周远音色")))
        self.assertIn("missing_mixed_voice_binding", check(original.replace(mapping.splitlines()[1], "")))
        spans[1]["time_range_s"] = [1, 3]
        self.assertIn("mixed_voice_reference_overlap", check(original.replace("11–12.5", "1–3")))
        spans[1]["time_range_s"] = [11, 12.5]
        spans[1]["source_refs"] = ["SOURCE-01#L999"]
        self.assertIn("invalid_mixed_voice_source", check(original))
        spans[1]["source_refs"] = ["SOURCE-01#L6"]
        model = mapping + "\n" + (path.parent / "model_prompt.txt").read_text(encoding="utf-8")
        result, _, _ = self.freeze([(path, data, original, model)])
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        self.assertEqual(result["model_delivery"]["status"], "DRAFT")
        self.assertFalse(result["model_delivery"]["review"])

    def flashback(self, *, change_text=True):
        first = self.example("E03", "E03-01")
        path, data, text = self.example("E03", "E03-02")
        item = next(s for s in data["source_files"] if s.get("kind") == "voice_profiles")
        file = path.parent / item["path"]
        base_hash = item["sha256"]
        roster = direct.load(file)
        voice = roster["profiles"][0]
        old = voice["voice_ref"]
        new = "清亮的青年女声，普通话" if change_text else old
        approval = path.parent / "approval.md"
        approval.write_text("罗姨青年回忆仅在 E03-02 使用 V2，固定音色为" + new, encoding="utf-8")
        data["source_files"].append(dict(kind="locked_script", path=approval.name, sha256=direct.digest(approval)))
        voice.update(version="V2", source_refs=["SOURCE-06#L1"], voice_ref=new)
        if change_text:
            voice.update(age="青年", timbre="清亮的女声")
        direct.write(file, roster)
        item["sha256"] = direct.digest(file)
        data["dialogue"][0]["voice_ref"] = new
        data["voice_exceptions"] = [dict(speaker="罗姨", character_id="E03-LUO", clip_id="E03-02",
                                         base_version="V1", base_sha256=base_hash, version="V2",
                                         time_range_s=[4, 6], status="CONFIRMED", reason="青年回忆",
                                         approval_refs=["SOURCE-06#L1"])]
        return [(*first, None), (path, data, text.replace(old, new), None)]

    def test_verified_voice_exception_is_order_independent(self):
        cases = self.flashback()
        result, _, _ = self.freeze(cases[::-1])
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            report = json.loads(archive.read("核验/episode_rhythm.json"))
            self.assertEqual(report["status"], "LOCATED")
            self.assertEqual(report["order"], ["E03-01", "E03-02"])

    def test_same_words_do_not_mask_roster_drift(self):
        cases = self.flashback(change_text=False)
        del cases[1][1]["voice_exceptions"]
        result, launch, _ = self.freeze(cases)
        self.assertEqual(result["state"], "BLOCKED")
        launch.assert_not_called()
        self.assertIn("voice_baseline_changed", result["error"])
        self.assertFalse(list(self.root.rglob("*.zip")))

    def test_same_version_and_text_still_require_same_roster_hash(self):
        first = self.example("E03", "E03-01")
        second = self.example("E03", "E03-02")
        path, data, _ = second
        item = next(s for s in data["source_files"] if s.get("kind") == "voice_profiles")
        file = path.parent / item["path"]
        file.write_bytes(file.read_bytes() + b"\n")
        item["sha256"] = direct.digest(file)
        result, launch, _ = self.freeze([(*first, None), (*second, None)])
        self.assertEqual(result["state"], "BLOCKED")
        launch.assert_not_called()
        self.assertIn("voice_version_changed", result["error"])

    def test_exception_cannot_substitute_another_character_under_same_name(self):
        cases = self.flashback()
        path, data, _, _ = cases[1]
        item = next(s for s in data["source_files"] if s.get("kind") == "voice_profiles")
        file = path.parent / item["path"]
        roster = direct.load(file)
        roster["profiles"][0]["character_id"] = "E03-OTHER"
        direct.write(file, roster)
        item["sha256"] = direct.digest(file)
        data["voice_exceptions"][0]["character_id"] = "E03-OTHER"
        result, launch, _ = self.freeze(cases)
        self.assertEqual(result["state"], "BLOCKED")
        launch.assert_not_called()
        self.assertIn("voice_baseline_changed", result["error"])

    def test_wrong_baseline_cannot_authorize_a_change(self):
        cases = self.flashback()
        cases[1][1]["voice_exceptions"][0]["base_sha256"] = "f" * 64
        result, launch, _ = self.freeze(cases)
        self.assertEqual(result["state"], "BLOCKED")
        launch.assert_not_called()
        self.assertIn("inconsistent_episode_voice", result["error"])

    def test_exception_scope_version_and_proof_are_checked_locally(self):
        path, data, body, _ = self.flashback()[1]
        (path.parent / data["final"]).write_text(body, encoding="utf-8")
        approved, = data["voice_exceptions"]
        for field, value in (("clip_id", "E03-01"), ("character_id", "OTHER"), ("version", "V1"),
                             ("base_version", "V2"), ("time_range_s", [4, 5]), ("reason", " "),
                             ("status", "OPEN"), ("approval_refs", []), ("approval_refs", ["SOURCE-06#L2"]),
                             ("approval_refs", ["SOURCE-05#L1"])):
            with self.subTest(field=field):
                data["voice_exceptions"] = [{**approved, field: value}]
                direct.write(path, data)
                errors = {e["code"] for e in direct.check(path)["errors"]}
                self.assertTrue(errors & {"invalid_voice_exception", "invalid_voice_approval"}, errors)
