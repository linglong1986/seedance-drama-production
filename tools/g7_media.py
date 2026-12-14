"""Verify that typed gate evidence contains a decodable sample, before review."""
import shutil
import subprocess
import tempfile
from pathlib import Path

FORMATS = {
    "image": "png_pipe,jpeg_pipe,webp_pipe,gif,bmp_pipe,tiff_pipe",
    "video": "mov,matroska,webm,avi,mpeg,mpegts,flv",
    "audio": "wav,mp3,aac,flac,ogg,aiff,mov,matroska,webm,avi,mpeg,mpegts,flv",
}


def verify_media(path, kind):
    if kind not in FORMATS:
        return
    decoder = shutil.which("ffmpeg")
    if not decoder:
        raise ValueError("media evidence requires FFmpeg on PATH")
    if kind == "audio":
        output = ["-map", "0:a:0", "-frames:a", "1", "-ac", "1", "-f", "s16le"]
    else:
        output = ["-map", "0:V:0", "-frames:v", "1", "-vf", "scale=2:2", "-f", "rawvideo"]
    try:
        result = subprocess.run(
            [decoder, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
             "-format_whitelist", FORMATS[kind], "-threads", "1", "-i", str(path.resolve()),
             *output, "pipe:1"], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"media verification unavailable: {kind}") from exc
    if result.returncode or not result.stdout:
        raise ValueError(f"undecodable {kind} evidence")


def verify_archive_media(archive, members, catalog):
    """Recheck bytes from the archive, never a host path named by the report."""
    by_hash = {digest: name for name, digest in members.items()}
    verified = set()
    for row in catalog:
        key = row["kind"], row["sha256"]
        if key[0] not in FORMATS or key in verified:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.bin"
            with archive.open(by_hash[key[1]]) as src, path.open("wb") as dest:
                shutil.copyfileobj(src, dest)
            verify_media(path, key[0])
        verified.add(key)
