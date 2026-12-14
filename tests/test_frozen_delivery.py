"""Cross-stage regression cases using real queues, archives and simulated creation."""
import concurrent.futures
import json
import shutil
import sys
import tempfile
import threading
import unittest
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import direct_pipeline as direct
import direct_runtime as runtime
import episode_fixture
import g7_assemble
import g7_media
import g7_revision
import test_external_g7_only as legacy


class FrozenDeliveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_concurrent_completion_reexport_and_sibling_revision(self):
        args, text = episode_fixture.register(self.root)
        both_frozen = threading.Barrier(2, timeout=15)
        export = runtime.export_external_review_package

        def synchronized(*args):
            both_frozen.wait()
            return export(*args)

        with episode_fixture.author(text), patch.object(runtime, "export_external_review_package", synchronized):
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(pool.map(runtime.run_direct, args))
        for result in results:
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        original = results[0]["g7_review_package"]
        self.assertEqual(original, results[1]["g7_review_package"])
        again = runtime.export_episode_review_package(args[0], None, None, None, None)
        self.assertEqual(original, again)
        other, text = episode_fixture.register(self.root, revision="R2")
        with episode_fixture.author(text):
            for task in other:
                result = runtime.run_direct(task)
        self.assertNotEqual(result["g7_review_package"]["path"], original["path"])
        frozen = Path(original["path"])
        self.assertEqual(direct.digest(frozen), original["sha256"])
        frozen.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            runtime.export_episode_review_package(args[0], None, None, None, None)

    def test_bad_sibling_never_demotes_valid_clip(self):
        args, text = episode_fixture.register(self.root)
        with episode_fixture.author(text):
            self.assertEqual(runtime.run_direct(args[0])["state"], "AWAITING_EPISODE_CLIPS")
            older = next(self.root.glob("runs/*/review_context.json"))
            saved = older.read_bytes()
            older.write_bytes(b"changed")
            result = runtime.run_direct(args[1])
        self.assertEqual(result["state"], "EPISODE_EXPORT_FAILED")
        self.assertIn("frozen_review_file_changed", result["error"])
        with direct.closing(direct.connect(args[0].registry)) as db:
            states = [r["state"] for r in db.execute("SELECT state FROM direct_tasks")]
        self.assertEqual(states, ["G7_PENDING", "G7_PENDING"])
        older.write_bytes(saved)
        package = runtime.export_episode_review_package(args[1], None, None, None, None)
        self.assertEqual(package["clip_count"], 2)

    def test_mixed_rule_ranges_rejected_before_publication(self):
        def legacy_range(data):
            if data["clip_id"] == "E99-01":
                data.update(version="v9.5.3-DIRECT", rule_refs=[dict(id="acting-core", line_range=[1, 7])])
        args, text = episode_fixture.register(self.root, transform=legacy_range)
        with episode_fixture.author(text):
            for task in args:
                result = runtime.run_direct(task)
        self.assertEqual(result["state"], "EPISODE_EXPORT_FAILED", result)
        self.assertIn("inconsistent episode rule bindings", result["error"])
        self.assertFalse(list(self.root.rglob("*.zip")))

    def test_bad_inputs_do_not_call_author(self):
        empty = self.root / "empty.md"
        empty.touch()
        def bad_history(data):
            data["source_files"].append(dict(path=empty.name, kind="history", sha256=direct.digest(empty)))
        def duplicate(data):
            data["dialogue"] *= 2
        def gap(data):
            data["shots"][0]["time"][0] = 1
        cases = [lambda d: d.update(source_files=[]), lambda d: d.update(shots=[]),
                 lambda d: d["shots"][0].pop("time"), gap, duplicate, bad_history]
        for number, change in enumerate(cases):
            with self.subTest(case=number):
                args, text = episode_fixture.register(self.root, revision=f"R{number}", transform=change)
                with episode_fixture.author(text) as author:
                    result = runtime.run_direct(args[0])
                self.assertEqual(result["state"], "FAILED")
                author.assert_not_called()

    def test_legacy_without_direct_context_cannot_make_scoped_zip(self):
        fixture = legacy.ExternalG7OnlyTests()
        original = fixture.export(*fixture.prepare_episode(self.root, ["E99-01"]))
        edits = self.root / "edits"
        edits.mkdir()
        (edits / "E99-01.txt").write_text("changed", encoding="utf-8")
        args = SimpleNamespace(package=Path(original["path"]), response=self.root / "report.json",
                               dispositions=self.root / "decisions.json", candidates=edits, revision="R2",
                               scope=None, impact_clip=[], evidence=[], output_dir=self.root / "R2")
        direct.write(args.response, dict(findings=[dict(issue_id="I1", clip_id="E99-01",
                     revision="E99-R1", review_level="SCOPED_G7", candidate_excerpt="frozen")]))
        direct.write(args.dispositions, [dict(clip_id="E99-01", issue_id="I1", status="OPEN", disposition="待核")])
        with self.assertRaisesRegex(ValueError, "scoped review requires"):
            g7_assemble.assemble_revision(args)

    def test_notes_are_not_audio(self):
        notes = self.root / "notes.txt"
        notes.write_text("尚未提供声音", encoding="utf-8")
        evidence = [dict(id=f"EV{i}", kind=k, path=notes.name, sha256=direct.digest(notes))
                    for i, k in enumerate(("audio", "asset_mapping", "voice_binding_review", "sound_review"))]
        with self.assertRaisesRegex(ValueError, "undecodable audio|requires FFmpeg"):
            runtime.load_external_evidence(self.root, evidence)
        with patch.object(g7_media.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "requires FFmpeg"):
                runtime.load_external_evidence(self.root, evidence)
        with zipfile.ZipFile(self.root / "evidence.zip", "w") as archive:
            archive.write(notes, notes.name)
        with zipfile.ZipFile(self.root / "evidence.zip") as archive:
            with self.assertRaisesRegex(ValueError, "undecodable audio|requires FFmpeg"):
                g7_media.verify_archive_media(archive, {notes.name: direct.digest(notes)}, evidence)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed for real media")
    def test_decode_real_audio_without_trusting_extension(self):
        path = self.root / "sound.bin"
        with wave.open(str(path), "wb") as output:
            output.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            output.writeframes(b"\x01\x00" * 800)
        g7_media.verify_media(path, "audio")
        for kind in ("image", "video"):
            with self.assertRaisesRegex(ValueError, "undecodable"):
                g7_media.verify_media(path, kind)
