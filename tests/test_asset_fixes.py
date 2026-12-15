"""Regression cases for the production handoff. All files and creator responses are synthetic."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
import zipfile

import test_visual_assets as sim
import asset_delivery as delivery
import asset_library as lib
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
import visual_assets

UID = "E03-LUO"


class AssetFixes(unittest.TestCase):
    def setUp(self):
        self.a = sim.Assets()
        self.a.setUp()
        self.addCleanup(self.a.doCleanups)
        self.base = self.a.root

    def register(self, path, data):
        direct.write(path, data)
        args = SimpleNamespace(registry=path.with_suffix(".sqlite"), clip=data["clip_id"],
                               revision=data["revision"], parallel=1, timeout=1, codex="unused")
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[path],
                                        episode_complete=True, registry=args.registry))
        return args

    def test_gpt_default_enlarged_front_from_clavicles_no_history(self):
        a = self.a
        for origin in ("original_headshot", "approved_headshot_import"):
            a.master["origin"] = origin
            job = lib.grid_job(a.book, self.base, UID, variant="home")
            self.assertEqual(job["engine"], "GPT Image")
            self.assertEqual(job["image_inputs"], [str(self.base / "H1.png")])
            self.assertIs(job["inherit_history"], False)
            self.assertEqual(job["record"]["template_id"], "B")
            front = next(s for s in job["prompt"].splitlines() if s.startswith("右下 BODY FRONT"))
            for term in ("整体等比放大", "锁骨下方", "头、脸和颈部完全在画外", "完整鞋底", "15%"):
                self.assertIn(term, front)
            self.assertNotIn("露一小段", job["prompt"])
            self.assertIn("左下 BACK", job["prompt"])
            self.assertEqual(job["preferred_output"], {"aspect_ratio": "9:16", "resolution": "2K"})

    def test_crop_check_required_for_approved_B(self):
        a = self.a
        b = a.make_sheet("G2", "B")
        checks = b["quality_report"]["checks"]
        for item in ("front_enlarged", "front_below_clavicles", "no_face_or_neck", "full_shoes"):
            checks[item] = "FAIL"
            with self.assertRaisesRegex(ValueError, "quality_checks_failed"):
                a.resolve("G2")
            checks[item] = "PASS"
        retry = lib.grid_job(a.book, self.base, UID, variant="work")
        self.assertEqual(retry["record"]["light"], "暖白")
        explicit = lib.grid_job(a.book, self.base, UID, "B", variant="work")
        self.assertEqual(explicit["record"]["light"], "暖白")
        override = lib.grid_job(a.book, self.base, UID, "B", variant="work", light="冷白")
        self.assertEqual(override["record"]["light"], "冷白")
        self.assertEqual(retry["record"]["parent_asset_ids"], ["H1"])

    def test_legacy_master_and_unverifiable_photo_blocked_before_registration(self):
        a = self.a
        path, data, _ = a.manifest()
        for key in ("HEAD-001-V1", "opaque"):
            item = dict(id=key, kind="character", owner="罗姨", reference="@image1", upload_slot=1,
                        mapping_status="CONFIRMED", file_path="H1.png", sha256=a.master["sha256"])
            index = self.base / "legacy.json"
            direct.write(index, [item])
            data.update(assets=[item], asset_index={"path": index.name, "sha256": lib.sha(index)})
            with self.assertRaisesRegex(ValueError, "headshot_master_forbidden"):
                self.register(path, data)
        item.pop("file_path")
        direct.write(index, [item])
        data["asset_index"]["sha256"] = lib.sha(index)
        with self.assertRaisesRegex(ValueError, "legacy_visual_requires_migration"):
            self.register(path, data)
        with self.assertRaisesRegex(ValueError, "legacy_visual_requires_migration"):
            runtime.creation_prompt(data, [], runtime.rule_plan(data))

    def test_untyped_text_preview_cannot_be_dispatched(self):
        path, data, text = self.a.manifest()
        data.pop("asset_index")
        data["assets"] = [dict(id="old", owner="罗姨", kind="character", reference="@image1",
                               upload_slot=1, mapping_status="CONFIRMED")]
        direct.write(path, data)
        (self.base / data["final"]).write_text(text)
        report = direct.check(path)
        self.assertIn("legacy_visual_review_only", {i["code"] for i in report["review_required"]})
        self.assertFalse(report["production_release"])
        with self.assertRaisesRegex(ValueError, "legacy_visual_requires_migration"):
            self.register(path, data)

    def test_nested_image_fields_never_reach_creator(self):
        path, data, _ = self.a.manifest()
        for payload in ({"image_inputs": ["H1.png"]}, {"extra": [{"referenceImages": ["alias"]}]},
                        {"note": "另参照 H1.png"}, {"image_paths": ["portrait"]}):
            dirty = dict(data, **payload)
            with self.assertRaisesRegex(ValueError, "private_asset"):
                runtime.creation_prompt(dirty, [], runtime.rule_plan(dirty))
            with self.assertRaisesRegex(ValueError, "private_asset"):
                self.register(path, dirty)
        src = self.base / "hidden.md"
        direct.write(src, {"metadata": {"grid_job": {}}})
        data["source_files"].append(dict(kind="director_design", path=src.name, sha256=lib.sha(src)))
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.verify(data, self.base)

    def test_master_filename_id_and_hash_block_both_outputs(self):
        path, data, text = self.a.manifest()
        for token in ("H1.png", "HEAD-001-V1", self.a.master["sha256"], "identity.webp"):
            dirty = text + "\n另参照 " + token
            (self.base / data["final"]).write_text(dirty)
            self.assertIn("headshot_master_forbidden", {e["code"] for e in direct.check(path)["errors"]})
            self.assertIn("headshot_master_forbidden", model_prompt.inspect_pair(data, text, dirty)["errors"])
        self.assertIsNone(delivery.prompt_leak("「打开 H1.png」", [dict(text="打开 H1.png")]))

    def test_whole_grid_needs_positive_entry_specific_evidence(self):
        a = self.a
        yes = a.request["grid_support"][lib.GRID]
        for bad in ("不支持", "SUPPORTED", {}, dict(yes, entry="OTHER"), dict(yes, status="UNKNOWN"),
                    dict(yes, evidence="未确认#2"), dict(yes, evidence="")):
            a.request["grid_support"][lib.GRID] = bad
            with self.assertRaisesRegex(ValueError, "support_unverified"):
                a.project()

    def test_reference_tag_matches_media(self):
        for bad in ("@audio1", "@视频1", "<<<video_1>>>", "@image0"):
            self.a.request["uploads"][0]["reference"] = bad
            with self.assertRaisesRegex(ValueError, "reference_kind_mismatch"):
                self.a.project()
        for good in ("@image1", "@图片1", "<<<image_1>>>"):
            self.a.request["uploads"][0]["reference"] = good
            self.a.project()

    def test_costume_not_identity_and_mixed_use_blocked(self):
        a = self.a
        a.add("C1", "costume", approved_attributes=["costume"])
        a.request["uploads"][0].update(id="C1", reference_role="costume")
        path, data, bad = a.manifest()
        valid = bad.replace("面部身份", "仅服装")
        (self.base / data["final"]).write_text(valid)
        self.assertEqual(direct.check(path)["errors"], [])
        for dirty in (bad, valid.replace("仅服装", "仅服装，兼作面部身份")):
            (self.base / data["final"]).write_text(dirty)
            self.assertIn("asset_role_mismatch", {e["code"] for e in direct.check(path)["errors"]})
            self.assertIn("asset_role_mismatch:C1", model_prompt.inspect_pair(data, dirty, dirty)["errors"])

    def panel(self, key, label):
        return self.a.add(key, lib.PANEL, panel=label, appearance_variant="work", parent_asset_ids=["G1"],
                          parent_sha256=self.a.sheet["sha256"], approved_attributes=["identity"], visual_version="V1")

    def test_panel_rights_cannot_exceed_parent(self):
        self.a.sheet["approved_attributes"] = ["appearance"]
        self.panel("P1", "FACE FRONT")
        with self.assertRaisesRegex(ValueError, "panel_role_escalation"):
            self.a.resolve("P1")

    def test_panel_and_age_versions_are_independent(self):
        self.panel("P1", "FACE FRONT")
        p2 = self.panel("P2", "FACE SIDE")
        self.a.add("Hchild", lib.MASTER, age_stage="child", visual_version="H1", origin="original_headshot")
        self.assertIn("P2", lib.inventory(self.a.book))
        p2["panel"] = "FACE FRONT"
        with self.assertRaisesRegex(ValueError, "duplicate_or_missing_version"):
            self.a.resolve("P1")

    def test_replacement_blocks_old_jobs_binds_and_export_but_not_frozen_review(self):
        a = self.a
        path, data, text = a.manifest()
        args = self.register(path, data)
        response = json.dumps(dict(execution_prompt=text, postproduction_notes=""))
        with patch.object(runtime, "launch", return_value=(response, {"context_id": "mock"}, path)):
            self.assertEqual(runtime.run_direct(args)["state"], "AWAITING_EXTERNAL_G7")
        rec = self.base / "head.json"
        direct.write(rec, a.add("H2", lib.MASTER, origin="original_headshot"))
        new = self.base / "v2.json"
        visual_assets.register(a.index, rec, new)
        for call in (lambda: lib.grid_job(lib.read(a.index), self.base, UID, variant="work"),
                     lambda: delivery.projection(a.index, "E09-01", a.request),
                     lambda: delivery.verify(data, self.base),
                     lambda: runtime.export_episode_review_package(args, None, None, None, None)):
            with self.assertRaisesRegex(ValueError, "superseded_headshot"):
                call()
        delivery.verify(data, self.base, frozen=True)
        self.assertEqual(lib.grid_job(lib.read(new), self.base, UID, variant="work")["record"]["parent_asset_ids"], ["H2"])
        (self.base / lib.ACTIVE).unlink()
        with self.assertRaisesRegex(ValueError, "ledger_missing"):
            lib.grid_job(lib.read(new), self.base, UID, variant="work")

    def test_null_digest_filled_wrong_digest_rejected(self):
        row = lib.read(lib.MODULE / "templates/master-record.json")
        row.update(entity_id=UID, file_path="H1.png", approval_status="PENDING")
        rec = self.base / "head.json"
        direct.write(rec, row)
        dst = self.base / "out.json"
        visual_assets.register(self.a.index, rec, dst)
        self.assertEqual(lib.read(dst)["assets"][-1]["sha256"], self.a.master["sha256"])
        direct.write(rec, dict(row, sha256="f" * 64))
        with self.assertRaisesRegex(ValueError, "hash_changed"):
            visual_assets.register(self.a.index, rec, self.base / "bad.json")

    def test_age_from_entity_reaches_writer_without_changing_voice(self):
        a = self.a
        a.person.update(age="儿童", masters={"child": "H1"})
        a.master["age_stage"] = a.sheet["age_stage"] = "child"
        path, data, text = a.manifest()
        (self.base / data["final"]).write_text(text)
        row = delivery.writer_rows(data["assets"])[0]
        self.assertEqual((row["age_stage"], row["visual_age"]), ("child", "儿童"))
        self.assertIn("visual_voice_age_review", {r["code"] for r in direct.check(path)["review_required"]})
        self.assertIn("中年", lib.read(path)["dialogue"][0]["voice_ref"])

    def test_child_and_adult_cannot_share_one_identity_binding(self):
        a = self.a
        a.add("Hchild", lib.MASTER, age_stage="child", origin="original_headshot")
        a.person["masters"]["child"] = "Hchild"
        job = lib.grid_job(a.book, self.base, UID, "A", age="child", variant="work")
        row = job["record"]
        grid = a.add("Gchild", row.pop("asset_type"), approved_attributes=["identity"], **row)
        grid["quality_report"].update(job["review_target"])
        a.request["uploads"].append(dict(a.request["uploads"][0], id="Gchild", reference="@image2"))
        with self.assertRaisesRegex(ValueError, "conflicting_age_stages"):
            a.project()

    def test_outfit_cannot_change_lighting_or_layout(self):
        a = self.a
        for words in ("改用左侧45°单硬光", "左下背身右下正面", "bottom right", "5000K", "换脸"):
            a.person["approved_looks"]["work"] = "哑光夹克。" + words
            a.sheet["look_sha256"] = lib.fingerprint(a.person["approved_looks"]["work"])
            with self.assertRaisesRegex(ValueError, "approved_text"):
                lib.grid_job(a.book, self.base, UID, variant="work")
            with self.assertRaisesRegex(ValueError, "approved_text"):
                a.resolve()
        with self.assertRaisesRegex(ValueError, "light_color"):
            lib.grid_spec("B", "左下换色")

    def test_outfit_source_cannot_supply_head(self):
        for first, second in [(["face"], ["costume", "hair"]), (["face"], ["headpiece"]),
                              (["costume"], ["face"]), (["face", "body"], ["footwear"])]:
            with self.assertRaises(ValueError):
                lib.design_roles([dict(id="one", roles=first), dict(id="two", roles=second)])

    def test_image_bytes_do_not_pass_as_audio_or_video(self):
        for kind, uid in (("audio", UID), ("video", "L")):
            row = self.a.add(kind, kind, uid)
            row["quality_report"]["method"] = "MEDIA_REVIEW"
            with self.assertRaisesRegex(ValueError, "undecodable"):
                self.a.resolve(kind)

    def test_decodable_audio_and_video_samples(self):
        audio = self.base / "sample.wav"
        with wave.open(str(audio), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            f.writeframes(b"\0\0" * 800)
        movie = self.base / "sample.avi"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:d=0.2",
                        "-c:v", "mpeg4", str(movie)], timeout=20, check=True)
        for kind, path in (("audio", audio), ("video", movie)):
            lib.validate_file(self.base, dict(id="test", asset_type=kind, sha256=lib.sha(path), file_path=path.name))

    def test_remote_event_not_blocking_current_clip_or_grid(self):
        a = self.a
        a.book["events"] = [{"entity_id": "K", "clip_id": "E44-01", "in": "桌上", "out": "桌上"},
                            {"entity_id": "K", "clip_id": "E44-02", "in": "包里", "out": "包里"}]
        lib.grid_job(a.book, self.base, UID, variant="work")
        a.project()
        with self.assertRaisesRegex(ValueError, "state_jump"):
            delivery.projection(a.index, "E44-02", a.request)
        with self.assertRaisesRegex(ValueError, "state_jump"):
            lib.inventory(a.book)
        a.book["assets"].append(dict(id="K3", asset_type="invalid", entity_id="K"))
        a.project()

    def test_bound_grid_to_compact_prompt_and_frozen_package(self):
        a = self.a
        source = sim.ROOT / "examples/E04-01"
        data = lib.read(source / "manifest.json")
        data["delivery"] = "model_prompt"
        for s in data["source_files"]:
            s["path"] = str(source / s["path"])
        a.person["name"] = "母亲"
        a.save()
        raw, path = self.base / "raw.json", self.base / "bound.json"
        direct.write(raw, data)
        delivery.bind(a.index, raw, a.request, path)
        mapping = "母亲人物参考：@image1；面部身份"
        text = (source / data["final"]).read_text().replace("纯文字生成。", mapping)
        compact = mapping + "\n" + (source / "model_prompt.txt").read_text()
        args = self.register(path, lib.read(path))
        result = json.dumps(dict(execution_prompt=text, postproduction_notes="", model_prompt=compact))
        with patch.object(runtime, "launch", return_value=(result, {"context_id": "mock"}, path)) as call:
            report = runtime.run_direct(args)
        self.assertEqual(report["state"], "AWAITING_EXTERNAL_G7", report)
        self.assertEqual(report["model_delivery"]["status"], "DRAFT")
        self.assertNotIn("binding", report["model_delivery"])
        self.assertIn(mapping, call.call_args.args[2])
        with zipfile.ZipFile(report["g7_review_package"]["path"]) as z:
            self.assertIsNone(z.testzip())
            content = b"\n".join(z.read(name) for name in z.namelist())
            for token in (b"H1.png", b"headshot_master", b"soul_cinematic", b"image_inputs"):
                self.assertNotIn(token, content)
            self.assertTrue(any(name.endswith("/model_prompt.txt") for name in z.namelist()))
