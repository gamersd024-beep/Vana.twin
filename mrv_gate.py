"""Fail-closed eligibility gate. It can never mint: the best outcome is human VVB review."""
from datetime import timedelta
from .chain import OPEN, verify_chain, canonical, sha256
from .geom import haversine_km

VERSION = "gate-0.1-not-a-vvb-methodology"

def check_evidence(det, gps, gps_accuracy_m, taken_at):
    """EXIF can be forged: passing means 'not obviously wrong', never 'proven'."""
    return {"has_gps": gps is not None,
            "accuracy_ok": gps_accuracy_m is not None and gps_accuracy_m <= 30,
            "near_detection": gps is not None and haversine_km(gps, (det["lat"], det["lon"])) <= 0.5,
            "time_ok": taken_at is not None and timedelta(0) <= taken_at - det["acquired_at"] <= timedelta(hours=72)}

def evidence_verified(ev):
    return bool(ev and ev.get("checks") and all(ev["checks"].values())
                and ev.get("verified_by") and ev["verified_by"] != ev.get("officer_id"))

def evaluate(parcel, alerts, last_ok_fetch, now, max_age_hours=24):
    """alerts: [{id, severity, events, evidence, anchored_head?}] already attributed to this parcel."""
    reasons = []
    today = now.date()
    if not (parcel.get("authority") == "official" and parcel.get("approved_by")):
        reasons.append("BOUNDARY_NOT_AUTHORITATIVE")
    if not parcel.get("valid_from") or parcel["valid_from"] > today or \
       (parcel.get("valid_to") and parcel["valid_to"] < today):
        reasons.append("BOUNDARY_NOT_VALID_TODAY")
    if last_ok_fetch is None or now - last_ok_fetch > timedelta(hours=max_age_hours):
        reasons.append("SATELLITE_DATA_STALE_OR_MISSING")   # an outage must not look like 'no fire'
    for a in alerts:
        if not verify_chain(a["events"], a.get("anchored_head")):
            reasons.append(f"TAMPERED_CHAIN:{a['id']}"); continue
        state = a["events"][-1]["to_state"] if a["events"] else "new"
        if a["severity"] == "high" and state in OPEN:
            reasons.append(f"OPEN_HIGH_ALERT:{a['id']}")
        if state in ("field_verified", "dismissed", "resolved") and not evidence_verified(a.get("evidence")):
            reasons.append(f"UNVERIFIED_EVIDENCE:{a['id']}")
    snapshot = canonical({"parcel": {k: str(v) for k, v in parcel.items()}, "fetch": str(last_ok_fetch),
                          "heads": [[a["id"], a["events"][-1]["hash"] if a["events"] else None] for a in alerts],
                          "ruleset": VERSION})
    return dict(status="BLOCKED" if reasons else "ELIGIBLE_FOR_VVB_REVIEW", reasons=reasons,
                ruleset=VERSION, inputs_sha256=sha256(snapshot), evaluated_at=now.isoformat())
