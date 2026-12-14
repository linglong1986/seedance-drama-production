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
