"""Check the Clip's share of the series plan BEFORE selecting no-media writer rules."""
from asset_delivery import verify
from asset_library import GRID, PANEL, ROLES, nonempty, read, sha

PLAN = "AWAITING_SERIES_PLAN"
IMAGES = "AWAITING_REFERENCE_DESIGN"
WAITING = {PLAN, IMAGES}
FACTS = ("version", "scope", "story", "cast", "style", "reference_basis")
# These describe the intended reference independently of upload IDs and slots.
MATCH = ("entity_id", "asset_type", "reference_role", "age_stage", "appearance_variant",
         "visual_version", "id")
DESIGN = {
    GRID: ("character-four-grid", "核对本角色本年龄段已批大头照母图及造型。缺母图先做定妆，获批后只用这一张制表。"),
    PANEL: ("character-four-grid", "先核同角色同年龄同造型的已批四宫格，缺图先按单母图制表，再单独验收所需面板。"),
    "costume": ("costume-design", "按造型版本设计服装，核对材质、层次、配件和剧情状态。"),
    "plate": ("scene-plate", "先复核 Locations 空间图，按七段式设计无人空景，核对地标、通路与光向。"),
    "still": ("cinematic-still", "从已批分镜选择指定瞬间，锁定构图、动作相位和可见状态。"),
    **dict.fromkeys(("animal_grid", "animal_view"),
                    ("animal-character", "核对物种、体态与身体左右标记，按所需视面设计。")),
    **dict.fromkeys(("prop", "vehicle", "information"),
                    ("prop-design", "按剧情版本设计实物与可见面，核对持握、尺度和信息揭示时点。")),
}


def hold(data, state, reason, **details):
    stage = "references/series-planning.md" if state == PLAN else "seedance-asset-designer/STAGE.md"
    return dict(clip_id=data["clip_id"], revision=data.get("revision", "legacy"), state=state,
                reason=reason, return_to=stage, submission_allowed=False, production_release=False, **details)


def image_task(need):
    doc, action = DESIGN[need["asset_type"]]
    return {**need, "guide": f"seedance-asset-designer/references/{doc}.md", "action": action}


def image_hold(data, tasks, reason):
    return hold(data, IMAGES, reason, design_tasks=tasks,
                next_step="先查库复用。缺图交设计和生图提示词，已授权补图时用 GPT 生图。核图、批准、登记并重新绑定后复查本段。")


def shared_gap(data, scene):
    """A shared ID can also be non-visual. Resolve its purpose before commissioning artwork."""
    selected = {row.get("id") for row in data.get("assets", []) if row.get("sha256")}
    missing = [key for key in scene.get("shared_assets", []) if key not in selected]
    if missing:
        return hold(data, PLAN, "missing_scene_asset", missing=missing,
                    next_step="回查共用资产 ID 和职责。美术图列入本段必需图，交资产阶段查库、补制和绑定。")


def planning_gap(data):
    """An empty upload list is never proof that the director chose text-only production."""
    plan = data.get("series_plan")
    if not isinstance(plan, dict):
        return hold(data, PLAN, "series_plan_required", missing=[*FACTS, "required_images"])
    missing = [field for field in FACTS if not nonempty(plan.get(field))
               or plan[field].strip().lower() in {"待定", "待补", "待核", "未知", "todo", "tbd", "unknown", "?"}]
    needs = plan.get("required_images")
    if not isinstance(needs, list):
        missing.append("required_images")
    if missing:
        return hold(data, PLAN, "series_plan_incomplete", missing=missing)

    tasks = []
    for i, need in enumerate(needs):
        # A continuation frame (blocking_light) must come from the accepted take.
        # Never route it, a voice or private production input to the image generator.
        if (not isinstance(need, dict) or not set(need) <= {*MATCH, "brief"}
                or not {"entity_id", "brief", "asset_type", "reference_role"} <= need.keys()
                or not all(nonempty(v) for v in need.values())
                or need["asset_type"] not in DESIGN or need["reference_role"] == "blocking_light"
                or need["reference_role"] not in ROLES[need["asset_type"]]):
            return hold(data, PLAN, "invalid_image_requirement", missing=[f"required_images[{i}]"])
        if not data.get("asset_index") or not any(
                row.get("approval_status") == "APPROVED" and row.get("mapping_status") == "CONFIRMED"
                and all(row.get(k) == need[k] for k in MATCH if k in need)
                for row in data.get("assets", [])):
            tasks.append(image_task(need))
    if tasks:
        return image_hold(data, tasks, "required_image_not_bound")
    return None


def preflight(data, base, *, scene=None):
    """Reuse the actual approval, file and dependency checks. Never approve a declared mapping."""
    gap = planning_gap(data)
    if not gap:
        if scene is None:
            for proof in data.get("protected_files", []):
                if proof.get("kind") == "scene_plan":
                    path = base / proof["path"]
                    if sha(path) != proof["sha256"]:
                        raise ValueError("protected_file_changed")
                    scene = read(path)
                    break
        if scene:
            gap = shared_gap(data, scene)
    try:
        verify(data, base)
    except (ValueError, FileNotFoundError) as exc:
        # Keep unrelated validation errors (including forbidden master uploads) fatal.
        code, _, key = str(exc).partition(":")
        if not isinstance(exc, FileNotFoundError) and code not in {
                "asset_file_required", "asset_file_unavailable", "asset_file_hash_changed",
                "asset_not_approved", "missing_actual_review", "quality_checks_failed",
                "missing_or_cyclic_asset", "superseded_headshot", "clip_snapshot_required"}:
            raise
        visual = [row for row in data.get("assets", []) if row.get("asset_type") in DESIGN
                  and row.get("reference_role") != "blocking_light"]
        if not visual or any(row.get("id") == key and row not in visual for row in data["assets"]):
            raise
        affected = [row for row in visual if row.get("id") == key]
        if not affected and code == "superseded_headshot":
            affected = [row for row in visual if row["asset_type"] in (GRID, PANEL)]
        if not affected:
            affected = visual
        tasks = []
        for row in affected:
            need = {k: row[k] for k in MATCH if k in row}
            need["brief"] = row.get("owner") or row.get("entity_id", "核对素材归属")
            tasks.append(image_task(need))
        gap = gap or image_hold(data, tasks, "reference_verification_failed")
        gap["error"] = str(exc)
    return gap
