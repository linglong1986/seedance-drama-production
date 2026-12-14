"""Local asset_index operations for Seedance DIRECT. Does not generate or upload media."""
import argparse
import json
import sys
from tempfile import NamedTemporaryFile
from pathlib import Path

from asset_delivery import bind, write_new
from asset_library import (ACTIVE, MASTER, MODULE, active_ledger, approved, checklist, design_roles, grid_job, impact,
                           inventory, master_stamp, read, require, sha, validate_file)

REF = "references/"
TPL = "templates/"
MATERIALS = {
    "series": ["../references/series-planning.md", TPL + "inventory.json"],
    "character": [REF + "character-design.md", TPL + "headshot.md"],
    "grid-A": [REF + "character-four-grid.md", TPL + "grid-A.json"],
    "grid-B": [REF + "character-four-grid.md", REF + "character-redraw.md", TPL + "grid-B.json"],
    "costume": [REF + "costume-design.md"], "animal": [REF + "animal-character.md"],
    "prop": [REF + "prop-design.md"], "layout": ["../seedance-location-designer/references/stage-contract.md"],
    "plate": [REF + "scene-plate.md", TPL + "scene-plate.md"],
    "overhead": [REF + "location-reference.md", TPL + "top-down.md"],
    "still": [REF + "cinematic-still.md", TPL + "still.md"],
    "material": [REF + "material-lighting.md"], "cleanup": [REF + "negative-prompt-hygiene.md"],
    "qc": [REF + "asset-quality-control.md"], "clip": [], "g7": []
}


def materials_for(task):
    files = MATERIALS[task]
    if task in ("plate", "overhead"):
        files = MATERIALS["layout"] + files
    return {name: (MODULE / name).read_text(encoding="utf-8") for name in files}


def register(project, record, output):
    """Append a version and write a new project snapshot. Never infer approval."""
    require(output.parent.resolve() == project.parent.resolve(), "new_sibling_index_required")
    require(not output.exists() and output.name != ACTIVE, "new_sibling_index_required")
    lock = project.parent / (ACTIVE + ".lock")
    lock.touch(exist_ok=False)
    try:
        return _register(project, record, output)
    finally:
        lock.unlink()


def _register(project, record, output):
    index = read(project)
    row = read(record)
    rows = inventory(index, events=False)
    require(row["id"] not in rows, "immutable_asset_id")
    if row.get("file_path"):
        target = (project.parent / row["file_path"]).resolve()
        require(target.is_relative_to(project.parent.resolve()), "asset_outside_project")
        if row.get("sha256") in (None, ""):
            row["sha256"] = sha(target)
        validate_file(project.parent, row)
    index["assets"].append(row)
    inventory(index, events=False)
    ledger = active_ledger(index, project.parent)
    replace = False
    if row["approval_status"] == "APPROVED":
        if row["asset_type"] == MASTER:
            active = index["entities"][row["entity_id"]].setdefault("masters", {})
            stage = row.get("age_stage", "default")
            uid = row["entity_id"]
            current = ledger["active"].setdefault(uid, {})
            old = active.get(stage)
            if stage in current:
                require(old in rows and current[stage] == master_stamp(rows[old]), "superseded_headshot")
            if old:
                for k in impact(index, [old])["asset_ids"]:
                    if rows[k]["approval_status"] == "APPROVED":
                        rows[k]["approval_status"] = "RETIRED"
                ledger["history"][rows[old]["sha256"]] = uid
            active[stage] = row["id"]
            current[stage] = master_stamp(row)
            ledger["history"].setdefault(row["sha256"], uid)
            index["active_ledger"] = ACTIVE
            replace = True
        approved(index, project.parent, [row["id"]], ledger=ledger)
    if replace:
        # Only a complete, validated snapshot may change the current master.
        with NamedTemporaryFile(dir=project.parent, mode="w", encoding="utf-8", delete=False) as f:
            tmp = Path(f.name)
            json.dump(ledger, f, ensure_ascii=False, indent=2)
        try:
            write_new(output, index)
            try:
                tmp.replace(project.parent / ACTIVE)
            except OSError:
                output.unlink()
                raise
        finally:
            tmp.unlink(missing_ok=True)
    else:
        write_new(output, index)
    return {"registered": row["id"], "approval_status": row["approval_status"], "index": str(output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="op")
    sub.add_parser("roles").add_argument("refs", type=Path)
    sub.add_parser("checks").add_argument("record", type=Path)
    for action in ("register", "audit", "grid", "impact", "bind"):
        cmd = sub.add_parser(action)
        cmd.add_argument("project", type=Path)
        if action == "register":
            cmd.add_argument("record", type=Path)
            cmd.add_argument("output", type=Path)
        if action == "impact":
            cmd.add_argument("changed")
            cmd.add_argument("manifests", type=Path, nargs="*")
        if action == "grid":
            cmd.add_argument("entity")
            cmd.add_argument("variant")
            cmd.add_argument("--mode", choices=["A", "B"])
            cmd.add_argument("--light")
            cmd.add_argument("--age", default="default")
            cmd.add_argument("--side")
        if action == "bind":
            for name in ("manifest", "request", "output"):
                cmd.add_argument(name, type=Path)
    a = parser.parse_args()
    if a.op == "roles":
        return design_roles(read(a.refs))
    if a.op == "checks":
        return {"checks": {k: "OPEN" for k in checklist(read(a.record))}}
    if a.op == "register":
        return register(a.project, a.record, a.output)
    if a.op == "bind":
        return bind(a.project, a.manifest, read(a.request), a.output)
    index = read(a.project)
    if a.op == "impact":
        return impact(index, [a.changed], [read(m) for m in a.manifests])
    if a.op == "grid":
        return grid_job(index, a.project.parent, a.entity, a.mode, age=a.age,
                        variant=a.variant, light=a.light, side=a.side)
    rows = inventory(index)
    ids = [k for k, row in rows.items() if row["approval_status"] == "APPROVED"]
    verified = approved(index, a.project.parent, ids)
    return {"records": len(rows), "verified_records": sorted(verified),
            "other_records": {k: r["approval_status"] for k, r in rows.items() if k not in verified},
            "visual_judgement": "REQUIRES_ACTUAL_REVIEW", "production_release": False}


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (KeyError, TypeError, ValueError, AttributeError, OSError, ImportError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
