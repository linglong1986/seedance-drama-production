"""One production policy. Use real planning, registry, freezing and export with an offline writer."""
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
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
