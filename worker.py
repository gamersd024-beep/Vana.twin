"""Run one instance: python -m app.worker"""
import os, time, logging
from . import ingest, repo

BBOX = os.environ.get("VT_BBOX", "79.0,28.0,80.4,28.9")

def run_once():
    with repo.connect() as db:
        if not db.execute("SELECT pg_try_advisory_xact_lock(424242) ok").fetchone()["ok"]:
            return
        text = None
        try:
            text = ingest.fetch(os.environ["FIRMS_MAP_KEY"], BBOX, 3)
            repo.record_run(db, BBOX, 3, text, ingest.dedupe(ingest.parse(text)))
        except ingest.IngestError as e:
            repo.record_run(db, BBOX, 3, text, [], str(e))
            logging.error("ingestion failed: %s", e)

if __name__ == "__main__":
    while True:
        try:
            run_once()
        except Exception:
            logging.exception("worker cycle failed")
        time.sleep(1800)
