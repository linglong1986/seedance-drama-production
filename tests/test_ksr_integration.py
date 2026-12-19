"""Check migration provenance and actual DIRECT packets. No generation or G7 invocation."""
import hashlib
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import creation_rules
import direct_pipeline as direct
import direct_runtime as runtime


REF = ROOT / "references"
LEDGER = direct.load(REF / "KSR_DIRECTOR_PLUS_V5_SOURCE.json")
AUDIT = REF / "KSR_DIRECTOR_PLUS_V5_MIGRATION_AUDIT.md"
IDS = ["director-core", "acting-core", "seedance-unified", "natural-language-core",
       "project-contract-core", "location-designer-core"]
# The new or revised paragraphs also apply to clips without speech or media.
SHARED = {"director-core": (18, 20, 30, 31, 33, 49, 53, 86, 90, 94, 98, 102, 106),
          "acting-core": (9, 11, 15, 35, 37, 53, 77, 87)}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read(key):
    return (ROOT / LEDGER["paths"][key]).read_text(encoding="utf-8")


def packet(data, rules):
    audit = {}
    raw = runtime.creation_prompt(data, [], rules, audit=audit)
    rows = json.loads(raw.split("本次适用的静态专业规则\n", 1)[1])
    return audit, rows


class MigrationTests(unittest.TestCase):
    def test_source_inventory_and_approved_decisions(self):
        # Verify the reviewed inventory offline, without importing a third-party distribution.
        self.assertEqual(LEDGER["archive"]["sha256"],
                         "ce61128e382702a7e0e17662a033d8544f2a22962bb72c12a88e952d33917dd3")
        self.assertEqual(digest(json.dumps(LEDGER["files"], sort_keys=True)),
                         "501aec4a1068925cad985fb8814003d9848bd52c8a4ab4ed8d0f1db388939b3d")
        counts = dict(K=35, E=10, A=47, B=10, T=21, S=2)
        records = LEDGER["records"]
        self.assertEqual(len(records), 125)
        self.assertEqual(list(LEDGER["groups"]), list(counts))
        self.assertEqual([r["id"] for r in records],
                         [f"{k}{i:02}" for k, n in counts.items() for i in range(1, n + 1)])
        # Pin IDs, exact original spans and decisions, independent of editable explanatory text.
        approved = [[r[k] for k in ("id", "source", "lines", "decision")] for r in records]
        self.assertEqual(digest(json.dumps(approved[:123])),
                         "a4e8a3f3ef4a56a28feac33685cdc4eb835a535fd89b4d996feb3238833fd5a8")
        self.assertEqual(approved[123:], [["S01", "S", [[40, 40]], "ADAPT"],
                                          ["S02", "S", [[52, 64]], "ADAPT"]])
        self.assertEqual(digest(json.dumps(approved)),
                         "cf3dc0f4c5b18e71e6b8f0b37be36f023092bd0786a7805a3fce6f4ae70a762b")
        extra = {r["id"]: len(r["detail"]) for r in records if "detail" in r}
        self.assertEqual(extra, {"A33": 6, "A42": 6, "T09": 7, "T19": 6, "S02": 10})

    def test_audit_matches_ledger_and_live_locations(self):
        text = AUDIT.read_text(encoding="utf-8")
        paths = {k: read(k).splitlines() for k in LEDGER["paths"]}
        for link in re.findall(r"\]\(([^)]+)\)", text):
            self.assertTrue((REF / unquote(link)).is_file(), link)
        seen = re.findall(r"^\|([KEABTS]\d{2})\|", text, re.M)
        self.assertEqual(seen, [r["id"] for r in LEDGER["records"]])
        for r in LEDGER["records"]:
            with self.subTest(record=r["id"]):
                for a, b in r["lines"]:
                    self.assertTrue(1 <= a <= b <= LEDGER["files"][r["source"]]["lines"])
                for key in ("native", "target", "intent", "boundary", "verify"):
                    self.assertTrue(r[key])
                for loc in r["target"]:
                    key, start, end = re.fullmatch(r"([A-Z]+)(\d+)(?:-(\d+))?", loc).groups()
                    self.assertTrue(1 <= int(start) <= int(end or start) <= len(paths[key]))
                    self.assertTrue(paths[key][int(start)-1].strip())
                spans = ",".join(str(a) if a == b else f"{a}-{b}" for a, b in r["lines"])
                row = [r["id"], spans, r["intent"], "、".join(r["native"]), r["decision"],
                       "、".join(r["target"]), r["boundary"], r["verify"]]
                self.assertIn("|" + "|".join(row) + "|", text)
                for d in r.get("detail", []):
                    self.assertIn(f"|{d['item']}|{d['decision']}|{d['handling']}|", text)

    def test_skill_field_destinations(self):
        anchor, structure = LEDGER["records"][-2:]
        self.assertEqual(anchor["target"], ["D9", "D20", "D49", "D53"])
        section = AUDIT.read_text(encoding="utf-8").split("## SKILL.md 独有规则\n", 1)[1].split("\n## ", 1)[0]
        self.assertEqual(re.findall(r"^\|(S\d{2})\|", section, re.M), ["S01", "S02"])
        for record in (anchor, structure):
            for key in ("decision", "boundary", "verify"):
                self.assertTrue(record[key].strip())
        # Pin both the clauses and the exact compiler columns for each source field.
        destinations = {
            "镜号": ("DC54、D41、U41", ["光学与景别"]),
            "锚点": ("D53、U37", ["镜头组织"]),
            "机位": ("D76、D86", ["空间布局", "首帧与站位", "摄影机"]),
            "景别": ("D90、D37", ["光学与景别"]),
            "运镜": ("D86、U33", ["摄影机"]),
            "画面": ("D94、D49", ["光学与景别", "动作与对白时间轴"]),
            "光位": ("D106", ["光线"]),
            "演出": ("AT69、A9、U43", ["角色表演任务", "动作与对白时间轴"]),
            "台词": ("P17、U49", ["动作与对白时间轴"]),
            "声音": ("D86、U47、U51", ["声音"]),
        }
        details = structure["detail"]
        self.assertEqual([d["item"] for d in details], list(destinations))
        table = section.split("### S02", 1)[1]
        self.assertEqual([row for row in table.splitlines() if row.startswith("|")][2:],
                         [f"|{d['item']}|{d['decision']}|{d['handling']}|" for d in details])
        for line, detail in enumerate(details, 55):
            item, handling = detail["item"], detail["handling"]
            with self.subTest(field=item):
                clauses, expected_columns = destinations[item]
                self.assertEqual(detail["decision"], "ADAPT")
                self.assertTrue(handling.startswith(f"S{line} · "))
                self.assertTrue(handling.endswith(f"（{clauses}）"))
                for loc in clauses.split("、"):
                    self.assertIn(loc, structure["target"])
                    key, n = re.fullmatch(r"([A-Z]+)(\d+)", loc).groups()
                    self.assertTrue(read(key).splitlines()[int(n) - 1].strip())
                columns = re.findall(r"【([^】]+)】", handling)
                self.assertEqual(columns, expected_columns)
                self.assertLessEqual(set(columns), set(direct.HEADINGS))
                if item == "锚点":
                    self.assertEqual(re.findall(r"S\d{2}", handling), [f"S{line}", anchor["id"]])
                    self.assertIn("D53", clauses.split("、"))

    def test_existing_director_design_works_without_an_anchor_field(self):
        # The approved two-shot plan uses its original three columns and one compiler output.
        manifest = ROOT / "examples/E03/E03-02.json"
        data = direct.load(manifest)
        design, = [s for s in data["source_files"] if s["kind"] == "director_design"]
        plan = (manifest.parent / design["path"]).read_text(encoding="utf-8")
        self.assertIn("| Clip / 镜 | 时窗 | 画面与切点 |", plan)
        self.assertEqual(re.findall(r"^\| E03-02 / (\d+) \|", plan, re.M),
                         [shot["id"].removeprefix("shot-") for shot in data["shots"]])
        self.assertEqual(re.findall(r"^`(\w+)`$", read("DC"), re.M), ["DirectorPlan"])
        self.assertEqual(re.findall(r"^`(\w+)`$", read("CC"), re.M), ["CompilerOutput"])
        execution = (manifest.parent / data["final"]).read_text(encoding="utf-8")
        self.assertEqual([name for name, _ in direct.sections_of(execution)], direct.HEADINGS)
        self.assertEqual(len(direct.HEADINGS), 15)
        self.assertEqual(direct.check(manifest)["errors"], [])

    def test_native_stages_and_historical_sources(self):
        source = direct.load(REF / "SOURCE_MANIFEST.json")
        self.assertEqual(digest(json.dumps(source, sort_keys=True)),
                         "e703b5e788ca568707c2d969fe7edb044e61d486ced4167e1f9314b09637edcb")
        for item in source["mapped_sources"]:
            self.assertEqual(direct.digest(ROOT / item["path"]), item["sha256"])
        # The shared direction, bodily channel, original task, examples and coordination remain intact.
        order = ["0. Read the WHOLE scene dialogue first", "1. Goal of the SCENE",
                 "1a. The ENDING names the event", "1b. ALL in one event",
                 "1c. The PHYSICAL ACTION is the channel", "2. Each character's MOTIVE",
                 "3. Each character's GOAL", "4. OBSTACLE", "5. TACTIC"]
        self.assertEqual([s.rstrip("。") for s in read("AT").splitlines()
                          if re.match(r"^\d[a-c]?\. ", s)], order)
        for key, count, fingerprint in [
            ("AT", 65, "abe4de3824192c55ed0c214e0eac6502f1a4af1321d3dde58a90b69c38b39dbc"),
            ("DC", 54, "f60338a49c7b337510329015f27dd091f64ad1a057f3ff44f2f2ea8f4e244ebf"),
        ]:
            self.assertEqual(digest("".join(read(key).splitlines(keepends=True)[:count])), fingerprint)
        self.assertIn("DirectorPlan", read("DS"))
        self.assertIn("ActingPlan", read("AS"))
        self.assertIn("### 交付 ActingPlan", read("AT"))
        self.assertIn("不进入执行词", read("AT"))

    def test_omitted_paragraphs_are_the_same_as_before_migration(self):
        # Fingerprints cover the actual old omitted texts, not their line numbers.
        rules = runtime.rule_plan({})
        for group, expected in [
            ("OTHER_STAGES", "7e2fd90bf7562b9d18cc493c8df787feca8c85779083bc64ae9c4353b962813d"),
            ("SPEECH", "3105a70dc991cd0681f7144056ff2d3e4f084920631ebf1d490df08324349a62"),
            ("MEDIA", "b8ca96f437b3f0d25ed5d080641dd2e435634d229e0621f7351f79c013a60940"),
        ]:
            bodies = []
            for row in rules:
                lines = row["content"].splitlines(keepends=True)
                for a, b in getattr(creation_rules, group).get(row["id"], []):
                    self.assertTrue(1 <= a <= b <= len(lines))
                    bodies.append([row["id"], "".join(lines[a-1:b])])
            self.assertEqual(digest(json.dumps(bodies, ensure_ascii=False)), expected, group)

    def test_new_methods_reach_every_creation_view(self):
        rules = runtime.rule_plan({})
        self.assertEqual([r["id"] for r in rules], IDS)
        self.assertEqual(runtime.ruleset_digest(runtime.rule_bindings(rules)), creation_rules.REVIEWED_RULESET)
        self.assertEqual(LEDGER["target_binding"], "G7-RULE-BINDINGS-1.21")
        self.assertEqual(direct.load(REF / "G7_RULE_BINDINGS.json")["manifest_version"], "G7-RULE-BINDINGS-1.24")
        self.assertEqual(rules[0]["version"], "v9.9.7-DIRECT")
        self.assertEqual(rules[1]["version"], "v9.9.5-DIRECT")
        self.assertEqual(rules[4]["version"], "v9.9.7-DIRECT")
        event = direct.load(ROOT / "examples/E02-01/manifest.json")["dialogue"][0]
        for kind, screen, cue in [("", "", ""), ("台词", "画内", "短收"), ("台词", "画外", "压低声音"),
                                  ("心声", "画外", "闭唇"), ("旁白", "画外", "平静"),
                                  ("台词", "画外", "电话另一端，轻声短收")]:
            for assets in ([], [dict(id="p1", owner="周远", reference="@image1", upload_slot=1)]):
                with self.subTest(kind=kind, cue=cue, media=bool(assets)):
                    events = [dict(event, kind=kind, screen_position=screen, delivery_cue=cue)] if kind else []
                    audit, rows = packet(dict(version=direct.VERSION, dialogue=events, assets=assets), rules)
                    self.assertEqual(audit["mode"], "auto")
                    self.assertEqual("speech" in audit["omitted_groups"], not events)
                    self.assertEqual("media" in audit["omitted_groups"], not assets)
                    self.assertEqual([r["id"] for r in rows], IDS)
                    for original, sent in zip(rules, rows):
                        key = original["id"]
                        lines = original["content"].splitlines()
                        for n in SHARED.get(key, ()):
                            self.assertIn(lines[n-1], sent["content"].splitlines(), (key, n))
                        self.assertEqual(digest(sent["content"]), audit["excerpts"][key]["sent_sha256"])
                    if not events and not assets:
                        self.assertLess(audit["sent_chars"], audit["source_chars"] * .8)

    def test_conditional_choices_and_project_limits_stay_available(self):
        # These are protected alternatives in the actual excerpts, not a score for generated art.
        spec = dict(version=direct.VERSION, dialogue=[], assets=[])
        _, rows = packet(spec, runtime.rule_plan(spec))
        bodies = {r["id"]: r["content"] for r in rows}
        for rule, choices in {
            "director-core": ("简单近景只核必要关系", "固定机位保持固定", "也可留在听者身上",
                              "只从批准的发声和声音设计中选", "按注意力的去向保留或改变景别",
                              "片内各镜仍按剧情选景别", "必须用明显不同的景别",
                              "需要对照剪时", "若要辨认细小反应，先试稳住画面"),
            "acting-core": ("群体有统一口令或仪式时可以整齐", "锁定不动、克制或近景戏保留限制",
                            "须有批准资料和当下触发", "不强加反差或秘密", "不猜米数",
                            "依据不足就不推断", "不按头衔安排强弱"),
            "location-designer-core": ("LAYOUT_ONLY", "不生成参考图，不调用图像生成工具"),
            "seedance-unified": ("当前入口每段最多 30 秒，可含多镜", "不要按固定间隔换镜或制造反转", "不预设人数和画幅"),
        }.items():
            for clause in choices:
                with self.subTest(rule=rule, clause=clause):
                    self.assertIn(clause, bodies[rule])

    def test_fallback_keeps_full_bound_text(self):
        data = dict(version=direct.VERSION, dialogue=[], assets=[])
        for extra, reason in [({"creation_rule_mode": "full"}, "requested"),
                              ({"rule_refs": [{"id": "acting-core"}]}, "explicit_rule_refs"),
                              ({}, "unreviewed_ruleset")]:
            spec = {**data, **extra}
            rules = runtime.rule_plan(spec)
            with patch.object(creation_rules, "REVIEWED_RULESET", "0"*64):
                audit, rows = packet(spec, rules)
            self.assertEqual((audit["mode"], audit["reason"], rows), ("full", reason, rules))
        with self.assertRaisesRegex(ValueError, "task_rule_reference_binding_mismatch"):
            runtime.rule_plan(dict(data, rule_refs=[dict(id="director-core", version="v9.9.4-DIRECT")]))

    def test_same_size_inside_clip_and_locked_contract_mutations(self):
        # Adapt the original five-second hold example into two consecutive medium shots.
        base = ROOT / "examples/E01-01"
        data = direct.load(base / "manifest.json")
        text = (base / data["final"]).read_text(encoding="utf-8")
        self.assertEqual([k for k, _ in direct.sections_of(text)], direct.HEADINGS)
        self.assertEqual(len(direct.HEADINGS), 15)
        # Keep the within-clip edit distinct from the registered direct joins in test_episode_rhythm.
        data["shots"] = [dict(id="shot-01", time=[0, 2.5]), dict(id="shot-02", time=[2.5, 5])]
        data["assets"] = [dict(id="ref", owner="林夏", reference="@image1", upload_slot=1,
                               mapping_status="CONFIRMED")]
        text = (text.replace("本段纯文字生成。", "林夏人物参考：@image1；外形")
                .replace("单镜连续观察。陈雨开口和林夏停手在同一画面内完成。", "柜台两人同框，切看两人等待。")
                .replace("【摄影机】", "镜02，双人中景，从头顶到台面，两人同在焦内。\n【摄影机】")
                .replace("【动作与对白时间轴】", "镜02，南侧偏西平视固定。\n【动作与对白时间轴】")
                .replace("镜01，0–5秒", "镜01，0–2.5秒")
                .replace("2–5秒 林夏保持", "2–2.5秒 林夏捏住信封。\n镜02，2.5–5秒\n2.5–5秒 林夏保持"))
        data.update(version=direct.VERSION, final="fixture.txt")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            source = path.parent / "locked.md"
            source.write_text("五秒，两个固定中景。林夏停下递信，陈雨提醒她后两人等待。"
                              "陈雨在画内说「等一下。」原窗 1.5–2.3 秒。", encoding="utf-8")
            data["source_files"][0]["sha256"] = direct.digest(source)
            direct.write(path, data)

            def check(value):
                (path.parent / data["final"]).write_text(value, encoding="utf-8")
                return direct.check(path)

            result = check(text)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["decision"], "REVIEW_REQUIRED")
            self.assertFalse(result["production_release"])
            self.assertEqual([edge["size"] for edge in direct.edge_sizes(data, text).values()], ["中景", "中景"])
            for old, new, expected in [
                ("【物理】", "【另一模板】", "required_sections_changed"),
                ("【摄影机】", "【锚点】\n等待回应。\n【摄影机】", "required_sections_changed"),
                ("林夏人物参考", "陈雨人物参考", "asset_wrong_binding"),
                ("等一下。", "等一等。", "dialogue_contract_changed"),
                ("清亮的青年女声", "另一音色", "fixed_voice_changed"),
                ("1.5–2.3秒", "1.6–2.3秒", "locked_dialogue_endpoints_changed"),
                ("镜02，2.5–5秒", "镜03，2.5–5秒", "shot_identity_order_or_time_changed"),
            ]:
                with self.subTest(change=old):
                    self.assertIn(expected, {e["code"] for e in check(text.replace(old, new))["errors"]})

    def test_one_creation_full_external_archive_and_frozen_rule_guard(self):
        # Only synthetic task files in a temporary directory. The model is never contacted.
        base = ROOT / "examples/E02-01"
        data = direct.load(base / "manifest.json")
        prompt = (base / data["final"]).read_text(encoding="utf-8")
        for item in data["source_files"]:
            item["path"] = str(base / item["path"])
        data.update(version=direct.VERSION, final="fixture.txt")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            direct.write(path, data)
            args = SimpleNamespace(registry=path.with_suffix(".sqlite"), clip=data["clip_id"],
                                   revision=data["revision"], parallel=1, timeout=1, codex="unused")
            direct.dispatch(SimpleNamespace(action="register", group="test", manifests=[path],
                                            episode_complete=True, registry=args.registry))
            authored = json.dumps(dict(execution_prompt=prompt, postproduction_notes=""))
            with patch.object(runtime, "launch", return_value=(authored, {"context_id": "mock"}, path)) as launch:
                result = runtime.run_direct(args)
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1], "creation")
            self.assertEqual(result["state"], "AWAITING_EXTERNAL_G7", result)
            archive = result["g7_review_package"]
            self.assertEqual(archive["g7_state"], "G7=NOT_RUN")
            self.assertFalse(result["production_release"])
            delivery = Path(archive["path"])
            with zipfile.ZipFile(delivery) as z:
                self.assertIsNone(z.testzip())
                self.assertFalse(any("KSR_DIRECTOR_PLUS" in name for name in z.namelist()))
                loaded, = [p for p in z.namelist() if p.endswith("/loaded_bindings.json")]
                info = json.loads(z.read(loaded))
                self.assertEqual(info["ruleset_sha256"], creation_rules.REVIEWED_RULESET)
                self.assertEqual(info["creation_selection"]["input_chars"], len(launch.call_args.args[2]))
                self.assertEqual([r["id"] for r in info["rules"]], IDS)
                for row in info["rules"]:
                    self.assertEqual(z.read(row["binding_path"]), (ROOT / row["binding_path"]).read_bytes())
            # Re-export from a deliberately incompatible mock installation, never touch a frozen file.
            other = Path(tmp) / "other" / LEDGER["paths"]["D"]
            other.parent.mkdir(parents=True)
            other.write_bytes(b"different director edition")
            original = direct.digest(delivery)
            with patch.object(direct, "ROOT", Path(tmp) / "other"):
                with self.assertRaisesRegex(ValueError, "frozen_rule_changed"):
                    runtime.export_episode_review_package(args, None, None, None, None)
            self.assertEqual(direct.digest(delivery), original)
