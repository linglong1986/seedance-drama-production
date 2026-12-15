import argparse
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline
import direct_runtime


class ExternalG7OnlyTests(unittest.TestCase):
    def prepare_episode(self, root, clips, complete=True):
        registry = root / "registry.sqlite"
        manifests = []
        rows = []
        for clip in clips:
            clip_dir = root / clip
            clip_dir.mkdir()
            source = clip_dir / "locked.md"
            source.write_text(clip + " locked", encoding="utf-8")
            final = clip_dir / "final.txt"
            final.write_text(clip + " frozen", encoding="utf-8")
            manifest = clip_dir / "manifest.json"
            direct_pipeline.write(manifest, {
                "version": direct_pipeline.VERSION, "clip_id": clip,
                "revision": "E99-R1", "final": final.name, "duration_s": 1, "subtitle_policy": "NONE",
                "source_files": [{"path": source.name, "kind": "locked_script",
                                  "purpose": "锁稿事实"}],
            })
            run_id = hashlib.sha256((clip + "\0E99-R1").encode()).hexdigest()[:20]
            directory = root / "runs" / run_id
            directory.mkdir(parents=True)
            packet = clip + " review input\n冻结候选正式执行词\n" + clip + " frozen\n"
            sha = direct_pipeline.digest(final)
            (directory / "final_prompt.txt").write_bytes(final.read_bytes())
            direct_pipeline.write(directory / "check.json", {"bindings": {"final": sha}, "deterministic_pass": True})
            direct_pipeline.write(directory / "loaded_bindings.json", {})
            rules = direct_runtime.rule_bindings(direct_runtime.rule_plan({}))
            direct_pipeline.write(directory / "review_context.json", {
                "candidate_sha256": sha, "rule_bindings": rules,
                "ruleset_sha256": direct_runtime.ruleset_digest(rules),
                "shots": [{"id": "shot-01", "time": [0, 1]}],
                "evidence_catalog": [dict(id="CANDIDATE-FINAL", kind="candidate", path=str(final),
                                          sha256=sha, line_count=1)]})
            direct_runtime.freeze_review_files(directory, packet)
            manifests.append(manifest)
            rows.append((directory, final, packet))
        result = direct_pipeline.dispatch(SimpleNamespace(
            action="register", registry=registry, manifests=manifests,
            group="test", episode_complete=complete,
        ))
        self.assertEqual(result["episode_registration_complete"], ["E99"] if complete else [])
        with direct_pipeline.closing(direct_pipeline.connect(registry)) as db:
            db.execute("UPDATE direct_tasks SET state='G7_PENDING'")
        args = SimpleNamespace(registry=registry, clip=clips[-1], revision="E99-R1")
        return args, *rows[-1]

    def export(self, args, directory, final, packet):
        return direct_runtime.export_external_review_package(
            args, directory, final, packet, direct_pipeline.digest(final),
        )

    def test_local_g7_action_is_rejected_before_registry_access(self):
        args = argparse.Namespace(action="g7", registry=ROOT / "unused.sqlite")
        with self.assertRaisesRegex(ValueError, "g7_is_external_only"):
            direct_pipeline.dispatch(args)

    def test_unfinished_registration_waits_even_with_two_clips(self):
        with tempfile.TemporaryDirectory() as temporary:
            values = self.prepare_episode(Path(temporary), ["E99-01", "E99-02"], complete=False)
            self.assertIsNone(self.export(*values))
            self.assertEqual(list(Path(temporary).rglob("*.zip")), [])

    def test_explicit_single_available_clip_exports_episode_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            values = self.prepare_episode(Path(temporary), ["E99-03"])
            result = self.export(*values)
            self.assertEqual(result["clip_ids"], ["E99-03"])
            self.assertEqual(Path(result["path"]).name, "E99_G7_轻量独立审查包.zip")
            self.assertEqual(Path(result["path"]).parent.parent, Path(temporary) / "runs/episodes/E99")
            self.assertEqual(len(list(Path(temporary).rglob("*.zip"))), 1)

    def test_episode_exports_one_zip_with_missing_clip_number(self):
        with tempfile.TemporaryDirectory() as temporary:
            values = self.prepare_episode(Path(temporary), ["E99-01", "E99-03"])
            result = self.export(*values)
            self.assertEqual(result["clip_ids"], ["E99-01", "E99-03"])
            with zipfile.ZipFile(result["path"]) as archive:
                manual = archive.read("g7_input_manual.txt").decode("utf-8")
                for clip in result["clip_ids"]:
                    self.assertIn(clip + " review input", manual)
                    self.assertIn(f"候选/{clip}/E99-R1/正式执行词.txt", archive.namelist())
                self.assertIsNone(archive.testzip())
            self.assertEqual(len(list(Path(temporary).rglob("*.zip"))), 1)

    def test_registered_queued_clip_blocks_premature_export(self):
        with tempfile.TemporaryDirectory() as temporary:
            values = self.prepare_episode(Path(temporary), ["E99-01", "E99-02"])
            with direct_pipeline.closing(direct_pipeline.connect(values[0].registry)) as db:
                db.execute("UPDATE direct_tasks SET state='QUEUED' WHERE clip='E99-01'")
            self.assertIsNone(self.export(*values))

    def test_new_task_requires_updated_episode_registration_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            values = self.prepare_episode(Path(temporary), ["E99-01"])
            with direct_pipeline.closing(direct_pipeline.connect(values[0].registry)) as db:
                db.execute("INSERT INTO direct_tasks (clip,revision,manifest,state) VALUES (?,?,?,'G7_PENDING')",
                           ("E99-02", "E99-R1", str(Path(temporary) / "new.json")))
            self.assertIsNone(self.export(*values))


if __name__ == "__main__":
    unittest.main()
