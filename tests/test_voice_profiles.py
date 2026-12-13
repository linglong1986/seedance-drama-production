"""A character's approved voice stays constant while line delivery may change."""
import json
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

    def test_template_and_schema_cover_reference_and_optional_studio_fields(self):
        from jsonschema import Draft202012Validator
        schema = direct.load(ROOT / "schemas/voice_profiles.schema.json")
        validator = Draft202012Validator(schema)
        props = schema["$defs"]["profile"]
        draft = direct.load(ROOT / "seedance-acting/references/voice-profile.template.json")["profiles"][0]
        traits = set("age voice_gender native_language language origin_or_accent accent_strength "
                     "timbre register pace volume delivery pronunciation stress_pattern intonation "
                     "emotional_baseline under_pressure".split())
        studio = set("vocal_weight brightness resonance breathiness grain distinctive_traits".split())
        control = set("character_id speaker version status source_refs voice_ref".split())
        self.assertEqual(set(draft), traits | studio | control)
        self.assertEqual(set(props["properties"]), set(draft))
        self.assertEqual(set(props["required"]), set(direct.load(ROOT / "examples/E03/voices.json")["profiles"][0]))
        for key in traits | studio:
            self.assertIsNone(draft[key])
            with self.subTest(key=key):
                for value in (None, "已知特征"):
                    self.assertTrue(validator.is_valid({"profiles": [{**draft, key: value}]}))
                for value in (1, [], "", "  ", "一行\n", "一行\u2028另起", "两\r行"):
                    self.assertFalse(validator.is_valid({"profiles": [{**draft, key: value}]}))

    def test_sparse_bilingual_metadata_does_not_rewrite_approved_voice(self):
        profile = direct.load(ROOT / "examples/E03/voices.json")["profiles"][0]
        updated = dict(profile, native_language="法语", language="英语", origin_or_accent="巴黎口音",
                       accent_strength="明显", stress_pattern="习惯重读末音节", intonation="起伏明显",
                       pronunciation="元音圆润", voice_ref="“说英语，带明显的巴黎口音。”")
        sources = [dict(kind="locked_script", content="\n".join(["证据"] * 8)),
                   dict(kind="voice_profiles", content=json.dumps({"profiles": [updated]}))]
        speech = [dict(id="D01", speaker=updated["speaker"], voice_ref=updated["voice_ref"])]
        sound = updated["speaker"] + "固定音色：" + updated["voice_ref"]
        self.assertFalse(voice_contract(speech, sources, sound))
        self.assertIn("fixed_voice_changed", {i["code"] for i in
                      voice_contract(speech, sources, sound.replace("英语", "法语"))})

    def test_trial_and_english_direction_retain_mandarin_and_voice(self):
        root = ROOT / "examples/E05-01"
        manifest = direct.load(root / "manifest.json")
        self.assertFalse(direct.check(root / "manifest.json")["errors"])
        source = (root / manifest["final"]).read_text(encoding="utf-8")
        text = (root / "model_prompt.txt").read_text(encoding="utf-8")
        report = model_prompt.inspect_pair(manifest, source, text)
        self.assertFalse(report["errors"] + report["review"])
        voice = direct.load(root / "voices.json")["profiles"][0]["voice_ref"]
        line = manifest["dialogue"][0]
        for version in (source, text, (root / "trial-en.txt").read_text(encoding="utf-8")):
            self.assertEqual(voice_lines(version), [(line["speaker"], voice)])
            self.assertEqual(version.count(line["text"]), 1)
            self.assertNotIn("under_pressure", version)
        self.assertIn("model_voice_changed", model_prompt.inspect_pair(
            manifest, source, text.replace("越急声音反倒越轻", "一生气就大喊"))["errors"])
        self.assertIn("model_speech_or_delivery_changed", model_prompt.inspect_pair(
            manifest, source, text.replace("后半句轻下来", "每个字都读重音"))["errors"])

    def test_metadata_leak_requests_review_without_changing_locked_speech(self):
        from direct_dialogue import voice_metadata_fields
        extra = '\n{"native_language": "中文", "voice_gender": "男声"}'
        self.assertFalse(self.errors(self.source.replace(self.line, self.line + extra)))
        self.assertIn("voice_metadata_in_prompt", {i["code"] for i in direct.check(self.manifest)["review_required"]})
        report = model_prompt.inspect_pair(self.data, self.source, self.model + extra)
        self.assertEqual(report["review"], ["voice_metadata_in_prompt:native_language,voice_gender"])
        self.assertFalse(report["errors"])
        self.assertEqual(voice_metadata_fields("男声固定音色：voice_gender: 男声"), ["voice_gender"])
        self.assertFalse(voice_metadata_fields("1–2秒 许宁台词（画内，念字段）：「voice_gender: 女声」"))
        self.assertFalse(voice_metadata_fields("平时说话温和，越着急反倒越轻。"))

    def test_writer_gets_voice_continuity_and_local_delivery_instructions(self):
        guide = model_prompt.guide_text()
        self.assertIn("Voice continuity (2.5)", guide)
        self.assertIn("Stable voice qualities", guide)
        self.assertIn("Voice prompt 逐字继承", guide)
        self.assertNotIn("RAPHAEL", guide)
