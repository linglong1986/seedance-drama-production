"""Propagate a single approved scene through the cut list before independent DIRECT writing."""
import argparse
import json
import os
from pathlib import Path

import direct_pipeline as direct
from asset_delivery import write_new
import series_plan
from asset_library import fingerprint
from clip_continuity import validate, writer_brief
from clip_framing import scene_sizes
from direct_runtime import read_bound
from episode_rhythm import read_plan
from voice_continuity import episode_voice_conflicts


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def project(scene):
    """The right side of a cut has no second editable copy of the incoming facts."""
    require(isinstance(scene, dict) and set(scene) <= {
                "fixed", "shared_assets", "initial", "in", "clips", "gap_refs", "marks", "cameras"}
            and isinstance(scene.get("initial"), dict) and scene["initial"]
            and isinstance(scene.get("clips"), list) and scene["clips"], "invalid_scene")
    shared = scene.get("shared_assets", [])
    require(isinstance(shared, list) and all(isinstance(x, str) and x.strip() for x in shared)
            and len(shared) == len(set(shared)), "invalid_shared_assets")
    current = dict(scene["initial"])
    gaps = scene.get("gap_refs", {})
    require(isinstance(gaps, dict) and gaps.keys() <= current.keys(), "invalid_scene_gaps")
    retired = set()
    incoming = opening = scene["in"]
    cards = {}
    for row in scene["clips"]:
        require(isinstance(row, dict) and set(row) <= {
                    "clip_id", "changes", "cues", "out", "cut", "retire_assets", "views"}
                and isinstance(row.get("clip_id"), str) and row["clip_id"] not in cards, "invalid_scene_clip")
        obsolete = row.get("retire_assets", [])
        require(isinstance(obsolete, list) and all(isinstance(k, str) and k.strip() for k in obsolete),
                "invalid_retired_assets")
        retired.update(obsolete)
        require(retired.isdisjoint(shared), "retired_asset_still_shared")
        changes = row.get("changes", {})
        require(isinstance(changes, dict) and changes.keys() <= current.keys(), "unknown_scene_entity")
        tracks = {}
        for key, state in current.items():
            track = {"in": state, "out": state}
            if not cards and key in gaps:
                track["gap_ref"] = gaps[key]
            if key in changes:
                steps = changes[key]
                require(isinstance(steps, list) and steps and isinstance(steps[-1], dict), "invalid_changes:" + key)
                track.update(changes=steps, out=steps[-1]["to"])
            tracks[key] = track
        # Different crops may describe different visible subsets of the same physical instant.
        cut = row.get("cut", {"landing": row["out"], "opening": row["out"]})
        require(isinstance(cut, dict) and set(cut) == {"landing", "opening"}, "invalid_scene_cut")
        # New views cite the approved layout and directing notes. Keep the older
        # manifest shape when reopening a project that already supplied cameras.
        views = {}
        for shot, refs in row.get("views", {}).items():
            if isinstance(refs, str) and refs in scene.get("cameras", {}):
                views[shot] = dict(camera=refs, **scene["cameras"][refs])
            else:
                require(isinstance(refs, list) and refs, "invalid_view_sources:" + shot)
                views[shot] = refs
        cards[row["clip_id"]] = {
            "in": incoming, "out": row["out"], "states": tracks, "cues": row.get("cues", []),
            "retired_assets": sorted(retired),
            "views": views,
            **({"marks": scene["marks"]} if "marks" in scene else {}),
            "anchors": dict(fixed=scene["fixed"], first=opening, last=cut["landing"]),
        }
        incoming, opening = row["out"], cut["opening"]
        current = {key: track["out"] for key, track in tracks.items()}
    return cards


def shared_signature(scene, data):
    """Bind subject, version and use. Local upload numbers can legitimately differ."""
    require(not data.get("reference_videos") and all(a.get("kind") != "video" for a in data["assets"]),
            "scene_requires_still_references:" + data["clip_id"])
    pinned = {}
    for key in scene.get("shared_assets", []):
        rows = [a for a in data["assets"] if a["id"] == key]
        require(len(rows) == 1 and rows[0].get("sha256"), f"missing_scene_asset:{data['clip_id']}:{key}")
        pinned[key] = {k: rows[0].get(k) for k in ("sha256", "entity_id", "owner", "reference_role",
                                                  "visual_version", "appearance_variant", "kind")}
    maps = sorted(s["sha256"] for s in data.get("source_files", []) if s.get("kind") == "location_map")
    return fingerprint(dict(assets=pinned, location_maps=maps))


def plan_scene(path, manifests, *, write=False):
    scene = direct.load(path)
    cards = project(scene)
    by_clip = {}
    for manifest in manifests:
        data = direct.load(manifest)
        clip = data["clip_id"]
        require(clip not in by_clip, "duplicate_scene_manifest:" + clip)
        by_clip[clip] = (manifest, data)
    require(by_clip.keys() == cards.keys(), "scene_manifest_coverage")
    deferred = []
    for clip in cards:
        manifest, data = by_clip[clip]
        if gap := series_plan.preflight(data, manifest.parent, scene=scene):
            deferred.append(gap)
    if deferred:
        return dict(deferred=deferred, manifests=[], briefs={}, production_release=False)
    digest = direct.digest(path)
    outputs, briefs, bundles = {}, {}, []
    shared = None
    plan_hash = None
    for clip, card in cards.items():
        manifest, data = by_clip[clip]
        plan = read_plan(manifest, data)
        require(plan and plan["edit"] == "whole_clips", "scene_requires_bound_whole_clips")
        if plan_hash is None:
            plan_hash = plan["sha256"]
            pos = plan["order"].index(clip)
            require(plan["order"][pos:pos + len(cards)] == list(cards), "scene_order_mismatch")
        require(plan["sha256"] == plan_hash, "inconsistent_episode_beats")
        existing = data.setdefault("continuity", {})
        for k, value in card.items():
            require(k not in existing or existing[k] == value, f"scene_conflicts_with_lock:{clip}:{k}")
        existing.update(card)
        # Make the choice explicit only on a new plan. Never reinterpret
        # an existing manifest, revision, or an explicit writer preference.
        if data.get("version") == "v9.9-DIRECT":
            data.setdefault("creation_rule_mode", "series")
        direct.validate_manifest(data)
        sources = [read_bound(manifest.parent, s) for s in data["source_files"]]
        signature = shared_signature(scene, data)
        if shared is None:
            shared = signature
        require(shared == signature, "scene_asset_changed:" + clip)
        validate(data, sources)
        # The entire plan is evidence for G7. Only this clip's projection reaches the writer.
        proof = dict(kind="scene_plan", path=os.path.relpath(path, manifest.parent), sha256=digest, shared_sha256=shared)
        protected = data.setdefault("protected_files", [])
        require(not any(p.get("kind") == "scene_plan" for p in protected), "scene_already_bound")
        protected.append(proof)
        bundles.append(dict(clip_id=clip, manifest_path=manifest, manifest=data))
        output = manifest.with_suffix(".planned.json")
        require(output not in outputs, "duplicate_scene_output")
        if write:
            require(not output.exists() and output.resolve() != direct.resolve(manifest.parent, data["final"]),
                    "new_scene_manifest_required:" + str(output))
        outputs[output] = data
        briefs[clip] = writer_brief(data, plan, sources)
    require(not episode_voice_conflicts(bundles), "inconsistent_scene_voice")
    if write:
        for output, data in outputs.items():
            write_new(output, data)
    return dict(briefs=briefs, manifests=[str(p) for p in outputs] if write else [], production_release=False)


def verify_projection(path, data, plan, *, scheduling=False):
    """Reject edits to a derived state or cue before creating a new prompt."""
    proofs = [p for p in data.get("protected_files", []) if p.get("kind") == "scene_plan"]
    if not proofs:
        return
    require(len(proofs) == 1 and "line_range" not in proofs, "invalid_scene_binding")
    source = read_bound(path.parent, proofs[0])
    scene = json.loads(source["content"])
    cards = project(scene)
    clip = data["clip_id"]
    require(plan and plan["edit"] == "whole_clips" and clip in cards, "scene_binding_mismatch")
    pos = plan["order"].index(clip) - list(cards).index(clip)
    require(pos >= 0 and plan["order"][pos:pos + len(cards)] == list(cards), "scene_order_mismatch")
    scene_sizes(plan, data)
    # Keep the group in playback order while waiting. Registration and claim both
    # block a missing shared ID. Actual writing always verifies the full signature.
    if not (scheduling and series_plan.shared_gap(data, scene)):
        require(shared_signature(scene, data) == proofs[0].get("shared_sha256"), "scene_asset_changed:" + clip)
    require(all(data["continuity"].get(k) == v for k, v in cards[clip].items()),
            "scene_projection_changed:" + clip)
    return {key: (proofs[0]["sha256"], proofs[0]["shared_sha256"]) for key in cards}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--write", action="store_true", help="create new sibling *.planned.json files")
    args = parser.parse_args()
    try:
        report = plan_scene(args.scene, args.manifests, write=args.write)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(report.get("deferred")))
    except (KeyError, OSError, TypeError, ValueError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
