"""Plan one space before the writer runs. All authoring and asset IDs are synthetic."""
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import clip_continuity as continuity
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
import scene_plan
from direct_batch import run_batch
from scene_cuts import plan_cuts


class SceneCutTests(unittest.TestCase):
    def test_current_generation_limit(self):
        self.assertEqual(plan_cuts([5, 15, 19, 30]), [[0, 30]])
        self.assertEqual(plan_cuts([12, 20, 30, 39]), [[0, 20], [20, 39]])
        with self.assertRaisesRegex(ValueError, "no_feasible_scene_cut"):
            plan_cuts([30.001])
        with self.assertRaisesRegex(ValueError, "clip_limit_exceeds_30s"):
            plan_cuts([31], max_s=31)

    def test_profile_limits_do_not_change_locked_beats(self):
        for minimum in (0, 1, 4):
            with self.assertRaisesRegex(ValueError, "no_feasible_scene_cut"):
                plan_cuts([30, 32], min_s=minimum)
        self.assertEqual(plan_cuts([28, 30, 32]), [[0, 28], [28, 32]])
        self.assertEqual(plan_cuts([30, 32], profile="generic"), [[0, 30], [30, 32]])
        with self.assertRaisesRegex(ValueError, "invalid_duration_profile"):
            plan_cuts([6], profile="missing")
        data = direct.load(ROOT / "examples/E02-01/manifest.json")
        data.update(duration_s=2, delivery="model_prompt")
        with self.assertRaisesRegex(ValueError, "clip_duration_below_4s"):
            direct.validate_production_inputs(data)
        direct.validate_production_inputs(dict(data, duration_s=4))
        direct.validate_production_inputs(dict(data, duration_profile="generic"))

    def test_multiple_camera_beats_fit_in_one_generation(self):
        self.assertEqual(plan_cuts([3, 6, 9, 12], max_s=12), [[0, 12]])

    def test_choose_fewest_generations_and_avoid_a_fragment(self):
        self.assertEqual(plan_cuts([5, 9, 14, 19], min_s=4, max_s=15), [[0, 9], [9, 19]])
        # Taking the last available cut at 9 would leave only four seconds.
        self.assertEqual(plan_cuts([6, 9, 13], min_s=5, max_s=10), [[0, 6], [6, 13]])

    def test_no_cut_in_the_middle_of_a_protected_action(self):
        with self.assertRaisesRegex(ValueError, "no_feasible_scene_cut"):
            plan_cuts([3, 14, 17], max_s=10)
        self.assertEqual(plan_cuts([4.1, 8.2, 12.3], min_s=4.1, max_s=4.1),
                         [[0, 4.1], [4.1, 8.2], [8.2, 12.3]])

    def test_invalid_cut_inputs_do_not_reorder_beats(self):
        for ends in ([], [0, 1], [6, 5], [6, 6], [1, "NaN"], ["bad"]):
            with self.assertRaises(ValueError):
                plan_cuts(ends, max_s=12)
        with self.assertRaises(ValueError):
            plan_cuts([5], max_s=4, min_s=6)


class SceneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "examples/E03", self.root, dirs_exist_ok=True)
        self.paths = [self.root / f"E03-0{i}.json" for i in (1, 2)]
        self.scene = self.root / "scene.json"
        self.plan = direct.load(self.scene)
        self.rows = self.plan["clips"]

    def bind(self):
        direct.write(self.scene, self.plan)
        result = scene_plan.plan_scene(self.scene, self.paths[::-1], write=True)
        return [Path(p) for p in result["manifests"]]

    def test_project_once_in_edit_order_without_touching_inputs(self):
        old = [p.read_bytes() for p in self.paths]
        paths = self.bind()
        self.assertEqual([p.read_bytes() for p in self.paths], old)
        first, second = [direct.load(p)["continuity"] for p in paths]
        self.assertEqual(first["out"], second["in"])
        self.assertEqual(first["anchors"]["last"], second["anchors"]["first"])
        self.assertEqual(first["states"]["蓝围裙"]["out"], second["states"]["蓝围裙"]["in"])
        for p in paths:
            self.assertEqual(direct.check(p)["errors"], [])
        with self.assertRaisesRegex(ValueError, "new_scene_manifest_required"):
            self.bind()

    def test_split_requires_explicit_different_sizes_before_writing(self):
        beats = self.root / "beats.json"
        plan = direct.load(beats)
        for size, code in [("中景", "same_planned_shot_size"), (None, "missing_planned_shot_size")]:
            if size:
                plan["clips"][1]["first_size"] = size
            else:
                del plan["clips"][1]["first_size"]
            direct.write(beats, plan)
            for path in self.paths:
                data = direct.load(path)
                next(s for s in data["source_files"] if s["kind"] == "episode_beats")["sha256"] = direct.digest(beats)
                direct.write(path, data)
            with self.assertRaisesRegex(ValueError, code + ":E03-01:E03-02"):
                self.bind()
            self.assertFalse(list(self.root.glob("*.planned.json")))

    def test_execution_and_compact_prompt_cannot_erase_the_change(self):
        path = self.bind()[1]
        data = direct.load(path)
        candidate = self.root / data["final"]
        original = candidate.read_text()
        compact = (self.root / "E03-02.model.txt").read_text()
        for size in ("中景", "侧拍"):
            candidate.write_text(original.replace("台角近景", "台角" + size))
            self.assertTrue(any(e["code"].startswith("boundary_size_") for e in direct.check(path)["errors"]))
            result = model_prompt.inspect_pair(data, original, compact.replace("台角近景", "台角" + size))
            self.assertIn("model_boundary_size_changed:first:shot-01", result["errors"])

    def test_moving_shot_uses_only_the_frame_at_the_cut(self):
        path = self.bind()[0]
        data = direct.load(path)
        candidate = self.root / data["final"]
        original = candidate.read_text()
        for sizes, ok in (("起幅近景，落幅中景", True), ("起幅中景，落幅近景", False)):
            candidate.write_text(original.replace("双人中景", sizes))
            self.assertEqual(not direct.check(path)["errors"], ok)

    def test_reuse_approved_camera_setup_but_only_quote_hands_in_insert(self):
        result = scene_plan.plan_scene(self.scene, self.paths)
        first, second = result["briefs"].values()
        layout = (self.root / "location-map.md").read_text().splitlines()
        self.assertIn("shot-01，原文依据：" + layout[20], first)
        self.assertIn("shot-01，原文依据：" + layout[21], second)
        self.assertIn("shot-02，原文依据：" + layout[20], second)
        self.assertNotIn("shot-01，原文依据：" + layout[20], second)
        self.assertNotIn("回原双人中景", "".join(first))
        self.assertNotIn("E03-01 / 01", "".join(second))

    def test_blocking_respects_allowed_excerpt_and_shot_order(self):
        data = direct.load(self.paths[1])
        data["continuity"] = {"views": {"shot-02": ["SOURCE-01#L9"], "shot-01": ["SOURCE-01#L7-L8"]}}
        sources = [dict(content="先在桌边。\n听到指令才起身。\n走到门口停下。", line_range=[7, 9], kind="director_design")]
        self.assertEqual(list(continuity.blocking_notes(data, sources)),
                         ["shot-01，原文依据：先在桌边。\n听到指令才起身。", "shot-02，原文依据：走到门口停下。"])
        data["continuity"]["views"]["shot-01"] = ["SOURCE-01#L6"]
        with self.assertRaisesRegex(ValueError, "outside_bound_range"):
            list(continuity.blocking_notes(data, sources))

    def test_reject_wrong_shot_or_non_layout_evidence_before_writing(self):
        for views, error in [({"shot-01": ["SOURCE-02#L1"]}, "invalid_view_source"),
                             ({"shot-99": ["SOURCE-03#L21"]}, "invalid_view"),
                             ({"shot-01": ["SOURCE-03#L99"]}, "out_of_range")]:
            self.rows[0]["views"] = views
            with self.assertRaisesRegex(ValueError, error):
                self.bind()
            self.assertFalse(list(self.root.glob("*.planned.json")))

    def test_legacy_coordinates_do_not_invent_a_new_blocking_note(self):
        self.plan["marks"] = {"台角": [0, 0], "东南机位": [2, -2], "柜台西侧": [-1, 0]}
        self.plan["cameras"] = {"旧机位": {"from": "东南机位", "toward": "台角", "show": ["姚宁"]}}
        self.rows[0]["views"] = {"shot-01": "旧机位"}
        direct.write(self.scene, self.plan)
        brief = scene_plan.plan_scene(self.scene, self.paths)["briefs"]["E03-01"]
        self.assertNotIn("画左", "".join(brief))
        self.plan["marks"]["柜台西侧"] = [3, -3]
        with self.assertRaisesRegex(ValueError, "behind_camera"):
            self.bind()

    def test_different_visible_subsets_keep_one_physical_state(self):
        self.rows[0]["cut"] = dict(landing="罗姨左手抵住远端", opening="姚宁双手搭围裙近端")
        first, second = [direct.load(p) for p in self.bind()]
        self.assertNotEqual(first["continuity"]["anchors"]["last"], second["continuity"]["anchors"]["first"])
        self.assertTrue(all(r["status"] == "MATCH" for r in continuity.state_joins([first, second])))

    def test_consumed_prop_cannot_return_after_cutaway_without_evidence(self):
        rows = [dict(clip_id=f"A-{n}", continuity=dict(states=states)) for n, states in enumerate([
            {"托盘": {"in": "一只碗", "out": "空"}}, {}, {"托盘": {"in": "一只碗", "out": "一只碗"}}])]
        with self.assertRaisesRegex(ValueError, "continuity_state_jump:A-0:A-2:托盘"):
            continuity.require_joins(continuity.state_joins(rows))

    def test_dialogue_result_must_be_true_at_onset_not_just_at_clip_end(self):
        self.rows[1]["changes"]["店门钥匙"][0]["at_s"] = 5
        with self.assertRaisesRegex(ValueError, "state_conflict:D02:店门钥匙"):
            self.bind()
        self.assertFalse(list(self.root.glob("*.planned.json")))

    def test_locked_speaker_is_the_only_visible_mouth_for_this_event(self):
        self.rows[1]["cues"][1].update(mouth="姚宁", cue="姚宁开口")
        self.rows[1]["cues"][1].pop("avoid")
        with self.assertRaisesRegex(ValueError, "mouth_mismatch:D02"):
            self.bind()

    def test_offscreen_narration_does_not_borrow_a_face(self):
        data = direct.load(self.paths[0])
        data["continuity"] = scene_plan.project(self.plan)["E03-01"]
        data["dialogue"][0].update(kind="旁白", screen_position="画外")
        with self.assertRaisesRegex(ValueError, "mouth_mismatch"):
            continuity.checkpoints(data)
        data["continuity"]["cues"][0].update(mouth=None, cue="姚宁把围裙铺平")
        self.assertEqual(continuity.checkpoints(data)[0]["at_s"], 0)

    def test_old_asset_is_retired_across_all_later_clips(self):
        self.rows[0]["retire_assets"] = ["旧托盘"]
        data = direct.load(self.paths[1])
        data["continuity"] = scene_plan.project(self.plan)["E03-02"]
        data["assets"] = [dict(id="旧托盘")]
        with self.assertRaisesRegex(ValueError, "stale_asset"):
            continuity.validate(data, [])

    def test_reference_pins_follow_actual_identity_not_slot_and_exclude_video(self):
        scene = dict(shared_assets=["A"])
        asset = dict(id="A", sha256="a" * 64, entity_id="person", reference="@image1", kind="character")
        data = dict(clip_id="X", assets=[asset])
        signature = scene_plan.shared_signature(scene, data)
        asset["reference"] = "@image2"
        self.assertEqual(scene_plan.shared_signature(scene, data), signature)
        asset["sha256"] = "b" * 64
        self.assertNotEqual(scene_plan.shared_signature(scene, data), signature)
        asset["kind"] = "video"
        with self.assertRaisesRegex(ValueError, "requires_still_references"):
            scene_plan.shared_signature(scene, data)

    def test_one_room_cannot_use_two_versions_of_the_layout(self):
        data = direct.load(self.paths[1])
        new = self.root / "different.md"
        new.write_text("柜台移到另一侧", encoding="utf-8")
        ref = next(s for s in data["source_files"] if s["kind"] == "location_map")
        ref.update(path=new.name, sha256=direct.digest(new))
        direct.write(self.paths[1], data)
        with self.assertRaisesRegex(ValueError, "scene_asset_changed"):
            self.bind()

    def test_missing_or_changed_evidence_rejected_before_writing(self):
        self.rows[1]["changes"]["蓝围裙"][0]["ref"] = "SOURCE-04#L900"
        with self.assertRaisesRegex(ValueError, "out_of_range"):
            self.bind()
        self.assertFalse(list(self.root.glob("*.planned.json")))

    def test_cannot_reorder_scene_or_override_locked_handoff(self):
        self.rows.reverse()
        with self.assertRaisesRegex(ValueError, "order_mismatch"):
            self.bind()
        self.rows.reverse()
        self.rows[0]["out"] = "柜台已经清空。"
        with self.assertRaisesRegex(ValueError, "conflicts_with_lock"):
            self.bind()

    def test_locked_action_must_be_in_its_shot_and_onset(self):
        data = direct.load(self.bind()[1])
        original = (self.root / data["final"]).read_text()
        model = (self.root / "E03-02.model.txt").read_text()
        self.assertFalse(model_prompt.inspect_pair(data, original, model)["errors"])
        for new in ("姚宁迎着她的目光开口", "「罗姨迎着她的目光开口」", "不要让罗姨迎着她的目光开口"):
            bad = model.replace("罗姨迎着她的目光开口", new)
            self.assertTrue(continuity.inspect_cues(data, original, bad))
        wrong = original.replace("4–6秒 姚宁", "6–8秒 姚宁")
        self.assertTrue(continuity.inspect_cues(data, wrong))
        self.assertTrue(continuity.inspect_cues(data, original.replace("4–6秒 姚宁", "姚宁")))
        bad = model.replace("南窗柔光", "北侧强光")
        self.assertIn("continuity_anchor_missing:fixed:南窗柔光", model_prompt.inspect_pair(data, original, bad)["errors"])

    def test_auto_batch_keeps_only_local_briefs_and_resumes_without_new_calls(self):
        for path in self.paths:
            data = direct.load(path)
            data.update(final=data["clip_id"] + ".new.txt", delivery="model_prompt")
            direct.write(path, data)
        paths = self.bind()
        seen = []

        def author(codex, role, packet, directory, timeout, **kwargs):
            clip = direct.load(directory / "manifest.json")["clip_id"]
            seen.append(clip)
            self.assertIn("本段接戏", packet)
            self.assertIn("末镜落幅用中景" if clip == "E03-01" else "首镜起幅用近景", packet)
            self.assertNotIn("姚宁开口", packet)
            self.assertNotIn("scene.json", packet)
            self.assertIn("原文依据：- 动作轴为两名角色之间的连线", packet)
            self.assertIn("西侧的姚宁映到画左略近，北侧的罗姨在画右略远", packet)
            self.assertIn("画面左右以摄影机为准", packet)
            self.assertNotIn("同场按一张俯视图", packet)
            if clip == "E03-01":
                self.assertNotIn("罗姨迎着她的目光开口", packet)
            response = dict(execution_prompt=(self.root / (clip + ".txt")).read_text(),
                            model_prompt=(self.root / (clip + ".model.txt")).read_text(), postproduction_notes="")
            return json.dumps(response), dict(context_id=directory.name), directory / "mock"

        registry = self.root / "batch.sqlite"
        with patch.object(runtime, "launch", side_effect=author):
            result = run_batch(registry, paths[::-1], scene_size=1)
            self.assertEqual(result["pending"], [], result)
            self.assertEqual(run_batch(registry, paths, scene_size=1)["pending"], [])
        self.assertEqual(seen, ["E03-01", "E03-02"])
        self.assertFalse(result["production_release"])
        with zipfile.ZipFile(result["clips"][-1]["episode_package"]) as archive:
            rhythm = json.loads(archive.read("核验/episode_rhythm.json"))
            self.assertEqual(len(rhythm["state_joins"]), 4)
            self.assertTrue(all(j["status"] == "MATCH" for j in rhythm["state_joins"]))

    def test_bad_export_id_stops_before_any_authoring(self):
        data = direct.load(self.paths[0])
        data["clip_id"] = "Z01-01"
        direct.write(self.paths[0], data)
        with patch.object(runtime, "launch") as author, self.assertRaisesRegex(ValueError, "batch_requires_E_number"):
            run_batch(self.root / "test.sqlite", self.paths)
        author.assert_not_called()

    def test_projection_cannot_be_changed_independently(self):
        path = self.bind()[0]
        data = direct.load(path)
        data["continuity"]["anchors"]["first"] = "新站位"
        direct.write(path, data)
        self.assertIn("scene_projection_changed", str(direct.check(path)["errors"]))
