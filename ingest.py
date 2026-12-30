"""FIRMS fetch, parse, dedup, cluster. The MAP_KEY lives only in the server environment."""
import csv, io, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from .chain import sha256
from .geom import haversine_km

SENSOR = "VIIRS_NOAA20_NRT"
REQUIRED = {"latitude", "longitude", "acq_date", "acq_time", "confidence", "frp"}

class IngestError(Exception):
    pass

def fetch(key, bbox, days=3, opener=urllib.request.urlopen, sleep=time.sleep, tries=4):
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{SENSOR}/{bbox}/{days}"
    for n in range(tries):
        wait = 2 ** n * 5
        try:
            with opener(url, timeout=30) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise IngestError(f"FIRMS HTTP {e.code}") from None   # never echo the URL: it holds the key
            wait = int((e.headers or {}).get("Retry-After") or wait)
        except (urllib.error.URLError, TimeoutError):
            pass
        if n < tries - 1:
            sleep(min(wait, 600))
    raise IngestError("FIRMS unavailable after retries")

def parse(text):
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not REQUIRED <= set(reader.fieldnames or []):
        raise IngestError("response is not FIRMS CSV")     # an error page is not "zero fires"
    out = []
    for r in reader:
        at = datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        d = dict(lat=float(r["latitude"]), lon=float(r["longitude"]), acquired_at=at,
                 frp=float(r["frp"]), confidence=r["confidence"], sensor=SENSOR)
        d["dedup_key"] = sha256(f'{SENSOR}|{at.isoformat()}|{d["lat"]:.5f}|{d["lon"]:.5f}')
        out.append(d)
    return out

def dedupe(rows, seen=()):
    seen, out = set(seen), []
    for d in rows:
        if d["dedup_key"] not in seen:
            seen.add(d["dedup_key"]); out.append(d)
    return out

def cluster(rows, km=0.75, hours=24):
    """Single-link space/time clustering. cluster_id = earliest member's key."""
    rows = sorted(rows, key=lambda d: (d["acquired_at"], d["dedup_key"]))
    parent = list(range(len(rows)))
    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for i, a in enumerate(rows):
        for j in range(i):
            b = rows[j]
            if a["acquired_at"] - b["acquired_at"] <= timedelta(hours=hours) and \
               haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) <= km:
                x, y = root(i), root(j)
                parent[max(x, y)] = min(x, y)
    return [{**d, "cluster_id": rows[root(i)]["dedup_key"]} for i, d in enumerate(rows)]
