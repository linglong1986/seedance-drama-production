"""Candidate-only FOV classification, evidence gating, and file comparisons."""
import hashlib, json, re
APPROVED_FOV = {47, 29}
NUMBER = r"\d+(?:\.\d+)?"
ANGLE = re.compile(rf"(?:FOV|视场角|视角)\s*[:=：]?\s*({NUMBER})\s*[°度]?|"
                   rf"(?<![\d.])({NUMBER})\s*(?:[°度]\s*(?:FOV|视场角|(?:标准|中长焦人像)?视角)|FOV)", re.I)
SHOT_LINE = re.compile(r"^[ \t　]*(?:(?:SHOT|鏡頭|镜头)[ \t:：#-]+(shot[-_ ]?[\w-]+)|"
                       r"(?:镜|S)(\d+)(?=[，,｜| \t　]|$))", re.I)


def prompt_shot_blocks(prompt):
    blocks = {}
    current = None
    # A single optics paragraph can enumerate multiple shots.
    prompt = re.sub(r"(?<=[。；;，,])\s*(?=(?:镜|S)\d+[，,｜| \t　])", "\n", prompt, flags=re.I)
    for line in prompt.splitlines():
        # FOV values uttered by a character are not optics instructions. Retain any
        # camera description before the speech, including in legacy combined rows.
        line = re.split(r"(?:台词|心声|旁白)[（(][^）)]*[）)]\s*[：:]|^对白 \S+ 发声人", line, 1)[0]
        if line.startswith("【"):
            current = None
            _, _, line = line.partition("】")
        match = SHOT_LINE.match(line)
        if match:
            name = (match[1] or "shot-" + match[2]).lower().replace("_", "-").replace(" ", "-")
            current = blocks.setdefault(name, [])
            line = line[match.end():]
        if current is not None:
            current.append(line)
    return {key: "\n".join(lines) for key, lines in blocks.items()}

TEXT_FIELDS = ("shot_size", "framing_boundaries", "camera_position_view", "subject_placement", "perspective", "focus_depth", "in_shot_stability")
HISTORICAL = {
    ("E73-05", "shot-01", 516): "646ee7c96189ae2a2ceb1b607fa59e7ce0a5b99e49750143ccb8df23d7344855",
    ("E73-05", "shot-02", 561): "646ee7c96189ae2a2ceb1b607fa59e7ce0a5b99e49750143ccb8df23d7344855",
    ("E73-05", "shot-03", 608): "646ee7c96189ae2a2ceb1b607fa59e7ce0a5b99e49750143ccb8df23d7344855",
    ("E73-05", "shot-04", 653): "646ee7c96189ae2a2ceb1b607fa59e7ce0a5b99e49750143ccb8df23d7344855",
}

def canonical_hash(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def _confirmed_string(value):
    return isinstance(value,dict) and value.get("status")=="CONFIRMED" and isinstance(value.get("value"),str) and bool(value["value"].strip())

def classify_shot(shot):
    """Return NUMERIC, TEXTUAL, or INCOMPLETE without treating presence as semantic approval."""
    top=shot.get("fov")
    camera_fov=shot.get("camera",{}).get("fov") if isinstance(shot.get("camera"),dict) else None
    numeric=[]
    for value in (top,camera_fov):
        if isinstance(value,dict) and value.get("value") is not None:
            numeric.append(value.get("value"))
    if len(set(numeric))>1:
        return {"mode":"INCOMPLETE","status":"FAIL","reason":"conflicting_fov_values"}
    if numeric:
        value=numeric[0]
        if not isinstance(value,(int,float)) or isinstance(value,bool) or value not in APPROVED_FOV:
            return {"mode":"NUMERIC","status":"FAIL","reason":"unapproved_numeric_fov","value":value}
        primary=top if isinstance(top,dict) and top.get("value") is not None else camera_fov
        if primary.get("status")!="CONFIRMED":
            return {"mode":"NUMERIC","status":"REVIEW_REQUIRED","reason":"numeric_fov_not_confirmed","value":value}
        rationale=shot.get("fov_rationale")
        if not _confirmed_string(rationale):
            return {"mode":"NUMERIC","status":"REVIEW_REQUIRED","reason":"design_rationale_missing","value":value}
        return {"mode":"NUMERIC","status":"REVIEW_REQUIRED","reason":"independent_g7_semantic_review_required","value":value}
    design=shot.get("text_camera_design")
    if isinstance(design,dict) and all(_confirmed_string(design.get(key)) for key in TEXT_FIELDS):
        return {"mode":"TEXTUAL","status":"REVIEW_REQUIRED","reason":"independent_g7_semantic_review_required"}
    return {"mode":"INCOMPLETE","status":"REVIEW_REQUIRED","reason":"fov_and_complete_text_camera_design_missing"}

DESIGN_FIELDS = ("fov", "camera", "framing", "fov_rationale", "text_camera_design", "focus", "depth_of_field")


def design_digest(shot):
    return canonical_hash({key: shot.get(key) for key in DESIGN_FIELDS})


def _angle(shot):
    """Manifests may store a number directly or a Shot IR value/status object."""
    def value(field):
        return field.get("value") if isinstance(field, dict) else field
    angle = value(shot.get("fov"))
    camera = shot.get("camera")
    if angle is None and isinstance(camera, dict):
        angle = value(camera.get("fov"))
    return angle


def _approved_angle(value):
    return isinstance(value, (int, float)) and value in APPROVED_FOV


def _prompt_key(identifier):
    match = re.fullmatch(r"(?:shot[-_ ]?|S|镜)?(\d+)", identifier, re.I)
    return "shot-" + match[1] if match else identifier.lower().replace("_", "-")


def _project_clip(data):
    project = data.get("project")
    return project.get("clip_id") if isinstance(project, dict) else None


def g7_decision(packet, review, report_bytes=None, process_evidence=None):
    """Verify detached G7 report and process receipt before semantic PASS."""
    if not isinstance(review,dict) or review.get("decision")!="PASS" or not review.get("reviewer_id"):
        return {row["shot_id"]:"REVIEW_REQUIRED" for row in packet.get("fov_semantic_requirements",[])}
    process=process_evidence or {}
    if (process.get("exit_code")!=0 or process.get("sandbox_mode")!="read-only"
            or not process.get("codex_argv") or not process.get("session_id")
            or not isinstance(report_bytes,bytes)
            or hashlib.sha256(report_bytes).hexdigest()!=review.get("report_sha256")):
        return {row["shot_id"]:"REVIEW_REQUIRED" for row in packet.get("fov_semantic_requirements",[])}
    if review.get("packet_sha256")!=hashlib.sha256(json.dumps(packet,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest():
        return {row["shot_id"]:"REVIEW_REQUIRED" for row in packet.get("fov_semantic_requirements",[])}
    results={}
    reports={row.get("shot_id"):row for row in review.get("shots",[]) if isinstance(row,dict)}
    for requirement in packet.get("fov_semantic_requirements",[]):
        shot_id=requirement["shot_id"]
        row=reports.get(shot_id,{})
        checks=row.get("semantic_checks",{})
        required=("framing_adequacy","camera_position_and_view","subject_placement","perspective","focus_and_depth","in_shot_stability","fov_necessity_and_basis")
        passed=(row.get("decision")=="PASS" and row.get("design_sha256")==requirement.get("design_sha256")
                and row.get("reviewer_id")==review.get("reviewer_id") and all(checks.get(k)=="PASS" for k in required))
        results[shot_id]="PASS" if passed else "REVIEW_REQUIRED"
    return results

def compare_fov_files(shot_ir_path, compiler_packet_path, design_path=None, prompt_path=None,
                      continuity_paths=(), version_manifest_paths=(), *, expected_clip_id=None, expected_shot_numbers=None):
    """Compare actual JSON/text files. Missing evidence is OPEN; never infer conflict-free status."""
    result={"status":"PASS","checks":[]}
    def check(name,status,detail):
        result["checks"].append({"check":name,"status":status,"detail":detail})
        if status=="FAIL": result["status"]="FAIL"
        elif status=="OPEN" and result["status"]=="PASS": result["status"]="OPEN"
    try:
        with open(shot_ir_path,"r",encoding="utf-8-sig") as stream: ir=json.load(stream)
        with open(compiler_packet_path,"r",encoding="utf-8-sig") as stream: packet=json.load(stream)
    except (OSError,ValueError,TypeError) as exc:
        return {"status":"OPEN","checks":[{"check":"IR_vs_compiler_packet","status":"OPEN","detail":str(exc)}]}
    def valid_shots(obj):
        shots = obj.get("shots") if isinstance(obj, dict) else None
        if not isinstance(shots, list) or not shots:
            return False
        ids = [row.get("shot_id") for row in shots if isinstance(row, dict)]
        return (len(ids) == len(shots) and all(isinstance(i, str) and i.strip() for i in ids)
                and len(set(ids)) == len(ids))

    if not valid_shots(ir):
        check("IR_vs_compiler_packet", "FAIL", "Missing, empty or ambiguous Shot IR")
        return result
    ir_shots = {s["shot_id"]: s for s in ir["shots"]}
    shot_ids = set(ir_shots)
    if expected_shot_numbers is not None:
        expected = {"shot-" + number for number in expected_shot_numbers}
        if len(shot_ids) != len(expected) or {_prompt_key(s) for s in shot_ids} != expected:
            check("IR_identity", "FAIL", "Shot IR does not cover the DIRECT shots")
    clip_id = _project_clip(ir) or ir.get("clip_id")
    if not isinstance(clip_id, str) or not clip_id.strip():
        check("IR_identity", "OPEN", "Missing Shot IR clip ID")
        clip_id = expected_clip_id
    if expected_clip_id and expected_clip_id != clip_id:
        check("IR_identity", "FAIL", "Shot IR belongs to a different DIRECT clip")

    def check_clip(name, data):
        for value in (data.get("clip_id"), _project_clip(data)):
            if clip_id and value is not None and value != clip_id:
                check(name, "FAIL", f"Expected clip {clip_id}, found {value}")

    check_clip("IR_identity", ir)
    packet = packet if isinstance(packet, dict) else {}
    packet_ir = packet.get("normalized_shot_ir")
    name = "IR_vs_compiler_packet"
    check_clip(name, packet)
    if not isinstance(packet_ir, dict):
        check(name, "OPEN", "Compiler packet has no normalized_shot_ir")
    elif not valid_shots(packet_ir) or {s["shot_id"] for s in packet_ir["shots"]} != shot_ids:
        check(name, "FAIL", "Compiled shot IDs do not match Shot IR")
    else:
        check_clip(name, packet_ir)
        if not packet.get("clip_id") or not _project_clip(packet_ir):
            check(name, "OPEN", "Incomplete compiler clip identity")
        digest = packet.get("input_canonical_sha256")
        if not digest:
            check(name, "OPEN", "Missing compiler input digest")
        elif digest != canonical_hash(ir) or digest != canonical_hash(packet_ir):
            check(name, "FAIL", "Compiler input digest does not bind both IR records")
        for compiled in packet_ir["shots"]:
            shot_id = compiled["shot_id"]
            for field in DESIGN_FIELDS:
                if ir_shots[shot_id].get(field) != compiled.get(field):
                    check(name, "FAIL", f"{shot_id} field {field} differs")
        requirements = packet.get("fov_semantic_requirements")
        if requirements is None:
            check(name, "OPEN", "Missing compiler design digests")
        elif not valid_shots({"shots": requirements}) or {r["shot_id"] for r in requirements} != shot_ids:
            check(name, "FAIL", "Compiler design shot IDs do not match Shot IR")
        else:
            for row in requirements:
                shot_id = row["shot_id"]
                if row.get("design_sha256") != design_digest(ir_shots[shot_id]):
                    check(name, "FAIL", f"{shot_id} design digest differs")
        if not any(c["check"] == name for c in result["checks"]):
            check(name, "PASS", "Compiler identities, input digest and shot designs match Shot IR")
    if design_path:
        try:
            with open(design_path,"r",encoding="utf-8-sig") as stream: design=json.load(stream)
            if not valid_shots(design):
                raise ValueError("Missing or ambiguous design shots")
            name = "IR_vs_design_sidecar"
            check_clip(name, design)
            if {row["shot_id"] for row in design["shots"]} != shot_ids:
                check(name, "FAIL", "Design shot IDs do not match Shot IR")
            for row in design["shots"]:
                shot_id = row["shot_id"]
                if shot_id not in ir_shots:
                    continue
                source_shot = ir_shots[shot_id]
                for field in DESIGN_FIELDS:
                    if field not in row and field not in ("fov", "text_camera_design"):
                        continue
                    if row.get(field) != source_shot.get(field):
                        check(name, "FAIL", f"{shot_id} {field} differs")
                if "design_sha256" in row and row["design_sha256"] != design_digest(source_shot):
                    check(name, "FAIL", f"{shot_id} design digest differs")
            if not any(c["check"] == name for c in result["checks"]):
                check(name, "PASS", "Actual design sidecar matches Shot IR")
        except (OSError,ValueError,TypeError) as exc:
            check("IR_vs_design_sidecar","OPEN",str(exc))
    else:
        check("IR_vs_design_sidecar","OPEN","No photography design sidecar supplied")
    if prompt_path:
        try:
            with open(prompt_path,"r",encoding="utf-8-sig") as stream: prompt=stream.read()
            found = prompt_shot_blocks(prompt)
            for source_shot in ir.get("shots",[]):
                shot_id=source_shot.get("shot_id","")
                block = found.get(_prompt_key(shot_id))
                angles = {float(a or b) for a, b in ANGLE.findall(block or "")}
                value = _angle(source_shot)
                if block is None:
                    check("Shot_IR_vs_final_prompt","OPEN",f"Prompt has no explicit parseable block for {shot_id}")
                elif value is not None and (not _approved_angle(value) or angles != {value}):
                    check("Shot_IR_vs_final_prompt","FAIL",f"{shot_id} expected FOV {value}, read {sorted(angles)}")
                elif value is None and angles:
                    check("Shot_IR_vs_final_prompt","FAIL",f"{shot_id} prompt adds an unapproved numeric FOV")
                else:
                    check("Shot_IR_vs_final_prompt","PASS",f"{shot_id} actual prompt block checked")
        except (OSError,UnicodeError) as exc:
            check("Shot_IR_vs_final_prompt","OPEN",str(exc))
    else:
        check("Shot_IR_vs_final_prompt","OPEN","No final prompt file supplied")
    for path in continuity_paths:
        try:
            with open(path,"r",encoding="utf-8-sig") as stream: continuity=json.load(stream)
            if not isinstance(continuity, dict):
                raise ValueError("Invalid continuity manifest")
            check_clip("continuous_shot_segments", continuity)
            refs = continuity.get("shot_fov_refs", [])
            if not isinstance(refs, list) or not all(isinstance(row, dict) for row in refs):
                raise ValueError("Invalid segment rows")
            if not refs: check("continuous_shot_segments","OPEN",f"No segment FOV rows in {path}")
            for row in refs:
                if not isinstance(row.get("shot_id"), str) or row["shot_id"] not in shot_ids:
                    check("continuous_shot_segments", "FAIL", f"Unknown shot in {path}")
                    continue
                shot_id = row["shot_id"]
                segments = row.get("segments", [])
                if not isinstance(segments, list) or not all(isinstance(s, dict) for s in segments):
                    raise ValueError(f"Invalid segments for {shot_id}")
                values = [_angle(segment) for segment in segments]
                if values and values[0] is not None and values[0] != _angle(ir_shots[shot_id]):
                    check("continuous_shot_segments", "FAIL", f"{shot_id} initial FOV differs from Shot IR in {path}")
                    continue
                if any(not _approved_angle(value) for value in values):
                    check("continuous_shot_segments", "OPEN", f"Missing or invalid segment angles in {path}")
                    continue
                changes = [i for i in range(1, len(segments)) if values[i] != values[i-1]
                           and segments[i].get("explicit_cut") is not True
                           and segments[i].get("intentional_camera_movement") is not True]
                if changes: check("continuous_shot_segments","FAIL",f"{row.get('shot_id')} changes FOV without cut/movement in {path}")
                elif len(segments)<2: check("continuous_shot_segments","OPEN",f"{row.get('shot_id')} lacks multiple segments in {path}")
                else: check("continuous_shot_segments","PASS",f"Read actual segments for {row.get('shot_id')} in {path}")
        except (OSError,ValueError,TypeError) as exc:
            check("continuous_shot_segments","OPEN",f"{path}: {exc}")
    if not continuity_paths:
        check("continuous_shot_segments","OPEN","No continuity segment manifest supplied")
    manifests=[]
    for path in version_manifest_paths:
        try:
            with open(path,"r",encoding="utf-8-sig") as stream:
                manifest = json.load(stream)
            if not valid_shots(manifest) or not isinstance(manifest.get("clip_id"), str) or not manifest["clip_id"].strip():
                raise ValueError("No versioned shot records")
            manifests.append((path, manifest))
        except (OSError,ValueError,TypeError) as exc: check("version_manifest","OPEN",f"{path}: {exc}")
    seen = {}
    revisions = set()
    for path, manifest in manifests:
        clip, revision = manifest["clip_id"], manifest.get("revision")
        if clip == clip_id:
            if {s["shot_id"] for s in manifest["shots"]} != shot_ids:
                check("same_clip_versions", "FAIL", f"Version shot IDs differ from Shot IR in {path}")
            if isinstance(revision, str) and revision.strip():
                revisions.add(revision)
            else:
                check("same_clip_versions", "OPEN", f"Missing revision in {path}")
        for row in manifest["shots"]:
            key = clip, row["shot_id"]
            val = _angle(row)
            if val is None:
                check("version_manifest", "OPEN", f"Missing FOV for {key} in {path}")
            elif clip == clip_id and row["shot_id"] in ir_shots and val != _angle(ir_shots[row["shot_id"]]):
                check("same_clip_versions", "FAIL", f"{key} FOV differs from Shot IR in {path}")
            if key in seen and seen[key][0] != val:
                check("same_clip_versions", "FAIL", f"{key} FOV changed between {seen[key][1]} and {path}")
            else:
                seen[key] = (val, path)
    if len(revisions) < 2:
        check("same_clip_versions", "OPEN", "Need two revisions of the Shot IR clip")
    owners = {}
    for _, manifest in manifests:
        for row in manifest["shots"]:
            key = row.get("canonical_shot_id", row["shot_id"])
            if not isinstance(key, str) or not key.strip():
                check("cross_clip_shot_reuse", "OPEN", "Missing canonical shot ID")
                continue
            prior = owners.get(key)
            fingerprint = (_angle(row), row.get("source_sha256"))
            if prior and prior[0] != manifest["clip_id"] and prior[1] != fingerprint:
                check("cross_clip_shot_reuse", "FAIL", f"Conflicting cross-Clip reuse for canonical shot {key}")
            else:
                owners[key] = (manifest["clip_id"], fingerprint)
    if len({m.get("clip_id") for _,m in manifests})<2:
        check("cross_clip_shot_reuse","OPEN","Need manifests for at least two actual Clips")
    return result
def _frozen_record(source_bytes, key, supplied_shot):
    expected = HISTORICAL.get(key)
    if not expected or hashlib.sha256(source_bytes).hexdigest() != expected: return False
    data = json.loads(source_bytes.decode("utf-8"))
    frozen = next((item for item in data["shots"] if item["shot_id"] == key[1]), None)
    if frozen is None or frozen != supplied_shot: return False
    fov = frozen.get("fov", {})
    lines=source_bytes.decode("utf-8").splitlines()
    return (fov.get("value") is None and fov.get("reason") == "无已确认FOV，按景别与取景边界编译"
            and 1 <= key[2] <= len(lines) and '"无已确认FOV，按景别与取景边界编译"' in lines[key[2]-1])
def validate(clip_id, shot_id, source_line, shot, frozen_source_bytes=None, rationale=None, conflicts=(),
             packet=None, g7_review=None):
    fov = shot.get("fov", {})
    value = fov.get("value") if isinstance(fov, dict) else fov
    if conflicts: return "FAIL"
    key = (clip_id, shot_id, source_line)
    protected = next(((locator, digest) for (cid, sid, locator), digest in HISTORICAL.items() if sid == shot_id), None)
    if protected and (clip_id == "E73-05" or (frozen_source_bytes is not None and _source_contains_protected_shot(frozen_source_bytes, shot_id))):
        expected_line, expected_hash = protected
        if clip_id != "E73-05" or source_line != expected_line or value is not None or frozen_source_bytes is None:
            return "FAIL"
        if hashlib.sha256(frozen_source_bytes).hexdigest() != expected_hash:
            return "FAIL"
        if not _frozen_record(frozen_source_bytes, key, shot):
            return "FAIL"
        return "HISTORICAL_EXCEPTION_FOV_UNASSIGNED"
    classification=classify_shot(shot)
    if classification["status"]=="FAIL":
        return "FAIL"
    if classification["mode"]=="INCOMPLETE":
        return "REVIEW_REQUIRED"
    if not packet or not g7_review:
        return "REVIEW_REQUIRED"
    reviewed=g7_decision(packet,g7_review)
    return "PASS" if reviewed.get(shot_id)=="PASS" else "REVIEW_REQUIRED"
def source_bytes_match(source_line, source_bytes, key, shot):
    return source_bytes is not None and _frozen_record(source_bytes, key, shot)
def _source_contains_protected_shot(source_bytes, shot_id):
    try:
        data=json.loads(source_bytes.decode("utf-8"))
        return any(item.get("shot_id")==shot_id for item in data["shots"])
    except (ValueError, UnicodeError, KeyError, TypeError):
        return False
def _is_frozen_shot(source_bytes, shot_id, shot):
    try:
        data=json.loads(source_bytes.decode("utf-8"))
        frozen=next((item for item in data["shots"] if item["shot_id"]==shot_id),None)
        return frozen is not None and frozen==shot
    except (ValueError, UnicodeError, KeyError, TypeError):
        return False
