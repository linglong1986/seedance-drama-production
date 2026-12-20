"""Adversarial text edits and simulated reports. No live media or reviewer calls."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import g7_assemble
import g7_revision
import model_prompt
import test_external_response as external
import test_model_prompt as prompts


class ActingContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "manifest.json"
        self.data, self.source, self.model = prompts.sample("E04-01")
        for item in self.data["source_files"]:
            item["path"] = str(ROOT / "examples/E04-01" / item["path"])

    def check(self, source):
        direct.write(self.manifest, self.data)
        (self.root / self.data["final"]).write_text(source, encoding="utf-8")
        return direct.check(self.manifest)

    def errors(self, source):
        return {e["code"] for e in self.check(source)["errors"]}

    def inspect(self, model):
        return model_prompt.inspect_pair(self.data, self.source, model)

    def test_visual_inscriptions_and_extra_speech_in_both_prompts(self):
        for phrase in ("墙上的牌子写着「照相馆」。", "手机屏幕显示「谢谢」。", "纸条写着：“靠近一点。”"):
            source = self.source.replace("母亲望着镜头。", phrase + "母亲望着镜头。")
            model = self.model.replace("母亲仍看镜头", phrase + "母亲仍看镜头")
            with self.subTest(phrase=phrase):
                self.assertFalse(self.errors(source))
                self.assertFalse(self.inspect(model)["errors"])
                self.assertFalse(g7_revision.compare(self.source, source)["differences"])
        for phrase in ("女儿说：好的。", "女儿低声问道：现在吗？", "墙上的牌子写着「照相馆」。女儿说：好的。"):
            source = self.source.replace("母亲望着镜头。", phrase + "母亲望着镜头。")
            model = self.model.replace("母亲仍看镜头", phrase + "母亲仍看镜头")
            with self.subTest(phrase=phrase):
                self.assertIn("unrecognized_speech", self.errors(source))
                self.assertIn("model_unrecognized_speech", self.inspect(model)["errors"])
                with self.assertRaisesRegex(ValueError, "unrecognised dialogue"):
                    g7_revision.timeline(source)
        self.assertIn("asset_not_bound", self.errors(self.source.replace("「靠近一点。」", "「靠近一点。」参考@image1。")))

    def test_audible_reminder_cannot_become_inner_speech(self):
        for kind in ("心声", "旁白"):
            changed = self.source.replace("摄影师台词", "摄影师" + kind)
            self.assertIn("dialogue_contract_changed", self.errors(changed))
            self.assertTrue(g7_revision.compare(self.source, changed)["differences"])
        for row in self.data["dialogue"]:
            row.pop("kind")
        report = self.check(changed)
        self.assertFalse(report["errors"])
        self.assertIn("dialogue_kind_unresolved", {r["code"] for r in report["review_required"]})
        for row in self.data["dialogue"]:
            row["kind"] = "旁白"
        self.assertFalse(self.errors(changed))

    def test_unquoted_speech_and_spoken_handle_stay_dialogue(self):
        source = self.source.replace("「靠近一点。」", "靠近一点。")
        self.assertFalse(g7_revision.compare(self.source, source)["differences"])
        self.assertFalse(self.errors(source))
        self.data["dialogue"][0]["text"] = "请联系@studio。"
        self.assertFalse(self.errors(source.replace("靠近一点。", "请联系@studio。", 1)))

    def test_performance_trigger_is_second_occurrence(self):
        lines = self.model.splitlines()
        lines[6], lines[7] = lines[7], lines[6]
        for value in ("\n".join(lines), self.model.replace("听完，", "摄影师第二次提醒还没开始，"),
                      self.model.replace("听完，", "6.5–10秒 ")):
            report = self.inspect(value)
            self.assertFalse(report["errors"])
            self.assertIn("performance_trigger_requires_review:shot-03:D02:左手接稳提带", report["review"])
        valid = self.model.replace("听完，", "7.5–10秒 ")
        self.assertFalse(self.inspect(valid)["review"])
        self.data.pop("performance_triggers")
        self.assertFalse(self.inspect("\n".join(lines))["review"])

    def test_source_timing_and_negated_action(self):
        source = self.source.replace("7.5–10秒", "6–10秒")
        self.assertIn("performance_trigger_requires_review", {r["code"] for r in self.check(source)["review_required"]})
        text = self.model.replace("女儿右手挽上母亲左臂。", "没有出现女儿右手挽上母亲左臂的动作。")
        self.assertIn("performance_cue_negation:shot-03:女儿右手挽上母亲左臂", self.inspect(text)["review"])

    def test_trigger_can_follow_a_spoken_event_without_microtiming(self):
        for cue, expected in (("等摄影师说完，", False), ("摄影师还没说完，", True), ("", True)):
            result = self.check(self.source.replace("7.5–10秒 女儿", cue + "女儿"))
            self.assertFalse(result["errors"])
            self.assertEqual("performance_trigger_requires_review" in
                             {r["code"] for r in result["review_required"]}, expected)

    def test_cut_time_cannot_disappear_or_move(self):
        for text in (self.model.replace("4–5.5秒，", ""),
                     self.model.replace("4–5.5秒，降至手部高度拍特写", "降至手部高度拍特写，4–5秒"),
                     self.model.replace("4–5.5秒", "约4–5秒")):
            self.assertIn("explicit_shot_time_required:02", self.inspect(text)["errors"])
        data, source, model = prompts.sample("E02-01")
        self.assertFalse(model_prompt.inspect_pair(data, source, model.replace("0–8秒，", ""))["errors"])

    def test_unbound_tag_in_both_versions(self):
        mapping = "摄影师音色参考：@audio10"
        self.source = self.source.replace("纯文字生成。", mapping)
        self.assertIn("asset_not_bound", self.errors(self.source))
        self.assertIn("model_asset_not_bound", self.inspect(mapping + "\n" + self.model)["errors"])

    def test_mixed_slots_and_exact_reference(self):
        self.data["assets"] = [
            dict(id="voice", kind="audio", upload_slot=1, owner="摄影师", reference="@audio1", mapping_status="CONFIRMED"),
            dict(id="photo", kind="character", upload_slot=2, owner="女儿", reference="@image1", mapping_status="CONFIRMED")]
        index = self.root / "index.json"
        direct.write(index, self.data["assets"])
        self.data["asset_index"] = dict(path=index.name, sha256=direct.digest(index))
        lines = ["摄影师音色参考：@audio1；音色", "女儿人物参考：@image1；服装"]
        valid = self.source.replace("纯文字生成。", "\n".join(lines))
        self.assertFalse(self.errors(valid))
        self.assertIn("asset_upload_order_changed", self.errors(self.source.replace("纯文字生成。", "\n".join(lines[::-1]))))
        self.assertIn("asset_identity_missing", self.errors(valid.replace("@audio1", "@audio10")))
        self.assertIn("asset_wrong_binding", self.errors(valid.replace("摄影师音色参考", "母亲音色参考")))
        self.assertIn("asset_kind_changed", self.errors(valid.replace("音色参考", "视频参考")))

        self.assertIn("asset_kind_changed", self.errors(valid.replace("音色参考", "道具参考")))
        for extra in ("母亲音色参考：@audio1", "摄影师人物参考：@image1"):
            model = "\n".join([*lines, extra, self.model])
            self.assertIn("model_asset_mapping_changed", model_prompt.inspect_pair(self.data, valid, model)["errors"])
        direct.write(index, [dict(self.data["assets"][0], mapping_status="OPEN"), self.data["assets"][1]])
        self.data["asset_index"]["sha256"] = direct.digest(index)
        self.assertIn("asset_index_binding_mismatch", self.errors(valid))

    def test_video_precheck_is_bound_to_the_actual_asset(self):
        self.data["assets"] = [dict(id="v", kind="video", owner="女儿", reference="@video1",
                                     upload_slot=1, mapping_status="CONFIRMED")]
        text = self.source.replace("纯文字生成。", "女儿视频参考：@video1")
        for row, expected in ((None, True), ("other", True), ("v", False)):
            self.data["reference_videos"] = [dict(id=row, burned_subtitles="ABSENT_VERIFIED")] if row else []
            issues = {i["code"] for i in self.check(text)["review_required"]}
            self.assertEqual("reference_video_subtitle_precheck_open" in issues, expected)

    def test_repeat_bridges_are_per_event(self):
        self.data.pop("performance_triggers", None)
        self.data["dialogue"][0]["time"] = [3, 4.5]
        self.data["dialogue"][1]["time"] = [5, 6.5]
        text = self.source.replace("1–2.5秒", "3–4.5秒").replace("6–7.5秒", "5–6.5秒")
        second = next(line for line in text.splitlines() if "5–6.5秒 摄影师台词" in line)
        text = text.replace(second + "\n", "").replace("镜03，5.5–12秒", second + "\n镜03，5.5–12秒")
        for bridge in ("跨切续声", "尾音跨切"):
            for cue, expected in (("清楚", "D02"), ("音量", "D01")):
                result = self.check(text.replace("画外，" + cue, f"画外，{bridge}，" + cue))
                self.assertFalse(result["errors"])
                self.assertEqual([i["id"] for i in result["review_required"]
                                  if i["code"] == "dialogue_cross_cut_bridge_unverified"], [expected])

    def test_quoted_or_negated_tail_is_not_a_bridge_instruction(self):
        for note in ("禁止尾音跨切", "尾音不跨切", "不保留尾音跨切", "低声"):
            line = f"1–4秒 甲台词（画外，{note}）：「尾音跨切。」"
            self.assertFalse(direct.declares_crosscut_voice_bridge("", {"speaker": "甲"},
                                                                    {"source_line": line}, False))

    def test_nonstandard_speech_and_invalid_timeline(self):
        for extra in ("8–9秒 母亲说：“好了。”", "8–9秒 女儿台词：「好了。」"):
            self.assertIn("model_unrecognized_speech", self.inspect(self.model + "\n" + extra)["errors"])
        self.assertIn("timeline_time_outside_clip", self.errors(self.source.replace("0–4秒 母亲", "0–14秒 母亲")))
        self.assertIn("timeline_time_outside_clip", self.errors(self.source.replace("1–2.5秒", "-1–2.5秒")))
        self.assertIn("dialogue_time_format_unresolved", self.errors(self.source.replace("1–2.5秒 摄影师", "摄影师")))
        self.assertIn("unapproved_numeric_fov", self.errors(self.source + "\n镜01，FOV 84°。"))
        self.assertIn("model_unapproved_numeric_fov", self.inspect(self.model + "\nFOV 84°")["errors"])
        self.assertIn("model_asset_not_bound", self.inspect(self.model + "\n参考@图像1")["errors"])
        self.assertIn("subtitle_policy_missing", self.errors(self.source + "\n添加对白字幕。"))
        self.assertIn("model_subtitle_policy_missing", self.inspect(self.model + "\n本段生成中文字幕。")["errors"])

    def test_negative_sound_lock_and_subtitles(self):
        self.assertIn("locked_fact_text_changed", self.errors(self.source.replace("无快门声", "")))
        self.assertIn("model_text_lock_changed:no_shutter", self.inspect(self.model.replace("无快门声", ""))["errors"])
        change = ("无对白字幕、无额外叠字、无人名条", "无对白字幕，添加额外叠字和人名条")
        self.assertIn("subtitle_policy_missing", self.errors(self.source.replace(*change)))
        self.assertIn("model_subtitle_policy_missing", self.inspect(self.model.replace(*change))["errors"])

    def test_source_line_range_and_warning_preservation(self):
        self.data["source_files"][0]["line_range"] = [1, 999]
        self.assertIn("invalid_source_line_range", self.check(self.source)["errors"][0]["detail"])
        del self.data["source_files"][0]["line_range"]
        self.check(self.source.replace(self.source.splitlines()[23] + "\n", ""))
        output = io.StringIO()
        with patch.object(sys, "argv", ["model_prompt", str(self.manifest), str(ROOT / "examples/E04-01/model_prompt.txt")]), redirect_stdout(output):
            self.assertEqual(model_prompt.main(), 0)
        self.assertIn("offscreen_dialogue_visual_context_requires_review",
                      {r["code"] for r in json.loads(output.getvalue())["source_review"]})

    def test_reexport_verifies_every_frozen_component(self):
        case = prompts.ModelPromptTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        result = case.freeze(case.text)
        run = Path(result["model_delivery"]["draft_path"]).parent
        args = SimpleNamespace(registry=case.registry, clip=None, episode="E04")
        for name in (*runtime.FROZEN_FILES, "SHA256SUMS.json"):
            target = run / name
            original = target.read_bytes()
            if name == "g7_input_manual.txt":
                target.write_bytes(original.replace("挽上".encode(), "推开".encode()))
            else:
                target.rename(run / ("backup-" + name))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "frozen"):
                runtime.export_episode_review_package(args, None, None, None, None)
            target.write_bytes(original)
        self.assertTrue(runtime.export_episode_review_package(args, None, None, None, None)["path"])


class RevisionTests(unittest.TestCase):
    def setUp(self):
        fixture = external.ExternalResponseTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.freeze()
        self.root = fixture.root
        self.full = fixture.aggregate
        self.finding = dict(clip_id="E01-01", revision="R1", issue_id="G7-I-1", review_level="SCOPED_G7",
                            candidate_excerpt="室内底噪")
        direct.write(fixture.report, {"findings": [self.finding]})
        candidates = self.root / "edits"
        candidates.mkdir()
        self.path = candidates / "E01-01.txt"
        self.source = (self.root / "final.txt").read_text(encoding="utf-8")
        self.path.write_bytes((self.root / "final.txt").read_bytes())
        self.args = SimpleNamespace(package=fixture.package, response=fixture.report, candidates=candidates,
                                    dispositions=self.root / "decisions.json", revision="R2", scope=None,
                                    impact_clip=[], evidence=[], output_dir=self.root / "R2")
        self.decide("G7-I-1")

    def decide(self, key):
        direct.write(self.args.dispositions, [dict(clip_id="E01-01", issue_id=key, status="OPEN", disposition="核对声音")])

    def assemble(self):
        return Path(g7_assemble.assemble_revision(self.args)["zip"])

    def test_voice_and_required_columns_cannot_drift(self):
        for text, code in ((self.source.replace("清亮的青年女声", "浑厚的中年男声"), "locked dialogue"),
                           (self.source.split("【正向锁定】")[0], "required_sections_changed"),
                           (self.source.replace("低声、画内", "低声、画外"), "dialogue_contract_changed")):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                self.assemble()
        self.assertFalse(any(self.args.output_dir.glob("*.zip")))

    def test_stable_local_id_round_trip(self):
        del self.finding["issue_id"]
        direct.write(self.args.response, {"findings": [self.finding]})
        def local():
            idx = g7_revision.prepare(self.args.package, self.args.response)
            return idx["findings"][0]["finding"]["issue_id"]
        key = local()
        self.assertEqual(key, local())
        self.assertTrue(key.startswith("G7-I-LOCAL-"))
        self.decide(key)
        self.assertTrue(self.assemble().is_file())
        self.assertNotIn("issue_id", direct.load(self.args.response)["findings"][0])

    def test_full_revision_retains_shot_checks_for_two_rounds(self):
        self.args.scope = "FULL_G7"
        for rev in ["R2", "R3"]:
            self.args.revision = rev
            self.args.output_dir = self.root / rev
            package = self.assemble()
            self.full["zip_sha256"] = direct.digest(package)
            report = self.full["reviews"][0]
            report["revision"] = rev
            direct.write(self.args.response, self.full)
            self.assertEqual(g7_revision.prepare(package, self.args.response)["report_validation"], "FULL_CROSS_CHECKED")
            window = report["response"]["shot_checks"][0]["time_window_s"]
            window[1] = 125
            direct.write(self.args.response, self.full)
            with self.assertRaisesRegex(ValueError, "time"):
                g7_revision.prepare(package, self.args.response)
            window[1] = 5
            self.args.package = package
            self.finding["revision"] = rev
            direct.write(self.args.response, {"findings": [self.finding]})

    def test_spec_rejects_changed_scope_even_with_recomputed_checksum(self):
        self.finding["review_level"] = "FULL_G7"
        direct.write(self.args.response, {"findings": [self.finding]})
        index = g7_revision.prepare(self.args.package, self.args.response)
        index["findings"][0]["finding"]["review_level"] = "SCOPED_G7"
        tree = self.root / "delivery"
        (tree / "执行词").mkdir(parents=True)
        (tree / "执行词/E01-01.txt").write_text(self.source, encoding="utf-8")
        (tree / "g7_input_manual.txt").write_text(self.source, encoding="utf-8")
        (tree / "parent.zip").write_bytes(self.args.package.read_bytes())
        for error in ("stale review index", "original report"):
            with self.assertRaisesRegex(ValueError, error):
                g7_revision.revision_spec(tree, index, "R2", self.root / "new.json", response=self.args.response)
            index["index_sha256"] = g7_revision.index_digest(index)

        saved = self.root / "index.json"
        direct.write(saved, index)
        with self.assertRaisesRegex(ValueError, "conflicts with frozen report"):
            g7_revision.prepare(self.args.package, self.args.response, saved)

    def test_manual_spec_rechecks_baseline_and_freezes_generated_inputs(self):
        root = self.root / "delivery"
        candidate = root / "执行词/E01-01.txt"
        candidate.parent.mkdir(parents=True)
        manual = root / "g7_input_manual.txt"
        index = g7_revision.prepare(self.args.package, self.args.response)
        dest = self.root / "spec/package.json"

        def build(text):
            candidate.write_text(text, encoding="utf-8")
            manual.write_text(text, encoding="utf-8")
            return g7_revision.revision_spec(root, index, "R2", dest, response=self.args.response)

        with self.assertRaisesRegex(ValueError, "indexed baseline ZIP"):
            build(self.source)
        (root / "baseline.zip").write_bytes(self.args.package.read_bytes())
        with self.assertRaisesRegex(ValueError, "required_sections_changed"):
            build(self.source.split("【正向锁定】")[0])
        spec = build(self.source)
        direct.write(dest, spec)
        package = Path(g7_revision.g7_review_pack.export(dest)["zip"])
        response = dict(issue_checks=[dict(issue_id="G7-I-1", decision="OPEN", rationale="待回片",
                                          evidence_refs=["CANDIDATE-FINAL#L1"])],
                        external_gates=[], findings=[])
        direct.write(self.args.response, dict(zip_sha256=direct.digest(package), review_scope="SCOPED_G7", reviews=[dict(
            clip_id="E01-01", revision="R2", candidate_sha256=direct.digest(candidate), response=response)]))
        self.assertEqual(g7_revision.prepare(package, self.args.response)["report_validation"],
                         "SCOPED_SCHEMA_AND_BINDINGS")
        manual.write_text("更改审核输入", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "frozen_input_changed"):
            g7_revision.g7_review_pack.export(dest)

    def test_chinese_gate_evidence_id_survives_repack_and_scoped_review(self):
        proof = self.root / "capture.md"
        proof.write_text("入口核对记录", encoding="utf-8")
        self.args.gate_evidence = [["E01-01", "入口截图", "generation_entry_capture", str(proof)]]
        package = self.assemble()
        gate = deepcopy(self.full["reviews"][0]["response"]["external_gates"][1])
        gate.update(status="PASS", evidence_refs=["入口截图#L1"])
        check = dict(issue_id="G7-I-1", decision="OPEN", rationale="等待回片", evidence_refs=["CANDIDATE-FINAL#L1"])
        response = dict(issue_checks=[check], external_gates=[gate], findings=[])
        report = dict(zip_sha256=direct.digest(package), review_scope="SCOPED_G7", reviews=[
            dict(clip_id="E01-01", revision="R2", candidate_sha256=direct.digest(self.path), response=response)])
        direct.write(self.args.response, report)
        self.assertEqual(g7_revision.prepare(package, self.args.response)["report_validation"],
                         "SCOPED_SCHEMA_AND_BINDINGS")
        gate["evidence_refs"] = ["入口截图#L2"]
        direct.write(self.args.response, report)
        with self.assertRaisesRegex(ValueError, "out_of_range"):
            g7_revision.prepare(package, self.args.response)

    def test_scoped_evidence_and_outstanding_failures(self):
        proof = self.root / "capture.md"
        proof.write_text("测试用入口核对记录", encoding="utf-8")
        self.args.gate_evidence = [["E01-01", "ENTRY", "generation_entry_capture", str(proof)]]
        package = self.assemble()
        check = dict(issue_id="G7-I-1", decision="OPEN", rationale="等待回片", evidence_refs=["CANDIDATE-FINAL#L1"])
        gate = deepcopy(self.full["reviews"][0]["response"]["external_gates"][1])
        gate.update(status="PASS", evidence_refs=["ENTRY#L1"])
        response = dict(issue_checks=[check], external_gates=[gate], findings=[])
        report = dict(zip_sha256=direct.digest(package), review_scope="SCOPED_G7", reviews=[dict(clip_id="E01-01", revision="R2",
                      candidate_sha256=direct.digest(self.path), response=response)])
        def prepare():
            direct.write(self.args.response, report)
            return g7_revision.prepare(package, self.args.response)["report_validation"]
        self.assertEqual(prepare(), "SCOPED_SCHEMA_AND_BINDINGS")
        report["findings"] = [dict(self.finding, revision="R2", review_level="FULL_G7")]
        with self.assertRaisesRegex(ValueError, "invalid G7 response"):
            prepare()
        del report["findings"]
        for ref, code in (("NONEXISTENT-ID#L1", "unresolved"), ("ENTRY#L2", "out_of_range"),
                          ("CANDIDATE-FINAL#L1", "without_required_evidence")):
            gate["evidence_refs"] = [ref]
            with self.assertRaisesRegex(ValueError, code):
                prepare()
        gate.update(status="FAIL", evidence_refs=["ENTRY#L1"])
        with self.assertRaisesRegex(ValueError, "gate_without_issue"):
            prepare()
        gate["status"] = "PASS"
        check["decision"] = "FAIL"
        with self.assertRaisesRegex(ValueError, "failed_check_without_issue"):
            prepare()
        line = next(n for n, s in enumerate(self.source.splitlines(), 1) if "室内底噪" in s)
        response["findings"].append(dict(
            self.finding, revision="R2", severity="ERROR", domain_ids=["G7-08"], shot_id="shot-01",
            time_window_s=[0, 5], section="声音", candidate_locator=f"L{line}",
            rule_refs=["seedance-unified#L1"], source_refs=["SOURCE-01#L1"],
            message="还需核对室内底噪", minimum_fix_target="按源材料核对", allowed_scope="本镜声音",
            related_impact=["对白清晰度"], regression_checks=["保留固定音色"], status="OPEN"))
        self.assertEqual(prepare(), "SCOPED_SCHEMA_AND_BINDINGS")
        groups = g7_revision.issue_groups(g7_revision.prepare(package, self.args.response))
        self.assertEqual(groups["E01-01"][0]["issue_id"], "G7-I-1")
        check["decision"] = "PASS"
        with self.assertRaisesRegex(ValueError, "pass_conflicts"):
            prepare()
        response["findings"].clear()
        check.update(decision="PASS", evidence_refs=["UNKNOWN#L1"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            prepare()
