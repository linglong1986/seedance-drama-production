"""Exercise scene handoff and episode timing with local fixtures. No model call."""
import json
import shutil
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
from direct_dialogue import dialogue_records
from clip_framing import conflicting_plan, edge_sizes, framing_review
from episode_rhythm import episode_report, read_plan


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "examples/E03", self.root, dirs_exist_ok=True)
        self.paths = sorted(self.root.glob("E03-*.json"))
        self.plan = self.root / "beats.json"
        self.data = [direct.load(p) for p in self.paths]

    def bind_plan(self, index=0, path=None):
        path = path or self.plan
        item = next(r for r in self.data[index]["source_files"] if r["kind"] == "episode_beats")
        item.update(path=path.name, sha256=direct.digest(path))

    def bundle(self, index):
        data = self.data[index]
        path = self.root / data["final"]
        return dict(manifest_path=self.paths[index], manifest=data, final_path=path,
                    candidate_sha256=direct.digest(path), clip_id=data["clip_id"], revision=data["revision"])

    def report(self):
        return episode_report([self.bundle(1), self.bundle(0)])

    def test_example_uses_playback_order_not_manifest_order(self):
        for index, path in enumerate(self.paths):
            self.assertEqual(self.data[index]["version"], direct.VERSION)
            result = direct.check(path)
            self.assertEqual(result["errors"], [])
            self.assertFalse(result["production_release"])
            self.assertEqual(result["episode_beats"]["position"], index + 1)
        report = self.report()
        self.assertEqual(report["order"], ["E03-01", "E03-02"])
        self.assertEqual(report["status"], "LOCATED")
        self.assertEqual(report["duration_s"], 16)
        self.assertEqual([r["time_s"] for r in report["gaps"]], [[2, 12], [14, 16]])
        self.assertEqual([r["review_10s"] for r in report["gaps"]], [True, False])
        self.assertEqual(report["gaps"][0]["clips"], report["order"])
        self.assertNotIn("钥匙", self.bundle(0)["final_path"].read_text(encoding="utf-8"))

    def test_effective_opening_separate_from_first_sound(self):
        plan = direct.load(self.plan)
        for t in (12, 8, 14, False):
            direct.write(self.plan, dict(plan, effective_start=t))
            for i in (0, 1):
                self.bind_plan(i)
            if t != 12:
                with self.assertRaisesRegex(ValueError, "effective_start"):
                    self.report()
                continue
            report = self.report()
            item = report["opening"]
            self.assertEqual(item["first_voice_seconds"], 0)
            self.assertEqual(item["review_range"], [12, 12])
            self.assertIn("原则上退修", item["attention"])
            self.assertEqual(item["effective_cues"][0]["clip_id"], "E03-02")
            self.assertEqual(report["gaps"][0]["time_s"], [2, 12])

    def test_cross_clip_thresholds_and_cross_shot_coverage(self):
        for stop, seconds, flags in [(6.001, 2.999, (False, False)), (6, 3, (True, False)),
                                     (4, 5, (True, False)), (3.999, 5.001, (True, True))]:
            with self.subTest(seconds=seconds):
                for i, (start, end) in enumerate([(0, stop), (1, 8)]):
                    self.data[i]["dialogue"] = [dict(speaker="姚宁", text="先别动。", time=[0, 8])]
                    text = ("【动作与对白时间轴】\n镜01，0–2秒\n"
                            f"{start}–{end}秒 姚宁台词（画内）：「先别动。」\n镜02，2–8秒")
                    self.bundle(i)["final_path"].write_text(text, encoding="utf-8")
                report = self.report()
                gap, = report["gaps"]
                self.assertEqual(gap["clips"], report["order"])
                self.assertEqual(gap["seconds"], seconds)
                self.assertEqual((gap["review_3s"], gap["priority_over_5s"]), flags)
                self.assertEqual((report["review_count"], report["priority_count"]), flags)
                self.assertEqual(report["speech_coverage"][1]["shots"], [
                    {"shot_id": "01", "time_s": [9, 10]}, {"shot_id": "02", "time_s": [10, 16]}])

    def test_per_scene_candidates_need_a_map_and_ignore_punctuation(self):
        self.assertEqual(self.report()["zero_dialogue_review"]["status"], "OPEN")
        plan = direct.load(self.plan)
        for i, words in enumerate(["……", "今天就到这儿。"]):
            plan["clips"][i]["script_scene"] = f"3-{i+1}"
            self.data[i]["dialogue"] = [dict(speaker="罗姨", text=words, time=[0, 8])]
            text = f"【动作与对白时间轴】\n镜01，0–8秒\n0–2秒 罗姨心声（画外）：「{words}」"
            self.bundle(i)["final_path"].write_text(text, encoding="utf-8")
        for same in [False, True]:
            if same:
                plan["clips"][1]["script_scene"] = "3-1"
            direct.write(self.plan, plan)
            for i in (0, 1):
                self.bind_plan(i)
            report = self.report()
            scenes = report["zero_dialogue_review"]
            self.assertEqual(scenes["no_speech"], [] if same else ["3-1"])
            self.assertEqual(scenes["os_vo_only"], ["3-1" if same else "3-2"])
            self.assertEqual(report["opening"]["first_voice_seconds"], 8)
            self.assertEqual(report["gaps"][0]["time_s"], [0, 8])

    def test_join_uses_actual_end_shots_and_bound_order(self):
        join, = self.report()["framing_joins"]
        self.assertEqual(join["status"], "DIFFERENT_LABELS")
        self.assertEqual(join["out"], dict(clip_id="E03-01", shot_id="shot-01", size="中景"))
        self.assertEqual(join["in"], dict(clip_id="E03-02", shot_id="shot-01", size="近景"))
        second = self.bundle(1)["final_path"]
        original = second.read_text(encoding="utf-8")
        second.write_text(original.replace("台角近景", "台角中景"), encoding="utf-8")
        self.assertEqual(self.report()["framing_joins"][0]["status"], "SAME_SIZE")
        issues = direct.check(self.paths[1])["review_required"]
        self.assertIn("boundary_size_differs_from_plan", {i["code"] for i in issues})
        second.write_text(original.replace("台角近景", "台角清晰"), encoding="utf-8")
        self.assertEqual(self.report()["framing_joins"][0]["status"], "OPEN")
        self.assertEqual(direct.check(self.paths[1])["framing"]["last"]["size"], "中景")

    def test_moving_shot_compares_landing_to_opening_only(self):
        data = {"shots": [{"id": "S07"}, {"id": "shot-02"}]}
        text = "【光学与景别】\n镜02，起幅中全景，落幅大特写。\nS07 起幅中近景，落幅近景。"
        ends = edge_sizes(data, text)
        self.assertEqual([ends[k]["size"] for k in ("first", "last")], ["中近景", "大特写"])
        data["shots"] = data["shots"][:1]
        self.assertEqual(edge_sizes(data, text)["last"]["size"], "近景")
        for label in ("47°，近景深", "中景或近景", "写着「全景」", "眼神不动"):
            self.assertIsNone(edge_sizes(data, "【光学与景别】\n镜07，" + label)["first"]["size"])

    def test_neighbours_and_edited_order(self):
        rows = [dict(clip_id="E04-3", last_size="中景"), dict(clip_id="E04-1"),
                dict(clip_id="E04-2", first_size="近景")]
        plan = dict(clips=rows, order=[r["clip_id"] for r in rows], edit="whole_clips")
        edges = edge_sizes({"shots": [{"id": "S01"}]}, "【光学与景别】\n镜01，起幅中景，落幅近景")
        issues = list(framing_review(plan, "E04-1", edges))
        self.assertEqual([(i["side"], i["neighbour"]) for i in issues],
                         [("first", "E04-3"), ("last", "E04-2")])
        rows[1]["last_size"] = "近景"
        self.assertIsNone(conflicting_plan(plan, "E04-3"))
        self.assertIn("E04-1:E04-2", conflicting_plan(plan, "E04-1"))
        plan["edit"] = "edited"
        self.assertIsNone(conflicting_plan(plan, "E04-2"))
        self.assertFalse(list(framing_review(plan, "E04-1", edges)))

    def test_same_declared_size_stops_before_generation(self):
        plan = direct.load(self.plan)
        plan["clips"][1]["first_size"] = "中景"
        direct.write(self.plan, plan)
        for i in (0, 1):
            self.bind_plan(i)
            direct.write(self.paths[i], self.data[i])
            checked = direct.check(self.paths[i])
            self.assertIn("same_planned_shot_size", {e["code"] for e in checked["errors"]})
        registry = self.root / "demo.sqlite"
        self.data[1]["final"] = "new.txt"
        direct.write(self.paths[1], self.data[1])
        notice = direct.dispatch(SimpleNamespace(action="register", group="demo", manifests=self.paths,
                                 episode_complete=True, registry=registry))
        self.assertEqual(len(notice["review_required"]), 2)
        args = SimpleNamespace(registry=registry, clip="E03-02", revision="R1", parallel=1,
                               timeout=1, codex="unused")
        with patch.object(runtime, "launch") as launch:
            result = runtime.run_direct(args)
        launch.assert_not_called()
        self.assertIn("same_planned_shot_size", result["error"])
        self.assertFalse((self.root / "new.txt").exists())
        plan["clips"][1]["first_size"] = "47°"
        direct.write(self.plan, plan)
        self.bind_plan(1)
        with self.assertRaisesRegex(ValueError, "invalid_episode_beat_size"):
            read_plan(self.paths[1], self.data[1])

    def test_voice_cue_quoted_word_is_not_an_extra_line(self):
        text = self.bundle(1)["final_path"].read_text(encoding="utf-8")
        self.assertEqual(len(dialogue_records(text)), 1)
        self.assertEqual(len(g7_revision.timeline(text)), 1)
        self.assertEqual(len(dialogue_records(text.replace("“你”", "“多说一句”"))), 2)
        self.assertEqual(len(dialogue_records(text.replace('开门。」', '开门。」 「好。」'))), 2)

    def test_actual_overlapping_os_and_intentional_silence(self):
        data = self.data[0]
        data["dialogue"] = [
            dict(speaker="罗姨", text="成。", time=[0, 6], time_mode="window"),
            dict(speaker="姚宁", text="好。", time=[2, 5], time_mode="window")]
        text = ("【动作与对白时间轴】\n镜01，0–8秒\n1.1–3.5秒 罗姨旁白（画外）：「成。」\n"
                "2.8–4.2秒 姚宁心声（画外）：「好。」")
        self.bundle(0)["final_path"].write_text(text, encoding="utf-8")
        self.data[1]["dialogue"] = []
        self.bundle(1)["final_path"].write_text("【动作与对白时间轴】\n镜01，0–8秒\n0–8秒 两人收工。", encoding="utf-8")
        self.assertEqual([g["time_s"] for g in self.report()["gaps"]], [[0, 1.1], [4.2, 16]])
        data["dialogue"] = []
        self.bundle(0)["final_path"].write_text("【动作与对白时间轴】\n镜01，0–8秒\n0–8秒 两人交接。", encoding="utf-8")
        self.assertEqual(self.report()["gaps"][0]["time_s"], [0, 16])
        self.assertEqual(self.report()["opening"]["basis"], "全程无台词")
        self.assertTrue(self.report()["opening"]["priority_over_5s"])

    def test_split_fragments_count_once(self):
        p = self.bundle(0)["final_path"]
        text = p.read_text(encoding="utf-8").replace("今天就到这儿。", "今天」\n0–2秒 罗姨台词（画内，轻收）：「就到这儿。")
        p.write_text(text, encoding="utf-8")
        self.assertEqual(self.report()["gaps"][0]["time_s"], [2, 12])

    def test_episode_voice_drift(self):
        self.data[1]["dialogue"][0]["voice_ref"] = "沙哑的中年女声，普通话"
        self.assertEqual(self.report()["reason"], "inconsistent_episode_voice")

    def test_never_use_shot_window_as_utterance_window(self):
        p = self.bundle(0)["final_path"]
        text = p.read_text(encoding="utf-8").replace("0–2秒 罗姨台词", "罗姨台词")
        p.write_text(text, encoding="utf-8")
        report = self.report()
        self.assertEqual(report["reason"], "unresolved_speech_timing")
        self.assertEqual(report["clips"][0]["candidate_sha256"], direct.digest(p))
        self.assertNotIn("time_s", report["clips"][0])
        self.assertEqual(report["framing_joins"][0]["status"], "DIFFERENT_LABELS")
        self.assertNotIn("gaps", report)

    def test_missing_ambiguous_or_conflicting_order_is_open(self):
        b = [self.bundle(0), self.bundle(1)]
        for items, excluded in [(b[:1], False), (b + b[:1], False), (b, True)]:
            report = episode_report(items, excluded=excluded)
            self.assertEqual(report["status"], "OPEN")
            self.assertNotIn("gaps", report)
            self.assertNotIn("framing_joins", report)
        alt = self.root / "different.json"
        direct.write(alt, {**direct.load(self.plan), "scope": "excerpt"})
        self.bind_plan(0, alt)
        self.assertEqual(self.report()["reason"], "inconsistent_episode_beats")
        for item in self.data:
            item["source_files"] = []
        self.assertEqual(self.report()["reason"], "playback_order_not_bound")

    def test_edited_and_excerpt_timeline_boundaries(self):
        for edit in ("edited", "whole_clips"):
            direct.write(self.plan, {**direct.load(self.plan), "scope": "excerpt", "edit": edit})
            for i in (0, 1):
                self.bind_plan(i)
            report = self.report()
            self.assertEqual("framing_joins" in report, edit == "whole_clips")
            self.assertEqual(report["scope"], "excerpt")
            self.assertIsNone(report["opening"]["review_range"])
            self.assertEqual(report["zero_dialogue_review"]["status"], "OPEN")
            self.assertEqual(report["status"], "OPEN" if edit == "edited" else "LOCATED")

    def test_reject_bad_order_partial_or_stale_sources(self):
        original = direct.load(self.plan)
        for bad in ({"clips": original["clips"] * 2}, {"clips": original["clips"][1:]},
                    {"episode_id": "E18"}, {"edit": "unknown"}, {"clips": [dict(clip_id="E03-01")]}):
            direct.write(self.plan, {**original, **bad})
            self.bind_plan()
            with self.assertRaisesRegex(ValueError, "episode_beat"):
                read_plan(self.paths[0], self.data[0])
        direct.write(self.plan, original)
        with self.assertRaisesRegex(ValueError, "hash_changed"):
            read_plan(self.paths[0], self.data[0])
        self.bind_plan()
        next(i for i in self.data[0]["source_files"] if i["kind"] == "episode_beats")["line_range"] = [1, 1]
        with self.assertRaisesRegex(ValueError, "complete_source"):
            read_plan(self.paths[0], self.data[0])
        (self.root / "location-map.md").write_text("另一场的图", encoding="utf-8")
        codes = [e["code"] for e in direct.check(self.paths[1])["errors"]]
        self.assertIn("source_or_protection_hash_changed", codes)

    def test_candidate_changed_after_freeze(self):
        bundles = [self.bundle(0), self.bundle(1)]
        bundles[0]["final_path"].write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "frozen_candidate_changed"):
            episode_report(bundles)

    def test_location_plan_and_beats_reach_creation_and_frozen_zip(self):
        for data in self.data:
            data["creation_rule_mode"] = "auto"
        self._check_episode_export("auto")

    def test_compact_creation_keeps_episode_evidence_and_full_g7(self):
        for data in self.data:
            data["creation_rule_mode"] = "compact"
        self._check_episode_export("compact")

    def _check_episode_export(self, mode):
        registry = self.root / "registry.sqlite"
        for path, data in zip(self.paths, self.data):
            data["final"] = data["clip_id"] + "-output.txt"
            direct.write(path, data)
        direct.dispatch(SimpleNamespace(action="register", group="demo", manifests=self.paths[::-1],
                                        episode_complete=True, registry=registry))
        for data in self.data:
            args = SimpleNamespace(registry=registry, clip=data["clip_id"], revision="R1", parallel=1,
                                   timeout=1, codex="unused")
            text = (self.root / (args.clip + ".txt")).read_text(encoding="utf-8")
            response = json.dumps({"execution_prompt": text, "postproduction_notes": ""})
            with patch.object(runtime, "launch", return_value=(response, {"context_id": args.clip}, self.root / "test")) as call:
                result = runtime.run_direct(args)
            expected = "AWAITING_EPISODE_CLIPS" if args.clip == "E03-01" else "AWAITING_EXTERNAL_G7"
            self.assertEqual(result["state"], expected, result)
            prompt = call.call_args.args[2]
            self.assertIn("先建立或复核文字空间图，再做导演分镜", prompt)
            self.assertEqual(result["creation_rules"]["mode"], mode)
            self.assertEqual("先读整集，再选本镜" in prompt, mode == "auto")
            self.assertIn("不生成参考图，不调用图像生成工具", prompt)
            self.assertIn("九件事", prompt)
            self.assertIn("前段末镜落幅与后段首镜起幅必须换景别", prompt)
            self.assertIn("允许脸和声音不同时改变", prompt)
            self.assertIn("read_aloud_s", prompt)
            self.assertIn("台身遮住它", prompt)
            self.assertIn("建立误读", prompt)
            self.assertIn("E03-LUO", prompt)
            self.assertIn("纯听者不列", prompt)
            self.assertNotIn("Idea bank: 100", prompt)
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(result["g7_review_package"]["g7_state"], "G7=NOT_RUN")
            self.assertFalse(result["production_release"])
            for rule in runtime.rule_plan({}):
                self.assertEqual(archive.read(rule["binding_path"]), Path(rule["path"]).read_bytes())
            for path in self.paths:
                check = direct.check(path)
                self.assertEqual(check["errors"], [])
                self.assertEqual(check["creation_rule_preview"]["mode"], mode)
            for folder in ("场景空间图", "集节拍", "音色档案"):
                self.assertEqual(len([m for m in archive.namelist() if f"/{folder}/" in m]), 2)
            report = json.loads(archive.read("核验/episode_rhythm.json"))
            self.assertEqual(report["gaps"][0]["time_s"], [2, 12])
            self.assertEqual(report["order"], ["E03-01", "E03-02"])
            manual = archive.read("g7_input_manual.txt").decode()
            self.assertLess(manual.index("## Clip E03-01 /"), manual.index("## Clip E03-02 /"))
            index = json.loads(archive.read("00_集审查索引.json"))
            self.assertEqual([r["clip_id"] for r in index["clips"]], report["order"])
            self.assertIn("核验/episode_rhythm.json", manual)
            self.assertEqual(report["review_threshold_s"], 3)
            self.assertTrue(report["gaps"][0]["priority_over_5s"])
            self.assertEqual(report["opening"]["first_voice_seconds"], 0)
            self.assertIn("首句有效人声", manual)
            self.assertIn("满 3 秒复核，超过 5 秒重点复核", manual)
            self.assertIn("framing_joins", manual)
            self.assertEqual(report["framing_joins"][0]["in"]["size"], "近景")
            self.assertIn("台身遮住它", manual)
            self.assertIn("同版文字空间图", manual)
            self.assertIn("按发声人核对固定音色原文", manual)
            self.assertIn("E03-LUO", manual)
            self.assertIn("罗姨固定音色：温厚的中年女声，普通话", manual)
