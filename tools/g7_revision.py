"""Prepare a frozen episode review index or compare two timeline dialogue tracks."""
import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from direct_dialogue import (NATURAL, QUOTE, TIME_WINDOW, align_split_dialogue, mask_visual_quotes,
                             sections_of, unrecognized_speech, voice_lines)
from direct_performance import performance_changes
import g7_review_pack
from episode_rhythm import DIRECT_CLIP_ID


def decode(raw):
    return raw.decode("utf-8-sig").replace("\r\r\n", "\n").replace("\r\n", "\n")


SUM = re.compile(r"([0-9a-f]{64})  (.+)  size=(\d+)  crc32=([0-9a-f]{8})")
CANDIDATE = re.compile(rf"clips/({DIRECT_CLIP_ID.pattern})/(?:([^/]+)/)?冻结候选/([^/]+)\.txt|"
                       rf"候选/({DIRECT_CLIP_ID.pattern})/([^/]+)/正式执行词\.txt")


REVISED = re.compile(r"(?:修订资料/)?执行词/(?:(E\d+-\d+)/)?(E\d+-\d+|执行词)\.txt")
BINDING = re.compile(r"(?:修订资料/)?版本绑定/[^/]+\.json")


def inspect_archive(archive):
    names = [i.filename for i in archive.infolist() if not i.is_dir()]
    if len(names) != len(set(names)):
        raise ValueError("duplicate archive member")
    expected = {}
    for line in decode(archive.read("SHA256SUMS.txt")).splitlines():
        if not line or line.startswith("#"):
            continue
        row = SUM.fullmatch(line)
        if not row or row[2] in expected:
            raise ValueError(f"invalid checksum entry: {line}")
        expected[row[2]] = row
    # Legacy episode bundles omit nested Clip checksum lists from the root list.
    missing = set(names) - expected.keys() - {"SHA256SUMS.txt"}
    if any(not re.fullmatch(r"clips/E\d+-\d+/SHA256SUMS\.txt", n) for n in missing) or expected.keys() - set(names):
        raise ValueError("archive and root checksum list disagree")
    revised_bindings = {}
    for member in names:
        if BINDING.fullmatch(member):
            row = json.loads(archive.read(member).decode("utf-8-sig"))
            if isinstance(row, dict) and "clip_id" in row and "candidate_sha256" in row:
                clip = row["clip_id"]
                if clip in revised_bindings:
                    raise ValueError(f"duplicate revision binding: {clip}")
                revised_bindings[clip] = row
    members = {}
    candidates = {}
    for name in names:
        raw = archive.read(name)  # ZipFile checks member CRC while reading.
        digest = hashlib.sha256(raw).hexdigest()
        row = expected.get(name)
        if row and (row[1] != digest or int(row[3]) != len(raw) or int(row[4], 16) != archive.getinfo(name).CRC):
            raise ValueError(f"checksum mismatch: {name}")
        members[name] = digest
        match = CANDIDATE.fullmatch(name)
        revised = REVISED.fullmatch(name)
        if revised:
            clip = revised[1] or revised[2]
            binding = revised_bindings.get(clip, {})
            if (revised[2] not in (clip, "执行词") or binding.get("candidate_sha256") != digest
                    or not binding.get("revision")):
                raise ValueError(f"missing or invalid revision binding: {name}")
            key = (clip, binding["revision"])
            if key in candidates:
                raise ValueError(f"duplicate candidate: {key}")
            candidates[key] = (name, decode(raw))
        elif match:
            clip = match[1] or match[4]
            revision = match[2] or match[5]
            if match[3] and match[3] != clip:
                raise ValueError(f"candidate name mismatch: {name}")
            if not revision:
                binding = json.loads(archive.read(f"clips/{clip}/版本绑定/版本绑定.json"))
                if binding["clip_id"] != clip or binding["frozen_candidate_sha256"] != digest:
                    raise ValueError(f"candidate binding mismatch: {name}")
                revision = binding["revision"]
            key = (clip, revision)
            if key in candidates:
                raise ValueError(f"duplicate candidate: {key}")
            candidates[key] = (name, decode(raw))
    if not candidates or len({c.split("-")[0] for c, rev in candidates}) != 1:
        raise ValueError("expected frozen candidates from one episode")
    if "00_集审查索引.json" in members:
        index = json.loads(archive.read("00_集审查索引.json"))
        rows = index["clips"]
        declared = {(v["clip_id"], v["revision"]): v["candidate_sha256"] for v in rows}
        if len(declared) != len(rows) or declared != {k: members[path] for k, (path, _) in candidates.items()}:
            raise ValueError("episode index candidate binding mismatch")
    return members, candidates, sorted(missing)


INDEX_VERSION = 5


def index_digest(index):
    payload = {k: v for k, v in index.items() if k != "index_sha256"}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verified_index(index):
    if (not isinstance(index, dict) or index.get("index_version") != INDEX_VERSION
            or index.get("index_sha256") != index_digest(index)
            or not all(re.fullmatch("[0-9a-f]{64}", str(index.get(k))) for k in ("zip_sha256", "report_sha256"))):
        raise ValueError("stale review index; rebuild with prepare")
    return index


def prepare(package, response, cached_path=None):
    raw_report = response.read_bytes()
    report_hash = hashlib.sha256(raw_report).hexdigest()
    with package.open("rb") as stream:
        zip_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        report = json.loads(raw_report.decode("utf-8-sig"))
        if isinstance(report, dict) and "reviews" in report and report.get("zip_sha256") != zip_hash:
            raise ValueError("report ZIP binding mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            members, candidates, legacy_checksums = inspect_archive(archive)
            episode_index = (json.loads(archive.read("00_集审查索引.json"))
                             if "00_集审查索引.json" in members else {})
            inherited = episode_index.get("unchanged_clips", [])
            from g7_report import validate_report
            validation = validate_report(archive, report, members, candidates, episode_index)
    rows = []
    declared_levels = []
    wrappers = report.get("reviews")
    if wrappers is None:
        wrappers = [{"response": report}]
    for container in [report, *[w["response"] for w in wrappers], *wrappers]:
        for key in ("review_level", "review_scope"):
            if container.get(key):
                declared_levels.append(container[key])
    seen = {}
    seen_clips = set()
    for wrapper in wrappers:
        if wrapper.get("candidate_sha256") is not None:
            key = (wrapper.get("clip_id"), wrapper.get("revision"))
            if key in seen_clips:
                raise ValueError(f"duplicate clip response: {key}")
            seen_clips.add(key)
            candidate = candidates.get(key)
            if not candidate or str(wrapper["candidate_sha256"]).lower() != members[candidate[0]]:
                raise ValueError(f"report binding mismatch: {key}")
        for ordinal, finding in enumerate(wrapper["response"]["findings"], 1):
            if validation == "INFORMAL_FINDINGS" and not finding.get("issue_id"):
                # Stable over whitespace-only report rewrites. Preserve the original report unchanged.
                raw = json.dumps([ordinal, finding], sort_keys=True, ensure_ascii=False).encode()
                finding = {**finding, "issue_id": "G7-I-LOCAL-" + hashlib.sha256(raw).hexdigest()[:16]}
            clip = finding.get("clip_id", wrapper.get("clip_id"))
            rev = finding.get("revision", wrapper.get("revision"))
            candidate = candidates.get((clip, rev))
            warnings = []
            path = None
            lines = []
            if candidate:
                path, body = candidate
                for source in (wrapper, finding):
                    if ((source.get("candidate_sha256") and str(source["candidate_sha256"]).lower() != members[path])
                            or source.get("clip_id", clip) != clip or source.get("revision", rev) != rev):
                        warnings.append("report binding mismatch")
                        break
                excerpt = finding.get("candidate_excerpt")
                if excerpt:
                    start = 0
                    while (offset := body.find(excerpt, start)) >= 0:
                        lines.append(body.count("\n", 0, offset) + 1)
                        start = offset + len(excerpt)
                if len(lines) != 1:
                    warnings.append("check locator in frozen text")
            else:
                warnings.append("clip/revision unresolved")
            issue_id = finding.get("issue_id")
            if issue_id and issue_id in seen:
                if seen[issue_id] != (clip, rev, finding):
                    raise ValueError(f"conflicting issue_id: {issue_id}")
                continue
            seen[issue_id] = (clip, rev, finding)
            rows.append({"report_row": len(rows) + 1, "finding": finding, "candidate": path,
                         "excerpt_lines": lines, "attention": warnings})
    result = {"index_version": INDEX_VERSION, "report_validation": validation, "zip_sha256": zip_hash, "report_sha256": report_hash,
            "declared_review_levels": sorted(set(declared_levels)), "unchanged_clips": inherited,
            "member_sha256": members, "legacy_checksum_lists_without_root_digest": legacy_checksums,
            "candidates": [{"clip_id": c, "revision": rev, "member": path, "sha256": members[path]}
                           for (c, rev), (path, _) in candidates.items()], "findings": rows}
    result["index_sha256"] = index_digest(result)
    # A checksum inside the index is not authoritative. Derive the scope from
    # the original report even if the supplied copy has a fresh checksum.
    if cached_path is not None and cached_path.is_file():
        cached = json.loads(cached_path.read_bytes())
        if (isinstance(cached, dict) and cached.get("index_version") == INDEX_VERSION
                and cached.get("zip_sha256") == zip_hash and cached.get("report_sha256") == report_hash
                and cached.get("index_sha256") == index_digest(cached) and cached != result):
            raise ValueError("review index conflicts with frozen report")
    return result


# Legacy locked dialogue can include a listener action after the closing brace.
# Extract the speaker before the delivery cue and preserve the quoted line exactly.
NAME = r"[\w·]+?"
SPEECH = re.compile(rf"(?P<speaker>{NAME})(?:闭唇心声|现场|台词|心声|内心|旁白|画内|画外)")
LABEL = re.compile(rf"[｜|]\s*({NAME})台词\s*(?:[（(].*?[）)])?\s*[：:]\s*$")
LEADING_NAME = re.compile(rf"({NAME})\s*[，,]")



def timeline(text):
    parts = re.split(r"(?m)^【动作与对白时间轴】[ \t]*", text)
    if len(parts) != 2:
        raise ValueError("expected one 【动作与对白时间轴】 heading")
    body = re.split(r"(?m)^【[^】\n]+】", parts[1], maxsplit=1)[0]
    records = []
    group_time = None
    for line_no, line in enumerate(body.splitlines(), parts[0].count("\n") + 1):
        # Scope this fast comparison to explicitly timed speech rows. Unknown
        # speech formats are reported with their line number for source review.
        natural = NATURAL.search(line)
        if not natural:
            line = mask_visual_quotes(line)
        speech = re.search(r"[：:]\s*(?=[{｛“「『\"])|(?=[{｛])", line)
        prefix = line[:natural.start()] if natural else line[:speech.start()] if speech else line
        windows = list(TIME_WINDOW.finditer(prefix))
        if TIME_WINDOW.fullmatch(line.strip()):
            group_time = [float(windows[-1][1]), float(windows[-1][2])]
            continue
        if windows or (not natural and not speech and line.strip()):
            group_time = None
        current_time = [float(windows[-1][1]), float(windows[-1][2])] if windows else group_time
        if not speech:
            if not natural and unrecognized_speech(line):
                raise ValueError(f"unrecognised dialogue at line {line_no}: {line}")
            if natural:
                if current_time is None or re.search(r"[「『“”」』\"{}｛｝]", natural["text"]):
                    raise ValueError(f"ambiguous dialogue at line {line_no}: {line}")
                records.append({"line": line_no, "speaker": natural["speaker"], "text": natural["text"].strip(),
                                "time": current_time, "kind": natural["kind"]})
            continue
        if current_time is None:
            raise ValueError(f"missing dialogue time at line {line_no}: {line}")
        details = line[windows[-1].end() if windows else 0:].strip(" ：:　")
        start = re.search(r"[：:]\s*(?=[{｛“「『\"])|(?=[{｛])", details)
        prefix = details[:start.start()] if start else details
        spoken = details[start.end():].strip() if start else ""
        label = LABEL.search(details[:start.end()]) if start else None
        direct_label = re.search(r"(?:^|[，,。；;｜|\s])([\w·]+?)(?:台词|心声|旁白)(?:[（(][^）)]*[）)])?\s*$", prefix)
        voice = label or direct_label or SPEECH.match(prefix)
        if not voice and re.search(r"现场|画内|画外|心声|内心|旁白", prefix):
            voice = re.match(rf"({NAME})使用.+?(?:画内|画外)", prefix) or LEADING_NAME.match(prefix)
        utterance = QUOTE.match(spoken)
        if not (voice and utterance):
            raise ValueError(f"unrecognised dialogue at line {line_no}: {line}")
        if re.search(r"[{｛]|[：:]\s*[“「『\"]", spoken[utterance.end():]):
            raise ValueError(f"ambiguous additional dialogue at line {line_no}: {line}")
        records.append({"line": line_no, "speaker": voice[1], "text": utterance[1] or utterance[2],
                        "time": current_time, "kind": natural["kind"] if natural else
                        ("心声" if "心声" in prefix or "内心" in prefix else "旁白" if "旁白" in prefix else "台词")})
    return records


def compare(before, after, *, allow_silent=False):
    baseline, revision = timeline(before), timeline(after)
    if not baseline and not revision and not allow_silent:
        raise ValueError("no recognised timed dialogue; confirm silent Clip or inspect format")
    original_count, count = len(baseline), len(revision)
    if original_count > count:
        baseline = align_split_dialogue(revision, baseline)
    else:
        revision = align_split_dialogue(baseline, revision)
    differences = []
    for index in range(max(len(baseline), len(revision))):
        old = baseline[index] if index < len(baseline) else None
        new = revision[index] if index < len(revision) else None
        if not old or not new or any(old[k] != new[k] for k in ("speaker", "text", "time", "kind")):
            differences.append({"utterance": index + 1, "before": old, "after": new})

    def profiles(text):
        return sorted(voice_lines(dict(sections_of(text)).get("声音", "")))
    old_profiles, new_profiles = profiles(before), profiles(after)
    if old_profiles and old_profiles != new_profiles:
        differences.append({"field": "fixed_voice", "before": old_profiles, "after": new_profiles})
    return {"original_count": original_count, "revised_count": count, "differences": differences,
            "performance_changes": performance_changes(before, after)}


def issue_groups(index):
    by_member = {item["member"]: item["clip_id"] for item in index["candidates"]}
    groups = {}
    for row in index["findings"]:
        item = row["finding"]
        clip = item.get("clip_id") or by_member.get(row["candidate"]) or "待定位"
        entry = dict(item)
        entry.update(report_row=row["report_row"], excerpt_lines=row["excerpt_lines"], attention=row["attention"])
        groups.setdefault(clip, []).append(entry)
    return groups


def review_scope(index, override=None):
    levels = set(index.get("declared_review_levels", [])) | {r["finding"].get("review_level") for r in index["findings"]}
    if "FULL_G7" in levels and override == "SCOPED_G7":
        raise ValueError("report requires FULL_G7")
    if override:
        return override
    if "FULL_G7" in levels:
        return "FULL_G7"
    if "SCOPED_G7" in levels and levels <= {"SCOPED_G7", "MECHANICAL"}:
        return "SCOPED_G7"
    raise ValueError("review scope unresolved; specify the approved --scope")


def revision_spec(root, index, revision, destination, scope=None, impact_clips=(), response=None):
    """Map an explicitly selected frozen delivery tree to the episode exporter."""
    verified_index(index)
    root = root.resolve(strict=True)
    destination = destination.resolve()
    if destination.is_relative_to(root):
        raise ValueError("place the package spec and ZIP outside the delivery tree")
    if not re.fullmatch(r"[\w.-]+", revision) or revision in {".", ".."}:
        raise ValueError("invalid revision")
    rows = index["candidates"] + index.get("unchanged_clips", [])
    clips = sorted({row["clip_id"] for row in rows})
    if len(rows) != len(clips):
        raise ValueError("select a unique baseline revision for every Clip")
    scope = review_scope(index, scope)
    selected = set(clips) if scope == "FULL_G7" else set(issue_groups(index)) | set(impact_clips)
    if not selected or selected - set(clips):
        raise ValueError("empty or unresolved review scope")
    if not clips or not all(re.fullmatch(r"E\d+-\d+", clip) for clip in clips):
        raise ValueError("missing or invalid episode clip IDs")
    episode = clips[0].split("-")[0]
    if any(not clip.startswith(episode + "-") for clip in clips):
        raise ValueError("one delivery tree must cover one episode")
    manual = root / "g7_input_manual.txt"
    manual_text = decode(manual.read_bytes())
    candidates = {}
    bindings = []
    parent_member = None
    purposes = {"依据": "修订所用锁稿、专业规则与历史依据", "原始材料": "冻结外审输入及意见原件",
                "差异": "执行词修订差异", "核验": "版本绑定与核验记录"}
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        top = relative.parts[0]
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"source outside delivery tree: {relative}")
        if any(part.endswith("_staging") or part == "__pycache__" for part in relative.parts):
            raise ValueError(f"select a curated delivery tree, found working files: {relative}")
        if g7_review_pack.media_kind({"source": path}):
            raise ValueError(f"use an explicit media spec for {relative}")
        if top in g7_review_pack.METADATA_NAMES or top in {"PACK_TIMING.md", "SHA256SUMS_EXTERNAL.json"}:
            raise ValueError(f"found exporter metadata in frozen inputs: {relative}")
        arc = "修订资料/" + relative.as_posix()
        kind = "revision_support"
        purpose = purposes.get(top, path.stem)
        if path == manual:
            arc, kind, purpose = "g7_input_manual.txt", "g7_manual_input", "整集外审实际输入"
        elif top == "执行词" and path.suffix.lower() == ".txt":
            clip = relative.parts[1] if len(relative.parts) == 3 else path.stem
            if clip not in selected or clip in candidates or (path.stem not in (clip, "执行词")):
                raise ValueError(f"ambiguous or unexpected candidate: {relative}")
            candidate = decode(path.read_bytes()).strip()
            if not candidate or candidate not in manual_text:
                raise ValueError(f"root manual does not include frozen text for {clip}")
            candidates[clip] = path
            arc = f"候选/{clip}/{revision}/正式执行词.txt"
            bindings.append(dict(clip_id=clip, revision=revision, candidate_sha256=g7_review_pack.sha256(path),
                                 issue_ids=[item["issue_id"] for item in issue_groups(index).get(clip, [])]))
            purpose, kind = f"{clip} 修订版执行词", "revised_candidate"
        sha = g7_review_pack.sha256(path)
        if path.suffix.lower() == ".zip" and sha == index["zip_sha256"]:
            parent_member = arc
            baseline = path
        files.append(dict(source=str(path), archive_path=arc, kind=kind, purpose=purpose, required=True, sha256=sha))
    if candidates.keys() != selected:
        raise ValueError("missing frozen candidate(s): " + ", ".join(sorted(selected - candidates.keys())))
    if not parent_member:
        raise ValueError("include the indexed baseline ZIP to recheck revisions")
    if response is None:
        response = next((Path(f["source"]) for f in files if f["sha256"] == index["report_sha256"]), None)
    if response is None or prepare(baseline, response) != index:
        raise ValueError("index does not match baseline and original report; supply --response")
    from g7_assemble import check_revision
    by_clip = {row["clip_id"]: row for row in rows}
    destination.parent.mkdir(parents=True, exist_ok=True)
    inputs = destination.with_name(destination.name + ".inputs")
    if inputs.exists() or destination.exists():
        raise ValueError("select a new destination for this frozen spec")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp, zipfile.ZipFile(baseline) as base:
        stage = Path(tmp) / "inputs"
        stage.mkdir()

        def include(source, member, kind, purpose, digest=None):
            target = inputs / source.relative_to(stage)
            files.append(dict(source=str(target), archive_path=member, kind=kind, purpose=purpose,
                              required=True, sha256=digest or g7_review_pack.sha256(source)))

        for binding in bindings:
            clip = binding["clip_id"]
            path = candidates[clip]
            check_revision(base, by_clip[clip], path, decode(path.read_bytes()), binding,
                           argparse.Namespace(revision=revision), stage, include)
            if scope == "SCOPED_G7" and not binding["review_context_required"]:
                raise ValueError("scoped review requires a DIRECT manifest: " + clip)
        stage.rename(inputs)
    unchanged = []
    for row in rows:
        if row["clip_id"] not in selected:
            unchanged.append({**row, "archives": [parent_member, *row.get("archives", [])]})
    review_index = dict(episode_id=episode, review_scope=scope, clips=bindings,
                        unchanged_clips=unchanged, g7_state="G7=NOT_RUN")
    return dict(episode_id=episode, clip_ids=sorted(selected), episode_complete=True, revision=revision,
                review_index=review_index, review_scope=scope,
                text_only=True, writing_block=str(g7_review_pack.SKILL_ROOT / "G7审查writing-block.md"),
                output_zip=str(destination.parent / f"{episode}_G7_轻量独立审查包.zip"), files=files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("package", type=Path)
    p.add_argument("response", type=Path)
    p.add_argument("output", type=Path)
    d = commands.add_parser("dialogue")
    d.add_argument("original", type=Path)
    d.add_argument("revised", type=Path)
    issues = commands.add_parser("issues", help="show indexed findings grouped by Clip")
    issues.add_argument("index", type=Path)
    issues.add_argument("--clip")
    spec = commands.add_parser("spec", help="build an episode spec from a curated frozen text delivery tree")
    spec.add_argument("root", type=Path)
    spec.add_argument("index", type=Path)
    spec.add_argument("revision")
    spec.add_argument("output", type=Path)
    spec.add_argument("--response", type=Path, help="original report if not included in delivery tree")
    spec.add_argument("--scope", choices=("SCOPED_G7", "FULL_G7"))
    spec.add_argument("--impact-clip", action="append", default=[])
    assemble = commands.add_parser("assemble", help="build and verify a revision ZIP directly from a frozen package and reviewed edits")
    assemble.add_argument("package", type=Path)
    assemble.add_argument("response", type=Path)
    assemble.add_argument("candidates", type=Path, help="directory of revised Clip text files")
    assemble.add_argument("dispositions", type=Path, help="JSON array of per-issue decisions")
    assemble.add_argument("revision")
    assemble.add_argument("output_dir", type=Path)
    assemble.add_argument("--index", type=Path, help="cross-check an existing index for the same ZIP and report")
    assemble.add_argument("--scope", choices=("SCOPED_G7", "FULL_G7"))
    assemble.add_argument("--impact-clip", action="append", default=[])
    assemble.add_argument("--evidence", type=Path, action="append", default=[])
    assemble.add_argument("--gate-evidence", nargs=4, metavar=("CLIP", "ID", "KIND", "FILE"),
                          action="append", default=[], help="bind typed evidence to this revision of one Clip")
    p.add_argument("--tasks-dir", type=Path, help="write per-Clip findings and original frozen text")
    args = parser.parse_args()
    if args.action == "assemble":
        from g7_assemble import assemble_revision
        result = assemble_revision(args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.action == "issues":
        groups = issue_groups(verified_index(json.loads(args.index.read_bytes())))
        if args.clip:
            groups = {args.clip: groups[args.clip]}
        print(json.dumps(groups, ensure_ascii=False, indent=2))
        return 0
    if args.action == "spec":
        result = revision_spec(args.root, json.loads(args.index.read_bytes()), args.revision, args.output, args.scope, args.impact_clip, args.response)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        print(f"{len(result['clip_ids'])} clips, {len(result['files'])} delivery files")
        return 0
    if args.action == "dialogue":
        result = compare(decode(args.original.read_bytes()), decode(args.revised.read_bytes()))
        print(json.dumps(result, ensure_ascii=False))
        return int(bool(result["differences"]))
    data = prepare(args.package, args.response, args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output.exists():
        if json.loads(args.output.read_bytes()) != data:
            raise ValueError("existing index belongs to different input or index version; select a new path")
    else:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    if args.tasks_dir:
        groups = issue_groups(data)
        with zipfile.ZipFile(args.package) as archive:
            for row in data["candidates"]:
                clip = row["clip_id"]
                if clip in groups:
                    content = dict(binding=row, issues=groups[clip],
                                   frozen_text=decode(archive.read(row["member"])))
                    args.tasks_dir.mkdir(parents=True, exist_ok=True)
                    target = args.tasks_dir / f"{clip}-{hashlib.sha256(row['revision'].encode()).hexdigest()[:10]}.json"
                    if target.exists():
                        if json.loads(target.read_bytes()) != content:
                            raise ValueError(f"existing task differs: {target}")
                    else:
                        with target.open("x", encoding="utf-8") as stream:
                            json.dump(content, stream, ensure_ascii=False, indent=2)
    print(data["report_validation"])
    print(f"{len(data['findings'])} findings, {len(data['candidates'])} candidates, {len(data['member_sha256'])} members")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as error:
        sys.exit(str(error))
