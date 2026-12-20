"""Short-lived profile snapshots. Only per-browser durations enter history."""
BROWSER_IDS = {"Brave": ("brave",), "Chrome": ("google-chrome", "com.google.chrome"),
               "Firefox": ("firefox",)}

def remember(states, report, received):
    browser = report.get("browser")
    profile = report.get("profile") or "legacy"
    if browser not in BROWSER_IDS or not isinstance(profile, str) or len(profile) > 96:
        return
    key = (browser, profile)
    if key not in states or states[key][0] <= received:
        states[key] = (received, report)

def active_sites(states, apps, focused, instant):
    sites = {}
    for browser, parts in BROWSER_IDS.items():
        if not any(part in app["id"].lower() for app in apps for part in parts):
            continue
        profiles = [(seen, report) for (name, _), (seen, report) in states.items()
                    if name == browser and 0 <= instant - seen < 150]
        # Only one profile can own the focused window. Disregard stale focus
        # flags if a newer profile also claims focus.
        owner = max((entry for entry in profiles if any(t.get("selected") for t in entry[1]["tabs"])),
                    key=lambda entry: entry[0], default=None)
        for entry in profiles:
            _, report = entry
            if report.get("paused"): continue
            front = entry is owner and any(part in focused.lower() for part in parts)
            for tab in report["tabs"]:
                domain = tab.get("domain")
                if domain:
                    sources = sites.setdefault(domain, {})
                    sources[browser] = sources.get(browser, False) or (front and bool(tab.get("selected")))
    return sites

def project(bucket, merge):
    if merge or bucket["kind"] != "site":
        return [bucket]
    sources = bucket.get("browserTimes") or {"Unknown browser": bucket}
    return [dict(bucket, _browser=name, name=bucket["id"] + " · " + name,
                 foreground=value["foreground"], background=value["background"])
            for name, value in sources.items()]
