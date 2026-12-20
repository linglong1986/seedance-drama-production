"""DIRECT performance checks are textual evidence, never a verdict on actual footage."""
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
import g7_revision
from direct_dialogue import align_split_dialogue, dialogue_records
from direct_performance import delivery_review, performance_diagnostics

SAMPLE = ROOT / "examples/E02-01"
TIMELINE = "【动作与对白时间轴】\n镜01，0–4秒\n"
ACTION = "speaker_action_window_requires_review"
DELIVERY = "delivery_only_position_requires_review"
OFFSCREEN = "offscreen_dialogue_visual_context_requires_review"


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "manifest.json"
        self.data = direct.load(SAMPLE / "manifest.json")
        self.prompt = (SAMPLE / self.data["final"]).read_text(encoding="utf-8")
        self.final = self.root / "candidate.txt"
        self.data["final"] = self.final.name
        for item in self.data["source_files"]:
            (self.root / item["path"]).write_bytes((SAMPLE / item["path"]).read_bytes())
        self.registry = self.root / "registry.sqlite"

    def register(self):
        direct.write(self.manifest, self.data)
        return direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[self.manifest],
                                               episode_complete=True, registry=self.registry))

    def test_examples_and_older_contracts(self):
        for folder in ("E02-01", "E01-01"):
            result = direct.check(ROOT / "examples" / folder / "manifest.json")
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["decision"], "REVIEW_REQUIRED")
            self.assertFalse(result["production_release"])
            codes = [r["code"] for r in result["review_required"]]
            self.assertEqual(codes.count("external_gate_open"), 8)
            self.assertNotIn(ACTION, codes)
            self.assertNotIn(DELIVERY, codes)
        self.assertIn(self.data["version"], direct.SUPPORTED_MANIFEST_VERSIONS)
        for version in ("v9.6-DIRECT", "v9.7-DIRECT", "v9.8-DIRECT", direct.VERSION):
            with self.assertRaisesRegex(ValueError, "core_rule_requires_full_text"):
                runtime.rule_plan(dict(version=version, rule_refs=[dict(id="acting-core", line_range=[1, 1])]))
        self.assertIn("v9.5.3-DIRECT", direct.SUPPORTED_MANIFEST_VERSIONS)

    def test_previous_direct_version_still_checks_a_bound_candidate(self):
        self.data["version"] = "v9.8-DIRECT"
        direct.write(self.manifest, self.data)
        self.final.write_text(self.prompt, encoding="utf-8")
        self.assertEqual(direct.check(self.manifest)["errors"], [])

    def test_speech_only_not_hidden_by_acting_summary(self):
        direct.write(self.manifest, self.data)
        prompt = "\n".join(row for row in self.prompt.splitlines()
                           if not row.startswith(("0–4秒 ", "4–6秒 ", "6–8秒 ")))
        self.final.write_text(prompt.replace("画内，短促，尾音微扬", "画内"), encoding="utf-8")
        result = direct.check(self.manifest)
        self.assertEqual(result["errors"], [])
        self.assertFalse(result["production_release"])
        warnings = result["review_required"]
        self.assertEqual([w["speaker"] for w in warnings if w["code"] == ACTION], ["周远", "林夏"])
        voice, = [w for w in warnings if w["code"] == DELIVERY]
        self.assertEqual(voice["shot"], "01")
        self.assertEqual(voice["time"], [5, 6])
        self.assertIn("林夏台词", prompt.splitlines()[voice["line"] - 1])

    def test_quote_delivery_and_camera_do_not_count_as_action_rows(self):
        text = TIMELINE + '0–4秒 镜头推近。\n1–2秒 周远台词（画内，周远声音低）：「周远往前走。」'
        self.assertEqual([r["code"] for r in performance_diagnostics(text)], [ACTION])

    def test_same_shot_positive_overlap_required_for_textual_link(self):
        text = (TIMELINE + "0–1秒 甲走来。\n1–2秒 甲台词（画内，轻声）：「走吗？」\n"
                "2–4秒 甲靠墙等。\n镜02，4–6秒\n4–6秒 甲站住。")
        self.assertEqual([r["code"] for r in performance_diagnostics(text)], [ACTION])
        self.assertEqual(performance_diagnostics(text.replace("0–1秒", "0–1.5秒")), [])
        self.assertEqual(len(performance_diagnostics(text.replace("4–6秒 甲站住", "1–2秒 甲站住"))), 1)

    def test_ordinary_actions_use_the_shot_but_not_another_shot_or_audio_lock(self):
        speech = "1–2秒 许卫东台词（画内，压低声音）：「别动。」"
        action = "许卫东放下两只编织袋，朝车窗走近两步。等王秀兰说完，他皱眉低声制止。"
        self.assertFalse(performance_diagnostics(TIMELINE + action + "\n" + speech))
        other = TIMELINE + speech + "\n镜02，4–6秒\n" + action
        self.assertEqual([r["code"] for r in performance_diagnostics(other)], [ACTION])
        off = TIMELINE + action + "\n" + speech.replace("画内", "画外")
        self.assertEqual([r["code"] for r in performance_diagnostics(off)], [OFFSCREEN])
        direct.write(self.manifest, self.data)
        draft = self.prompt.replace("0–4秒 林夏", "林夏").replace("4–6秒 林夏", "林夏")
        self.final.write_text(draft, encoding="utf-8")
        checked = direct.check(self.manifest)
        self.assertFalse(checked["errors"])
        self.assertNotIn(ACTION, [r["code"] for r in checked["review_required"]])
        self.final.write_text(draft.replace("2–4秒 周远台词", "3–4秒 周远台词"), encoding="utf-8")
        self.assertIn("locked_dialogue_endpoints_changed", {r["code"] for r in direct.check(self.manifest)["errors"]})

    def test_held_reaction_silent_inner_voice_and_offscreen(self):
        text = TIMELINE + "0–4秒 甲守着门口，等乙先让路。\n"
        self.assertFalse(performance_diagnostics(text + "2–3秒 甲台词（画内，压低嗓音）：「借过。」"))
        for row in ("", "乙台词（画外，轻声）", "乙旁白（画外）", "乙心声（画内，闭唇）"):
            self.assertFalse(performance_diagnostics(text + (f"1–3秒 {row}：「好。」" if row else "")))

    def test_delivery_labels_and_offscreen_position_without_direction(self):
        action = TIMELINE + "0–4秒 甲等着乙回答。\n"
        for cue in ("画外", "画内", "画内，焦急地", "冷淡地、画外", "画外，平静，压低尾音"):
            with self.subTest(cue=cue):
                issues = performance_diagnostics(action + f"1–3秒 甲台词（{cue}）：「好。」")
                expected = [] if "尾音" in cue else [
                    DELIVERY if len(cue) == 2 else "delivery_only_emotion_requires_review"]
                self.assertEqual([d["code"] for d in issues], expected)

    def test_event_cue_survives_in_approved_source_not_just_matching_copies(self):
        direct.write(self.manifest, self.data)
        self.final.write_text(self.prompt.replace("见林夏停步尾音放轻", "见林夏停步尾音加重"), encoding="utf-8")
        result = direct.check(self.manifest)
        self.assertFalse(result["errors"])
        issue, = [w for w in result["review_required"] if w["code"] == "delivery_cue_missing"]
        self.assertEqual((issue["speaker"], issue["id"]), ("周远", "D01"))

    def test_same_words_do_not_borrow_the_other_delivery(self):
        folder = ROOT / "examples/E04-01"
        data = direct.load(folder / "manifest.json")
        for item in data["source_files"]:
            item["path"] = str(folder / item["path"])
        data["final"] = self.final.name
        direct.write(self.manifest, data)
        text = (folder / "execution.txt").read_text(encoding="utf-8")
        self.final.write_text(text.replace("音量放轻，后两个字放缓", "清楚地送出前两个字，干脆收住"), encoding="utf-8")
        issues = direct.check(self.manifest)["review_required"]
        self.assertEqual([w["id"] for w in issues if w["code"] == "delivery_cue_missing"], ["D02"])

    def test_target_read_duration_and_split_delivery(self):
        lock = dict(id="D01", speaker="甲", text="好。走吧。", read_aloud_s=0.3, delivery_cue="短收")
        text = ("12.6–12.9秒 甲台词（画内，轻声）：「好。」\n"
                "12.6–12.9秒 甲台词（画内，短收）：「走吧。」")
        row, = align_split_dialogue([lock], dialogue_records(text))
        self.assertEqual(row["fragments"], ["好。", "走吧。"])
        self.assertFalse(list(delivery_review([lock], [row])))
        for value, expected in [(0.31, "read_aloud_exceeds_window"), (False, "invalid_read_aloud_s"),
                                ("", "invalid_read_aloud_s"), (float("inf"), "invalid_read_aloud_s")]:
            issue, = delivery_review([{**lock, "read_aloud_s": value}], [row])
            self.assertEqual(issue["code"], expected)
        self.assertFalse(list(delivery_review([dict(id="D01", speaker="甲", text=lock["text"])], [row])))

    def test_split_line_second_delivery_checked_in_direct_run(self):
        self.data["dialogue"][0]["delivery_cue"] = "尾音放轻"
        direct.write(self.manifest, self.data)
        split = self.prompt.replace("起声急，见林夏停步尾音放轻）：「你真的要走？",
                                    "起声急）：「你真的」\n2–4秒 周远台词（画内，见林夏停步尾音放轻）：「要走？")
        self.assertNotEqual(split, self.prompt)
        for cue, expected in [("尾音放轻", []), ("尾音加重", ["delivery_cue_missing"]),
                              ("不要尾音放轻", ["delivery_cue_negation"])]:
            self.final.write_text(split.replace("尾音放轻", cue), encoding="utf-8")
            report = direct.check(self.manifest)
            self.assertFalse(report["errors"])
            self.assertEqual([w["code"] for w in report["review_required"]
                              if w["code"].startswith("delivery_cue_")], expected)

    def test_offscreen_dialogue_needs_concurrent_text_but_no_speaker_on_camera(self):
        row = "1–3秒 乙台词（轻声，画外）：「好。」"
        issue, = performance_diagnostics(TIMELINE + row)
        self.assertEqual(issue, dict(code=OFFSCREEN, line=3, speaker="乙", shot="01", time=[1, 3]))
        for cue in ("甲听见后仍等着。", "纸条压在杯底。", "走廊依旧空着。"):
            self.assertFalse(performance_diagnostics(TIMELINE + "0–4秒 " + cue + "\n" + row))
        for cue in ("0–1秒 甲回头。", "1–3秒 「一句话」", "2–2秒 门响。", "1–3秒", "1–3秒 丙心声（画外）：「好。」"):
            text = TIMELINE + cue + "\n" + row + "\n镜02，4–6秒\n1–3秒 甲等着。"
            self.assertEqual([w["code"] for w in performance_diagnostics(text)], [OFFSCREEN])

    def test_no_new_warning_for_narration_untimed_or_on_screen_start(self):
        for row in ("1–3秒 乙心声（画外）", "1–3秒 乙旁白（画外）", "乙台词（画外）",
                    "1–3秒 乙台词（画内起声、跨切后画外续声）"):
            warnings = performance_diagnostics(TIMELINE + row + "：「好。」")
            self.assertNotIn(OFFSCREEN, [w["code"] for w in warnings])

    def test_portrait_two_identical_lines_keep_distinct_windows_and_nonblocking_review(self):
        folder = ROOT / "examples/E04-01"
        data = direct.load(folder / "manifest.json")
        self.assertEqual(data["version"], direct.VERSION)
        self.assertEqual([d["time"] for d in data["dialogue"]], [[1, 2.5], [6, 7.5]])
        prompt = (folder / data["final"]).read_text(encoding="utf-8")
        self.assertEqual(prompt.count("「靠近一点。」"), 2)
        self.assertFalse(performance_diagnostics(prompt))
        for item in data["source_files"]:
            (self.root / item["path"]).write_bytes((folder / item["path"]).read_bytes())
        direct.write(self.manifest, data)
        for remove in (False, True):
            candidate = "\n".join(row for row in prompt.splitlines() if not (remove and row.startswith("5.5–7.5秒 ")))
            (self.root / data["final"]).write_text(candidate, encoding="utf-8")
            result = direct.check(self.manifest)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["decision"], "REVIEW_REQUIRED")
            hits = [w["time"] for w in result["review_required"] if w["code"] == OFFSCREEN]
            self.assertEqual(hits, [[6, 7.5]] if remove else [])

    def test_delivery_and_body_edits_separate_from_locked_speech(self):
        for cue in ("画内", "低声、画内", "画内，起声轻缓，尾音加重"):
            revised = self.prompt.replace("画内，短促，尾音微扬", cue)
            result = g7_revision.compare(self.prompt, revised)
            self.assertEqual(result["differences"], [])
            self.assertEqual(set(result["performance_changes"]), {"delivery"})
            self.assertIn(cue, "".join(result["performance_changes"]["delivery"]))
        revised = self.prompt.replace("侧身要过去", "站着不动").replace("用脚步催周远让路", "等周远让路")
        changes = g7_revision.compare(self.prompt, revised)
        self.assertEqual(set(changes["performance_changes"]), {"timeline_context", "acting_tasks"})
        self.assertEqual(changes["differences"], [])
        self.assertTrue(g7_revision.compare(self.prompt, revised.replace("不然呢？", "不然？"))["differences"])
        self.assertFalse(g7_revision.compare(self.prompt, self.prompt)["performance_changes"])

    def test_split_delivery_and_silent_revision(self):
        before = TIMELINE + "1–3秒 甲台词（画内，轻声）：「好。那走吧。」"
        after = TIMELINE + "1–3秒 甲台词（画内，轻声）：「好。」\n1–3秒 甲台词（画内，放缓）：「那走吧。」"
        change = g7_revision.compare(before, after)
        self.assertEqual(change["differences"], [])
        self.assertIn("放缓", "".join(change["performance_changes"]["delivery"]))
        silent = g7_revision.compare(TIMELINE + "甲走来。", TIMELINE + "甲退开。", allow_silent=True)
        self.assertEqual(set(silent["performance_changes"]), {"timeline_context"})

    def test_tampered_acting_plan(self):
        direct.write(self.manifest, self.data)
        self.final.write_text(self.prompt, encoding="utf-8")
        (self.root / "acting-plan.md").write_text("改动", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "bound_source_or_rule_changed"):
            runtime.read_bound(self.root, self.data["source_files"][1])
        self.assertIn("source_or_protection_hash_changed", {r["code"] for r in direct.check(self.manifest)["errors"]})

    def test_bound_plan_reaches_creation_and_real_export_design_note_does_not(self):
        self.data["design"] = {"note": "未绑定指令标记"}
        self.data["source_files"][1]["purpose"] = "门口的身体行动"
        warning, = self.register()["review_required"]
        self.assertEqual(warning["code"], "design_field_excluded_verify_bound_sources")
        args = SimpleNamespace(registry=self.registry, clip="E02-01", revision="R1",
                               parallel=1, timeout=1, codex="unused")
        output = json.dumps(dict(execution_prompt=self.prompt, postproduction_notes=""))
        with patch.object(runtime, "launch", return_value=(output, {"context_id": "test"}, self.root / "test")) as launch:
            result = runtime.run_direct(args)
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        creation = launch.call_args.args[2]
        self.assertIn("排一次无声的戏", creation)
        self.assertIn("先把戏演一遍", creation)
        self.assertNotIn("未绑定指令标记", creation)
        sources = json.loads(creation.split("本段源依据及直接接缝\n")[1].split("\n本次适用的静态专业规则")[0])
        self.assertEqual(sources[1]["kind"], "acting_plan")
        self.assertEqual(sources[1]["purpose"], "门口的身体行动")
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            self.assertIsNone(archive.testzip())
            plan, = [p for p in archive.namelist() if "/表演依据/" in p]
            self.assertEqual(archive.read(plan), (self.root / "acting-plan.md").read_bytes())
            manual = archive.read("g7_input_manual.txt").decode()
            self.assertIn("遮住台词", manual)
            self.assertIn("不要求逐动作计时", manual)
            self.assertIn("严格核对已批时窗和指定接戏点", manual)
            for packet in (manual, creation):
                self.assertIn("画幅边缘", packet)
                self.assertIn("画外对白", packet)
                self.assertIn("周远想让林夏自己停下来", packet)
                self.assertIn(sources[1]["sha256"], packet)
