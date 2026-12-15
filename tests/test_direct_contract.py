"""Regression cases for the maintained DIRECT contract and its runnable example."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
from direct_dialogue import HEADINGS, sections_of
import g7_revision
import g7_validation


class DirectContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "manifest.json"
        base = ROOT / "examples/E01-01"
        self.data = direct.load(base / "manifest.json")
        self.text = (base / self.data["final"]).read_text(encoding="utf-8")
        self.data["final"] = "candidate.txt"
        (self.root / "locked.md").write_bytes((base / "locked.md").read_bytes())

    def check(self, text=None):
        direct.write(self.manifest, self.data)
        (self.root / self.data["final"]).write_text(text or self.text, encoding="utf-8")
        return direct.check(self.manifest)

    def codes(self, text=None):
        return {e["code"] for e in self.check(text)["errors"]}

    def test_live_template_contract_and_coverage(self):
        result = direct.check(ROOT / "examples/E01-01/manifest.json")
        self.assertEqual(result["errors"], [])
        self.assertTrue(result["deterministic_pass"])
        self.assertFalse(result["production_release"])
        self.assertEqual(result["decision"], "REVIEW_REQUIRED")
        self.assertEqual(result["fov_comparison"]["status"], "NOT_RUN")
        self.assertEqual([title for title, _ in sections_of(self.text)], HEADINGS)
        self.assertEqual(g7_validation.SECTIONS, set(HEADINGS) | {"__GLOBAL__"})
        schema = direct.load(ROOT / "schemas/g7_response.schema.json")
        self.assertEqual(schema["$defs"]["finding"]["properties"]["section"]["enum"], HEADINGS + ["__GLOBAL__"])
        self.assertEqual(len(runtime.rule_plan({})), 6)
        self.assertEqual(result["ruleset_sha256"], runtime.ruleset_digest(runtime.rule_bindings(runtime.rule_plan({}))))
        self.assertEqual(len([e for e in result["review_required"] if e["code"] == "external_gate_open"]), 8)

    def test_coverage_versions_and_receipt(self):
        coverage = direct.load(ROOT / "schemas/g7_coverage.json")
        for file in ("g7_receipt", "g7_response", "g7_episode_response"):
            fields = direct.load(ROOT / f"schemas/{file}.schema.json")["properties"]
            self.assertEqual(fields["coverage_version"]["const"], coverage["coverage_version"])
            for key in ("receipt_version", "response_version"):
                if key in fields and file != "g7_episode_response":
                    self.assertEqual(fields[key]["const"], coverage[key])

    def test_external_claim_without_evidence_does_not_close_gate(self):
        self.data["external_gates"] = [{"id": "sound", "status": "PASS"}]
        result = self.check()
        self.assertFalse(result["production_release"])
        codes = [r["code"] for r in result["review_required"]]
        self.assertIn("external_gate_pass_requires_evidence_review", codes)
        self.assertEqual(codes.count("external_gate_not_reported"), 7)
        self.data["external_gates"] *= 2
        self.assertIn("external_gate_duplicate_or_invalid", self.codes())

    def test_known_gate_failure_is_not_open(self):
        self.data["external_gates"] = [{"id": "subtitles", "status": "FAIL"}]
        result = self.check()
        self.assertTrue(result["deterministic_pass"])
        self.assertEqual(result["decision"], "FAIL")
        self.assertEqual(result["failed_external_gates"], ["subtitles"])
        self.assertEqual([r["code"] for r in result["review_required"] if r.get("gate") == "subtitles"],
                         ["external_gate_failed"])

    def test_legacy_versions_load_only_current_bindings(self):
        current = runtime.rule_bindings(runtime.rule_plan({}))
        for version in direct.SUPPORTED_MANIFEST_VERSIONS:
            with self.subTest(version=version):
                self.data["version"] = version
                self.assertFalse(self.codes())
                self.assertEqual(runtime.rule_bindings(runtime.rule_plan(self.data)), current)
        old = dict(id="acting-core", path="references/direct-core/Acting与表演规范.md")
        with self.assertRaisesRegex(ValueError, "task_rule_reference_binding_mismatch:acting-core"):
            runtime.rule_plan({"version": "v9.5.3-DIRECT", "rule_refs": [old]})

    def test_rule_versions_and_source_hashes(self):
        model = direct.load(ROOT / "references/G7_RULE_BINDINGS.json")["official_model"]
        archive = direct.load(ROOT / model["source_manifest"])
        self.assertEqual(archive["official_skill"], model["name"])
        self.assertEqual(archive["files"][0]["source_sha256"], model["rule_source_sha256"])
        self.assertEqual(direct.digest(ROOT / "references/vendor/sd25-pe/SKILL.md"), model["rule_source_sha256"])
        increment = model["web_increment"]
        self.assertEqual(direct.digest(ROOT / increment["audit_path"]), increment["audit_sha256"])
        for invalid in ({"version": "old"}, {"sha256": "0"*64}, {"line_range": [1, 1]}):
            self.data["rule_refs"] = [{"id": "director-core", **invalid}]
            self.assertIn("input_or_format_error", self.codes())

    def test_exact_window_preserves_fractional_endpoints(self):
        shifted = self.text.replace("1.5–2.3秒", "1.6–2.3秒")
        self.assertIn("locked_dialogue_endpoints_changed", self.codes(shifted))
        self.data["dialogue"][0]["time_mode"] = "window"
        self.assertFalse(self.codes(shifted))
        del self.data["dialogue"][0]["time_mode"]
        self.assertFalse(self.codes(shifted))
        self.assertIn("dialogue_time_outside_locked_window", self.codes(shifted.replace("1.6–2.3", "1.6–2.4")))
        self.assertTrue(g7_revision.compare(self.text, shifted)["differences"])

    def test_repeated_lines_and_prose_are_not_extra_speech(self):
        line = "3–4秒 陈雨台词（低声、画内）：「等一下。」"
        revised = self.text.replace("【角色表演任务】", line + "\n【角色表演任务】")
        self.assertIn("dialogue_count_changed", self.codes(revised))
        self.data["dialogue"].append(dict(self.data["dialogue"][0], id="D02", time=[3, 4]))
        self.assertFalse(self.codes(revised))
        self.data["dialogue"] = [dict(self.data["dialogue"][0], text="信封")]
        self.assertFalse(self.codes(self.text.replace("等一下。", "信封")))

    def test_outside_speech_and_fov_without_ir(self):
        self.assertIn("dialogue_outside_timeline", self.codes(self.text + "陈雨心声（画外）：「等一下。」"))
        for value in ("FOV 84°", "63° FOV", "视场角 18度"):
            self.assertIn("unapproved_numeric_fov", self.codes(self.text.replace("双人中景", value + "双人中景")))
        self.assertFalse(self.codes(self.text.replace("双人中景", "FOV 47° 双人中景")))

    def test_same_character_multiple_assets_order_and_ownership(self):
        self.data["assets"] = [dict(id=f"img{n}", owner="林夏", reference=f"@image{n}",
                                    upload_slot=n, mapping_status="CONFIRMED") for n in (1, 2)]
        lines = ["林夏人物参考：@image1；面部", "林夏人物参考：@image2；服装"]
        def text(rows):
            return self.text.replace("本段纯文字生成。", "\n".join(rows))
        self.assertFalse(self.codes(text(lines)))
        self.assertIn("character_upload_order_changed", self.codes(text(lines[::-1])))
        self.assertIn("asset_wrong_binding", self.codes(text(lines).replace("林夏人物参考", "陈雨人物参考")))
        self.assertIn("asset_output_slot_reused", self.codes(text(lines * 2)))

    def test_stage_links_and_current_guidance(self):
        paths = [ROOT / "SKILL.md", *ROOT.glob("seedance-*/STAGE.md"),
                 *ROOT.glob("seedance-*/references/stage-contract.md"),
                 ROOT / "seedance-prompt-compiler/references/writer-v9.7.md"]
        for path in paths:
            for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if "://" not in target:
                    self.assertTrue((path.parent / target).is_file(), (path, target))
        writer = paths[-1].read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^\d+\. 【([^】]+)】", writer, re.M), HEADINGS)
        self.assertEqual(set(re.findall(r"(\d+)°", writer)), {"47", "29"})
