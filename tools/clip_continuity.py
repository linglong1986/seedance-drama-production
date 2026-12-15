"""Check declared scene facts and locate locked action phrases. Never certify a video."""
import math
import re
from pathlib import Path

from clip_framing import SHOT_ROW, scene_sizes
from direct_dialogue import (CANONICAL, NATURAL, QUOTE, TIME_WINDOW, VOICE_LINE,
                             align_split_dialogue, dialogue_records, sections_of, shot_number)
from g7_validation import _LOCATOR_RE, _validate_evidence_refs
from voice_continuity import source_catalog


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip() and "\n" not in value


def _check(condition, code, key):
    if not condition:
        raise ValueError(f"continuity_{code}:{key}")


def _state(track, at):
    value = track["in"]
    for change in track.get("changes", []):
        if change["at_s"] > at:
            break
        value = change["to"]
    return value


def _validate_legacy_views(data):
    """Compatibility check for older manifests only. Never supply inferred positions to writers."""
    spec = data["continuity"]
    marks = spec.get("marks", {})
    shots = {s["id"]: s["time"][0] for s in data["shots"]}

    def point(name):
        xy = marks.get(name)
        _check(isinstance(xy, list) and len(xy) == 2 and
               all(type(n) in (float, int) and math.isfinite(n) for n in xy), "missing_mark", name)
        return xy

    for shot, view in spec.get("views", {}).items():
        if isinstance(view, list):
            continue
        _check(shot in shots and isinstance(view, dict) and set(view) == {"camera", "from", "toward", "show"}
               and isinstance(view["show"], list) and view["show"] and all(_text(s) for s in view["show"])
               and len(view["show"]) == len(set(view["show"])), "invalid_view", shot)
        x, y = point(view["from"])
        tx, ty = point(view["toward"])
        dx, dy = tx - x, ty - y
        for name in view["show"]:
            track = spec["states"].get(name)
            mark = _state(track, shots[shot]) if track else name
            u, v = point(mark)
            depth = (u - x) * dx + (v - y) * dy
            _check(depth > 0, "behind_camera", shot + ":" + name)


def blocking_notes(data, sources):
    """Quote only the selected lines of the bound map, script or shot design."""
    views = data["continuity"].get("views", {})
    _check(isinstance(views, dict) and views.keys() <= {s["id"] for s in data["shots"]},
           "invalid_view", data["clip_id"])
    if not views:
        return
    catalog = source_catalog(sources)
    for row in data["shots"]:
        shot = row["id"]
        refs = views.get(shot)
        if not isinstance(refs, list):
            continue
        _check(refs, "invalid_view_sources", shot)
        _validate_evidence_refs(refs, catalog, "continuity_view")
        for ref in refs:
            match = _LOCATOR_RE.fullmatch(ref)
            source = sources[int(match["id"].split("-")[1]) - 1]
            _check(source.get("kind") in {"location_map", "director_design", "locked_script"},
                   "invalid_view_source", ref)
            first = int(match["start"])
            last = int(match["end"] or first)
            offset = (source.get("line_range") or [1])[0]
            lines = source["content"].splitlines()[first - offset:last - offset + 1]
            _check(any(line.strip() for line in lines), "empty_view_source", ref)
            yield f"{shot}，原文依据：" + "\n".join(lines)


def validate(data, sources):
    """Use clip-local seconds and actual source locators. Cropping never changes world state."""
    spec = data["continuity"]
    states = spec.get("states", {})
    _check(isinstance(states, dict), "invalid_states", data["clip_id"])
    if "anchors" in spec:
        a = spec["anchors"]
        _check(isinstance(a, dict) and set(a) == {"fixed", "first", "last"}
               and isinstance(a["fixed"], list) and a["fixed"] and all(_text(x) for x in a["fixed"])
               and _text(a["first"]) and _text(a["last"]), "invalid_anchors", data["clip_id"])
    for asset in data["assets"]:
        _check(asset["id"] not in spec.get("retired_assets", []), "stale_asset", asset["id"])
    catalog = source_catalog(sources)
    for key, track in states.items():
        _check(_text(key) and isinstance(track, dict) and set(track) <= {"in", "out", "changes", "gap_ref"}
               and all(_text(track.get(k)) for k in ("in", "out"))
               and isinstance(track.get("changes", []), list), "invalid_track", key)
        if "gap_ref" in track:
            _validate_evidence_refs([track["gap_ref"]], catalog, "continuity_gap")
        last, value = 0, track["in"]
        for change in track.get("changes", []):
            _check(isinstance(change, dict) and set(change) == {"at_s", "to", "ref"}
                   and type(change["at_s"]) in (int, float) and last < change["at_s"] <= data["duration_s"]
                   and _text(change["to"]) and change["to"] != value, "invalid_change", key)
            _validate_evidence_refs([change["ref"]], catalog, "continuity_change")
            last, value = change["at_s"], change["to"]
        _check(value == track["out"], "unexplained_out", key)
    _check(isinstance(spec.get("cues", []), list), "invalid_cues", data["clip_id"])
    list(blocking_notes(data, sources))
    _validate_legacy_views(data)
    return checkpoints(data)


def checkpoints(data, text=None):
    """Before writing accept feasible windows. Afterwards test the exact spoken onset."""
    spec = data["continuity"]
    states = spec.get("states", {})
    shots = {s["id"]: s["time"] for s in data["shots"]}
    events = {d["id"]: d for d in data["dialogue"]}
    if text is not None:
        actual = align_split_dialogue(data["dialogue"], dialogue_records(text))
        times = {d["id"]: a.get("time") for d, a in zip(data["dialogue"], actual)}
    result = []
    for item in spec.get("cues", []):
        _check(isinstance(item, dict) and set(item) <= {
            "shot_id", "cue", "avoid", "requires", "dialogue_id", "mouth", "at_s"
        } and _text(item.get("cue")) and _text(item.get("shot_id"))
            and item["shot_id"] in shots, "invalid_cue", data["clip_id"])
        shot, phrase = item["shot_id"], item["cue"]
        lo, hi = shots[shot]
        key = item.get("dialogue_id", shot)
        avoid, needs = item.get("avoid", []), item.get("requires", {})
        _check(isinstance(avoid, list) and all(_text(s) and s not in phrase for s in avoid)
               and isinstance(needs, dict) and all(k in states and _text(v) for k, v in needs.items()),
               "invalid_constraints", key)
        if "dialogue_id" in item:
            _check(_text(key) and key in events and "mouth" in item and "at_s" not in item,
                   "invalid_dialogue", key)
            d, mouth = events[key], item["mouth"]
            _check(mouth is None or (mouth == d["speaker"] and d.get("kind", "台词") == "台词"
                   and d["screen_position"] == "画内" and phrase.startswith(mouth)), "mouth_mismatch", key)
            span = d["time"] if text is None else times.get(key)
            _check(span is not None, "missing_onset", key)
            at, end = span
            if text is None and d.get("time_mode", "window") == "window":
                # Check whether any single permitted onset satisfies all facts simultaneously.
                start, stop = max(lo, at), min(hi, end)
                changes = {c["at_s"] for k in needs for c in states[k].get("changes", [])}
                at = next((t for t in sorted(changes | {start}) if start <= t < stop and
                           all(_state(states[k], t) == v for k, v in needs.items())), None)
                _check(at is not None, "no_feasible_onset", key)
        else:
            _check("mouth" not in item, "mouth_without_dialogue", shot)
            at = item.get("at_s", lo)
        _check(type(at) in (int, float) and lo <= at < hi, "wrong_shot", key)
        for name, wanted in needs.items():
            _check(_state(states[name], at) == wanted, "state_conflict", f"{key}:{name}")
        result.append({**item, "at_s": at})
    return result


def inspect_cues(data, original, model=None):
    """Only visual action rows in the specified shot can satisfy a lock."""
    if not data.get("continuity", {}).get("cues"):
        return []
    rows, shot = {}, None
    body = model if model is not None else dict(sections_of(original)).get("动作与对白时间轴", "")
    for raw in body.splitlines():
        line = raw.strip()
        if VOICE_LINE.match(line):
            break
        if NATURAL.search(line) or CANONICAL.match(line):
            continue
        if marker := SHOT_ROW.match(line):
            shot = marker[1]
            line = line[marker.end():].lstrip("，,、：: ")
            if span := TIME_WINDOW.match(line):
                line = line[span.end():].lstrip("，,、：: ")
        if shot and line:
            line = QUOTE.sub("\n", line)
            rows.setdefault(shot, []).append((line, TIME_WINDOW.match(line)))
    errors = []
    try:
        points = checkpoints(data, original)
    except ValueError as exc:
        return [str(exc)]
    for point in points:
        at, phrase = point["at_s"], point["cue"]
        key = point.get("dialogue_id", point["shot_id"])
        found = False
        for line, span in rows.get(shot_number(point["shot_id"]), []):
            if any(s in line for s in point.get("avoid", [])):
                errors.append("continuity_forbidden_visual:" + key)
            if span and not float(span[1]) <= at < float(span[2]):
                continue
            if span is None and model is None:
                continue
            if phrase in line:
                prefix = line.split(phrase, 1)[0]
                if not re.search(r"(不要|禁止|没有|并未|避免|不再|取消|未见)[^，,。！？\n]{0,8}$", prefix):
                    found = True
        if not found:
            errors.append("continuity_cue_missing:" + key + ":" + phrase)
    return errors


def state_joins(ordered):
    """Compare each persistent fact with its last declaration, even after a cutaway."""
    previous, joins = {}, []
    for data in ordered:
        clip = data["clip_id"]
        for key, track in data.get("continuity", {}).get("states", {}).items():
            if key in previous:
                before, value = previous[key]
                gap = track.get("gap_ref")
                status = "MATCH" if value == track["in"] else "GAP_REVIEW" if gap else "CONFLICT"
                joins.append(dict(before=before, after=clip, entity=key, out=value,
                                  incoming=track["in"], status=status, gap_ref=gap))
            previous[key] = clip, track["out"]
    return joins


def require_joins(joins, clip=None):
    for row in joins:
        if row["status"] == "CONFLICT" and (clip is None or row["after"] == clip):
            raise ValueError("continuity_state_jump:{before}:{after}:{entity}".format(**row))


def check_registered(db, data, plan):
    """Read only verified earlier manifests in this edit. Never send them to the writer."""
    if not data["continuity"].get("states") or not plan or plan["edit"] != "whole_clips":
        return
    import direct_pipeline as direct
    from episode_rhythm import read_plan

    clip = data["clip_id"]
    ordered = []
    for prior in plan["order"][:plan["order"].index(clip)]:
        rows = db.execute("SELECT manifest,source_hash FROM direct_current_tasks WHERE clip=? AND state!='FAILED'",
                          (prior,)).fetchall()
        if len(rows) != 1:
            ordered.clear()  # Never bridge missing or ambiguous edits.
            continue
        path = Path(rows[0]["manifest"])
        if direct.digest(path) != rows[0]["source_hash"]:
            raise ValueError("registered_input_changed:" + prior)
        old = direct.load(path)
        bound = read_plan(path, old)
        if not bound or bound["sha256"] != plan["sha256"]:
            ordered.clear()
            continue
        ordered.append(old)
    require_joins(state_joins([*ordered, data]), clip)


def writer_brief(data, plan=None, sources=()):
    """A short, positive brief for an isolated writer. No future clips or banned imagery."""
    spec = data["continuity"]
    anchors = spec["anchors"]
    lines = ["同场固定：" + "。".join(anchors["fixed"]),
             "首帧已经成立：" + anchors["first"]]
    sizes = scene_sizes(plan, data) if plan else {}
    if "first" in sizes:
        lines.append("首镜起幅用" + sizes["first"] + "，直接接住上一拍。")
    lines.extend(blocking_notes(data, sources))
    voices = {d["id"]: d for d in data["dialogue"]}
    for cue in spec.get("cues", []):
        when = "本镜开始" if "at_s" not in cue else f"{cue['at_s']}秒"
        if "dialogue_id" in cue:
            d = voices[cue["dialogue_id"]]
            mouth = cue["mouth"] + "发声" if cue["mouth"] else "画内无人对这句口型"
            when = f"{d['id']}起声，{d['speaker']}{d.get('kind', '台词')}，{d['screen_position']}，{mouth}"
        if cue.get("requires"):
            when += "，此刻" + "、".join(k + "为" + v for k, v in cue["requires"].items())
        lines.append(f"{cue['shot_id']}，{when}：" + cue["cue"])
    if "last" in sizes:
        lines.append("末镜落幅用" + sizes["last"] + "，在此景别完成切出。")
    lines.append("末镜落幅：" + anchors["last"])
    return lines


def inspect_anchors(data, original, model=None):
    anchors = data.get("continuity", {}).get("anchors")
    if not anchors:
        return []
    visuals, first, last = [], [], []
    if model is None:
        sections = dict(sections_of(original))
        first = [sections.get("首帧与站位", "")]
        last = [sections.get("正向锁定", "")]
        bodies = [v for k, v in sections.items() if k not in ("声音", "参考素材", "输出设置")]
    else:
        bodies = [model]
    current = None
    for body in bodies:
        for raw in body.splitlines():
            row = raw.strip()
            if NATURAL.search(row) or CANONICAL.match(row) or VOICE_LINE.match(row):
                continue
            row = QUOTE.sub("\n", row)
            visuals.append(row)
            if model is not None:
                if marker := SHOT_ROW.match(row):
                    current = marker[1]
                if current == shot_number(data["shots"][0]["id"]):
                    first.append(row)
                if current == shot_number(data["shots"][-1]["id"]):
                    last.append(row)
    errors = []
    for label, phrases, rows in (("first", [anchors["first"]], first), ("last", [anchors["last"]], last),
                                 ("fixed", anchors["fixed"], visuals)):
        for phrase in phrases:
            if not any(phrase in QUOTE.sub("\n", row) for row in rows):
                errors.append(f"continuity_anchor_missing:{label}:{phrase}")
    return errors
