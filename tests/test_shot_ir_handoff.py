"""Compile complete designs before independent G7 without granting release."""
import hashlib
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "compiler"), str(ROOT / "validators")]
import shot_ir_compiler
import shot_ir_validator as validator
from fov_validator import TEXT_FIELDS, compare_fov_files, prompt_shot_blocks


def confirmed(value):
    return dict(value=value, status="CONFIRMED", source_refs=["src1"])


def make_ir(root, mode):
    shot = dict(shot_id="shot-01", order=1, timeline_ref="t-01", action_refs=[], dialogue_refs=[],
                framing="全景", camera=dict(position="书店门前", movement="固定"), focus="窗台",
                depth_of_field=confirmed("深景深"))
    if mode == "NUMERIC":
        shot.update(fov=confirmed(47), fov_rationale=confirmed("保留柜台两端和窗边的纵深"))
    if mode == "TEXTUAL":
        values = ["全景", "从窗沿到地面", "平视窗边", "柜台居中", "自然透视", "深景深", "固定观察"]
        shot.update(text_camera_design={k: confirmed(v) for k, v in zip(TEXT_FIELDS, values)})
    data = dict(
        ir_version="1.0",
        project=dict(project_id="qa", clip_id="E01-01", source_workflow_version="1.0", language="zh",
                     model_profile_ref="S25", task_type=confirmed("无人书店空镜"), status="READY"),
        story_contract=dict(facts=[], causal_chain=[], relationships=[], locked_facts=[], forbidden_inferences=[]),
        characters=[], assets=[], scene=dict(location=confirmed("书店")), shots=[shot], actions=[], acting={},
        dialogue_ledger=[], audio={"events": []}, continuity={"in": {"props": {}}, "out": {"props": {}}},
        model_constraints=dict(notation_profile=confirmed("DIRECT"), api_parameters={"duration": confirmed(5)}),
        director_locks=[], acceptance=dict(g6={"status": "PASS"}, g7_pre=dict(status="NOT_RUN", immutable_record=True),
                                            g7_post=dict(status="NOT_RUN", immutable_record=True)),
        extensions={}, clip_policies=dict(subtitle_policy=confirmed("NONE")), props=[], prop_states=[],
        timeline=dict(events=[dict(timeline_id="t-01", target_refs=["shot-01"], kind="shot", time_window_s=[0, 5])]))
    facts = {"/" + k: validator.digest(v) for k, v in data.items()}
    path = root / "approval.json"
    path.write_text(json.dumps(dict(authorized_by="fixture", approved_facts=facts)), encoding="utf-8")
    data["source_refs"] = [dict(id="src1", kind="mock", locator=path.name, version="r1",
                                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), status="CONFIRMED",
                                authorized_by=confirmed("fixture"), approved_facts=facts)]
    return data


class HandoffTests(unittest.TestCase):
    def test_handoff_requires_complete_design_and_keeps_review_open(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(validator, "ROOT", Path(tmp)):
            for mode in ("NUMERIC", "TEXTUAL"):
                packet = shot_ir_compiler.compile_packet(make_ir(Path(tmp), mode))
                self.assertEqual(packet["status"], "PENDING_INDEPENDENT_REVIEW")
                self.assertFalse(packet["production_release"])
                self.assertEqual(packet["fov_semantic_requirements"][0]["mode"], mode)
            with self.assertRaisesRegex(ValueError, "unresolved_semantic_review"):
                shot_ir_compiler.compile_packet(make_ir(Path(tmp), "INCOMPLETE"))

    def test_duration_requires_positive_number_and_model_changes_require_approval(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(validator, "ROOT", Path(tmp)):
            ir = make_ir(Path(tmp), "NUMERIC")
            params = ir["model_constraints"]["api_parameters"]
            for value in ("12", True, 0, -1, None):
                params["duration"] = confirmed(value)
                with self.subTest(duration=value):
                    self.assertTrue(validator.validate(ir, True)["structural_errors"])
            params["duration"] = confirmed(31)
            self.assertIn("clip_duration_exceeds_30s", validator.validate(ir, True)["semantic_errors"])
            params["duration"] = confirmed(12)
            self.assertIn("shot_duration_coverage_mismatch", validator.validate(ir, True)["semantic_errors"])
            params["duration"] = confirmed(5)
            params["ratio"] = confirmed("16:9")
            ref = ir["source_refs"][0]
            ref["approved_facts"]["/model_constraints"] = validator.digest(ir["model_constraints"])
            path = Path(tmp) / ref["locator"]
            path.write_text(json.dumps(dict(authorized_by="fixture", approved_facts=ref["approved_facts"])))
            ref["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(shot_ir_compiler.compile_packet(ir)["status"], "PENDING_INDEPENDENT_REVIEW")
            params["ratio"]["value"] = "9:16"
            with self.assertRaisesRegex(ValueError, "fact_not_approved:/model_constraints"):
                shot_ir_compiler.compile_packet(ir)

    def test_fov_evidence_is_bound_to_primary_clip_and_design(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(validator, "ROOT", Path(tmp)):
            root = Path(tmp)
            ir = make_ir(root, "NUMERIC")
            packet = shot_ir_compiler.compile_packet(ir)
            prompt = root / "prompt.txt"
            prompt.write_text("【光学与景别】镜01，FOV 47°。", encoding="utf-8")

            def save(name, data):
                path = root / name
                path.write_text(json.dumps(data), encoding="utf-8")
                return path

            def compare(compiled=packet, segment=47, version=47, owner="E01-01",
                        design=ir, movement=False, **bindings):
                segments = [dict(fov=segment), dict(fov=29 if movement else segment, explicit_cut=movement)]
                continuity = dict(shot_fov_refs=[dict(shot_id="shot-01", segments=segments)])
                versions = [save(r, dict(clip_id=owner, revision=r, shots=[dict(shot_id="shot-01", fov=version)]))
                            for r in ("R0", "R1")]
                versions.append(save("other", dict(clip_id="E01-02", revision="R1",
                                                   shots=[dict(shot_id="shot-02", fov=29)])))
                return compare_fov_files(save("ir", ir), save("packet", compiled), save("design", design),
                                         prompt, [save("segments", continuity)], versions, **bindings)

            self.assertEqual(compare()["status"], "PASS")
            self.assertEqual(compare(movement=True)["status"], "PASS")
            self.assertEqual(compare(expected_clip_id="E01-01", expected_shot_numbers=["01"])["status"], "PASS")
            self.assertEqual(compare(owner="E99-01")["status"], "OPEN")
            for field in ("clip_id", "input_canonical_sha256", "design_sha256", "focus", "depth_of_field"):
                changed = deepcopy(packet)
                if field == "design_sha256":
                    changed["fov_semantic_requirements"][0][field] = "0" * 64
                elif field in ("focus", "depth_of_field"):
                    changed["normalized_shot_ir"]["shots"][0][field] = "门口"
                else:
                    changed[field] = "E99-01" if field == "clip_id" else "0" * 64
                with self.subTest(field=field):
                    outcome = compare(compiled=changed)
                    self.assertEqual(outcome["status"], "FAIL")
                    if field in ("focus", "depth_of_field"):
                        self.assertTrue(any(field in row["detail"] for row in outcome["checks"]))
            for overrides in (dict(segment=29), dict(version=29), dict(expected_clip_id="E99-01"),
                              dict(expected_shot_numbers=["01", "02"]),
                              dict(design={"shots": [dict(ir["shots"][0], focus="门口")]})):
                with self.subTest(inputs=overrides):
                    self.assertEqual(compare(**overrides)["status"], "FAIL")

    def test_empty_ir_and_inline_shots(self):
        with tempfile.TemporaryDirectory() as tmp:
            ir, packet = Path(tmp) / "ir.json", Path(tmp) / "packet.json"
            ir.write_text('{"shots":[]}')
            packet.write_text('{"normalized_shot_ir":{"shots":[]}}')
            self.assertEqual(compare_fov_files(ir, packet)["status"], "FAIL")
        blocks = prompt_shot_blocks("【光学与景别】镜01，FOV 47°。镜02，FOV 29°。")
        self.assertIn("47°", blocks["shot-01"])
        self.assertNotIn("29°", blocks["shot-01"])
        self.assertIn("29°", blocks["shot-02"])
