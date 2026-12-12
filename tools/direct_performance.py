"""Evidence for performance review. No lexical test decides whether a performance works."""
import re
from difflib import unified_diff

from direct_dialogue import CANONICAL, HEADING, NATURAL, QUOTE, SHOT, TIME_WINDOW, sections_of, time_window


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


def performance_diagnostics(text):
    """Locate missing delivery or concurrent text in the shot where speech starts.

    A name may be an object rather than the actor, and a held reaction may
    extend across several lines. Off-screen dialogue can play over a listener,
    an object or an empty room. Only a reviewer can assess the intended image.
    """
    speech_rows, actions = [], []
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

    findings = []
    for shot, line, speech, window, position in speech_rows:
        location = dict(shot=shot, line=line, speaker=speech["speaker"], time=window)
        concurrent = [body for s, (start, end), body in actions
                      if window and s == shot and start < window[1] and end > window[0]]
        if position == "画外":
            if window and not concurrent:
                findings.append(dict(code="offscreen_dialogue_visual_context_requires_review", **location))
            continue
        if speech["delivery"].strip() == "画内":
            findings.append(dict(code="delivery_only_position_requires_review", **location))
        if window and not any(speech["speaker"] in body for body in concurrent):
            findings.append(dict(code="speaker_action_window_requires_review", **location))
    return findings


def performance_changes(before, after):
    """Separate non-blocking text changes from locked speaker, words and timing."""
    def tracks(text):
        tasks = dict(sections_of(text)).get("角色表演任务", "")
        result = {"delivery": [], "timeline_context": [], "acting_tasks": tasks.strip().splitlines()}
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
