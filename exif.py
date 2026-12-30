import io
from datetime import datetime, timezone, timedelta
from PIL import Image

def read(photo: bytes):
    """-> (gps(lat,lon)|None, accuracy_m|None, taken_at|None). Missing data stays None."""
    gps = acc = taken = None
    exif = Image.open(io.BytesIO(photo)).getexif()
    g = exif.get_ifd(0x8825)
    try:
        dms = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
        gps = (dms(g[2]) * (-1 if g[1] == "S" else 1), dms(g[4]) * (-1 if g[3] == "W" else 1))
        acc = float(g[31]) if 31 in g else None
    except (KeyError, ValueError, ZeroDivisionError):
        pass
    sub = exif.get_ifd(0x8769)
    if sub.get(36867):
        sign, hh, mm = (sub.get(36881, "+05:30")[0], *sub.get(36881, "+05:30")[1:].split(":"))   # assume IST
        off = timedelta(hours=int(hh), minutes=int(mm)) * (-1 if sign == "-" else 1)
        taken = datetime.strptime(sub[36867], "%Y:%m:%d %H:%M:%S").replace(tzinfo=timezone(off))
    return gps, acc, taken
