"""Shot IR structural and semantic checks for Gate 1."""
from __future__ import annotations
import argparse, copy, json, re, sys
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path
from jsonschema import Draft202012Validator
if __package__:
    from .production_limits import MAX_CLIP_SECONDS
else:
    from production_limits import MAX_CLIP_SECONDS

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "shot_ir.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
SAMPLE_BLOCK = "SAMPLE-001"
KNOWN_KEYS = {"ir_version", "project", "source_refs", "story_contract", "facts", "causal_chain", "relationships", "locked_facts", "forbidden_inferences", "characters", "character_id", "identity", "appearance_snapshot", "voice_ref", "assets", "asset_id", "upload_index", "media_type", "source", "uri", "sha256", "reference_role", "use_scope", "exclude_scope", "depicts_prop_id", "scene", "location", "time_state", "anchors", "prop_ref", "description", "initial_blocking", "position", "facing", "environment_state", "prop_state_refs", "shots", "shot_id", "order", "framing", "camera", "movement", "focus", "fov", "depth_of_field", "lighting", "action_refs", "dialogue_refs", "director_intent", "timeline_ref", "actions", "action_id", "executor", "trigger", "target", "strategy", "start_state", "end_state", "prop_state_ref", "right_hand", "process", "physical_constraints", "acting", "scene_direction", "ending_event_ref", "shared_event_ref", "character_tasks", "motive", "goal", "obstacle", "tactics", "observable_behaviors", "micro_expression_cues", "trigger_ref", "behavior", "listener_response_refs", "dialogue_ledger", "dialogue_id", "speaker", "locked_text", "text_encoding", "source_version", "status", "language", "emotion", "screen_position", "audio", "events", "audio_id", "kind", "dialogue_ref", "intent", "music", "mix_intent", "continuity", "in", "out", "characters", "props", "costume", "source_ref", "space", "handoff_to_next_clip", "value", "reason", "model_constraints", "profile_id", "model_family", "model_id", "verified_at", "api_parameters", "ratio", "duration", "resolution", "generate_audio", "notation_profile", "director_locks", "lock_id", "canonical_value", "scope", "clip_ids", "time_range", "strength", "allowed_transformations", "verification_method", "authorized_by", "version", "acceptance", "g6", "evidence_refs", "open_items", "reason_code", "director_acceptance", "external_gates", "gate", "evidence", "g7_pre", "g7_post", "prompt_sha256", "reviewer", "reviewed_at", "findings", "immutable_record", "extensions", "subtitle_policy", "props", "prop_id", "canonical_identity", "initial_state_ref", "timeline", "timeline_id", "target_ref", "target_refs", "time_window_s", "prop_states", "prop_state_id", "canonical_state", "time_event_refs", "id", "statement", "consequence", "characters", "task_type", "model_profile_ref", "project_id", "source_workflow_version", "clip_id", "status", "kind", "locator", "version", "strength", "time_range_s", "clip_policies", "timeline_ref", "authorized_by", "target_refs", "time_event_refs", "dialogue_ref", "source_refs", "state", "N/A", "CONFIRMED", "UNKNOWN", "OPEN", "LOCKED", "NOT_RUN", "PASS", "FAIL", "CONDITIONAL", "REVIEW_REQUIRED"}

_VALIDATION_CACHE = ContextVar("shot_ir_validation_cache", default=None)

@contextmanager
def validation_session():
    token = _VALIDATION_CACHE.set({})
    try:
        yield
    finally:
        _VALIDATION_CACHE.reset(token)

def _source_stamp(data):
    import hashlib
    stamps = []
    for source in data.get("source_refs", []) if isinstance(data, dict) else []:
        locator = source.get("locator") if isinstance(source, dict) else None
        if not locator:
            continue
        path = (ROOT / locator).resolve()
        try:
            stamps.append((str(path), hashlib.sha256(path.read_bytes()).hexdigest()))
        except OSError:
            stamps.append((str(path), None, None))
    return tuple(stamps)

def normalize_v012(data: dict) -> dict:
    """Copy and normalize an immutable v0.1.2 example into Gate 1 v1.0 form."""
    value = copy.deepcopy(data)
    value["ir_version"] = "1.0"
    for index, relationship in enumerate(value.get("story_contract", {}).get("relationships", []), 1):
        relationship.setdefault("id", f"legacy-relationship-{index}")
    for event in value.get("timeline", {}).get("events", []):
        if "target_refs" not in event and "target_ref" in event:
            event["target_refs"] = [event.pop("target_ref")]
    events = value.get("timeline", {}).get("events", [])
    dialogue_times = {event["target_refs"][0]: event["timeline_id"] for event in events if event.get("kind") == "dialogue"}
    # Dialogue audio inherits the dialogue event and does not create a duplicate time fact.
    audio_by_id = {item["audio_id"]: item for item in value.get("audio", {}).get("events", [])}
    for event in list(events):
        if event.get("kind") == "audio" and event.get("target_refs", [""])[0] in audio_by_id:
            audio = audio_by_id[event["target_refs"][0]]
            if audio.get("dialogue_ref"):
                dialogue_id = audio["dialogue_ref"]
                audio["timeline_ref"] = dialogue_times.get(dialogue_id, audio.get("timeline_ref"))
                dialogue_event = next((row for row in events if row.get("timeline_id") == audio["timeline_ref"]), None)
                if dialogue_event and audio["audio_id"] not in dialogue_event["target_refs"]:
                    dialogue_event["target_refs"].append(audio["audio_id"])
                events.remove(event)
    for prop in value.get("props", []):
        prop.pop("initial_state_ref", None)
    for lock in value.get("director_locks", []):
        scope = lock.get("scope", {})
        old = scope.pop("time_range", None)
        if old:
            scope["time_event_refs"] = [old] if isinstance(old, str) else []
        scope.setdefault("time_event_refs", [])
    known_sources = {item["id"] for item in value.get("source_refs", [])}
    referenced_sources = {ref for row in _walk(value) if isinstance(row, dict) for ref in row.get("source_refs", []) if isinstance(ref, str)}
    for source_id in sorted(referenced_sources - known_sources):
        value["source_refs"].append({"id": source_id, "kind": "legacy_external_reference", "locator": source_id, "version": "unresolved-v0.1.2-reference", "sha256": None, "status": "OPEN"})
    return value

def _unique(items, key, namespace, errors):
    seen = set()
    for item in items:
        value = item.get(key)
        if value in seen: errors.append(f"duplicate_id:{namespace}:{value}")
        seen.add(value)


def digest(value):
    import hashlib
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def resolve_pointer(data, pointer):
    value = data
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def is_design_sample(data):
    return (data["project"]["status"] == "DESIGN_SAMPLE_ONLY"
            or data["project"]["project_id"] == "sample-short-drama"
            or any(row["kind"] == "illustrative_synthetic_example" or row["id"].startswith("sample:") for row in data["source_refs"])
            or any(row.get("data", {}).get("purpose") == "DESIGN_SAMPLE_ONLY" for row in data["extensions"].values()))


def source_approved(source):
    authorizer = source.get("authorized_by", {})
    return (source.get("status") == "CONFIRMED" and source.get("sha256") is not None
            and authorizer.get("status") == "CONFIRMED" and isinstance(authorizer.get("value"), str) and bool(authorizer["value"]))


def approved_path(data, pointer, source_ids=None):
    """Approval binds a value hash at a specific JSON pointer, never mere source existence."""
    try:
        for end in range(2, len(pointer.split("/")) + 1):
            parent_path = "/".join(pointer.split("/")[:end])
            parent = resolve_pointer(data, parent_path)
            if parent_path != "/project" and isinstance(parent, dict) and "status" in parent:
                if parent["status"] not in ("CONFIRMED", "LOCKED"):
                    return False
    except (KeyError, TypeError, ValueError, IndexError):
        return False
    for source in data["source_refs"]:
        if source_ids is not None and source["id"] not in source_ids:
            continue
        if not source_approved(source):
            continue
        for path, expected in source.get("approved_facts", {}).items():
            if pointer == path or pointer.startswith(path + "/"):
                try:
                    if digest(resolve_pointer(data, path)) == expected:
                        return True
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
    return False


def validate(data: dict, production_entry: bool = False) -> dict:
    cache = _VALIDATION_CACHE.get()
    if cache is None:
        return _validate(data, production_entry)
    try:
        key = (digest(data), bool(production_entry), digest(SCHEMA), _source_stamp(data))
    except (ValueError, TypeError, AttributeError, OSError):
        return _validate(data, production_entry)
    if key not in cache:
        cache[key] = _validate(data, production_entry)
    return copy.deepcopy(cache[key])

def _validate(data: dict, production_entry: bool = False) -> dict:
    structural = [f"{e.json_path}: {e.message}" for e in Draft202012Validator(SCHEMA).iter_errors(data)]
    try:
        json.dumps(data, allow_nan=False)
    except (ValueError, TypeError):
        structural.append("Non-finite number or non-JSON value")
    # Semantic code may rely on all declared shapes only after structural success.
    if structural:
        return {"valid": False, "structural_errors": structural, "semantic_errors": [], "human_review": []}
    semantic = []
    handoff_review = ["Independent director semantic review is required before production release."]
    review = []
    tables = {
        "source_refs": (data["source_refs"], "id"), "characters": (data["characters"], "character_id"),
        "assets": (data["assets"], "asset_id"), "shots": (data["shots"], "shot_id"),
        "actions": (data["actions"], "action_id"), "dialogue_ledger": (data["dialogue_ledger"], "dialogue_id"),
        "props": (data["props"], "prop_id"), "prop_states": (data["prop_states"], "prop_state_id"),
        "timeline.events": (data["timeline"]["events"], "timeline_id"),
        "audio.events": (data["audio"]["events"], "audio_id"), "director_locks": (data["director_locks"], "lock_id"),
        "story.facts": (data["story_contract"]["facts"], "id"),
        "story.causal_chain": (data["story_contract"]["causal_chain"], "id"),
        "story.relationships": (data["story_contract"]["relationships"], "id"),
    }
    maps = {}
    for namespace, (rows, key) in tables.items():
        maps[namespace] = {row[key]: row for row in rows}
        if len(maps[namespace]) != len(rows):
            semantic.append(f"duplicate_id:{namespace}")
    all_ids = [key for table in maps.values() for key in table]
    if len(all_ids) != len(set(all_ids)):
        semantic.append("ambiguous_cross_namespace_id")
    sources, characters, assets, shots, actions, dialogue, props, states, events, audio = [maps[key] for key in
        ("source_refs", "characters", "assets", "shots", "actions", "dialogue_ledger", "props", "prop_states", "timeline.events", "audio.events")]
    from fov_validator import classify_shot
    for shot_id, shot in shots.items():
        classification = classify_shot(shot)
        if classification["status"] == "FAIL":
            semantic.append(f"invalid_fov_design:{shot_id}:{classification['reason']}")
        elif classification["status"] == "REVIEW_REQUIRED":
            # Complete designs are handed off for independent review. Missing facts still block compilation.
            target = handoff_review if classification["reason"] == "independent_g7_semantic_review_required" else review
            target.append(f"FOV semantic review required:{shot_id}:{classification['mode']}")
    for row in _walk(data):
        if isinstance(row, dict):
            for ref in row.get("source_refs", []) if isinstance(row.get("source_refs"), list) else []:
                if not isinstance(ref, str):
                    continue
                if ref not in sources:
                    semantic.append(f"dangling_source_ref:{ref}")
            if isinstance(row.get("source_ref"), str) and row["source_ref"] not in sources:
                semantic.append(f"dangling_source_ref:{row['source_ref']}")
            ref = row.get("timeline_ref")
            if isinstance(ref, str) and ref not in events:
                semantic.append(f"dangling_timeline_ref:{ref}")
    groups = {"shot": shots, "action": actions, "dialogue": dialogue, "audio": audio}
    expected = {key: set() for key in events}
    for kind, table in groups.items():
        for key, row in table.items():
            ref = row["timeline_ref"]
            event = events.get(ref)
            expected_kind = "dialogue" if kind == "audio" and row["kind"] == "dialogue" else kind
            if event:
                expected[ref].add(key)
                if event["kind"] != expected_kind:
                    semantic.append(f"timeline_kind_mismatch:{key}")
    for key, event in events.items():
        lo, hi = event["time_window_s"]
        if hi <= lo:
            semantic.append(f"invalid_time_window:{key}")
        valid_targets = set(groups[event["kind"]])
        if event["kind"] == "dialogue":
            valid_targets |= {key for key, row in audio.items() if row["kind"] == "dialogue"}
        for ref in event["target_refs"]:
            if ref not in valid_targets:
                semantic.append(f"invalid_timeline_target:{key}:{ref}")
        if set(event["target_refs"]) != expected[key]:
            semantic.append(f"timeline_bidirectional_mismatch:{key}")
        primary = [target for target in event["target_refs"] if target in groups[event["kind"]]]
        if len(primary) != 1:
            semantic.append(f"timeline_primary_target_count:{key}")
    for key, row in audio.items():
        if row["kind"] == "dialogue":
            line = dialogue.get(row["dialogue_ref"])
            if not line:
                semantic.append(f"audio_dialogue_missing:{key}")
            elif row["timeline_ref"] != line["timeline_ref"]:
                semantic.append(f"dialogue_audio_time_mismatch:{key}")
    for key in dialogue:
        if sum(row.get("dialogue_ref") == key for row in audio.values()) != 1:
            semantic.append(f"dialogue_audio_realization_count:{key}")

    def window(row):
        event = events.get(row["timeline_ref"])
        return event["time_window_s"] if event else None

    ordered = sorted(shots.values(), key=lambda row: row["order"])
    if [row["order"] for row in ordered] != list(range(1, len(ordered) + 1)):
        semantic.append("shot_order_not_contiguous")
    previous_end = 0
    for shot in ordered:
        span = window(shot)
        if span:
            if span[0] < previous_end:
                semantic.append(f"shot_time_overlap:{shot['shot_id']}")
            if span[0] > previous_end:
                semantic.append(f"shot_time_gap:{shot['shot_id']}")
            previous_end = span[1]
        for field, table in (("action_refs", actions), ("dialogue_refs", dialogue)):
            for ref in shot[field]:
                if ref not in table:
                    label = "action" if field == "action_refs" else "dialogue"
                    semantic.append(f"shot_{label}_ref_missing:{shot['shot_id']}:{ref}")
                elif span and window(table[ref]):
                    inner = window(table[ref])
                    if inner[1] <= span[0] or inner[0] >= span[1]:
                        semantic.append(f"shot_member_outside_time:{shot['shot_id']}:{ref}")
    duration = data["model_constraints"].get("api_parameters", {}).get("duration", {}).get("value")
    if production_entry:
        if previous_end > MAX_CLIP_SECONDS or (isinstance(duration, (int, float)) and duration > MAX_CLIP_SECONDS):
            semantic.append(f"clip_duration_exceeds_{MAX_CLIP_SECONDS}s")
        if data["clip_policies"]["subtitle_policy"].get("value") != "NONE":
            semantic.append("subtitle_policy_must_be_NONE")
    if isinstance(duration, (int, float)) and not isinstance(duration, bool) and previous_end != duration:
        semantic.append("shot_duration_coverage_mismatch")
    for kind, table, field in (("action", actions, "action_refs"), ("dialogue", dialogue, "dialogue_refs")):
        for key, row in table.items():
            inner = window(row)
            spans = [window(shot) for shot in ordered if key in shot[field] and window(shot)]
            if not spans:
                semantic.append(f"orphan_shot_member:{key}")
            elif inner and (inner[0] < min(span[0] for span in spans) or inner[1] > max(span[1] for span in spans)):
                semantic.append(f"member_time_outside_owner_shots:{key}")
            # A dialogue crossing a cut is legal when both intersected shots reference it.
            if inner:
                for shot in ordered:
                    span = window(shot)
                    if span and max(inner[0], span[0]) < min(inner[1], span[1]) and key not in shot[field]:
                        semantic.append(f"crosscut_member_reference_missing:{shot['shot_id']}:{key}")
    for key, row in audio.items():
        span = window(row)
        if span and (span[0] < 0 or span[1] > previous_end):
            semantic.append(f"audio_outside_clip:{key}")
    for row in assets.values():
        if row.get("depicts_prop_id") and row["depicts_prop_id"] not in props:
            semantic.append(f"asset_prop_missing:{row['asset_id']}")
    for row in data["scene"].get("initial_blocking", []):
        if row["character_id"] not in characters:
            semantic.append(f"scene_character_missing:{row['character_id']}")
    for row in data["scene"].get("anchors", []):
        if isinstance(row, dict) and row["prop_ref"] not in props:
            semantic.append(f"scene_prop_missing:{row['prop_ref']}")
    for media in {row["media_type"] for row in assets.values()}:
        indices = [row["upload_index"] for row in data["assets"] if row["media_type"] == media]
        if len(indices) != len(set(indices)):
            semantic.append("duplicate_upload_index:assets")
        if indices != list(range(1, len(indices) + 1)):
            semantic.append(f"asset_upload_order_invalid:{media}")
    for key, state in states.items():
        if state["prop_id"] not in props:
            semantic.append(f"state_owner_missing_prop:{key}")
    for ref in _state_refs(data):
        if ref not in states:
            semantic.append(f"dangling_prop_state_ref:{ref}")
    for side in ("in", "out"):
        for prop, ref in data["continuity"][side]["props"].items():
            if prop not in props:
                semantic.append(f"continuity_unknown_prop:{side}:{prop}")
            if ref in states and states[ref]["prop_id"] != prop:
                semantic.append(f"continuity_prop_owner_mismatch:{side}:{prop}")
        if set(data["continuity"][side]["props"]) != set(props):
            semantic.append(f"continuity_props_incomplete:{side}")
        for character in data["continuity"][side].get("characters", {}):
            if character not in characters:
                semantic.append(f"continuity_character_missing:{character}")
    for ref in data["scene"].get("prop_state_refs", []):
        if ref in states and data["continuity"]["in"]["props"].get(states[ref]["prop_id"]) != ref:
            semantic.append(f"scene_initial_state_mismatch:{ref}")
    for key, row in actions.items():
        if row["executor"] not in characters:
            semantic.append(f"action_executor_missing:{key}:{row['executor']}")
        if row["target"] not in props:
            semantic.append(f"action_target_missing_prop:{key}:{row['target']}")
        for side in ("start_state", "end_state"):
            ref = row[side]["prop_state_ref"]
            if ref in states and states[ref]["prop_id"] != row["target"]:
                semantic.append(f"action_prop_state_owner_mismatch:{key}:{ref}")
    for prop in props:
        chain = sorted((row for row in actions.values() if row["target"] == prop and window(row)), key=lambda row: window(row)[0])
        current = data["continuity"]["in"]["props"].get(prop)
        last_end = -1
        for row in chain:
            if window(row)[0] < last_end:
                review.append(f"parallel_same_prop_requires_review:{prop}:{row['action_id']}")
            elif row["start_state"]["prop_state_ref"] != current:
                semantic.append(f"prop_state_chain_broken:{row['action_id']}")
            current = row["end_state"]["prop_state_ref"]
            last_end = window(row)[1]
        if current != data["continuity"]["out"]["props"].get(prop):
            semantic.append(f"prop_final_state_mismatch:{prop}")
    story_ids = set(maps["story.facts"]) | set(maps["story.causal_chain"]) | set(maps["story.relationships"])
    for row in maps["story.relationships"].values():
        for ref in row.get("characters", []):
            if ref not in characters:
                semantic.append(f"relationship_character_missing:{ref}")
    for field in ("ending_event_ref", "shared_event_ref"):
        ref = data["acting"].get(field)
        if ref and ref not in set(actions) | set(dialogue) | story_ids:
            semantic.append(f"acting_event_missing:{ref}")
    for task in data["acting"].get("character_tasks", []):
        if task["character_id"] not in characters:
            semantic.append(f"acting_character_missing:{task['character_id']}")
        for cue in task.get("micro_expression_cues", []):
            if cue["trigger_ref"] not in set(actions) | set(dialogue) | story_ids:
                semantic.append(f"acting_trigger_missing:{cue['trigger_ref']}")
        for ref in task.get("listener_response_refs", []):
            if ref not in actions:
                semantic.append(f"listener_response_missing:{ref}")
    for key, row in dialogue.items():
        if row["speaker"] not in characters:
            semantic.append(f"dialogue_speaker_missing:{key}")
        for ref in row["listener_response_refs"]:
            if ref not in actions:
                semantic.append(f"listener_response_missing:{ref}")
    for lock in data["director_locks"]:
        if lock["source_ref"] not in sources:
            semantic.append(f"lock_source_missing:{lock['lock_id']}")
        for ref in lock["target_refs"]:
            if ref not in set(all_ids):
                semantic.append(f"lock_target_missing:{lock['lock_id']}:{ref}")
            if lock["kind"] == "prop_state" and ref not in props:
                semantic.append(f"lock_prop_target_not_entity:{lock['lock_id']}")
        for ref in lock["scope"]["time_event_refs"]:
            if ref not in events:
                semantic.append(f"lock_time_ref_missing:{lock['lock_id']}:{ref}")
        if lock["scope"]["clip_ids"] != [data["project"]["clip_id"]]:
            semantic.append(f"lock_clip_scope_mismatch:{lock['lock_id']}")
    for kind, targets in (("dialogue_exact", dialogue), ("prop_state", props)):
        for key in targets:
            if not any(lock["kind"] == kind and key in lock["target_refs"] and lock["strength"] == "ABSOLUTE" and lock["status"] == "LOCKED" for lock in data["director_locks"]):
                semantic.append(f"required_director_lock_missing:{kind}:{key}")
    sample = is_design_sample(data)
    if sample:
        if data["acceptance"]["g6"]["status"] != "FAIL":
            semantic.append("sample_g6_must_fail:SAMPLE-001")
        if production_entry:
            semantic.append("production_block:SAMPLE-001")
    else:
        # Bind approved sections to the frozen source contract and its real file bytes.
        import hashlib
        for source in data["source_refs"]:
            if not source_approved(source):
                semantic.append(f"source_not_authorized:{source['id']}")
                continue
            try:
                source_path = (ROOT / source["locator"]).resolve()
                source_path.relative_to(ROOT.resolve())
                raw = source_path.read_bytes()
                contract = json.loads(raw)
                if not isinstance(contract, dict):
                    raise ValueError("Source evidence must be a contract object")
                if hashlib.sha256(raw).hexdigest() != source["sha256"] or contract.get("approved_facts") != source.get("approved_facts") or contract.get("authorized_by") != source["authorized_by"]["value"]:
                    semantic.append(f"source_contract_mismatch:{source['id']}")
                if contract.get("purpose") == "TEST_ONLY" and data["project"]["status"] != "TEST_ONLY":
                    semantic.append("test_provenance_cannot_be_production")
            except (OSError, ValueError, TypeError, KeyError):
                semantic.append(f"source_evidence_unverified:{source['id']}")
        for section in ("project", "story_contract", "characters", "assets", "scene", "shots", "actions", "acting", "dialogue_ledger", "audio", "continuity", "props", "prop_states", "timeline", "clip_policies", "model_constraints", "director_locks") + (("voice_bindings",) if "voice_bindings" in data else ()):
            if not approved_path(data, "/" + section):
                semantic.append(f"fact_not_approved:/{section}")
        for index, lock in enumerate(data["director_locks"]):
            auth = lock["authorized_by"]
            if auth["status"] != "CONFIRMED" or not auth["value"]:
                semantic.append(f"lock_authorization_missing:{lock['lock_id']}")
    _voice_binding_integrity(data, semantic, review)
    if production_entry:
        if data["project"]["status"] != "READY":
            semantic.append("production_project_not_ready")
        if data["acceptance"]["g6"]["status"] != "PASS":
            semantic.append("production_g6_not_pass")
            if data["acceptance"]["g6"]["status"] == "FAIL":
                semantic.append("g6_fail_blocks_compile")
        if review:
            semantic.append("unresolved_semantic_review")
    _dialogue_integrity(data, semantic)
    return {"valid": not semantic, "structural_errors": [], "semantic_errors": sorted(set(semantic)), "human_review": handoff_review + review,
            "production_release": False}

def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values(): yield from _walk(child)
    elif isinstance(value, list):
        for child in value: yield from _walk(child)

def _walk_paths(value, path=""):
    if isinstance(value, dict):
        yield path, value
        for key, child in value.items(): yield from _walk_paths(child, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value): yield from _walk_paths(child, f"{path}[{index}]")

def _state_refs(data):
    refs = []
    refs.extend(data.get("scene", {}).get("prop_state_refs", []))
    for row in data.get("continuity", {}).get("in", {}).get("props", {}).values(): refs.append(row)
    for row in data.get("continuity", {}).get("out", {}).get("props", {}).values(): refs.append(row)
    for action in data.get("actions", []):
        for side in ("start_state", "end_state"):
            ref = action.get(side, {}).get("prop_state_ref")
            if ref: refs.append(ref)
    return refs

def _voice_binding_integrity(data, errors, review):
    """Check declared identities and references without claiming audible similarity."""
    characters = {row['character_id']: row for row in data.get('characters', [])}
    assets = {row['asset_id']: row for row in data.get('assets', [])}
    bindings = data.get('voice_bindings', [])
    by_character = {}
    by_audio = {}
    for row in bindings:
        character = row['character_id']
        if character in by_character:
            errors.append(f'duplicate_voice_binding:{character}')
        by_character[character] = row
        if character not in characters:
            errors.append(f'voice_character_missing:{character}')
            continue
        profile = characters[character].get('voice_ref', {})
        if profile.get('status') == 'CONFIRMED' and profile.get('value') != row['voice_ref']:
            errors.append(f'voice_profile_mismatch:{character}')
        if row['status'] != 'CONFIRMED':
            review.append(f'voice_binding_open:{character}')
        asset_id = row['audio_asset_ref']
        if asset_id is None:
            continue
        asset = assets.get(asset_id)
        if not asset or asset['media_type'] != 'audio':
            errors.append(f'voice_audio_asset_invalid:{character}:{asset_id}')
            continue
        if asset['status'] != 'CONFIRMED':
            review.append(f'voice_audio_asset_open:{character}:{asset_id}')
        span = row.get('time_range_s')
        if span is not None and span[1] <= span[0]:
            errors.append(f'voice_reference_time_invalid:{character}')
        by_audio.setdefault(asset_id, []).append(row)
    for line in data.get('dialogue_ledger', []):
        character = line['speaker']
        binding = by_character.get(character)
        profile = binding['voice_ref'] if binding else characters.get(character, {}).get('voice_ref', {}).get('value')
        voice = line['voice_ref']
        if profile is not None and voice['status'] == 'CONFIRMED' and profile != voice['value']:
            errors.append(f'dialogue_voice_profile_mismatch:{line["dialogue_id"]}')
    for asset_id, rows in by_audio.items():
        if len(rows) < 2:
            continue
        spans = [row.get('time_range_s') for row in rows]
        if any(span is None for span in spans):
            review.append(f'mixed_voice_reference_unsegmented:{asset_id}')
            continue
        ordered = sorted(spans)
        if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
            review.append(f'mixed_voice_reference_overlap:{asset_id}')


def _dialogue_integrity(data, errors):
    for item in data.get("dialogue_ledger", []):
        expected = item.get("locked_text", "").encode("utf-8")
        lock = next((x for x in data.get("director_locks", []) if item.get("dialogue_id") in x.get("target_refs", []) and x.get("kind") == "dialogue_exact"), None)
        if lock and isinstance(lock.get("canonical_value"), str) and lock["canonical_value"].encode("utf-8") != expected:
            errors.append(f"locked_dialogue_byte_mismatch:{item.get('dialogue_id')}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--legacy-v012", action="store_true")
    ap.add_argument("--production-entry", action="store_true")
    ap.add_argument("--output")
    args = ap.parse_args()
    try:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "structural_errors": [f"json_parse:{exc}"], "semantic_errors": [], "human_review": []}, ensure_ascii=False)); return 2
    value = normalize_v012(raw) if args.legacy_v012 else raw
    result = validate(value, args.production_entry)
    if args.output: Path(args.output).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1

if __name__ == "__main__": sys.exit(main())
