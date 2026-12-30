"""Reference geometry for tests and offline use. Production queries use PostGIS."""
from math import radians, sin, cos, asin, sqrt

def haversine_km(a, b):                      # points are (lat, lon)
    h = sin(radians(b[0]-a[0])/2)**2 + cos(radians(a[0]))*cos(radians(b[0]))*sin(radians(b[1]-a[1])/2)**2
    return 12742.0176 * asin(sqrt(h))

def _inside(p, r):
    c = False
    for a, b in zip(r, r[1:] + r[:1]):
        if (a[0] > p[0]) != (b[0] > p[0]) and p[1] < (b[1]-a[1])*(p[0]-a[0])/(b[0]-a[0]) + a[1]:
            c = not c
    return c

def _edge_km(p, r):
    k, best = cos(radians(p[0])), float("inf")
    for a, b in zip(r, r[1:] + r[:1]):
        dx, dy = (b[1]-a[1])*k, b[0]-a[0]
        t = max(0, min(1, ((p[1]-a[1])*k*dx + (p[0]-a[0])*dy) / (dx*dx + dy*dy or 1)))
        best = min(best, haversine_km(p, (a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1]))))
    return best

def distance_km(p, outer, holes=()):
    if _inside(p, outer) and not any(_inside(p, h) for h in holes):
        return 0.0
    return min(_edge_km(p, r) for r in [outer, *holes])
