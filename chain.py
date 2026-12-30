"""Append-only triage state machine with a hash chain."""
import hashlib, json

GENESIS = "0" * 64
OPEN = {"new", "acknowledged", "field_verified"}   # field_verified = event CONFIRMED, still open
ALLOWED = {"new": {"acknowledged", "dismissed"},
           "acknowledged": {"field_verified", "dismissed"},
           "field_verified": {"resolved"},
           "dismissed": {"acknowledged"}, "resolved": {"acknowledged"}}
FIELDS = ("detection_id", "from_state", "to_state", "actor", "role", "note", "evidence_id", "at", "prev_hash")

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()

def next_event(events, detection_id, to_state, actor, role, note, at, severity, evidence_id=None):
    state = events[-1]["to_state"] if events else "new"
    if to_state not in ALLOWED[state]:
        raise ValueError(f"illegal transition {state} -> {to_state}")
    if to_state == "field_verified" and not evidence_id:
        raise ValueError("field_verified needs evidence")
    if to_state in ("dismissed", "resolved"):
        if not note.strip():
            raise ValueError("closing needs a note")
        if severity == "high" and (role != "supervisor" or not evidence_id):
            raise PermissionError("closing a high alert needs a supervisor and evidence")
    e = dict(detection_id=detection_id, from_state=state, to_state=to_state, actor=actor, role=role,
             note=note, evidence_id=evidence_id, at=at, prev_hash=events[-1]["hash"] if events else GENESIS)
    e["hash"] = sha256(canonical({k: e[k] for k in FIELDS}))
    return e

def verify_chain(events, anchored_head=None):
    """anchored_head (kept outside the DB) is what detects truncation or a full rewrite."""
    prev, state = GENESIS, "new"
    for e in events:
        if (e["prev_hash"] != prev or e["from_state"] != state
                or e["hash"] != sha256(canonical({k: e[k] for k in FIELDS}))):
            return False
        prev, state = e["hash"], e["to_state"]
    return anchored_head is None or anchored_head == prev
