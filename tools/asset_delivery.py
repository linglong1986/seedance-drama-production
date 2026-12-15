"""Create minimal, reproducible DIRECT upload mappings; keep production history local."""
import json
import os
import re

from asset_library import (FORMAT, MASTER, GRID, PANEL, GRIDS, ROLES, TYPES, approved, fingerprint,
                           nonempty, require, read, sha, strings)

SNAPSHOT = "seedance-clip/1"
MASTER_TERMS = re.compile(r"大头照母图|(?:人物|角色|人脸|定妆|头像|身份)母图|母图(?:参考|素材)|(?:引用|上传|绑定|使用)母图|(?:大头照|母图)[：:]|"
                          r"head[ _-]?shot[ _-]?master|master[ _-]?headshot|master[ _-]?(?:portrait|head[ _-]?shot)|"
                          r"portrait[ _-]?master|generation[ _-]?only|母图|大头照|head[ _-]?shot|"
                          r"(?<![A-Za-z0-9])(?:HEAD[-_]\w+|H\d+)(?![A-Za-z0-9])|"
                          r"\.(?:png|jpe?g|bmp|gif|webp|heic|avif|tiff?)(?![a-zA-Z0-9])", re.I)
STUDIO = re.compile(r"FACE[ _-]+(?:FRONT|SIDE)\b|BODY[ _-]+FRONT|\bBACK\s*(?:面板|panel)|#808080\b|"
                    r"人物四宫格|角色四宫格|(?:四格|宫格)(?:标签|分隔线|棚拍)|"
                    r"5000\s*K.{0,10}(?:正面|棚拍)|左侧\s*45[°度]单硬光|REFERENCE ANCHORS|"
                    r"\b(?:avoid|negative prompt)\s*[:：]", re.I)
PRIVATE = {"headshot_master", "asset_library", "asset_index", "asset_history", "grid_job",
           "asset_prompt", "still_prompt", "design_ref", "character_grid", "grid_template",
           "image_inputs", "image_paths", "image_urls", "input_images", "init_image", "parent_asset_ids",
           "reference_image", "reference_images", "images", "extra_refs", "visual_refs", "reference_assets",
           "parent_sha256", "masters", "previous_image", "inherit_history", "approved_looks", "image_url"}


def private_fields(value, *, root=True):
    if isinstance(value, dict):
        for key, item in value.items():
            name = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", key).lower().replace("-", "_")
            if name in PRIVATE and not (root and key == "asset_index"):
                raise ValueError("private_asset_source_forbidden:" + key)
            private_fields(item, root=False)
    elif isinstance(value, list):
        for item in value:
            private_fields(item, root=False)


def without_dialogue(text, dialogue):
    """Mask exact locked utterances, never an arbitrary substring or a file field."""
    for line in dialogue:
        value, speaker = line.get("text"), line.get("speaker")
        if not nonempty(value) or value not in text:
            continue
        literal = re.escape(value)
        forms = [re.escape(left) + literal + re.escape(right) for left, right in
                 (("「", "」"), ("“", "”"), ("『", "』"), ('"', '"'), ("‘", "’"))]
        quoted = "(?:" + "|".join(forms) + ")"
        text = re.sub(rf"^[ \t]*(?:{quoted}|{literal})[ \t]*$", " ", text, flags=re.M)
        if nonempty(speaker):
            actor = rf"{re.escape(speaker)}[ \t]*(?:台词|旁白|心声)?(?:[（(][^）)\n]*[）)])?"
            cue = rf"(?:{actor}[ \t]*[：:]|(?:说道?|问道?|答道?|喊道?)(?:一次|一句)?[：:]?)"
            boundary = "" if value.endswith(("。", "！", "？", "!", "?")) else r"(?=$|[\s。，！？；|])"
            text = re.sub(rf"({cue}[ \t]*)(?:{quoted}|{literal}{boundary})", r"\1 ", text, flags=re.M)
            text = re.sub(rf"({actor}){quoted}", r"\1 ", text)
    return text


def validate_source(text, dialogue=()):
    if not isinstance(text, str):
        return
    try:
        payload = json.loads(text)
    except ValueError:
        payload = None
    if isinstance(payload, (dict, list)):
        private_fields(payload, root=False)
        if isinstance(payload, dict):
            require(payload.get("format") not in (FORMAT, SNAPSHOT), "private_asset_source_forbidden")

        def redact(row):
            if isinstance(row, dict):
                if "speaker" in row and "text" in row and any(
                        row["speaker"] == d.get("speaker") and row["text"] == d.get("text") for d in dialogue):
                    row.pop("text")
                for value in row.values():
                    redact(value)
            elif isinstance(row, list):
                for value in row:
                    redact(value)
        redact(payload)
        text = json.dumps(payload, ensure_ascii=False)
    elif MASTER_TERMS.search(text):
        text = without_dialogue(text, dialogue)
    require(not MASTER_TERMS.search(text), "private_asset_source_forbidden")


def legacy_visual(row):
    if row.get("asset_type"):
        return False
    media = row.get("kind")
    ref = str(row.get("reference", ""))
    return media not in ("audio", "video") or not valid_tag(media, ref)


def valid_tag(kind, ref):
    stem = {"audio": "audio|音频", "video": "video|视频"}.get(kind, "image|图片?|图像")
    return nonempty(ref) and bool(re.fullmatch(
        rf"(?:@(?:{stem})[1-9]\d*|<<<(?:{stem})_?[1-9]\d*>>>)", ref, re.I))


def verify_upload_order(assets):
    """Slots are global. Tag numbers start at one independently per medium."""
    counts = {"image": 0, "audio": 0, "video": 0}
    for slot, item in enumerate(assets, 1):
        kind, ref = item.get("kind"), item.get("reference")
        require(valid_tag(kind, ref), "asset_reference_kind_mismatch")
        medium = kind if kind in ("audio", "video") else "image"
        counts[medium] += 1
        require(type(item.get("upload_slot")) is int and item["upload_slot"] == slot
                and re.search(r"\d+", ref)[0] == str(counts[medium]),
                "asset_upload_number_mismatch:" + ref)


def require_production_rows(assets):
    require(not any(legacy_visual(a) for a in assets), "legacy_visual_requires_migration")
    verify_upload_order(assets)


def validate_support(entry, support, kind):
    info = support.get(kind) if isinstance(support, dict) else None
    require(nonempty(entry) and isinstance(info, dict) and set(info) == {"entry", "status", "evidence"}
            and info["entry"] == entry and info["status"] == "SUPPORTED" and nonempty(info["evidence"])
            and re.fullmatch(r"[^#\n]+#[^#\n]+", info["evidence"].strip())
            and not re.search(r"不支持|未确认|待核|未知|未核|不可用|不兼容|unsupported|not.supported|unknown|pending",
                              entry + " " + info["evidence"], re.I), "grid_support_unverified")


ROLE = {"identity": "面部身份", "appearance": "外观", "costume": "仅服装", "space": "场景空间",
        "light": "光线", "space_light": "空间与光线", "visible_side": "可见面", "frame": "指定瞬间",
        "blocking_light": "仅取人物站位、手位、持物与光向，身份以定妆图为准，按本镜取景呈现可见部分",
        "voice": "仅音色", "motion": "仅动作"}
KIND = {"character": "人物", "scene": "场景", "prop": "道具", "audio": "音色", "video": "视频"}


def binding_line(item):
    kind = item.get("asset_type")
    if not kind or kind == "mixed_audio":
        return None
    require(item["reference_role"] in ROLES.get(kind, set()) and TYPES[kind][1] == item["kind"],
            "unapproved_use:" + item["id"])
    require(valid_tag(item["kind"], item["reference"]), "asset_reference_kind_mismatch")
    return f'{item["owner"]}{KIND[item["kind"]]}参考：{item["reference"]}；{ROLE[item["reference_role"]]}'


def verify_roles(assets, mapping):
    lines = [s.strip() for s in mapping.splitlines() if s.strip()]
    for item in assets:
        expected = binding_line(item)
        if expected:
            tag = re.compile(re.escape(item["reference"]) + r"(?![A-Za-z0-9_.-])")
            require([s for s in lines if tag.search(s)] == [expected], "asset_role_mismatch:" + item["id"])


def age_fields(row, rows, entity):
    chain = [row]
    while chain[-1]["asset_type"] in (PANEL, GRID):
        chain.append(rows[chain[-1]["parent_asset_ids"][0]])
    stage = chain[-1].get("age_stage", "default")
    ages = [r["visual_age"] for r in chain if r.get("visual_age")]
    known = (entity.get("age_stages") or {}).get(stage)
    if isinstance(known, dict):
        known = known.get("visual_age") or known.get("age")
    if not known and (stage == "default" or len(entity.get("masters", {})) <= 1):
        known = entity.get("age")
    if known:
        ages.append(known)
    require(all(value == ages[0] for value in ages), "conflicting_visual_age:" + row["id"])
    age = ages[0] if ages else (stage if stage != "default" else None)
    return {"age_stage": stage, **({"visual_age": age} if age else {})}


def prompt_leak(text, dialogue=()):
    # Do not rewrite or reject the same words when they are a character's actual lines.
    text = without_dialogue(text, dialogue)
    if MASTER_TERMS.search(text) or re.search(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text, re.I):
        return "headshot_master_forbidden"
    if STUDIO.search(text):
        return "asset_prompt_leak"


def safe_contract(data):
    private_fields(data)
    for name, field in data.items():
        if name in {"dialogue", "assets", "external_evidence", "protected_files", "asset_index"}:
            continue
        require(not MASTER_TERMS.search(json.dumps(field, ensure_ascii=False)),
                "private_asset_source_forbidden:" + name)


def legacy_guard(data, index=None):
    """Also inspect the authoritative side when a legacy manifest hides role metadata."""
    safe_contract(data)
    listed = data.get("assets", [])
    rows = index.get("assets", []) if isinstance(index, dict) else index or []
    by_id = {a["id"]: a for a in rows if "id" in a}
    def is_master(item):
        if item.get("asset_type") in ("master_portrait", "portrait_master", "headshot_master"):
            return True
        return any(MASTER_TERMS.search(str(item.get(k, ""))) or
                   str(item.get(k, "")).lower() in {"master", "headshot", "母图", "大头照"}
                   for k in ("id", "asset_type", "kind", "role", "reference_role", "reference", "file_path", "path", "usage"))
    protected = {r.get("sha256") for r in rows if is_master(r)} - {None}
    for item in [*listed, *(by_id[a["id"]] for a in listed if a.get("id") in by_id)]:
        require(not is_master(item) and item.get("sha256") not in protected, "headshot_master_forbidden")
        require(item.get("approval_status", "APPROVED") in ("APPROVED", "CONFIRMED"), "asset_not_approved")
        require(item.get("reference_role") not in {"post", "design", "director_only", "post_only"},
                "asset_not_for_upload")
    for ref in data.get("source_files", []):
        require(ref.get("kind") not in PRIVATE and not is_master(ref), "private_asset_source_forbidden")
    if index is not None:
        # Grid capability keys are evidence categories, never production image inputs.
        fields = index
        if isinstance(index, dict) and index.get("format") == SNAPSHOT:
            fields = {k: v for k, v in index.items() if k != "grid_support"}
        private_fields(fields, root=False)
    if isinstance(index, dict):
        require(index.get("format") != FORMAT, "use_clip_snapshot_not_project_index")
    if any("asset_type" in a for a in [*listed, *(by_id[a["id"]] for a in listed if a.get("id") in by_id)]):
        require(isinstance(index, dict) and index.get("format") == SNAPSHOT, "clip_snapshot_required")


def state_proof(project, clip, rows, uploads):
    """Freeze this clip's events and each incoming seam. Never send the timeline to the writer."""
    owners = {row["entity_id"] for row in uploads}
    previous, incoming, events = {}, {}, []
    for event in project.get("events", []):
        uid = event.get("entity_id")
        if uid not in owners:
            if event.get("clip_id") == clip and event.get("asset_ids"):
                raise ValueError("event_asset_mismatch:" + uid)
            continue
        if event.get("clip_id") == clip:
            events.append(event)
            if uid in previous and previous[uid].get("clip_id") != clip and uid not in incoming:
                last = previous[uid]
                incoming[uid] = {"clip_id": last.get("clip_id"), "out": last["out"]}
            selected = [a for a in uploads if a["entity_id"] == uid]
            if "asset_ids" in event:
                ids = event["asset_ids"]
                require(strings(ids) and len(ids) == len(selected) and set(ids) == {a["id"] for a in selected},
                        "event_asset_mismatch:" + uid)
            # A change during the shot needs an explicit choice of reference look.
            # Free prose is never interpreted as clothing, unless it is an exact look key.
            look = event.get("appearance_variant")
            if event["in"] == event["out"]:
                state = event["in"]
                implied = None
                if isinstance(state, dict):
                    implied = state.get("appearance_variant")
                elif isinstance(state, str) and state in project["entities"][uid].get("approved_looks", {}):
                    implied = state
                if implied is not None:
                    require(look is None or look == implied, "event_appearance_mismatch:" + uid)
                    look = implied
            if look is not None:
                require(nonempty(look) and all(a.get("appearance_variant") == look for a in selected
                        if a["asset_type"] in (GRID, PANEL, "costume")), "event_appearance_mismatch:" + uid)
        previous[uid] = event
    return fingerprint(dict(rows=rows, incoming=incoming, events=events) if events else rows)


def projection(path, clip, request):
    project = read(path)
    require(set(request) <= {"uploads", "grid_support", "entry"} and isinstance(request.get("uploads"), list),
            "invalid_upload_request")
    uploads = request["uploads"]
    ids = [u["id"] for u in uploads]
    require(ids and len(set(ids)) == len(ids), "empty_or_duplicate_uploads")
    rows = approved(project, path.parent, ids, clip)
    result, hashes, tags = [], set(), set()
    for i, selection in enumerate(uploads, 1):
        require(set(selection) == {"id", "reference", "reference_role", "entity_id"}, "selection_fields")
        row = rows[selection["id"]]
        uid, kind = row["entity_id"], row["asset_type"]
        entity = project["entities"][uid]
        role, ref = selection["reference_role"], selection["reference"]
        require(kind != MASTER, "headshot_master_forbidden")
        require(selection["entity_id"] == uid, "asset_owner_changed")
        require(row.get("usage") not in {"post", "design", "director_only", "post_only"}, "asset_not_for_upload")
        require(role in ROLES.get(kind, set()) and role in row.get("approved_attributes", []),
                "unapproved_use:" + row["id"])
        if kind == PANEL:
            require(role != "identity" or row["panel"] in ("FACE FRONT", "FACE SIDE"), "face_panel_required")
            require(role != "costume" or row["panel"] not in ("FACE FRONT", "FACE SIDE"), "body_panel_required")
        if kind in GRIDS:
            support = request.get("grid_support", {})
            validate_support(request.get("entry"), support, kind)
        require(valid_tag(TYPES[kind][1], ref), "asset_reference_kind_mismatch")
        require(ref not in tags and row["sha256"] not in hashes, "invalid_or_repeated_upload")
        hashes.add(row["sha256"])
        tags.add(ref)
        item = dict(id=row["id"], entity_id=uid, kind=TYPES[kind][1], asset_type=kind,
                    owner=entity["name"] if kind != "mixed_audio" else "", reference=ref, reference_role=role,
                    upload_slot=i, mapping_status="CONFIRMED", sha256=row["sha256"],
                    visual_version=row["visual_version"], approval_status="APPROVED")
        for field in ("appearance_variant", "voice_bindings", "visual_age"):
            if field in row:
                item[field] = row[field]
        if kind in (PANEL, GRID, "costume"):
            item.update(age_fields(row, rows, entity))
        safe = {k: v for k, v in item.items() if k != "sha256"}
        require(not prompt_leak(json.dumps(safe, ensure_ascii=False)), "private_mapping")
        result.append(item)
    verify_upload_order(result)
    for item in result:
        uid = item["entity_id"]
        if item["asset_type"] in (PANEL, GRID, "costume"):
            variants = {a["appearance_variant"] for a in result if a["entity_id"] == uid and a.get("appearance_variant")}
            require(len(variants) <= 1, "conflicting_appearance_variants")
            stages = {a["age_stage"] for a in result if a["entity_id"] == uid and "age_stage" in a}
            require(len(stages) == 1, "conflicting_age_stages")
            ages = [a["visual_age"] for a in result if a["entity_id"] == uid and a.get("visual_age")]
            require(all(age == ages[0] for age in ages), "conflicting_visual_age:" + uid)
    active_grids = {a["asset_type"] for a in result} & GRIDS
    support = {kind: request["grid_support"][kind] for kind in sorted(active_grids)}
    validate_source(json.dumps(list(support.values()), ensure_ascii=False))
    return dict(format=SNAPSHOT, clip_id=clip, assets=result, proof=state_proof(project, clip, rows, result),
                entry=request.get("entry") if support else None, grid_support=support)


def write_new(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def bind(path, source, request, output):
    # Preserve path resolution for all original DIRECT sources.
    require(source.parent.resolve() == output.parent.resolve() and not output.exists(), "new_sibling_manifest_required")
    data = read(source)
    require(not data.get("assets") and not data.get("asset_index"), "start_from_unbound_manifest")
    verify(data, source.parent)
    snap = projection(path, data["clip_id"], request)
    snap["project"] = os.path.relpath(path, output.parent)
    frozen = output.with_suffix(".uploads.json")
    require(frozen != output, "distinct_output_required")
    write_new(frozen, snap)
    data.update(assets=snap["assets"], asset_index=dict(path=frozen.name, sha256=sha(frozen), kind="asset_mapping"))
    write_new(output, data)
    return {"manifest": str(output), "asset_index": data["asset_index"]}


def verify(data, base, *, frozen=False, preview=False):
    """Only review-package reconstruction may use frozen hashes without opening project files."""
    source = data.get("asset_index")
    index = None
    if source:
        path = (base / source["path"]).resolve()
        require("line_range" not in source and sha(path) == source["sha256"], "asset_index_hash_changed")
        index = read(path)
    legacy_guard(data, index)
    for ref in data.get("source_files", []):
        src = base / ref["path"]
        if src.is_file():
            content = src.read_text(encoding="utf-8-sig")
            if ref.get("line_range"):
                first, last = ref["line_range"]
                content = "\n".join(content.splitlines()[first - 1:last])
            validate_source(content, data.get("dialogue", []))
            if ref.get("kind") == "asset_mapping":
                raise ValueError("use_bound_asset_index")
    if not isinstance(index, dict) or index.get("format") != SNAPSHOT:
        rows = index.get("assets", []) if isinstance(index, dict) else index or []
        untyped = [a for a in [*data.get("assets", []), *rows] if legacy_visual(a)]
        if untyped and preview and not frozen and not any(
                {"file_path", "path", "sha256", "url"} & set(a) for a in untyped):
            return "legacy_visual_review_only"
        require_production_rows(untyped)
        if not frozen:
            verify_upload_order(data.get("assets", []))
        return
    require(all(a.get("asset_type") for a in data["assets"]), "legacy_visual_requires_migration")
    for item in data["assets"]:
        binding_line(item)
        if item["asset_type"] in GRIDS:
            validate_support(index.get("entry"), index.get("grid_support"), item["asset_type"])
    require(index["assets"] == data["assets"] and index["clip_id"] == data["clip_id"], "clip_snapshot_mismatch")
    if frozen:
        return
    verify_upload_order(data["assets"])
    project = (path.parent / index["project"]).resolve()
    request = dict(entry=index.get("entry"), grid_support=index.get("grid_support", {}),
                   uploads=[{k: a[k] for k in ("id", "entity_id", "reference", "reference_role")}
                            for a in data["assets"]])
    fresh = projection(project, data["clip_id"], request)
    require(index == dict(fresh, project=index["project"]), "asset_dependency_changed")


def voice_review(data, sources):
    findings = []
    roster = {v["speaker"]: v for s in sources if s.get("kind") == "voice_profiles"
              for v in json.loads(s["content"])["profiles"]}
    by_id = {v["character_id"]: name for name, v in roster.items()}
    for row in data["assets"]:
        if not row.get("entity_id") or row.get("kind") not in ("character", "audio"):
            continue
        require(row["entity_id"] not in by_id or by_id[row["entity_id"]] == row.get("owner"),
                "voice_visual_character_mismatch")
        profile = roster.get(row.get("owner"))
        if not profile:
            continue
        require(row["entity_id"] == profile["character_id"], "voice_visual_character_mismatch")
        if row.get("visual_age") and profile.get("age") and row["visual_age"] != profile["age"]:
            findings.append({"code": "visual_voice_age_review", "entity_id": row["entity_id"]})
    return findings


def writer_rows(assets):
    """Export only the current upload contract, never the project metadata."""
    legacy_guard({"assets": assets}, {"format": SNAPSHOT, "assets": assets})
    if any("asset_type" in a or "upload_slot" in a for a in assets):
        verify_upload_order(assets)
    allowed = {"id", "kind", "owner", "reference", "upload_slot", "mapping_status", "age_stage", "visual_age",
               "voice_bindings", "reference_role", "entity_id", "appearance_variant", "purpose", "usage", "scope"}
    rows = [{k: v for k, v in item.items() if k in allowed} for item in assets]
    for row, item in zip(rows, assets):
        if line := binding_line(item):
            row["binding_line"] = line
    require(not prompt_leak(json.dumps(rows, ensure_ascii=False)), "private_mapping")
    return rows
