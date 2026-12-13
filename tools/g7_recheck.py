"""Recheck DIRECT revisions with only packaged inputs and current, explicit evidence."""
import hashlib
import json
import re
from pathlib import Path

import direct_pipeline as direct
import direct_runtime as runtime
from direct_dialogue import HEADINGS, sections_of


def restore_inputs(base, previous, data, root, prefix, include):
    """Resolve by frozen bytes. Never open a path from the submitted archive on the host."""
    by_hash = {}
    for name in base.namelist():
        if name.startswith("依据/" + previous + "/") and not name.endswith("/"):
            by_hash[hashlib.sha256(base.read(name)).hexdigest()] = name
    items = [*data["source_files"], *data.get("protected_files", [])]
    if data.get("asset_index"):
        items.append(data["asset_index"])
    for n, item in enumerate(items, 1):
        name = by_hash.get(item["sha256"])
        if not name:
            raise ValueError("missing frozen DIRECT input: " + previous)
        suffix = Path(name).suffix.lower()
        if suffix not in (".md", ".json", ".txt", ".csv", ".yaml", ".yml"):
            suffix = ".dat"
        item["path"] = f"input-{n:02d}{suffix}"
        path = root / item["path"]
        path.write_bytes(base.read(name))
        include(path, prefix + path.name, "source", item.get("purpose") or "本轮继承的锁定依据", item["sha256"])

    comparison = data.get("fov_comparison")
    if comparison is not None:
        positions = [(comparison, key) for key in ("shot_ir", "compiler_packet", "design")]
        for key in ("continuity", "versions"):
            series = comparison.get(key, [])
            positions.extend((series, i) for i in range(len(series)))
        for n, (container, key) in enumerate(positions, 1):
            if isinstance(container, dict) and not container.get(key):
                continue
            marker = f"核验/{previous}/FOV/{n:02d}_"
            names = [name for name in base.namelist() if name.startswith(marker)]
            if len(names) != 1:
                raise ValueError("missing frozen FOV input: " + marker)
            target = root / f"{n:02d}_fov.json"
            target.write_bytes(base.read(names[0]))
            container[key] = target.name
            include(target, f"核验/{data['clip_id']}/{data['revision']}/FOV/{target.name}",
                    "fov_evidence", "本轮摄影核验依据", direct.digest(target))


def revision_context(base, row, old, path, sha, args, stage, include):
    clip = row["clip_id"]
    previous = f"{clip}/{row['revision']}"
    manifest = f"依据/{previous}/manifest.json"
    data = json.loads(base.read(manifest)) if manifest in base.namelist() else {}
    if "shots" not in data:
        if any(owner == clip for owner, *_ in getattr(args, "gate_evidence", [])):
            raise ValueError("gate evidence requires a DIRECT manifest: " + previous)
        if [k for k, _ in sections_of(old)] == HEADINGS:
            raise ValueError("complete DIRECT revision requires frozen manifest: " + previous)
        return False  # Pre-DIRECT material has no locked shot or evidence contract.
    if data["clip_id"] != clip or data.get("revision", "legacy") != row["revision"]:
        raise ValueError("DIRECT manifest binding mismatch: " + previous)

    root = stage / clip
    root.mkdir()
    prefix = f"依据/{clip}/{args.revision}/"
    member = f"候选/{clip}/{args.revision}/正式执行词.txt"
    # A different cut must not inherit old media verification, notes or a compact prompt.
    data.update(revision=args.revision, final="candidate.txt", external_evidence=[])
    data.pop("delivery", None)
    data["external_gates"] = [{"id": gate["id"], "status": "OPEN"} for gate in data["external_gates"]]
    restore_inputs(base, previous, data, root, prefix, include)
    candidate = root / data["final"]
    candidate.write_bytes(path.read_bytes())
    if direct.digest(candidate) != sha:
        raise ValueError("revision changed during check: " + clip)
    for owner, identifier, kind, filename in getattr(args, "gate_evidence", []):
        if owner != clip:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
            raise ValueError("invalid evidence identifier: " + identifier)
        source = Path(filename).resolve()
        data["external_evidence"].append(dict(id=identifier, kind=kind, path=str(source), sha256=direct.digest(source)))
    external = runtime.load_external_evidence(root, data["external_evidence"])
    for evidence in external:
        source = Path(evidence["path"])
        name = "evidence-" + evidence["id"] + source.suffix
        include(source, prefix + name, evidence["kind"], "本版门禁证据", evidence["sha256"])
        evidence["path"] = prefix + name
    for item, evidence in zip(data["external_evidence"], external):
        item["path"] = evidence["path"].removeprefix(prefix)

    manifest_path = root / "manifest.json"
    direct.write(manifest_path, data)
    report = direct.check(manifest_path)
    if report["errors"]:
        raise ValueError(f"revision DIRECT check failed: {clip}: {report['errors']}")
    sources = [runtime.read_bound(root, item) for item in data["source_files"]]
    if data.get("asset_index"):
        sources.append(runtime.read_bound(root, data["asset_index"]))
    rules = runtime.rule_plan(data)
    check_path = root / "check.json"
    check_member = f"核验/{clip}/{args.revision}/确定性检查.json"
    report["bindings"] = {Path(k).name: v for k, v in report["bindings"].items()}
    direct.write(check_path, report)
    include(check_path, check_member, "deterministic_check", "修订稿 DIRECT 检查", direct.digest(check_path))
    include(manifest_path, prefix + manifest_path.name, "clip_manifest", "修订稿锁定清单", direct.digest(manifest_path))
    catalog = runtime.build_evidence_catalog(sources, runtime.load_review_contracts(), rules,
                                             candidate, check_path, external)
    for item in catalog:
        if item["kind"] == "source":
            item["path"] = prefix + Path(item["path"]).name
        elif item["kind"] == "candidate":
            item["path"] = member
        elif item["kind"] == "mechanical_result":
            item["path"] = check_member
    context = root / "review_context.json"
    direct.write(context, dict(archive_paths=True, candidate_sha256=sha, shots=data["shots"],
                               rule_bindings=runtime.rule_bindings(rules),
                               ruleset_sha256=report["ruleset_sha256"], evidence_catalog=catalog))
    include(context, prefix + context.name, "review_context", "本轮逐镜与可引用证据目录", direct.digest(context))
    return True
