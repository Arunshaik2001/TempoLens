"""Weekly foreground reports using local Monday boundaries."""
import datetime as dt
import re

TIME_MODES = ("foreground", "background", "both")
TIME_LABELS = ("Foreground time", "Background time", "Both")

def time_seconds(bucket, mode="foreground"):
    if mode == "background": return bucket["background"]
    if mode == "both": return bucket["foreground"] + bucket["background"]
    return bucket["foreground"]

def week_start(day):
    return day - dt.timedelta(days=day.weekday())

def aggregate(buckets, start, overrides=None, time_mode="foreground"):
    end = start + dt.timedelta(days=7)
    overrides = overrides or {}
    apps, sites, app_ids = {}, {}, {}
    total, has_data = 0, False
    for b in buckets:
        if not start.isoformat() <= b["day"] < end.isoformat(): continue
        has_data = True
        if b["kind"] == "app":
            if overrides.get(b["id"], b["system"]): continue
            total += time_seconds(b, time_mode)
            key, name, group = b["id"], b["name"], apps
            app_ids[name] = key
        elif b["kind"] == "site":
            key = b["id"].lower()
            if not re.fullmatch(r"[a-z0-9.:-]+", key): continue
            if b.get("_browser"): key += " · " + b["_browser"]
            name, group = key, sites
        else: continue
        entry = group.setdefault(key, [name, 0])
        entry[1] += time_seconds(b, time_mode)
    def rank(group):
        return sorted((v for v in group.values() if v[1] > 0), key=lambda v: (-v[1], v[0]))
    return dict(total=total, has_data=has_data, apps=rank(apps), sites=rank(sites), app_ids=app_ids)

def due(today, last, enabled, has_data):
    previous = week_start(today) - dt.timedelta(days=7)
    return previous if enabled and has_data and last != previous.isoformat() else None
