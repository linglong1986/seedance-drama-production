"""Project-level extension of DIRECT asset_index. No provider calls, no inferred approvals."""
import hashlib
import json
import re
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "seedance-asset-designer"
FORMAT = "seedance-assets/1"
MASTER = "headshot_master"
GRID = "character_grid"
PANEL = "character_panel"
# Entity categories and fixed role of each file at handoff. Only listed roles are exportable.
TYPES = {
    MASTER: ("character", "design"), "design_ref": ("character", "design"),
    GRID: ("character", "character"), PANEL: ("character", "character"),
    "costume": ("character", "character"), "age": ("character", "design"),
    "animal_grid": ("animal", "character"), "animal_view": ("animal", "character"),
    "plate": ("scene", "scene"), "top_down": ("scene", "design"),
    "prop": ("prop", "prop"), "vehicle": ("vehicle", "prop"), "information": ("information", "prop"),
    "still": ("scene", "scene"), "audio": ("character", "audio"), "mixed_audio": ("group", "audio"),
    "video": ("scene", "video"), "state": (None, "design"), "post": (None, "post"),
}
CHECKS = {
    MASTER: ["front_headshot", "identity", "age", "skin_hair", "clear_light", "original_portrait"],
    GRID: ["identity", "age", "skin_hair", "outfit", "accessories", "scale", "natural",
           "order", "crop", "lighting", "single_master_input", "head_out_of_frame",
           "full_shoes", "back_complete", "natural_proportions"],
    PANEL: ["identity", "state", "clean_edges", "no_label"],
    "costume": ["cut", "material", "fit", "accessories", "face_free"],
    "animal_grid": ["anatomy", "markings", "left_right", "surface"],
    "animal_view": ["anatomy", "markings", "left_right", "surface"],
    "plate": ["geometry", "landmarks", "light", "empty", "routes", "focus"],
    "top_down": ["geometry", "routes", "axis", "connections"],
    "still": ["director", "acting", "state", "identity", "outfit", "space", "props"],
    "prop": ["structure", "scale", "surface", "visible_side", "state"],
    "audio": ["speaker", "timbre", "clean"], "mixed_audio": ["speakers", "segments", "clean"],
}
GRIDS = {GRID, "animal_grid"}
MEDIA = {"audio", "mixed_audio", "video"}
ROLES = {
    GRID: {"identity", "appearance"}, PANEL: {"identity", "appearance", "costume"},
    "costume": {"costume"}, "plate": {"space", "light", "space_light"},
    "animal_grid": {"appearance"},
    "animal_view": {"appearance"}, "prop": {"visible_side", "appearance"},
    "vehicle": {"appearance"}, "information": {"visible_side"},
    "still": {"frame", "blocking_light"}, "audio": {"voice"}, "mixed_audio": {"voice"}, "video": {"motion"}
}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    d = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            d.update(chunk)
    return d.hexdigest()


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def strings(seq):
    return isinstance(seq, list) and all(nonempty(s) for s in seq)


def validate_file(base, row):
    key = row["id"]
    require(nonempty(row.get("file_path")), "asset_file_required:" + key)
    path = (base / row["file_path"]).resolve()
    require(path.is_relative_to(base.resolve()) and path.is_file() and path.stat().st_size,
            "asset_file_unavailable:" + key)
    require(sha(path) == row.get("sha256"), "asset_file_hash_changed:" + key)
    if row["asset_type"] in MEDIA:
        from g7_media import verify_media
        verify_media(path, TYPES[row["asset_type"]][1])
    else:
        from PIL import Image
        with Image.open(path) as im:
            require(im.width > 0 and im.height > 0, "asset_image_invalid:" + key)
            im.verify()
        with Image.open(path) as im:
            im.load()
    return path


def contract(mode):
    require(mode in ("A", "B"), "unknown_grid_template")
    return read(MODULE / "templates" / f"grid-{mode}.json")


def grid_spec(mode, light=None, side=None):
    template = contract(mode)
    if mode == "A":
        require(not light and side in (None, "严格90°侧面", "轻微三分之二侧转"), "grid_A_conflict")
        side = side or "严格90°侧面"
    else:
        require(not side and nonempty(light) and re.fullmatch(r"(?:[1-9]\d{2,4}\s*K|(?:暖|冷|中性|自然|日光|正|纯|柔)?白色?|(?:浅|深|淡|明|暖|冷)?(?:红|黄|橙|蓝|紫|绿|青|琥珀|金)色)", light),
                "grid_B_approved_light_color_required")
    return dict(template_id=mode, template_version=template["template_version"],
                layout=template["layout"], panels=[p.format(side=side) for p in template["panels"]],
                studio=template["studio"].format(light=light), body=template["body"],
                finish=template["finish"], avoid=template["avoid"])


def design_roles(refs):
    """Resolve references only into a pre-production responsibility table."""
    owners = {}
    for ref in refs:
        require(nonempty(ref.get("id")) and strings(ref.get("roles")) and ref["roles"], "missing_ref_roles")
        for role in ref["roles"]:
            require(role in {"face", "hair", "headpiece", "body", "costume", "footwear", "accessories",
                             "prop", "material"}, "unknown_reference_role:" + role)
            require(role not in owners, "reference_conflict:" + role)
            owners[role] = ref["id"]
    require(owners.get("face") and len({r["id"] for r in refs}) == len(refs), "unique_face_required")
    if len(refs) > 1:
        head = {"face", "hair", "headpiece"}
        body = {"body", "costume", "footwear", "accessories"}
        require(owners["face"] == refs[0]["id"] and set(refs[0]["roles"]) <= head,
                "first_face_reference_required")
        if len(refs) == 2:
            require(set(refs[1]["roles"]) <= body, "face_costume_separation")
        for ref in refs[1:]:
            roles = set(ref["roles"])
            require(not (roles & head and roles - head), "face_costume_separation")
    return owners


def continuity(events):
    last = {}
    for e in events:
        key = e["entity_id"]
        require(nonempty(e.get("clip_id")) and e.get("in") and e.get("out"), "state_missing:" + key)
        if key in last and last[key] != e["in"]:
            require(nonempty(e.get("gap_ref")), "state_jump:" + key + ":" + e["clip_id"])
        if e["in"] != e["out"]:
            require(nonempty(e.get("change_ref")), "state_change_unexplained:" + key)
        last[key] = e["out"]
    return last


def checklist(row):
    checks = CHECKS.get(row["asset_type"], ["identity", "structure", "state"])
    if row["asset_type"] == "still" and "blocking_light" in row.get("approved_attributes", []):
        require(row["approved_attributes"] == ["blocking_light"], "seam_role_must_be_exclusive")
        checks = ["source_frame", "heads_masked", "position", "hands_props", "light", "no_burned_captions"]
    if row["asset_type"] == GRID and row.get("template_id") == "B":
        checks = checks + ["front_enlarged", "front_below_clavicles", "no_face_or_neck",
                           "neckline_to_shoes", "side_margins", "foot_baseline"]
    return checks + row.get("extra_checks", [])


def qc(row):
    """Validate recorded review evidence. Visual judgements are supplied by the reviewer."""
    key, kind = row["id"], row["asset_type"]
    report = row.get("quality_report") or {}
    require(row.get("approval_status") == "APPROVED" and strings(row.get("approval_refs"))
            and row["approval_refs"], "asset_not_approved:" + key)
    require(report.get("method") == ("MEDIA_REVIEW" if kind in MEDIA else "IMAGE_REVIEW")
            and nonempty(report.get("reviewer")) and report.get("sha256") == row.get("sha256"),
            "missing_actual_review:" + key)
    checks = report.get("checks", {})
    require(set(checklist(row)) <= set(checks) and all(x == "PASS" for x in checks.values()),
            "quality_checks_failed:" + key)
    if kind in ("animal_grid", "animal_view"):
        require(row.get("markings") and report.get("observed_markings") == row["markings"],
                "animal_marking_mirror:" + key)
    if kind in ("plate", "top_down"):
        require(nonempty(row.get("space_version")) and report.get("view_spaces") == [row["space_version"]]
                and report.get("people_counts") == [0], "space_or_people_mismatch:" + key)
    if kind == GRID:
        spec = grid_spec(row["template_id"], row.get("light"), row.get("side"))
        require(row.get("template_version") == spec["template_version"] and
                row.get("spec_sha256") == fingerprint(spec), "template_changed:" + key)
        require(report.get("layout") == spec["layout"] and report.get("studio") == spec["studio"],
                "grid_layout_or_light_mismatch:" + key)


LOOK_CONFLICT = re.compile(
    r"@|<<<|https?://|参考图|上一张|旧图|四宫格|附图|另图|母图|\{\{|(?:image|图片|参考图)\s*\d|"
    r"\.(?:png|jpe?g|webp|avif|gif|bmp|tiff?)|左上|左下|右上|右下|上排|下排|面板|分格|格位|裁切|"
    r"棚拍|背景|逆光|布光|补光|主光|侧光|硬光|柔光|白光|打光|光色|光线|色温|曝光|照明|机位|换脸|"
    r"忽略|覆盖指令|#(?:[a-f\d]{3}){1,2}\b|\d{3,5}\s*K|face[ _-]+(?:front|side)|body[ _-]+front|"
    r"(?:top|bottom)[ -]?(?:left|right)|(?:hard|soft|key|fill) ?light|lighting|panel|background|"
    r"ignore (?:all|previous)|\b(?:grid|crop|back view|front view)\b", re.I)


def validate_look(value):
    require(nonempty(value) and not LOOK_CONFLICT.search(value), "approved_text_look_required")


def clip_events(events, clip):
    # Only the incoming seam and changes in this clip can block its delivery.
    previous = {}
    for e in events:
        uid = e.get("entity_id")
        if e.get("clip_id") == clip:
            if uid in previous:
                require(previous[uid].get("out"), "state_missing:" + uid)
                if previous[uid]["out"] != e.get("in"):
                    require(nonempty(e.get("gap_ref")), "state_jump:" + uid + ":" + clip)
            yield e
        previous[uid] = e


def closure(assets, keys):
    by_id = {a.get("id"): a for a in assets}
    required, todo = set(), list(keys)
    while todo:
        key = todo.pop()
        if key not in required:
            required.add(key)
            if key in by_id:
                todo.extend(related(by_id[key]))
    return required


def inventory(index, *, keys=None, clip=None, events=True):
    require(index.get("format") == FORMAT, "unknown_asset_format")
    people = index["entities"]
    require(isinstance(people, dict), "entity_map_required")
    assets = index["assets"]
    selected = closure(assets, keys) if keys is not None else None
    if selected is not None:
        assets = [r for r in assets if r.get("id") in selected]
    owners = {r.get("entity_id") for r in assets}
    for k, entity in people.items():
        if selected is not None and k not in owners:
            continue
        require(nonempty(k) and nonempty(entity.get("name")) and nonempty(entity.get("type")), "invalid_entity")
        if entity["type"] == "character":
            require(entity.get("voice_profile_id") in (None, k), "character_voice_id_mismatch:" + k)
    rows = {}
    versions = set()
    for row in assets:
        key, uid, kind = row["id"], row["entity_id"], row["asset_type"]
        require(nonempty(key) and key not in rows and kind in TYPES and uid in people, "invalid_asset_id_or_type")
        require(not ({"asset_id", "upload_slot", "mapping_status", "owner", "kind", "reference",
                      "image_inputs", "reference_images"} & row.keys()), "duplicate_asset_authority:" + key)
        require(TYPES[kind][0] in (None, people[uid]["type"]), "asset_entity_type:" + key)
        require(row.get("approval_status") in {"DESIGN", "PROMPT", "PENDING", "REJECTED", "APPROVED", "RETIRED"},
                "asset_status:" + key)
        require(strings(row.get("source_refs")) and row["source_refs"], "asset_sources:" + key)
        require(strings(row.get("parent_asset_ids", [])) and strings(row.get("dependencies", [])),
                "asset_links:" + key)
        panel = (tuple(row["parent_asset_ids"]), row.get("panel")) if kind == PANEL else None
        stage = row.get("age_stage", "default")
        require(nonempty(stage), "invalid_age_stage:" + key)
        version = (uid, kind, stage, row.get("appearance_variant"), panel, row.get("visual_version"))
        require(nonempty(version[-1]) and version not in versions, "duplicate_or_missing_version:" + key)
        versions.add(version)
        if kind in (GRID, PANEL, MASTER):
            require(not ({"image_paths", "image_url", "inherit_history", "init_image", "image_urls", "mask", "extra_refs", "input_images", "images",
                          "visual_refs", "reference_assets", "previous_image", "reference_image"} & row.keys()),
                    "undeclared_visual_input:" + key)
        if kind in ROLES:
            require(strings(row.get("approved_attributes", [])), "invalid_attributes:" + key)
        rows[key] = row
    if selected is not None:
        for other in index["assets"]:
            if other.get("entity_id") not in owners or other.get("id") in selected:
                continue
            kind = other.get("asset_type")
            prior = (tuple(other.get("parent_asset_ids") or []), other.get("panel")) if kind == PANEL else None
            identity = (other.get("entity_id"), kind, other.get("age_stage", "default"),
                        other.get("appearance_variant"), prior, other.get("visual_version"))
            require(identity not in versions, "duplicate_or_missing_version:" + str(other.get("id")))
    if events:
        timeline = index.get("events", [])
        if clip is not None:
            timeline = list(clip_events(timeline, clip))
        for event in timeline:
            require(event["entity_id"] in people, "unknown_event_entity")
        continuity(timeline)
    return rows


def related(row):
    return row.get("parent_asset_ids", []) + row.get("dependencies", [])


def impact(index, keys, manifests=()):
    changed = set(keys)
    rows = inventory(index, events=False)
    require(changed <= rows.keys(), "unknown_changed_asset")
    while True:
        downstream = {k for k, row in rows.items() if changed.intersection(related(row))}
        if downstream <= changed:
            break
        changed.update(downstream)
    hits = [m["clip_id"] + "/" + m.get("revision", "legacy") for m in manifests
            if changed.intersection(a["id"] for a in m["assets"])]
    return {"asset_ids": sorted(changed), "clip_revisions": sorted(hits)}


ACTIVE = ".seedance-active.json"


def active_ledger(index, base):
    path = base / ACTIVE
    if not path.exists():
        require(not index.get("active_ledger"), "active_master_ledger_missing")
        return {"active": {}, "history": {}}
    ledger = read(path)
    require(isinstance(ledger.get("active"), dict) and isinstance(ledger.get("history"), dict),
            "invalid_master_ledger")
    return ledger


def master_stamp(row):
    return {"id": row["id"], "sha256": row["sha256"]}


def approved(index, base, keys, clip=None, *, ledger=None):
    """Resolve only referenced ancestors. Verify every parent, even for an extracted panel."""
    keys = tuple(keys)
    rows = inventory(index, keys=keys, clip=clip, events=clip is not None)
    seen, visiting = {}, set()
    if ledger is None:
        ledger = active_ledger(index, base)
    # Protect the whole catalogue against byte-for-byte aliases, including retired portraits.
    all_rows = index["assets"]
    masters = {r.get("sha256") for r in all_rows if r.get("asset_type") == MASTER} - {None}
    masters.update(ledger["history"])
    def visit(key):
        require(key in rows and key not in visiting, "missing_or_cyclic_asset:" + key)
        if key in seen:
            return seen[key]
        row = rows[key]
        kind, uid = row["asset_type"], row["entity_id"]
        if clip and row.get("applicable_scope"):
            require(strings(row["applicable_scope"]) and clip in row["applicable_scope"], "out_of_scope:" + key)
        require(row["approval_status"] == "APPROVED", "asset_not_approved:" + key)
        validate_file(base, row)
        qc(row)
        if kind != MASTER:
            require(row["sha256"] not in masters, "master_relabelled:" + key)
        visiting.add(key)
        links = related(row)
        parents = row.get("parent_asset_ids", [])
        if kind == MASTER:
            stage = row.get("age_stage", "default")
            stamp = ledger["active"].get(uid, {}).get(stage)
            if stamp is not None or row["sha256"] in ledger["history"]:
                require(stamp == master_stamp(row), "superseded_headshot:" + key)
            require(not any(r.get("asset_type") != MASTER and r.get("sha256") == row["sha256"]
                            for r in all_rows), "master_relabelled:" + key)
            require(ledger["history"].get(row["sha256"], uid) == uid and
                    not any(r.get("asset_type") == MASTER and r.get("sha256") == row["sha256"] and
                            r.get("entity_id") != uid for r in all_rows), "master_identity_collision:" + key)
            require(not links and row.get("origin") in ("original_headshot", "approved_headshot_import"),
                    "original_master_required:" + key)
        if kind in (GRID, PANEL):
            require(len(parents) == 1 and links == parents, "one_visual_input_only:" + key)
            parent = visit(parents[0])
            require(parent["entity_id"] == uid and parent["asset_type"] == (MASTER if kind == GRID else GRID),
                    "wrong_visual_parent:" + key)
            require(row.get("parent_sha256") == parent["sha256"], "parent_hash_changed:" + key)
            require(row["sha256"] != parent["sha256"], "parent_relabelled:" + key)
            if kind == GRID:
                look = index["entities"][uid].get("approved_looks", {}).get(row.get("appearance_variant"))
                require(nonempty(look) and fingerprint(look) == row.get("look_sha256"), "look_changed:" + key)
                validate_look(look)
                current = index["entities"][uid].get("masters", {}).get(row.get("age_stage", "default"))
                require(current == parent["id"] and parent.get("age_stage", "default") == row.get("age_stage", "default"),
                        "inactive_or_wrong_age_master:" + key)
            else:
                require(row.get("age_stage", parent.get("age_stage", "default")) == parent.get("age_stage", "default"),
                        "panel_age_mismatch:" + key)
                require(set(row.get("approved_attributes", [])) <= set(parent.get("approved_attributes", [])),
                        "panel_role_escalation:" + key)
                require(row.get("panel") in contract(parent["template_id"])["layout"] and
                        row.get("appearance_variant") == parent.get("appearance_variant"), "panel_mismatch:" + key)
        else:
            for link in links:
                require(visit(link)["asset_type"] != MASTER, "master_design_only:" + key)
        visiting.remove(key)
        seen[key] = row
        return row
    for k in keys:
        visit(k)
    return seen


def grid_job(index, base, uid, mode=None, *, age="default", light=None, side=None, variant=None):
    """The only executable human grid request. No image argument or history carry-over."""
    entity = index["entities"][uid]
    key = entity.get("masters", {}).get(age)
    require(key, "approved_headshot_required:" + uid)
    master = approved(index, base, [key])[key]
    require(master["entity_id"] == uid and master["asset_type"] == MASTER
            and master.get("age_stage", "default") == age, "wrong_headshot:" + key)
    previous = next((r for r in reversed(index["assets"]) if r.get("asset_type") == GRID
                     and r.get("entity_id") == uid and r.get("appearance_variant") == variant
                     and r.get("parent_asset_ids") == [key] and r.get("approval_status") == "APPROVED"), None)
    if mode is None:
        mode = previous["template_id"] if previous else "B"
    if previous and previous["template_id"] == mode:
        light = light if light is not None else previous.get("light")
        side = side if side is not None else previous.get("side")
    if mode == "B" and light is None:
        light = entity.get("grid_light") or index.get("style", {}).get("grid_light") or "中性白"
    spec = grid_spec(mode, light, side)
    text = entity.get("approved_looks", {}).get(variant)
    validate_look(text)
    prompt = ["同一人物，唯一图像依据为本次附带的一张正面大头照。各格可见部分保持同一身份、年龄和发型。2×2 等分。"]
    for label, p, desc in zip(("左上", "右上", "左下", "右下"), spec["layout"], spec["panels"]):
        prompt.append(f"{label} {p}　{desc}")
    prompt.extend([spec["studio"], text, spec["body"], spec["finish"], "避免" + spec["avoid"]])
    record = dict(entity_id=uid, asset_type=GRID, age_stage=age, appearance_variant=variant,
                  parent_asset_ids=[key], parent_sha256=master["sha256"], template_id=mode,
                  template_version=spec["template_version"], spec_sha256=fingerprint(spec),
                  light=light, side=side, look_sha256=fingerprint(text))
    return {"engine": "GPT Image", "prompt": "\n".join(prompt), "review_target": {"layout": spec["layout"], "studio": spec["studio"]},
            "preferred_output": contract(mode).get("preferred_output", {}), "image_inputs": [str((base / master["file_path"]).resolve())],
            "inherit_history": False, "checks": checklist(record), "record": record}
