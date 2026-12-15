"""Write planned canvas prompts in playback order, with no video calls or automatic retries."""
import argparse
import json
import re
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


def run_batch(registry, paths, *, codex="codex", timeout=900):
    """Only the named complete episodes. Episode order follows first mention, never filenames."""
    episodes, plans, scene_versions = {}, {}, {}
    for path in paths:
        data = direct.load(path)
        clip = data["clip_id"]
        # The frozen G7 package reader accepts E<episode>-<clip> candidates only.
        require(isinstance(clip, str) and re.fullmatch(r"E\d+-\d+", clip), f"batch_requires_E_number:{clip}")
        direct.validate_manifest(data)
        plan = read_plan(path, data)
        require(plan and plan["scope"] == "episode" and plan["edit"] == "whole_clips",
                "batch_requires_whole_episode:" + clip)
        episode = plan["episode_id"]
        require(plans.setdefault(episode, plan)["sha256"] == plan["sha256"], "inconsistent_episode_beats")
        require(clip not in episodes.setdefault(episode, {}), "duplicate_batch_clip:" + clip)
        require(data.get("delivery") == "model_prompt", "batch_requires_model_prompt:" + clip)
        require(any(s.get("kind") == "scene_plan" for s in data.get("protected_files", [])),
                "batch_requires_scene_plan:" + clip)
        for member, version in verify_projection(path, data, plan).items():
            require(scene_versions.setdefault(member, version) == version, "mixed_scene_versions:" + member)
        validate(data, [runtime.read_bound(path.parent, s) for s in data["source_files"]])
        episodes[episode][clip] = data

    ordered = []
    for episode, group in episodes.items():
        order = plans[episode]["order"]
        require(set(group) == set(order), "batch_missing_clip:" + episode)
        sequence = [group[c] for c in order]
        # A chapter number alone never establishes an edit.
        link = sequence[0]["continuity"].get("previous_episode")
        if link and (prior := plans.get(episode_id_for_clip(link["clip_id"]))):
            last = prior["clips"][-1]
            require(last["clip_id"] == link["clip_id"], "previous_episode_revision_or_order_mismatch")
            require_size_change(last["clip_id"], order[0], last.get("last_size"),
                                plans[episode]["clips"][0].get("first_size"))
        require_joins(state_joins(sequence))
        ordered.extend(sequence)

    direct.dispatch(SimpleNamespace(action="register", registry=registry, manifests=paths,
                                    group="scene_batch", episode_complete=True))
    results = []
    for data in ordered:
        clip, rev = data["clip_id"], data.get("revision", "legacy")
        with closing(direct.connect(registry)) as db:
            task = dict(direct.get_task(db, clip, rev))
        row = dict(clip_id=clip, revision=rev, state=task["state"])
        if task["state"] == "QUEUED":
            outcome = runtime.run_direct(SimpleNamespace(registry=registry, clip=clip, revision=rev,
                                                        parallel=1, timeout=timeout, codex=codex))
            row.update({k: outcome[k] for k in ("state", "reason", "error") if k in outcome})
            if "path" in outcome.get("g7_review_package", {}):
                row["episode_package"] = outcome["g7_review_package"]["path"]
        if row["state"] in {"G7_PENDING", "AWAITING_EPISODE_CLIPS", "AWAITING_EXTERNAL_G7"}:
            directory = runtime.run_directory(registry, clip, rev, frozen_task=task)
            final = direct.resolve(Path(task["manifest"]).parent, data["final"])
            runtime.verified_packet(directory, final, direct.digest(final))
            if any(f["kind"] == "model_prompt" for f in runtime.delivery_files(directory)):
                # Older frozen prompts may only have received an advisory for a changed cut.
                prompt = directory / "model_prompt.txt"
                plan = plans[episode_id_for_clip(clip)]
                edges = edge_sizes(data, prompt.read_text(encoding="utf-8-sig"), compact=True)
                issues = list(size_errors(plan, data, edges))
                if issues:
                    row.update(state="MODEL_PROMPT_BLOCKED", errors=issues)
                else:
                    row["prompt"] = str(prompt)
            else:
                row["state"] = "MODEL_PROMPT_BLOCKED"
        from seam_gate import manifest_gate
        row["canvas_gate"] = manifest_gate(Path(task["manifest"]), data)
        if row["canvas_gate"]["state"] not in ("FIRST", "FRAME_BOUND") and "prompt" in row:
            row["draft_prompt"] = row.pop("prompt")
        results.append(row)
    return dict(clips=results, pending=[r["clip_id"] for r in results if "prompt" not in r and "draft_prompt" not in r],
                canvas_pending=[r["clip_id"] for r in results if "prompt" not in r],
                production_release=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    try:
        result = run_batch(args.registry, args.manifests, codex=args.codex, timeout=args.timeout)
    except (OSError, KeyError, ValueError, TypeError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["pending"] or result["canvas_pending"]))


if __name__ == "__main__":
    raise SystemExit(main())
