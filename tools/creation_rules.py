"""Select excerpts for creation only. Never change the evidence used for checks or G7."""
from hashlib import sha256


# Inclusive, one-based ranges reviewed against this exact set of six bound texts.
# A new version, path, hash, order or legacy excerpt disables selection until reviewed.
REVIEWED_RULESET = "648a48566d5b65639b80ef5956e819077fb4c5bd15ceecb9f9cfe0cb6b03462d"

# Playback review, audio acceptance, operations, external revision and empty-set image generation.
OTHER_STAGES = {
    "director-core": [(47, 48)],
    "seedance-unified": [(67, 68)],
    "project-contract-core": [(21, 24), (29, 30), (34, 39), (46, 47)],
    "location-designer-core": [(93, 123)],
}
# Keep the general sound, subtitle, expression, timing and continuity instructions.
SPEECH = {
    "director-core": [(51, 52), (55, 58)],
    "acting-core": [(17, 18), (21, 32), (47, 48), (57, 58), (63, 64), (71, 72), (83, 86)],
    "seedance-unified": [(51, 52), (57, 58), (61, 62), (69, 70), (79, 80)],
    "project-contract-core": [(42, 43)],
}
# Retain the ban on unbound assets. Do not infer a scene has no props or screens.
MEDIA = {"seedance-unified": [(11, 16), (63, 66)]}


# Additional omissions for the Clip writer, independent of the speech/media switches.
# Keep the camera/acting choices and their limits. Drop upstream planning exercises,
# worked examples, registration instructions and prose already covered at execution.
CLIP_OMISSIONS = {
    "director-core": [(3, 6), (16, 17), (24, 27), (39, 40), (45, 46), (55, 56), (59, 66),
                      (80, 81), (84, 85), (92, 93), (96, 97), (100, 101), (108, 109), (116, 118)],
    "acting-core": [(12, 12), (21, 22), (27, 28), (31, 32), (39, 42), (59, 60),
                    (63, 64), (69, 70), (75, 76), (79, 86)],
    "seedance-unified": [(3, 4), (29, 30), (55, 56), (91, 92)],
    "project-contract-core": [(5, 6), (11, 12), (19, 20), (25, 28), (31, 33),
                              (42, 43), (48, 50)],
    # The exact screen-facing and postproduction paragraphs also occur in seedance-unified.
    "location-designer-core": [(3, 22), (33, 52), (57, 58), (63, 66), (71, 80), (83, 84), (124, 124)],
}
# Only skip set-up instructions when the corresponding whole source is bound.
HANDOFFS = {
    "director_design": {"director-core": [(11, 15)]},
    "location_map": {"location-designer-core": [(25, 28)]},
}
# With no reference inputs there is no original audio to dub or reference frame to check.
NO_MEDIA = {
    "seedance-unified": [(69, 70), (93, 93)],
    "project-contract-core": [(40, 45)],
    "location-designer-core": [(67, 82)],
}

# Opt in only after the director and performance choices have been approved.
# These extra omissions use the same pinned lines as CLIP_OMISSIONS. Keep the
# execution rules for framing, cuts, physical action, listening and speech.
COMPACT_OMISSIONS = {
    # Alternative staging, coverage examples, choreography and lens selection.
    "director-core": [(7, 17), (19, 34), (67, 73), (88, 97), (99, 103)],
    # Rehearsal exercises, voice setup, examples and troubleshooting.
    "acting-core": [(9, 12), (25, 26), (37, 46), (65, 66), (73, 86)],
    # Registration, legacy transcription and map setup.
    "seedance-unified": [(79, 80)],
    "project-contract-core": [(7, 12)],
    "location-designer-core": [(25, 30)],
}
COMPACT_SOURCES = {"locked_script", "episode_beats", "location_map", "director_design"}

# Ordinary, already designed scenes. The runtime supplies the actual locked
# facts and the output format. Keep primary constraints, not teaching examples.
# As for auto, these numbers apply ONLY to REVIEWED_RULESET.
SERIES_LINES = {
    "director-core": {37, 76},
    "acting-core": {49, 67},
    "seedance-unified": {9, 19, 41, 49, 59},
    "natural-language-core": {3, 7},
    "project-contract-core": {3, 17},
    "location-designer-core": {53, 55},
}


def compact_fallback(data, whole):
    """Check structural prerequisites only. A file binding cannot prove artistic approval."""
    if data.get("version") != "v9.9-DIRECT":
        return "legacy_manifest"
    if not COMPACT_SOURCES <= whole or any("line_range" in s for s in data["source_files"]):
        return "incomplete_handoff"
    if data.get("voice_exceptions") or data.get("reference_videos") or any(
            a.get("kind") == "video" or a.get("asset_type") in ("video", "mixed_audio")
            or "voice_bindings" in a for a in data["assets"]):
        return "special_media_or_voice"
    if data.get("continuity", {}).get("previous_episode"):
        return "episode_handoff"
    return None


def omitted_ranges(key, filters):
    """Merge overlaps before recording line numbers so replay never deletes a line twice."""
    merged = []
    for first, last in sorted(pair for group in filters for pair in group.get(key, ())):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(last, merged[-1][1]))
        else:
            merged.append((first, last))
    return merged


def rule_mode(data):
    default = "series" if data.get("version") == "v9.9-DIRECT" else "auto"
    mode = data.get("creation_rule_mode", default)
    if mode not in ("auto", "full", "compact", "series"):
        raise ValueError("invalid_creation_rule_mode")
    return mode


def select_rules(data, rules, ruleset_sha256):
    """Return an independent model view and an audit record for loaded_bindings.json."""
    total = sum(len(row["content"]) for row in rules)
    reason = None
    requested = rule_mode(data)
    if requested == "full":
        reason = "requested"
    elif data.get("rule_refs") or any(row.get("line_range") for row in rules):
        reason = "explicit_rule_refs"
    elif ruleset_sha256 != REVIEWED_RULESET:
        reason = "unreviewed_ruleset"
    elif not all(isinstance(data.get(k), list) for k in ("dialogue", "assets")):
        reason = "unknown_scene_inputs"
    elif not data["dialogue"] and data.get("performance_triggers"):
        reason = "unresolved_speech_triggers"
    if reason:
        return rules, dict(mode="full", reason=reason, omitted_groups=[], source_chars=total, sent_chars=total)

    groups = {"other_stages": OTHER_STAGES}
    if not data["dialogue"]:
        groups["speech"] = SPEECH
    # Bound media lists can also arrive as source files in older projects.
    known_text = {"locked_script", "episode_beats", "location_map", "acting_plan", "director_design", "voice_profiles"}
    if (not data["assets"] and not data.get("asset_index") and not data.get("reference_videos")
            and all(item.get("kind") in known_text for item in data.get("source_files", []))):
        groups["media"] = MEDIA

    whole = {s.get("kind") for s in data.get("source_files", []) if s.get("line_range") is None}
    handoffs = [kind for kind in HANDOFFS if kind in whole]
    mode = "auto"
    if requested in ("compact", "series"):
        reason = compact_fallback(data, whole)
        triggers = data.get("performance_triggers", [])
        if requested == "series" and not reason and (
                data.get("performance_cues") or not isinstance(triggers, list) or any(
                    not isinstance(t, dict) or t.get("source_cue", t.get("cue")) != t.get("cue")
                    for t in triggers)):
            # The user supplied wording specific to the independently authored second text.
            reason = "separate_performance_wording"
        if not reason:
            mode = requested
            if mode == "compact":
                groups["approved_design_examples"] = COMPACT_OMISSIONS
            else:
                groups["series"] = {
                    r["id"]: [(i, i) for i, _ in enumerate(r["content"].splitlines(), 1)
                              if i not in SERIES_LINES[r["id"]]]
                    for r in rules
                }
    filters = [CLIP_OMISSIONS, *groups.values()]
    filters.extend(HANDOFFS[kind] for kind in handoffs)
    if "media" in groups:
        filters.append(NO_MEDIA)
    if "speech" in groups:
        filters.append({"seedance-unified": [(59, 60)]})  # No voice_ref row for silent scenes.

    selected, excerpts = [], {}
    for row in rules:
        key = row["id"]
        ranges = omitted_ranges(key, filters)
        skip = {i for first, last in ranges for i in range(first, last + 1)}
        lines = row["content"].splitlines(keepends=True)
        body = "".join(line for n, line in enumerate(lines, 1) if n not in skip)
        # Do not put a full-file checksum or local filesystem path on an excerpt.
        selected.append(dict(id=key, content=body))
        excerpts[key] = dict(omitted_lines=ranges, sent_sha256=sha256(body.encode()).hexdigest())
    audit = dict(mode=mode, handoffs=handoffs, omitted_groups=list(groups), source_chars=total,
                 sent_chars=sum(len(row["content"]) for row in selected), excerpts=excerpts)
    if reason:
        audit["reason"] = reason
    return selected, audit
