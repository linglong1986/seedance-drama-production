"""Tie an episode's speaking roles to approved voice versions, independent of playback order."""
import math
import re

from g7_validation import _validate_evidence_refs


def valid_interval(span):
    return (isinstance(span, list) and len(span) == 2
            and all(type(v) in (int, float) and math.isfinite(v) for v in span)
            and 0 <= span[0] < span[1])


def source_catalog(sources):
    """Keep the same one-based positions as G7. A roster cannot approve itself."""
    catalog = {}
    for number, item in enumerate(sources, 1):
        if item.get("kind") != "voice_profiles":
            span = item.get("line_range")
            catalog[f"SOURCE-{number:02d}"] = dict(kind="source", allowed_line_range=span,
                                                    line_count=span[1] if span else len(item["content"].splitlines()))
    return catalog


def mixed_voice_maps(data, sources, locks, issues):
    """One uploaded audio object can have several non-overlapping source excerpts."""
    result = {}
    by_id = {lock[0]: speaker for speaker, lock in locks.items()}
    speakers = {line["speaker"] for line in data.get("dialogue", [])}
    for item in data["assets"]:
        if "voice_bindings" not in item:
            continue
        bindings = item["voice_bindings"]
        if (item.get("kind") != "audio" or item.get("owner")
                or not isinstance(bindings, list) or len(bindings) < 2):
            issues.append(dict(code="invalid_mixed_audio", id=item["id"]))
            continue
        catalog = source_catalog(sources)
        spans = {}
        for binding in bindings:
            if not isinstance(binding, dict):
                issues.append(dict(code="invalid_mixed_voice_binding", id=item["id"]))
                continue
            uid = binding.get("character_id")
            resolved = by_id.get(uid) if isinstance(uid, str) else None
            name = binding.get("speaker", resolved)
            span = binding.get("time_range_s")
            if (not isinstance(name, str) or name not in speakers or name in spans
                    or (uid is not None and resolved != name) or not valid_interval(span)):
                issues.append(dict(code="invalid_mixed_voice_binding", id=item["id"]))
                continue
            refs = binding.get("source_refs")
            try:
                if not refs:
                    raise ValueError("missing_source_refs")
                _validate_evidence_refs(refs, catalog, "mixed_voice")
            except ValueError as exc:
                issues.append(dict(code="invalid_mixed_voice_source", id=item["id"], detail=str(exc)))
            spans[name] = span
        ordered = sorted(spans.values())
        if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
            issues.append(dict(code="mixed_voice_reference_overlap", id=item["id"]))
        result[item["id"]] = spans
    return result


def check_mixed_lines(item, expected, text, hits, errors):
    """Require one explicit row per speaker, in the clock of the reference, not the video."""
    seen = set()
    for hit in hits:
        left = text[text.rfind("\n", 0, hit.start()) + 1:hit.start()].strip()
        right = text[hit.end():].partition("\n")[0]
        speaker = re.fullmatch(r"(.+?)(?:音色|声音|音频)(?:参考)?[：:]", left)
        intervals = re.findall(r"(?<![-−－\d.])(\d+(?:\.\d+)?)\s*(?:秒|s)?\s*[-–—~～至到]\s*"
                               r"(\d+(?:\.\d+)?)\s*(?:秒|s)", right)
        if not speaker or speaker[1] not in expected or speaker[1] in seen:
            errors.append(dict(code="asset_wrong_binding", id=item["id"]))
            continue
        seen.add(speaker[1])
        if len(intervals) != 1 or list(map(float, intervals[0])) != expected[speaker[1]]:
            errors.append(dict(code="mixed_voice_interval_changed", id=item["id"], speaker=speaker[1]))
    for missing in sorted(expected.keys() - seen):
        errors.append(dict(code="missing_mixed_voice_binding", id=item["id"], speaker=missing))


def validate_exceptions(manifest, entries, roster, catalog, issues):
    """One speaker still has just one profile per clip. Only the cross-clip baseline varies."""
    approved = {}
    for entry in entries:
        speaker = entry.get("speaker") if isinstance(entry, dict) else None
        row = roster.get(speaker) if isinstance(speaker, str) else None
        if not row or speaker in approved:
            issues.append(dict(code="unknown_or_duplicate_voice_exception"))
            continue
        span = entry.get("time_range_s")
        events = [e for e in manifest["dialogue"] if e["speaker"] == speaker]
        base = entry.get("base_version")
        digest = entry.get("base_sha256")
        refs = entry.get("approval_refs")
        if not (entry.get("status") == "CONFIRMED" and entry.get("clip_id") == manifest["clip_id"]
                and entry.get("character_id") == row["character_id"] and entry.get("version") == row["version"]
                and isinstance(base, str) and base.strip() and base != row["version"]
                and isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest)
                and digest != row["profile_sha256"]
                and isinstance(entry.get("reason"), str) and entry["reason"].strip()
                and valid_interval(span) and span[1] <= manifest["duration_s"] and events
                and all(span[0] <= e["time"][0] < e["time"][1] <= span[1] for e in events)
                and refs):
            issues.append(dict(code="invalid_voice_exception", speaker=speaker))
            continue
        try:
            _validate_evidence_refs(refs, catalog, "voice_exception")
        except ValueError as exc:
            issues.append(dict(code="invalid_voice_approval", speaker=speaker, detail=str(exc)))
            continue
        approved[speaker] = (base, digest)
    return approved


def episode_voice_conflicts(bundles):
    """Compare ID, per-version file hash and baseline. Legacy speakers retain text checks."""
    from direct_dialogue import voice_contract
    from direct_runtime import read_bound
    baseline, versions, names = {}, {}, {}
    conflicts = []
    for bundle in bundles:
        data = bundle["manifest"]
        clip = bundle["clip_id"]
        sources = data.get("source_files", [])
        # Standalone rhythm analysis also accepts timing-only events. DIRECT validates
        # completeness separately before a candidate is frozen.
        dialogue = [e for e in data.get("dialogue", []) if e.get("voice_ref")]
        locks = {}
        if data.get("voice_exceptions") or (dialogue and any(s.get("kind") == "voice_profiles" for s in sources)):
            bound = [read_bound(bundle["manifest_path"].parent, s) for s in sources]
            problems = voice_contract(dialogue, bound, manifest=data, locks=locks)
            conflicts.extend(dict(issue, clip_id=clip) for issue in problems)
        for event in dialogue:
            name, text = event["speaker"], event.get("voice_ref")
            identity, version, base = locks.get(name, (None, (None, None), (None, None)))
            first, original = baseline.setdefault(name, (clip, (identity, base)))
            if original != (identity, base):
                conflicts.append(dict(code="voice_baseline_changed", speaker=name, first_clip=first, clip_id=clip))
            if identity is not None and names.setdefault(identity, name) != name:
                conflicts.append(dict(code="voice_speaker_changed", speaker=name, clip_id=clip))
            key = (name, version[0])
            first, fixed = versions.setdefault(key, (clip, (version[1], text)))
            if fixed != (version[1], text):
                conflicts.append(dict(code="voice_version_changed", speaker=name, first_clip=first,
                                      clip_id=clip, event=event.get("id")))
    return conflicts
