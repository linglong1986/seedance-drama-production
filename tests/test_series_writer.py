"""Offline playback, local assembly, grouped writer, evidence and usage regression checks."""
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing, redirect_stdout, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_batch
import direct_pipeline as direct
import direct_runtime as runtime
import model_prompt
import scene_plan
from creation_rules import select_rules


class SeriesWriterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / "project.sqlite"
        shutil.copytree(ROOT / "examples/E03", self.root, dirs_exist_ok=True)
        self.ids = ["E03-01", "E03-02"]
        self.paths = [self.root / (clip + ".json") for clip in self.ids]
        self.calls = []
        self.output = {}
        for path, clip in zip(self.paths, self.ids):
            data = direct.load(path)
            self.output[clip] = dict(execution_prompt=(self.root / data["final"]).read_text(encoding="utf-8"),
                                     postproduction_notes="")
            direct.write(path, dict(data, delivery="model_prompt", final=clip+".new.txt"))

    def plan(self):
        result = scene_plan.plan_scene(self.root / "scene.json", self.paths, write=True)
        return list(map(Path, result["manifests"]))

    def offline_cli(self, argv, *, input, stdout, **kwargs):
        self.calls.append(input)
        def file(flag):
            return Path(argv[argv.index(flag) + 1])
        output = file("--output-last-message")
        schema = direct.load(file("--output-schema"))
        if "execution_prompt" in schema["required"]:
            clip = direct.load(output.parent / "manifest.json")["clip_id"]
            value = dict(self.output[clip])
            if "model_prompt" in schema["required"]:
                value["model_prompt"] = (self.root / (clip + ".model.txt")).read_text(encoding="utf-8")
        else:
            value = {k: self.output[k] for k in schema["required"] if k in self.output}
        direct.write(output, value)
        stdout.write(json.dumps(dict(type="thread.started", thread_id="mock-" + str(len(self.calls)))) + "\n")
        stdout.write(json.dumps(dict(type="turn.completed", usage=dict(input_tokens=150,
                     cached_input_tokens=50, output_tokens=80))) + "\n")
        return SimpleNamespace(returncode=0)

    def batch(self, paths, **options):
        with patch.object(runtime.subprocess, "run", side_effect=self.offline_cli):
            return direct_batch.run_batch(self.registry, paths[::-1], codex="offline", **options)

    def test_grouped_request_real_receipt_path_unique_calls_and_frozen_resume(self):
        paths = self.plan()
        self.assertTrue(all(direct.load(p)["creation_rule_mode"] == "series" for p in paths))
        self.assertTrue(all("creation_rule_mode" not in direct.load(p) for p in self.paths))
        result = self.batch(paths)
        self.assertEqual(result["pending"], [], result)
        self.assertEqual(result["canvas_ready"], self.ids[:1])
        self.assertEqual(result["canvas_pending"], self.ids[1:])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["writer_usage"]["E03"], dict(receipts=1, input_tokens=150,
                         cached_input_tokens=50, output_tokens=80))
        self.assertEqual(self.calls[0].count("台身遮住它"), 1)
        self.assertNotIn("先建立或复核文字空间图", self.calls[0])
        self.assertNotIn("九件事", self.calls[0])
        self.assertNotIn("另写", self.calls[0])
        self.assertNotIn(str(self.root), self.calls[0])
        for row, clip in zip(result["clips"], self.ids):
            self.assertEqual(row["written_together"], self.ids)
            folder = runtime.run_directory(self.registry, clip, "R1")
            report = direct.load(folder / "model_check.json")
            self.assertEqual(report["method"], "local_from_execution_prompt")
            self.assertFalse(report["errors"])
            bound = direct.load(folder / "loaded_bindings.json")
            self.assertEqual(bound["scene_request"]["context_id"], "mock-1")
            self.assertEqual(bound["scene_request"]["input_chars"], len(self.calls[0]))
            self.assertLess(bound["creation_selection"]["sent_chars"], 3000)
            self.assertEqual(direct.receipt_context(bound["scene_request"]["receipt"], "creation"), "mock-1")
        with closing(direct.connect(self.registry)) as db:
            tasks = [direct.get_task(db, clip, "R1") for clip in self.ids]
            self.assertEqual([r["context"] for r in tasks], ["mock-1", None])
            self.assertEqual(len({r["creation_receipt"] for r in tasks}), 1)
        with zipfile.ZipFile(result["clips"][-1]["episode_package"]) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(json.loads(z.read("00_集审查索引.json"))["g7_state"], "G7=NOT_RUN")
            manual = z.read("g7_input_manual.txt").decode()
            self.assertEqual(manual.count("台身遮住它"), 1)
            self.assertEqual(manual.count("独立只读 G7 专业审查"), 1)
            self.assertIn("预排/E03-02/R1/model_prompt.txt", z.namelist())
            for output in self.output.values():
                self.assertIn(output["execution_prompt"].strip(), manual)
            for rule in runtime.rule_plan({}):
                self.assertEqual(z.read(rule["binding_path"]), Path(rule["path"]).read_bytes())
        replay = self.batch(paths)
        self.assertEqual(replay["writer_usage"], {})
        self.assertFalse(replay["pending"])
        self.assertEqual(len(self.calls), 1)

    def test_cli_report_keeps_full_results_on_disk_only(self):
        paths = self.plan()
        report = self.root / "full.json"
        args = ["direct_batch.py", str(self.registry), *map(str, paths), "--report", str(report)]
        buf = io.StringIO()
        with patch.object(runtime.subprocess, "run", side_effect=self.offline_cli), patch.object(sys, "argv", args):
            with redirect_stdout(buf):
                self.assertEqual(direct_batch.main(), 1)  # Second prompt still needs the approved seam.
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary["drafts"], 1)
            self.assertFalse(summary["exceptions"])
            self.assertNotIn("binding", buf.getvalue())
            self.assertIn("binding", direct.load(report)["clips"][0])
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                direct_batch.main()
            self.assertEqual(len(self.calls), 1)

    def test_never_merge_two_scenes_even_with_matching_sources_and_free_slots(self):
        import test_scene_groups
        other = test_scene_groups.GroupBatch()
        other.setUp()
        self.addCleanup(other.doCleanups)
        self.registry = other.db
        self.output = {clip: {key: val for key, val in json.loads(raw).items() if key != "model_prompt"}
                       for clip, raw in other.responses.items()}
        result = self.batch(other.paths, scene_size=4)
        self.assertFalse(result["pending"], result)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual([r["written_together"] for r in result["clips"]],
                         [other.order[:2]] * 2 + [other.order[2:]] * 2)
        self.assertEqual(result["writer_usage"]["E03"]["receipts"], 2)

    def test_changed_shared_receipt_fails_before_second_freeze(self):
        paths = self.plan()
        original = runtime.prepare_creation
        def prepare(*args):
            result = original(*args)
            if self.calls and args[-1]["clip_id"] == "E03-02":
                first = runtime.run_directory(self.registry, self.ids[0], "R1")
                (first / "creation_response.txt").write_text("changed", encoding="utf-8")
            return result
        with patch.object(runtime, "prepare_creation", side_effect=prepare):
            result = self.batch(paths)
        self.assertEqual(result["pending"], self.ids[1:])
        self.assertEqual(result["clips"][1]["error"], "context_input_output_changed")
        self.assertFalse((self.root / "E03-02.new.txt").exists())

    def test_single_request_option_keeps_individual_contexts(self):
        result = self.batch(self.plan(), scene_size=1)
        self.assertEqual(result["pending"], [], result)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(result["writer_usage"]["E03"]["receipts"], 2)
        self.assertNotIn("罗姨迎着她的目光开口", self.calls[0])

    def test_explicit_mode_takes_priority_and_breaks_group(self):
        path = self.paths[1]
        direct.write(path, dict(direct.load(path), creation_rule_mode="auto"))
        result = self.batch(self.plan())
        self.assertEqual(result["pending"], [], result)
        self.assertEqual([r["writer_mode"] for r in result["clips"]], ["series", "auto"])
        self.assertEqual(len(self.calls), 2)
        self.assertIn("附加交付", self.calls[1])

    def test_first_clip_error_does_not_publish_or_repeat_the_tail(self):
        self.output[self.ids[0]]["execution_prompt"] = self.output[self.ids[0]]["execution_prompt"].replace(
            "今天就到这儿。", "错词。")
        paths = self.plan()
        for _ in range(2):
            result = self.batch(paths)
            self.assertEqual(result["pending"], self.ids, result)
            self.assertEqual(result["clips"][1]["state"], "AWAITING_GROUP_CLIP")
            self.assertFalse((self.root / "E03-02.new.txt").exists())
        self.assertEqual(len(self.calls), 1)

    def test_bad_group_members_cannot_be_arbitrarily_zipped(self):
        del self.output[self.ids[1]]
        result = self.batch(self.plan())
        self.assertEqual(result["clips"][0]["error"], "invalid_scene_response")
        self.assertEqual(result["pending"], self.ids)
        self.assertFalse((self.root / "E03-01.new.txt").exists())

    def test_second_clip_keeps_its_own_check(self):
        self.output[self.ids[1]]["execution_prompt"] = self.output[self.ids[1]]["execution_prompt"].replace(
            "明早你开门。", "明早她开门。")
        result = self.batch(self.plan())
        self.assertEqual(result["pending"], self.ids[1:], result)
        self.assertEqual(result["clips"][1]["state"], "FAILED")
        self.assertEqual(len(self.calls), 1)

    def test_new_manifest_defaults_to_series_without_extra_configuration(self):
        data = direct.load(self.paths[0])
        rules = runtime.rule_plan(data)
        self.assertNotIn("creation_rule_mode", data)
        audit = {}
        runtime.creation_prompt(data, [], rules, audit=audit)
        self.assertEqual(audit["mode"], "series")
        self.assertEqual(direct.check(self.paths[0])["creation_rule_preview"]["mode"], "series")

    def test_series_falls_back_before_selecting_the_schema(self):
        data = dict(direct.load(self.paths[0]), creation_rule_mode="series")
        rules = runtime.rule_plan(data)
        digest = runtime.ruleset_digest(runtime.rule_bindings(rules))
        for extra, mode in [
            (dict(source_files=data["source_files"][:2]), "auto"),
            (dict(continuity={"previous_episode": {"clip_id": "E02-01"}}), "auto"),
            (dict(voice_exceptions=[{}]), "auto"),
            (dict(assets=[dict(voice_bindings=[])]), "auto"),
            (dict(performance_cues={"shot-01": ["必须另写"]}), "auto"),
            (dict(performance_triggers=[dict(source_cue="抬头", cue="仰头")]), "auto"),
            (dict(performance_triggers=1), "auto"),
            (dict(rule_refs=[dict(id="acting-core")]), "full"),
        ]:
            _, info = select_rules(dict(data, **extra), rules, digest)
            self.assertEqual(info["mode"], mode)
            self.assertIn("reason", info)
        _, info = select_rules(data, rules, "changed")
        self.assertEqual(info["mode"], "full")

    def test_assembly_preserves_speech_and_frame_boundaries(self):
        for clip, path in zip(self.ids, self.plan()):
            data = direct.load(path)
            source = self.output[clip]["execution_prompt"]
            result = model_prompt.assemble_series(source)
            self.assertFalse(model_prompt.inspect_pair(data, source, result)["errors"])
            self.assertNotIn("9:16", result)
            self.assertNotIn("【", result)
            self.assertIn("无对白字幕、无额外叠字、无人名条", result)
            for event in data["dialogue"]:
                self.assertEqual(result.count(event["text"]), 1)
                self.assertIn(event["voice_ref"], result)
        self.assertIn("镜02，4–8秒，双人中景", result)
        single = self.output[self.ids[0]]["execution_prompt"]
        self.assertIn("都清晰。柜台东南侧", model_prompt.assemble_series(single.replace("都清晰。", "都清晰")))
        with self.assertRaisesRegex(ValueError, "unknown_camera_shot"):
            model_prompt.assemble_series(single.replace("镜01，柜台", "镜03，柜台"))

    def test_different_source_versions_and_candidate_text_never_collapsed(self):
        def bundle(body):
            source = json.dumps([dict(content=body)])
            return {"packet": "源依据和直接接缝\n"+source+"\n冻结候选正式执行词\n源依据和直接接缝\n"+source}
        bundles = [bundle(v) for v in ("A", "A", "B")]
        before = bundles[-1]["packet"]
        sections = runtime.shared_packet_sections(bundles)
        self.assertEqual(len(sections), 1)
        self.assertEqual(bundles[-1]["packet"], before)
        self.assertTrue(bundles[0]["packet"].endswith('[{"content": "A"}]'))

    def test_unknown_usage_is_never_reported_as_zero(self):
        rows = [dict(clip_id=clip, _writer_receipts=[dict(tokens=t)])
                for clip, t in zip(self.ids, [[dict(input_tokens=10, output_tokens=4)], "OPEN"])]
        self.assertEqual(direct_batch.writer_usage(rows)["E03"],
                         dict(receipts=2, input_tokens="OPEN", output_tokens="OPEN", cached_input_tokens="OPEN"))
        self.assertTrue(all("_writer_receipts" not in r for r in rows))
