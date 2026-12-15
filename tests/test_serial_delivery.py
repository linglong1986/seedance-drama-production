"""Local integration tests. No remote service and no production assets."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import redirect_stdout
import io
import json
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import episode_delivery as ep
import seam_frame as frame
import seam_gate as gate
import asset_library
import asset_delivery


def put(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")


class CaptionTests(unittest.TestCase):
    def test_actual_ms(self):
        self.assertEqual(ep.timestamp(3600017),"01:00:00,017")
        for t in (None,[230,140],[0,1001]):
            with self.assertRaises(ValueError):
                ep.captions([{"id":"d","text":"问。"}],{"d":t},1000)

    def test_storyboard_clip_limit_applies_before_millisecond_rounding(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            put(root / "job.json", dict(groups=[dict(id="E", clips=[dict(manifest="A.json")])]))
            put(root / "A.json", dict(clip_id="A", duration_s=30, dialogue=[]))
            self.assertEqual(ep.plan(root / "job.json")[0]["clips"][0]["duration_ms"], 30000)
            put(root / "A.json", dict(clip_id="A", duration_s=30.0001, dialogue=[]))
            with self.assertRaisesRegex(ValueError, "clip_duration_exceeds_30s"):
                ep.plan(root / "job.json")

    def test_frame_role(self):
        row=dict(id="id",kind="scene",reference_role="blocking_light",asset_type="still",owner="店",
                 reference="@image1",approved_attributes=["blocking_light"])
        self.assertIn("heads_masked",asset_library.checklist(row))
        self.assertIn("光向",asset_delivery.binding_line(row))
        row["approved_attributes"].append("frame")
        with self.assertRaises(ValueError):
            asset_library.checklist(row)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires ffmpeg")
class LocalChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import cv2, PIL
        except ImportError:
            raise unittest.SkipTest("media tests need OpenCV and Pillow")
        tmp=TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base=Path(tmp.name)
        video=cls.base/"clean.mp4"
        frame.run("ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=96x128:r=10:d=1",
                  "-f","lavfi","-i","sine=frequency=500:duration=1","-c:v","mpeg4","-c:a","aac",str(video))
        srt=cls.base/"sample.srt"
        ep.write_srt(srt,[(100,700,"测试字幕")])
        frame.run("ffmpeg","-v","error","-i",str(video),"-i",str(srt),"-map","0","-map","1",
                  "-c","copy","-c:s","mov_text",str(cls.base/"with_track.mp4"))

    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p=Path(temp.name)
        self.v=self.p/"A.mp4"
        self.scene=self.p/"scene.json"
        self.plan=self.p/"plan.json"
        self.out=self.p/"qc"
        self.pic=self.p/"AB.png"
        self.review=self.p/"review.json"
        self.ledger=self.scene.with_suffix(".handoffs.json")
        put(self.scene,dict(clips=[dict(clip_id=i) for i in "ABC"]))
        put(self.p/"A.json",dict(clip_id="A",duration_s=1,dialogue=[
            dict(id="D",speaker="甲",time=[.1,.7],text="试音。")]))
        put(self.plan,dict(groups=[dict(id="E",clips=[dict(manifest="A.json",video="A.mp4")])]))
        self.circles=[dict(label="甲",circle=[45,30,15]),dict(label="画边",circle=[99,70,12])]

    def setup_scan(self, flag, video="clean.mp4"):
        shutil.copyfile(self.base/video,self.v)
        with redirect_stdout(io.StringIO()):
            code=ep.scan(self.plan,self.out)
        self.assertEqual(code,int(video!="clean.mp4"))
        self.rev=ep.read(self.out/"review.template.json")
        self.rev["E"]["A"].update(burned=flag,actual_ms={"D":[100,750]},notes=["0.20s"])
        put(self.review,self.rev)
        self.log=dict(scene_sha256=frame.digest(self.scene),clips={"A":dict(video="A.mp4",sha256=frame.digest(self.v),
            accepted=True,group="E",scan="qc/scan.json",review="review.json")},links={})
        put(self.ledger,self.log)

    def mask(self):
        return frame.make(self.v,self.pic,"A","B",8,2,self.circles,scene=self.scene)

    def sheet(self):
        return frame.sheet(self.v,self.p/"candidate.png",1,3,scene=self.scene,previous="A",target="B")

    def check_stop(self,reason):
        with patch.object(frame,"frames_at",side_effect=AssertionError("must stop before extraction")):
            for fn in (self.sheet,self.mask,lambda:gate.check(self.scene,"B")):
                with self.assertRaisesRegex(ValueError,reason):
                    fn()
        self.assertFalse((self.p/"candidate.png").exists())
        self.assertFalse(self.pic.exists())
        with redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            ep.report(self.plan,self.out,self.review)
        self.assertFalse((self.out/"交付").exists())

    def test_embedded_stream_is_rejected_even_if_samples_look_clean(self):
        self.setup_scan("NOT_SEEN","with_track.mp4")
        self.check_stop("FAIL_SUBTITLES")

    def test_burned_and_manual_lock(self):
        self.setup_scan("FOUND")
        self.check_stop("FAIL_SUBTITLES")
        self.rev["E"]["A"]["burned"]="NOT_SEEN"
        put(self.review,self.rev)
        self.check_stop("LOCKED_FOR_HUMAN_REVIEW")

    def test_suspected(self):
        self.setup_scan("SUSPECTED")
        self.check_stop("HOLD_SUBTITLES")

    def test_pending(self):
        self.setup_scan("NOT_REVIEWED")
        self.check_stop("WAIT_VISUAL_REVIEW")

    def test_missing_previous_or_acceptance(self):
        self.assertEqual(gate.check(self.scene,"A")["state"],"FIRST")
        self.assertEqual(gate.check(self.scene,"B")["state"],"WAIT")
        self.setup_scan("NOT_SEEN")
        self.log["clips"]["A"]["accepted"]=False
        put(self.ledger,self.log)
        with self.assertRaisesRegex(ValueError,"continuity_review_required"):
            self.mask()

    def test_verified_reference_cannot_bypass_late_finding(self):
        self.setup_scan("NOT_SEEN")
        self.sheet()
        rec=self.mask()
        self.log["links"]["B"]=dict(sha256=rec["sha256"],reviewed=True,frame="AB.json")
        put(self.ledger,self.log)
        self.assertEqual(gate.check(self.scene,"B")["state"],"READY_TO_BIND")
        data=dict(clip_id="B",assets=[dict(sha256=rec["sha256"],asset_type="still",kind="scene",
            approval_status="APPROVED",mapping_status="CONFIRMED",reference_role=frame.ROLE,reference="@image2")])
        self.assertEqual(gate.check(self.scene,"B",data)["state"],"FRAME_BOUND")
        data["assets"][0]["sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"wrong_frame_binding"):
            gate.check(self.scene,"B",data)
        self.log["clips"]["B"]=dict(used_frame_sha256="wrong",video="B.mp4")
        put(self.ledger,self.log)
        with self.assertRaisesRegex(ValueError,"stale_chain"):
            gate.check(self.scene,"C")
        self.rev["E"]["A"]["burned"]="FOUND"
        put(self.review,self.rev)
        with patch.object(gate,"verify",side_effect=AssertionError("do not reuse frame")):
            with self.assertRaisesRegex(ValueError,"FAIL_SUBTITLES"):
                gate.check(self.scene,"B")

    def test_group_advances_only_one_clip_after_review_and_binding(self):
        self.setup_scan("NOT_SEEN")
        rows = [dict(clip_id=c, state="G7_PENDING", canvas_gate=gate.check(self.scene, c),
                     prompt=c+".txt") for c in "ABC"]
        def progress():
            return gate.scene_frontier(self.scene, rows)

        self.assertEqual(progress()["state"], "WAIT")
        rec = self.mask()
        self.log["links"]["B"] = dict(sha256=rec["sha256"], reviewed=True, frame="AB.json")
        put(self.ledger, self.log)
        rows[1]["canvas_gate"] = gate.check(self.scene, "B")
        self.assertEqual(progress()["reason"], "READY_TO_BIND")
        data = dict(clip_id="B", assets=[dict(sha256=rec["sha256"], asset_type="still", kind="scene",
                    approval_status="APPROVED", mapping_status="CONFIRMED",
                    reference_role=frame.ROLE, reference="@image2")])
        rows[1]["canvas_gate"] = gate.check(self.scene, "B", data)
        self.assertEqual(progress(), dict(state="READY", next_clip="B"))
        self.log["clips"]["B"] = {"in_progress": True}
        put(self.ledger, self.log)
        self.assertEqual(progress(), dict(state="WAIT", reason="awaiting_video", next_clip="B"))

    def test_last_take_checked_before_group_completion(self):
        put(self.scene, dict(clips=[dict(clip_id="A")]))
        self.setup_scan("NOT_SEEN")
        rows = [dict(clip_id="A", canvas_gate=gate.check(self.scene, "A"), prompt="A.txt")]
        result = gate.scene_frontier(self.scene, rows)
        self.assertEqual(result, dict(state="COMPLETE", next_clip=None))
        self.rev["E"]["A"]["burned"] = "FOUND"
        put(self.review, self.rev)
        result = gate.scene_frontier(self.scene, rows)
        self.assertEqual(result["state"], "WAIT")
        self.assertIn("FAIL_SUBTITLES", result["reason"])

    def test_file_changed(self):
        self.setup_scan("NOT_SEEN")
        self.v.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError,"stale_scan"):
            self.mask()

    def test_original_links_and_timing(self):
        from urllib.parse import unquote
        import re
        self.v = self.p / "片 段#1&甲%.mp4"
        put(self.plan, dict(groups=[dict(id="E",clips=[dict(manifest="A.json",video=self.v.name)])]))
        self.setup_scan("NOT_SEEN")
        original = frame.digest(self.v)
        with redirect_stdout(io.StringIO()):
            ep.report(self.plan,self.out,self.review)
        folder=self.out/"交付"/"E"
        self.assertIn("00:00:00,750",(folder/"整章字幕.srt").read_text(encoding="utf-8-sig"))
        self.assertEqual((folder/"整章字幕.srt").read_bytes(), (folder/"A.srt").read_bytes())
        page = (folder.parent / "index.html").read_text()
        self.assertNotIn(".zip", page)
        self.assertFalse(list(self.out.rglob("*.zip")))
        self.assertFalse(list(self.out.rglob("*.mp4")))
        self.assertEqual(frame.digest(self.v), original)
        paths = [(folder.parent / unquote(href)).resolve() for href in re.findall(r'href="([^"]+)"', page)]
        self.assertIn(self.v.resolve(), paths)
        self.assertTrue(all(path.is_file() for path in paths))

    def test_mismatched_manual_finding_does_not_quarantine_another_file(self):
        self.setup_scan("NOT_SEEN")
        scan = self.out / "scan.json"
        for flag in ("FOUND", "SUSPECTED"):
            wrong = dict(self.rev["E"]["A"], burned=flag, sha256="a"*64)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(ep.audit(scan, {"E":{"A":wrong}}), 1)
                self.assertEqual(ep.audit(scan, self.rev), 0)
            self.assertFalse(list(self.out.glob("人工复核-*")))

    def test_short_picture_cannot_hide_behind_long_audio(self):
        frame.run("ffmpeg","-v","error","-i", str(self.base / "clean.mp4"),
                  "-f","lavfi","-i","sine=frequency=500:duration=8",
                  "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac",str(self.v))
        put(self.p/"A.json", dict(ep.read(self.p/"A.json"), duration_s=8))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ep.scan(self.plan,self.out), 1)
        row = ep.read(self.out/"scan.json")["groups"][0]["clips"][0]
        self.assertEqual(row["status"], "BLOCKED")
        self.assertEqual(row["error"], "picture_duration_mismatch")

    def test_irregular_presentation_times_include_last_frame_duration(self):
        frames = [{"best_effort_timestamp_time":t} for t in (2, 2.08, 2.23, 2.85)]
        frames[-1]["duration_time"] = "0.15"
        with patch.object(ep, "run", return_value=json.dumps({"frames":frames})):
            self.assertEqual(ep.picture_span(self.v, {"index":0}, 4, 2, 1000, 1), [0, 1000])
            with self.assertRaisesRegex(ValueError, "picture_duration_mismatch"):
                ep.picture_span(self.v, {"index":0}, 4, 1, 1000, 250)

    def test_pre_timing_scan_requires_rescan(self):
        self.setup_scan("NOT_SEEN")
        scan = self.out / "scan.json"
        data = ep.read(scan)
        del data["groups"][0]["clips"][0]["qc"]["video_span_ms"]
        put(scan, data)
        self.check_stop("RESCAN_PICTURE_TIMING_REQUIRED")

    def test_bad_download(self):
        self.v.write_bytes(b"invalid file")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ep.scan(self.plan,self.out),1)
        self.assertEqual(ep.read(self.out/"scan.json")["groups"][0]["clips"][0]["status"],"BLOCKED")

    def test_no_heads_requires_named_reviewer_and_reproducible_frame(self):
        self.setup_scan("NOT_SEEN")
        args = (self.v, self.pic, "A", "B", 8, 0, [])
        with self.assertRaisesRegex(ValueError, "human_no_heads_confirmation_required"):
            frame.make(*args, scene=self.scene)
        frame.make(*args, scene=self.scene, no_heads_confirmed_by="审片甲")
        path = self.pic.with_suffix(".json")
        rec = frame.verify(self.v, path, "A", "B")
        self.assertEqual(rec.pop("no_heads_confirmed_by"), "审片甲")
        put(path, rec)
        with self.assertRaisesRegex(ValueError, "human_no_heads_confirmation_required"):
            frame.verify(self.v, path, "A", "B")

    def test_changed_manifest_requires_rescan_even_with_same_lines(self):
        self.setup_scan("NOT_SEEN")
        path = self.p / "A.json"
        put(path, dict(ep.read(path), revision="R2"))
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "changed_manifest_rescan"):
            ep.report(self.plan, self.out, self.review)

    def test_project_lock_follows_video_until_documented_clearance_and_new_scan(self):
        from datetime import datetime, timezone
        self.setup_scan("FOUND")
        src = self.out / "scan.json"
        alt = self.p / "second"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ep.audit(src, self.rev), 1)
            self.rev["E"]["A"]["burned"] = "NOT_SEEN"
            put(self.review, self.rev)
            self.assertEqual(ep.scan(self.plan, alt), 0)
            self.assertEqual(ep.audit(alt / "scan.json", self.rev), 1)
            with self.assertRaises(ValueError):
                ep.report(self.plan, alt, self.review)
        evidence = self.p / "proof.txt"
        evidence.write_text("Reviewed every frame of synthetic blue test video.")
        decision = self.p / "decision.json"
        record = dict(sha256=frame.digest(self.v), decision="FALSE_POSITIVE",
                      evidence=evidence.name, evidence_sha256=frame.digest(evidence),
                      reviewed_at=datetime.now(timezone.utc).isoformat(), reason="incorrect selection")
        put(decision, record)
        with self.assertRaisesRegex(ValueError, "human_decision_required"):
            ep.subtitle_history.resolve_false_positive(src, decision)
        put(decision, dict(record, reviewer="审片甲"))
        self.assertEqual(ep.subtitle_history.resolve_false_positive(src, decision), "RESCAN_REQUIRED")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ep.audit(alt / "scan.json", self.rev), 1)
            fresh = self.p / "fresh"
            self.assertEqual(ep.scan(self.plan, fresh), 0)
            old = ep.read(self.review)
            old["E"]["A"]["burned"] = "FOUND"
            self.assertEqual(ep.audit(src, old), 1)
            self.assertEqual(ep.audit(fresh / "scan.json", self.rev), 0)
            old["E"]["A"]["notes"].append("new finding at 0.60s")
            self.assertEqual(ep.audit(src, old), 1)
            self.assertEqual(ep.audit(fresh / "scan.json", self.rev), 1)
