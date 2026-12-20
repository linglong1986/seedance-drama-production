"""Evidence for performance review. No lexical test decides whether a performance works."""
import re
from decimal import Decimal
from difflib import unified_diff

from clip_framing import SHOT_ROW
from direct_dialogue import (CANONICAL, HEADING, NATURAL, QUOTE, SHOT, TIME_WINDOW,
                             align_split_dialogue, dialogue_records, sections_of, shot_number, time_window)


def design_notice(data):
    """Only hash-bound sources are passed to creation. Surface this before a run."""
    if data.get("design"):
        return {"code": "design_field_excluded_verify_bound_sources", "clip_id": data["clip_id"],
                "source_kinds": [item.get("kind", "source") for item in data.get("source_files", [])],
                "detail": "design 备注不进入创作。请确认已批准的走位与表演正文已在 source_files 绑定。"}


def timeline_rows(text):
    """Read DIRECT rows without counting a quoted line or its delivery as stage business."""
    active = False
    shot = None
    for number, line in enumerate(text.splitlines(), 1):
        heading = HEADING.match(line)
        if heading:
            active = heading[1] == "动作与对白时间轴"
            shot = None
            line = line[heading.end():]
        if not active or not line.strip():
            continue
        marker = SHOT.match(line)
        if marker:
            shot = marker[1]
        speech = NATURAL.search(line)
        yield shot, number, line, speech


def time_window_after_action(prefix):
    """A legacy mixed row may have an action window before the speech window."""
    windows = list(TIME_WINDOW.finditer(prefix))
    return [float(windows[-1][1]), float(windows[-1][2])] if windows else None


# Narrow, affirmative labels only. More nuanced delivery is for the reviewer.
EMOTION_LABEL = re.compile(r"(?:焦急|冷淡|开心|生气|难过|伤心|愤怒|失望|紧张|惊讶|害怕|悲伤|尴尬|激动|委屈|不耐烦|平静)(?:地)?")


def delivery_review(expected, actual):
    """Compare only the aligned event's own cues and a supplied target-language read."""
    for lock, record in zip(expected, actual):
        if any(record.get(k) != lock[k] for k in ("speaker", "text")):
            continue  # The dialogue contract reports misalignment.
        where = dict(id=lock["id"], speaker=lock["speaker"], time=record.get("time"))
        if "delivery_cue" in lock:
            cue = lock["delivery_cue"]
            deliveries = record.get("fragment_deliveries", [record.get("delivery", "")])
            if not isinstance(cue, str) or not cue.strip():
                yield dict(code="invalid_delivery_cue", **where)
            elif not any(cue in part for part in deliveries):
                yield dict(code="delivery_cue_missing", cue=cue, **where)
            elif any(re.search(r"(?:不要|不再|没有|并未|禁止|避免|别|不)" + re.escape(cue), part)
                     for part in deliveries):
                yield dict(code="delivery_cue_negation", cue=cue, **where)
        if "read_aloud_s" in lock:
            read = lock["read_aloud_s"]
            if type(read) not in (int, float) or not 0 < read < float("inf"):
                yield dict(code="invalid_read_aloud_s", **where)
            elif isinstance(record.get("time"), list) and len(record["time"]) == 2:
                start, end = (Decimal(str(value)) for value in record["time"])
                if Decimal(str(read)) > end - start:
                    yield dict(code="read_aloud_exceeds_window", read_aloud_s=read, **where)


def performance_diagnostics(text):
    """Locate missing delivery or concurrent text in the shot where speech starts.

    A name may be an object rather than the actor, and a held reaction may
    extend across several lines. Off-screen dialogue can play over a listener,
    an object or an empty room. Only a reviewer can assess the intended image.
    """
    speech_rows, actions, shot_actions = [], [], {}
    for shot, number, line, speech in timeline_rows(text):
        if shot is None:
            continue
        if speech:
            position = re.search("画内|画外", speech["delivery"])
            if speech["kind"] == "台词" and position:
                window = time_window_after_action(line[:speech.start()])
                speech_rows.append((shot, number, speech, window, position[0]))
            continue
        if CANONICAL.match(line) or SHOT.match(line):
            continue
        prose = QUOTE.sub("", line)
        window = time_window(prose)
        body = TIME_WINDOW.sub("", prose)
        if window and window[0] < window[1] and re.search(r"\w", body):
            actions.append((shot, window, body))
        elif window is None and re.search(r"\w", body):
            # Ordinary action prose belongs to its shot. It cannot prove an
            # exact onset, a continuity checkpoint or off-screen sync.
            shot_actions.setdefault(shot, []).append(body)

    findings = []
    for shot, line, speech, window, position in speech_rows:
        location = dict(shot=shot, line=line, speaker=speech["speaker"], time=window)
        concurrent = [body for s, (start, end), body in actions
                      if window and s == shot and start < window[1] and end > window[0]]
        words = [s.strip() for s in re.split(r"[，,、]", speech["delivery"]) if s.strip() not in ("", position)]
        if not words and (window or position == "画内"):
            findings.append(dict(code="delivery_only_position_requires_review", **location))
        elif words and all(EMOTION_LABEL.fullmatch(s) for s in words):
            findings.append(dict(code="delivery_only_emotion_requires_review", **location))
        if position == "画外":
            if window and not concurrent:
                findings.append(dict(code="offscreen_dialogue_visual_context_requires_review", **location))
            continue
        if window and not any(speech["speaker"] in body for body in concurrent + shot_actions.get(shot, [])):
            findings.append(dict(code="speaker_action_window_requires_review", **location))
    return findings


def trigger_review(data, text, *, compact=False):
    """Compare registered actions with the end of a specific spoken event, not its wording."""
    triggers = data.get("performance_triggers", [])
    if not triggers:
        return []
    if not isinstance(triggers, list):
        return ["invalid_performance_triggers"]
    # Both versions may express the relation with row order and a cue
    # such as “听完”. A stated action time must still respect the speech end.
    body = text if compact else dict(sections_of(text)).get("动作与对白时间轴", "")
    visuals, speech_lines = {}, []
    current = None
    for number, row in enumerate(body.splitlines()):
        line = row.strip()
        if re.match(r"^\S+?固定音色[：:]", line):
            break
        match = (SHOT_ROW if compact else SHOT).match(line)
        if match:
            current = match[1]
            line = line[match.end():]
        if NATURAL.search(line):
            speech_lines.append(number)
        elif current:
            visuals.setdefault(current, []).append((number, QUOTE.sub("", line)))
    speech_text = "\n".join(row for row in body.splitlines() if NATURAL.search(row))
    spoken = align_split_dialogue(data["dialogue"], dialogue_records(speech_text))
    ends = {}
    pos = 0
    for event, actual in zip(data["dialogue"], spoken):
        pos += len(actual.get("fragments", [actual]))
        if (pos <= len(speech_lines) and actual.get("time") and actual["text"] == event["text"]
                and actual["speaker"] == event["speaker"]):
            ends[event["id"]] = (speech_lines[pos-1], actual["time"][1])
    ids = {s["id"]: shot_number(s["id"]) for s in data["shots"]}
    review = []
    for rule in triggers:
        if not isinstance(rule, dict) or not all(isinstance(rule.get(k), str) and rule[k].strip()
                                                 for k in ("cue", "shot_id", "after_dialogue")):
            review.append("invalid_performance_trigger")
            continue
        cue = rule["cue"] if compact else rule.get("source_cue", rule["cue"])
        shot, event = rule["shot_id"], rule["after_dialogue"]
        if not isinstance(cue, str) or not cue.strip() or shot not in ids or event not in ends:
            review.append(f"performance_trigger_unresolved:{shot}:{event}")
            continue
        hits = [(n, line) for n, line in visuals.get(ids[shot], []) if cue in line]
        speech_line, end = ends[event]
        if len(hits) != 1 or hits[0][1].count(cue) != 1:
            review.append(f"performance_trigger_unresolved:{shot}:{event}")
            continue
        number, line = hits[0]
        prefix = line.split(cue, 1)[0]
        timing = time_window(prefix)
        early = re.search(r"(?:没|未|不曾)(?:开始|说完|听完|结束)|(?:开口|出声|说完|提醒|结束)之?前", prefix)
        if (early or (timing and timing[0] < end) or number < speech_line
                or (not timing and not re.search(r"听完|说完|话音落|结束后|声落", prefix))):
            review.append(f"performance_trigger_requires_review:{shot}:{event}:{cue}")
    return review


def performance_changes(before, after):
    """Separate non-blocking text changes from locked speaker, words and timing."""
    def tracks(text):
        tasks = dict(sections_of(text)).get("角色表演任务", "")
        result = {"delivery": [], "timeline_context": [], "acting_tasks": tasks.strip().splitlines()}
        result["sound"] = dict(sections_of(text)).get("声音", "").strip().splitlines()
        for shot, _, line, speech in timeline_rows(text):
            if speech:
                # Keep every fragment, even when the locked dialogue comparison joins them.
                result["delivery"].append(f"{shot or '-'} {speech['speaker']}{speech['kind']}（{speech['delivery']}）")
                prefix = line[:speech.start()]
                quoted = QUOTE.match(speech["text"])
                suffix = speech["text"][quoted.end():] if quoted else ""
                if not TIME_WINDOW.sub("", prefix).strip(" ，,：:") and not suffix.strip():
                    continue
                line = prefix + suffix
            result["timeline_context"].append(line.strip())
        return result

    old, new = tracks(before), tracks(after)
    return {key: list(unified_diff(old[key], new[key], fromfile="before", tofile="after", n=1, lineterm=""))
            for key in old if old[key] != new[key]}
