"""Export a lightweight, independently reviewable GPT G7 review package.

The exporter is deliberately separate from the DIRECT production runner.  It
copies only the files named by an explicit JSON specification, records the
source and purpose of every payload file before copying, and verifies both
SHA-256 hashes and ZIP CRC values after compression.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
import sqlite3
from contextlib import closing
import time
import zipfile
import zlib
from datetime import datetime, timezone
from episode_rhythm import DIRECT_CLIP_ID
from pathlib import Path


MEDIA_EXTENSIONS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"},
    "audio": {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aiff", ".opus"},
    "video": {".mp4", ".mov", ".webm", ".mkv", ".avi", ".mpeg", ".mpg", ".m4v", ".ts", ".flv"},
}
SCRIPT_VERSION = "g7-review-pack-export-v1.8"
SKILL_ROOT = Path(__file__).resolve().parents[1]
METADATA_NAMES = {
    "00_审查入口.md",
    "G7审查writing-block.md",
    "FILE_MANIFEST.csv",
    "SHA256SUMS.txt",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def crc32(path: Path) -> int:
    value = 0
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            value = zlib.crc32(block, value)
    return value & 0xFFFFFFFF


def media_kind(item):
    """Use typed evidence even when stored as .bin. Also recognize ordinary attachments."""
    kind = str(item.get("kind", "")).strip()
    if kind in MEDIA_EXTENSIONS:
        return kind
    for field in ("source", "source_path", "archive_path"):
        suffix = Path(str(item.get(field, ""))).suffix.lower()
        for media, extensions in MEDIA_EXTENSIONS.items():
            if suffix in extensions:
                return media
    return "binary" if kind == "binary" else None


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or not isinstance(spec.get("files"), list):
        raise ValueError("spec_files_required")
    manual_inputs = [item for item in spec["files"]
                     if isinstance(item, dict) and item.get("archive_path") == "g7_input_manual.txt"]
    if len(manual_inputs) != 1 or not Path(manual_inputs[0].get("source", "")).is_file():
        raise ValueError("g7_manual_input_required_once")
    if spec.get("review_scope", "FULL_G7") not in {"SCOPED_G7", "FULL_G7"}:
        raise ValueError("invalid_review_scope")
    if not spec.get("output_zip"):
        raise ValueError("spec_output_zip_required")
    episode_id = spec.get("episode_id")
    clip_ids = spec.get("clip_ids")
    if (not isinstance(episode_id, str) or not re.fullmatch(r"[^/\\:]+", episode_id)
            or spec.get("episode_complete") is not True):
        raise ValueError("complete_episode_scope_required")
    if (not isinstance(clip_ids, list) or not clip_ids
            or any(not isinstance(clip, str) or not DIRECT_CLIP_ID.fullmatch(clip)
                   or not re.fullmatch(re.escape(episode_id) + r"-\d+", clip)
                   for clip in clip_ids) or len(set(clip_ids)) != len(clip_ids)):
        raise ValueError("episode_clip_ids_invalid")
    if Path(spec["output_zip"]).name != f"{episode_id}_G7_轻量独立审查包.zip":
        raise ValueError("episode_zip_name_required")
    canonical_writing_block = SKILL_ROOT / "G7审查writing-block.md"
    supplied_writing_block = Path(spec.get("writing_block", canonical_writing_block)).expanduser().resolve()
    if not supplied_writing_block.is_file() or sha256(supplied_writing_block) != sha256(canonical_writing_block):
        raise ValueError("writing_block_must_match_candidate_contract")
    if spec.get("text_only"):
        for item in spec["files"]:
            if isinstance(item, dict) and (media := media_kind(item)):
                raise ValueError("text_only_spec_contains_" + media)
    spec["writing_block"] = str(canonical_writing_block)
    return spec


def normalize_archive_path(value: str) -> str:
    path = Path(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not value.strip():
        raise ValueError(f"invalid_archive_path:{value}")
    normalized = "/".join(part for part in path.parts if part not in ("", "."))
    if not normalized:
        raise ValueError(f"invalid_archive_path:{value}")
    return normalized


def build_records(spec: dict) -> list[dict]:
    records = []
    seen = set(METADATA_NAMES)
    for index, raw in enumerate(spec["files"], 1):
        if not isinstance(raw, dict):
            raise ValueError(f"file_spec_not_object:{index}")
        source = Path(raw.get("source", "")).expanduser()
        archive_path = normalize_archive_path(raw.get("archive_path", ""))
        if archive_path in seen:
            raise ValueError(f"duplicate_archive_path:{archive_path}")
        if not source.is_file():
            raise FileNotFoundError(str(source))
        purpose = str(raw.get("purpose", "")).strip()
        if not purpose:
            raise ValueError(f"purpose_required:{archive_path}")
        required = raw.get("required")
        if not isinstance(required, bool):
            raise ValueError(f"required_boolean_required:{archive_path}")
        kind = str(raw.get("kind", "source")).strip() or "source"
        image = media_kind(raw) == "image"
        source_hash = sha256(source)
        if raw.get("sha256", source_hash) != source_hash:
            raise ValueError("frozen_input_changed: " + archive_path)
        records.append({
            "archive_path": archive_path,
            "source_path": str(source.resolve()),
            "purpose": purpose,
            "required": required,
            "kind": kind,
            "image_included": image,
            "source_sha256": source_hash,
            "size_bytes": source.stat().st_size,
        })
        seen.add(archive_path)
    return records


def build_bound_records() -> list[dict]:
    binding_path = SKILL_ROOT / "references/G7_RULE_BINDINGS.json"
    coverage_path = SKILL_ROOT / "schemas/g7_coverage.json"
    stage_contract = SKILL_ROOT / "seedance-g7-reviewer/references/stage-contract.md"
    binding_manifest = json.loads(binding_path.read_text(encoding="utf-8-sig"))
    coverage = json.loads(coverage_path.read_text(encoding="utf-8-sig"))
    if binding_manifest.get("coverage_version") != coverage.get("coverage_version"):
        raise ValueError("g7_coverage_binding_mismatch")
    if not stage_contract.is_file():
        raise FileNotFoundError(str(stage_contract))

    required_ids = binding_manifest.get("required_rule_ids")
    rules = binding_manifest.get("rules")
    rule_ids = [item.get("id") for item in rules] if isinstance(rules, list) else []
    if (not isinstance(required_ids, list) or not isinstance(rules, list)
            or rule_ids != required_ids or len(rule_ids) != len(set(rule_ids))
            or set(required_ids) != {rule for domain in coverage['domains'] for rule in domain['rule_ids']}):
        raise ValueError("g7_rule_binding_manifest_invalid")

    records = []
    for item in rules:
        source = (SKILL_ROOT / item["path"]).resolve()
        if not source.is_file() or sha256(source) != item["sha256"]:
            raise ValueError("g7_rule_binding_mismatch:" + item["id"])
        records.append({
            "archive_path": item["path"], "source_path": str(source),
            "purpose": f"{item['id']} {item['version']} 专业规范；与创作端共用此 SHA256 绑定",
            "required": True, "kind": "bound_g7_rule", "image_included": False,
            "source_sha256": item["sha256"], "size_bytes": source.stat().st_size,
        })

    for relative_path, purpose, kind in [
        ("references/G7_RULE_BINDINGS.json", "创作端与 G7 共用的规则 ID、版本、来源和 SHA256 绑定", "g7_rule_manifest"),
        ("schemas/g7_coverage.json", "两条审核入口共用的 G7 覆盖 ID、适用范围和裁决映射", "g7_coverage_manifest"),
        ("schemas/g7_response.schema.json", "ChatGPT 外审 JSON 响应的机器校验契约", "g7_response_schema"),
        ("schemas/g7_episode_response.schema.json", "每集一个外审包的聚合 JSON 契约；reviews 逐 Clip 绑定单 Clip response", "g7_episode_response_schema"),
        ("seedance-g7-reviewer/references/stage-contract.md", "独立 Reviewer 输入、权限、输出和停止合同", "g7_stage_contract"),
    ]:
        source = (SKILL_ROOT / relative_path).resolve()
        records.append({
            "archive_path": relative_path, "source_path": str(source), "purpose": purpose,
            "required": True, "kind": kind, "image_included": False,
            "source_sha256": sha256(source), "size_bytes": source.stat().st_size,
        })
    return records


def write_entry(path: Path, spec: dict, records: list[dict]) -> None:
    attachments = {}
    for item in records:
        if media := media_kind(item):
            attachments.setdefault(media, []).append(item["archive_path"])
    scoped = spec.get("review_scope") == "SCOPED_G7"
    lines = [
        "# 00｜审查入口",
        "",
        "- G7=NOT_RUN",
        "- 正式报告顶层 zip_sha256 填写本次收到的整个 ZIP 文件的 SHA256（64 位小写十六进制）。"
        "按文件原始字节计算或核对包外 SHA256SUMS_EXTERNAL.json 的 zip.sha256。无法核实请保留待核。",
        "- 状态：等待 ChatGPT 独立审查。",
        "- 本包是只读审查资料包。审查者不得修改本包内的正式执行词、锁稿、导演依据或历史裁决。",
        ("- 定向复审输入见 `g7_input_manual.txt`。仅按 `schemas/g7_scoped_response.schema.json` 回填问题、关联影响及未决门禁。"
         if scoped else "- 按 `g7_input_manual.txt` 审核全包，使用 `schemas/g7_episode_response.schema.json` 汇总，各 Clip 按 `schemas/g7_response.schema.json` 回填。"),
        f"- 导出器：{SCRIPT_VERSION}",
        f"- 导出时间（UTC）：{utc_now()}",
        "- 历史裁决仅作为历史资料，不替代本次 G7 裁决。",
        "- SHA256SUMS.txt 与 ZIP CRC 核验由导出程序生成，供复核文件完整性。",
        "",
        "## 媒体状态",
        "",
    ]
    if spec.get("episode_id"):
        lines.extend([
            f"- 审查粒度：每集一个包，集标识 `{spec['episode_id']}`。",
            f"- 包内冻结 Clip：{', '.join(spec.get('clip_ids', []))}。",
            "",
        ])
    if not attachments:
        lines.append("- 本包为纯文字审查包，实际图片绑定未验证。")
    else:
        for media, label in (("image", "图片"), ("audio", "音频"), ("video", "视频"), ("binary", "其他二进制材料")):
            names = attachments.get(media, [])
            if names:
                lines.append(f"- 本包包含以下{label}，绑定仍等待本次独立 G7 验证。")
                lines.extend(f"  - `{name}`" for name in names)
            elif media == "image":
                lines.append("- 本包未提供图片，实际图片绑定未验证。")
    lines.extend([
        "",
        "## 审查范围",
        "",
        ("- SCOPED_G7：按意见、指定镜头、影响范围及必要接缝复核。其余 Clip 沿用索引中的冻结绑定。"
         if scoped else "- 逐 Clip、逐镜核对正式执行词、原始锁稿、分镜与表演依据、素材映射、版本绑定、历史问题和跨段接缝证据。"),
        ("- `G7审查writing-block.md` 供查阅各项专业判据。本轮按定向回填合同提交每个问题的结论、依据、剩余门禁与后续意见。"
         if scoped else "- 完整 G7 审查规范位于 ZIP 根目录 `G7审查writing-block.md`。"),
        "- 未提供的视频实帧、声音成片或实际绑定结果不得被推断为通过。",
        "- 实际音色绑定待独立核验。声音 PASS 需实际音频、角色素材映射、音色绑定核验及声音核验记录。",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def write_manifest(path: Path, records: list[dict], spec: dict) -> None:
    fields = [
        "archive_path", "source_path", "purpose", "required", "kind",
        "image_included", "source_sha256", "archive_sha256", "size_bytes",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for item in records:
            row = dict(item)
            row["archive_sha256"] = ""
            writer.writerow(row)
        writer.writerow({
            "archive_path": "G7审查writing-block.md",
            "source_path": str(Path(spec["writing_block"]).expanduser().resolve()),
            "purpose": "完整 G7 独立审查规范，必须位于 ZIP 根目录",
            "required": True,
            "kind": "g7_writing_block",
            "image_included": False,
            "source_sha256": sha256(Path(spec["writing_block"])),
            "archive_sha256": "",
            "size_bytes": Path(spec["writing_block"]).stat().st_size,
        })
        writer.writerow({
            "archive_path": "00_审查入口.md",
            "source_path": "由导出器生成",
            "purpose": "审查入口、G7=NOT_RUN 状态和外部门禁说明",
            "required": True,
            "kind": "generated_entry",
            "image_included": False,
            "source_sha256": "",
            "archive_sha256": "",
            "size_bytes": "",
        })
        writer.writerow({
            "archive_path": "FILE_MANIFEST.csv",
            "source_path": "由导出器生成",
            "purpose": "包内文件来源、用途、必要性和哈希目录",
            "required": True,
            "kind": "generated_manifest",
            "image_included": False,
            "source_sha256": "",
            "archive_sha256": "",
            "size_bytes": "",
        })
        writer.writerow({
            "archive_path": "SHA256SUMS.txt",
            "source_path": "由导出器生成",
            "purpose": "包内成员 SHA256、大小和 CRC32 校验清单",
            "required": True,
            "kind": "generated_checksums",
            "image_included": False,
            "source_sha256": "",
            "archive_sha256": "",
            "size_bytes": "",
        })


def copy_payload(stage: Path, records: list[dict], writing_block: Path, include_writing_block=False) -> None:
    for item in records:
        destination = stage / item["archive_path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item["source_path"], destination)
    if include_writing_block:
        shutil.copy2(writing_block, stage / "G7审查writing-block.md")


def write_hashes(path: Path, stage: Path, staged_shas=None) -> list[dict]:
    rows = []
    for member in sorted(stage.rglob("*")):
        if not member.is_file() or member == path:
            continue
        rows.append({
            "path": member.relative_to(stage).as_posix(),
            "sha256": (staged_shas or {}).get(member) or sha256(member),
            "size_bytes": member.stat().st_size,
            "crc32": f"{crc32(member):08x}",
        })
    lines = [
        "# SHA256 and CRC manifest",
        "# This file is self-excluded to avoid a circular hash.",
        *[f"{row['sha256']}  {row['path']}  size={row['size_bytes']}  crc32={row['crc32']}" for row in rows],
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return rows


def update_manifest_archive_hashes(path: Path, stage: Path) -> dict:
    staged_shas = {}
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    for row in rows:
        destination = stage / row["archive_path"]
        if destination.is_file() and row["archive_path"] not in {"FILE_MANIFEST.csv", "SHA256SUMS.txt"}:
            row["archive_sha256"] = sha256(destination)
            if row["source_sha256"] and row["source_sha256"] != row["archive_sha256"]:
                raise ValueError("source_changed_during_export: " + row["archive_path"])
            staged_shas[destination] = row["archive_sha256"]
            row["size_bytes"] = destination.stat().st_size
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return staged_shas


def write_timing(path: Path, started: str, timings: dict, records: list[dict], zip_path: Path) -> None:
    lines = [
        "# G7 审查包打包耗时对照报告",
        "",
        f"- 导出器：{SCRIPT_VERSION}",
        f"- 开始时间（UTC）：{started}",
        f"- 结束时间（UTC）：{utc_now()}",
        f"- 文件数（不含生成元数据）：{len(records)}",
        f"- ZIP：`{zip_path}`",
        "",
        "| 阶段 | 墙钟耗时（秒） |",
        "| --- | ---: |",
    ]
    for key, label in [
        ("preparation_wall_s", "打包前准备与文件清单"),
        ("copy_wall_s", "文件复制"),
        ("image_processing_wall_s", "图片处理"),
        ("hash_manifest_wall_s", "SHA256 清单生成"),
        ("compression_wall_s", "压缩"),
        ("hash_verification_wall_s", "哈希与 CRC 核验"),
        ("total_wall_s", "总计"),
    ]:
        lines.append(f"| {label} | {timings.get(key, 0.0):.6f} |")
    lines.extend([
        "",
        "图片处理阶段只执行显式图片文件的复制与完整性记录，未扫描或复制整个资产目录。",
        "压缩阶段使用 Python `zipfile`。哈希阶段重新计算归档成员 SHA256，并逐项比较 ZIP `ZipInfo.CRC`。",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def compress(stage: Path, output_zip: Path) -> None:
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for member in sorted(stage.rglob("*")):
            if member.is_file():
                method = zipfile.ZIP_STORED if member.suffix.lower() == ".zip" else zipfile.ZIP_DEFLATED
                archive.write(member, member.relative_to(stage).as_posix(), compress_type=method)


def verify_zip(output_zip: Path, stage: Path, hash_rows: list[dict]) -> dict:
    expected = {row["path"]: row for row in hash_rows}
    checked = 0
    with zipfile.ZipFile(output_zip, "r") as archive:
        names = {info.filename for info in archive.infolist()}
        if len(names) != len(archive.infolist()):
            raise ValueError("duplicate ZIP entry")
        for name, row in expected.items():
            if name not in names:
                raise ValueError(f"zip_member_missing:{name}")
            info = archive.getinfo(name)
            data = archive.read(name)
            actual_sha = hashlib.sha256(data).hexdigest()
            actual_crc = zlib.crc32(data) & 0xFFFFFFFF
            if actual_sha != row["sha256"]:
                raise ValueError(f"zip_sha256_mismatch:{name}")
            if actual_crc != int(row["crc32"], 16) or info.CRC != actual_crc:
                raise ValueError(f"zip_crc_mismatch:{name}")
            checked += 1
        checksum_name = "SHA256SUMS.txt"
        if checksum_name not in names:
            raise ValueError("zip_checksum_file_missing")
        checksum_data = archive.read(checksum_name)
        checksum_info = archive.getinfo(checksum_name)
        if checksum_data != (stage / checksum_name).read_bytes():
            raise ValueError("zip_hash_manifest_changed")
        if checksum_info.CRC != (zlib.crc32(checksum_data) & 0xFFFFFFFF):
            raise ValueError("zip_crc_mismatch:SHA256SUMS.txt")
        checked += 1
        expected_names = set(expected) | {checksum_name}
        if names != expected_names:
            missing = sorted(names - expected_names)
            unexpected = sorted(expected_names - names)
            raise ValueError(f"zip_member_set_mismatch:unhashed={missing}:missing={unexpected}")
    return {"members_checked": checked, "zip_sha256": sha256(output_zip), "zip_size_bytes": output_zip.stat().st_size}


def export(spec_path: Path) -> dict:
    spec = load_spec(spec_path)
    started = utc_now()
    total_tick = time.perf_counter()
    output_zip = Path(spec["output_zip"]).expanduser().resolve()
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    # Serialize writers of the same ZIP and its adjacent checksum/timing files.
    with closing(sqlite3.connect(output_zip.parent / ".g7-export.lock", timeout=120)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        with tempfile.TemporaryDirectory(dir=output_zip.parent, prefix=".g7-stage-") as scratch:
            return export_staged(spec, started, total_tick, output_zip, Path(scratch))


def export_staged(spec, started, total_tick, output_zip, scratch):
    work_root = scratch / "payload"
    work_root.mkdir()
    timings = {}

    prep_tick = time.perf_counter()
    writing_block = Path(spec["writing_block"]).expanduser().resolve()
    if not writing_block.is_file():
        raise FileNotFoundError(str(writing_block))
    if spec.get("review_index"):
        path = scratch / "review_index.json"
        path.write_text(json.dumps(spec["review_index"], ensure_ascii=False, indent=2), encoding="utf-8")
        spec["files"].append(dict(archive_path="00_集审查索引.json", source=str(path), required=True,
                                  purpose="候选和沿用版本绑定", kind="episode_review_index"))
    records = build_records(spec)
    bound_records = build_bound_records()
    if spec.get("review_scope") == "SCOPED_G7":
        schema = "schemas/g7_scoped_response.schema.json"
        path = SKILL_ROOT / schema
        bound_records.append(dict(archive_path=schema, source_path=str(path), purpose="定向复审回填合同",
                                  required=True, kind="scoped_schema", image_included=False,
                                  source_sha256=sha256(path), size_bytes=path.stat().st_size))
    by_archive_path = {item["archive_path"]: item for item in records}
    for item in bound_records:
        existing = by_archive_path.get(item["archive_path"])
        if existing is not None and existing["source_sha256"] != item["source_sha256"]:
            raise ValueError("caller_file_conflicts_with_bound_review_rule:" + item["archive_path"])
        by_archive_path[item["archive_path"]] = item
    records = list(by_archive_path.values())
    # Regenerated revision inputs may live in another staging directory. Bind their
    # logical archive names and bytes, not those ephemeral source paths or timestamps.
    identity = dict(exporter=SCRIPT_VERSION, writing_block=sha256(writing_block),
                    scope=spec.get("review_scope", "FULL_G7"), clips=spec["clip_ids"],
                    text_only=spec.get("text_only"),
                    payload=[{k: v for k, v in row.items() if k != "source_path"} for row in records])
    frozen_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    receipt = output_zip.parent / "SHA256SUMS_EXTERNAL.json"
    if output_zip.exists() or receipt.exists():
        if not receipt.is_file() or not output_zip.is_file():
            raise ValueError("incomplete previous export; select a new output directory")
        previous = json.loads(receipt.read_bytes())
        if previous.get("inputs_sha256") != frozen_id:
            raise ValueError("different frozen inputs; select a new output directory")
        if (sha256(output_zip) != previous["zip"]["sha256"]
                or previous.get("verified", {}).get("zip_sha256") != previous["zip"]["sha256"]
                or any(sha256(output_zip.parent / name) != previous["deliverables"][name]["sha256"]
                       for name in ("G7审查writing-block.md", "FILE_MANIFEST.csv", "SHA256SUMS.txt", "PACK_TIMING.md"))):
            raise ValueError("previous export integrity mismatch")
        return {"zip": str(output_zip), "zip_sha256": previous["zip"]["sha256"],
                "verified": previous["verified"], "records": len(records), "timings": {}, "reused": True}
    write_entry(work_root / "00_审查入口.md", spec, records)
    write_manifest(work_root / "FILE_MANIFEST.csv", records, spec)
    timings["preparation_wall_s"] = time.perf_counter() - prep_tick

    copy_tick = time.perf_counter()
    ordinary = [row for row in records if not row["image_included"]]
    images = [row for row in records if row["image_included"]]
    copy_payload(work_root, ordinary, writing_block, include_writing_block=True)
    timings["copy_wall_s"] = time.perf_counter() - copy_tick

    image_tick = time.perf_counter()
    copy_payload(work_root, images, writing_block)
    timings["image_processing_wall_s"] = time.perf_counter() - image_tick

    hash_manifest_tick = time.perf_counter()
    staged_shas = update_manifest_archive_hashes(work_root / "FILE_MANIFEST.csv", work_root)
    hash_rows = write_hashes(work_root / "SHA256SUMS.txt", work_root, staged_shas)
    timings["hash_manifest_wall_s"] = time.perf_counter() - hash_manifest_tick
    compression_tick = time.perf_counter()
    temporary_zip = scratch / output_zip.name
    compress(work_root, temporary_zip)
    timings["compression_wall_s"] = time.perf_counter() - compression_tick

    verification_tick = time.perf_counter()
    verified = verify_zip(temporary_zip, work_root, hash_rows)
    from g7_revision import inspect_archive
    from g7_report import review_contexts
    with zipfile.ZipFile(temporary_zip) as archive:
        members, candidates, _ = inspect_archive(archive)
        if sorted(clip for clip, _ in candidates) != sorted(spec["clip_ids"]):
            raise ValueError("candidate set does not match registered clips")
        index = (json.loads(archive.read("00_集审查索引.json"))
                 if "00_集审查索引.json" in members else {})
        scope = spec.get("review_scope", "FULL_G7")
        if index.get("review_scope", "FULL_G7") != scope:
            raise ValueError("inconsistent episode review scope")
        review_contexts(archive, members, candidates, index, scope == "SCOPED_G7")
    temporary_zip.replace(output_zip)
    timings["hash_verification_wall_s"] = time.perf_counter() - verification_tick
    timings["total_wall_s"] = time.perf_counter() - total_tick

    # Deliver metadata beside the ZIP for acceptance and archive review.
    output_root = output_zip.parent
    timing_path = output_root / "PACK_TIMING.md"
    write_timing(timing_path, started, timings, records, output_zip)
    shutil.copy2(work_root / "G7审查writing-block.md", output_root / "G7审查writing-block.md")
    shutil.copy2(work_root / "FILE_MANIFEST.csv", output_root / "FILE_MANIFEST.csv")
    shutil.copy2(work_root / "SHA256SUMS.txt", output_root / "SHA256SUMS.txt")
    external = {
        "verified": verified, "inputs_sha256": frozen_id,
        "zip": {"path": str(output_zip), "sha256": verified["zip_sha256"], "size_bytes": verified["zip_size_bytes"]},
        "deliverables": {
            name: {"path": str(output_root / name), "sha256": sha256(output_root / name)}
            for name in ("G7审查writing-block.md", "FILE_MANIFEST.csv", "SHA256SUMS.txt", "PACK_TIMING.md")
        },
    }
    (output_root / "SHA256SUMS_EXTERNAL.json").write_text(
        json.dumps(external, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"zip": str(output_zip), "zip_sha256": external["zip"]["sha256"], "verified": verified,
            "records": len(records), "timings": timings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="JSON package specification")
    args = parser.parse_args()
    try:
        print(json.dumps(export(args.spec), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
