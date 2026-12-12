import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_runtime
import g7_validation


class G7ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.coverage = json.loads((ROOT / "schemas/g7_coverage.json").read_text(encoding="utf-8"))
        cls.bindings = json.loads((ROOT / "references/G7_RULE_BINDINGS.json").read_text(encoding="utf-8"))
        cls.candidate = "【镜头组织】\n镜01，0–2秒，人物在门边停下。\n"
        cls.rule_bindings = [
            {key: value for key, value in item.items() if key in {"id", "version", "path", "sha256"}}
            | {"line_range": None}
            for item in cls.bindings["rules"]
        ]
        cls.ruleset_sha256 = direct_runtime.ruleset_digest(cls.rule_bindings)
        cls.catalog = [
            {"id": "SOURCE-01", "kind": "source", "path": "locked-script.md",
             "sha256": "a" * 64, "line_count": 1},
            {"id": "CANDIDATE-FINAL", "kind": "candidate", "path": "final.txt",
             "sha256": "b" * 64, "line_count": 2},
        ]
        for item in cls.rule_bindings:
            rule_path = ROOT / item["path"]
            cls.catalog.append({"id": "RULE-" + item["id"], "kind": "bound_rule",
                                "path": item["path"], "sha256": item["sha256"],
                                "line_count": len(rule_path.read_text(encoding="utf-8").splitlines())})
        cls.shots = [{"id": "shot-01", "time": [0, 2]}]

    def valid_response(self):
        domain_checks = []
        for domain in self.coverage["domains"]:
            domain_id = domain["id"]
            status = "OPEN" if domain_id == "G7-12" else "PASS"
            domain_checks.append({
                "domain_id": domain_id,
                "status": status,
                "rule_refs": [rule_id + "#L1" for rule_id in domain["rule_ids"]],
                "evidence_refs": [] if status == "OPEN" else ["CANDIDATE-FINAL#L2", "SOURCE-01#L1"],
                "rationale": "G7-12 外部门禁尚无回片和实际绑定证据，保持开放。" if status == "OPEN"
                else "逐镜对照锁稿和冻结候选，确认本项设计及因果关系一致。",
            })
        shots = [{
            "shot_id": "shot-01",
            "time_window_s": [0, 2],
            "checks": [{
                "domain_id": domain_id,
                "status": "PASS",
                "rule_refs": [rule_id + "#L1" for domain in self.coverage["domains"]
                              if domain["id"] == domain_id for rule_id in domain["rule_ids"]],
                "evidence_refs": ["CANDIDATE-FINAL#L2", "SOURCE-01#L1"],
                "rationale": "对照候选镜头与锁稿源，检查本镜头的实际语义和执行关系。",
            } for domain_id in self.coverage["shot_domain_ids"]],
        }]
        gates = [{
            "gate_id": gate_id,
            "status": "OPEN",
            "evidence_refs": [],
            "rationale": "当前包没有能够验证该外部门禁的实际素材或核验记录。",
            "required_evidence": self.coverage["external_gate_evidence_requirements"][gate_id],
        } for gate_id in self.coverage["external_gate_ids"]]
        return {
            "response_version": self.coverage["response_version"],
            "coverage_version": self.coverage["coverage_version"],
            "rule_bindings": self.rule_bindings,
            "ruleset_sha256": self.ruleset_sha256,
            "decision": "PASS",
            "quality_summary": "文本项均逐镜依据候选和锁稿核查，实际回片门禁保持 OPEN。",
            "coverage": domain_checks,
            "shot_checks": shots,
            "external_gates": gates,
            "findings": [],
        }

    def validate(self, response):
        g7_validation.validate_g7_response(
            response,
            expected_shots=self.shots,
            clip_id="SYNTH-01",
            revision="test-r1",
            candidate_text=self.candidate,
            expected_rule_bindings=self.rule_bindings,
            expected_ruleset_sha256=self.ruleset_sha256,
            evidence_catalog=self.catalog,
        )

    def test_valid_full_coverage_response_and_external_open(self):
        self.validate(self.valid_response())

    def test_missing_or_duplicate_coverage_domains_fail(self):
        response = self.valid_response()
        response["coverage"].pop()
        with self.assertRaisesRegex(ValueError, "g7_coverage_count"):
            self.validate(response)

        response = self.valid_response()
        response["coverage"][1]["domain_id"] = response["coverage"][0]["domain_id"]
        with self.assertRaisesRegex(ValueError, "g7_duplicate_coverage_domain"):
            self.validate(response)

    def test_na_requires_reason_and_pass_requires_source_evidence(self):
        response = self.valid_response()
        response["coverage"][2]["status"] = "N/A"
        response["coverage"][2]["rationale"] = "N/A"
        with self.assertRaisesRegex(ValueError, "na_without_reason"):
            self.validate(response)

        response = self.valid_response()
        response["coverage"][0]["evidence_refs"] = ["CANDIDATE-FINAL#L2"]
        with self.assertRaisesRegex(ValueError, "pass_without_source_evidence"):
            self.validate(response)

    def test_unknown_evidence_reference_and_error_with_pass_fail(self):
        response = self.valid_response()
        response["coverage"][0]["evidence_refs"] = ["UNKNOWN#L1"]
        with self.assertRaisesRegex(ValueError, "unresolved_evidence_ref"):
            self.validate(response)

        response = self.valid_response()
        response["findings"] = [{
            "issue_id": "G7-I-SYNTH01",
            "severity": "ERROR",
            "domain_ids": ["G7-01"],
            "clip_id": "SYNTH-01",
            "revision": "test-r1",
            "shot_id": "shot-01",
            "time_window_s": [0, 2],
            "section": "镜头组织",
            "candidate_locator": "L2",
            "candidate_excerpt": "镜01，0–2秒，人物在门边停下。",
            "rule_refs": ["director-core#L1", "project-contract-core#L1"],
            "source_refs": ["SOURCE-01#L1", "CANDIDATE-FINAL#L2"],
            "message": "测试错误与通过状态矛盾。",
            "minimum_fix_target": "只修正触发问题的镜头设计。",
            "allowed_scope": "限于镜头组织栏目和该镜关联动作。",
            "related_impact": ["需要检查本镜头的切点和后续接缝。"],
            "regression_checks": ["复核叙事动机和跨镜首末态。"],
            "review_level": "SCOPED_G7",
            "status": "OPEN",
        }]
        with self.assertRaisesRegex(ValueError, "g7_error_without_failed_check"):
            self.validate(response)

    def test_extra_response_field_is_rejected(self):
        response = self.valid_response()
        response["unbound_claim"] = "tampered"
        with self.assertRaisesRegex(ValueError, "g7_response_shape"):
            self.validate(response)

    def test_program_rejects_a_response_changed_after_cli_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            response_path = Path(temporary) / "response.json"
            response_path.write_text('{"decision":"PASS"}', encoding="utf-8")
            response = {"decision": "PASS"}
            review = {"model_response": {"decision": "PASS"}}
            receipt = {"output_sha256": direct_runtime.direct.digest(response_path)}
            direct_runtime.validate_response_binding(review, response, response_path, receipt)

            review["model_response"]["decision"] = "FAIL"
            with self.assertRaisesRegex(ValueError, "review_response_changed"):
                direct_runtime.validate_response_binding(review, response, response_path, receipt)

            review["model_response"] = response
            response_path.write_text('{"decision":"FAIL"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review_response_changed"):
                direct_runtime.validate_response_binding(review, response, response_path, receipt)


if __name__ == "__main__":
    unittest.main()
