"""Bounded same-scene authoring. One real CLI receipt, a separate checked output per clip."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import direct_pipeline as direct
import direct_runtime as runtime
from episode_rhythm import episode_id_for_clip
from creation_rules import rule_mode
from scene_plan import require
import series_plan


def parts(packet):
    # These delimiters are literal newlines outside the JSON-encoded project text.
    intro, body = packet.split("\n轻量锁稿合同\n", 1)
    contract, rest = body.split("\n本段源依据及直接接缝\n", 1)
    return intro, contract, rest


def joint_request(packets):
    """Only the per-clip contract may differ. Do not union separate source or rule views."""
    intro, _, rest = parts(next(iter(packets.values())))
    contracts = []
    for packet in packets.values():
        start, contract, tail = parts(packet)
        require((start, tail) == (intro, rest), "scene_packet_mismatch")
        contracts.append(contract)
    prompt = (
        "同一场按下列播序一次写完，按 clip_id 分别返回。各段时间从零开始，镜号、发声、首末态和素材只取各自合同，"
        "禁止串台词、提前揭示或用「同上」省略内容。每段分别执行以下要求。\n"
        + intro + "\n按播序的独立合同\n[" + ",\n".join(contracts)
        + "]\n共用源依据及直接接缝\n" + rest
    )
    schema = dict(type="object", additionalProperties=False, required=list(packets),
                  properties={clip: runtime.CREATION_SCHEMA for clip in packets})
    return prompt, schema


class SceneWriter:
    """Short-lived buffer for one verified contiguous scene. Never persist reusable drafts."""
    def __init__(self, members, conflicts, size):
        self.members = {data["clip_id"]: data for data in members}
        self.order = list(self.members)
        self.conflicts = conflicts
        self.size = size
        self.pending = {}

    def candidates(self, args, first):
        packets = {args.clip: first.packet}
        if first.selection["mode"] != "series":
            return packets
        pos = self.order.index(args.clip)
        base = self.members[args.clip]
        for clip in self.order[pos+1:pos+self.size]:
            item = self.members[clip]
            if (clip in self.conflicts or rule_mode(item) != "series"
                    or item.get("continuity", {}).get("previous_episode")
                    or episode_id_for_clip(clip) != episode_id_for_clip(args.clip)
                    or item["assets"] != base["assets"] or item["source_files"] != base["source_files"]
                    or item.get("protected_files") != base.get("protected_files")):
                break
            rev = item.get("revision", "legacy")
            try:
                with closing(direct.connect(args.registry)) as db:
                    task = db.execute("SELECT * FROM direct_current_tasks WHERE clip=? AND revision=? AND state='QUEUED'",
                                      (clip, rev)).fetchone()
                    if not task or task["group_id"] != "scene:" + self.order[0]:
                        break
                    path = Path(task["manifest"])
                    if (direct.digest(path) != task["source_hash"] or direct.load(path) != item
                            or direct.resolve(path.parent, item["final"]).exists()
                            or runtime.run_directory(args.registry, clip, rev).exists()
                            or series_plan.preflight(item, path.parent)
                            or runtime.check_handoff(db, args.registry, episode_id_for_clip(clip), writing=task)):
                        break
                other = runtime.prepare_creation(args.registry, path, item)
                if (other.selection["mode"] != "series" or other.sources != first.sources
                        or parts(other.packet)[2] != parts(first.packet)[2]):
                    break
                packets[clip] = other.packet
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
                # The normal per-clip claim will surface the specific error in playback order.
                break
        return packets

    def write(self, args, prepared, directory, summary):
        if args.clip not in self.pending:
            packets = self.candidates(args, prepared)
            grouped = len(packets) > 1
            prompt, schema = joint_request(packets) if grouped else (prepared.packet, prepared.schema)
            raw, creator, receipt = runtime.launch(args.codex, "creation", prompt, directory, args.timeout, schema=schema)
            summary["model_tasks"].append(creator)
            if not grouped:
                return raw, creator, receipt
            output = json.loads(raw)
            fields = set(runtime.CREATION_SCHEMA["required"])
            require(isinstance(output, dict) and output.keys() == packets.keys()
                    and all(isinstance(v, dict) and v.keys() == fields and
                            all(isinstance(t, str) for t in v.values()) for v in output.values()),
                    "invalid_scene_response")
            shared = dict(clips=list(packets), context_id=creator["context_id"], input_chars=len(prompt),
                          receipt=str(receipt), receipt_sha256=direct.digest(receipt), isolation="SCENE")
            for clip, packet in packets.items():
                self.pending[clip] = (packet, output[clip], shared)
        # run_direct has now claimed this exact revision and repeated preflight. An
        # earlier blocked clip prevents its tail from ever reaching this point.
        packet, result, shared = self.pending.pop(args.clip)
        require(prepared.selection["mode"] == "series" and prepared.packet == packet, "scene_input_changed")
        receipt = Path(shared["receipt"])
        require(direct.digest(receipt) == shared["receipt_sha256"] and
                direct.receipt_context(receipt, "creation") == shared["context_id"], "scene_receipt_changed")
        summary["scene_request"] = shared
        path = directory / "loaded_bindings.json"
        direct.write(path, dict(direct.load(path), scene_request=shared))
        # The unique thread belongs to the lead row. Followers reference the actual
        # receipt without fabricating another independent context or charging twice.
        context = shared["context_id"] if args.clip == shared["clips"][0] else None
        return json.dumps(result, ensure_ascii=False), {"context_id": context}, receipt
