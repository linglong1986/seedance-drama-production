"""Select excerpts for creation only. Never change the evidence used for checks or G7."""
from hashlib import sha256


# Inclusive, one-based ranges reviewed against this exact set of six bound texts.
# A new version, path, hash, order or legacy excerpt disables selection until reviewed.
REVIEWED_RULESET = "02ea18d0df6ea8463283fcf3e062618256e9261015a71164ad18f50ed65f0c66"

# Playback review, audio acceptance, operations, external revision and empty-set image generation.
OTHER_STAGES = {
    "director-core": [(45, 46)],
    "seedance-unified": [(67, 68)],
    "project-contract-core": [(21, 24), (29, 30), (34, 39), (46, 47)],
    "location-designer-core": [(93, 123)],
}
# Keep the general sound, subtitle, expression, timing and continuity instructions.
SPEECH = {
    "director-core": [(49, 50), (53, 56)],
    "acting-core": [(15, 16), (19, 30), (45, 46), (55, 56), (61, 62), (69, 70), (81, 84)],
    "seedance-unified": [(51, 52), (57, 58), (61, 62), (69, 70), (79, 80)],
    "project-contract-core": [(42, 43)],
}
# Retain the ban on unbound assets. Do not infer a scene has no props or screens.
MEDIA = {"seedance-unified": [(11, 16), (63, 66)]}


def rule_mode(data):
    mode = data.get("creation_rule_mode", "auto")
    if mode not in ("auto", "full"):
        raise ValueError("invalid_creation_rule_mode")
    return mode


def select_rules(data, rules, ruleset_sha256):
    """Return an independent model view and an audit record for loaded_bindings.json."""
    total = sum(len(row["content"]) for row in rules)
    reason = None
    if rule_mode(data) == "full":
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
    if (not data["assets"] and not data.get("asset_index")
            and all(item.get("kind") in known_text for item in data.get("source_files", []))):
        groups["media"] = MEDIA

    selected, excerpts = [], {}
    for row in rules:
        key = row["id"]
        ranges = sorted(pair for group in groups.values() for pair in group.get(key, ()))
        skip = {i for first, last in ranges for i in range(first, last + 1)}
        lines = row["content"].splitlines(keepends=True)
        body = "".join(line for n, line in enumerate(lines, 1) if n not in skip)
        # Do not put a full-file checksum or local filesystem path on an excerpt.
        selected.append(dict(id=key, content=body))
        excerpts[key] = dict(omitted_lines=ranges, sent_sha256=sha256(body.encode()).hexdigest())
    return selected, dict(mode="auto", omitted_groups=list(groups), source_chars=total,
                          sent_chars=sum(len(row["content"]) for row in selected), excerpts=excerpts)
