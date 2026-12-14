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

def design_digest(shot):
    selected={key:shot.get(key) for key in ("fov","camera","framing","fov_rationale","text_camera_design","focus","depth_of_field")}
    return canonical_hash(selected)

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
                      continuity_paths=(), version_manifest_paths=()):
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
    shot_ids = {s["shot_id"] for s in ir["shots"]}
    packet_ir=packet.get("normalized_shot_ir") if isinstance(packet, dict) else None
    if not isinstance(packet_ir,dict):
        check("IR_vs_compiler_packet","OPEN","Compiler packet has no normalized_shot_ir")
    elif not valid_shots(packet_ir) or {s["shot_id"] for s in packet_ir["shots"]} != shot_ids:
        check("IR_vs_compiler_packet", "FAIL", "Compiled shot IDs do not match Shot IR")
    else:
        ir_shots={s.get("shot_id"):s for s in ir.get("shots",[])}
        packet_shots={s.get("shot_id"):s for s in packet_ir.get("shots",[])}
        for shot_id,source_shot in ir_shots.items():
            compiled=packet_shots.get(shot_id)
            if compiled is None:
                check("IR_vs_compiler_packet","FAIL",f"Missing compiled shot {shot_id}")
                continue
            for field in ("fov","camera","framing","fov_rationale","text_camera_design"):
                if source_shot.get(field)!=compiled.get(field):
                    check("IR_vs_compiler_packet","FAIL",f"{shot_id} field {field} differs")
        if result["status"]!="FAIL":
            check("IR_vs_compiler_packet","PASS","Actual IR FOV and design fields match Compiler packet")
    if design_path:
        try:
            with open(design_path,"r",encoding="utf-8-sig") as stream: design=json.load(stream)
            if not valid_shots(design):
                raise ValueError("Missing or ambiguous design shots")
            by_id={row.get("shot_id"):row for row in design.get("shots",[])}
            for shot_id,source_shot in {s.get("shot_id"):s for s in ir.get("shots",[])}.items():
                row=by_id.get(shot_id)
                if row is None:
                    check("IR_vs_design_sidecar","FAIL",f"Missing design for {shot_id}")
                    continue
                for field in ("fov","text_camera_design"):
                    if row.get(field)!=source_shot.get(field):
                        check("IR_vs_design_sidecar","FAIL",f"{shot_id} {field} differs")
            if result["status"]!="FAIL":
                check("IR_vs_design_sidecar","PASS","Actual design sidecar matches Shot IR")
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
                block=found.get(shot_id.lower().replace("_","-"))
                if block is None and re.fullmatch(r"(?:S|镜)?\d+", shot_id, re.I):
                    block = found.get("shot-" + re.search(r"\d+", shot_id)[0])
                angles = {float(a or b) for a, b in ANGLE.findall(block or "")}
                source_fov=source_shot.get("fov",{})
                value=source_fov.get("value") if isinstance(source_fov,dict) else source_fov
                if value is None:
                    camera = source_shot.get("camera") or {}
                    field = camera.get("fov") if isinstance(camera, dict) else None
                    value = field.get("value") if isinstance(field, dict) else field
                if block is None:
                    check("Shot_IR_vs_final_prompt","OPEN",f"Prompt has no explicit parseable block for {shot_id}")
                elif value is not None and (value not in APPROVED_FOV or angles != {value}):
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
            refs=continuity.get("shot_fov_refs",[])
            if not refs: check("continuous_shot_segments","OPEN",f"No segment FOV rows in {path}")
            for row in refs:
                if row.get("shot_id") not in shot_ids:
                    check("continuous_shot_segments", "FAIL", f"Unknown shot in {path}")
                    continue
                segments=row.get("segments",[])
                values=[segment.get("fov") for segment in segments]
                if any(value not in APPROVED_FOV for value in values):
                    check("continuous_shot_segments", "OPEN", f"Missing or invalid segment angles in {path}")
                    continue
                changes=[i for i in range(1,len(segments)) if values[i]!=values[i-1]
                         and not segments[i].get("explicit_cut") and not segments[i].get("intentional_camera_movement")]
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
            if not valid_shots(manifest) or not manifest.get("clip_id"):
                raise ValueError("No versioned shot records")
            manifests.append((path, manifest))
        except (OSError,ValueError,TypeError) as exc: check("version_manifest","OPEN",f"{path}: {exc}")
    seen={}
    for path,manifest in manifests:
        clip=manifest.get("clip_id"); revision=manifest.get("revision")
        for row in manifest.get("shots",[]):
            key=(clip,row.get("shot_id"))
            val=row.get("fov")
            if key in seen and seen[key][0]!=val:
                check("same_clip_versions","FAIL",f"{key} FOV changed between {seen[key][1]} and {path}")
            else: seen[key]=(val,path)
    revisions = {}
    for _, manifest in manifests:
        if manifest.get("revision"):
            revisions.setdefault(manifest["clip_id"], set()).add(manifest["revision"])
    if not any(len(rows) >= 2 for rows in revisions.values()):
        check("same_clip_versions","OPEN","Need two revisions of the same Clip")
    owners={}
    for path,manifest in manifests:
        for row in manifest.get("shots",[]):
            origin=row.get("canonical_shot_id",row.get("shot_id"))
            key=origin
            prior=owners.get(key)
            if prior and prior[0]!=manifest.get("clip_id") and (prior[1]!=row.get("fov") or prior[2]!=row.get("source_sha256")):
                check("cross_clip_shot_reuse","FAIL",f"Conflicting cross-Clip reuse for canonical shot {key}")
            else:
                owners[key]=(manifest.get("clip_id"),row.get("fov"),row.get("source_sha256"),path)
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
