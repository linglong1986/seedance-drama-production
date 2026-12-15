"""Verify the ordered chain of real takes across scene ledgers. Never authorizes submission."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from episode_delivery import read, reviewed
from seam_frame import digest, require, verify, ROLE
from take_binding import CANVAS_STATES, active_manifest


def wait(reason, **extra):
    return dict(state="WAIT", reason=reason, **extra)


def bound_scene(path, data):
    proofs = [r for r in data.get("protected_files", []) if r.get("kind") == "scene_plan"]
    require(len(proofs) == 1, "scene_plan_required")
    scene = (path.parent / proofs[0]["path"]).resolve()
    require(digest(scene) == proofs[0]["sha256"], "scene_binding_changed")
    return scene


def chain(scene, target, registry, data):
    """Use the entry manifest of every scene, even when the requested shot is later."""
    parts, seen = [], set()
    scene = scene.resolve()
    while True:
        order = [r["clip_id"] for r in read(scene)["clips"]]
        require(len(order) == len(set(order)) and target in order and scene not in seen, "invalid_scene_order")
        seen.add(scene)
        parts.append([(scene, clip) for clip in order[:order.index(target) + 1]])
        if registry:
            _, path, entry = active_manifest(registry, order[0])
            require(bound_scene(path, entry) == scene, "wrong_active_scene")
        else:
            entry = data or {}
        link = entry.get("continuity", {}).get("previous_episode")
        if not link:
            break
        require(registry, "previous_episode_registry_required")
        import direct_pipeline as direct
        from series_continuity import check_handoff
        from episode_rhythm import episode_id_for_clip
        with closing(direct.connect(registry)) as db:
            pending = check_handoff(db, registry, episode_id_for_clip(order[0]))
        require(not pending, pending)
        if link.get("break_scene") is True:
            require(link.get("gap_refs"), "scene_break_requires_evidence")
            break
        target = link["clip_id"]
        task, path, prev = active_manifest(registry, target)
        require(task["revision"] == link["revision"], "wrong_previous_revision")
        scene = bound_scene(path, prev)
        require(read(scene)["clips"][-1]["clip_id"] == target, "previous_scene_not_complete")
    return [step for part in reversed(parts) for step in part]


def ledger(scene):
    path = scene.with_suffix(".handoffs.json")
    if not path.is_file():
        return {}
    log = read(path)
    require(log["scene_sha256"] == digest(scene), "scene_changed_review_again")
    return log


def checked_take(scene, clip, rec, registry):
    review = read(scene.parent / rec["review"])[rec["group"]][clip]
    video = scene.parent / rec["video"]
    row = reviewed(scene.parent / rec["scan"], rec["group"], clip, video, review, rec["sha256"],
                   registry=registry)
    require(registry or not row.get("registry_path"), "active_registry_required")
    if registry:
        require(rec.get("binding") == row["binding"], "wrong_submission_binding:" + clip)
        _, path, data = active_manifest(registry, clip)
        require(bound_scene(path, data) == scene, "wrong_active_scene:" + clip)
    return video


def check(scene, target, data=None, *, extract=None, registry=None):
    if data is not None:
        require(data["clip_id"] == target, "target_mismatch")
        if "version" in data or "revision" in data:
            require(registry, "active_registry_required")
    if registry:
        _, path, active = active_manifest(registry, target)
        require(bound_scene(path, active) == scene.resolve(), "wrong_target_scene")
        if data is not None:
            require(active == data, "inactive_target_revision")
        else:
            data = active
    require(not any(g.get("status") == "FAIL" for g in (data or {}).get("external_gates", [])),
            "failed_external_gate")
    bound = [a for a in (data or {}).get("assets", []) if a.get("reference_role") == ROLE]
    steps = chain(scene, target, registry, data)
    if len(steps) == 1:
        require(not bound and not extract, "unexpected_first_frame_reference")
        return dict(state="FIRST")
    prior = None
    logs = {p: ledger(p) for p in dict.fromkeys(p for p, _ in steps)}
    for (origin, prev), (dest, next_id) in zip(steps, steps[1:]):
        rec = logs[origin].get("clips", {}).get(prev)
        if not rec or not rec.get("video"):
            return wait("previous_video_and_review_required", previous=prev)
        if prior:
            require(rec.get("used_frame_sha256") == prior["sha256"], "stale_chain:" + prev)
            if registry:
                _, _, current = active_manifest(registry, prev)
                require([a.get("sha256") for a in current["assets"] if a.get("reference_role") == ROLE]
                        == [prior["sha256"]], "stale_frame_binding:" + prev)
        video = checked_take(origin, prev, rec, registry)
        if rec.get("accepted") is not True:
            return wait("continuity_review_required", previous=prev)
        if extract and next_id == target:
            source, previous = extract
            require(source.samefile(video) and previous == prev, "wrong_extraction_source")
            return dict(state="EXTRACTION_ALLOWED", sha256=rec["sha256"])
        edge = logs[dest].get("links", {}).get(next_id)
        if not edge or edge.get("reviewed") is not True:
            return wait("masked_frame_review_required", previous=prev, target=next_id)
        sidecar = dest.parent / edge["frame"]
        prior = verify(video, sidecar, prev, next_id)
        require(prior["sha256"] == edge["sha256"], "unreviewed_mask:" + next_id)
    result = dict(state="READY_TO_BIND", previous=prev, target=target,
                  frame=str(sidecar.with_suffix(".png")), sha256=prior["sha256"], pts_s=prior["pts_s"])
    if bound:
        a = bound[0]
        require(len(bound) == 1 and a.get("sha256") == prior["sha256"] and a.get("asset_type") == "still"
                and a.get("kind") == "scene" and a.get("approval_status") == "APPROVED"
                and a.get("reference") and a.get("mapping_status") == "CONFIRMED", "wrong_frame_binding")
        result.update(state="FRAME_BOUND", reference=a["reference"])
    return result


def manifest_gate(path, data, registry=None):
    spec = data.get("continuity", {})
    if any(g.get("status") == "FAIL" for g in data.get("external_gates", [])):
        return wait("failed_external_gate")
    if not any(r.get("kind") == "scene_plan" for r in data.get("protected_files", [])):
        if (any(a.get("reference_role") == ROLE for a in data.get("assets", []))
                or spec.get("anchors") or spec.get("previous_episode")):
            return wait("scene_plan_required")
        return dict(state="SCOPE_UNVERIFIED")
    try:
        return check(bound_scene(path, data), data["clip_id"], data, registry=registry)
    except (OSError, KeyError, ValueError, TypeError, ImportError, IndexError, AttributeError, sqlite3.Error) as e:
        return wait(str(e))


def verify_accepted_delivery(registry, clip, sha, gate):
    """The target's own take (including a scene's final take) must have been accepted."""
    _, path, data = active_manifest(registry, clip)
    scene = bound_scene(path, data)
    rec = ledger(scene).get("clips", {}).get(clip)
    require(rec and rec.get("accepted") is True, "continuity_review_required:" + clip)
    require(rec.get("sha256") == sha, "unaccepted_take_version:" + clip)
    checked_take(scene, clip, rec, registry)
    require(gate["state"] in CANVAS_STATES, "upstream_evidence_required:" + clip)
    if gate["state"] == "FRAME_BOUND":
        require(rec.get("used_frame_sha256") == gate["sha256"], "stale_chain:" + clip)


def scene_frontier(scene, rows, registry=None):
    """Report at most one new canvas candidate. A submitted take never queues itself again."""
    try:
        records = ledger(scene).get("clips", {})
        order = [row["clip_id"] for row in rows]
        require(order == [item["clip_id"] for item in read(scene)["clips"]], "scene_order_mismatch")
        require(isinstance(records, dict) and set(records) <= set(order), "invalid_scene_records")
        for i, row in enumerate(rows):
            clip = row["clip_id"]
            gate = row.get("canvas_gate", {})
            expected = "FRAME_BOUND" if i or gate.get("previous") else "FIRST"
            if gate.get("state") != expected:
                return wait(gate.get("reason") or gate.get("state") or row["state"], next_clip=clip)
            if "prompt" not in row:
                return wait(row["state"], next_clip=clip)
            if clip not in records:
                require(records.keys().isdisjoint(order[i+1:]), "out_of_order_scene_record")
                return dict(state="READY", next_clip=clip)
            rec = records[clip]
            if not rec.get("video"):
                return wait("awaiting_video", next_clip=clip)
            if rec.get("accepted") is not True:
                return wait("continuity_review_required", next_clip=clip)
            if expected == "FRAME_BOUND":
                require(rec.get("used_frame_sha256") == gate["sha256"], "stale_chain:" + clip)
            # The following clip's gate verifies this take. The last take has no successor.
            if i == len(rows) - 1:
                checked_take(scene, clip, rec, registry)
        return dict(state="COMPLETE", next_clip=None)
    except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError, sqlite3.Error) as exc:
        return wait(str(exc), next_clip=None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene",type=Path)
    p.add_argument("target")
    p.add_argument("--manifest", type=Path)
    p.add_argument("--registry", type=Path, required=True)
    a=p.parse_args()
    try:
        data=read(a.manifest) if a.manifest else None
        if data:
            for row in data.get("protected_files",[]):
                if row.get("kind")=="scene_plan":
                    require(row["sha256"]==digest(a.scene),"scene_binding_changed")
        result=check(a.scene,a.target,data,registry=a.registry)
    except (OSError,KeyError,ValueError,TypeError,ImportError,IndexError,AttributeError,sqlite3.Error) as e:
        result=wait(str(e))
    print(json.dumps(result,ensure_ascii=False))
    return int(result["state"] not in ("FIRST","FRAME_BOUND"))


if __name__=="__main__":
    raise SystemExit(main())
