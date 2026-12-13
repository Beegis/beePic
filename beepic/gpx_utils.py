# -*- coding: utf-8 -*-
"""Reading GPX files and finding the point nearest in time."""
import bisect
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone


def parse_time(s):
    """Stringa ISO-8601 -> epoch UTC (float)."""
    s = s.strip().replace("Z", "+00:00")
    s = re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), s)
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


class GpxTrack:
    def __init__(self, points):
        self.points = sorted(points)            # (epoch, lat, lon, ele)
        self.times = [p[0] for p in self.points]

    def __len__(self):
        return len(self.points)

    def nearest(self, epoch):
        """(point, offset in seconds) of the GPX point nearest in time."""
        i = bisect.bisect_left(self.times, epoch)
        cands = [j for j in (i - 1, i) if 0 <= j < len(self.points)]
        j = min(cands, key=lambda k: abs(self.times[k] - epoch))
        return self.points[j], abs(self.times[j] - epoch)


def load_gpx(path):
    root = ET.parse(path).getroot()
    pts = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("trkpt", "wpt", "rtept"):
            continue
        try:
            lat, lon = float(el.attrib["lat"]), float(el.attrib["lon"])
        except (KeyError, ValueError):
            continue
        t = ele = None
        for ch in el:
            ctag = ch.tag.split("}")[-1]
            if ctag == "time" and ch.text:
                try:
                    t = parse_time(ch.text)
                except ValueError:
                    t = None
            elif ctag == "ele" and ch.text:
                try:
                    ele = float(ch.text)
                except ValueError:
                    ele = None
        if t is not None:
            pts.append((t, lat, lon, ele))
    return GpxTrack(pts)


def _local(tag):
    return tag.split("}")[-1]


def _seg_points(parent, ptag):
    pts, times = [], []
    for el in parent:
        if _local(el.tag) != ptag:
            continue
        try:
            lat, lon = float(el.attrib["lat"]), float(el.attrib["lon"])
        except (KeyError, ValueError):
            continue
        pts.append((lon, lat))
        for ch in el:
            if _local(ch.tag) == "time" and ch.text:
                try:
                    times.append(parse_time(ch.text))
                except ValueError:
                    pass
    return pts, times


def load_lines(path):
    """Tracks (trk and rte) of the GPX: list of dicts
    {name, segments:[[(lon,lat),...],...], t0, t1, n}."""
    root = ET.parse(path).getroot()
    out = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag not in ("trk", "rte"):
            continue
        name, segs, times, n = "", [], [], 0
        for ch in el:
            ct = _local(ch.tag)
            if ct == "name" and ch.text:
                name = ch.text.strip()
            elif tag == "trk" and ct == "trkseg":
                pts, tm = _seg_points(ch, "trkpt")
                times += tm
                if len(pts) >= 2:
                    segs.append(pts)
                    n += len(pts)
        if tag == "rte":
            pts, tm = _seg_points(el, "rtept")
            times += tm
            if len(pts) >= 2:
                segs.append(pts)
                n += len(pts)
        if segs:
            out.append(dict(name=name, segments=segs, n=n,
                            t0=min(times) if times else None, t1=max(times) if times else None))
    return out
