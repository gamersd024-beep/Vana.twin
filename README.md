# VanaTwin verification core (scaffold v0.1)

## Run
    createdb vanatwin && psql vanatwin -f schema.sql
    pip install -r requirements.txt
    export DATABASE_URL=postgresql:///vanatwin FIRMS_MAP_KEY=...   # server only
    export VT_ORIGINS=https://xzssss99-miapp.static.hf.space
    export VT_TOKENS='{"<sha256 of a long random token>":{"user":"ro1","role":"supervisor"}}'
    python -m app.worker &
    uvicorn app.api:app          # put behind HTTPS
    python -m unittest           # core tests
    psql vanatwin -v ON_ERROR_STOP=1 -f tests/spatial.sql

## Connect the viewer
Upload client/apiClient.js to the Space, set API_BASE, and add
`<script src="apiClient.js"></script>` right after dataService.js in command.html.
Only detections come from the server. Triage, notes and the printed report stay
device-local until command.js is wired to ApiClient.addEvent.

## Tested / not tested
Tested: dedup, clustering, retry, parser, reference geometry, hash chain, gate.
Not run: schema.sql, repo.py, api.py, worker, EXIF reader, apiClient.js, spatial.sql.

## Needs an institution (not solved by code)
- Official boundary registry and tenure records. Promoting a parcel to 'official' is a manual SQL approval.
- RBAC/SSO. Static tokens are a placeholder; no rotation, expiry or rate limiting.
- PKI/hardware signing. A DB admin can drop triggers and rewrite a chain. Publish chain heads
  and snapshot ids somewhere outside your control; the gate does not yet check an anchored head.
- Device-attested photo capture. EXIF GPS and time can be forged.
- A recognised carbon methodology, VVB, registry, baseline, additionality, leakage, land rights.
  The gate therefore never mints; its best result is ELIGIBLE_FOR_VVB_REVIEW.
- Validation of attribution rules against ground truth. Forest, road and kiln layers are not loaded,
  so attribution will mostly say "indeterminate".

## Tradeoffs
- FIRMS misses fires (cloud, smoke, between overpasses). No detection is not proof of no fire.
- One sensor; adding Suomi-NPP and NOAA-21 needs cross-satellite clustering review.
- Gate alerts never expire: an old unreviewed high alert keeps blocking, by design.
- Persistence and gate queries are simple, not tuned for large volumes.
- Raw payloads live in Postgres; move to object storage when they grow.
