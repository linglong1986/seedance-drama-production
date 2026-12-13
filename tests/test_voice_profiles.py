"""A character's approved voice stays constant while line delivery may change."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import direct_pipeline as direct
import direct_runtime as runtime
import g7_revision
import model_prompt
from direct_dialogue import voice_contract, voice_lines


class VoiceProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "examples/E04-01", self.root, dirs_exist_ok=True)
        self.manifest = self.root / "manifest.json"
        self.data = direct.load(self.manifest)
        self.source = (self.root / self.data["final"]).read_text(encoding="utf-8")
        self.model = (self.root / "model_prompt.txt").read_text(encoding="utf-8")
        self.profile = self.data["dialogue"][0]["voice_ref"]
        self.line = "摄影师固定音色：" + self.profile

    def errors(self, text):
        direct.write(self.manifest, self.data)
        (self.root / self.data["final"]).write_text(text, encoding="utf-8")
        return {e["code"] for e in direct.check(self.manifest)["errors"]}

    def test_offscreen_repeated_speech_shares_one_voice(self):
        self.assertFalse(self.errors(self.source))
        for who, code in [(self.line, "duplicate_fixed_voice"),
                          ("摄影师固定音色：另一声线", "conflicting_fixed_voice_definitions"),
                          ("母亲固定音色：温和女声", "voice_for_silent_role")]:
            with self.subTest(code=code):
                extra = self.line + "\n" + who
                source = self.source.replace(self.line, extra)
                self.assertIn(code, self.errors(source))
                report = model_prompt.inspect_pair(self.data, source, self.model.replace(self.line, extra))
                self.assertTrue(any(e.startswith(code + ":") for e in report["errors"]))
        self.assertIn("missing_fixed_voice", self.errors(self.source.replace(self.line, "")))
        self.assertIn("fixed_voice_outside_sound", self.errors(self.source + "\n" + self.line))

    def test_quoted_profile_is_not_spoken_and_cannot_be_paraphrased(self):
        approved = "“成年男声，普通话，中低音区，音质温润。平时说得从容，着急时放轻声音。”"
        for event in self.data["dialogue"]:
            event["voice_ref"] = approved
        source = self.source.replace(self.profile, approved)
        compact = self.model.replace(self.profile, approved)
        self.assertFalse(self.errors(source))
        self.assertFalse(model_prompt.inspect_pair(self.data, source, compact)["errors"])
        self.assertEqual(len(g7_revision.timeline(source)), 2)
        self.assertIn("fixed_voice_changed", self.errors(source.replace("从容", "缓慢")))
        self.assertIn("fixed_voice_changed", self.errors(source.replace(approved, approved[1:-1])))
        self.assertFalse(self.errors(source.replace("音量放轻", "停半拍，音量放轻")))
        self.assertTrue(g7_revision.compare(source, source.replace("从容", "缓慢"))["differences"])

    def test_silent_clip_keeps_ambience_and_omits_all_profiles(self):
        self.data["dialogue"] = []
        del self.data["performance_triggers"]
        def silent(body):
            return "\n".join(line for line in body.splitlines() if "摄影师台词" not in line)
        text = silent(self.source)
        self.assertIn("voice_for_silent_role", self.errors(text))
        source = text.replace(self.line, "")
        self.assertFalse(self.errors(source))
        self.assertIn("布料摩擦声", source)
        self.assertFalse(model_prompt.inspect_pair(self.data, source, silent(self.model).replace(self.line, ""))["errors"])

    def test_contract_uses_speaker_not_position_or_delivery(self):
        events = [dict(id=str(i), speaker="许宁", voice_ref="同一声线", screen_position=position, kind=kind)
                  for i, (position, kind) in enumerate([("画内", "台词"), ("画外", "台词"), ("画外", "心声")])]
        events.append(dict(id="N", speaker="旁白", voice_ref="另一声线", kind="旁白"))
        sound = "许宁固定音色：同一声线\n旁白固定音色：另一声线"
        self.assertFalse(voice_contract(events, sound=sound))
        events[2]["voice_ref"] = "紧张版声线"
        self.assertIn("inconsistent_dialogue_voice", {e["code"] for e in voice_contract(events, sound=sound)})

    def test_two_person_mapping_is_by_role_not_first_speaker(self):
        guide = (ROOT / "seedance-acting/references/voice.md").read_text(encoding="utf-8")
        mapping = "\n".join(line for line in guide.splitlines() if "参考：@" in line)
        self.assertEqual(len(mapping.splitlines()), 4)
        assets = [dict(id=f"asset{i}", upload_slot=i, mapping_status="CONFIRMED",
                       owner=person, kind=kind, reference=tag)
                  for i, (person, kind, tag) in enumerate([
                      ("许宁", "character", "@image1"), ("许宁", "audio", "@audio1"),
                      ("顾航", "character", "@image2"), ("顾航", "audio", "@audio2")], 1)]
        def check(text):
            errors = []
            direct.check_assets({"assets": assets}, self.root, text, errors, [], {})
            return {error["code"] for error in errors}
        self.assertFalse(check(mapping))
        swapped = mapping.replace("@audio1", "@tmp").replace("@audio2", "@audio1").replace("@tmp", "@audio2")
        self.assertIn("asset_wrong_binding", check(swapped))

    def test_bound_roster_allows_silent_people_without_copying_them(self):
        roster = self.root / "voices.json"
        draft = direct.load(ROOT / "seedance-acting/references/voice-profile.template.json")["profiles"][0]
        speaker = dict(draft, character_id="P", speaker="摄影师", status="CONFIRMED",
                       source_refs=["SOURCE-01#L12"], voice_ref=self.profile)
        silent = dict(draft, character_id="M", speaker="母亲")
        item = dict(path=roster.name, kind="voice_profiles")
        self.data["source_files"].append(item)

        def bind(*roles):
            direct.write(roster, {"profiles": list(roles)})
            item["sha256"] = direct.digest(roster)
            return self.errors(self.source)

        self.assertFalse(bind(speaker, silent))
        item["line_range"] = [1, 2]
        self.assertIn("voice_source_requires_whole_file", bind(speaker))
        del item["line_range"]
        self.assertIn("voice_source_missing", bind(silent))
        self.assertIn("voice_source_open", bind(dict(speaker, status="OPEN")))
        self.assertIn("duplicate_voice_identity", bind(speaker, speaker))
        self.assertIn("duplicate_voice_identity", bind(speaker, dict(silent, character_id="P")))
        self.assertIn("invalid_voice_source", bind(dict(speaker, source_refs=[])))
        for reference in ("SOURCE-01#L999", "SOURCE-03#L1", "SOURCE-99#L1"):
            self.assertIn("voice_source_locator_invalid", bind(dict(speaker, source_refs=[reference])))
        self.assertIn("invalid_voice_source", bind(dict(speaker, voice_ref=None)))
        self.assertIn("invalid_voice_source", bind(dict(speaker, current_emotion="急切")))
        direct.write(roster, {"profiles": [speaker]})
        self.assertIn("source_or_protection_hash_changed", self.errors(self.source))

    def test_voice_template_fields_and_example(self):
        from jsonschema import Draft202012Validator
        schema = direct.load(ROOT / "schemas/voice_profiles.schema.json")
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        draft = direct.load(ROOT / "seedance-acting/references/voice-profile.template.json")
        validator.validate(draft)
        validator.validate(direct.load(ROOT / "examples/E03/voices.json"))
        self.assertEqual(draft["profiles"][0]["status"], "OPEN")
        for key in ("age", "language", "origin_or_accent", "timbre", "register", "pace",
                    "delivery", "emotional_baseline", "under_pressure"):
            role = draft["profiles"][0].copy()
            self.assertIsNone(role.pop(key))
            self.assertFalse(validator.is_valid({"profiles": [role]}))

    def test_shared_source_catches_joint_manifest_and_text_drift_before_creation(self):
        shutil.copytree(ROOT / "examples/E03", self.root, dirs_exist_ok=True)
        self.assertFalse(direct.check(self.root / "E03-01.json")["errors"])
        self.manifest = self.root / "E03-02.json"
        self.data = direct.load(self.manifest)
        source = (self.root / self.data["final"]).read_text(encoding="utf-8")
        name, original = voice_lines(source)[0]
        self.assertEqual(name, "罗姨")
        self.data["dialogue"][0]["voice_ref"] = "清亮的年轻女声"
        self.assertIn("voice_source_mismatch", self.errors(source.replace(original, "清亮的年轻女声")))
        self.data["final"] = "new.txt"
        direct.write(self.manifest, self.data)
        registry = self.root / "registry.sqlite"
        direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[self.manifest],
                                        episode_complete=True, registry=registry))
        args = SimpleNamespace(registry=registry, clip="E03-02", revision="R1", parallel=1, timeout=1, codex="unused")
        with patch.object(runtime, "launch") as launch:
            result = runtime.run_direct(args)
        launch.assert_not_called()
        self.assertIn("voice_source_mismatch", result["error"])
        self.assertFalse((self.root / "new.txt").exists())
