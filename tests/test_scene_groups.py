"""One production policy. Use real planning, registry, freezing and export with an offline writer."""
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import scene_plan
from direct_batch import run_batch


class GroupBatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "group.sqlite"
        shutil.copytree(ROOT / "examples/E03", self.root, dirs_exist_ok=True)
        self.order = ["E03-01", "E03-02", "E03-03", "E03-04"]
        beats = self.root / "beats.json"
        plan = direct.load(beats)
        plan["clips"] += [dict(b, clip_id=c) for b, c in zip(plan["clips"], self.order[2:])]
        plan["clips"][1]["last_size"] = "全景"
        plan["clips"][2]["first_size"] = "中景"
        direct.write(beats, plan)
        self.paths = []
        self.responses = {}
        for name, clips in [("A", self.order[:2]), ("B", self.order[2:])]:
            scene = self.root / (name + ".json")
            source = direct.load(self.root / "scene.json")
            if name == "B":
                # A separate synthetic scene with independent starting conditions.
                source["gap_refs"] = {key: "SOURCE-01#L1" for key in source["initial"]}
            paths = []
            for row, clip in zip(source["clips"], clips):
                original = row["clip_id"]
                row["clip_id"] = clip
                data = direct.load(self.root / (original + ".json"))
                data.update(clip_id=clip, final=clip + ".new.txt", delivery="model_prompt")
                next(s for s in data["source_files"] if s["kind"] == "episode_beats")["sha256"] = direct.digest(beats)
                path = self.root / (clip + ".source.json")
                direct.write(path, data)
                paths.append(path)
                texts = [(self.root / (original + ext)).read_text(encoding="utf-8")
                         for ext in (".txt", ".model.txt")]
                if clip == "E03-02":
                    texts = [text.replace("双人中景", "双人全景") for text in texts]
                self.responses[clip] = json.dumps(dict(execution_prompt=texts[0], model_prompt=texts[1],
                                                       postproduction_notes=""))
            direct.write(scene, source)
            self.paths.extend(map(Path, scene_plan.plan_scene(scene, paths, write=True)["manifests"]))

    def batch(self, hook, **kwargs):
        def offline(codex, role, packet, directory, timeout, **options):
            clip = direct.load(directory / "manifest.json")["clip_id"]
            hook(clip)
            return self.responses[clip], dict(context_id=directory.name), directory / "mock"

        kwargs.setdefault("scene_size", 1)  # This fixture simulates one isolated CLI reply per clip.
        with patch.object(runtime, "launch", side_effect=offline):
            return run_batch(self.db, self.paths[::-1], **kwargs)

    def test_write_in_playback_order_and_report_one_video_candidate_per_group(self):
        seen = []
        result = self.batch(seen.append)
        self.assertEqual(result["pending"], [], result)
        self.assertEqual([r["clip_id"] for r in result["clips"]], self.order)
        self.assertEqual(seen, self.order)
        self.assertEqual(result["deferred"], [])
        self.assertEqual(result["canvas_ready"], ["E03-01", "E03-03"])
        self.assertEqual(result["canvas_pending"], ["E03-02", "E03-04"])
        self.assertFalse(result["production_release"])
        self.assertEqual([g["clips"] for g in result["scene_groups"]], [self.order[:2], self.order[2:]])
        packages = {r["episode_package"] for r in result["clips"] if "episode_package" in r}
        self.assertEqual(len(packages), 1)
        with zipfile.ZipFile(packages.pop()) as z:
            self.assertEqual(json.loads(z.read("核验/episode_rhythm.json"))["order"], self.order)
        with closing(direct.connect(self.db)) as db:
            groups = [direct.get_task(db, c, "R1")["group_id"] for c in self.order]
        self.assertEqual(groups, ["scene:E03-01"] * 2 + ["scene:E03-03"] * 2)
        # One take was submitted, the other group remains independently actionable.
        direct.write(self.root / "A.handoffs.json", {"scene_sha256": direct.digest(self.root / "A.json"),
                                                    "clips": {"E03-01": {"in_progress": True}}})
        after = self.batch(seen.append)
        self.assertEqual(len(seen), 4)
        self.assertEqual(after["canvas_ready"], ["E03-03"])
        self.assertEqual(after["scene_groups"][0]["reason"], "awaiting_video")

    def test_failed_group_stops_locally_and_never_auto_retries(self):
        seen = []

        def fail(clip):
            seen.append(clip)
            if clip == "E03-01":
                raise ValueError("synthetic_writer_failure")

        for _ in range(2):
            result = self.batch(fail)
            self.assertEqual(result["pending"], self.order[:2], result)
            self.assertEqual(result["clips"][1]["state"], "AWAITING_GROUP_CLIP")
            self.assertEqual(result["canvas_ready"], ["E03-03"])
        self.assertCountEqual(seen, ["E03-01", "E03-03", "E03-04"])

    def test_registration_rejects_clip_id_unreadable_by_g7(self):
        manifest = self.paths[0]
        direct.write(manifest, dict(direct.load(manifest), clip_id="S01-01"))
        with self.assertRaisesRegex(ValueError, "requires_E_number"):
            direct.dispatch(SimpleNamespace(action="register", registry=self.db,
                                            group="test", manifests=[manifest]))
        with closing(direct.connect(self.db)) as db:
            self.assertFalse(db.execute("SELECT * FROM direct_tasks").fetchall())

    def test_conflicting_voices_block_writing_and_retry_in_same_episode(self):
        old, new = "温厚的中年女声，普通话", "清脆而高亢的女声，普通话"
        for path in self.paths[2:]:
            data = direct.load(path)
            for item in data["source_files"]:
                if item["kind"] in ("voice_profiles", "locked_script"):
                    other = self.root / ("alt-" + item["path"])
                    text = (self.root / item["path"]).read_text(encoding="utf-8")
                    other.write_text(text.replace(old, new), encoding="utf-8")
                    item.update(path=other.name, sha256=direct.digest(other))
            data["dialogue"][0]["voice_ref"] = new
            direct.write(path, data)
        for _ in range(2):
            result = self.batch(self.fail)
            self.assertEqual(result["canvas_ready"], [])
            self.assertEqual(result["pending"], self.order)
            for row in result["clips"]:
                self.assertEqual(row["state"], "BLOCKED")
                self.assertIn("inconsistent_episode_voice", row["error"])
        self.assertFalse(list(self.root.rglob("*.zip")))

    def test_export_retry_rechecks_frozen_clips_without_rewriting(self):
        self.paths = [self.single_episode("E02")]
        calls = []
        with patch.object(runtime, "export_episode_review_package", side_effect=ValueError("export_error")):
            for _ in range(2):
                result = self.batch(calls.append)
                self.assertEqual(result["episode_export_errors"], {"E02": "export_error"})
                self.assertFalse(result["canvas_ready"])
                self.assertNotIn("binding", result["clips"][0])
        result = self.batch(calls.append)
        self.assertEqual(calls, ["E02-01"])
        self.assertEqual(result["episode_export_errors"], {})
        self.assertEqual(result["canvas_ready"], ["E02-01"])
        self.assertTrue(zipfile.is_zipfile(result["clips"][0]["episode_package"]))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_serial_example_requires_full_order_and_accepted_final_take(self):
        try:
            import cv2, PIL
        except ImportError:
            self.skipTest("media tests need OpenCV and Pillow")
        import asset_delivery as assets
        import asset_library as library
        import episode_delivery as ep
        import seam_frame as frame
        import visual_assets

        root = self.root
        shutil.copytree(ROOT / "examples/serial-flow", root, dirs_exist_ok=True)
        a, b = "E06-01", "E06-02"
        scene = root / "scene.json"
        self.paths = list(map(Path, scene_plan.plan_scene(
            scene, [root / (clip + ".json") for clip in (a, b)], write=True)["manifests"]))
        self.responses[a], self.responses[b] = self.responses["E03-01"], self.responses["E03-04"]
        first = self.batch(lambda _: None)
        self.assertEqual(first["canvas_ready"], [a], first)
        self.assertIn("draft_prompt", first["clips"][1])
        self.assertNotIn("binding", first["clips"][1])
        log = dict(scene_sha256=direct.digest(scene), clips={}, links={})
        ledger = root / "scene.handoffs.json"

        def scan(name, clips):
            job, qc = root / (name + ".json"), root / name
            direct.write(job, dict(registry=self.db.name, groups=[dict(id="E06", clips=clips)]))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(ep.scan(job, qc), 0, output.getvalue())
            review = direct.load(qc / "review.template.json")
            for clip, row in review["E06"].items():
                row.update(burned="NOT_SEEN", actual_ms={"D01": [0, 1900]} if clip == a else {"D02": [4000, 5900]})
            direct.write(qc / "review.json", review)
            return job, qc, qc / "review.json"

        def receive(index, result, color):
            row = result["clips"][index]
            clip, binding = row["clip_id"], row["binding"]
            video = root / (clip + ".mp4")
            frame.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=96x128:r=10:d=8",
                      "-f", "lavfi", "-i", "sine=duration=8", "-c:v", "mpeg4", "-c:a", "aac", str(video))
            item = dict(manifest=self.paths[index].name, video=video.name, binding=binding)
            args = scan(clip + "-qc", [item])
            log["clips"][clip] = dict(video=video.name, sha256=direct.digest(video), accepted=True,
                group="E06", scan=args[1].name + "/scan.json", review=args[1].name + "/review.json", binding=binding)
            direct.write(ledger, log)
            return item, args

        item_a, partial = receive(0, first, "blue")
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "order_or_coverage"):
            ep.report(*partial)
        pic = root / "AB.png"
        frame.make(root / item_a["video"], pic, a, b, 77, 0, [], scene=scene, registry=self.db,
                   no_heads_confirmed_by="SIM")
        sha = direct.digest(pic)
        log["links"][b] = dict(frame="AB.json", sha256=sha, reviewed=True)
        direct.write(ledger, log)
        asset = direct.load(root / "still.template.json")
        asset.update(approval_refs=["sim#2"], approval_status="APPROVED",
                     quality_report=dict(method="IMAGE_REVIEW", reviewer="SIM", sha256=sha,
                                         checks=dict.fromkeys(library.checklist(asset), "PASS")))
        direct.write(root / "still.json", asset)
        index = root / "approved.json"
        visual_assets.register(root / "assets.json", root / "still.json", index)
        self.revise(1, "R2")
        bound = root / "E06-02.R2.json"
        assets.bind(index, self.paths[1], direct.load(root / "uploads.json"), bound)
        self.paths[1] = bound
        mapping = assets.binding_line(direct.load(bound)["assets"][0])
        response = json.loads(self.responses[b])
        response["execution_prompt"] = response["execution_prompt"].replace("纯文字生成。", mapping)
        response["model_prompt"] = mapping + "\n" + response["model_prompt"]
        self.responses[b] = json.dumps(response)
        calls = []
        second = self.batch(calls.append)
        self.assertEqual(calls, [b])
        self.assertEqual(second["canvas_ready"], [b], second)
        self.assertEqual(second["clips"][1]["canvas_gate"]["state"], "FRAME_BOUND")
        item_b, _ = receive(1, second, "green")
        reverse = scan("reverse", [item_b, item_a])
        full = scan("full", [item_a, item_b])
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "order_or_coverage"):
            ep.report(*reverse)
        for accepted, used, error in [(False, sha, "continuity_review_required"), (True, "0"*64, "stale_chain")]:
            log["clips"][b].update(accepted=accepted, used_frame_sha256=used)
            direct.write(ledger, log)
            with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, error):
                ep.report(*full)
            self.assertFalse((full[1] / "交付").exists())
        log["clips"][b]["used_frame_sha256"] = sha
        direct.write(ledger, log)
        with redirect_stdout(StringIO()):
            ep.report(*full)
        folder = full[1] / "交付"
        page = (folder / "index.html").read_text(encoding="utf-8")
        self.assertIn("整集交付", page)
        for item in (item_a, item_b):
            self.assertIn('href="../../' + item["video"] + '"', page)
        self.assertFalse(list(folder.rglob("*.zip")) + list(folder.rglob("*.mp4")))
        self.assertIn("00:00:12,000", (folder / "E06/整章字幕.srt").read_text(encoding="utf-8"))

    def test_registry_does_not_allow_a_second_concurrent_batch_writer(self):
        with patch.object(runtime, "run_direct", return_value={"state": "QUEUED"}):
            self.batch(self.fail)
        def claim(clip):
            return direct.dispatch(SimpleNamespace(action="claim", registry=self.db, clip=clip, revision="R1",
                                                   context="test:" + clip, parallel=3))
        self.assertIn("clip_id", claim("E03-01"))
        self.assertFalse(claim("E03-02")["dispatched"])
        self.assertFalse(claim("E03-03")["dispatched"])

    def link_previous(self):
        beats = self.root / "beats.json"
        plan = direct.load(beats)
        plan["clips"][0]["first_size"] = "中景"
        direct.write(beats, plan)
        for path in self.paths:
            data = direct.load(path)
            if data["clip_id"] == self.order[0]:
                data["continuity"]["previous_episode"] = dict(
                    clip_id="E02-01", revision="R1", gap_refs=["SOURCE-01#L1"])
            next(s for s in data["source_files"] if s["kind"] == "episode_beats")["sha256"] = direct.digest(beats)
            direct.write(path, data)

    def single_episode(self, episode):
        clip = episode + "-01"
        source = direct.load(self.root / "scene.json")
        source["clips"] = [dict(source["clips"][0], clip_id=clip)]
        scene = self.root / (episode + ".scene.json")
        direct.write(scene, source)
        beats = self.root / (episode + ".beats.json")
        plan = direct.load(self.root / "beats.json")
        plan.update(episode_id=episode, clips=[dict(plan["clips"][0], clip_id=clip,
                                                  first_size="全景", last_size="全景")])
        direct.write(beats, plan)
        data = direct.load(self.root / "E03-01.json")
        data.update(clip_id=clip, final=clip + ".new.txt", delivery="model_prompt")
        next(s for s in data["source_files"] if s["kind"] == "episode_beats").update(
            path=beats.name, sha256=direct.digest(beats))
        path = self.root / (clip + ".source.json")
        direct.write(path, data)
        self.responses[clip] = json.dumps({k: v.replace("双人中景", "双人全景")
                                          for k, v in json.loads(self.responses["E03-01"]).items()})
        return Path(scene_plan.plan_scene(scene, [path], write=True)["manifests"][0])

    def test_wait_only_for_linked_scene_then_resume_without_rewriting(self):
        self.link_previous()
        seen = []
        result = self.batch(seen.append)
        self.assertEqual(seen, self.order[2:], result)
        self.assertEqual(result["pending"], self.order[:2])
        self.assertEqual(result["canvas_ready"], ["E03-03"])
        self.assertEqual([r["previous"] for r in result["deferred"]], ["E02-01", "E03-01"])
        self.assertEqual(result["deferred"][0]["reason"], "previous_episode_not_frozen")
        self.assertFalse(any("episode_package" in row for row in result["clips"]))
        with closing(direct.connect(self.db)) as db:
            self.assertEqual([direct.get_task(db, c, "R1")["state"] for c in self.order],
                             ["QUEUED", "QUEUED", "G7_PENDING", "G7_PENDING"])
        self.paths.append(self.single_episode("E02"))
        result = self.batch(seen.append)
        self.assertEqual(seen, self.order[2:] + ["E02-01"] + self.order[:2], result)
        self.assertEqual(result["deferred"], [])
        self.assertEqual(result["pending"], [])
        packages = {r["episode_package"] for r in result["clips"] if "episode_package" in r}
        self.assertEqual(len(packages), 2, result)

    def test_deferred_scene_resumes_if_upstream_finishes_later_in_same_batch(self):
        self.link_previous()
        self.paths.insert(0, self.single_episode("E02"))
        seen = []
        result = self.batch(seen.append)
        self.assertEqual(seen, self.order[2:] + ["E02-01"] + self.order[:2], result)
        self.assertEqual(result["pending"], [], result)
        self.assertEqual([r["clip_id"] for r in result["clips"]], self.order + ["E02-01"])

    def test_no_episode_count_limit(self):
        names = [f"E{i:02d}" for i in range(10, 21)]
        self.paths = [self.single_episode(e) for e in reversed(names)]
        seen = []
        result = self.batch(seen.append)
        self.assertEqual(seen, [e + "-01" for e in names])
        self.assertEqual(result["canvas_ready"], seen, result)
        self.assertFalse(result["production_release"])

    def revise(self, i, revision, *, change=None):
        data = direct.load(self.paths[i])
        data.update(revision=revision, final=f"{data['clip_id']}-{revision}.txt")
        if change:
            change(data)
        self.paths[i] = self.root / f"{data['clip_id']}-{revision}.json"
        direct.write(self.paths[i], data)

    def test_select_one_revision_without_rewriting_previous_freeze(self):
        original = self.batch(self.fail_if_unknown)
        path = Path(original["clips"][-1]["episode_package"])
        old_hash = direct.digest(path)
        self.revise(1, "R2")
        calls = []
        result = self.batch(calls.append)
        self.assertEqual(calls, ["E03-02"])
        self.assertEqual(direct.digest(path), old_hash)
        with zipfile.ZipFile(result["clips"][1]["episode_package"]) as archive:
            index = json.loads(archive.read("00_集审查索引.json"))
            self.assertEqual([c["revision"] for c in index["clips"]], ["R1", "R2", "R1", "R1"])
            self.assertEqual(index["clips"][1]["delivery_state"], "DRAFT")
            self.assertFalse(index["clips"][1]["submission_allowed"])
            self.assertEqual(index["clips"][1]["canvas_gate"]["previous"], "E03-01")
            self.assertIn("预排/E03-02/R2/model_prompt.txt", archive.namelist())
            self.assertNotIn("送模/E03-02/R2/model_prompt.txt", archive.namelist())
            self.assertIn("DRAFT", archive.read("g7_input_manual.txt").decode())
            self.assertIsNone(archive.testzip())
        with closing(direct.connect(self.db)) as db:
            self.assertEqual(direct.get_task(db, "E03-02", "R1")["state"], "G7_PENDING")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM direct_current_tasks").fetchone()[0], 4)
        with self.assertRaisesRegex(ValueError, "multiple_selected_revisions"):
            direct.dispatch(SimpleNamespace(action="register", registry=self.db, group="test",
                            manifests=[self.paths[1], self.root / "E03-02.source.planned.json"]))

    def fail_if_unknown(self, clip):
        self.assertIn(clip, self.order)

    def test_cross_episode_gate_and_explicit_break(self):
        self.link_previous()
        self.paths.append(self.single_episode("E02"))
        result = self.batch(lambda _: None)
        self.assertEqual(result["canvas_ready"], ["E02-01", "E03-03"])
        entry = next(c for c in result["clips"] if c["clip_id"] == "E03-01")
        self.assertEqual(entry["canvas_gate"]["previous"], "E02-01")
        self.assertIn("draft_prompt", entry)
        self.revise(0, "R2", change=lambda d: d["continuity"]["previous_episode"].update(break_scene=True))
        new = self.batch(lambda _: None)
        self.assertIn("E03-01", new["canvas_ready"])
        self.revise(0, "R3", change=lambda d: d["continuity"]["previous_episode"].pop("gap_refs"))
        with self.assertRaisesRegex(ValueError, "scene_break_requires_evidence"):
            self.batch(self.fail)

    def test_failed_external_gate_cannot_be_a_canvas_candidate(self):
        self.revise(0, "R2", change=lambda d: d["external_gates"][3].update(status="FAIL"))
        result = self.batch(lambda _: None)
        self.assertEqual(result["canvas_ready"], ["E03-03"])
        self.assertEqual(result["scene_groups"][0]["reason"], "failed_external_gate")

    def test_unidentified_source_does_not_replace_the_locked_script(self):
        data = direct.load(self.paths[0])
        data["source_files"][0]["kind"] = "source"
        direct.write(self.paths[0], data)
        with self.assertRaisesRegex(ValueError, "locked_script_required"):
            self.batch(self.fail)

    def test_production_contract_before_writing(self):
        for policy in (None, "", "none", "BURN_IN"):
            data = direct.load(self.paths[0])
            data["subtitle_policy"] = policy
            if policy is None:
                del data["subtitle_policy"]
            with self.assertRaisesRegex(ValueError, "subtitle_policy_must_be_NONE"):
                direct.validate_manifest(data)
        data = direct.load(self.paths[0])
        data["duration_s"] = data["shots"][0]["time"][1] = 30
        direct.validate_manifest(data)
        data["duration_s"] = data["shots"][0]["time"][1] = 30.001
        direct.write(self.paths[0], data)
        with self.assertRaisesRegex(ValueError, "clip_duration_exceeds_30s"):
            self.batch(self.fail)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_cross_episode_take_binding_and_upstream_change(self):
        try:
            import cv2, PIL
        except ImportError:
            self.skipTest("media tests need OpenCV and Pillow")
        import asset_delivery as assets
        import asset_library as library
        import episode_delivery as ep
        import seam_frame as frame
        import seam_gate

        self.link_previous()
        self.paths.append(self.single_episode("E02"))
        first = self.batch(lambda _: None)
        previous, target = "E02-01", "E03-01"
        binding = next(c for c in first["clips"] if c["clip_id"] == previous)["binding"]
        video = self.root / "take.mp4"
        frame.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=96x128:r=10:d=8",
                  "-f", "lavfi", "-i", "sine=frequency=500:duration=8", "-c:v", "mpeg4", "-c:a", "aac", str(video))
        job, qc, review = self.root / "job.json", self.root / "qc", self.root / "review.json"
        clip = dict(manifest=self.paths[-1].name, video=video.name, binding=binding)
        direct.write(job, dict(registry=self.db.name, groups=[dict(id="E02", clips=[clip])]))
        with redirect_stdout(StringIO()):
            self.assertEqual(ep.scan(job, qc), 0)
        answers = ep.read(qc / "review.template.json")
        answers["E02"][previous].update(burned="NOT_SEEN", actual_ms={"D01": [0, 1900]})
        direct.write(review, answers)
        origin, scene = self.root / "E02.scene.json", self.root / "A.json"
        take = dict(video=video.name, sha256=direct.digest(video), accepted=True, group="E02",
                    scan="qc/scan.json", review=review.name, binding=binding)
        direct.write(origin.with_suffix(".handoffs.json"),
                     dict(scene_sha256=direct.digest(origin), clips={previous: take}))
        pic = self.root / "AB.png"
        frame.make(video, pic, previous, target, 77, 0, [], scene=scene, registry=self.db,
                   no_heads_confirmed_by="SIM")
        link = dict(frame="AB.json", sha256=direct.digest(pic), reviewed=True)
        direct.write(scene.with_suffix(".handoffs.json"),
                     dict(scene_sha256=direct.digest(scene), clips={}, links={target: link}))
        self.assertEqual(seam_gate.check(scene, target, registry=self.db)["state"], "READY_TO_BIND")

        index = self.root / "index.json"
        asset = dict(id="SEAM1", entity_id="L", asset_type="still", source_refs=["sim#1"],
                     visual_version="v1", approval_refs=["sim#2"], approval_status="APPROVED",
                     file_path=pic.name, sha256=link["sha256"], approved_attributes=["blocking_light"])
        asset["quality_report"] = dict(method="IMAGE_REVIEW", reviewer="SIM", sha256=link["sha256"],
                                       checks=dict.fromkeys(library.checklist(asset), "PASS"))
        direct.write(index, dict(format=library.FORMAT, assets=[asset], entities={"L": {"name": "柜台", "type": "scene"}}))
        self.revise(0, "R2")
        bound = self.root / "bound.json"
        upload = dict(id="SEAM1", entity_id="L", reference="@image1", reference_role="blocking_light")
        assets.bind(index, self.paths[0], dict(uploads=[upload]), bound)
        self.paths[0] = bound
        mapping = assets.binding_line(direct.load(bound)["assets"][0])
        response = json.loads(self.responses[target])
        response["execution_prompt"] = response["execution_prompt"].replace("纯文字生成。", mapping)
        response["model_prompt"] = mapping + "\n" + response["model_prompt"]
        self.responses[target] = json.dumps(response)
        result = self.batch(lambda _: None)
        self.assertIn(target, result["canvas_ready"], result["scene_groups"])
        self.assertEqual(seam_gate.check(scene, target, registry=self.db)["state"], "FRAME_BOUND")

        self.revise(-1, "R2")
        self.paths = self.paths[-1:]
        result = self.batch(lambda _: None)
        self.assertEqual(result["scene_groups"][0]["state"], "WAIT")
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "stale_take_binding"):
            ep.report(job, qc, review)
