"""Project-wide, append-only review decisions keyed by original video SHA-256."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from seam_frame import digest, require


@contextmanager
def history(root, *, create=False):
    path = Path(root) / ".seedance-subtitles.sqlite"
    if not create:
        require(path.is_file(), "missing_project_subtitle_history")
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if create:
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY, sha TEXT, state TEXT, details TEXT, recorded_at TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_video ON events(sha,seq)")
            if not db.execute("SELECT 1 FROM events LIMIT 1").fetchone():
                append(db, "", "PROJECT", {"id": uuid.uuid4().hex})
        yield db


def append(db, sha, state, details):
    db.execute("INSERT INTO events(sha,state,details,recorded_at) VALUES (?,?,?,?)",
               (sha, state, json.dumps(details, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))


def start_scan(root):
    with history(root, create=True) as db:
        return dict(root=str(Path(root).resolve()), project=db.execute(
            "SELECT details FROM events WHERE seq=1").fetchone()[0],
            sequence=db.execute("SELECT MAX(seq) FROM events").fetchone()[0])


def latest(db, sha):
    return db.execute("SELECT * FROM events WHERE sha=? ORDER BY seq DESC LIMIT 1", (sha,)).fetchone()


def check_log(db, stamp):
    require(db.execute("SELECT details FROM events WHERE seq=1").fetchone()[0] == stamp["project"],
            "project_subtitle_history_changed")


def quarantine(stamp, sha, finding=None):
    """A later clearance never reopens an old scan or an already rejected take."""
    with history(stamp["root"]) as db:
        check_log(db, stamp)
        prior = latest(db, sha)
        if finding:
            # Re-reading an already adjudicated scan must not revoke a subsequent clearance.
            if prior and prior["state"] == "FALSE_POSITIVE" and prior["seq"] > stamp["sequence"]:
                cleared = json.loads(prior["details"])["finding"]
                old = db.execute("SELECT details FROM events WHERE seq=? AND sha=?", (cleared, sha)).fetchone()
                if old and json.loads(old["details"]) == finding:
                    return True
            if not prior or prior["state"] == "FALSE_POSITIVE" or (
                    prior["state"] == "SUSPECTED" and finding["burned"] == "FOUND"):
                append(db, sha, "TRACK" if finding["subtitle_streams"] else finding["burned"], finding)
            return True
        return bool(prior and (prior["state"] != "FALSE_POSITIVE" or prior["seq"] > stamp["sequence"]))


def resolve_false_positive(scan_path, decision_path):
    """Record a supplied human decision. No clearing from a NOT_SEEN checkbox."""
    scan = json.loads(scan_path.read_text(encoding="utf-8-sig"))
    decision = json.loads(decision_path.read_text(encoding="utf-8-sig"))
    sha = decision["sha256"]
    require(decision["decision"] == "FALSE_POSITIVE" and
            all(isinstance(decision.get(k), str) and decision[k].strip()
                for k in ("reviewer", "reviewed_at", "evidence", "reason")), "human_decision_required")
    when = datetime.fromisoformat(decision["reviewed_at"])
    require(when.tzinfo is not None and when <= datetime.now(timezone.utc), "invalid_review_time")
    evidence = (decision_path.parent / decision["evidence"]).resolve(strict=True)
    require(evidence.is_file() and evidence.stat().st_size and digest(evidence) == decision["evidence_sha256"],
            "review_evidence_changed")
    matches = [c["qc"] for g in scan["groups"] for c in g["clips"]
               if c.get("qc", {}).get("sha256") == sha]
    require(matches and all(not q["subtitle_streams"] for q in matches), "wrong_source_or_subtitle_track")
    stamp = scan["history"]
    with history(stamp["root"]) as db:
        check_log(db, stamp)
        prior = latest(db, sha)
        require(prior and prior["state"] in ("FOUND", "SUSPECTED")
                and json.loads(prior["details"])["scan_sha256"] == digest(scan_path)
                and when >= datetime.fromisoformat(prior["recorded_at"]), "no_matching_pending_finding")
        append(db, sha, "FALSE_POSITIVE", dict(decision, evidence=str(evidence), finding=prior["seq"]))
    return "RESCAN_REQUIRED"
