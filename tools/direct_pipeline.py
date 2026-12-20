"""DIRECT file checks and isolated task bookkeeping. Language work stays in Codex."""
import argparse
import hashlib
import json
import math
import sys
import re
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "validators") not in sys.path:
    sys.path.insert(0, str(ROOT / "validators"))
from production_limits import MAX_CLIP_SECONDS, minimum_duration
from fov_validator import ANGLE, APPROVED_FOV, compare_fov_files
from direct_dialogue import (CANONICAL, HEADINGS, NATURAL, QUOTE, SHOT, TIME_WINDOW, action_windows,
                             align_split_dialogue, dialogue_diagnostics, dialogue_records, mask_visual_quotes,
                             reversed_onsets, sections_of, shot_number, shots_of, unrecognized_speech,
                             voice_contract, voice_lines, voice_metadata_fields)
from voice_continuity import check_mixed_lines, mixed_voice_maps
from clip_framing import conflicting_plan, edge_sizes, framing_review, size_errors
from creation_rules import rule_mode, select_rules
import clip_continuity
import series_plan
from direct_performance import delivery_review, design_notice, performance_diagnostics, trigger_review
from episode_rhythm import episode_id_for_clip, read_plan, require_clip_id

VERSION = "v9.9-DIRECT"
SUPPORTED_MANIFEST_VERSIONS = (VERSION, "v9.8-DIRECT", "v9.7-DIRECT", "v9.6-DIRECT", "v9.5.3-DIRECT")


def dialogue_time_is_inside_window(utterance, allowed_window):
    """A locked dialogue interval is an allowed window containing its delivery."""
    return (isinstance(utterance, list) and len(utterance) == 2
            and isinstance(allowed_window, list) and len(allowed_window) == 2
            and allowed_window[0] <= utterance[0] < utterance[1] <= allowed_window[1])


def crosses_shot_cut(interval, shots):
    """Return whether a dialogue interval occupies more than one shot."""
    if not isinstance(interval, list) or len(interval) != 2:
        return False
    covered = [shot for shot in shots
               if max(interval[0], shot["time"][0]) < min(interval[1], shot["time"][1])]
    return len(covered) > 1


def declares_crosscut_voice_bridge(text, expected, actual, repeated):
    """Use the parsed occurrence. A repeated line needs an event-specific sound note."""
    speaker = expected["speaker"]
    relevant_lines = actual.get("source_line", "").splitlines()
    sound = dict(sections_of(text)).get("声音", "")
    for line in sound.splitlines():
        if not repeated or re.search(r"(?<![\w-])" + re.escape(expected["id"]) + r"(?![\w-])", line):
            relevant_lines.append(line)
    bridge_terms = (r"(?:跨切.{0,24}(?:续声|延续|持续|同场|保留)|"
                    r"(?:原声|同一声源|同一声音).{0,16}跨切|尾音跨切)")
    for line in relevant_lines:
        note = QUOTE.sub("", line)
        if speaker not in note:
            continue
        for match in re.finditer(bridge_terms, note):
            if not re.search(r"(?:不|无|禁止|避免|取消|没有)[^，,。；;（）()]{0,6}$", note[:match.start()]):
                return True
    return False


ASSET_TAG = re.compile(r"@(?:[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*|(?:图片?|图像|视频|音频)\d+)|<<<[^<>]+>>>")


def unbound_tags(assets, text):
    allowed = {tag for item in assets for tag in ASSET_TAG.findall(item["reference"])}
    # A spoken account name is not an upload. Keep tags in delivery instructions.
    tags = set()
    for line in text.splitlines():
        speech = NATURAL.search(line)
        if speech:
            quoted = QUOTE.match(speech["text"])
            suffix = speech["text"][quoted.end():] if quoted else ""
            line = line[:speech.start("text")] + " " + suffix
        tags.update(ASSET_TAG.findall(line))
    return sorted(tags - allowed)


def subtitle_policy_is_explicit(text):
    """Recognize clear equivalent wording for a clean, text-free generated frame."""
    text = "\n".join(mask_visual_quotes(line) for line in text.splitlines())
    normalized = re.sub(r"\s+", "", text)
    no_overlays = re.search(
        r"(?:全程|画面|成片)?(?:不显示|不生成|禁止|不出现|无)(?:任何)?"
        r"[^。；;]{0,12}(?:叠字|文字叠加|叠加文字|额外文字)", normalized)
    no_overlays = no_overlays or "仅用于执行词组织" in normalized or "不进入画面" in normalized
    no_text = re.search(r"(?:全程|画面|成片)?(?:不显示|不生成|禁止|不出现|无)(?:任何)?文字", normalized)
    no_subtitles = re.search(r"(?:全程|画面|成片)?(?:不显示|不生成|禁止|无)(?:任何)?(?:对白)?字幕", normalized)
    no_subtitles = no_subtitles or no_text
    no_name_straps = re.search(
        r"(?:全程|画面|成片)?(?:不显示|不生成|禁止|不出现|无)(?:任何)?"
        r"[^。；;]{0,12}(?:人名条|姓名条|人物字幕条)", normalized)
    if not no_name_straps and (no_overlays or no_text):
        no_name_straps = re.search(r"(?:或|和|及)(?:任何)?(?:人名条|姓名条|人物字幕条)", normalized)
    # Allow short modifiers (colour, language, actor name) between the verb and overlay.
    # Stop at a clause or negation so "显示照片，无字幕" stays valid.
    positive = re.compile(
        r"(?:生成|显示|加上|添加|加入|叠加|出现|插入|配上|打出|呈现|开启|启用|打开|保留|"
        r"(?:加|带|配)(?=(?:上|有)?(?:中文|英文|中英双语|双语|对白|旁白|翻译|白色|底部)*字幕))"
        r"[^。！？；;，,、\n不无未勿禁]{0,12}?(?:字幕|额外叠字|叠字|人名条|姓名条|叠加文字|文字叠加|额外文字)")
    for match in positive.finditer(re.sub(r"[ \t]+", "", text)):
        if not re.search(r"(?:不|无|勿|别|禁止|不要|不得|无需|不能|避免|不再|不应|不允许|取消|未)$",
                         match.string[:match.start()]):
            return False
    # Also catch noun-first switches, without interpreting a negative instruction
    # such as “禁止字幕出现” or a quotation printed on a prop as a request.
    switch = re.compile(r"(?:字幕|人名条|姓名条|额外叠字)[：:]?(?:全程|始终|持续|默认)?(?:开启|启用|显示|出现|打开|保留)")
    for match in switch.finditer(normalized):
        if not re.search(r"(?:无|不允许|不让|禁止|避免|不要|防止)(?:任何)?(?:对白|中文|英文|旁白)?$", normalized[:match.start()]):
            return False
    return bool(no_subtitles and (no_overlays or no_text) and (no_name_straps or no_text))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve(base, value):
    return (base / value).resolve()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def validate_duration(duration, clip):
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("invalid_duration")
    if duration > MAX_CLIP_SECONDS:
        raise ValueError(f"clip_duration_exceeds_{MAX_CLIP_SECONDS}s:{clip}")


def validate_production_inputs(data):
    require_clip_id(data["clip_id"])
    if data.get("subtitle_policy") != "NONE":
        raise ValueError("subtitle_policy_must_be_NONE")
    validate_duration(data.get("duration_s"), data["clip_id"])
    default = "seedance_2_5" if data.get("delivery") == "model_prompt" else "generic"
    minimum = minimum_duration(data.get("duration_profile", default))
    if data["duration_s"] < minimum:
        raise ValueError(f"clip_duration_below_{minimum}s:" + data["clip_id"])


def validate_manifest(data):
    """Reject impossible locked inputs before reserving any model work."""
    for key in ("clip_id", "final", "duration_s", "source_files", "dialogue", "shots", "assets", "continuity", "external_gates"):
        if key not in data:
            raise ValueError("missing_field " + key)
    if data.get("version") not in SUPPORTED_MANIFEST_VERSIONS:
        raise ValueError("version_mismatch")
    for key in ("source_files", "dialogue", "shots", "assets", "external_gates"):
        if not isinstance(data[key], list):
            raise ValueError("invalid_list " + key)
    if not data["source_files"] or not data["shots"]:
        raise ValueError("empty_source_or_shots")

    def number(x):
        return type(x) in (int, float) and math.isfinite(x)
    duration = data["duration_s"]
    validate_production_inputs(data)
    if not any(isinstance(s, dict) and s.get("kind") == "locked_script" for s in data.get("source_files", [])):
        raise ValueError("locked_script_required:" + data["clip_id"])
    for group in ("shots", "dialogue"):
        seen = set()
        previous = 0
        for item in data[group]:
            name = item.get("id")
            key = name
            if group == "shots" and isinstance(name, str):
                digits = shot_number(name)
                key = (digits.lstrip("0") or "0") if digits.isdecimal() else digits
            if not isinstance(name, str) or not name.strip() or key in seen:
                raise ValueError("duplicate_dialogue_id" if group == "dialogue" else "shot_coverage_or_duplicate_id")
            seen.add(key)
            window = item.get("time")
            if (not isinstance(window, list) or len(window) != 2 or not all(map(number, window))
                    or not 0 <= window[0] < window[1] <= duration):
                raise ValueError(f"invalid_{group}_window:{name}")
            if group == "shots":
                if window[0] != previous:
                    raise ValueError("shot_gap_overlap_or_duration")
                previous = window[1]
            elif (not all(item.get(k) for k in ("text", "speaker", "voice_ref", "screen_position"))
                  or item.get("time_mode", "window") not in ("exact", "window")
                  or item.get("kind", "台词") not in ("台词", "旁白", "心声")):
                raise ValueError("invalid_dialogue_contract:" + name)
        if group == "shots" and previous != duration:
            raise ValueError("shot_coverage_or_duplicate_id")
    if not all(data["continuity"].get(side) for side in ("in", "out")):
        raise ValueError("missing_continuity")


def unapproved_angles(text):
    values = []
    for line in text.splitlines():
        speech = NATURAL.search(line)
        for match in ANGLE.finditer(line[:speech.start("text")] if speech else line):
            value = float(match[1] or match[2])
            if value not in APPROVED_FOV:
                values.append(value)
    return values


def action_time_errors(prefix, duration, shot):
    for span in action_windows(prefix):
        start, end = map(float, span.groups())
        if (not 0 <= start < end <= duration
                or re.search(r"[-−－]\s*$", prefix[:span.start()])):
            yield "timeline_time_outside_clip"
        elif shot and not shot[0] <= start < shot[1]:
            yield "timeline_start_outside_shot"


def timeline_errors(timeline, duration):
    """Only explicit timing in action prose and delivery prefixes is metadata."""
    issues = []
    shot = None
    for n, line in enumerate(timeline.splitlines(), 1):
        marker = SHOT.match(line)
        if marker:
            shot = float(marker[2]), float(marker[3])
            line = line[marker.end():]
        speech = NATURAL.search(line)
        if not speech and not CANONICAL.match(line) and unrecognized_speech(mask_visual_quotes(line)):
            issues.append(dict(code="unrecognized_speech", line=n))
        prefix = line[:speech.start()] if speech else line
        issues.extend(dict(code=code, line=n) for code in action_time_errors(prefix, duration, shot))
    return issues


def check(manifest, *, frozen_review=False):
    """Return deterministic findings separately from source/semantic review."""
    errors, review, bindings = [], [], {}
    result = {"version": VERSION, "entrypoint": "DIRECT", "errors": errors, "review_required": review,
              "bindings": bindings, "deterministic_pass": False, "production_release": False}
    try:
        data = load(manifest)
        base = manifest.parent
        validate_manifest(data)
        if not frozen_review or "series_plan" in data:
            if gap := series_plan.planning_gap(data):
                result["preflight"] = gap
                errors.append({"code": gap["reason"]})
        from direct_runtime import read_bound, rule_plan, rule_bindings, ruleset_digest
        rules = rule_plan(data)
        result["ruleset_sha256"] = ruleset_digest(rule_bindings(rules))
        _, preview = select_rules(data, rules, result["ruleset_sha256"])
        result["creation_rule_preview"] = {k: v for k, v in preview.items() if k != "excerpts"}
        final = resolve(base, data["final"])
        text = final.read_text(encoding="utf-8")
        bindings.update({"manifest": digest(manifest), "final": digest(final)})
        result["clip_id"] = data["clip_id"]
        result["revision"] = data.get("revision", "legacy")
        for item in data["source_files"] + data.get("protected_files", []):
            path = resolve(base, item["path"])
            actual = digest(path)
            bindings[str(path)] = actual
            if actual != item["sha256"]:
                errors.append({"code": "source_or_protection_hash_changed", "path": str(path)})
            elif "line_range" in item:
                read_bound(base, item)
        plan = read_plan(manifest, data)
        if conflict := conflicting_plan(plan, data["clip_id"]):
            errors.append({"code": "same_planned_shot_size", "detail": conflict})
        if plan:
            result["episode_beats"] = {"sha256": plan["sha256"], "scope": plan["scope"],
                                       "position": plan["order"].index(data["clip_id"]) + 1}
        for lock in data.get("text_locks", []):
            if text.count(lock["text"]) != lock.get("count", 1):
                errors.append({"code": "locked_fact_text_changed", "id": lock["id"]})

        parts = sections_of(text)
        headings = [title for title, body in parts]
        if headings != HEADINGS:
            errors.append({"code": "required_sections_changed", "actual": headings})
        if any(not body.strip() for title, body in parts):
            errors.append({"code": "empty_section"})
        sections = dict(parts)
        if plan and plan["edit"] == "whole_clips":
            result["framing"] = edge_sizes(data, text)

        voice_sources = []
        if (any(item.get("kind") == "voice_profiles" for item in data["source_files"])
                or any("voice_bindings" in item for item in data["assets"])):
            voice_sources = [read_bound(base, item) for item in data["source_files"]]
        from scene_plan import verify_projection
        if verify_projection(manifest, data, plan):
            errors.extend(size_errors(plan, data, result["framing"]))
        elif "framing" in result:
            review.extend(framing_review(plan, data["clip_id"], result["framing"]))
        if {"states", "cues", "anchors"} & data["continuity"].keys():
            sources = voice_sources or [read_bound(base, item) for item in data["source_files"]]
            clip_continuity.validate(data, sources)
            for issue in clip_continuity.inspect_cues(data, text) + clip_continuity.inspect_anchors(data, text):
                errors.append({"code": issue.split(":")[0], "detail": issue})
        sound = sections.get("声音", "")
        # Old inline-only ledgers have no separate profile lines. Preserve their existing checks.
        separate = (data["version"] == VERSION or any(s.get("kind") == "voice_profiles" for s in voice_sources)
                    or voice_lines(sound))
        locks = {}
        errors.extend(voice_contract(data["dialogue"], voice_sources, sound if separate else None,
                                     manifest=data, locks=locks))
        mixed = mixed_voice_maps(data, voice_sources, locks, errors)
        if labels := voice_metadata_fields(sound):
            review.append({"code": "voice_metadata_in_prompt", "fields": labels})
        if any(voice_lines(body) for title, body in parts if title != "声音"):
            errors.append({"code": "fixed_voice_outside_sound"})
        actual_dialogue = align_split_dialogue(data["dialogue"], dialogue_records(text))
        if any(re.search(r"(?:台词|心声|旁白)[（(][^）)]*[）)]\s*[：:]|^对白 \S+ 发声人", body, re.M)
               for title, body in parts if title != "动作与对白时间轴"):
            errors.append({"code": "dialogue_outside_timeline"})
        # Catch verbatim quoted repeats without matching a word inside ordinary prose.
        locked_texts = {line["text"] for line in data["dialogue"]}
        if any((match[1] or match[2]) in locked_texts for title, body in parts
               if title != "动作与对白时间轴" for match in QUOTE.finditer(body)):
            review.append({"code": "quoted_dialogue_outside_timeline_requires_review"})
        review.extend(dialogue_diagnostics(text))
        review.extend(performance_diagnostics(text))
        review.extend(delivery_review(data["dialogue"], actual_dialogue))
        for warning in trigger_review(data, text):
            code, _, detail = warning.partition(":")
            review.append({"code": code, "detail": detail})
        if notice := design_notice(data):
            review.append(notice)
        if len(actual_dialogue) != len(data["dialogue"]):
            errors.append({"code": "dialogue_count_changed"})
        else:
            for index in reversed_onsets(row.get("time") for row in actual_dialogue):
                errors.append({"code": "dialogue_onset_order_changed", "id": data["dialogue"][index]["id"],
                               "actual": actual_dialogue[index]["time"]})
        for expected, actual in zip(data["dialogue"], actual_dialogue):
            for key in ("speaker", "text", "voice_ref", "screen_position"):
                if key not in actual:
                    target = errors if expected.get("kind") and key in ("voice_ref", "screen_position") else review
                    target.append({"code": "dialogue_format_unresolved", "id": expected["id"], "field": key})
                elif actual[key] != expected[key]:
                    errors.append({"code": "dialogue_contract_changed", "id": expected["id"], "field": key})
            # Legacy manifests may describe a voice-over without locking its kind.
            kind = expected.get("kind")
            if kind and actual.get("kind") != kind:
                errors.append({"code": "dialogue_contract_changed", "id": expected["id"], "field": "kind"})
            elif not actual.get("kind") or (not kind and actual["kind"] != "台词"):
                review.append({"code": "dialogue_kind_unresolved", "id": expected["id"]})
            mode = expected.get("time_mode", "window")
            if actual.get("time") is None:
                errors.append({"code": "dialogue_time_format_unresolved", "id": expected["id"]})
            elif not dialogue_time_is_inside_window(actual["time"], expected["time"]):
                errors.append({"code": "dialogue_time_outside_locked_window", "id": expected["id"],
                               "actual": actual["time"], "allowed": expected["time"]})
            elif mode == "exact" and actual["time"] != expected["time"]:
                errors.append({"code": "locked_dialogue_endpoints_changed", "id": expected["id"],
                               "actual": actual["time"], "expected": expected["time"]})
            elif not 0 <= actual["time"][0] < actual["time"][1] <= data["duration_s"]:
                errors.append({"code": "dialogue_time_outside_clip", "id": expected["id"]})
            # Count parsed speech events in order. Identical lines at different times,
            # and words that also occur in action prose, are legitimate.
            if "count" in actual and actual["count"] != "1":
                errors.append({"code": "dialogue_not_once", "id": expected["id"]})
            if (actual.get("time") is not None
                    and crosses_shot_cut(actual["time"], data["shots"])
                    and not declares_crosscut_voice_bridge(text, expected, actual,
                        sum(e["speaker"] == expected["speaker"] for e in data["dialogue"]) > 1)):
                review.append({"code": "dialogue_cross_cut_bridge_unverified", "id": expected["id"]})

        timeline = sections.get("动作与对白时间轴", "")
        errors.extend(timeline_errors(timeline, data["duration_s"]))
        actual_shots = shots_of(timeline)
        expected_shots = [{"id": shot_number(shot["id"]),
                           "time": shot["time"]} for shot in data["shots"]]
        if actual_shots != expected_shots:
            errors.append({"code": "shot_identity_order_or_time_changed"})
        for title, body in parts:
            for value in unapproved_angles(body):
                errors.append({"code": "unapproved_numeric_fov", "section": title, "value": value})
        comparison = data.get("fov_comparison")
        if comparison is not None:
            def bound(name):
                return resolve(base, comparison[name]) if comparison.get(name) else None
            if not comparison.get("shot_ir") or not comparison.get("compiler_packet"):
                raise ValueError("fov_comparison requires shot_ir and compiler_packet")
            for path in [bound("shot_ir"), bound("compiler_packet"), bound("design"),
                         *[resolve(base, p) for k in ("continuity", "versions") for p in comparison.get(k, [])]]:
                if path and path.is_file():
                    bindings[str(path)] = digest(path)
            outcome = compare_fov_files(bound("shot_ir"), bound("compiler_packet"), bound("design"), final,
                        [resolve(base, p) for p in comparison.get("continuity", [])],
                        [resolve(base, p) for p in comparison.get("versions", [])],
                        expected_clip_id=data["clip_id"], expected_shot_numbers=[s["id"] for s in expected_shots])
            result["fov_comparison"] = outcome
            if outcome["status"] != "PASS":
                (errors if outcome["status"] == "FAIL" else review).append({"code": "fov_cross_file_" + outcome["status"].lower()})
        else:
            result["fov_comparison"] = {"status": "NOT_RUN"}
        for tag in unbound_tags(data["assets"], text):
            errors.append({"code": "asset_not_bound", "reference": tag})
        check_assets(data, base, sections.get("参考素材", ""), errors, review, bindings, mixed)
        from asset_delivery import prompt_leak, verify, verify_roles, voice_review
        if leak := prompt_leak(text, data["dialogue"]):
            errors.append({"code": leak})
        try:
            if notice := verify(data, base, frozen=frozen_review, preview=True):
                review.append({"code": notice})
            verify_roles(data["assets"], sections.get("参考素材", ""))
            if any("entity_id" in item for item in data["assets"]):
                review.extend(voice_review(data, voice_sources))
            if frozen_review and data["assets"]:
                review.append({"code": "frozen_asset_media_recheck_open"})
        except (OSError, ValueError) as issue:
            errors.append({"code": str(issue).split(":")[0], "detail": str(issue)})
        for seam in data["continuity"].get("seams", []):
            if seam["status"] != "CONFIRMED":
                review.append({"code": "direct_seam_open", "seam": seam["id"]})
        from g7_validation import EXTERNAL_GATE_IDS, STATUSES
        reported, failed_gates = set(), []
        for gate in data["external_gates"]:
            if gate["id"] in reported or gate["status"] not in STATUSES:
                errors.append({"code": "external_gate_duplicate_or_invalid", "gate": gate["id"]})
            reported.add(gate["id"])
            if gate["status"] == "FAIL":
                failed_gates.append(gate["id"])
                code = "external_gate_failed"
            else:
                code = "external_gate_pass_requires_evidence_review" if gate["status"] == "PASS" else "external_gate_open"
            review.append({"code": code, "gate": gate["id"], "status": gate["status"]})
        for missing in EXTERNAL_GATE_IDS:
            if missing not in reported:
                review.append({"code": "external_gate_not_reported", "gate": missing, "status": "OPEN"})
        if data.get("subtitle_policy") == "NONE":
            prose = "\n".join(line for line in text.splitlines() if not NATURAL.search(line))
            if not subtitle_policy_is_explicit(sections.get("输出设置", "")) or not subtitle_policy_is_explicit(prose):
                errors.append({"code": "subtitle_policy_missing"})
            videos = data.get("reference_videos", [])
            for asset in data["assets"]:
                if asset.get("kind") != "video":
                    continue
                rows = [v for v in videos if v.get("id") == asset["id"]]
                if (len(rows) != 1 or rows[0].get("burned_subtitles") != "ABSENT_VERIFIED"
                        or (asset.get("sha256") and rows[0].get("sha256") != asset["sha256"])):
                    review.append({"code": "reference_video_subtitle_precheck_open", "id": asset["id"]})
            if any(v.get("burned_subtitles") != "ABSENT_VERIFIED" for v in videos) and not any(
                    r["code"] == "reference_video_subtitle_precheck_open" for r in review):
                review.append({"code": "reference_video_subtitle_precheck_open"})
        review.append({"code": "independent_g7_required", "scope": "剧情、导演/摄影、人物行动与对手反馈、空间、首末态、直接接缝、素材语义、语气及声音"})
        result["deterministic_pass"] = not errors
        # A valid manuscript can still require independent review of a failed take.
        result["failed_external_gates"] = failed_gates
        result["decision"] = "FAIL" if errors or failed_gates else "REVIEW_REQUIRED"
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        errors.append({"code": "input_or_format_error", "detail": str(error)})
        result["decision"] = "FAIL"
    return result


def check_assets(data, base, text, errors, review, bindings, mixed=None):
    """Check owner/reference pairs, never independent substring presence."""
    assets = data["assets"]
    for field, code in (("id", "duplicate_asset_id"), ("reference", "duplicate_asset_reference")):
        values = [item[field] for item in assets]
        if len(values) != len(set(values)):
            errors.append({"code": code})
    slots = [item["upload_slot"] for item in assets if "upload_slot" in item]
    if any(type(slot) is not int or slot < 1 for slot in slots) or len(slots) != len(set(slots)):
        errors.append({"code": "duplicate_or_invalid_upload_slot"})
    characters = [item for item in assets if item.get("kind", "character") == "character"]
    pairs = []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(.+?)人物参考[：:]\s*(.+?)\s*(?:[；;].*)?", line)
        if match:
            reference = re.search(r"@[^\s；;]+(?:\s*｜[^；;]+)?", match[2])
            pairs.append((match[1].strip(), reference[0].strip() if reference else match[2].strip()))
        else:
            legacy = re.fullmatch(r"\s*(@.+?)\s+对应(.+?)当场造型\s+.+", line)
            if legacy:
                pairs.append((legacy[2], legacy[1]))
    expected_pairs = {(item["owner"], item["reference"]) for item in characters}
    for pair in pairs:
        if pair not in expected_pairs:
            errors.append({"code": "asset_wrong_binding", "owner": pair[0], "reference": pair[1]})
    for item in characters:
        pair = (item["owner"], item["reference"])
        count = pairs.count(pair)
        if count > 1:
            errors.append({"code": "duplicate_output_asset_binding", "id": item["id"]})
        elif count == 0:
            review.append({"code": "asset_pair_format_unresolved", "id": item["id"]})
    if len({ref for _, ref in pairs}) != len(pairs):
        errors.append({"code": "asset_output_slot_reused"})
    if (len(pairs) == len(characters) and set(pairs) == expected_pairs
            and all("upload_slot" in item for item in characters)
            and all(type(slot) is int for slot in slots)):
        ordered = sorted(characters, key=lambda item: item["upload_slot"])
        if pairs != [(item["owner"], item["reference"]) for item in ordered]:
            errors.append({"code": "character_upload_order_changed"})
    positions = []
    for item in assets:
        ref = item["reference"]
        hits = list(re.finditer(re.escape(ref) + r"(?![A-Za-z0-9_.-])", text))
        if not hits:
            errors.append({"code": "asset_identity_missing", "id": item["id"]})
        else:
            positions.append((hits[0].start(), item.get("upload_slot")))
        if mixed and item["id"] in mixed:
            check_mixed_lines(item, mixed[item["id"]], text, hits, errors)
        elif item.get("kind", "character") != "character":
            for hit in hits:
                prefix = text[text.rfind("\n", 0, hit.start()) + 1:hit.start()].strip()
                owner = re.fullmatch(r"(.+?)(音色|声音|音频|视频|场景|道具)(?:参考)?[：:]", prefix)
                kinds = {"音色": "audio", "声音": "audio", "音频": "audio",
                         "视频": "video", "场景": "scene", "道具": "prop"}
                if owner and item.get("kind") in kinds.values() and kinds[owner[2]] != item["kind"]:
                    errors.append({"code": "asset_kind_changed", "id": item["id"]})
                if owner and item.get("owner") and owner[1] != item["owner"]:
                    errors.append({"code": "asset_wrong_binding", "id": item["id"]})
                elif not owner and item.get("owner"):
                    review.append({"code": "asset_pair_format_unresolved", "id": item["id"]})
        if item.get("mapping_status") != "CONFIRMED" or "upload_slot" not in item:
            review.append({"code": "asset_upload_mapping_open", "id": item["id"]})
    if len(positions) == len(slots) == len(assets) and all(type(s) is int for s in slots):
        if [s for _, s in sorted(positions)] != sorted(slots):
            errors.append({"code": "asset_upload_order_changed"})
    if assets and not data.get("asset_index"):
        review.append({"code": "asset_authoritative_index_open"})
    if data.get("asset_index"):
        source = data["asset_index"]
        path = resolve(base, source["path"])
        bindings[str(path)] = digest(path)
        if bindings[str(path)] != source["sha256"]:
            errors.append({"code": "asset_index_hash_changed"})
        errors.extend(asset_index_errors(assets, load(path)))


def asset_index_errors(assets, index):
    rows = index["assets"] if isinstance(index, dict) else index
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(rows):
        yield {"code": "asset_index_duplicate_id"}
    for item in assets:
        approved = by_id.get(item["id"])
        fields = ("owner", "reference", "upload_slot", "mapping_status", "voice_bindings")
        if (approved is None or any(approved.get(key) != item.get(key) for key in fields)
                or approved.get("kind", "character") != item.get("kind", "character")):
            yield {"code": "asset_index_binding_mismatch", "id": item["id"]}
        elif ("sha256" in approved or "sha256" in item) and (
                approved.get("sha256") != item.get("sha256")
                or not isinstance(item.get("sha256"), str)
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
            yield {"code": "asset_index_hash_mismatch", "id": item["id"]}


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS direct_tasks (
            clip TEXT, revision TEXT, manifest TEXT UNIQUE, source_hash TEXT, group_id TEXT,
            context TEXT UNIQUE, state TEXT, result TEXT, g7 TEXT,
            creation_receipt TEXT, g7_receipt TEXT, PRIMARY KEY(clip, revision));
        CREATE TABLE IF NOT EXISTS direct_active_revisions (
            clip TEXT PRIMARY KEY, revision TEXT NOT NULL);
        CREATE VIEW IF NOT EXISTS direct_current_tasks AS
            SELECT t.rowid AS registration_order, t.* FROM direct_tasks t
            LEFT JOIN direct_active_revisions a ON a.clip=t.clip
            WHERE a.clip IS NULL OR a.revision=t.revision;
        CREATE TABLE IF NOT EXISTS direct_systemic (
            group_id TEXT, code TEXT, clip TEXT, revision TEXT, evidence TEXT, evidence_hash TEXT,
            PRIMARY KEY(group_id, code, clip, revision));
        CREATE TABLE IF NOT EXISTS direct_voice_locks (
            clip TEXT, revision TEXT, source_hash TEXT, locks TEXT NOT NULL,
            PRIMARY KEY(clip, revision, source_hash));
        CREATE TABLE IF NOT EXISTS direct_episode_links (
            episode TEXT PRIMARY KEY, clip TEXT, revision TEXT, predecessor TEXT);
        CREATE TABLE IF NOT EXISTS direct_episode_scopes (
            episode_id TEXT PRIMARY KEY, tasks_json TEXT NOT NULL);
    """)
    # Read-only migration of the historical tables. Their failure records stay intact.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone():
        db.execute("""INSERT OR IGNORE INTO direct_tasks
            (clip,revision,manifest,source_hash,group_id,context,state,result,g7)
            SELECT clip,'legacy',manifest,source_hash,group_id,context,state,result,g7 FROM tasks""")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='systemic'").fetchone():
        db.execute("""INSERT OR IGNORE INTO direct_systemic
            SELECT group_id,code,clip,'legacy',evidence,NULL FROM systemic""")
    return db


def get_task(db, clip, revision):
    task = db.execute("SELECT * FROM direct_tasks WHERE clip=? AND revision=?", (clip, revision)).fetchone()
    if not task:
        raise ValueError("task_not_found")
    return task


def receipt_context(path, expected_role):
    """Validate the archived fresh-process invocation and observed CLI thread event."""
    receipt = load(Path(path))
    argv = receipt["argv"]
    if receipt["role"] != expected_role or argv[1] != "exec" or "--ephemeral" not in argv or "resume" in argv:
        raise ValueError("fresh_context_invocation_required")
    events = Path(receipt["events_path"])
    if digest(events) != receipt["events_sha256"] or receipt["returncode"] != 0:
        raise ValueError("context_evidence_invalid")
    for field in ("input", "output"):
        if digest(Path(receipt[field + "_path"])) != receipt[field + "_sha256"]:
            raise ValueError("context_input_output_changed")
    started = [json.loads(line)["thread_id"] for line in events.read_text(encoding="utf-8").splitlines()
               if line.strip() and json.loads(line).get("type") == "thread.started"]
    if started != [receipt["context_id"]]:
        raise ValueError("observed_unique_thread_required")
    return receipt["context_id"]


def dispatch(args):
    """Reserve work atomically. Only run launches and observes actual fresh contexts."""
    if args.action == "g7":
        raise ValueError("g7_is_external_only_export_review_package_and_wait_for_chatgpt")
    revision = getattr(args, "revision", "legacy")
    with closing(connect(args.registry)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if args.action == "register":
            from series_continuity import check_series_voices, register_handoff
            notices, episodes, selected, deferred = [], set(), {}, []
            for path in args.manifests:
                data = load(path)
                rev = data.get("revision", "legacy")
                if data.get("version") not in SUPPORTED_MANIFEST_VERSIONS or not isinstance(rev, str) or not rev.strip():
                    raise ValueError("version_or_revision_invalid")
                clip = data["clip_id"]
                validate_production_inputs(data)
                if selected.setdefault(clip, rev) != rev:
                    raise ValueError("multiple_selected_revisions:" + clip)
                if db.execute("SELECT 1 FROM direct_tasks WHERE clip=? AND revision<>? AND state='RUNNING'",
                              (clip, rev)).fetchone():
                    raise ValueError("revision_in_progress:" + clip)
                rule_mode(data)
                if gap := series_plan.preflight(data, path.parent):
                    deferred.append(gap)
                plan = read_plan(path, data)
                if conflict := conflicting_plan(plan, data["clip_id"]):
                    notices.append({"code": "same_planned_shot_size", "clip_id": data["clip_id"], "detail": conflict})
                if notice := design_notice(data):
                    notices.append(notice)
                existing = db.execute("SELECT * FROM direct_tasks WHERE clip=? AND revision=?", (data["clip_id"], rev)).fetchone()
                if existing and (existing["source_hash"] != digest(path) or existing["manifest"] != str(path.resolve())):
                    raise ValueError("registered_input_changed")
                alias = db.execute("SELECT clip,revision FROM direct_tasks WHERE manifest=?", (str(path.resolve()),)).fetchone()
                if alias and (alias["clip"], alias["revision"]) != (data["clip_id"], rev):
                    raise ValueError("manifest_already_registered")
                for previous in db.execute("SELECT * FROM direct_tasks WHERE manifest<>?", (str(path.resolve()),)):
                    old_manifest = Path(previous["manifest"])
                    if not old_manifest.exists():
                        continue
                    old_data = load(old_manifest)
                    if resolve(old_manifest.parent, old_data["final"]) == resolve(path.parent, data["final"]):
                        raise ValueError("revision_output_path_reused")
                group_id = getattr(args, "batch_groups", {}).get(data["clip_id"], args.group)
                db.execute("""INSERT OR IGNORE INTO direct_tasks
                    (clip,revision,manifest,source_hash,group_id,state) VALUES (?,?,?,?,?,'QUEUED')""",
                    (data["clip_id"], rev, str(path.resolve()), digest(path), group_id))
                # Registration explicitly selects one baseline. Never choose by sorting version strings.
                db.execute("INSERT OR REPLACE INTO direct_active_revisions VALUES (?,?)", (clip, rev))
                episodes.add(episode_id_for_clip(clip))
                register_handoff(db, data, rev, plan)
            conflicts = check_series_voices(db, episodes)
            completed_episodes = []
            if getattr(args, "episode_complete", False):
                completed_episodes = sorted(episodes)
                rows = db.execute("SELECT clip,revision FROM direct_current_tasks ORDER BY clip,revision").fetchall()
                for episode_id in completed_episodes:
                    tasks = [[row["clip"], row["revision"]] for row in rows
                             if episode_id_for_clip(row["clip"]) == episode_id]
                    db.execute("INSERT OR REPLACE INTO direct_episode_scopes VALUES (?,?)",
                               (episode_id, json.dumps(tasks)))
            result = {"registered": len(args.manifests),
                      "episode_registration_complete": completed_episodes}
            if deferred:
                result["deferred"] = deferred
            if conflicts:
                result["voice_conflicts"] = conflicts
            if notices:
                result["review_required"] = notices
        elif args.action == "claim":
            if not args.context.strip() or args.parallel < 1:
                raise ValueError("invalid_context_or_parallel_limit")
            running = db.execute("SELECT COUNT(*) FROM direct_tasks WHERE state='RUNNING'").fetchone()[0]
            task = deferred = None
            if running < args.parallel:
                candidates = db.execute("""SELECT * FROM direct_current_tasks AS q WHERE state='QUEUED'
                    AND (q.group_id NOT LIKE 'scene:%' OR NOT EXISTS (
                        SELECT 1 FROM direct_tasks t WHERE t.group_id LIKE 'scene:%' AND t.state='RUNNING'))
                    AND group_id NOT IN
                    (SELECT group_id FROM direct_systemic GROUP BY group_id,code HAVING COUNT(DISTINCT clip)>=2)
                    ORDER BY registration_order""").fetchall()
                for row in candidates:
                    if getattr(args, "clip", None) and (row["clip"], row["revision"]) != (args.clip, revision):
                        continue
                    path = Path(row["manifest"])
                    if digest(path) != row["source_hash"]:
                        raise ValueError("registered_input_changed")
                    if gap := series_plan.preflight(load(path), path.parent):
                        deferred = deferred or gap
                        continue
                    task = row
                    break
            if task:
                db.execute("UPDATE direct_tasks SET state='RUNNING',context=? WHERE clip=? AND revision=?",
                           (args.context, task["clip"], task["revision"]))
                result = {"clip_id": task["clip"], "revision": task["revision"], "manifest": task["manifest"],
                          "reservation": args.context, "context_isolation": "UNVERIFIED_UNTIL_FRESH_PROCESS_RECEIPT"}
            elif deferred:
                result = dict(deferred, dispatched=False)
            else:
                result = {"dispatched": False, "reason": "capacity, queue or affected-group pause"}
        elif args.action == "record":
            task = get_task(db, args.clip, revision)
            if task["state"] != "RUNNING":
                raise ValueError("task_not_running")
            value = load(args.result)
            if digest(Path(task["manifest"])) != task["source_hash"] or value.get("bindings", {}).get("manifest") != task["source_hash"]:
                raise ValueError("result_input_binding_mismatch")
            current = check(Path(task["manifest"]))
            if current != value or current["clip_id"] != args.clip or current["revision"] != revision:
                raise ValueError("result_stale_or_changed")
            state = "FAILED" if value["errors"] else "G7_PENDING"
            db.execute("UPDATE direct_tasks SET state=?,result=? WHERE clip=? AND revision=?",
                       (state, str(args.result.resolve()), args.clip, revision))
            result = {"clip_id": args.clip, "revision": revision, "state": state}
        elif args.action == "systemic":
            task = get_task(db, args.clip, revision)
            if task["state"] != "FAILED":
                raise ValueError("systemic_evidence_requires_actual_failed_task")
            db.execute("INSERT OR IGNORE INTO direct_systemic VALUES (?,?,?,?,?,?)",
                       (task["group_id"], args.code, args.clip, revision, str(args.evidence.resolve()), digest(args.evidence)))
            result = {"recorded": True, "pause_threshold_distinct_clips": 2}
        else:
            result = {"tasks": [dict(row) for row in db.execute("SELECT * FROM direct_tasks ORDER BY rowid")],
                      "active_revisions": dict(db.execute("SELECT clip,revision FROM direct_active_revisions")),
                      "paused_groups": [dict(row) for row in db.execute("""SELECT group_id,code,COUNT(DISTINCT clip) AS count
                          FROM direct_systemic GROUP BY group_id,code HAVING COUNT(DISTINCT clip)>=2""")]}
        db.commit()
        result["production_release"] = False
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    preflight = actions.add_parser("preflight", help="check series planning and visual references before writing")
    preflight.add_argument("manifest", type=Path)
    validate = actions.add_parser("check")
    validate.add_argument("manifest", type=Path)
    validate.add_argument("output", type=Path)
    frozen = actions.add_parser("export-episode", help="export a registered episode from frozen DIRECT runs")
    frozen.add_argument("registry", type=Path)
    frozen.add_argument("--episode", required=True)
    frozen.set_defaults(clip=None)
    run = actions.add_parser("run", help="DIRECT creation with episode-level ChatGPT G7 export")
    run.add_argument("registry", type=Path)
    run.add_argument("--clip", required=True)
    run.add_argument("--revision", required=True)
    run.add_argument("--codex", default="codex")
    run.add_argument("--parallel", type=int, default=1)
    run.add_argument("--timeout", type=int, default=900)
    for name in ("register", "claim", "record", "systemic", "summary"):
        action = actions.add_parser(name)
        action.add_argument("registry", type=Path)
        if name == "register":
            action.add_argument("manifests", type=Path, nargs="+")
            action.add_argument("--group", required=True)
            action.add_argument("--episode-complete", action="store_true",
                                help="all available Clip manifests for these episodes are registered")
        if name == "claim":
            action.add_argument("--context", required=True, help="reservation only, isolation evidence comes from run")
            action.add_argument("--parallel", type=int, default=1)
            action.add_argument("--clip")
            action.add_argument("--revision", default="legacy")
        if name in ("record", "systemic"):
            action.add_argument("--clip", required=True)
            action.add_argument("--revision", default="legacy")
        if name == "record":
            action.add_argument("--result", type=Path, required=True)
        if name == "systemic":
            action.add_argument("--code", required=True)
            action.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "run":
            from direct_runtime import run_direct
            value = run_direct(args)
        elif args.action == "export-episode":
            from direct_runtime import export_episode_review_package
            args.registry = args.registry.resolve(strict=True)
            value = export_episode_review_package(args, None, None, None, None)
            if value is None:
                raise ValueError("episode_not_ready: " + args.episode)
        elif args.action == "preflight":
            data = load(args.manifest)
            validate_manifest(data)
            value = series_plan.preflight(data, args.manifest.parent)
            if not value:
                from direct_runtime import read_bound
                for source in data["source_files"]:
                    read_bound(args.manifest.parent, source)
                value = dict(state="PLAN_AND_REFERENCES_READY", clip_id=data["clip_id"], production_release=False)
        elif args.action == "check":
            value = check(args.manifest)
            write(args.output, value)
            print(json.dumps({"clip_id": value.get("clip_id"), "decision": value["decision"],
                              "errors": value["errors"], "failed_external_gates": value.get("failed_external_gates", []),
                              "review_count": len(value["review_required"]),
                              "production_release": False}, ensure_ascii=False))
            return int(value["decision"] == "FAIL")
        else:
            value = dispatch(args)
        print(json.dumps(value, ensure_ascii=False))
        return int(value.get("state") in {"FAILED", "BLOCKED", "EPISODE_EXPORT_FAILED", *series_plan.WAITING})
    except (OSError, ValueError, KeyError, TypeError, IndexError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error), "production_release": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
