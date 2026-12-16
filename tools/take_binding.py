"""Match media to the selected, frozen prompt and ordered upload snapshot."""
from contextlib import closing
from pathlib import Path
from seam_frame import digest, require


CANVAS_STATES = frozenset({"FIRST", "FRAME_BOUND"})


def binding(manifest, data, prompt):
    from asset_library import fingerprint
    from series_plan import planning_gap
    if gap := planning_gap(data):
        raise ValueError(gap["reason"])
    return dict(clip_id=data["clip_id"], revision=data.get("revision", "legacy"),
                manifest_sha256=digest(manifest), model_prompt_sha256=digest(prompt),
                assets_sha256=fingerprint(data["assets"]))


def active_manifest(registry, clip):
    import direct_pipeline as direct
    require(registry and Path(registry).is_file(), "active_registry_required")
    with closing(direct.connect(Path(registry))) as db:
        rows = db.execute("SELECT * FROM direct_current_tasks WHERE clip=?", (clip,)).fetchall()
    require(len(rows) == 1, "missing_or_ambiguous_active_clip:" + clip)
    task = dict(rows[0])
    path = Path(task["manifest"])
    require(digest(path) == task["source_hash"], "registered_input_changed:" + clip)
    data = direct.load(path)
    direct.validate_manifest(data)
    for item in data["source_files"] + data.get("protected_files", []):
        require(digest(direct.resolve(path.parent, item["path"])) == item["sha256"],
                "bound_source_changed:" + clip)
    require(data["clip_id"] == clip and data.get("revision", "legacy") == task["revision"],
            "active_clip_mismatch:" + clip)
    return task, path, data


def frozen_take(registry, clip):
    import direct_runtime as runtime
    from asset_delivery import verify
    from direct_pipeline import load, resolve
    task, path, data = active_manifest(registry, clip)
    require(task["state"] == "G7_PENDING", "current_prompt_not_frozen:" + clip)
    # Legacy freezes with no verified scene were once placed under 送模/.
    require(any(p.get("kind") == "scene_plan" for p in data.get("protected_files", [])),
            "scene_plan_required:" + clip)
    verify(data, path.parent)
    directory = runtime.run_directory(Path(registry), clip, task["revision"], frozen_task=task)
    final = resolve(path.parent, data["final"])
    runtime.verified_packet(directory, final, digest(final))
    files = runtime.delivery_files(directory)
    require(any(f["kind"] == "model_prompt" for f in files), "missing_model_prompt:" + clip)
    report = load(directory / "model_check.json")
    require(report.get("delivery_state") != "DRAFT" and data.get("subtitle_policy") == "NONE",
            "draft_or_invalid_policy:" + clip)
    return binding(path, data, directory / "model_prompt.txt")


def verify_take(row, registry=None):
    """Unversioned storyboard media is allowed for QC, never as registered DIRECT evidence."""
    clip = row["id"]
    require(digest(row["manifest_path"]) == row["manifest_sha256"], "changed_manifest_rescan:" + clip)
    if registry or row.get("versioned"):
        require(row.get("registry_path") and row.get("binding"), "submission_binding_required")
    if registry or row.get("registry_path"):
        project = Path(row["registry_path"])
        require(not registry or project.resolve() == Path(registry).resolve(), "wrong_take_registry")
        require(row.get("binding") == frozen_take(project, clip), "stale_take_binding:" + clip)
        require(row["binding"]["manifest_sha256"] == row["manifest_sha256"], "wrong_take_manifest:" + clip)
        if registry is None:
            # Recheck all predecessors during QC and final delivery. During a chain walk
            # the caller already checks them in order, so do not recurse.
            from seam_gate import manifest_gate
            _, path, data = active_manifest(project, clip)
            gate = manifest_gate(path, data, project)
            require(gate["state"] in CANVAS_STATES,
                    "upstream_evidence_required:" + clip)
            return gate
