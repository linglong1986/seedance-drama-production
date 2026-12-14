"""Run the real exporter and response checks with a simulated creation result."""
import json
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
import g7_assemble
import test_g7_validation as response_fixtures


class ExternalResponseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.report = self.root / "report.json"

    def freeze(self):
        base = ROOT / "examples/E01-01"
        data = direct.load(base / "manifest.json")
        prompt = (base / data["final"]).read_text(encoding="utf-8")
        data["final"] = "final.txt"
        manifest = self.root / "manifest.json"
        (self.root / "locked.md").write_bytes((base / "locked.md").read_bytes())
        direct.write(manifest, data)
        registry = self.root / "registry.sqlite"
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[manifest],
                                        episode_complete=True, registry=registry))
        args = SimpleNamespace(registry=registry, clip="E01-01", revision="R1", parallel=1, timeout=1, codex="unused")
        output = json.dumps(dict(execution_prompt=prompt, postproduction_notes=""))
        with patch.object(runtime, "launch", return_value=(output, {"context_id": "test"}, self.root / "test")):
            result = runtime.run_direct(args)
        self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
        self.package = Path(result["g7_review_package"]["path"])
        fixture = response_fixtures.G7ValidationTests
        fixture.setUpClass()
        value = fixture().valid_response()
        value["shot_checks"][0]["time_window_s"] = [0, 5]
        self.aggregate = {k: value[k] for k in ("rule_bindings", "ruleset_sha256", "coverage_version",
                                                 "decision", "quality_summary")}
        self.aggregate.update(zip_sha256=direct.digest(self.package), response_version="G7-EPISODE-RESPONSE-1.0",
                              reviews=[dict(clip_id=args.clip, revision="R1",
                                            candidate_sha256=direct.digest(self.root / "final.txt"), response=value)])

    def prepare(self):
        direct.write(self.report, self.aggregate)
        return g7_revision.prepare(self.package, self.report)["report_validation"]

    def test_full_response_round_trip_and_cross_fields(self):
        self.freeze()
        self.assertEqual(self.prepare(), "FULL_CROSS_CHECKED")
        self.aggregate["decision"] = "FAIL"
        with self.assertRaisesRegex(ValueError, "episode decision"):
            self.prepare()
        self.aggregate["decision"] = "PASS"
        single = self.aggregate["reviews"][0]
        single["response"]["shot_checks"][0]["checks"][0]["evidence_refs"] = ["CANDIDATE-FINAL#L2"]
        with self.assertRaisesRegex(ValueError, "pass_without_source"):
            self.prepare()

    def test_error_must_match_actual_section_and_failed_shot_check(self):
        self.freeze()
        lines = (self.root / "final.txt").read_text(encoding="utf-8").splitlines()
        line = next(i for i, text in enumerate(lines, 1) if "室内底噪" in text)
        response = self.aggregate["reviews"][0]["response"]
        self.aggregate["decision"] = response["decision"] = "FAIL"
        domain = response["coverage"][7]
        shot = response["shot_checks"][0]["checks"][7]
        domain["status"] = shot["status"] = "FAIL"
        issue = dict(issue_id="G7-I-1", revision="R1", clip_id="E01-01", severity="ERROR",
                     domain_ids=["G7-08"], shot_id="shot-01", time_window_s=[0, 5], section="声音",
                     candidate_locator=f"L{line}", candidate_excerpt="室内底噪", rule_refs=domain["rule_refs"],
                     source_refs=["SOURCE-01#L1"], message="复核室内底噪", minimum_fix_target="按源材料核对",
                     allowed_scope="本镜声音", related_impact=["对白清晰度"], regression_checks=["保留固定音色"],
                     status="OPEN", review_level="SCOPED_G7")
        response["findings"] = [issue]
        self.assertEqual(self.prepare(), "FULL_CROSS_CHECKED")
        issue["section"] = "光线"
        with self.assertRaisesRegex(ValueError, "g7_finding_section_unresolved"):
            self.prepare()
        issue["section"] = "声音"
        shot["status"] = "PASS"
        with self.assertRaisesRegex(ValueError, "g7_error_without_failed_check"):
            self.prepare()
        issue.update(section="__GLOBAL__", shot_id=None, time_window_s=None)
        self.assertEqual(self.prepare(), "FULL_CROSS_CHECKED")

    def test_binding_covers_more_than_candidate_text(self):
        self.freeze()
        self.assertEqual(self.prepare(), "FULL_CROSS_CHECKED")
        # Same Clip and candidate bytes, different frozen archive.
        other = self.root / "other.zip"
        other.write_bytes(self.package.read_bytes())
        with zipfile.ZipFile(other, "a") as archive:
            archive.comment = b"different delivery"
        with self.assertRaisesRegex(ValueError, "ZIP binding mismatch"):
            g7_revision.prepare(other, self.report)

    def test_wrong_hash_version_and_extra_fields(self):
        self.freeze()
        row = self.aggregate["reviews"][0]
        row["other"] = True
        with self.assertRaisesRegex(ValueError, "invalid G7 response"):
            self.prepare()
        del row["other"]
        row["candidate_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "report binding mismatch"):
            self.prepare()
        row["revision"] = "R2"
        with self.assertRaisesRegex(ValueError, "exactly once"):
            self.prepare()

    def test_missing_and_duplicate_clip(self):
        self.freeze()
        self.aggregate["reviews"] *= 2
        with self.assertRaisesRegex(ValueError, "exactly once"):
            self.prepare()
        self.aggregate["reviews"] = []
        with self.assertRaisesRegex(ValueError, "invalid G7 response"):
            self.prepare()

    def test_scoped_entry_and_issue_coverage(self):
        self.freeze()
        issue = dict(clip_id="E01-01", revision="R1", issue_id="I1", review_level="SCOPED_G7",
                     candidate_excerpt="室内底噪")
        self.aggregate = {"findings": [issue]}
        self.assertEqual(self.prepare(), "INFORMAL_FINDINGS")
        candidates = self.root / "candidates"
        candidates.mkdir()
        (candidates / "E01-01.txt").write_bytes((self.root / "final.txt").read_bytes())
        decisions = self.root / "decisions.json"
        direct.write(decisions, [dict(clip_id="E01-01", issue_id="I1", status="OPEN", disposition="待复核")])
        options = SimpleNamespace(
            package=self.package, response=self.report, candidates=candidates, dispositions=decisions,
            revision="R2", scope=None, impact_clip=[], evidence=[], output_dir=self.root / "R2")
        candidate = candidates / "E01-01.txt"
        original = candidate.read_bytes()
        candidate.write_bytes(original.replace(b"2.3", b"2.2"))
        with self.assertRaisesRegex(ValueError, "locked dialogue changed"):
            g7_assemble.assemble_revision(options)
        candidate.write_bytes(original.replace("低声、画内".encode(), "画内，短促起声".encode()))
        result = g7_assemble.assemble_revision(options)
        self.package = Path(result["zip"])
        with zipfile.ZipFile(self.package) as archive:
            entry = archive.read("00_审查入口.md").decode()
            changes = json.loads(archive.read("修订资料/表演变化/E01-01.performance.json"))
            self.assertEqual(set(changes), {"delivery"})
            self.assertIn("g7_scoped_response.schema.json", entry)
            self.assertNotIn("g7_episode_response.schema.json", entry)
            bound = json.loads(archive.read("00_集审查索引.json"))["clips"][0]
        response = dict(issue_checks=[], external_gates=[], findings=[])
        self.aggregate = dict(zip_sha256=direct.digest(self.package), review_scope="SCOPED_G7", reviews=[dict(clip_id="E01-01", revision="R2",
                               candidate_sha256=bound["candidate_sha256"], response=response)])
        with self.assertRaisesRegex(ValueError, "issue coverage mismatch"):
            self.prepare()
        response["issue_checks"].append(dict(issue_id="I1", decision="OPEN", rationale="等待回片",
                                             evidence_refs=["CANDIDATE-FINAL#L1"]))
        self.assertEqual(self.prepare(), "SCOPED_SCHEMA_AND_BINDINGS")
