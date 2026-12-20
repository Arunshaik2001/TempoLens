"""Weekly foreground reports using local Monday boundaries."""
import datetime as dt
import re
import math
from collections import defaultdict

TIME_MODES = ("foreground", "background", "both")
TIME_LABELS = ("Foreground time", "Background time", "Both")

def time_seconds(bucket, mode="foreground"):
    if mode == "background": return bucket["background"]
    if mode == "both": return bucket["foreground"] + bucket["background"]
    return bucket["foreground"]

def week_start(day):
    return day - dt.timedelta(days=day.weekday())

def _union(spans):
    intervals = sorted((s["start"], s["end"]) for s in spans)
    if not intervals: return 0
    start, end = intervals[0]
    total = 0
    for left, right in intervals[1:]:
        if left <= end: end = max(end, right)
        else: total += end - start; start, end = left, right
    return total + end - start

def coverage(buckets, mode="foreground", overrides=None, kind="app"):
    """Elapsed union of app intervals. Legacy hourly buckets are estimates."""
    overrides = overrides or {}
    groups = defaultdict(list)
    for b in buckets:
        if b["kind"] == kind and (kind != "app" or not overrides.get(b["id"], b["system"])):
            groups[(b["day"], b["hour"])].append(b)
    all_spans, extra, estimated = [], 0, False
    for group in groups.values():
        spans, legacy_fg, longest = [], 0, 0
        for b in group:
            recorded = [s for s in b.get("spans", []) or []
                        if isinstance(s.get("start"), (int, float)) and isinstance(s.get("end"), (int, float))
                        and math.isfinite(s["start"]) and math.isfinite(s["end"]) and s["end"] > s["start"]]
            fg = sum(s["end"] - s["start"] for s in recorded if s["foreground"])
            bg = sum(s["end"] - s["start"] for s in recorded if not s["foreground"])
            old_fg, old_bg = max(0, b["foreground"] - fg), max(0, b["background"] - bg)
            legacy_fg += old_fg
            longest = max(longest, time_seconds(dict(foreground=old_fg, background=old_bg), mode))
            spans.extend(s for s in recorded if mode == "both" or bool(s["foreground"]) == (mode == "foreground"))
        all_spans.extend(spans)
        legacy = min(3600, legacy_fg if mode == "foreground" else longest)
        if legacy > 0.01:
            estimated = True
            extra += max(0, legacy - _union(spans))
    return _union(all_spans) + extra, estimated

def aggregate(buckets, start, overrides=None, time_mode="foreground"):
    end = start + dt.timedelta(days=7)
    overrides = overrides or {}
    apps, sites, app_ids = {}, {}, {}
    buckets = list(buckets)
    total, estimated = coverage((b for b in buckets if start.isoformat() <= b["day"] < end.isoformat()), time_mode, overrides)
    has_data = False
    for b in buckets:
        if not start.isoformat() <= b["day"] < end.isoformat(): continue
        has_data = True
        if b["kind"] == "app":
            if overrides.get(b["id"], b["system"]): continue
            key, name, group = b["id"], b["name"], apps
            app_ids[name] = key
        elif b["kind"] == "site":
            key = b["id"].lower()
            if not re.fullmatch(r"[a-z0-9.:-]+", key): continue
            name, group = key, sites
        else: continue
        entry = group.setdefault(key, [name, 0])
        entry[1] += time_seconds(b, time_mode)
    app_buckets, site_buckets = defaultdict(list), defaultdict(list)
    for b in buckets:
        if not start.isoformat() <= b["day"] < end.isoformat(): continue
        if b["kind"] == "app": app_buckets[b["id"]].append(b)
        elif b["kind"] == "site": site_buckets[b["id"].lower()].append(b)
    for key, entry in apps.items():
        entry[1] = coverage(app_buckets[key], time_mode, overrides)[0]
    for key, entry in sites.items():
        entry[1] = coverage(site_buckets[key], time_mode, kind="site")[0]
    def rank(group):
        return sorted((v for v in group.values() if v[1] > 0), key=lambda v: (-v[1], v[0]))
    return dict(total=total, estimated=estimated, has_data=has_data, apps=rank(apps), sites=rank(sites), app_ids=app_ids)

def due(today, last, enabled, has_data):
    previous = week_start(today) - dt.timedelta(days=7)
    return previous if enabled and has_data and last != previous.isoformat() else None
