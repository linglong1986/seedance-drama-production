"""Check copy-ready text against DIRECT. Series delivery lays out an unchanged manuscript."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from direct_dialogue import (HEADINGS, NATURAL, QUOTE, SHOT, TIME_WINDOW, VOICE_LINE, action_windows,
                             mask_visual_quotes, reversed_onsets, sections_of, unrecognized_speech,
                             voice_contract, voice_lines, voice_metadata_fields)
from clip_framing import SHOT_ROW, edge_sizes
from take_binding import CANVAS_STATES
from direct_performance import trigger_review
from direct_pipeline import action_time_errors, unapproved_angles, unbound_tags, check, digest, load, resolve, subtitle_policy_is_explicit, write

GUIDE = Path(__file__).resolve().parents[1] / "seedance-prompt-compiler/references/model-prompt.md"
# Output settings, not narrative cues like “画右”, “脚步声” or “过两秒”.
PARAM = re.compile(
    r"(?<!\d)(?:9:16|16:9|4:3|3:4|1:1|21:9)(?!\d)|\b\d{3,4}\s*[x×]\s*\d{3,4}"
    r"|\d+\s*(?:fps|帧/秒|帧每秒)|(?:480|720|1080|2160)p\b|\b4k\b"
    r"|(?:画幅|分辨率|帧率|总时长|生成时长|声音开关|generate_audio)\s*[:：=]?", re.I)
FILES = (("MODEL-GUIDE", "model_guide", "model-prompt.md"),
         ("MODEL-CHECK", "model_check", "model_check.json"),
         ("MODEL-PROMPT", "model_prompt", "model_prompt.txt"))

SERIES_GUIDE = (
    "只写十五栏和稿外备注。程序从十五栏排出送模稿，各栏直接写可拍内容，勿写分析过程。"
    "光学与景别每镜一行，以镜号开头。摄影机写共用机位或按同样镜号分行。时间轴镜号与时段独占一行。"
    "素材引用、原话、固定音色和接戏短语须可直接照用。输出设置把参数和画面限制分开写。\n"
)


def delivery_sections(guide):
    """Only use complete sections. A changed outline keeps the whole guide available."""
    lines = guide.splitlines(keepends=True)
    sections = ("## 只整理最终措辞", "## 保留切点和表演", "## 对照交付", "## 表演核对示例")
    positions = [n for n, line in enumerate(lines) if line.strip() in sections]
    if tuple(lines[n].strip() for n in positions) == sections:
        return "".join(lines[positions[0]:positions[-1]]).rstrip()
    return guide


def guide_text(*, omitted_groups=()):
    """Use the shorter method excerpts only alongside the reviewed Clip rules."""
    guide = GUIDE.read_text(encoding="utf-8")
    writer = [34, 35, 36, 60, 108, 114, 117, 135, 150, 159, 196, 202, 206, 208, 226]
    if "other_stages" in omitted_groups:
        excerpt = delivery_sections(guide)
        if excerpt != guide:
            guide = excerpt
            writer = [35, 36, 60, 114, 117, 196, 206, 208, 226]
    writer = sorted(set(writer + [52, 62, 114, 117, 159, 164, 179, 196, 202, 226, 342]))
    if "speech" in omitted_groups:
        writer = [n for n in writer if n not in (60, 150)]  # Voice continuity and voice profile.
    if "media" in omitted_groups:
        writer = [n for n in writer if n not in (36, 52, 62)]  # No upload in this clip.
    sources = (
        (GUIDE.parents[2] / "seedance-acting/references/acting-skill.source.md", (16, 73, 74, 75, 76, 77)),
        (GUIDE.with_name("seedance-prompt-writer.source.md"), writer),
        (GUIDE.parents[2] / "seedance-location-designer/references/higgsfield-locations.source.md",
         (31, 32, 33, 64) if "media" in omitted_groups else (31, 32, 33, 34, 61, 64, 70, 71, 72)),
        (GUIDE.with_name("template-v1.2.txt"), (5,)),
        (GUIDE.with_name("template-v1.2-en-notes.md"), (7, 8, 9)),
    )
    parts = [guide, "每个 Clip 独立编译，一段可含多个镜头，按批准的切点组织。\n\n## 方法摘录，仅供对照。原稿栏序与授权范围不变，摘录本身不进送模正文。"]
    for path, numbers in sources:
        lines = path.read_text(encoding="utf-8").splitlines()
        parts.append("### " + path.name + "\n\n" + "\n".join(lines[n - 1] for n in numbers))
    return "\n\n".join(parts) + "\n"


def bound_files(directory, files):
    actual = tuple((row["id"], row["kind"], row["path"]) for row in files)
    if actual not in (FILES[:2], FILES):
        raise ValueError("invalid_delivery_files")
    for row in files:
        path = directory / row["path"]
        if path.is_symlink() or not path.is_file() or digest(path) != row["sha256"]:
            raise ValueError("frozen_delivery_changed:" + row["id"])
    return files


def creation_options(schema, guide):
    return {**schema, "properties": {**schema["properties"], "model_prompt": {"type": "string"}},
            "required": [*schema["required"], "model_prompt"]}, (
        "\n\n附加交付，仅适用于 model_prompt。execution_prompt 沿用原十五栏，"
        "保持所有上游设计。勿将两份稿件连接送模。\n" + guide)


def rows(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def assemble_series(original):
    """Reorder one checked manuscript without generating or paraphrasing dialogue."""
    parts = dict(sections_of(original))
    timeline = rows(parts["动作与对白时间轴"])
    shots = {m[1]: [] for line in timeline if (m := SHOT.match(line))}
    assets = rows(parts["参考素材"])
    if assets in (["纯文字生成。"], ["本段纯文字生成。"]):
        assets = []
    output = assets + rows(parts["场景内容"])
    for key in ("空间布局", "光线", "成像基调", "镜头组织", "角色表演任务", "物理"):
        output.extend(rows(parts[key]))
    for key in ("光学与景别", "摄影机"):
        # Earlier multi-shot plans sometimes put two numbered rows on one line.
        body = re.sub(r"(?<=[。；;])\s*(?=(?:镜头?\s*|S)\d+[，,、：:\s])", "\n", parts[key], flags=re.I)
        for row in rows(body):
            marker = SHOT_ROW.match(row)
            if not marker:
                output.append(row)
            elif marker[1] in shots:
                shots[marker[1]].append(row[marker.end():].lstrip("，,、：: "))
            else:
                raise ValueError("unknown_camera_shot:" + marker[1])
    first = True
    for line in timeline:
        marker = SHOT.match(line)
        if not marker:
            output.append(line)
            continue
        if NATURAL.search(line):
            raise ValueError("separate_voice_row_required")
        details = [s for s in shots[marker[1]] if s]
        framing = "".join(s if s[-1] in "，。！？；,.!?;" else s + "。" for s in details)
        output.append(marker[0] + ("，" + framing if framing else ""))
        if first:
            output.extend(rows(parts["首帧与站位"]))
            first = False
        if suffix := line[marker.end():].lstrip("，,、：: "):
            output.append(suffix)
    output.extend(rows(parts["正向锁定"]))
    output.extend(rows(parts["声音"]))
    # Only strip standalone technical settings, never truncate a mixed instruction.
    for line in rows(parts["输出设置"]):
        fields = re.split(r"[，,；;。]", line)
        kept = [s.strip() for s in fields if s.strip() and not re.fullmatch(
            r"(?:(?:画幅|分辨率|帧率|总时长|生成时长|声音开关|generate_audio)\s*[:：=]?\s*)?"
            r"(?:9:16|16:9|4:3|3:4|1:1|21:9|\d{3,4}\s*[x×]\s*\d{3,4}|\d+\s*fps|"
            r"\d{3,4}p|4k|\d+(?:\.\d+)?秒|true|false)\s*(?:竖屏|横屏)?", s.strip(), re.I)]
        if kept:
            output.append("，".join(kept) + "。")
    return "\n".join(output)


def performance_review(cues, visuals):
    """Find ordered, non-overlapping phrases in each shot. A rewrite needs human review."""
    if not isinstance(cues, dict):
        return ["invalid_performance_cues"]
    review = []
    for shot_id, phrases in cues.items():
        if shot_id not in visuals:
            review.append("unknown_performance_shot:" + shot_id)
            continue
        if not isinstance(phrases, list) or not phrases or not all(
                isinstance(s, str) and s.strip() for s in phrases):
            review.append("invalid_performance_cues:" + shot_id)
            continue
        body = "\n".join(QUOTE.sub("\n", row) for row in visuals[shot_id])
        cursor = 0
        required = Counter()
        for phrase in phrases:
            cue = phrase.strip()
            required[cue] += 1
            start = body.find(cue, cursor)
            if start >= 0:
                clause = re.split(r"[。！？；\n]", body[:start])[-1]
                if re.search(r"(?:没有|并未|不曾|不要|未见|取消|禁止|不再|没能|未能)[^，,]{0,10}$", clause):
                    review.append(f"performance_cue_negation:{shot_id}:{cue}")
                cursor = start + len(cue)
            elif body.count(cue) < required[cue]:
                review.append(f"performance_cue_missing:{shot_id}:{cue}")
            else:
                review.append(f"performance_cue_order:{shot_id}:{cue}")
    return review


def inspect_pair(data, original, model):
    """Check explicit fields only. A matching line cannot attest action or delivery quality."""
    errors, warnings = [], []
    from series_plan import planning_gap
    if gap := planning_gap(data):
        errors.append(gap["reason"])
    from asset_delivery import private_fields, prompt_leak, verify_roles, writer_rows
    for body in (original, model):
        if leak := prompt_leak(body, data.get("dialogue", [])):
            errors.append(leak)
    try:
        private_fields(data)
        writer_rows(data["assets"])
        verify_roles(data["assets"], dict(sections_of(original)).get("参考素材", ""))
    except ValueError as exc:
        errors.append(str(exc))
    parts = dict(sections_of(original))
    if list(parts) != HEADINGS:
        raise ValueError("complete_direct_required")
    if not model.strip():
        errors.append("empty_model_prompt")
    lines = rows(model)
    if sections_of(model) or "```" in model:
        errors.append("model_prompt_contains_internal_format")

    def check_action(row, position):
        shot = data["shots"][position]["time"] if 0 <= position < len(data["shots"]) else None
        errors.extend("model_" + code for code in action_time_errors(row, data["duration_s"], shot))

    def track(text, source):
        shots, speech, visuals = [], [], {}
        current = None
        speech_windows = []
        for row in rows(text):
            marker = SHOT_ROW.match(row)
            if marker:
                if NATURAL.search(row):
                    errors.append("separate_voice_row_required")
                current = marker[1]
                shots.append(current)
                rest = row[marker.end():].lstrip("，,、：: ")
                intervals = list(action_windows(rest))
                # DIRECT cuts are locked. A single continuous take has no internal cut.
                if (not intervals and len(data["shots"]) > 1) or (intervals and intervals[0].start() != 0):
                    errors.append("explicit_shot_time_required:" + current)
                if len(intervals) > 1:
                    warnings.append("check_additional_shot_times:" + current)
                if intervals:
                    interval = intervals[0]
                    window = [float(i) for i in interval.groups()]
                    pos = len(shots) - 1
                    if pos >= len(data["shots"]) or data["shots"][pos]["time"] != window:
                        errors.append("shot_time_changed:" + current)
                    rest = rest[interval.end():].lstrip("，,、：: ")
                if rest and not source:
                    check_action(rest, len(shots) - 1)
                    visuals.setdefault(current, []).append(rest)
                continue
            if cue := NATURAL.search(row):
                span = TIME_WINDOW.fullmatch(row[:cue.start()].strip())
                if not span or not current:
                    errors.append("explicit_voice_time_and_shot_required")
                elif len(shots) <= len(data["shots"]):
                    lo, hi = data["shots"][len(shots)-1]["time"]
                    if not lo <= float(span[1]) < hi:
                        errors.append("voice_starts_outside_shot:" + current)
                    speech_windows.append((float(span[1]), float(span[2])))
                speech.append((current, row))
            elif VOICE_LINE.match(row):
                current = None
            elif not source:
                if current and TIME_WINDOW.sub("", row).strip():
                    visuals.setdefault(current, []).append(row)
                # A reference sample's source interval is unrelated to the clip clock.
                if not (not shots and data["assets"] and row in rows(parts["参考素材"])):
                    check_action(row, len(shots) - 1 if current else -1)
        if any(reversed_onsets(speech_windows)):
            errors.append("model_dialogue_onset_order_changed")
        missing = set(shots) - visuals.keys()
        if not source and missing:
            errors.append("missing_visual_row:" + ",".join(sorted(missing)))
        return shots, speech, visuals

    from clip_continuity import inspect_anchors, inspect_cues
    errors.extend(inspect_cues(data, original, model))
    errors.extend(inspect_anchors(data, original, model))
    timeline = parts["动作与对白时间轴"]
    src_shots, src_speech, _ = track(timeline, True)
    dst_shots, dst_speech, visuals = track(model, False)
    if not src_shots or src_shots != dst_shots:
        errors.append("model_shot_order_changed")
    elif "performance_cues" in data:
        # DIRECT has checked the timeline against manifest IDs and times.
        by_id = {str(shot["id"]): visuals.get(number, [])
                 for shot, number in zip(data["shots"], src_shots)}
        warnings.extend(performance_review(data["performance_cues"], by_id))
    if src_shots == dst_shots:
        warnings.extend(trigger_review(data, model, compact=True))
        before = edge_sizes(data, original)
        after = edge_sizes(data, model, compact=True)
        for side, edge in before.items():
            if edge["size"] and edge["size"] != after[side]["size"]:
                if any(p.get("kind") == "scene_plan" for p in data.get("protected_files", [])):
                    errors.append(f"model_boundary_size_changed:{side}:{edge['shot_id']}")
                else:
                    warnings.append(f"model_boundary_size_requires_review:{side}:{edge['shot_id']}")
    if src_speech != dst_speech or len(src_speech) < len(data["dialogue"]):
        errors.append("model_speech_or_delivery_changed")
    voices = [r for r in rows(parts["声音"]) if VOICE_LINE.match(r)]
    if voices != [r for r in lines if VOICE_LINE.match(r)]:
        errors.append("model_voice_changed")
    if labels := voice_metadata_fields(model):
        warnings.append("voice_metadata_in_prompt:" + ",".join(labels))
    source_profiles = set(voice_lines(parts["声音"]))
    for event in data["dialogue"]:
        if (event["speaker"], event["voice_ref"]) not in source_profiles:
            errors.append("voice_profile_missing:" + event["id"])
    for issue in voice_contract(data["dialogue"], sound=model):
        errors.append(issue["code"] + ":" + issue["speaker"])

    # Keep the complete, ordered mapping. A short tag is not a prefix match for a longer tag.
    if data["assets"]:
        mapping = rows(parts["参考素材"])
        extra_binding = re.compile(r"(?:人物|音色|声音|音频|视频|场景|道具)(?:参考)?[：:]\s*(?:@|<<<)|@.+?\s+对应.+?当场造型")
        if lines[:len(mapping)] != mapping or any(extra_binding.search(line) for line in lines[len(mapping):]):
            errors.append("model_asset_mapping_changed")
    prose = "\n".join(r for r in lines if not NATURAL.search(r))
    speech_prose = [mask_visual_quotes(line) for line in prose.splitlines() if not VOICE_LINE.match(line)]
    if any(unrecognized_speech(line) for line in speech_prose):
        errors.append("model_unrecognized_speech")
    spoken = {d["text"] for d in data["dialogue"]}
    if any((m[1] or m[2]) in spoken for line in speech_prose for m in QUOTE.finditer(line)):
        errors.append("model_repeats_quoted_speech")
    if unbound_tags(data["assets"], model):
        errors.append("model_asset_not_bound")
    for asset in data["assets"]:
        if not re.search(re.escape(asset["reference"]) + r"(?![A-Za-z0-9_])", prose):
            errors.append("model_asset_missing:" + asset["id"])
    for lock in data.get("text_locks", []):
        if model.count(lock["text"]) != lock.get("count", 1):
            errors.append("model_text_lock_changed:" + lock["id"])
    if data.get("subtitle_policy") != "NONE":
        errors.append("subtitle_policy_must_be_NONE")
    else:
        if not subtitle_policy_is_explicit(prose):
            errors.append("model_subtitle_policy_missing")
        if re.search(r"(?<![不无])(?:显示|生成|加上|添加)(?:对白字幕|字幕|额外叠字|人名条)", prose):
            warnings.append("check_subtitle_conflict")
    if unapproved_angles(prose):
        errors.append("model_unapproved_numeric_fov")
    if PARAM.search(prose):
        warnings.append("check_generation_parameters_in_text")
    han = len(re.findall(r"[\u3400-\u9fff]", model))
    words = len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", model))
    if han > 500 or words > 1000:
        warnings.append("length_advisory_only")
    return dict(errors=sorted(set(errors)), review=warnings,
                estimate={"han": han, "english_words": words},
                clip_id=data["clip_id"], revision=data.get("revision", "legacy"),
                review_required="人工对照构图、动作因果、表演、时窗、连续性和末态。回片另验。",
                production_release=False)


def save_delivery(directory, data, candidate, value, guide, *, gate, assemble=False):
    """Additional files belong to this run only. The fifteen-column source stays intact."""
    from asset_delivery import require_production_rows
    require_production_rows(data["assets"])
    original = candidate.read_text(encoding="utf-8")
    assembly_error = None
    if assemble:
        try:
            value = assemble_series(original)
        except ValueError as error:
            value, assembly_error = "", str(error)
    text = (value.strip() if isinstance(value, str) else "") + "\n"
    report = inspect_pair(data, original, text)
    if assemble:
        report["method"] = "local_from_execution_prompt"
    if assembly_error:
        report["errors"].append(assembly_error)
    if gate["state"] not in CANVAS_STATES:
        report.update(delivery_state="DRAFT", canvas_gate=gate, submission_allowed=False)
    report.update(source_review=load(directory / "check.json")["review_required"],
                  candidate_sha256=digest(candidate),
                  model_prompt_sha256=hashlib.sha256(text.encode()).hexdigest(),
                  guide_sha256=hashlib.sha256(guide.encode()).hexdigest())
    outputs = [guide, json.dumps(report, ensure_ascii=False, indent=2) + "\n"]
    if not report["errors"]:
        outputs.append(text)
    records = []
    for (key, kind, name), body in zip(FILES, outputs):
        with (directory / name).open("x", encoding="utf-8", newline="\n") as out:
            out.write(body)
        records.append(dict(id=key, kind=kind, path=name, sha256=digest(directory / name)))
    bindings = directory / "loaded_bindings.json"
    write(bindings, {**load(bindings), "delivery_files": records})
    if report["errors"]:
        return {"status": "BLOCKED", "errors": report["errors"]}
    result = dict(sha256=report["model_prompt_sha256"], review=report["review"])
    path = str(directory / "model_prompt.txt")
    if gate["state"] not in CANVAS_STATES:
        return dict(result, status="DRAFT", draft_path=path, submission_allowed=False)
    return dict(result, status="REVIEW_REQUIRED", path=path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("model_prompt", type=Path)
    args = parser.parse_args()
    result = check(args.manifest)
    if any(issue["code"] == "legacy_visual_review_only" for issue in result["review_required"]):
        result["errors"].append({"code": "legacy_visual_requires_migration"})
        result.update(decision="FAIL", deterministic_pass=False)
    if result["decision"] != "FAIL":
        source_review = result["review_required"]
        data = load(args.manifest)
        final = resolve(args.manifest.parent, data["final"])
        result = inspect_pair(data, final.read_text(encoding="utf-8"),
                              args.model_prompt.read_text(encoding="utf-8-sig"))
        result.update(candidate_sha256=digest(final), model_prompt_sha256=digest(args.model_prompt),
                      source_review=source_review)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["errors"]) or result.get("decision") == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
