"""Local same-scene dependency check. Never grants approval or contacts a service."""
import argparse
import json
from pathlib import Path
from episode_delivery import read, reviewed
from seam_frame import digest, require, verify, ROLE


def wait(reason, **extra):
    return dict(state="WAIT", reason=reason, **extra)


def check(scene, target, data=None, *, extract=None):
    """Check every edge up to target against the current ordered scene and actual media."""
    order=[r["clip_id"] for r in read(scene)["clips"]]
    require(len(order)==len(set(order)) and target in order,"invalid_scene_order")
    if data is not None:
        require(data["clip_id"]==target, "target_mismatch")
    bound=[a for a in (data or {}).get("assets",[]) if a.get("reference_role")==ROLE]
    ledger=scene.with_suffix(".handoffs.json")
    stop=order.index(target)
    if stop==0:
        require(not bound and not extract,"unexpected_first_frame_reference")
        return dict(state="FIRST")
    if not ledger.is_file():
        return wait("previous_video_and_review_required",previous=order[stop-1])
    log=read(ledger)
    require(log["scene_sha256"]==digest(scene),"scene_changed_review_again")
    base=scene.parent
    prior=None
    for i in range(stop):
        prev,next_id=order[i:i+2]
        rec=log.get("clips",{}).get(prev)
        if not rec or not rec.get("video"):
            return wait("previous_video_required",previous=prev)
        if prior:
            require(rec.get("used_frame_sha256")==prior["sha256"],"stale_chain:"+prev)
        video=base/rec["video"]
        review=read(base/rec["review"])[rec["group"]][prev]
        checked=reviewed(base/rec["scan"],rec["group"],prev,video,review,rec["sha256"])
        if checked["qc"]["subtitle_streams"] or review["burned"]!="NOT_SEEN":
            return wait("subtitle_issue",previous=prev)
        if rec.get("accepted") is not True:
            return wait("continuity_review_required",previous=prev)
        if extract and i==stop-1:
            source, previous=extract
            require(source.samefile(video) and previous==prev,"wrong_extraction_source")
            return dict(state="EXTRACTION_ALLOWED",sha256=rec["sha256"])
        edge=log.get("links",{}).get(next_id)
        if not edge or edge.get("reviewed") is not True:
            return wait("masked_frame_review_required",previous=prev,target=next_id)
        sidecar=base/edge["frame"]
        prior=verify(video,sidecar,prev,next_id)
        require(prior["sha256"]==edge["sha256"],"unreviewed_mask:"+next_id)
    result=dict(state="READY_TO_BIND", previous=prev, target=target,
                frame=str(sidecar.with_suffix(".png")),sha256=prior["sha256"],pts_s=prior["pts_s"])
    if bound:
        a=bound[0]
        require(len(bound)==1 and a.get("sha256")==prior["sha256"] and a.get("asset_type")=="still"
                and a.get("kind")=="scene" and a.get("approval_status")=="APPROVED"
                and a.get("reference") and a.get("mapping_status")=="CONFIRMED","wrong_frame_binding")
        result.update(state="FRAME_BOUND",reference=a["reference"])
    return result


def manifest_gate(path,data):
    proofs=[r for r in data.get("protected_files",[]) if r.get("kind")=="scene_plan"]
    if not proofs:
        if (any(a.get("reference_role")==ROLE for a in data.get("assets",[]))
                or data.get("continuity",{}).get("anchors")):
            return wait("scene_plan_required")
        return dict(state="SCOPE_UNVERIFIED")
    try:
        scene=path.parent/proofs[0]["path"]
        require(len(proofs)==1 and digest(scene)==proofs[0]["sha256"],"scene_binding_changed")
        return check(scene,data["clip_id"],data)
    except (OSError,KeyError,ValueError,TypeError,ImportError,IndexError,AttributeError) as e:
        return wait(str(e))


def scene_frontier(scene, rows):
    """Report at most one new canvas candidate. A submitted take never queues itself again."""
    try:
        ledger = scene.with_suffix(".handoffs.json")
        records = {}
        if ledger.exists():
            log = read(ledger)
            require(log["scene_sha256"] == digest(scene), "scene_changed_review_again")
            records = log["clips"]
        order = [row["clip_id"] for row in rows]
        require(order == [item["clip_id"] for item in read(scene)["clips"]], "scene_order_mismatch")
        require(isinstance(records, dict) and set(records) <= set(order), "invalid_scene_records")
        for i, row in enumerate(rows):
            clip = row["clip_id"]
            gate = row.get("canvas_gate", {})
            expected = "FRAME_BOUND" if i else "FIRST"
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
            if i:
                require(rec.get("used_frame_sha256") == gate["sha256"], "stale_chain:" + clip)
            # The following clip's gate verifies this take. The last take has no successor.
            if i == len(rows) - 1:
                review = read(scene.parent / rec["review"])[rec["group"]][clip]
                reviewed(scene.parent / rec["scan"], rec["group"], clip,
                         scene.parent / rec["video"], review, rec["sha256"])
        return dict(state="COMPLETE", next_clip=None)
    except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
        return wait(str(exc), next_clip=None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene",type=Path)
    p.add_argument("target")
    p.add_argument("--manifest", type=Path)
    a=p.parse_args()
    try:
        data=read(a.manifest) if a.manifest else None
        if data:
            for row in data.get("protected_files",[]):
                if row.get("kind")=="scene_plan":
                    require(row["sha256"]==digest(a.scene),"scene_binding_changed")
        result=check(a.scene,a.target,data)
    except (OSError,KeyError,ValueError,TypeError,ImportError,IndexError,AttributeError) as e:
        result=wait(str(e))
    print(json.dumps(result,ensure_ascii=False))
    return int(result["state"] not in ("FIRST","FRAME_BOUND"))


if __name__=="__main__":
    raise SystemExit(main())
