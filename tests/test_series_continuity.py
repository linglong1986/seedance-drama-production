"""Cross-episode and asset handoff regressions. All media and responses are synthetic."""
from types import SimpleNamespace
from unittest.mock import patch
import unittest

import test_delivery_integrity as clips
import test_visual_assets as sim
from test_visual_assets import delivery, lib, direct, runtime

UID = "E03-LUO"


class AssetHandoff(unittest.TestCase):
    def setUp(self):
        self.a = sim.Assets()
        self.a.setUp()
        self.addCleanup(self.a.doCleanups)

    def test_job_lists_every_required_check_for_the_selected_template(self):
        a = self.a
        for mode in ("A", "B"):
            job = lib.grid_job(a.book, a.root, UID, mode, variant="home")
            self.assertEqual(job["checks"], lib.checklist(job["record"]))
            row = a.make_sheet(mode, mode, "home")
            row["quality_report"]["checks"] = dict.fromkeys(job["checks"], "PASS")
            lib.qc(row)

    def test_media_numbering_is_per_type_and_alias_aware(self):
        a = self.a
        a.add("K1", "prop", "K", approved_attributes=["appearance"])
        uploads = a.request["uploads"]
        uploads.append(dict(id="K1", entity_id="K", reference="@图2", reference_role="appearance"))
        self.assertEqual([r["upload_slot"] for r in a.project()["assets"]], [1, 2])
        for first, second in (("@image2", "@image1"), ("@image1", "@图1"),
                              ("@图片1", "<<<image_1>>>"), ("@image1", "@image10")):
            uploads[0]["reference"], uploads[1]["reference"] = first, second
            with self.subTest(first=first, second=second), self.assertRaisesRegex(ValueError, "upload"):
                a.project()
        rows = [dict(kind=k, reference=r, upload_slot=i) for i, (k, r) in enumerate(
            [("character", "@图像1"), ("audio", "@音频1"), ("video", "<<<video_1>>>"), ("scene", "@image2")], 1)]
        delivery.verify_upload_order(rows)
        rows[1]["reference"] = "@audio2"
        with self.assertRaisesRegex(ValueError, "upload"):
            delivery.verify_upload_order(rows)

    def test_age_conflict_cannot_hide_an_older_or_younger_master(self):
        a = self.a
        a.person["age"] = a.master["visual_age"] = "青年"
        a.sheet["visual_age"] = "中年"
        with self.assertRaisesRegex(ValueError, "conflicting_visual_age"):
            a.project()
        a.sheet["visual_age"] = "青年"
        path, data, text = a.manifest()
        (a.root / data["final"]).write_text(text)
        self.assertIn("visual_voice_age_review", [i["code"] for i in direct.check(path)["review_required"]])
        self.assertIn("中年", data["dialogue"][0]["voice_ref"])

    def test_wrong_look_or_prop_version_cannot_be_bound(self):
        a = self.a
        event = {"entity_id": UID, "clip_id": "E03-01", "in": "home", "out": "home"}
        a.book["events"] = [event]
        with self.assertRaisesRegex(ValueError, "event_appearance_mismatch"):
            a.project()
        event.update({"in": "站立", "out": "站立", "appearance_variant": "home"})
        with self.assertRaisesRegex(ValueError, "event_appearance_mismatch"):
            a.project()
        event.update(appearance_variant="work")
        a.add("K1", "prop", "K", approved_attributes=["appearance"])
        a.add("K2", "prop", "K", approved_attributes=["appearance"])
        a.request["uploads"].append(dict(id="K1", entity_id="K", reference="@image2", reference_role="appearance"))
        a.book["events"].append({"clip_id": "E03-01", "entity_id": "K", "in": "干", "out": "干", "asset_ids": ["K2"]})
        with self.assertRaisesRegex(ValueError, "event_asset_mismatch"):
            a.project()

    def test_only_relevant_state_and_incoming_seam_invalidate_binding(self):
        a = self.a
        prior = {"entity_id": UID, "clip_id": "E02-02", "in": "干", "out": "干"}
        here = {"entity_id": UID, "clip_id": "E03-01", "in": "干", "out": "湿", "change_ref": "script#L2"}
        later = {"entity_id": UID, "clip_id": "E04-01", "in": "湿", "out": "湿"}
        a.book["events"] = [prior, here, later]
        path, data, _ = a.manifest()
        later["out"] = "换装"
        a.save()
        delivery.verify(data, path.parent)
        here["out"] = "半湿"
        a.save()
        with self.assertRaisesRegex(ValueError, "asset_dependency_changed"):
            delivery.verify(data, path.parent)
        here["out"] = "湿"
        prior["clip_id"] = "E02-03"
        a.save()
        with self.assertRaisesRegex(ValueError, "asset_dependency_changed"):
            delivery.verify(data, path.parent)

    def test_source_dialogue_quotes_do_not_hide_private_instructions(self):
        line = {"speaker": "陈雨", "text": "大头照。"}
        for value in ("陈雨：“大头照。”", "陈雨：大头照。", "陈雨说一次大头照。固定音色不变。",
                      "「大头照。」", '陈雨说"大头照。"'):
            delivery.validate_source(value, [line])
            with self.assertRaisesRegex(ValueError, "private_asset"):
                delivery.validate_source(value + " 另附 H1.png", [line])
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.validate_source("绑定母图：H1.png", [dict(speaker="陈雨", text="H1.png")])
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.validate_source('{"path":"H1.png"}', [dict(speaker="陈雨", text="H1.png")])
        delivery.validate_source('{"dialogue":[{"speaker":"陈雨","text":"大头照。"}]}', [line])
        with self.assertRaisesRegex(ValueError, "private_asset"):
            delivery.validate_source("图片路径为“H1.png”", [dict(speaker="陈雨", text="H1.png")])

    def test_current_event_explicit_reference_requires_exact_selected_files(self):
        a = self.a
        event = {"entity_id": UID, "clip_id": "E03-01", "in": {"appearance_variant": "work"},
                 "out": {"appearance_variant": "work"}, "asset_ids": ["G1"]}
        a.book["events"] = [event]
        a.project()
        event["appearance_variant"] = "home"
        with self.assertRaisesRegex(ValueError, "event_appearance_mismatch"):
            a.project()
        event["appearance_variant"] = "work"
        event["asset_ids"].append("G1")
        with self.assertRaisesRegex(ValueError, "event_asset_mismatch"):
            a.project()


class SeriesHandoff(unittest.TestCase):
    def setUp(self):
        self.t = clips.DeliveryTests()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.db = self.t.root / "registry.sqlite"

    def pair(self, *, approved=False, unchanged=False):
        cases = self.t.flashback()
        for i, (path, data, text, _) in enumerate(cases):
            episode = ("E03", "E04")[i]
            data["clip_id"] = episode + "-01"
            beat = next(x for x in data["source_files"] if x["kind"] == "episode_beats")
            file = path.parent / beat["path"]
            doc = direct.load(file)
            doc.update(episode_id=episode, clips=[dict(doc["clips"][i], clip_id=data["clip_id"])])
            direct.write(file, doc)
            beat["sha256"] = direct.digest(file)
            if i:
                if approved:
                    data["voice_exceptions"][0]["clip_id"] = data["clip_id"]
                    proof = path.parent / "approval.md"
                    proof.write_text(proof.read_text().replace("E03-02", "E04-01"))
                    data["source_files"][-1]["sha256"] = direct.digest(proof)
                else:
                    del data["voice_exceptions"]
                if unchanged:
                    profile = data["source_files"][4]
                    data["dialogue"][0]["voice_ref"] = cases[0][1]["dialogue"][0]["voice_ref"]
                    voice = path.parent / profile["path"]
                    voice.write_bytes((cases[0][0].parent / profile["path"]).read_bytes())
                    profile["sha256"] = direct.digest(voice)
                    cases[i] = (path, data, text.replace("清亮的青年女声", "温厚的中年女声"), None)
            direct.write(path, data)
        return cases

    def register(self, cases):
        return direct.dispatch(SimpleNamespace(action="register", registry=self.db, group="test",
                                               manifests=[r[0] for r in cases], episode_complete=True))

    def test_cross_episode_voice_drift_rolls_back_in_both_orders(self):
        pair = self.pair()
        for rows in (pair, pair[::-1]):
            with self.assertRaisesRegex(ValueError, "voice_baseline_changed"):
                self.register(rows)
            self.assertEqual(direct.dispatch(SimpleNamespace(action="summary", registry=self.db))["tasks"], [])
        self.register(pair[:1])
        with self.assertRaisesRegex(ValueError, "voice_baseline_changed"):
            self.register(pair[1:])

    def test_legacy_registry_without_cached_locks_is_checked_before_creation(self):
        from contextlib import closing
        pair = self.pair()
        with closing(direct.connect(self.db)) as db:
            for path, data, _, _ in pair:
                db.execute("""INSERT INTO direct_tasks(clip, revision, manifest, source_hash, state)
                              VALUES (?,?,?,?,'QUEUED')""",
                           (data["clip_id"], data["revision"], str(path), direct.digest(path)))
        args = SimpleNamespace(registry=self.db, clip="E04-01", revision=pair[1][1]["revision"])
        with patch.object(runtime, "launch") as launch, self.assertRaisesRegex(ValueError, "voice_baseline_changed"):
            runtime.run_direct(args)
        launch.assert_not_called()

    def test_verified_cross_episode_exception_can_run_in_reverse(self):
        r, worker, _ = self.t.freeze(self.pair(approved=True)[::-1])
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(r["state"], "AWAITING_EXTERNAL_G7", r)

    def test_explicit_handoff_waits_then_resumes_without_rewriting(self):
        pair = self.pair(unchanged=True)
        old, new = pair
        new[1]["continuity"]["previous_episode"] = {"clip_id": "E03-01", "revision": old[1]["revision"]}
        direct.write(new[0], new[1])
        self.register(pair)
        args = SimpleNamespace(registry=self.db, clip="E04-01", revision=new[1]["revision"],
                               parallel=1, timeout=1, codex="unused")
        with patch.object(runtime, "launch") as launch:
            self.assertEqual(runtime.run_direct(args)["state"], "AWAITING_PREVIOUS_EPISODE")
            launch.assert_not_called()
        r, worker, _ = self.t.freeze(pair)
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(r["state"], "AWAITING_EXTERNAL_G7", r)

    def test_legacy_profiles_still_lock_verbatim_text_across_episodes(self):
        pair = self.pair()
        for path, data, _, _ in pair:
            data["source_files"] = [r for r in data["source_files"] if r["kind"] != "voice_profiles"]
            direct.write(path, data)
        with self.assertRaisesRegex(ValueError, "voice_version_changed"):
            self.register(pair)

    def test_same_voice_text_does_not_hide_a_changed_roster(self):
        pair = self.pair(unchanged=True)
        path, data, _, _ = pair[1]
        item = next(s for s in data["source_files"] if s["kind"] == "voice_profiles")
        file = path.parent / item["path"]
        roster = direct.load(file)
        roster["profiles"][0]["register"] = "高音区"
        direct.write(file, roster)
        item["sha256"] = direct.digest(file)
        direct.write(path, data)
        with self.assertRaisesRegex(ValueError, "voice_baseline_changed"):
            self.register(pair)

    def test_wrong_exception_hash_blocked_across_episodes(self):
        pair = self.pair(approved=True)
        pair[1][1]["voice_exceptions"][0]["base_sha256"] = "f" * 64
        direct.write(pair[1][0], pair[1][1])
        with self.assertRaisesRegex(ValueError, "voice_baseline_changed"):
            self.register(pair)

    def test_failed_previous_episode_stops_later_clip_even_if_requested_first(self):
        from copy import deepcopy
        pair = self.pair(unchanged=True)
        old, entry = pair
        path, data, text, _ = entry
        extra = deepcopy(data)
        extra.update(clip_id="E04-02", final="extra.txt")
        extra["source_files"] = [s for s in extra["source_files"] if s.get("kind") != "episode_beats"]
        other = (path.parent / "extra.json", extra, text, None)
        data["continuity"]["previous_episode"] = {"clip_id": "E03-01", "revision": old[1]["revision"]}
        failed = (*old[:2], old[2].replace("今天就到这儿。", "回去吧。"), None)
        result, worker, _ = self.t.freeze([failed, other, entry])
        self.assertEqual(worker.call_count, 1)
        self.assertEqual(result["state"], "AWAITING_PREVIOUS_EPISODE")
        tasks = direct.dispatch(SimpleNamespace(action="summary", registry=self.db))["tasks"]
        self.assertEqual([r["state"] for r in tasks], ["FAILED", "QUEUED", "QUEUED"])

    def test_gap_needs_traceable_evidence_and_never_mutates_the_old_clip(self):
        pair = self.pair(unchanged=True)
        old, new = pair
        link = {"clip_id": "E03-01", "revision": old[1]["revision"]}
        new[1]["continuity"].update(previous_episode=link)
        new[1]["continuity"]["in"] = "翌日再开门。"
        with self.assertRaisesRegex(ValueError, "episode_state_jump_without_evidence"):
            self.t.freeze(pair)
        self.assertEqual((old[0].parent / old[1]["final"]).read_text().strip(), old[2].strip())
        self.assertFalse((new[0].parent / new[1]["final"]).exists())

    def test_invalid_time_skip_reference_rejected(self):
        pair = self.pair(unchanged=True)
        old, new = pair
        new[1]["continuity"].update(previous_episode=dict(clip_id="E03-01", revision=old[1]["revision"],
                                                        gap_refs=["SOURCE-01#L999"]))
        new[1]["continuity"]["in"] = "翌日再开门。"
        with self.assertRaisesRegex(ValueError, "episode_gap_evidence_locator_out_of_range"):
            self.t.freeze(pair)

    def test_three_episode_handoff_and_approved_time_skip(self):
        import shutil
        pair = self.pair(unchanged=True)
        first, second = pair
        second[1]["continuity"]["previous_episode"] = {"clip_id": "E03-01", "revision": first[1]["revision"]}
        base = self.t.root / "E05-01"
        shutil.copytree(second[0].parent, base)
        path = base / second[0].name
        data = direct.load(path)
        data.update(clip_id="E05-01")
        beat = next(s for s in data["source_files"] if s["kind"] == "episode_beats")
        file = base / beat["path"]
        file.write_text(file.read_text().replace("E04", "E05"))
        beat["sha256"] = direct.digest(file)
        proof = base / "transition.md"
        proof.write_text("次日收工，打烊前交回围裙。")
        data["source_files"].append(dict(path=proof.name, kind="locked_script", sha256=direct.digest(proof)))
        data["continuity"]["previous_episode"] = dict(clip_id="E04-01", revision=second[1]["revision"],
                                                         gap_refs=[f"SOURCE-{len(data['source_files']):02d}#L1"])
        r, worker, _ = self.t.freeze(pair + [(path, data, second[2], None)])
        self.assertEqual(worker.call_count, 3)
        self.assertEqual(r["state"], "AWAITING_EXTERNAL_G7", r)
        self.assertFalse(r["production_release"])

    def test_circular_dependencies_are_rejected_atomically(self):
        pair = self.pair(unchanged=True)
        for path, data, _, _ in pair:
            prior = "E04-01" if data["clip_id"] == "E03-01" else "E03-01"
            data["continuity"]["previous_episode"] = dict(clip_id=prior, revision="R1")
            direct.write(path, data)
        with self.assertRaisesRegex(ValueError, "cyclic_episode_handoff"):
            self.register(pair)
