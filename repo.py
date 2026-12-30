"""All SQL. Containment and distance are computed by PostGIS on geography (metres)."""
import os, json
from datetime import datetime, timezone
import psycopg
from psycopg.rows import dict_row
from . import chain, ingest, attribution, mrv_gate

def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)

def record_run(db, bbox, days, text, rows, error=None):
    run = db.execute("""INSERT INTO ingestion_runs(sensor,bbox,day_range,status,payload_sha256,raw_payload,row_count,error)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (ingest.SENSOR, bbox, days, "failed" if error else "ok",
         chain.sha256(text) if text else None, text, len(rows), error)).fetchone()["id"]
    for d in rows:
        db.execute("""INSERT INTO detections(dedup_key,first_run_id,sensor,acquired_at,geom,frp_mw,confidence)
            VALUES (%(dedup_key)s,%(run)s,%(sensor)s,%(acquired_at)s,ST_SetSRID(ST_MakePoint(%(lon)s,%(lat)s),4326),
            %(frp)s,%(confidence)s) ON CONFLICT (dedup_key) DO NOTHING""", {**d, "run": run})
        db.execute("""INSERT INTO run_detections SELECT %s,id FROM detections WHERE dedup_key=%s
            ON CONFLICT DO NOTHING""", (run, d["dedup_key"]))
    recent = db.execute("""SELECT dedup_key, acquired_at, ST_Y(geom) lat, ST_X(geom) lon FROM detections
        WHERE acquired_at > now() - interval '7 days'""").fetchall()
    for r in ingest.cluster(recent):
        db.execute("UPDATE detections SET cluster_id=%s WHERE dedup_key=%s", (r["cluster_id"], r["dedup_key"]))

SELECT = """SELECT d.id, d.dedup_key, d.cluster_id, d.sensor, d.acquired_at, d.frp_mw, d.confidence,
  ST_Y(d.geom) lat, ST_X(d.geom) lon, r.fetched_at, r.payload_sha256,
  p.id::text parcel_id, p.name parcel_name, p.authority, p.km, p.inside,
  (SELECT count(DISTINCT (o.acquired_at AT TIME ZONE 'UTC')::date) FROM detections o
     WHERE ST_DWithin(o.geom::geography, d.geom::geography, 375)) persistence_days
 FROM detections d JOIN ingestion_runs r ON r.id=d.first_run_id
 LEFT JOIN LATERAL (SELECT id,name,authority, ST_Distance(geom::geography,d.geom::geography)/1000 km,
     ST_Covers(geom,d.geom) inside FROM parcels
     WHERE valid_from<=current_date AND (valid_to IS NULL OR valid_to>=current_date)
     ORDER BY ST_Distance(geom::geography,d.geom::geography) LIMIT 1) p ON true"""

def _decorate(d):
    d["severity"] = attribution.severity(d["frp_mw"], d["confidence"], d["km"])
    d["attribution"] = attribution.attribute(d["frp_mw"], d["confidence"], d["persistence_days"],
                                             month=d["acquired_at"].month)
    return d

def detections(db, w, s, e, n, since):
    q = SELECT + " WHERE d.geom && ST_MakeEnvelope(%s,%s,%s,%s,4326) AND d.acquired_at>=%s ORDER BY d.acquired_at DESC LIMIT 2000"
    return [_decorate(d) for d in db.execute(q, (w, s, e, n, since)).fetchall()]

def detection(db, det_id):
    d = db.execute(SELECT + " WHERE d.id=%s", (det_id,)).fetchone()
    return d and _decorate(d)

def last_ok_fetch(db):
    return db.execute("SELECT max(fetched_at) t FROM ingestion_runs WHERE status='ok'").fetchone()["t"]

def events(db, det_id):
    return db.execute(f"SELECT {','.join(chain.FIELDS)},hash FROM triage_events WHERE detection_id=%s ORDER BY seq",
                      (det_id,)).fetchall()

def append_event(db, det, to_state, user, role, note, expected_prev, evidence_id):
    db.execute("SELECT pg_advisory_xact_lock(%s)", (det["id"],))
    prior = events(db, det["id"])
    if expected_prev != (prior[-1]["hash"] if prior else chain.GENESIS):
        raise RuntimeError("stale: reload events first")
    if evidence_id and not db.execute("SELECT 1 FROM field_evidence WHERE id=%s AND detection_id=%s",
                                      (evidence_id, det["id"])).fetchone():
        raise ValueError("evidence does not belong to this detection")
    e = chain.next_event(prior, det["id"], to_state, user, role, note,
                         datetime.now(timezone.utc).isoformat(), det["severity"], evidence_id)
    cols = list(chain.FIELDS) + ["hash"]
    db.execute(f"INSERT INTO triage_events({','.join(cols)}) VALUES ({','.join(['%s']*len(cols))})",
               [e[c] for c in cols])
    return e

def gate(db, parcel_id):
    p = db.execute("SELECT id::text,name,authority,approved_by,valid_from,valid_to,source_sha256 FROM parcels WHERE id=%s",
                   (parcel_id,)).fetchone()
    if not p:
        return None
    ids = db.execute("""SELECT d.id FROM detections d JOIN parcels p ON ST_DWithin(d.geom::geography,p.geom::geography,375)
        WHERE p.id=%s ORDER BY d.id""", (parcel_id,)).fetchall()
    alerts = []
    for row in ids:
        d, ev = detection(db, row["id"]), events(db, row["id"])
        used = next((x["evidence_id"] for x in reversed(ev) if x["evidence_id"]), None)
        evidence = used and db.execute("SELECT checks,officer_id,verified_by FROM field_evidence WHERE id=%s", (used,)).fetchone()
        alerts.append(dict(id=d["id"], severity=d["severity"], events=ev, evidence=evidence))
    return mrv_gate.evaluate(p, alerts, last_ok_fetch(db), datetime.now(timezone.utc))

def snapshot(db, user, w, s, e, n, since):
    dets = detections(db, w, s, e, n, since)
    for d in dets:
        d["events"] = events(db, d["id"])
    body = chain.canonical(json.loads(json.dumps(
        {"created_at": datetime.now(timezone.utc), "bbox": [w, s, e, n], "since": since,
         "last_ok_fetch": last_ok_fetch(db), "detections": dets}, default=str)))
    sid = chain.sha256(body)
    db.execute("INSERT INTO report_snapshots(id,body,created_by) VALUES (%s,%s,%s)", (sid, body, user))
    return sid
