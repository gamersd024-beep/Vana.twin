"""python -m app.load_parcels file.geojson  (always 'user_uploaded'; promotion to official is a manual approval)"""
import sys, json, hashlib
from . import repo

raw = open(sys.argv[1], "rb").read()
digest = hashlib.sha256(raw).hexdigest()
with repo.connect() as db:
    for i, f in enumerate(json.loads(raw)["features"]):
        if f["geometry"]["type"] not in ("Polygon", "MultiPolygon"):
            continue
        db.execute("""INSERT INTO parcels(external_ref,name,geom,authority,boundary_source,source_sha256,valid_from)
            VALUES (%s,%s,ST_Multi(ST_Force2D(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))),'user_uploaded',%s,%s,current_date)""",
            (f"{digest[:12]}-{i}", (f.get("properties") or {}).get("name") or f"parcel {i+1}",
             json.dumps(f["geometry"]), sys.argv[1], digest))
