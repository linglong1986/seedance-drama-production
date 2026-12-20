"""Write prompts in episode and playback order. List independent video candidates without submitting them."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import direct_pipeline as direct
import direct_runtime as runtime
from clip_continuity import require_joins, state_joins, validate
from clip_framing import edge_sizes, require_size_change, size_errors
from episode_rhythm import episode_id_for_clip, read_plan
from scene_plan import require, verify_projection
from seam_gate import manifest_gate, scene_frontier
from take_binding import CANVAS_STATES
import series_plan


def writer_usage(results):
    """This run's returned creation receipts only. Never add cached input twice."""
    usage = {}
    for row in results:
        for task in row.pop("_writer_receipts", []):
            episode = episode_id_for_clip(row["clip_id"])
            totals = usage.setdefault(episode, dict(receipts=0, input_tokens=0, cached_input_tokens=0, output_tokens=0))
            totals["receipts"] += 1
            turns = task.get("tokens")
            for field in ("input_tokens", "cached_input_tokens", "output_tokens"):
                if (not isinstance(turns, list) or not turns or totals[field] == "OPEN"
                        or not all(isinstance(t, dict) and type(t.get(field)) is int for t in turns)):
                    totals[field] = "OPEN"
                else:
                    totals[field] += sum(t[field] for t in turns)
    return usage


def run_batch(registry, paths, *, codex="codex", timeout=900, scene_size=2):
    """Only the named complete episodes. Episode order follows first mention, never filenames."""
    require(type(scene_size) is int and 1 <= scene_size <= 4, "invalid_scene_size")
    group_ids, scene_files, manifest_paths = {}, {}, {}
    episodes, plans, scene_versions = {}, {}, {}
    for path in paths:
        data = direct.load(path)
        clip = data["clip_id"]
        direct.validate_manifest(data)
        plan = read_plan(path, data)
        require(plan and plan["scope"] == "episode" and plan["edit"] == "whole_clips",
                "batch_requires_whole_episode:" + clip)
        episode = plan["episode_id"]
        require(plans.setdefault(episode, plan)["sha256"] == plan["sha256"], "inconsistent_episode_beats")
        require(clip not in episodes.setdefault(episode, {}), "duplicate_batch_clip:" + clip)
        require(data.get("delivery") == "model_prompt", "batch_requires_model_prompt:" + clip)
        projection = verify_projection(path, data, plan, scheduling=True)
        require(projection, "batch_requires_scene_plan:" + clip)
        group_id = "scene:" + next(iter(projection))
        proof = next(p for p in data["protected_files"] if p["kind"] == "scene_plan")
        scene = direct.resolve(path.parent, proof["path"])
        require(scene_files.setdefault(group_id, scene) == scene, "split_scene_ledger:" + clip)
        group_ids[clip] = group_id
        manifest_paths[clip] = path
        for member, version in projection.items():
            require(scene_versions.setdefault(member, version) == version, "mixed_scene_versions:" + member)
        validate(data, [runtime.read_bound(path.parent, s) for s in data["source_files"]])
        episodes[episode][clip] = data

    batches = {}
    for episode, group in episodes.items():
        order = plans[episode]["order"]
        require(set(group) == set(order), "batch_missing_clip:" + episode)
        sequence = [group[c] for c in order]
        require_joins(state_joins(sequence))
        groups = {}
        for data in sequence:
            groups.setdefault(group_ids[data["clip_id"]], []).append(data)
        batches.update(groups)

    ordered_paths = [manifest_paths[c] for plan in plans.values() for c in plan["order"]]
    registration = direct.dispatch(SimpleNamespace(
        action="register", registry=registry, manifests=ordered_paths,
        group="scene_batch", batch_groups=group_ids, episode_complete=True))
    # Registration checks frozen and queued clips together, before any writer starts.
    conflicts = registration.get("voice_conflicts", {})
    written = {}
    # Verified scenes are contiguous in the edit. One writer walks each episode in order.
    # Revisit only a deferred handoff whose predecessor became available later in this call.
    todo = list(batches)
    while todo:
        finished = set()
        waiting = {}
        for key in todo:
            members = batches[key]
            episode = episode_id_for_clip(members[0]["clip_id"])
            rows = compile_group(registry, members, plans, codex, timeout, conflicts, scene_size)
            written[key] = rows
            if rows[0]["state"] == "AWAITING_PREVIOUS_EPISODE":
                waiting[key] = episode_id_for_clip(rows[0]["previous"])
            if any(row["state"] == "AWAITING_EXTERNAL_G7" for row in rows):
                finished.add(episode)
        todo = [key for key, previous in waiting.items() if previous in finished]

    export_errors = recheck_exports(registry, written)
    results, scenes = [], []
    for key, rows in written.items():
        results.extend(rows)
        frontier = scene_frontier(scene_files[key], rows, registry)
        scenes.append(dict(group_id=key, clips=[r["clip_id"] for r in rows], **frontier))
    deferred = [r for r in results if r["state"] in {"AWAITING_PREVIOUS_EPISODE", "AWAITING_GROUP_CLIP", *series_plan.WAITING}]
    return dict(clips=results, writer_usage=writer_usage(results), scene_groups=scenes,
                deferred=deferred, episode_export_errors=export_errors,
                canvas_ready=[g["next_clip"] for g in scenes if g["state"] == "READY"],
                pending=[r["clip_id"] for r in results if "prompt" not in r and "draft_prompt" not in r],
                canvas_pending=[r["clip_id"] for r in results if "prompt" not in r],
                production_release=False)


def recheck_exports(registry, written):
    """A frozen clip proves neither successful export nor a valid, current episode ZIP."""
    episodes = {}
    for group in written.values():
        for row in group:
            episodes.setdefault(episode_id_for_clip(row["clip_id"]), []).append(row)
    errors = {}
    for episode, rows in episodes.items():
        failure = next((r for r in rows if r["state"] == "EPISODE_EXPORT_FAILED"), None)
        if failure:
            errors[episode] = failure.get("error", "episode_export_failed")
        elif (not any("episode_package" in r for r in rows)
              and all(r["state"] in {"G7_PENDING", "MODEL_PROMPT_BLOCKED"} for r in rows)):
            try:
                args = SimpleNamespace(registry=registry, episode=episode, clip=None)
                package = runtime.export_episode_review_package(args, None, None, None, None)
                require(package, "episode_not_ready:" + episode)
                rows[-1]["episode_package"] = package["path"]
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
                errors[episode] = str(exc)
        if episode in errors:
            for row in rows:
                row.pop("binding", None)
                if "prompt" in row:
                    row["draft_prompt"] = row.pop("prompt")
                row["canvas_gate"] = dict(state="WAIT", reason="episode_export_failed")
    return errors


def compile_group(registry, members, plans, codex, timeout, conflicts, scene_size):
    """Defer the dependent tail of one scene without stopping subsequent scenes."""
    rows = []
    from scene_writer import SceneWriter
    writer = SceneWriter(members, conflicts, scene_size) if scene_size > 1 else None
    blocked_by = None
    for data in members:
        clip = data["clip_id"]
        if clip in conflicts:
            blocked_by = clip
            row = dict(clip_id=clip, revision=data.get("revision", "legacy"),
                       state="BLOCKED", error=conflicts[clip])
        elif blocked_by:
            row = dict(clip_id=clip, revision=data.get("revision", "legacy"),
                       state="AWAITING_GROUP_CLIP", previous=blocked_by, reason="upstream_prompt_pending")
        else:
            try:
                plan = plans[episode_id_for_clip(clip)]
                link = data["continuity"].get("previous_episode")
                if link and (prior := plans.get(episode_id_for_clip(link["clip_id"]))):
                    last = prior["clips"][-1]
                    require(last["clip_id"] == link["clip_id"], "previous_episode_revision_or_order_mismatch")
                    require_size_change(last["clip_id"], clip, last.get("last_size"),
                                        plan["clips"][0].get("first_size"))
                row = compile_clip(registry, data, plan, codex, timeout, writer)
                if row["state"] == "AWAITING_PREVIOUS_EPISODE":
                    row.update(previous=link["clip_id"], previous_revision=link["revision"])
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
                row = dict(clip_id=clip, revision=data.get("revision", "legacy"),
                           state="BLOCKED", error=str(exc))
            if "prompt" not in row and "draft_prompt" not in row:
                blocked_by = clip
        rows.append(row)
    return rows


def compile_clip(registry, data, plan, codex, timeout, writer):
    clip, rev = data["clip_id"], data.get("revision", "legacy")
    with closing(direct.connect(registry)) as db:
        task = dict(direct.get_task(db, clip, rev))
    require(direct.digest(Path(task["manifest"])) == task["source_hash"], "registered_input_changed")
    row = dict(clip_id=clip, revision=rev, state=task["state"])
    if task["state"] == "QUEUED" or task["state"] in series_plan.WAITING:
        outcome = runtime.run_direct(SimpleNamespace(registry=registry, clip=clip, revision=rev,
                                                    parallel=1, timeout=timeout, codex=codex), scene_writer=writer)
        if outcome.get("state") in series_plan.WAITING:
            return {**{k: v for k, v in outcome.items() if k not in ("model_tasks", "creation_rules")},
                    "_writer_receipts": outcome.get("model_tasks", [])}
        row["_writer_receipts"] = outcome.get("model_tasks", [])
        if "scene_request" in outcome:
            row["written_together"] = outcome["scene_request"]["clips"]
        if info := outcome.get("creation_rules"):
            row["writer_mode"] = info["mode"]
            if "reason" in info:
                row["mode_reason"] = info["reason"]
        row.update({k: outcome[k] for k in ("state", "reason", "error") if k in outcome})
        if "path" in outcome.get("g7_review_package", {}):
            row["episode_package"] = outcome["g7_review_package"]["path"]
    if row["state"] in {"G7_PENDING", "AWAITING_EPISODE_CLIPS", "AWAITING_EXTERNAL_G7"}:
        if gap := series_plan.preflight(data, Path(task["manifest"]).parent):
            return {**gap, "_writer_receipts": row.get("_writer_receipts", [])}
        directory = runtime.run_directory(registry, clip, rev, frozen_task=task)
        final = direct.resolve(Path(task["manifest"]).parent, data["final"])
        runtime.verified_packet(directory, final, direct.digest(final))
        if any(f["kind"] == "model_prompt" for f in runtime.delivery_files(directory)):
            # Older frozen prompts may only have received an advisory for a changed cut.
            prompt = directory / "model_prompt.txt"
            edges = edge_sizes(data, prompt.read_text(encoding="utf-8-sig"), compact=True)
            issues = list(size_errors(plan, data, edges))
            if issues:
                row.update(state="MODEL_PROMPT_BLOCKED", errors=issues)
            else:
                row["prompt"] = str(prompt)
        else:
            row["state"] = "MODEL_PROMPT_BLOCKED"
            if (directory / "model_check.json").is_file():
                row["errors"] = direct.load(directory / "model_check.json").get("errors", [])
    manifest = Path(task["manifest"])
    row["canvas_gate"] = manifest_gate(manifest, data, registry)
    if "prompt" in row:
        from take_binding import binding
        report = direct.load(directory / "model_check.json")
        if report.get("delivery_state") == "DRAFT" and row["canvas_gate"]["state"] in CANVAS_STATES:
            row["canvas_gate"] = dict(state="WAIT", reason="draft_requires_new_revision")
        elif row["canvas_gate"]["state"] in CANVAS_STATES:
            row["binding"] = binding(manifest, data, prompt)
    if row["canvas_gate"]["state"] not in CANVAS_STATES and "prompt" in row:
        row["draft_prompt"] = row.pop("prompt")
    return row


def brief(result):
    """Keep large bindings, paths and the complete ledger in the local report."""
    pending = set(result["pending"])
    return dict(clips=len(result["clips"]), writer_usage=result["writer_usage"],
                pending=result["pending"], canvas_ready=result["canvas_ready"],
                drafts=sum("draft_prompt" in r for r in result["clips"]),
                episode_export_errors=result["episode_export_errors"],
                exceptions=[{k: r[k] for k in ("clip_id", "state", "error", "errors", "reason", "mode_reason") if k in r}
                            for r in result["clips"] if r.get("error") or r.get("mode_reason")
                            or r["clip_id"] in pending],
                production_release=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--scene-size", type=int, choices=range(1, 5), default=2,
                        help="max adjacent series clips in one new writer context (default 2)")
    parser.add_argument("--report", type=Path, help="save the full result to a new file and print only the summary")
    args = parser.parse_args()
    try:
        if args.report and (args.report.exists() or not args.report.parent.is_dir()):
            raise ValueError("new_report_path_required:" + str(args.report))
        result = run_batch(args.registry, args.manifests, codex=args.codex, timeout=args.timeout, scene_size=args.scene_size)
        if args.report:
            with args.report.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
            print(json.dumps({**brief(result), "report": str(args.report)}, ensure_ascii=False))
            return int(bool(result["pending"] or result["canvas_pending"] or result["episode_export_errors"]))
    except (OSError, KeyError, ValueError, TypeError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["pending"] or result["canvas_pending"] or result["episode_export_errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
