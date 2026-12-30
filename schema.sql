CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE parcels (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  external_ref text NOT NULL,
  name text NOT NULL,
  geom geometry(MultiPolygon,4326) NOT NULL CHECK (ST_IsValid(geom)),
  tenure text,
  authority text NOT NULL CHECK (authority IN ('official','user_uploaded','demo')),
  boundary_source text NOT NULL,
  source_sha256 char(64) NOT NULL,
  approved_by text,
  valid_from date NOT NULL,
  valid_to date,
  UNIQUE (external_ref, valid_from),
  CHECK (authority <> 'official' OR approved_by IS NOT NULL)
);
CREATE INDEX parcels_geog ON parcels USING gist ((geom::geography));

CREATE TABLE ingestion_runs (
  id bigserial PRIMARY KEY,
  sensor text NOT NULL,
  bbox text NOT NULL,
  day_range int NOT NULL,
  fetched_at timestamptz NOT NULL DEFAULT now(),
  status text NOT NULL CHECK (status IN ('ok','failed')),
  payload_sha256 char(64),
  raw_payload text,
  row_count int,
  error text
);

CREATE TABLE detections (
  id bigserial PRIMARY KEY,
  dedup_key char(64) NOT NULL UNIQUE,
  first_run_id bigint NOT NULL REFERENCES ingestion_runs,
  sensor text NOT NULL,
  acquired_at timestamptz NOT NULL,
  geom geometry(Point,4326) NOT NULL,
  frp_mw double precision NOT NULL,
  confidence text NOT NULL,
  cluster_id text
);
CREATE INDEX detections_geog ON detections USING gist ((geom::geography));
CREATE INDEX detections_time ON detections (acquired_at);

CREATE TABLE run_detections (            -- lineage: every run that saw a hotspot
  run_id bigint REFERENCES ingestion_runs,
  detection_id bigint REFERENCES detections,
  PRIMARY KEY (run_id, detection_id)
);

CREATE TABLE triage_events (
  seq bigserial PRIMARY KEY,
  detection_id bigint NOT NULL REFERENCES detections,
  from_state text NOT NULL,
  to_state text NOT NULL,
  actor text NOT NULL,
  role text NOT NULL,
  note text NOT NULL DEFAULT '',
  evidence_id bigint,
  at text NOT NULL,                      -- exact string that was hashed
  prev_hash char(64) NOT NULL,
  hash char(64) NOT NULL UNIQUE,
  UNIQUE (detection_id, prev_hash)       -- no forks
);

CREATE TABLE field_evidence (
  id bigserial PRIMARY KEY,
  detection_id bigint NOT NULL REFERENCES detections,
  photo_sha256 char(64) NOT NULL UNIQUE, -- same photo cannot be reused
  gps geometry(Point,4326),
  taken_at timestamptz,
  officer_id text NOT NULL,
  checks jsonb NOT NULL,
  verified_by text CHECK (verified_by <> officer_id),
  verified_at timestamptz
);

CREATE TABLE report_snapshots (
  id char(64) PRIMARY KEY,               -- sha256 of body
  body text NOT NULL,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE TRIGGER t1 BEFORE UPDATE OR DELETE ON triage_events FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER t2 BEFORE UPDATE OR DELETE ON report_snapshots FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER t3 BEFORE UPDATE OR DELETE ON ingestion_runs FOR EACH ROW EXECUTE FUNCTION forbid_change();
