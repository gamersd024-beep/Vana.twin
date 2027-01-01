import os, json, base64, hashlib
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Depends, HTTPException, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from . import repo, chain, exif, mrv_gate

app = FastAPI(title="VanaTwin verification core", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("VT_ORIGINS", "").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])

bearer = HTTPBearer(auto_error=False)   # auto_error=False so that we control the 401

def user(creds: HTTPAuthorizationCredentials | None = Security(bearer)):
    """Placeholder for SSO. VT_TOKENS = {sha256(token): {"user": .., "role": ..}}"""
    who = None
    if creds and creds.scheme.lower() == "bearer":
        digest = hashlib.sha256(creds.credentials.encode()).hexdigest()
        who = json.loads(os.environ.get("VT_TOKENS", "{}")).get(digest)
    if not who:
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"})
    return who

def need(who, *roles):
    if who["role"] not in roles:
        raise HTTPException(403, "role not allowed")

def box(bbox: str):
    try:
        w, s, e, n = map(float, bbox.split(","))
        assert -180 <= w < e <= 180 and -90 <= s < n <= 90
    except (ValueError, AssertionError):
        raise HTTPException(422, "bbox must be west,south,east,north")
    return w, s, e, n

def found(x):
    if not x:
        raise HTTPException(404, "not found")
    return x

@app.get("/v1/detections")
def list_detections(bbox: str, days: int = 3, who=Depends(user)):
    with repo.connect() as db:
        since = datetime.now(timezone.utc) - timedelta(days=min(max(days, 1), 30))
        return {"provenance": "LIVE: NASA FIRMS", "last_ok_fetch": repo.last_ok_fetch(db),
                "detections": repo.detections(db, *box(bbox), since)}

@app.get("/v1/detections/{det_id}/events")
def get_events(det_id: int, who=Depends(user)):
    with repo.connect() as db:
        found(repo.detection(db, det_id))
        ev = repo.events(db, det_id)
        return {"events": ev, "chain_ok": chain.verify_chain(ev), "head": ev[-1]["hash"] if ev else chain.GENESIS}

class Transition(BaseModel):
    to_state: str
    note: str = Field("", max_length=2000)
    expected_prev_hash: str
    evidence_id: int | None = None

@app.post("/v1/detections/{det_id}/events", status_code=201)
def post_event(det_id: int, t: Transition, who=Depends(user)):
    need(who, "officer", "supervisor")
    with repo.connect() as db:
        det = found(repo.detection(db, det_id))
        try:
            return repo.append_event(db, det, t.to_state, who["user"], who["role"], t.note,
                                     t.expected_prev_hash, t.evidence_id)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))
        except RuntimeError as e:
            raise HTTPException(409, str(e))

class Photo(BaseModel):
    photo_base64: str = Field(max_length=14_000_000)

@app.post("/v1/detections/{det_id}/evidence", status_code=201)
def add_evidence(det_id: int, p: Photo, who=Depends(user)):
    need(who, "officer", "supervisor")
    try:
        raw = base64.b64decode(p.photo_base64, validate=True)
        gps, acc, taken = exif.read(raw)
    except Exception:
        raise HTTPException(422, "unreadable photo")
    with repo.connect() as db:
        det = found(repo.detection(db, det_id))
        checks = mrv_gate.check_evidence(det, gps, acc, taken)
        row = db.execute("""INSERT INTO field_evidence(detection_id,photo_sha256,gps,taken_at,officer_id,checks)
            VALUES (%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326),%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (det_id, hashlib.sha256(raw).hexdigest(), gps and gps[1], gps and gps[0], taken,
             who["user"], json.dumps(checks))).fetchone()
        if not row:
            raise HTTPException(409, "photo already used")
        return {"evidence_id": row["id"], "checks": checks}

@app.post("/v1/evidence/{evidence_id}/verify")
def verify(evidence_id: int, who=Depends(user)):
    need(who, "supervisor")
    with repo.connect() as db:
        row = db.execute("""UPDATE field_evidence SET verified_by=%s, verified_at=now()
            WHERE id=%s AND verified_by IS NULL AND officer_id<>%s RETURNING id""",
            (who["user"], evidence_id, who["user"])).fetchone()
        if not row:
            raise HTTPException(409, "missing, already verified, or your own evidence")
        return row

@app.get("/v1/parcels/{parcel_id}/gate")
def parcel_gate(parcel_id: str, who=Depends(user)):
    with repo.connect() as db:
        return found(repo.gate(db, parcel_id))

@app.post("/v1/reports", status_code=201)
def make_report(bbox: str, days: int = 3, who=Depends(user)):
    need(who, "officer", "supervisor")
    with repo.connect() as db:
        since = datetime.now(timezone.utc) - timedelta(days=min(max(days, 1), 30))
        return {"snapshot_id": repo.snapshot(db, who["user"], *box(bbox), since)}

@app.get("/v1/reports/{snapshot_id}")
def get_report(snapshot_id: str, who=Depends(user)):
    with repo.connect() as db:
        r = found(db.execute("SELECT * FROM report_snapshots WHERE id=%s", (snapshot_id,)).fetchone())
        return {**r, "integrity_ok": chain.sha256(r["body"]) == r["id"]}
