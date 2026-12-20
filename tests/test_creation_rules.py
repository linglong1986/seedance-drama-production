"""Creation uses a scene-specific view, G7 and the verifier use the original bindings."""
import copy
import hashlib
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
import model_prompt
from creation_rules import REVIEWED_RULESET, select_rules


class CreationRulesTests(unittest.TestCase):
    def setUp(self):
        self.rules = runtime.rule_plan({})
        self.digest = runtime.ruleset_digest(runtime.rule_bindings(self.rules))
        self.assertEqual(self.digest, REVIEWED_RULESET, "Review creation excerpts for the new rule texts")
        self.data = dict(version=direct.VERSION, dialogue=[], assets=[])

    def test_silent_scene_keeps_action_sound_and_framing_without_inventing_speech(self):
        original = copy.deepcopy(self.rules)
        sources = [dict(content="隔壁有人喊了一声。镜头只拍她停手。", kind="locked_script")]
        record = {}
        prompt = runtime.creation_prompt(self.data, sources, self.rules, audit=record)
        self.assertEqual(record["omitted_groups"], ["other_stages", "speech", "media"])
        self.assertLess(record["sent_chars"], record["source_chars"] * 0.8)
        self.assertEqual(original, self.rules)
        for cue in ("隔壁有人喊了一声", "无台词段同样追踪行动", "## 人物在维持什么", "动作声",
                    "前段末镜落幅与后段首镜起幅必须换景别", "锁稿要求发声时报告清单冲突",
                    "核对可见面", "微表情", "听者反应", "景别、构图与摄影机"):
            self.assertIn(cue, prompt)
        for cue in ("再把台词放回动作中", "## 先定声音身份", "read_aloud_s", "delivery_cue", "太像了。", "## 外审结果修订",
                    "### B. ASSET_GENERATION", "许宁音色参考：@audio1"):
            self.assertNotIn(cue, prompt)
        sent = json.loads(prompt.split("本次适用的静态专业规则\n")[1])
        self.assertEqual([r["id"] for r in sent], [r["id"] for r in original])
        for row, source in zip(sent, original):
            evidence = record["excerpts"][row["id"]]
            self.assertEqual(hashlib.sha256(row["content"].encode()).hexdigest(), evidence["sent_sha256"])
            lines = source["content"].splitlines(keepends=True)
            for first, last in reversed(evidence["omitted_lines"]):
                self.assertTrue(1 <= first <= last <= len(lines))
                del lines[first-1:last]
            self.assertEqual(row["content"], "".join(lines))

    def test_all_spoken_events_keep_delivery(self):
        for kind, position in (("台词", "画内"), ("台词", "画外"), ("旁白", "画外"), ("心声", "画外")):
            with self.subTest(kind=kind, position=position):
                data = dict(self.data, dialogue=[dict(kind=kind, screen_position=position, text="好。")])
                record = {}
                packet = runtime.creation_prompt(data, [], self.rules, audit=record)
                self.assertEqual(record["omitted_groups"], ["other_stages", "media"])
                for cue in ("九件事", "## 先定声音身份", "delivery_cue", "read_aloud_s",
                            "按句意选择说法", "画外", "纯听者不列", "批准的重复句"):
                    self.assertIn(cue, packet)

    def test_media_and_speech_are_independent(self):
        for extra in ({"asset_index": {"path": "assets.json"}}, {"assets": [{"reference": "@audio1"}]},
                      {"source_files": [{"kind": "asset_mapping"}]}):
            data = {**self.data, **extra}
            record = {}
            packet = runtime.creation_prompt(data, [], self.rules, audit=record)
            self.assertEqual(record["omitted_groups"], ["other_stages", "speech"])
            self.assertIn("许宁音色参考：@audio1", packet)
            self.assertIn("使用参考视频时核对原片字幕", packet)
            guide = model_prompt.guide_text(omitted_groups=record["omitted_groups"])
            self.assertNotIn("Voice continuity (2.5)", guide)
            self.assertIn("Bind the references", guide)
            self.assertIn("Acting and micro-", guide)

    def test_auto_example_packets_trim_rules_without_trimming_any_project_source(self):
        examples = ROOT / "examples"
        manifests = [*examples.glob("*/manifest.json"), *examples.glob("E03/E03-??.json")]
        self.assertGreaterEqual(len(manifests), 6)
        for path in manifests:
            with self.subTest(clip=path.parent.name, file=path.name):
                data = dict(direct.load(path), creation_rule_mode="auto")
                sources = [runtime.read_bound(path.parent, item) for item in data["source_files"]]
                audit = {}
                packet = runtime.creation_prompt(data, sources, self.rules, audit=audit)
                contract, rest = packet.split("\n轻量锁稿合同\n")[1].split("\n本段源依据及直接接缝\n")
                raw, rules = rest.split("\n本次适用的静态专业规则\n")
                self.assertEqual(json.loads(contract), runtime.clip_contract(data))
                self.assertEqual(json.loads(raw), sources)
                self.assertEqual(audit["sent_chars"], sum(len(r["content"]) for r in json.loads(rules)))
                self.assertEqual(audit["sent_chars"], select_rules(data, self.rules, self.digest)[1]["sent_chars"])
                current = direct.load(path)
                self.assertEqual(select_rules(current, self.rules, self.digest)[1]["sent_chars"],
                                 direct.check(path)["creation_rule_preview"]["sent_chars"])
                # Only a regression ceiling for the repository's text-only examples.
                if "media" in audit["omitted_groups"]:
                    self.assertLessEqual(audit["sent_chars"], 16000)
                for cue in ("声源", "逐字照录", "跨镜、跨 Clip", "情绪变化", "心声", "听者",
                            "切点", "重心", "取景上下沿", "起止和小数秒", "动作与发声分行"):
                    self.assertIn(cue, packet)
                self.assertEqual(packet.count("先定摄影机站点，再判断当前能看见的手机表面"), 1)

    def test_bound_plans_skip_only_setup_and_excerpts_replay(self):
        data = direct.load(ROOT / "examples/E03/E03-01.json")
        for partial in (True, False):
            for assets in ([], [{"kind": "audio", "reference": "@audio1"}]):
                for spoken in ([], data["dialogue"]):
                    files = [dict(s, line_range=[1, 2]) if partial and s["kind"] == "location_map"
                             else s for s in data["source_files"]]
                    spec = dict(data, source_files=files, dialogue=spoken, assets=assets, creation_rule_mode="auto")
                    rows, info = select_rules(spec, self.rules, self.digest)
                    self.assertEqual("location_map" in info["handoffs"], not partial)
                    self.assertIn("director_design", info["handoffs"])
                    for original, sent in zip(self.rules, rows):
                        evidence = info["excerpts"][sent["id"]]
                        lines = original["content"].splitlines(keepends=True)
                        for start, end in reversed(evidence["omitted_lines"]):
                            self.assertTrue(1 <= start <= end <= len(lines))
                            del lines[start-1:end]
                        self.assertEqual("".join(lines), sent["content"])
                        self.assertEqual(hashlib.sha256(sent["content"].encode()).hexdigest(),
                                         evidence["sent_sha256"])
                    body = "\n".join(r["content"] for r in rows)
                    self.assertEqual("文字图可以是短段落" in body, partial)
                    self.assertEqual("混合音频须给各角色" in body, bool(assets))
                    self.assertEqual("逐字照录 `voice_ref`" in body, bool(spoken))
                    for cue in ("不能擅改锁定方案", "未决条件", "遮挡物", "画外", "固定机位"):
                        self.assertIn(cue, body)

    def test_compact_only_changes_rule_excerpts_and_replays_them(self):
        path = ROOT / "examples/E03/E03-01.json"
        data = direct.load(path)
        sources = [runtime.read_bound(path.parent, item) for item in data["source_files"]]
        marker = "\n本次适用的静态专业规则\n"
        for dialogue in (data["dialogue"], []):
            spec = dict(data, dialogue=dialogue, creation_rule_mode="auto")
            original = runtime.creation_prompt(spec, sources, self.rules)
            audit = {}
            packet = runtime.creation_prompt(dict(spec, creation_rule_mode="compact"), sources,
                                             self.rules, audit=audit)
            self.assertEqual(packet.split(marker)[0], original.split(marker)[0])
            self.assertEqual(audit["mode"], "compact")
            self.assertLess(len(packet), len(original) - 3000)
            self.assertEqual("speech" in audit["omitted_groups"], not dialogue)
            self.assertEqual("逐字照录 `voice_ref`" in packet, bool(dialogue))
            for cue in ("实际占幅", "重心", "无台词段同样追踪行动", "每位非发声者", "手位",
                        "固定机位保持固定", "无对白字幕", "47° 或 29°", "未决条件"):
                self.assertIn(cue, packet)
            rows = json.loads(packet.split(marker)[1])
            self.assertEqual([r["id"] for r in rows], [r["id"] for r in self.rules])
            for rule, row in zip(self.rules, rows):
                lines = rule["content"].splitlines(keepends=True)
                info = audit["excerpts"][rule["id"]]
                for first, last in reversed(info["omitted_lines"]):
                    self.assertTrue(1 <= first <= last <= len(lines))
                    del lines[first - 1:last]
                self.assertEqual(row["content"], "".join(lines))
                self.assertEqual(hashlib.sha256(row["content"].encode()).hexdigest(), info["sent_sha256"])

    def test_timing_policy_applies_to_every_mode_and_silent_shots(self):
        data = direct.load(ROOT / "examples/E03/E03-01.json")
        for mode in ("auto", "compact", "series", "full"):
            for speech in ([], data["dialogue"]):
                spec = dict(data, creation_rule_mode=mode, dialogue=speech)
                audit = {}
                packet = runtime.creation_prompt(spec, [], self.rules, audit=audit)
                self.assertEqual(audit["mode"], mode)
                for phrase in ("按 1 秒估算", "共用镜头时段", "尾音跨切", "已批时窗和接戏点照录"):
                    self.assertIn(phrase, packet)
                self.assertNotIn("动作行写姓名和起止", packet)
                guide = model_prompt.guide_text(omitted_groups=audit["omitted_groups"])
                self.assertIn("短暂停顿", guide)
                self.assertIn("锁定小数不得取整", guide)

    def test_compact_fallback_uses_the_existing_views(self):
        data = direct.load(ROOT / "examples/E03/E03-01.json")
        files = data["source_files"]
        for extra, reason in [
            (dict(version="v9.8-DIRECT"), "legacy_manifest"),
            (dict(source_files=files[:3]), "incomplete_handoff"),
            (dict(source_files=files + [dict(files[3], line_range=[1, 2])]), "incomplete_handoff"),
            (dict(continuity={"previous_episode": {"clip_id": "E02-01"}}), "episode_handoff"),
            (dict(assets=[{"asset_type": "video"}]), "special_media_or_voice"),
            (dict(assets=[{"voice_bindings": []}]), "special_media_or_voice"),
            (dict(reference_videos=["A"]), "special_media_or_voice"),
            (dict(voice_exceptions=[{}]), "special_media_or_voice"),
        ]:
            with self.subTest(extra=extra):
                spec = {**data, **extra}
                auto, _ = select_rules(dict(spec, creation_rule_mode="auto"), self.rules, self.digest)
                view, audit = select_rules(dict(spec, creation_rule_mode="compact"), self.rules, self.digest)
                self.assertEqual((audit["mode"], audit["reason"]), ("auto", reason))
                self.assertEqual(view, auto)
        data["creation_rule_mode"] = "compact"
        for spec, digest in ((data, "changed"), (dict(data, rule_refs=[{"id": "acting-core"}]), self.digest)):
            view, audit = select_rules(spec, self.rules, digest)
            self.assertEqual((view, audit["mode"]), (self.rules, "full"))
        view, audit = select_rules(dict(data, assets=[{"kind": "image"}]), self.rules, self.digest)
        self.assertEqual(audit["mode"], "compact")
        self.assertNotIn("media", audit["omitted_groups"])
        self.assertIn("已绑定素材编号", "".join(r["content"] for r in view))

    def test_delivery_guide_keeps_locked_lines_and_falls_back_to_the_complete_method(self):
        short = model_prompt.guide_text(omitted_groups=["other_stages", "media"])
        full = model_prompt.guide_text()
        self.assertLess(len(short), 0.7 * len(full))
        for term in ("混合音频映射逐人照录", "动作时窗", "每人一条固定音色原文", "逐行原样复制",
                     "after_dialogue", "禁止按字数截断", "Voice continuity (2.5)", "micro-expressions"):
            self.assertIn(term, short)
        self.assertNotIn("## 表演核对示例", short)
        self.assertIn("## 表演核对示例", full)
        for guide in (short, full):
            for wording in ("Foreground / midground / background", "positions, orientation, gaze",
                            "Across internal cuts hold", "Left/right is from the camera"):
                self.assertIn(wording, guide)
            self.assertIn("一段可含多个镜头", guide)
            self.assertNotIn("sealed single-shot document", guide)
            self.assertNotIn("Both are required.", guide)
            self.assertNotIn("REBECCA", guide)
            self.assertNotIn("x 30%", guide)
        for changed in (full.replace("## 对照交付", "## 改名"), full.replace("## 表演核对示例", "## 改名"), full + "\n## 只整理最终措辞",
                        "## 表演核对示例\n## 只整理最终措辞\n"):
            self.assertEqual(model_prompt.delivery_sections(changed), changed)

    def test_full_fallback_and_unknown_mode(self):
        for data, digest, reason in [
            ({**self.data, "creation_rule_mode": "full"}, self.digest, "requested"),
            ({**self.data, "rule_refs": [{"id": "acting-core"}]}, self.digest, "explicit_rule_refs"),
            (self.data, "new", "unreviewed_ruleset"),
            ({"assets": []}, self.digest, "unknown_scene_inputs"),
            (dict(self.data, dialogue=None), self.digest, "unknown_scene_inputs"),
            (dict(self.data, performance_triggers=[{"after_dialogue": "D01"}]), self.digest, "unresolved_speech_triggers"),
        ]:
            rules, info = select_rules(data, self.rules, digest)
            self.assertEqual(rules, self.rules)
            self.assertEqual((info["mode"], info["reason"]), ("full", reason))
        with self.assertRaisesRegex(ValueError, "invalid_creation_rule_mode"):
            runtime.creation_prompt(dict(self.data, creation_rule_mode="partial"), [], self.rules)
        clipped = runtime.rule_plan(dict(version="v9.5.3-DIRECT",
                                         rule_refs=[dict(id="acting-core", line_range=[1, 7])]))
        self.assertEqual(select_rules(self.data, clipped, self.digest)[0], clipped)

    def test_run_freezes_silent_selection_but_exports_every_bound_rule(self):
        base = ROOT / "examples/E01-01"
        data = direct.load(base / "manifest.json")
        text = (base / data["final"]).read_text(encoding="utf-8")
        # Turn the response to a spoken request into a response to a look.
        text = "\n".join(line for line in text.splitlines() if "陈雨台词（" not in line
                         and not line.startswith("陈雨固定音色"))
        for old, new in (("陈雨开口", "陈雨抬眼"), ("听到", "看见"), ("说完后合唇", "没有接信"),
                         ("短促的提醒", "眼神"), ("听见提醒", "看见陈雨抬眼"), ("画内同期对白", "无人说话")):
            text = text.replace(old, new)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            source = path.parent / "locked.md"
            source.write_text("书店。陈雨抬眼，林夏停住推信封的手。五秒，无词。", encoding="utf-8")
            data.update(self.data, final="new.txt")
            data["source_files"][0]["sha256"] = direct.digest(source)
            direct.write(path, data)
            registry = path.with_suffix(".sqlite")
            direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[path],
                                            episode_complete=True, registry=registry))
            args = SimpleNamespace(registry=registry, clip=data["clip_id"], revision=data["revision"],
                                   parallel=1, timeout=1, codex="unused")
            authored = json.dumps(dict(execution_prompt=text, postproduction_notes=""))
            with patch.object(runtime, "launch", return_value=(authored, {"context_id": "test"}, source)) as launch:
                result = runtime.run_direct(args)
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
            packet = launch.call_args.args[2]
            self.assertNotIn("## 先定声音身份", packet)
            with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
                info = json.loads(archive.read("依据/E01-01/R1/loaded_bindings.json"))
                self.assertEqual(info["ruleset_sha256"], self.digest)
                self.assertEqual(info["creation_selection"]["input_chars"], len(packet))
                self.assertIn("speech", info["creation_selection"]["omitted_groups"])
                for row in self.rules:
                    self.assertEqual(archive.read(row["binding_path"]), Path(row["path"]).read_bytes())
            check = direct.check(path)
            self.assertEqual(check["creation_rule_preview"]["sent_chars"], result["creation_rules"]["sent_chars"])
