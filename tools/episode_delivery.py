"""Plan speech, verify downloaded originals, sample frames and export external SRTs.
All paths are resolved against the local delivery manifest. No download or generation.
"""
import argparse
import csv
import os
import html
import json
import math
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import subtitle_history
from direct_pipeline import validate_duration
from seam_frame import digest, require, run
from take_binding import verify_take


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def dump(p, record):
    with p.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write("\n")


def slug(value):
    require(isinstance(value, str) and re.fullmatch(r"[\w.-]+", value) and not value.endswith("."),
            "unsafe_or_empty_id")
    return value


def seconds(t):
    require(type(t) in (float, int) and math.isfinite(t) and t >= 0, "invalid_clock")
    return round(t * 1000)


def timestamp(ms):
    h, rest = divmod(ms, 3600000)
    m, rest = divmod(rest, 60000)
    s, f = divmod(rest, 1000)
    return f"{h:02}:{m:02}:{s:02},{f:03}"


def write_srt(path, cues):
    with path.open("x", encoding="utf-8-sig", newline="\n") as out:
        for i, (start, end, text) in enumerate(cues, 1):
            require(0 <= start < end and text.strip(), "invalid_caption")
            out.write(f"{i}\n{timestamp(start)} --> {timestamp(end)}\n{text}\n\n")


def plan(path):
    spec = read(path)
    groups = spec["groups"]
    require(groups and len({slug(g["id"]).casefold() for g in groups}) == len(groups), "invalid_groups")
    for group in groups:
        require(group["clips"], "empty_group")
        seen = set()
        for c in group["clips"]:
            manifest = (path.parent / c["manifest"]).resolve(strict=True)
            m = read(manifest)
            c["manifest_path"] = str(manifest)
            c["manifest_sha256"] = digest(manifest)
            if spec.get("registry"):
                c["registry_path"] = str((path.parent / spec["registry"]).resolve())
            if "revision" in m or "version" in m or c.get("binding"):
                c["versioned"] = True
            key = slug(m["clip_id"])
            validate_duration(m["duration_s"], key)
            require(key.casefold() not in seen, "duplicate_clip")
            seen.add(key.casefold())
            c["id"], c["duration_ms"] = key, seconds(m["duration_s"])
            require(c["duration_ms"] > 0, "invalid_duration")
            c["lines"] = []
            keys = set()
            for line in m["dialogue"]:
                k = line["id"]
                require(k and k not in keys and line["speaker"] and line["text"].strip(), "invalid_speech")
                keys.add(k)
                window = line.get("time")
                a, b = map(seconds, window) if window else (None, None)
                if window:
                    require(a < b <= c["duration_ms"], "invalid_planned_window")
                c["lines"].append(dict(id=k, speaker=line["speaker"], text=line["text"],
                    kind=line.get("kind","台词"), source=line.get("screen_position","待核"),
                    plan_ms=[a,b]))
    return groups


def cue_table(groups, path):
    # A speech ledger, not an authorization to burn captions into the picture.
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["章集","段号","句号","人物","类别","声源","本段计划起","本段计划止","计划累计起","计划累计止","原句"])
        for g in groups:
            offset = 0
            for c in g["clips"]:
                for row in c["lines"]:
                    a,b = row["plan_ms"]
                    times = ["待定"]*4 if a is None else [timestamp(v) for v in (a,b,a+offset,b+offset)]
                    fields = [g["id"],c["id"],row["id"],row["speaker"],row["kind"],row["source"],*times,row["text"]]
                    w.writerow([("'" + v) if str(v).lstrip().startswith(("=","+","-","@")) else v for v in fields])
                offset += c["duration_ms"]


def picture_span(src, stream, count, origin, duration, tolerance):
    """Check actual presentation endpoints, including the last frame's display time."""
    frames = json.loads(run("ffprobe", "-v", "error", "-select_streams", str(stream["index"]),
        "-show_frames", "-show_entries", "frame=best_effort_timestamp_time,duration_time,pkt_duration_time",
        "-of", "json", str(src)))["frames"]
    require(len(frames) == count, "picture_frame_count_mismatch")
    pts = [float(frame["best_effort_timestamp_time"]) for frame in frames]
    require(all(math.isfinite(t) for t in pts) and all(a <= b for a,b in zip(pts, pts[1:])),
            "invalid_picture_timestamps")
    last = frames[-1]
    tail = float(last.get("duration_time") or last.get("pkt_duration_time") or 0)
    if tail <= 0 and len(pts) > 1:
        tail = pts[-1] - pts[-2]
    require(math.isfinite(tail) and tail > 0, "missing_last_frame_duration")
    start, end = round((pts[0]-origin)*1000), round((pts[-1]+tail-origin)*1000)
    require(abs(start) <= tolerance and abs(end-duration) <= tolerance
            and abs(end-start-duration) <= tolerance, "picture_duration_mismatch")
    if stream.get("duration"):
        require(abs(seconds(float(stream["duration"])) - duration) <= tolerance, "video_track_length")
    return [start, end]


def check_video(src, clip):
    """Report three different checks. FFmpeg and OpenCV can share the same codec backend."""
    import cv2
    require(src.is_file() and src.stat().st_size, "missing_or_empty_original")
    sha, size = digest(src), src.stat().st_size
    if clip.get("expected_bytes") is not None:
        require(size == clip["expected_bytes"], "download_size_mismatch")
    if clip.get("expected_sha256"):
        require(sha == clip["expected_sha256"].lower(), "source_hash_mismatch")
    info = json.loads(run("ffprobe","-v","error","-show_streams","-show_format","-of","json",str(src)))
    streams = info["streams"]
    vid = next((s for s in streams if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic")), None)
    require(vid and vid["width"] and vid["height"], "missing_picture")
    aud = [s for s in streams if s["codec_type"] == "audio"]
    require(aud or not (clip["lines"] or clip.get("audio_required")), "missing_expected_audio")
    duration = seconds(float(info["format"]["duration"]))
    require(duration > 0, "empty_duration")
    if clip.get("expected_size"):
        require([vid["width"],vid["height"]] == clip["expected_size"],"dimensions_mismatch")
    tolerance = clip.get("tolerance_ms", 250)
    require(type(tolerance) in (float, int) and math.isfinite(tolerance) and tolerance >= 0, "invalid_tolerance")
    require(abs(duration-clip["duration_ms"]) <= tolerance, "duration_mismatch")
    origin = float(info["format"].get("start_time", 0))
    # 1. Full video decode. Check decoded frame count against container and OpenCV.
    base = ["ffmpeg","-v","error","-nostdin","-xerror","-err_detect","explode","-i",str(src)]
    stats = run(*base,"-map","0:"+str(vid["index"]),"-an","-fps_mode","passthrough",
                "-progress","pipe:1","-nostats","-f","null","-")
    count = int(re.findall(rb"(?m)^frame=\s*(\d+)", stats)[-1])
    require(count>0 and ("nb_frames" not in vid or int(vid["nb_frames"]) == count), "frame_count_mismatch")
    span = picture_span(src, vid, count, origin, duration, tolerance)
    # 2. Decode all audio streams to PCM. Missing optional tracks are N/A, never a pass.
    audio_seconds = []
    for stream in aud:
        pcm = run(*base,"-map","0:"+str(stream["index"]),"-vn","-ac","1","-ar","16000","-f","s16le","-")
        require(len(pcm)>0, "empty_audio_decode")
        length = len(pcm)/32000
        if stream.get("duration"):
            require(abs(length-float(stream["duration"])) <= 0.25,"short_audio_decode")
        if clip["lines"] or clip.get("audio_required"):
            start = round((float(stream.get("start_time", origin)) - origin) * 1000)
            require(abs(start) <= tolerance and abs(seconds(length)-duration) <= tolerance
                    and abs(start+seconds(length)-duration) <= tolerance, "speech_track_length")
        audio_seconds.append(length)
    # 3. Second full pass, with actual presentation timestamps for sampled full-frame stills.
    from PIL import Image
    cap = cv2.VideoCapture(str(src))
    require(cap.isOpened(), "opencv_open_failed")
    targets={0, max(0,duration-125),duration//4,duration//2,duration*3//4}
    for ln in clip["lines"]:
        a,b=ln["plan_ms"]
        if a is not None:
            targets.update((a+(b-a)//4,(a+b)//2,a+3*(b-a)//4))
    # Space additional samples at most one second apart, including silent passages.
    targets.update(range(500,duration,1000))
    targets=sorted(targets)
    frames, samples, last = 0, [], -1
    try:
        while True:
            ok, pixels = cap.read()
            if not ok:
                break
            ms=round(cap.get(cv2.CAP_PROP_POS_MSEC))
            require(ms>=last and pixels.size>0, "timestamp_or_frame_error")
            if (targets and ms>=targets[0]) or frames==count-1:
                while targets and ms>=targets[0]:
                    targets.pop(0)
                im=Image.fromarray(cv2.cvtColor(pixels,cv2.COLOR_BGR2RGB))
                im.thumbnail((420,408))
                samples.append((frames,ms,im))
            frames+=1
            last=ms
    finally:
        cap.release()
    require(count==frames and (frames==1 or last>0), "opencv_frame_count_or_clock_mismatch")
    require(digest(src)==sha,"source_changed_during_check")
    return dict(sha256=sha, bytes=size, duration_ms=duration, width=vid["width"],height=vid["height"],
        video_span_ms=span, video_frames=count, cv_frames=frames, audio_s=audio_seconds, fps=vid["avg_frame_rate"],
        subtitle_streams=[s["codec_name"] for s in streams if s["codec_type"]=="subtitle"],
        source_check="SHA256" if clip.get("expected_sha256") else ("SIZE" if clip.get("expected_bytes") else "LOCAL_ONLY"),
        samples=[[n,ms] for n,ms,_ in samples]), samples


def sheets(out, name, samples):
    from PIL import Image, ImageDraw
    paths=[]
    for offset in range(0,len(samples),12):
        page = samples[offset:offset+12]
        w,h=page[0][2].size
        cols = 4 if w<h else 3
        canvas=Image.new("RGB",(cols*(w+3),math.ceil(len(page)/cols)*(h+23)),"#1d2830")
        draw=ImageDraw.Draw(canvas)
        for i,(n,t,pic) in enumerate(page):
            x,y=(i%cols)*(w+3),(i//cols)*(h+23)
            canvas.paste(pic,(x,y))
            draw.text((x+3,y+h+2),f"#{n}   {t/1000:.3f}s",fill="white")
        dest=out/f"{name}_{offset//12+1:02d}.png"
        canvas.save(dest)
        paths.append(dict(file=dest.name,sha256=digest(dest)))
    return paths


def scan(path, out):
    groups=plan(path)
    spec = read(path)
    root = (path.parent / spec["registry"]).resolve(strict=True).parent if spec.get("registry") else path.parent
    stamp = subtitle_history.start_scan(root)
    out.mkdir(parents=True,exist_ok=False)
    cue_table(groups,out/"分镜字幕表.csv")
    review={}
    failed=False
    for g in groups:
        folder=out/g["id"]
        folder.mkdir()
        review[g["id"]]={}
        for c in g["clips"]:
            try:
                verify_take(c)
                c["qc"], samples=check_video((path.parent/c["video"]).resolve(),c)
                c["qc"]["sheets"]=sheets(folder,c["id"],samples)
                c["status"]="DECODED"
                if c["qc"]["subtitle_streams"]:
                    c["status"]="FAIL_SUBTITLES_HUMAN_REVIEW"
                    failed=True
                review[g["id"]][c["id"]]=dict(sha256=c["qc"]["sha256"],burned="NOT_REVIEWED",
                    actual_ms={r["id"]:None for r in c["lines"]}, notes=[])
            except (OSError,ValueError,KeyError,IndexError,TypeError,sqlite3.Error,subprocess.SubprocessError) as e:
                c.update(status="BLOCKED",error=str(e))
                failed=True
            print(c["id"],c["status"],c.get("error",""))
    scan_path = out / "scan.json"
    dump(scan_path,dict(format="seedance-scan/2",spec_sha256=digest(path),groups=groups,history=stamp))
    for g in groups:
        for c in g["clips"]:
            if c["status"] == "FAIL_SUBTITLES_HUMAN_REVIEW":
                subtitle_gate(scan_path, g["id"], c, review[g["id"]][c["id"]])
    dump(out/"review.template.json",review)
    return int(failed)


def subtitle_gate(scan_path, group, row, review):
    """Never infer a clean picture from stream metadata or an unreviewed contact sheet."""
    q=row.get("qc",{})
    if row["status"]=="BLOCKED":
        return "BLOCKED"
    if not q or "subtitle_streams" not in q:
        return "MISSING_STREAM_CHECK"
    require(re.fullmatch("[0-9a-f]{64}",q["sha256"]), "invalid_source_sha256")
    marker=scan_path.parent/("人工复核-"+q["sha256"]+".json")
    stamp = read(scan_path).get("history")
    require(stamp, "rescan_with_project_history")
    flag=review.get("burned")
    # Stream evidence belongs to the scan. Human observations belong only to
    # the reviewed bytes, even if two versions reuse the same clip identifier.
    track = bool(q["subtitle_streams"]) or row["status"] == "FAIL_SUBTITLES_HUMAN_REVIEW"
    if review.get("sha256") != q["sha256"]:
        if not track:
            return "REVIEW_HASH_MISMATCH" if flag else "WAIT_VISUAL_REVIEW"
        review, flag = {}, "NOT_REVIEWED"
    if track or flag == "FOUND":
        state="FAIL_SUBTITLES_HUMAN_REVIEW"
    elif flag=="SUSPECTED":
        state="HOLD_SUBTITLES_HUMAN_REVIEW"
    elif marker.exists() or subtitle_history.quarantine(stamp, q["sha256"]):
        return "LOCKED_FOR_HUMAN_REVIEW"
    elif not q.get("video_span_ms"):
        return "RESCAN_PICTURE_TIMING_REQUIRED"
    elif flag!="NOT_SEEN":
        return "WAIT_VISUAL_REVIEW"
    else:
        return "SAMPLE_CHECKED" if row["status"]=="DECODED" else "BLOCKED"
    finding = dict(state=state, group=group, clip=row["id"], video=row.get("video"),
                   scan_sha256=digest(scan_path), sha256=q["sha256"], subtitle_streams=q["subtitle_streams"],
                   burned=flag, notes=review.get("notes",[]), sheets=q.get("sheets",[]))
    subtitle_history.quarantine(stamp, q["sha256"], finding)
    if not marker.exists():
        dump(marker, finding)
    return state


def audit(scan_path, reviews):
    failed=False
    for g in read(scan_path)["groups"]:
        for c in g["clips"]:
            review=reviews.get(g["id"],{}).get(c["id"],{})
            verdict=subtitle_gate(scan_path,g["id"],c,review)
            print(g["id"], c["id"], verdict)
            failed |= verdict!="SAMPLE_CHECKED"
    return int(failed)


def reviewed(scan_path, group, clip, video, review, expected, *, registry=None, require_acceptance=False):
    data=read(scan_path)
    require(data["format"]=="seedance-scan/2", "rescan_with_project_history")
    if registry:
        require(Path(data["history"]["root"]) == Path(registry).resolve().parent, "wrong_review_project")
    rows=[c for g in data["groups"] if g["id"]==group for c in g["clips"] if c["id"]==clip]
    require(len(rows)==1, "missing_or_failed_scan")
    verdict=subtitle_gate(scan_path,group,rows[0],review)
    require(verdict=="SAMPLE_CHECKED",verdict+":"+clip)
    row=rows[0]
    gate = verify_take(row, registry)
    q=row["qc"]
    require(digest(video)==q["sha256"]==review["sha256"]==expected, "stale_scan_or_review")
    require(q["video_frames"]==q["cv_frames"]>0 and q["samples"] and q["sheets"],"missing_checks")
    for sheet in q["sheets"]:
        require(digest(scan_path.parent / group / sheet["file"])==sheet["sha256"], "stale_samples")
    if require_acceptance:
        from seam_gate import verify_accepted_delivery
        verify_accepted_delivery(Path(row["registry_path"]), clip, q["sha256"], gate)
    return row


def captions(lines, actual, duration):
    require(set(actual)=={r["id"] for r in lines}, "subtitle_id_mismatch")
    cues=[]
    for row in lines:
        window=actual[row["id"]]
        require(isinstance(window,list) and len(window)==2 and all(type(t) is int for t in window),
                "listen_and_fill_actual_ms:"+row["id"])
        a,b=window
        require(0<=a<b<=duration and (not cues or a>=cues[-1][0]),"check_timing:"+row["id"])
        cues.append((a,b,row["text"]))
    return cues


def check_episode_order(group):
    """Only the final DIRECT report requires the entire bound edit. Scans can be partial."""
    from episode_rhythm import read_plan
    clips = group["clips"]
    if not clips[0].get("registry_path"):
        return
    order = [c["id"] for c in clips]
    plan_sha = None
    for clip in clips:
        manifest = Path(clip["manifest_path"])
        beats = read_plan(manifest, read(manifest))
        require(beats and beats["scope"] == "episode" and beats["edit"] == "whole_clips",
                "delivery_requires_whole_episode")
        require(plan_sha is None or beats["sha256"] == plan_sha, "inconsistent_episode_beats")
        plan_sha = beats["sha256"]
        require(order == beats["order"], "delivery_episode_order_or_coverage:" + group["id"])
    return beats["episode_id"]


def original_link(video, dest):
    # Relative to the published page, never the staging directory. On Windows a
    # source on a different drive can only be linked by its absolute file URI.
    try:
        relative = os.path.relpath(video, dest.resolve())
    except ValueError:
        return video.as_uri()
    return quote(Path(relative).as_posix())


def report(path, out, review_path):
    from tempfile import TemporaryDirectory
    scan_path=out/"scan.json"
    require(read(scan_path)["spec_sha256"]==digest(path),"changed_spec_rescan")
    reviews=read(review_path)
    require(not audit(scan_path,reviews),"未通过字幕验收，禁止交付或用于接镜")
    dest=out/"交付"
    require(not dest.exists(),"delivery_exists_use_new_run")
    esc=html.escape
    table, notes, checks=[], [], []
    total=number=0
    groups = plan(path)
    episodes = set()
    originals = []
    with TemporaryDirectory(dir=out) as temp:
        folder=Path(temp)
        for g in groups:
            key=g["id"]
            episode = check_episode_order(g)
            if episode:
                require(episode not in episodes, "duplicate_delivery_episode:" + episode)
                episodes.add(episode)
            offset=0
            whole=[]
            sub=folder/key
            sub.mkdir()
            links=[]
            for c in g["clips"]:
                cid=c["id"]
                v=(path.parent/c["video"]).resolve(strict=True)
                review=reviews[key][cid]
                row=reviewed(scan_path,key,cid,v,review,review["sha256"],require_acceptance=bool(episode))
                require(all(row[k]==val for k,val in c.items()),"changed_manifest_rescan")
                q=row["qc"]
                originals.append((v, q["sha256"]))
                length=q["duration_ms"]
                cues=captions(c["lines"],review["actual_ms"],length)
                write_srt(sub/(cid+".srt"),cues)
                whole.extend((offset+a,offset+b,txt) for a,b,txt in cues)
                offset+=length
                links.append(f'<a href="{esc(original_link(v, dest))}">{esc(cid)} · {esc(v.name)}</a>'
                             f'　<a download href="{quote(key)}/{quote(cid)}.srt">分段 SRT</a>')
                visual="抽查未见画内字幕"
                tracks="、".join(q["subtitle_streams"]) or "无"
                match={"SIZE":"来源字节数一致，已记本地 SHA-256","SHA256":"来源 SHA-256 一致",
                       "LOCAL_ONLY":"仅有本地指纹，来源未比对"}[q["source_check"]]
                sound="、".join(f"{s:.3f} 秒" for s in q["audio_s"]) or "无音轨，音频解码不适用"
                label=esc(key+" · "+cid)
                checks.append(f"<tr><td>{label}</td><td>{q['width']} × {q['height']}<br>{length/1000:.3f} 秒</td>"
                   f"<td>{match}<br>{q['bytes']:,} 字节</td><td>{q['video_frames']} 帧 / {sound} / {q['cv_frames']} 帧</td>"
                   f"<td>字幕轨　{esc(tracks)}<br>{len(q['samples'])} 帧，{visual}</td></tr>")
                for item in review["notes"]:
                    notes.append(f"<li>{label}　{esc(item)}</li>")
            write_srt(sub/"整章字幕.srt",whole)
            table.append(f'<tr><td>{esc(g.get("title",key))}</td><td>{"<br>".join(links)}</td>'
                         f'<td><a download href="{quote(key)}/整章字幕.srt">下载字幕</a>　{len(whole)} 句</td></tr>')
            total+=offset
            number+=len(links)
        scope = "整集交付" if episodes else "分镜质检，未核实正式播序和接戏验收"
        page=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>分镜原片与字幕</title><style>body{{max-width:990px;margin:5vh auto;padding:0 4%;color:#172e3b;font:16px/1.8 "Microsoft YaHei",sans-serif}}
h1{{font-size:1.5rem}}h2{{font-size:1.1rem;margin-top:2em}}table{{width:100%;text-align:left;border-collapse:collapse}}
th,td{{padding:11px 8px;border-bottom:1px solid #dde5e9}}a{{color:#0662b9}}small{{color:#466172}}.qc{{font-size:14px}}div{{overflow:auto}}</style>
<h1>分镜原片与字幕</h1><p>{scope}。{len(table)} 章集，共 <b>{number} 段原片</b>，合计 {timestamp(total).replace(",",".")}。</p>
<table><tr><th>章节 / 集</th><th>视频原片</th><th>整章字幕</th></tr>{''.join(table)}</table>
<p>原片链接指向本地文件，请保留原片与本页的相对位置。外挂字幕按锁稿原句和逐段实听时间整理，以下载文件的容器时长顺排。重新剪辑后须按成片校时。</p>
<h2>下载与解码核验</h2><div><table class="qc"><tr><th>分镜</th><th>规格</th><th>文件</th><th>视频 / 音频 / 复读</th><th>字幕检查</th></tr>{''.join(checks)}</table></div>
<small>依次为 FFmpeg 全片视频解码、各音轨解码至 PCM、OpenCV 全帧复读。后端可能相同。画内字幕仅代表所抽帧。<br>
<a href="../分镜字幕表.csv">分镜字幕表</a>　<a href="../scan.json">校验记录与抽帧时码</a>　<a href="复核.json">实听与画面复核</a></small>
<h2>建议重点检查</h2><ul>{''.join(notes) or '<li>本轮没有登记其他问题。</li>'}</ul><p>以上均未主动修改原片。</p></html>"""
        (folder/"index.html").write_text(page,encoding="utf-8")
        dump(folder/"复核.json",reviews)
        for video, expected in originals:
            require(digest(video) == expected, "source_changed_during_report")
        folder.rename(dest)
    print(dest/"index.html")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    for mode in ("plan","scan","report"):
        cmd=sub.add_parser(mode)
        cmd.add_argument("spec",type=Path)
        cmd.add_argument("out",type=Path)
        if mode=="report":
            cmd.add_argument("review",type=Path)
    check=sub.add_parser("audit")
    check.add_argument("out",type=Path)
    check.add_argument("review",type=Path)
    resolve = sub.add_parser("resolve", help="record a documented human false-positive decision")
    resolve.add_argument("out", type=Path)
    resolve.add_argument("decision", type=Path)
    a=p.parse_args()
    try:
        if a.mode == "resolve":
            print(subtitle_history.resolve_false_positive(a.out / "scan.json", a.decision))
            return 0
        if a.mode=="audit":
            return audit(a.out/"scan.json",read(a.review))
        if a.mode=="plan":
            groups=plan(a.spec)
            a.out.mkdir(parents=True,exist_ok=False)
            cue_table(groups,a.out/"分镜字幕表.csv")
        elif a.mode=="scan":
            return scan(a.spec,a.out)
        else:
            report(a.spec,a.out,a.review)
    except (OSError,ValueError,KeyError,TypeError,ImportError,sqlite3.Error) as e:
        p.error(str(e))


if __name__=="__main__":
    sys.exit(main())
