"""Local editorial seam references. No network, uploads or generative processing."""
import argparse
import hashlib
import io
import json
import sqlite3
import subprocess
from pathlib import Path

GRAY = (128, 128, 128)
ROLE = "blocking_light"
FORMAT = "seedance-seam/1"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-500:])
    return result.stdout


def probe(path):
    path = Path(path).resolve(strict=True)
    require(path.is_file(), "local_video_required")
    raw = run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
              "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(path))
    frames = json.loads(raw)["frames"]
    require(len(frames) > 1, "playable_video_required")
    return [float(f["best_effort_timestamp_time"]) for f in frames]


def frames_at(path, numbers):
    from PIL import Image
    # Decode by display index. Frame rates, B frames, audio padding and VFR do not shift the cut.
    require(numbers and sorted(set(numbers)) == numbers, "ordered_indices_required")
    filt = "select=" + "+".join("eq(n\\,%d)" % i for i in numbers)
    raw = run("ffmpeg", "-nostdin", "-v", "error", "-i", str(Path(path).resolve(strict=True)),
              "-map", "0:v:0", "-an", "-vf", filt, "-fps_mode", "passthrough", "-frames:v",
              str(len(numbers)), "-f", "image2pipe", "-vcodec", "ppm", "-pix_fmt", "rgb24", "-")
    stream = io.BytesIO(raw)
    result = []
    for n in numbers:
        require(stream.readline().strip() == b"P6", "decode_failed")
        w, h = map(int, stream.readline().split())
        require(stream.readline().strip() == b"255", "rgb8_required")
        result.append(Image.frombytes("RGB", (w, h), stream.read(w * h * 3)))
    return result


def write_png(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    require(path.suffix.lower() == ".png", "png_only")
    with path.open("xb") as stream:
        image.save(stream, format="PNG")


def sheet(video, output, tail, count, *, scene, previous, target, registry=None):
    source_sha = approved_source(scene, previous, target, video, registry)
    from PIL import Image, ImageDraw
    require(tail > 0 and 2 <= count <= 24, "invalid_sheet_window")
    times = probe(video)
    first = next(i for i, t in enumerate(times) if t >= times[-1] - tail)
    ids = sorted({round(first + (len(times)-1-first) * i / (count-1)) for i in range(count)})
    images = frames_at(video, ids)
    w, h = images[0].size
    scale = min(320/w, 365/h, 1)
    w, h = round(w*scale), round(h*scale)
    cols = min(4, len(ids))
    board = Image.new("RGB", (cols*(w+4), ((len(ids)+cols-1)//cols)*(h+25)), "#162126")
    for j, (n, pic) in enumerate(zip(ids, images)):
        x, y = j%cols*(w+4), j//cols*(h+25)
        board.paste(pic.resize((w, h)), (x, y))
        ImageDraw.Draw(board).text((x+4, y+h+3), f"#{n}  {times[n]:.3f}s", fill="white")
    require(digest(video) == source_sha, "source_changed_during_decode")
    write_png(board, output)
    return dict(local_only=True, frame_size=images[0].size, indices=ids, frames=len(times))


def paint(original, heads):
    from PIL import ImageDraw
    out = original.copy()
    draw = ImageDraw.Draw(out)
    w, h = original.size
    require(isinstance(heads, list) and heads, "head_inventory_missing")
    names = set()
    for item in heads:
        label = item["label"]
        require(isinstance(label, str) and label.strip() and label not in names, "duplicate_or_missing_head")
        names.add(label)
        x, y, r = item["circle"]
        require(all(type(n) is int for n in (x,y,r)) and 0 < r <= max(w,h), "invalid_circle")
        # Off-canvas centres are allowed for heads partly cut by the frame.
        dx, dy = max(0, -x, x-w+1), max(0, -y, y-h+1)
        require(dx*dx+dy*dy < r*r, "circle_misses_image")
        draw.ellipse((x-r, y-r, x+r, y+r), fill=GRAY)
    return out


def approved_source(scene, previous, target, video, registry):
    from seam_gate import check
    verdict = check(scene, target, extract=(video, previous), registry=registry)
    require(verdict["state"] == "EXTRACTION_ALLOWED", verdict.get("reason", "source_rejected"))
    require(digest(video) == verdict["sha256"], "source_changed")
    return verdict["sha256"]


def check_heads(count, circles, confirmed_by):
    require(type(count) is int and count >= 0 and isinstance(circles, list) and len(circles) == count,
            "head_count_mismatch")
    if count == 0:
        require(isinstance(confirmed_by, str) and confirmed_by.strip(), "human_no_heads_confirmation_required")
    else:
        require(confirmed_by is None, "conflicting_head_inventory")


def make(video, output, previous, target, index, count, circles, *, scene, registry=None, no_heads_confirmed_by=None):
    sha = approved_source(scene, previous, target, video, registry)
    require(previous and target and previous != target, "distinct_clip_ids_required")
    check_heads(count, circles, no_heads_confirmed_by)
    require(not output.exists() and not output.with_suffix(".json").exists(), "new_filename_required")
    times = probe(video)
    require(0 <= index < len(times), "frame_out_of_range")
    frame = frames_at(video, [index])[0]
    masked = paint(frame, circles) if count else frame
    require(digest(video) == sha, "source_changed_during_decode")
    write_png(masked, output)
    record = dict(format=FORMAT, source_clip=previous, target_clip=target, source_video=video.name,
                  source_sha256=sha, display_index=index, pts_s=times[index], frame_count=len(times),
                  size=list(frame.size), head_count=count, heads=circles, fill=list(GRAY),
                  image=output.name, sha256=digest(output), reference_role=ROLE)
    if not count:
        record["no_heads_confirmed_by"] = no_heads_confirmed_by
    with output.with_suffix(".json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return dict(state="NEEDS_VISUAL_REVIEW", **record)


def verify(video, sidecar, previous, target):
    from PIL import Image
    rec = json.loads(sidecar.read_text(encoding="utf-8-sig"))
    require(rec["format"] == FORMAT and rec["reference_role"] == ROLE and rec["fill"] == list(GRAY),
            "wrong_seam_format")
    require((rec["source_clip"], rec["target_clip"]) == (previous, target) and previous != target,
            "wrong_predecessor_or_target")
    require(digest(video) == rec["source_sha256"], "stale_video_reextract")
    path = sidecar.with_suffix(".png")
    require(path.name == rec["image"] and digest(path) == rec["sha256"], "image_hash_changed")
    times = probe(video)
    n = rec["display_index"]
    require(type(n) is int and 0 <= n < len(times) == rec["frame_count"] and times[n] == rec["pts_s"],
            "frame_time_mismatch")
    check_heads(rec["head_count"], rec["heads"], rec.get("no_heads_confirmed_by"))
    raw = frames_at(video, [n])[0]
    expected = paint(raw, rec["heads"]) if rec["head_count"] else raw
    with Image.open(path) as im:
        require(im.format == "PNG" and im.mode == "RGB" and im.size == raw.size and im.n_frames == 1
                and list(im.size) == rec["size"] and im.tobytes() == expected.tobytes(), "mask_pixels_changed")
    return rec


def circle(value):
    try:
        label, data = value.rsplit("=", 1)
        coords = [int(n) for n in data.split(",")]
        require(len(coords) == 3, "circle")
        return dict(label=label, circle=coords)
    except ValueError as e:
        raise argparse.ArgumentTypeError("head must be name=x,y,r in original frame pixels") from e


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="cmd", required=True)
    for mode in ("sheet", "mask", "verify"):
        p = modes.add_parser(mode)
        p.add_argument("video", type=Path)
        p.add_argument("file", type=Path, help="new .png, or existing .json for verify")
        if mode != "verify":
            p.add_argument("--registry", type=Path, required=True)
            p.add_argument("--scene", type=Path, required=True, help="ordered scene with reviewed handoffs")
        p.add_argument("--previous", required=True)
        p.add_argument("--target", required=True)
        if mode == "sheet":
            p.add_argument("--tail", type=float, default=1.5)
            p.add_argument("--count", type=int, default=8)
        if mode == "mask":
            p.add_argument("--index", type=int, required=True)
            p.add_argument("--people", type=int, required=True)
            p.add_argument("--head", type=circle, action="append", default=[])
            p.add_argument("--no-heads-confirmed-by")
    a = parser.parse_args()
    try:
        if a.cmd == "sheet":
            res = sheet(a.video, a.file, a.tail, a.count, scene=a.scene, previous=a.previous, target=a.target, registry=a.registry)
        elif a.cmd == "mask":
            res = make(a.video, a.file, a.previous, a.target, a.index, a.people, a.head, scene=a.scene,
                       registry=a.registry, no_heads_confirmed_by=a.no_heads_confirmed_by)
        else:
            rec = verify(a.video, a.file, a.previous, a.target)
            res = dict(state="PIXELS_VERIFIED", sha256=rec["sha256"], visual_review_required=True)
    except (OSError, ValueError, KeyError, TypeError, ImportError, StopIteration, sqlite3.Error) as e:
        parser.error(str(e))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
