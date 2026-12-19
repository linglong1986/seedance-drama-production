"""Assemble one external review package from frozen inputs and per-issue decisions."""
import difflib
import hashlib
import io
import json
import re
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

from g7_recheck import revision_context

import g7_review_pack as pack
from g7_revision import decode, issue_groups, prepare, review_scope, compare


@contextmanager
def inherited_candidate(archive, row):
    """Follow a binding into prior frozen packages only when its text is needed."""
    chain = row.get("archives", [])
    streams = []
    try:
        for member in chain:
            child = zipfile.ZipFile(io.BytesIO(archive.read(member)))
            streams.append(child)
            archive = child
        data = archive.read(row["member"])
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("inherited candidate binding mismatch: " + row["clip_id"])
        yield archive, decode(data)
    finally:
        for stream in reversed(streams):
            stream.close()


def check_revision(base, row, path, candidate, binding, args, stage, include):
    """Both assembly routes check the same baseline, candidate bytes and locked events."""
    clip, sha = row["clip_id"], binding["candidate_sha256"]
    if not candidate.strip() or row["revision"] == args.revision:
        raise ValueError(f"empty candidate or reused revision: {clip}")
    with inherited_candidate(base, row) as (origin, old):
        if "【动作与对白时间轴】" in old:
            # A revision cannot silently change locked speech or drop the timeline.
            comparison = compare(old, candidate, allow_silent=True)
            if comparison["differences"]:
                raise ValueError(f"locked dialogue changed: {clip}")
            if comparison["performance_changes"]:
                changes = stage / f"{clip}.performance.json"
                changes.write_text(json.dumps(comparison["performance_changes"], ensure_ascii=False, indent=2),
                                   encoding="utf-8")
                include(changes, "修订资料/表演变化/" + changes.name, "diff", clip + " 表演相关文字变化，需复核")
        binding["review_context_required"] = revision_context(
            origin, row, old, path, sha, args, stage, include)
    return old


def assemble_revision(args):
    index = prepare(args.package, args.response, getattr(args, "index", None))
    rows = index["candidates"] + index.get("unchanged_clips", [])
    by_clip = {row["clip_id"]: row for row in rows}
    if len(by_clip) != len(rows):
        raise ValueError("each Clip needs one explicitly selected baseline revision")
    episode = rows[0]["clip_id"].split("-")[0]
    if any(not re.fullmatch(re.escape(episode) + r"-\d+", clip) for clip in by_clip):
        raise ValueError("invalid episode binding")
    if not re.fullmatch(r"[\w.-]+", args.revision) or args.revision in (".", ".."):
        raise ValueError("invalid revision")
    findings = issue_groups(index)
    if set(findings) - by_clip.keys() or any(not row["candidate"] or "report binding mismatch" in row["attention"]
                                            for row in index["findings"]):
        raise ValueError("resolve report Clip/revision/hash binding first")
    scope = review_scope(index, args.scope)
    selected = set(by_clip) if scope == "FULL_G7" else set(findings) | set(args.impact_clip)
    if not selected or (set(args.impact_clip) | selected) - by_clip.keys():
        raise ValueError("empty scope or unknown impacted Clip")
    if any(item[0] not in selected for item in getattr(args, "gate_evidence", [])):
        raise ValueError("gate evidence refers to an unselected Clip")
    if not args.candidates.is_dir():
        raise ValueError("candidate directory required")
    paths = {}
    for path in sorted(args.candidates.rglob("*.txt")):
        clip = path.stem if path.stem != "执行词" else path.parent.name
        if clip not in selected or clip in paths or not path.resolve().is_relative_to(args.candidates.resolve()):
            raise ValueError(f"duplicate, unexpected or external candidate: {path}")
        paths[clip] = path
    if set(paths) != selected:
        raise ValueError("missing candidates: " + ", ".join(sorted(selected - paths.keys())))

    raw_decisions = args.dispositions.read_bytes()
    decisions = json.loads(raw_decisions.decode("utf-8-sig"))
    expected = {(clip, r["issue_id"]) for clip, group in findings.items() for r in group}
    if not isinstance(decisions, list):
        raise ValueError("dispositions must be an array")
    keys = [(row["clip_id"], row["issue_id"]) for row in decisions]
    if len(keys) != len(set(keys)) or set(keys) != expected:
        raise ValueError("per-issue dispositions must cover each issue exactly once")
    if any(not row.get("status") or not row.get("disposition") for row in decisions):
        raise ValueError("each disposition needs a status and a decision")

    zip_path = args.output_dir.resolve() / f"{episode}_G7_轻量独立审查包.zip"
    if zip_path == args.package.resolve():
        raise ValueError("select a new revision output directory; the baseline ZIP is frozen")

    base_member = "原始材料/上轮冻结包.zip"
    files = []
    def include(path, member, kind, purpose, digest=None):
        item = dict(source=str(path.resolve()), archive_path=member, kind=kind, purpose=purpose, required=True)
        if digest:
            item["sha256"] = digest
        files.append(item)

    include(args.package, base_member, "baseline", "上轮冻结包及依据", index["zip_sha256"])
    include(args.response, "原始材料/外审结果.json", "review_response", "原外审意见", index["report_sha256"])
    include(args.dispositions, "修订资料/逐条问题处置.json", "dispositions", "逐条处置及剩余门禁", hashlib.sha256(raw_decisions).hexdigest())
    for evidence in args.evidence:
        include(evidence, "修订资料/证据/" + evidence.name, "evidence", evidence.stem)
    current, unchanged = [], []
    manual = [f"# {episode} {args.revision}", "G7=NOT_RUN", f"review_scope={scope}",
              "原报告、逐条处置、差异和补充证据见清单。外部实证缺失的门禁保持 OPEN。",
              "DIRECT 修订以本轮依据目录下的 review_context.json 为准。按目录 ID 引用，文本带行号。"
              "旧版送模稿、后期说明与回片不能证明本轮。定向 FAIL 须附同编号 ERROR 问题，"
              "旧编号不符合格式时用 finding_id 引用正式编号。门禁 FAIL 须附 G7-12 错误。",
              "旧包 episode_rhythm.json 仅对应原版。按本轮范围、播序与新稿复核受影响的首句有效人声、逐场零对白、覆盖画面、反应与接缝。跨镜、跨场、跨 Clip 满 3 秒复核，超过 5 秒重点复核。"]
    if scope == "SCOPED_G7":
        manual.append("按 schemas/g7_scoped_response.schema.json 回填。仅复审索引 issue_ids 及关联影响。完整 Clip 供定位。跨 Clip 接缝见补充证据。")
    else:
        manual.append("按 schemas/g7_episode_response.schema.json 回填完整覆盖。原始依据见上轮冻结包，本轮版本以根索引为准。")
    with tempfile.TemporaryDirectory() as temporary, zipfile.ZipFile(args.package) as base:
        stage = Path(temporary)
        for clip, row in sorted(by_clip.items()):
            if clip not in selected:
                unchanged.append({**row, "archives": [base_member, *row.get("archives", [])]})
                continue
            path = paths[clip]
            raw = path.read_bytes()
            candidate = decode(raw)
            sha = hashlib.sha256(raw).hexdigest()
            if any(d.get("revised_candidate_sha256") is not None and str(d["revised_candidate_sha256"]).lower() != sha for d in decisions if d["clip_id"] == clip):
                raise ValueError(f"disposition candidate binding mismatch: {clip}")
            member = f"候选/{clip}/{args.revision}/正式执行词.txt"
            include(path, member, "candidate", clip + " 修订执行词", sha)
            current.append(dict(clip_id=clip, revision=args.revision, candidate_sha256=sha,
                                issue_ids=[item["issue_id"] for item in findings.get(clip, [])]))
            old = check_revision(base, row, path, candidate, current[-1], args, stage, include)
            if scope == "SCOPED_G7" and not current[-1]["review_context_required"]:
                raise ValueError("scoped review requires a DIRECT manifest: " + clip)
            diff = stage / f"{clip}.diff"
            diff.write_text("\n".join(difflib.unified_diff(old.splitlines(), candidate.splitlines(),
                            fromfile=f"{clip}/{row['revision']}", tofile=f"{clip}/{args.revision}", lineterm="")), encoding="utf-8")
            include(diff, "修订资料/差异/" + diff.name, "diff", clip + " 实际逐行差异")
            manual.extend([f"## {clip}", json.dumps([{
                k: finding.get(k) for k in ("issue_id", "shot_id", "section", "allowed_scope", "related_impact", "regression_checks")
            } for finding in findings.get(clip, [])], ensure_ascii=False), candidate])
        entry = stage / "index.json"
        entry.write_text(json.dumps(dict(episode_id=episode, review_scope=scope, clips=current,
                         unchanged_clips=unchanged, g7_state="G7=NOT_RUN"), ensure_ascii=False, indent=2), encoding="utf-8")
        include(entry, "00_集审查索引.json", "episode_review_index", "本轮及沿用版本绑定")
        manual_path = stage / "g7_input_manual.txt"
        manual_path.write_text("\n\n".join(manual), encoding="utf-8")
        include(manual_path, manual_path.name, "g7_manual_input", "本轮复审输入")
        spec = stage / "spec.json"
        spec.write_text(json.dumps(dict(episode_id=episode, clip_ids=sorted(selected), episode_complete=True,
                        review_scope=scope, text_only=not any(map(pack.media_kind, files)),
                        output_zip=str(zip_path), files=files)),
                        encoding="utf-8")
        return pack.export(spec)
