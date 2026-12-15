"""Project-level checks for one DIRECT registry. No model calls or approval decisions."""
import json
from pathlib import Path
from types import SimpleNamespace

from episode_rhythm import episode_id_for_clip, episode_report


def _voices(row):
    """Resolve exceptions with the same evidence and clocks used inside one episode."""
    import direct_pipeline as direct
    from direct_runtime import read_bound

    path = Path(row["manifest"])
    if direct.digest(path) != row["source_hash"]:
        raise ValueError("registered_input_changed:" + row["clip"])
    data = direct.load(path)
    lines = data.get("dialogue", [])
    if not lines:
        return []
    sources = data["source_files"]
    bound = ([read_bound(path.parent, s) for s in sources]
             if any(s.get("kind") == "voice_profiles" for s in sources) else [])
    locks = {}
    errors = direct.voice_contract(lines, bound, manifest=data, locks=locks)
    if errors:
        raise ValueError("series_voice_source:" + row["clip"] + ":" + json.dumps(errors, ensure_ascii=False))
    result = []
    for name, text in {e["speaker"]: e["voice_ref"] for e in lines}.items():
        uid, (version, digest), (base, base_digest) = locks.get(name, (None, (None, None), (None, None)))
        result.append([name, uid, base, base_digest, version, digest, text])
    return result


def check_series_voices(db, episodes):
    """Return affected local clips and reject incompatible cross-episode registrations."""
    tasks = db.execute("""SELECT t.clip, t.revision, t.manifest, t.source_hash, v.locks
                          FROM direct_current_tasks t LEFT JOIN direct_voice_locks v
                          ON v.clip=t.clip AND v.revision=t.revision AND v.source_hash=t.source_hash
                          WHERE t.state != 'FAILED' ORDER BY t.clip,t.revision""").fetchall()
    if len(tasks) < 2:
        return {}
    # Cache only validated bindings to immutable manifests. Source bytes are still checked
    # before each creation and export. No other episode's screenplay goes into the writer.
    facts, conflicts = {}, {}
    for row in tasks:
        clip = row["clip"]
        episode = episode_id_for_clip(clip)
        if row["locks"] is None:
            voices = _voices(row)
            db.execute("INSERT OR IGNORE INTO direct_voice_locks VALUES (?,?,?,?)",
                       (clip, row["revision"], row["source_hash"], json.dumps(voices, ensure_ascii=False)))
        else:
            voices = json.loads(row["locks"])
        for name, uid, base, base_hash, version, digest, text in voices:
            keys = [("voice_baseline_changed", name, (uid, base, base_hash)),
                    ("voice_version_changed", (uid or name, version), (digest, text))]
            if uid:
                keys.append(("voice_speaker_changed", uid, name))
            for code, key, value in keys:
                facts.setdefault((code, key), {}).setdefault(episode, {}).setdefault(value, []).append(clip)
    for (code, key), by_episode in facts.items():
        for episode in episodes.intersection(by_episode):
            variants = by_episode[episode]
            if len(variants) > 1:
                affected = sorted(c for clips in variants.values() for c in clips)
                detail = f"inconsistent_episode_voice:{code}:{key}:" + ",".join(affected)
                for clip in affected:
                    conflicts.setdefault(clip, []).append(detail)
        if len(by_episode) < 2 or episodes.isdisjoint(by_episode):
            continue
        records = [(value, clips[0]) for group in by_episode.values() for value, clips in group.items()]
        if len({v for v, _ in records}) > 1:
            # Name both clips without copying the actual voice text into the exception.
            for value, clip in records:
                other = next((c for v, c in records if v != value and
                              episode_id_for_clip(c) != episode_id_for_clip(clip)), None)
                if other:
                    raise ValueError(f"inconsistent_series_voice:{code}:{key}:{clip}:{other}")
    return {clip: " | ".join(issues) for clip, issues in conflicts.items()}


def register_handoff(db, data, revision, plan):
    """The opening clip declares the inter-episode handoff for writing and final export."""
    episode = episode_id_for_clip(data["clip_id"])
    link = data.get("continuity", {}).get("previous_episode")
    current = db.execute("""SELECT l.*, t.state FROM direct_episode_links l
                            JOIN direct_tasks t USING(clip,revision) WHERE episode=?""", (episode,)).fetchone()
    if link is None:
        if current and current["clip"] == data["clip_id"] and current["revision"] != revision:
            raise ValueError("revision_missing_episode_handoff")
        return
    if current and current["clip"] != data["clip_id"]:
        raise ValueError("ambiguous_episode_handoff")
    if plan and (plan["order"][0] != data["clip_id"] or plan["scope"] != "episode"):
        raise ValueError("handoff_requires_first_clip")
    if not isinstance(link, dict) or not all(isinstance(link.get(k), str) and link[k].strip()
                                             for k in ("clip_id", "revision")):
        raise ValueError("invalid_previous_episode")
    if type(link.get("break_scene", False)) is not bool or (link.get("break_scene") and not link.get("gap_refs")):
        raise ValueError("scene_break_requires_evidence")
    previous = episode_id_for_clip(link["clip_id"])
    chain = dict(db.execute("SELECT episode, predecessor FROM direct_episode_links"))
    chain[episode] = previous
    seen = set()
    cursor = episode
    while cursor in chain:
        if cursor in seen:
            raise ValueError("cyclic_episode_handoff")
        seen.add(cursor)
        cursor = chain[cursor]
    db.execute("INSERT OR REPLACE INTO direct_episode_links VALUES (?,?,?,?)",
               (episode, data["clip_id"], revision, previous))


def independent_scene(entry_path, entry, writing):
    """Only disjoint, verified scenes in the same edit can be written ahead of the entry."""
    import direct_pipeline as direct
    from episode_rhythm import read_plan
    from scene_plan import verify_projection

    if writing["clip"] == entry["clip_id"]:
        return False
    path = Path(writing["manifest"])
    if direct.digest(path) != writing["source_hash"]:
        raise ValueError("registered_input_changed")
    current = direct.load(path)
    first_plan, plan = read_plan(entry_path, entry), read_plan(path, current)
    if not first_plan or not plan or first_plan["sha256"] != plan["sha256"]:
        return False
    opening = verify_projection(entry_path, entry, first_plan)
    scene = verify_projection(path, current, plan)
    return bool(opening and scene and opening.keys().isdisjoint(scene))


def check_handoff(db, registry, episode, *, writing=None):
    """Only a proven independent writing job can proceed before the episode handoff."""
    import direct_pipeline as direct
    from direct_runtime import _episode_task_bundles

    anchor = db.execute("""SELECT t.*, l.predecessor FROM direct_episode_links l
                           JOIN direct_tasks t USING(clip,revision) WHERE episode=?""", (episode,)).fetchone()
    if not anchor:
        return
    path = Path(anchor["manifest"])
    if direct.digest(path) != anchor["source_hash"]:
        raise ValueError("registered_input_changed")
    data = direct.load(path)
    if writing is not None and independent_scene(path, data, writing):
        return
    link = data["continuity"]["previous_episode"]
    previous = anchor["predecessor"]
    args = SimpleNamespace(registry=registry, episode=previous, clip=link["clip_id"], revision=link["revision"])
    _, bundles, tasks = _episode_task_bundles(args, None, None, None)
    if not bundles or any(t["state"] not in {"G7_PENDING", "FAILED"} for t in tasks):
        return "previous_episode_not_frozen"
    # A failed revision may only be superseded by a frozen candidate of that same clip.
    if {t["clip"] for t in tasks} != {b["clip_id"] for b in bundles}:
        return "previous_episode_incomplete"
    report = episode_report(bundles)
    if report["status"] != "LOCATED" or report.get("scope") != "episode":
        return report.get("reason", "previous_episode_order_open")
    last = next(b for b in bundles if b["clip_id"] == report["order"][-1])
    if (last["clip_id"], last["revision"]) != (link["clip_id"], link["revision"]):
        raise ValueError("previous_episode_revision_or_order_mismatch")
    if any(p.get("kind") == "scene_plan" for p in data.get("protected_files", [])):
        from clip_framing import edge_sizes, require_size_change
        from direct_runtime import delivery_files
        from episode_rhythm import read_plan
        # When continuing a previously frozen episode use the actual copy-ready prompt.
        compact = last["manifest"].get("delivery") == "model_prompt"
        if compact and not any(f["kind"] == "model_prompt" for f in delivery_files(last["directory"])):
            return "previous_episode_prompt_blocked"
        source = last["directory"] / "model_prompt.txt" if compact else last["final_path"]
        ends = edge_sizes(last["manifest"], source.read_text(encoding="utf-8-sig"), compact=compact)
        first = read_plan(path, data)["clips"][0]
        require_size_change(last["clip_id"], data["clip_id"], ends["last"]["size"], first.get("first_size"))
    from clip_continuity import require_joins, state_joins
    joins = state_joins([last["manifest"], data])
    if link.get("gap_refs") or last["manifest"]["continuity"]["out"] != data["continuity"]["in"]:
        from g7_validation import _validate_evidence_refs
        from direct_runtime import read_bound
        from voice_continuity import source_catalog
        refs = link.get("gap_refs")
        if not isinstance(refs, list) or not refs:
            raise ValueError("episode_state_jump_without_evidence")
        sources = [read_bound(path.parent, s) for s in data["source_files"]]
        _validate_evidence_refs(refs, source_catalog(sources), "episode_gap")
    if not link.get("gap_refs"):
        require_joins(joins)
