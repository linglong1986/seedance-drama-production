"""Exercise the opt-in delivery on real clips, simulating only the Writer response."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt as model


def sample(clip):
    base = ROOT / "examples" / clip
    data = direct.load(base / "manifest.json")
    return (data, (base / data["final"]).read_text(encoding="utf-8"),
            (base / "model_prompt.txt").read_text(encoding="utf-8"))


class ModelPromptTests(unittest.TestCase):
    def setUp(self):
        self.data, self.source, self.text = sample("E04-01")

    def compare(self, text):
        return model.inspect_pair(self.data, self.source, text)

    def test_both_pairs(self):
        for clip in ("E02-01", "E04-01"):
            self.assertEqual(direct.check(ROOT / "examples" / clip / "manifest.json")["errors"], [])
            report = model.inspect_pair(*sample(clip))
            self.assertEqual(report["errors"] + report["review"], [])
            self.assertFalse(report["production_release"])

    def test_compaction_checks_both_boundary_shots(self):
        for size, side in [("双人全景", "first:shot-01"), ("双人中景", "last:shot-03")]:
            report = self.compare(self.text.replace(size, "双人近景"))
            self.assertEqual(report["review"], ["model_boundary_size_requires_review:" + side])
            self.assertFalse(report["errors"])

    def test_compaction_keeps_recognition_and_mid_sentence_timing(self):
        report = self.compare(self.text.replace("女儿这才低头看见。", ""))
        self.assertEqual(report["review"], ["performance_cue_missing:shot-03:女儿这才低头看见"])
        data, source, text = sample("E05-01")
        report = model.inspect_pair(data, source, text.replace("说完前半句时", "还没开口时"))
        self.assertEqual(report["review"], ["performance_cue_missing:shot-01:说完前半句时，卧室里床板轻响一下"])

    def test_lock_dialogue_repeats_and_sound(self):
        changes = (("摄影师台词", "母亲台词"), ("台词", "心声"), ("画外", "画内"),
                   ("放缓", "加快"), ("6–7.5秒", "6–8秒"), ("靠近一点。", "靠近点！"))
        for before, after in changes:
            with self.subTest(before=before):
                self.assertIn("model_speech_or_delivery_changed",
                              self.compare(self.text.replace(before, after, 1))["errors"])
        self.assertIn("model_voice_changed", self.compare(self.text.replace("男声", "女声"))["errors"])
        self.assertIn("model_repeats_quoted_speech", self.compare(self.text + "重复「靠近一点。」")["errors"])

    def test_missing_subtitle_policy_is_never_an_opt_out(self):
        self.data.pop("subtitle_policy")
        self.assertIn("subtitle_policy_must_be_NONE", self.compare(
            self.text.replace("无对白字幕", "添加对白字幕"))["errors"])

    def test_shots_visuals_and_subtitle(self):
        for before, after, error in (
            ("镜02", "镜03", "model_shot_order_changed"),
            ("4–5.5秒", "4–5秒", "shot_time_changed:02"),
            (self.text.splitlines()[4], "镜02，4–5.5秒", "missing_visual_row:02"),
            ("无对白字幕", "添加字幕", "model_subtitle_policy_missing"),
            ("照相馆", "【场景内容】照相馆", "model_prompt_contains_internal_format"),
        ):
            self.assertIn(error, self.compare(self.text.replace(before, after))["errors"])
        self.data["text_locks"] = [{"id": "bag", "text": "米白软布包"}]
        self.assertIn("model_text_lock_changed:bag", self.compare(self.text.replace("米白", ""))["errors"])

    def test_asset_order_exact_id_and_extra_reference(self):
        mapping = "母亲人物参考：@image1；面部\n摄影师声音：@audio1"
        self.data["assets"] = [{"id": "face", "reference": "@image1"},
                               {"id": "voice", "reference": "@audio1"}]
        self.source = self.source.replace("纯文字生成。", mapping)
        text = mapping + "\n" + self.text
        self.assertEqual(self.compare(text)["errors"], [])
        bad = self.compare(text.replace("@audio1", "@audio10"))["errors"]
        self.assertIn("model_asset_mapping_changed", bad)
        self.assertIn("model_asset_missing:voice", bad)
        self.assertIn("model_asset_not_bound", self.compare(text + "加@图片2。")["errors"])

    def test_advisory_length_and_parameters(self):
        for extra in ("光" * 501, "light " * 1001):
            report = self.compare(self.text + extra)
            self.assertEqual(report["errors"], [])
            self.assertIn("length_advisory_only", report["review"])
        self.assertIn("check_generation_parameters_in_text", self.compare(self.text + "9:16")["review"])

    def test_missing_response_or_rewording_only_requests_review(self):
        for replacement in ("", "母亲把左臂往里拢了拢，让女儿靠近自己。"):
            with self.subTest(replacement=replacement):
                report = self.compare(self.text.replace("母亲收紧左臂，把女儿带到身边。", replacement))
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["review"], ["performance_cue_missing:shot-03:母亲收紧左臂"])
                self.assertFalse(report["production_release"])

    def test_cue_order_within_one_shot(self):
        action = "女儿右手挽上母亲左臂。"
        response = "母亲收紧左臂，把女儿带到身边。"
        report = self.compare(self.text.replace(action + response, response + action))
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["review"], ["performance_cue_order:shot-03:母亲收紧左臂"])

    def test_cue_moved_out_of_shot_header(self):
        text = self.text.replace("朝女儿微微摊开，", "").replace("切回平视", "朝女儿微微摊开，切回平视")
        self.assertEqual(self.compare(text)["review"], ["performance_cue_missing:shot-02:朝女儿微微摊开"])

    def test_cues_exclude_setup_speech_quotes_voice_and_footer(self):
        cues = ["照相馆", "音量放轻", "靠近一点", "收臂", "成年男声", "无快门声"]
        self.data["performance_cues"] = {"shot-03": cues}
        text = self.text.replace("母亲摊手等着", "墙上写着「收臂」。母亲摊手等着")
        self.assertEqual(self.compare(text)["review"], ["performance_cue_missing:shot-03:" + s for s in cues])

    def test_repeated_cue_needs_a_second_occurrence(self):
        self.data["performance_cues"] = {"shot-03": ["看镜头", "看镜头"]}
        self.assertEqual(self.compare(self.text)["review"], ["performance_cue_missing:shot-03:看镜头"])
        text = self.text.replace("母亲摊手等着", "母亲看镜头，摊手等着")
        self.assertEqual(self.compare(text)["review"], [])

    def test_no_cues_or_unregistered_expression_is_free_to_change(self):
        self.assertEqual(self.compare(self.text.replace("母亲仍看镜头", "母亲的目光仍在镜头上"))["review"], [])
        self.data.pop("performance_cues")
        self.assertEqual(self.compare(self.text.replace("母亲收紧左臂", ""))["review"], [])

    def test_bad_cue_configuration_does_not_hide_other_shots(self):
        self.data["performance_cues"] = {"shot-99": ["等"], "shot-01": "挪半步",
                                        "shot-02": ["  "], "shot-03": ["屈臂"]}
        report = self.compare(self.text)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["review"], ["unknown_performance_shot:shot-99", "invalid_performance_cues:shot-01",
                                            "invalid_performance_cues:shot-02", "performance_cue_missing:shot-03:屈臂"])
        self.data["performance_cues"] = ["挪半步"]
        self.assertEqual(self.compare(self.text)["review"], ["invalid_performance_cues"])

    def freeze(self, output=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.registry = root / "registry.sqlite"
        manifest = root / "manifest.json"
        self.data["final"] = "candidate.txt"
        response = dict(execution_prompt=self.source, postproduction_notes="")
        if output is not None:
            self.data["delivery"] = "model_prompt"
            response["model_prompt"] = output
        for ref in self.data["source_files"]:
            name = ref["path"]
            (root / name).write_bytes((ROOT / "examples/E04-01" / name).read_bytes())
        direct.write(manifest, self.data)
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[manifest],
                                        episode_complete=True, registry=self.registry))
        args = SimpleNamespace(registry=self.registry, clip="E04-01", revision="R1",
                               parallel=1, timeout=1, codex="unused")
        with patch.object(runtime, "launch", return_value=(
                json.dumps(response), {"context_id": "test"}, root / "test")) as launch:
            result = runtime.run_direct(args)
        launch.assert_called_once()
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        self.assertNotIn("model_prompt", runtime.CREATION_SCHEMA["properties"])
        self.assertEqual("model_prompt" in launch.call_args.kwargs["schema"]["required"], output is not None)
        self.packet = launch.call_args.args[2]
        self.package = zipfile.ZipFile(result["g7_review_package"]["path"])
        self.addCleanup(self.package.close)
        self.assertEqual(self.package.read("候选/E04-01/R1/正式执行词.txt"), self.source.encode())
        return result

    def test_default_keeps_original(self):
        self.assertNotIn("model_delivery", self.freeze())
        self.assertNotIn("## 方法摘录", self.packet)
        self.assertFalse(any(name.startswith("送模/") for name in self.package.namelist()))

    def test_sidecar_uses_four_sources_and_preserves_candidate(self):
        result = self.freeze(self.text)["model_delivery"]
        self.assertEqual(result["status"], "DRAFT")
        self.assertFalse(result["submission_allowed"])
        self.assertNotIn("binding", result)
        self.assertNotIn("path", result)
        self.assertNotIn("送模/E04-01/R1/model_prompt.txt", self.package.namelist())
        from take_binding import frozen_take
        with self.assertRaisesRegex(ValueError, "scene_plan_required"):
            frozen_take(self.registry, "E04-01")
        prefix = "预排/E04-01/R1/"
        self.assertEqual(self.package.read(prefix + "model_prompt.txt"), self.text.encode())
        guide = self.package.read(prefix + "model-prompt.md").decode()
        self.assertIn(guide, self.packet)
        for method in ("TACTIC:", "Define continuity anchors", "语气前置", "第三人动线与对白位置",
                       "Pick the reaction the approved framing can actually show",
                       "When goggles cover the eyes", "Give that change time to register after its trigger"):
            self.assertIn(method, guide)
        self.assertNotIn("1440×1080", guide)
        context = json.loads(self.package.read("依据/E04-01/R1/review_context.json"))
        ids = {r["id"] for r in context["evidence_catalog"]}
        self.assertTrue({"MODEL-GUIDE", "MODEL-PROMPT", "MODEL-CHECK"} <= ids)
        self.assertIn("对照送模目录", self.package.read("g7_input_manual.txt").decode())
        self.assertEqual(json.loads(self.package.read(prefix + "model_check.json"))["model_prompt_sha256"],
                         result["sha256"])
        Path(result["draft_path"]).write_text("changed", encoding="utf-8")
        args = SimpleNamespace(registry=self.registry, clip=None, episode="E04")
        with self.assertRaisesRegex(ValueError, "frozen_delivery_changed"):
            runtime.export_episode_review_package(args, None, None, None, None)

    def test_cue_warning_survives_delivery_without_blocking_copy(self):
        output = self.text.replace("母亲收紧左臂，把女儿带到身边。", "")
        delivery = self.freeze(output)["model_delivery"]
        self.assertEqual(delivery["status"], "DRAFT")
        self.assertEqual(delivery["review"], ["performance_cue_missing:shot-03:母亲收紧左臂"])
        prefix = "预排/E04-01/R1/"
        report = json.loads(self.package.read(prefix + "model_check.json"))
        self.assertEqual(report["review"], delivery["review"])
        self.assertEqual(self.package.read(prefix + "model_prompt.txt"), output.encode())

    def test_subtitle_switches_and_negative_examples(self):
        for command in ("对白字幕开启。", "在画面下方加字幕。", "全程带中文字幕。", "字幕：全程显示。"):
            with self.subTest(command=command):
                self.assertIn("model_subtitle_policy_missing", self.compare(self.text + command)["errors"])
                self.assertFalse(direct.subtitle_policy_is_explicit(self.source + command))
        for allowed in ("全程不带中文字幕。", "禁止字幕出现。", "不要加字幕。", "手机屏幕写着「字幕：全程显示」。"):
            with self.subTest(allowed=allowed):
                self.assertTrue(direct.subtitle_policy_is_explicit(self.text + allowed))

    def test_missing_repeat_blocks_copy_only(self):
        output = self.text.replace(self.text.splitlines()[6], "")
        delivery = self.freeze(output)["model_delivery"]
        self.assertEqual(delivery["status"], "BLOCKED")
        self.assertIn("model_speech_or_delivery_changed", delivery["errors"])
        self.assertNotIn("送模/E04-01/R1/model_prompt.txt", self.package.namelist())
        self.assertIn("送模/E04-01/R1/model_check.json", self.package.namelist())
