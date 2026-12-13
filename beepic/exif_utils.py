# -*- coding: utf-8 -*-
"""Minimal reading of EXIF metadata from JPEG files (no external dependencies)."""
import os
import struct
from datetime import datetime

IMAGE_EXT = (".jpg", ".jpeg", ".jpe")

_TYPES = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("I", 8), 6: ("b", 1),
          7: ("B", 1), 9: ("i", 4), 10: ("i", 8), 11: ("f", 4), 12: ("d", 8)}


def is_jpeg(path):
    return path.lower().endswith(IMAGE_EXT)


def _read_value(buf, e, typ, cnt, vp):
    fmt, size = _TYPES[typ]
    total = size * cnt
    if total > len(buf) or vp + total > len(buf):
        return None
    raw = buf[vp:vp + total]
    if typ == 2:
        return raw.split(b"\x00")[0].decode("latin-1").strip()
    if typ == 7:
        return raw
    if typ in (5, 10):
        nums = struct.unpack(e + fmt * (2 * cnt), raw)
        vals = [(nums[i] / nums[i + 1]) if nums[i + 1] else 0.0 for i in range(0, len(nums), 2)]
    else:
        vals = list(struct.unpack(e + fmt * cnt, raw))
    return vals[0] if cnt == 1 else vals


def _read_ifd(buf, e, off):
    tags = {}
    try:
        n = struct.unpack(e + "H", buf[off:off + 2])[0]
        for i in range(n):
            p = off + 2 + i * 12
            tag, typ, cnt = struct.unpack(e + "HHI", buf[p:p + 8])
            if typ not in _TYPES:
                continue
            total = _TYPES[typ][1] * cnt
            vp = p + 8 if total <= 4 else struct.unpack(e + "I", buf[p + 8:p + 12])[0]
            val = _read_value(buf, e, typ, cnt, vp)
            if val is not None:
                tags[tag] = val
    except (struct.error, IndexError):
        pass
    return tags


def _parse_tiff(buf):
    e = "<" if buf[:2] == b"II" else ">"
    if struct.unpack(e + "H", buf[2:4])[0] != 42:
        return {}, {}, {}
    ifd0 = _read_ifd(buf, e, struct.unpack(e + "I", buf[4:8])[0])
    exif = _read_ifd(buf, e, ifd0[0x8769]) if isinstance(ifd0.get(0x8769), int) else {}
    gps = _read_ifd(buf, e, ifd0[0x8825]) if isinstance(ifd0.get(0x8825), int) else {}
    return ifd0, exif, gps


def _exif_segment(path):
    with open(path, "rb") as f:
        if f.read(2) != b"\xff\xd8":
            return None
        while True:
            marker = f.read(2)
            if len(marker) < 2 or marker[0] != 0xFF:
                return None
            m = marker[1]
            if m in (0xDA, 0xD9):
                return None
            if m == 0x01 or 0xD0 <= m <= 0xD7:
                continue
            ln = struct.unpack(">H", f.read(2))[0]
            data = f.read(ln - 2)
            if m == 0xE1 and data[:6] == b"Exif\x00\x00":
                return data[6:]


def _dms(v, ref):
    if not isinstance(v, list) or len(v) < 3:
        return None
    d = v[0] + v[1] / 60.0 + v[2] / 3600.0
    return -d if ref in ("S", "W") else d


def _parse_dt(s):
    if not isinstance(s, str):
        return None
    try:
        return datetime.strptime(s.strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def _parse_offset(s):
    """'+02:00' -> 2.0 hours"""
    try:
        s = s.strip()
        sign = -1 if s[0] == "-" else 1
        h, m = s[1:].split(":")
        return sign * (int(h) + int(m) / 60.0)
    except Exception:
        return None


def read_exif(path):
    """Returns a dict with: datetime, offset, lat, lon, alt, direction, make, model.
    Missing keys are None."""
    out = dict(datetime=None, offset=None, lat=None, lon=None, alt=None,
               direction=None, make=None, model=None)
    try:
        seg = _exif_segment(path)
        if not seg:
            return out
        ifd0, exif, gps = _parse_tiff(seg)
    except Exception:
        return out
    out["datetime"] = _parse_dt(exif.get(0x9003) or exif.get(0x9004) or ifd0.get(0x0132))
    out["offset"] = _parse_offset(exif.get(0x9011)) if exif.get(0x9011) else None
    out["make"] = ifd0.get(0x010F) if isinstance(ifd0.get(0x010F), str) else None
    out["model"] = ifd0.get(0x0110) if isinstance(ifd0.get(0x0110), str) else None
    lat = _dms(gps.get(2), gps.get(1))
    lon = _dms(gps.get(4), gps.get(3))
    if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 \
            and not (lat == 0 and lon == 0):
        out["lat"], out["lon"] = lat, lon
        alt = gps.get(6)
        if isinstance(alt, (int, float)):
            ref = gps.get(5)
            if isinstance(ref, (bytes, bytearray)):
                ref = ref[0] if ref else 0
            out["alt"] = -alt if ref == 1 else alt
        d = gps.get(0x11)
        if isinstance(d, (int, float)) and 0 <= d <= 360:
            out["direction"] = float(d)
    return out


def photo_datetime(path, exif=None):
    """Shooting date/time: EXIF, otherwise the file modification date."""
    exif = exif or read_exif(path)
    if exif["datetime"]:
        return exif["datetime"], True
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)), False
    except OSError:
        return None, False
