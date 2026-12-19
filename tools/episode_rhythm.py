"""Locate written speech gaps and shot sizes at verified direct joins."""
import argparse
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from speech_timing import PRIORITY_OVER_SECONDS, REVIEW_SECONDS, gap_summary, opening
from clip_framing import SIZES, edge_sizes, framing_joins
from direct_dialogue import NATURAL, SHOT, TIME_WINDOW, align_split_dialogue, dialogue_records, reversed_onsets, sections_of


DIRECT_CLIP_ID = re.compile(r"E\d+-\d+")


def require_clip_id(clip):
    if not isinstance(clip, str) or not DIRECT_CLIP_ID.fullmatch(clip):
        raise ValueError(f"batch_requires_E_number:{clip}")


def episode_id_for_clip(clip_id):
    """Use the episode prefix shared by registered Clip identifiers."""
    match = re.fullmatch(r"(.+)-\d+", str(clip_id))
    return match.group(1) if match else str(clip_id)


def read_plan(manifest, data):
    """An episode_beats source is optional. Never infer edit order from filenames."""
    refs = [r for r in data.get("source_files", []) if r.get("kind") == "episode_beats"]
    if not refs:
        return None
    if len(refs) != 1 or "line_range" in refs[0]:
        raise ValueError("episode_beats_requires_one_complete_source")
    ref = refs[0]
    raw = (manifest.parent / ref["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref.get("sha256"):
        raise ValueError("episode_beats_hash_changed")
    plan = json.loads(raw.decode("utf-8-sig"))
    if (not isinstance(plan, dict) or not isinstance(plan.get("clips"), list)
            or plan.get("scope") not in ("episode", "excerpt")
            or plan.get("edit") not in ("whole_clips", "edited")
            or plan.get("ending") not in ("serial", "closed", "unknown")
            or plan.get("episode_id") != episode_id_for_clip(data["clip_id"])):
        raise ValueError("invalid_episode_beats_header")
    order = []
    for row in plan["clips"]:
        if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                for k in ("clip_id", "function", "audience_change"))
                or episode_id_for_clip(row["clip_id"]) != plan["episode_id"]):
            raise ValueError("invalid_episode_beat")
        for key in ("first_size", "last_size"):
            if key in row and row[key] not in SIZES:
                raise ValueError(f"invalid_episode_beat_size:{row['clip_id']}:{key}")
        order.append(row["clip_id"])
    if len(order) != len(set(order)) or data["clip_id"] not in order:
        raise ValueError("episode_beats_duplicate_or_missing_clip")
    return {**plan, "sha256": ref["sha256"], "order": order}


def _speech(text, data):
    """Require explicit speech rows. A shot or action window cannot time a voice."""
    timelines = [body for name, body in sections_of(text) if name == "动作与对白时间轴"]
    if len(timelines) != 1 or not timelines[0].strip() or not isinstance(data.get("dialogue"), list):
        return None
    rows = []
    for line in timelines[0].splitlines():
        match = NATURAL.search(line)
        if match:
            prefix = line[:match.start()]
            times = list(TIME_WINDOW.finditer(prefix))
            if len(times) != 1 or SHOT.match(prefix) or TIME_WINDOW.sub("", prefix).strip(" ，,"):
                return None
            rows.append(tuple(Decimal(t) for t in times[0].groups()))
    actual = dialogue_records(text)
    if len(rows) != len(actual):
        return None
    aligned = align_split_dialogue(data["dialogue"], actual)
    if len(aligned) != len(data["dialogue"]) or any(reversed_onsets(rows)):
        return None
    result = []
    index = 0
    for lock, said in zip(data["dialogue"], aligned):
        if any(said.get(key) != lock[key] for key in ("speaker", "text")):
            return None
        start, end = said["time"]
        lo, hi = lock["time"]
        if not lo <= start < end <= hi or (lock.get("time_mode") == "exact" and [start, end] != [lo, hi]):
            return None
        # Preserve the written decimals and count same-window fragments once.
        result.append((*rows[index], said))
        index += len(said.get("fragments", [said["text"]]))
    return result


def _coverage(text, clip, offset, rows):
    """Map separately timed utterances to overlapping written shots, never the reverse."""
    timeline = next(body for name, body in sections_of(text) if name == "动作与对白时间轴")
    shots = [(m[1], Decimal(m[2]), Decimal(m[3])) for m in SHOT.finditer(timeline)]
    for start, end, cue in rows:
        yield dict(clip_id=clip, speaker=cue["speaker"], kind=cue["kind"], text=cue["text"],
                   screen_position=cue.get("screen_position"),
                   time_s=[float(offset + start), float(offset + end)],
                   shots=[dict(shot_id=number, time_s=[float(offset + max(a, start)),
                                                      float(offset + min(b, end))])
                          for number, a, b in shots if a < end and b > start])


def _scene_review(plan, cues):
    """Only group explicitly mapped whole clips. Original scene attribution needs a reader."""
    if plan["scope"] != "episode":
        return dict(status="OPEN", reason="excerpt")
    by_clip = {}
    kinds = {}
    for row in plan["clips"]:
        scene = row.get("script_scene")
        if not isinstance(scene, str) or not scene.strip():
            return dict(status="OPEN", reason="script_scene_mapping_required")
        by_clip[row["clip_id"]] = scene
        kinds.setdefault(scene, set())
    for cue in cues:
        kinds[by_clip[cue["clip_id"]]].add(cue["kind"])
    return dict(status="CANDIDATES", scenes_checked=len(kinds), scenes=list(kinds),
                no_speech=[k for k, v in kinds.items() if not v],
                os_vo_only=[k for k, v in kinds.items() if v and "台词" not in v])


def episode_report(bundles, *, excluded=False):
    """Produce navigation evidence only. No quality verdict or inferred audience response."""
    plans = [read_plan(b["manifest_path"], b["manifest"]) for b in bundles]
    report = {"status": "OPEN", "basis": "written_speech_and_framing", "review_threshold_s": REVIEW_SECONDS,
              "priority_over_s": PRIORITY_OVER_SECONDS, "opening": {"basis": "待核", "review_range": None},
              "zero_dialogue_review": {"status": "OPEN"}}
    from voice_continuity import episode_voice_conflicts
    conflicts = episode_voice_conflicts(bundles)
    if conflicts:
        return dict(report, reason="inconsistent_episode_voice", voice_conflicts=conflicts)
    if not any(plans):
        return dict(report, reason="playback_order_not_bound")
    if None in plans or len({p["sha256"] for p in plans}) != 1:
        return dict(report, reason="inconsistent_episode_beats")
    plan = plans[0]
    report.update(plan_sha256=plan["sha256"], scope=plan["scope"], ending=plan["ending"], order=plan["order"])
    by_id = {b["clip_id"]: b for b in bundles}
    if excluded or len(by_id) != len(bundles) or set(by_id) != set(plan["order"]):
        return dict(report, reason="incomplete_or_ambiguous_selection")
    if plan["edit"] != "whole_clips":
        return dict(report, reason="edited_timeline_requires_review")

    ordered = [by_id[key]["manifest"] for key in plan["order"]]
    if any(row.get("continuity", {}).get("states") for row in ordered):
        from clip_continuity import state_joins
        report["state_joins"] = state_joins(ordered)

    spans, speech, edges, cues = [], [], {}, []
    unresolved = None
    offset = Decimal(0)
    for clip in plan["order"]:
        bundle = by_id[clip]
        data = bundle["manifest"]
        raw = bundle["final_path"].read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if sha != bundle["candidate_sha256"]:
            raise ValueError("frozen_candidate_changed: " + clip)
        duration = Decimal(str(data["duration_s"]))
        text = raw.decode("utf-8-sig")
        edges[clip] = edge_sizes(data, text)
        rows = _speech(text, data)
        if (not duration.is_finite() or duration <= 0 or rows is None
                or any(not 0 <= a < b <= duration for a, b, _ in rows)):
            unresolved = unresolved or clip
            continue
        spoken = [(a, b, cue) for a, b, cue in rows if any(c.isalnum() for c in cue["text"])]
        cues.extend(_coverage(text, clip, offset, spoken))
        speech.extend((offset + a, offset + b) for a, b, _ in spoken)
        spans.append((clip, offset, offset + duration, bundle["revision"], sha))
        offset += duration

    report["framing_joins"] = list(framing_joins(plan["order"], edges))
    if unresolved:
        return dict(report, reason="unresolved_speech_timing", clip_id=unresolved,
                    clips=[{key: by_id[clip][key] for key in ("clip_id", "revision", "candidate_sha256")}
                           for clip in plan["order"]])

    report.update(gap_summary(offset, speech))
    for gap in report["gaps"]:
        start, end = gap["start"], gap["end"]
        gap.update(time_s=[start, end], duration_s=gap["seconds"],
                   review_10s=gap["seconds"] >= 10,  # Legacy output only. Review starts at 3 s.
                   clips=[clip for clip, a, b, _, _ in spans if float(a) < end and float(b) > start])
    if plan["scope"] == "episode":
        info = dict(seconds=float(offset), source="written", speech_intervals=[c["time_s"] for c in cues])
        if "effective_start" in plan:
            info["effective_start"] = plan["effective_start"]
        report["opening"] = opening(plan["episode_id"], cues[0] if cues else None, info, False)
        if "effective_start" in info:
            report["opening"]["effective_cues"] = [
                c for c in cues if c["time_s"][0] <= info["effective_start"] < c["time_s"][1]]
    else:
        report["opening"]["reason"] = "excerpt"
        for gap in report["gaps"]:
            gap["position"] = "片段内"
    return dict(report, status="LOCATED", duration_s=float(offset), speech_coverage=cues,
                zero_dialogue_review=_scene_review(plan, cues),
                clips=[dict(clip_id=clip, time_s=[float(a), float(b)], revision=rev, candidate_sha256=sha)
                       for clip, a, b, rev, sha in spans])


def main():
    import direct_pipeline as direct
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()
    bundles = []
    for path in args.manifests:
        checked = direct.check(path)
        if checked["errors"]:
            parser.error(f"{path}: {checked['errors']}")
        data = direct.load(path)
        bundles.append(dict(clip_id=data["clip_id"], revision=checked["revision"], manifest=data,
                            manifest_path=path, final_path=direct.resolve(path.parent, data["final"]),
                            candidate_sha256=checked["bindings"]["final"]))
    print(json.dumps(episode_report(bundles), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
