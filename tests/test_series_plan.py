"""Offline series handoff, reference design and resume tests. No generation calls."""
import json
import sys
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
import series_plan
import scene_plan
import test_scene_groups as groups
import test_visual_assets as fixtures
import visual_assets


def identity(**values):
    return dict(dict(entity_id="E03-LUO", asset_type="character_grid", reference_role="identity",
                     appearance_variant="work", age_stage="default", brief="罗姨工作服，核对正脸身份"), **values)


class SeriesPlanTests(unittest.TestCase):
    def setUp(self):
        self.assets = fixtures.Assets()
        self.assets.setUp()
        self.addCleanup(self.assets.doCleanups)
        self.path, self.data, self.text = self.assets.manifest()
        self.plan = self.data["series_plan"]
        self.plan.update(reference_basis="模拟已批准设计要求复用罗姨工作装身份图。", required_images=[identity()])
        self.args = SimpleNamespace(registry=self.assets.root / "runs.sqlite", clip="E03-01", revision="R1",
                                    parallel=1, timeout=1, codex="unused")

    def register(self):
        direct.write(self.path, self.data)
        return direct.dispatch(SimpleNamespace(action="register", registry=self.args.registry, manifests=[self.path],
                                               group="test", episode_complete=True))

    def test_missing_plan_is_not_an_implicit_text_only_choice(self):
        del self.data["series_plan"]
        self.data.update(assets=[])
        self.data.pop("asset_index")
        report = self.register()
        self.assertEqual(report["deferred"][0]["state"], "AWAITING_SERIES_PLAN")
        with patch.object(runtime, "launch") as writer:
            result = runtime.run_direct(self.args)
            writer.assert_not_called()
        self.assertEqual(result["return_to"], "references/series-planning.md")
        self.assertFalse(result["dispatched"])
        self.assertFalse((self.path.parent / self.data["final"]).exists())
        with self.assertRaisesRegex(ValueError, "series_plan_required"):
            runtime.creation_prompt(self.data, [], runtime.rule_plan(self.data))
        with closing(direct.connect(self.args.registry)) as db:
            self.assertEqual(direct.get_task(db, self.args.clip, "R1")["state"], "QUEUED")

    def test_missing_fields_and_invalid_reference_types_return_to_planning(self):
        for field in ("scope", "cast", "style", "story", "reference_basis", "required_images", "version"):
            plan = self.plan.copy()
            del plan[field]
            gap = series_plan.planning_gap(dict(self.data, series_plan=plan))
            self.assertEqual(gap["missing"], [field])
        for kind, role in (("headshot_master", "identity"), ("audio", "voice"), ("still", "blocking_light"),
                           ("plate", "identity"), ("character_grid", "costume")):
            self.plan["required_images"] = [identity(asset_type=kind, reference_role=role)]
            gap = series_plan.planning_gap(self.data)
            self.assertEqual(gap["state"], "AWAITING_SERIES_PLAN")
            self.assertNotIn("design_tasks", gap)

    def test_any_missing_or_incompatible_requirement_blocks_both_texts(self):
        for change in ({"id": "wrong"}, {"visual_version": "old"}, {"entity_id": "Y"},
                       {"age_stage": "young"}, {"appearance_variant": "home"}, {"reference_role": "appearance"}):
            with self.subTest(change=change):
                self.plan["required_images"] = [identity(**change)]
                gap = series_plan.preflight(self.data, self.path.parent)
                self.assertEqual(gap["state"], "AWAITING_REFERENCE_DESIGN")
                self.assertEqual(gap["design_tasks"][0]["brief"], identity()["brief"])
                self.assertFalse(gap["submission_allowed"])
        self.register()
        (self.path.parent / self.data["final"]).write_text(self.text, encoding="utf-8")
        self.assertIn("required_image_not_bound", {r["code"] for r in direct.check(self.path)["errors"]})
        self.assertIn("required_image_not_bound", model_prompt.inspect_pair(self.data, self.text, "草稿")["errors"])

    def test_unbound_images_are_routed_by_task_even_with_zero_uploads(self):
        self.data["assets"] = []
        del self.data["asset_index"]
        self.plan["required_images"] += [
            dict(entity_id="L", asset_type="plate", reference_role="space_light", brief="柜台空景"),
            dict(entity_id="K", asset_type="prop", reference_role="visible_side", brief="钥匙正面")]
        self.register()
        with patch.object(runtime, "launch") as writer:
            result = runtime.run_direct(self.args)
            writer.assert_not_called()
        self.assertEqual(result["state"], "AWAITING_REFERENCE_DESIGN")
        self.assertEqual([Path(r["guide"]).stem for r in result["design_tasks"]],
                         ["character-four-grid", "scene-plate", "prop-design"])
        self.assertTrue(all((ROOT / r["guide"]).is_file() for r in result["design_tasks"]))
        self.assertNotIn("@image", str(result))

    def test_missing_file_can_be_restored_and_reverified_without_rewriting(self):
        self.assertNotIn("deferred", self.register())
        image = self.assets.root / "G1.png"
        backup = image.with_suffix(".saved")
        image.rename(backup)
        response = json.dumps(dict(execution_prompt=self.text, postproduction_notes=""))
        with patch.object(runtime, "launch", return_value=(response, {"context_id": "test"}, self.path)) as writer:
            result = runtime.run_direct(self.args)
            self.assertEqual(result["state"], "AWAITING_REFERENCE_DESIGN")
            self.assertEqual(result["error"], "asset_file_unavailable:G1")
            writer.assert_not_called()
            backup.rename(image)
            result = runtime.run_direct(self.args)
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
            writer.assert_called_once()
        packet = writer.call_args.args[2]
        for key in series_plan.FACTS:
            self.assertIn(self.plan[key], packet)
        for private in ("required_images", identity()["brief"], "H1.png", "image_inputs", "character-four-grid"):
            self.assertNotIn(private, packet)
        self.assertIn("罗姨人物参考：@image1；面部身份", packet)

    def test_writer_can_return_undeclared_dependency_without_freezing(self):
        self.register()
        notes = "REFERENCE_DESIGN_REQUIRED 拍摄营业牌，缺少锁稿要求的正面图。"
        response = json.dumps(dict(execution_prompt=self.text, postproduction_notes=notes))
        with patch.object(runtime, "launch", return_value=(response, {"context_id": "test"}, self.path)):
            report = runtime.run_direct(self.args)
        self.assertEqual(report["state"], "AWAITING_REFERENCE_DESIGN")
        self.assertEqual(report["reason"], notes)
        with patch.object(runtime, "launch") as writer:
            self.assertEqual(runtime.run_direct(self.args)["reason"], notes)
            writer.assert_not_called()
        self.assertTrue(report["new_revision_required"])
        self.assertFalse((self.path.parent / self.data["final"]).exists())
        self.assertFalse(list(self.assets.root.rglob("*.zip")))

    def test_missing_index_or_retired_parent_never_produces_a_prompt(self):
        index = self.data.pop("asset_index")
        gap = series_plan.preflight(self.data, self.path.parent)
        self.assertEqual(gap["state"], "AWAITING_REFERENCE_DESIGN")
        self.data["asset_index"] = index
        self.assets.master["approval_status"] = "RETIRED"
        self.assets.save()
        self.assertEqual(self.register()["deferred"][0]["state"], "AWAITING_REFERENCE_DESIGN")
        with patch.object(runtime, "launch") as writer:
            report = runtime.run_direct(self.args)
            self.assertIn("asset_not_approved", report["error"])
            self.assertEqual(report["design_tasks"][0]["asset_type"], "character_grid")
            writer.assert_not_called()

    def test_all_design_routes_are_resolvable(self):
        for doc, _ in series_plan.DESIGN.values():
            self.assertTrue((visual_assets.MODULE / "references" / (doc + ".md")).is_file())


class BatchPlanTests(unittest.TestCase):
    def test_unresolved_shared_asset_defers_only_its_scene(self):
        batch = groups.GroupBatch()
        batch.setUp()
        self.addCleanup(batch.doCleanups)
        scene = batch.root / "A.json"
        direct.write(scene, dict(direct.load(scene), shared_assets=["SHOP-V1"]))
        raw = [batch.root / (clip + ".source.json") for clip in batch.order[:2]]
        planned = scene_plan.plan_scene(scene, raw)
        self.assertFalse(planned["manifests"])
        self.assertEqual(planned["deferred"][0]["missing"], ["SHOP-V1"])
        for path in batch.paths[:2]:
            data = direct.load(path)
            data["protected_files"][0]["sha256"] = direct.digest(scene)
            direct.write(path, data)
        calls = []
        report = batch.batch(calls.append)
        self.assertEqual(calls, batch.order[2:])
        self.assertEqual(report["deferred"][0]["reason"], "missing_scene_asset")
        self.assertEqual(report["canvas_ready"], [batch.order[2]])

    def test_only_missing_and_dependent_clips_wait_then_only_those_are_written(self):
        batch = groups.GroupBatch()
        batch.setUp()
        self.addCleanup(batch.doCleanups)
        original = direct.load(batch.paths[0])
        pending = dict(original, series_plan=dict(original["series_plan"], required_images=[identity()]))
        direct.write(batch.paths[0], pending)
        calls = []
        result = batch.batch(calls.append)
        self.assertEqual(calls, batch.order[2:])
        self.assertEqual([c["state"] for c in result["deferred"]],
                         ["AWAITING_REFERENCE_DESIGN", "AWAITING_GROUP_CLIP"])
        self.assertEqual(result["pending"], batch.order[:2])
        self.assertEqual(result["canvas_ready"], [batch.order[2]])
        self.assertNotIn("prompt", result["clips"][0])
        self.assertFalse(any("episode_package" in c for c in result["clips"]))
        # The original locked text explicitly requires zero uploads. Restore that approved plan as R2.
        batch.revise(0, "R2", change=lambda data: data.update(series_plan=original["series_plan"]))
        calls.clear()
        after = batch.batch(calls.append)
        self.assertEqual(calls, batch.order[:2])
        self.assertFalse(after["pending"])
        self.assertTrue(any("episode_package" in c for c in after["clips"]))
