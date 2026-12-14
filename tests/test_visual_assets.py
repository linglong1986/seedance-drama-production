"""Synthetic data and PNG containers only. No visual judgement, network or model calls."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
import asset_library as lib
import asset_delivery as delivery
from visual_assets import materials_for, register


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "assets.json"
        self.person = {"name": "罗姨", "type": "character", "masters": {"default": "H1"},
                       "approved_looks": {"work": "灰棉外套，黑布鞋。", "home": "褐色针织衫。"}}
        self.book = {"format": lib.FORMAT, "assets": [], "entities": {
            "E03-LUO": self.person, "Y": {"name": "姚宁", "type": "character"},
            "L": {"name": "柜台", "type": "scene"}, "K": {"name": "钥匙", "type": "prop"},
            "D": {"name": "花猫", "type": "animal"}}}
        self.master = self.add("H1", lib.MASTER, origin="original_headshot")
        self.sheet = self.make_sheet()
        self.request = {"entry": "SIM", "grid_support": {lib.GRID: {
                            "status": "SUPPORTED", "entry": "SIM", "evidence": "SIM#capability"}},
                        "uploads": [dict(id="G1", entity_id="E03-LUO", reference="@image1", reference_role="identity")]}
        self.save()

    def add(self, key, kind, uid="E03-LUO", **extra):
        # Small synthetic PNGs have no visual significance. The reports are simulated.
        from PIL import Image
        file = self.root / (key + ".png")
        Image.new("RGB", (4, 4), (0, len(self.book["assets"]), 0)).save(file)
        rec = {"id": key, "entity_id": uid, "asset_type": kind, "source_refs": ["SIM#1"],
               "visual_version": key, "approval_refs": ["SIM#2"], "approval_status": "APPROVED",
               "file_path": file.name, "sha256": lib.sha(file), **extra}
        rec["quality_report"] = dict(method="IMAGE_REVIEW", reviewer="SIM", sha256=rec["sha256"],
                                     checks=dict.fromkeys(lib.checklist(rec), "PASS"))
        self.book["assets"].append(rec)
        return rec

    def make_sheet(self, key="G1", mode="A", variant="work"):
        job = lib.grid_job(self.book, self.root, "E03-LUO", mode, variant=variant,
                           light="暖白" if mode == "B" else None)
        args = job["record"]
        kind = args.pop("asset_type")
        row = self.add(key, kind, approved_attributes=["identity"], **args)
        spec = lib.grid_spec(mode, args["light"])
        row["quality_report"].update(layout=spec["layout"], studio=spec["studio"])
        return row

    def save(self):
        direct.write(self.index, self.book)

    def resolve(self, key="G1"):
        return lib.approved(self.book, self.root, [key])

    def project(self):
        self.save()
        return delivery.projection(self.index, "E03-01", self.request)

    def manifest(self):
        # Synthetic variant. The original E03 example remains text-only.
        src = ROOT / "examples/E03"
        original = self.root / "base.json"
        data = lib.read(src / "E03-01.json")
        for s in data["source_files"]:
            s["path"] = str(src / s["path"])
        text = (src / data["final"]).read_text().replace("纯文字生成。", "罗姨人物参考：@image1；面部身份")
        data["final"] = "candidate.txt"
        direct.write(original, data)
        path = self.root / "clip.json"
        self.save()
        delivery.bind(self.index, original, self.request, path)
        return path, lib.read(path), text

    def test_A_layout(self):
        spec = lib.grid_spec("A")
        self.assertEqual(spec["layout"], ["FACE FRONT", "FACE SIDE", "BODY FRONT (NO FACE)", "BACK"])
        self.assertIn("下巴下方", spec["panels"][2])
        self.assertIn("5000K", spec["studio"])
        self.assertIn("#808080", spec["studio"])
        self.assertEqual(set(self.resolve()), {"H1", "G1"})

    def test_B_layout(self):
        self.make_sheet("B1", "B")
        spec = lib.grid_spec("B", "暖白")
        self.assertIn("B1", self.resolve("B1"))
        self.assertEqual(spec["layout"][2:], ["BACK", "BODY FRONT"])
        for n, word in [(1, "25°"), (2, "85%"), (3, "锁骨下方")]:
            self.assertIn(word, spec["panels"][n])
        self.assertIn("45°单硬光", spec["studio"])

    def test_template_conflicts(self):
        for mode, light in [("B", None), ("A", "暖白")]:
            with self.assertRaises(ValueError):
                lib.grid_spec(mode, light)
        for item in ("layout", "studio"):
            prev = self.sheet["quality_report"][item]
            self.sheet["quality_report"][item] = lib.grid_spec("B", "暖白")[item]
            with self.assertRaisesRegex(ValueError, "grid_layout_or_light"):
                self.resolve()
            self.sheet["quality_report"][item] = prev

    def test_single_design_reference(self):
        roles = lib.design_roles([dict(id="one", roles=["face", "body", "hair", "footwear"])])
        self.assertEqual(set(roles.values()), {"one"})

    def test_design_split_and_conflict(self):
        refs = [dict(id="a", roles=["face", "hair"]), dict(id="b", roles=["costume", "body"])]
        self.assertEqual(lib.design_roles(refs)["costume"], "b")
        refs[1]["roles"].append("face")
        with self.assertRaisesRegex(ValueError, "conflict"):
            lib.design_roles(refs)

    def test_wrong_character(self):
        self.request["uploads"][0]["entity_id"] = "Y"
        with self.assertRaisesRegex(ValueError, "owner_changed"):
            self.project()
        self.master["entity_id"] = "Y"
        with self.assertRaisesRegex(ValueError, "wrong_visual_parent"):
            self.resolve()

    def test_clothing_same_master_not_previous_sheet(self):
        for mode in ("A", "B"):
            second = self.make_sheet("G2" + mode, mode, "home")
            self.assertEqual(second["parent_asset_ids"], ["H1"])
            self.assertEqual(second["entity_id"], self.sheet["entity_id"])
            self.resolve(second["id"])
            second.update(parent_asset_ids=["G1"], parent_sha256=self.sheet["sha256"])
            with self.assertRaisesRegex(ValueError, "wrong_visual_parent"):
                self.resolve(second["id"])

    def test_voice_identity_and_age_only_warn(self):
        self.sheet["visual_age"] = "青年"
        path, data, text = self.manifest()
        (self.root / data["final"]).write_text(text)
        original = copy.deepcopy(data["dialogue"])
        report = direct.check(path)
        self.assertEqual(report["errors"], [])
        self.assertIn("visual_voice_age_review", {x["code"] for x in report["review_required"]})
        self.assertEqual(lib.read(path)["dialogue"], original)
        data["assets"][0]["entity_id"] = "Y"
        with self.assertRaisesRegex(ValueError, "voice_visual"):
            delivery.voice_review(data, [runtime.read_bound(path.parent, s) for s in data["source_files"]])

    def test_animal_mirror(self):
        cat = self.add("CAT", "animal_grid", "D", markings={"left": "black", "right": "white"})
        cat["quality_report"]["observed_markings"] = {"right": "black", "left": "white"}
        with self.assertRaisesRegex(ValueError, "mirror"):
            self.resolve("CAT")
        cat["quality_report"]["observed_markings"] = cat["markings"]
        self.resolve("CAT")

    def test_original_locations_source_unchanged(self):
        src = ROOT / "seedance-location-designer/references/higgsfield-locations.source.md"
        self.assertEqual(lib.sha(src), "b032143fdaa6cbb7686bbe950b5703dcf097a9bb88901e002588948681f509e7")
        self.assertEqual({k for k,v in lib.TYPES.items() if v[0] == "scene"},
                         {"plate", "top_down", "still", "video"})
        for task in ("plate", "overhead"):
            material = "\n".join(materials_for(task).values())
            self.assertNotIn(src.read_text(), material)
            self.assertNotIn("Soul Cinema", material)
            self.assertIn("GPT", material)

    def test_plate_single_physical_space(self):
        qc = self.add("P", "plate", "L", space_version="S1")["quality_report"]
        for version in [["S2"], ["S1", "S1"]]:
            qc.update(view_spaces=version, people_counts=[0])
            with self.assertRaisesRegex(ValueError, "space_or_people"):
                self.resolve("P")

    def test_plate_empty(self):
        qc = self.add("P", "plate", "L", space_version="S1")["quality_report"]
        qc.update(view_spaces=["S1"], people_counts=[1])
        with self.assertRaisesRegex(ValueError, "space_or_people"):
            self.resolve("P")
        qc["people_counts"] = [0]
        self.resolve("P")

    def test_layout_text_only(self):
        self.assertEqual(list(materials_for("layout")), ["../seedance-location-designer/references/stage-contract.md"])
        self.assertEqual(set(materials_for("grid-A")), {"references/character-four-grid.md", "templates/grid-A.json"})
        self.assertNotIn("单硬光", str(materials_for("grid-A")))

    def test_plate_does_not_lock_camera(self):
        row = self.add("P", "plate", "L", space_version="S1", approved_attributes=["space", "camera"])
        row["quality_report"].update(view_spaces=["S1"], people_counts=[0])
        self.request["uploads"][0].update(id="P", entity_id="L", reference_role="camera")
        with self.assertRaisesRegex(ValueError, "unapproved_use"):
            self.project()
        self.request["uploads"][0]["reference_role"] = "space"
        self.project()

    def test_cross_episode_prop_change(self):
        events = [dict(entity_id="K", clip_id="E01-02", **{"in": "左手", "out": "柜台"}, change_ref="L2"),
                  dict(entity_id="K", clip_id="E02-01", **{"in": "右手", "out": "右手"})]
        with self.assertRaisesRegex(ValueError, "state_jump"):
            lib.continuity(events)
        events[-1]["gap_ref"] = "L3"
        self.assertEqual(lib.continuity(events), {"K": "右手"})
    def test_hash_and_version(self):
        self.sheet["visual_version"] = ""
        with self.assertRaisesRegex(ValueError, "version"):
            self.resolve()
        self.sheet["visual_version"] = "V1"
        (self.root / "H1.png").write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "file_hash_changed"):
            self.resolve()

    def test_no_media_no_approval(self):
        self.sheet["approval_status"] = "PROMPT"
        with self.assertRaisesRegex(ValueError, "not_approved"):
            self.project()
        self.sheet["approval_status"] = "APPROVED"
        self.sheet["quality_report"]["method"] = "SIMULATION"
        with self.assertRaisesRegex(ValueError, "missing_actual_review"):
            self.project()
        self.sheet.pop("file_path")
        with self.assertRaisesRegex(ValueError, "file_required"):
            self.project()

    def test_impact(self):
        self.add("F", "still", "L", dependencies=["G1"])
        out = lib.impact(self.book, ["H1"], [dict(clip_id="E01-01", assets=[dict(id="F")], revision="R2")])
        self.assertEqual(out, dict(asset_ids=["F", "G1", "H1"], clip_revisions=["E01-01/R2"]))

    def test_entry_and_panel(self):
        self.request.pop("grid_support")
        with self.assertRaisesRegex(ValueError, "support_unverified"):
            self.project()
        face = self.add("FACE", lib.PANEL, panel="FACE FRONT", appearance_variant="work", parent_asset_ids=["G1"],
                        parent_sha256=self.sheet["sha256"], approved_attributes=["identity"])
        self.request["uploads"][0]["id"] = "FACE"
        self.assertEqual(self.project()["assets"][0]["upload_slot"], 1)
        face["panel"] = "BACK"
        with self.assertRaisesRegex(ValueError, "face_panel_required"):
            self.project()

    def test_studio_and_master_prompt_leak(self):
        path, data, text = self.manifest()
        for x in ["FACE FRONT", "BODY FRONT (NO FACE)", "5000K 均匀正面白光", "#808080", "大头照母图"]:
            with self.subTest(x=x):
                (self.root / data["final"]).write_text(text + x)
                self.assertIn(delivery.prompt_leak(x), {e["code"] for e in direct.check(path)["errors"]})
                self.assertIn(delivery.prompt_leak(x), model_prompt.inspect_pair(data, text, x)["errors"])

    def test_no_asset_rules_in_clip(self):
        self.assertFalse(materials_for("clip"))
        self.assertFalse(materials_for("g7"))
        data = lib.read(ROOT / "examples/E03/E03-01.json")
        packet = runtime.creation_prompt(data, [], runtime.rule_plan(data))
        for text in ("grid-A.json", "character-four-grid", "FACE FRONT", "5000K", "headshot_master"):
            self.assertNotIn(text, packet)

    def test_still_prompt_excluded(self):
        path, data, _ = self.manifest()
        data["source_files"].append(dict(kind="still_prompt", path="still.md"))
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.verify(data, path.parent)

    def test_fresh_single_input_both_templates(self):
        for m in ["A", "B"]:
            job = lib.grid_job(self.book, self.root, "E03-LUO", m, variant="work", light="暖白" if m == "B" else None)
            self.assertEqual(job["image_inputs"], [str(self.root / "H1.png")])
            self.assertFalse(job["inherit_history"])
            self.assertNotIn("G1", str(job))

    def test_no_additional_input_or_look_image(self):
        self.sheet["dependencies"] = ["H1"]
        with self.assertRaisesRegex(ValueError, "one_visual_input_only"):
            self.resolve()
        self.sheet["dependencies"] = []
        self.person["approved_looks"]["work"] = "参照 @image2"
        with self.assertRaisesRegex(ValueError, "approved_text"):
            lib.grid_job(self.book, self.root, "E03-LUO", "A", variant="work")

    def test_master_missing_or_wrong_age(self):
        for val in ("G1", None):
            self.person["masters"]["default"] = val
            with self.assertRaises(ValueError):
                lib.grid_job(self.book, self.root, "E03-LUO", "A", variant="work")
        with self.assertRaisesRegex(ValueError, "required"):
            lib.grid_job(self.book, self.root, "E03-LUO", "A", variant="work", age="child")

    def test_direct_master_and_legacy_alias(self):
        self.request["uploads"][0]["id"] = "H1"
        with self.assertRaisesRegex(ValueError, "master_forbidden"):
            self.project()
        with self.assertRaisesRegex(ValueError, "master_forbidden"):
            delivery.legacy_guard(dict(assets=[dict(id="alias", sha256=self.master["sha256"])]), self.book)
        with self.assertRaisesRegex(ValueError, "master_forbidden"):
            delivery.writer_rows([dict(id="headshot_master")])
        self.sheet.update(file_path="H1.png", sha256=self.master["sha256"])
        self.sheet["quality_report"]["sha256"] = self.master["sha256"]
        with self.assertRaisesRegex(ValueError, "master_relabelled"):
            self.resolve()

    def test_runtime_g7_no_history(self):
        path, data, text = self.manifest()
        args = SimpleNamespace(registry=path.with_suffix(".sqlite"), clip="E03-01", revision="R1",
                               parallel=1, timeout=1, codex="unused")
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[path],
                                       episode_complete=True, registry=args.registry))
        authored = json.dumps(dict(execution_prompt=text, postproduction_notes=""))
        with patch.object(runtime, "launch", return_value=(authored, {"context_id": "mock"}, path)) as launch:
            result = runtime.run_direct(args)
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        launch.assert_called_once()
        packet = launch.call_args.args[2]
        self.assertIn("@image1", packet)
        for x in ["headshot_master", "H1.png", "quality_report", "FACE FRONT", "asset_index", "parent_asset_ids"]:
            self.assertNotIn(x, packet)
        with zipfile.ZipFile(result["g7_review_package"]["path"]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertNotIn(b"H1.png", b"".join(archive.read(name) for name in archive.namelist()))
        self.assertEqual(result["g7_review_package"]["g7_state"], "G7=NOT_RUN")

    def test_stale_asset_blocks_before_model(self):
        path, data, _ = self.manifest()
        args = SimpleNamespace(registry=path.with_suffix(".sqlite"), clip="E03-01", revision="R1",
                               parallel=1, timeout=1, codex="unused")
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[path],
                                       episode_complete=True, registry=args.registry))
        self.master["approval_status"] = "RETIRED"
        self.save()
        with patch.object(runtime, "launch") as launch:
            result = runtime.run_direct(args)
        self.assertIn("asset_not_approved", result["error"])
        launch.assert_not_called()

    def test_changed_dependency_snapshot(self):
        path, data, _ = self.manifest()
        self.master["approval_refs"] = ["SIM#new"]
        self.save()
        with self.assertRaisesRegex(ValueError, "dependency_changed"):
            delivery.verify(data, path.parent)
        # Archived review mode never follows host file pointers from an archive.
        delivery.verify(data, path.parent, frozen=True)

    def test_append_only_registration(self):
        record = self.root / "record.json"
        new = self.root / "v2.json"
        direct.write(record, dict(self.sheet, id="NEW", visual_version="NEW", approval_status="PROMPT"))
        register(self.index, record, new)
        self.assertEqual(len(lib.read(self.index)["assets"]), 2)
        self.assertEqual(len(lib.read(new)["assets"]), 3)
        with self.assertRaisesRegex(ValueError, "immutable"):
            register(new, record, self.root / "v3.json")

    def test_check_legacy_untagged_master_id_in_index(self):
        item = dict(id="legacy", owner="罗姨", reference="@img", kind="character")
        with self.assertRaisesRegex(ValueError, "master_forbidden"):
            delivery.legacy_guard({"assets": [item]}, [dict(item, reference_role="headshot_master")])

    def test_replace_master_retires_only_affected_approved_descendants(self):
        new = self.add("H2", lib.MASTER, origin="approved_headshot_import")
        rec = self.root / "head.json"
        direct.write(rec, new)
        target = self.root / "new-index.json"
        register(self.index, rec, target)
        updated = lib.read(target)
        self.assertEqual([r["approval_status"] for r in updated["assets"]], ["RETIRED", "RETIRED", "APPROVED"])
        self.assertEqual(lib.read(self.index)["assets"][0]["approval_status"], "APPROVED")
        job = lib.grid_job(updated, self.root, "E03-LUO", "A", variant="work")
        self.assertEqual(job["record"]["parent_asset_ids"], ["H2"])

    def test_material_loading_and_links(self):
        from visual_assets import MATERIALS
        import re
        for task in MATERIALS:
            self.assertEqual(bool(materials_for(task)), task not in ("g7", "clip"))
        for doc in lib.MODULE.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                self.assertTrue((doc.parent / link).is_file(), link)

    def test_schema_and_text_demo(self):
        import jsonschema
        schema = lib.read(ROOT / "schemas/asset_index.schema.json")
        for data in [self.book, lib.read(ROOT / "examples/asset-flow/asset_index.json"),
                     lib.read(lib.MODULE / "templates/inventory.json")]:
            jsonschema.validate(data, schema)
            lib.inventory(data)

    def test_untyped_source_cannot_embed_project_index(self):
        path, data, _ = self.manifest()
        data["source_files"].append(dict(kind="asset_mapping", path=self.index.name, sha256=lib.sha(self.index)))
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.verify(data, path.parent)

    def test_master_cannot_be_parent_of_still(self):
        self.add("S", "still", "L", dependencies=["H1"])
        with self.assertRaisesRegex(ValueError, "master_design_only"):
            self.resolve("S")

    def test_approved_look_change_invalidates_sheet(self):
        self.person["approved_looks"]["work"] = "另一套上衣"
        with self.assertRaisesRegex(ValueError, "look_changed"):
            self.project()

    def test_legacy_role_compatibility_does_not_erase_extra_clip_usage(self):
        item = dict(id="photo", kind="prop", owner="相框", reference="@image1", upload_slot=1,
                    mapping_status="CONFIRMED", purpose="画面左缘的相框")
        self.assertEqual(delivery.writer_rows([item])[0]["purpose"], item["purpose"])
