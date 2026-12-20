"""Group report rows without rewriting the source activity."""
from weekly import time_seconds
ALIASES = {
    "brave browser": "brave", "brave web browser": "brave",
    "google chrome": "chrome", "firefox web browser": "firefox",
    "visual studio code": "vscode", "local.tempolens.desktop": "tempolens",
}
def identity(b):
    if b["kind"] == "site":
        return (b["id"].casefold().rstrip(".").removeprefix("www."), b.get("_browser"))
    name = " ".join(b["name"].casefold().split())
    return ALIASES.get(name, name)

def aggregate_rows(buckets, kind, state, merged, visible, time_mode=None):
    rows = {}
    for b in buckets:
        if b["kind"] != kind: continue
        device = b.get("_device", "local")
        ident = b["id"]
        if b["name"] == "local.tempolens.Desktop":
            b = dict(b, name="TempoLens")
            ident = "tempolens.desktop"
        system = state["systemOverrides"].get(ident, b["system"])
        if system and state["hideSystem"]: continue
        key = kind + ":" + ident
        mode = state["modes"].get(key, "Foreground only")
        if visible and mode == "Excluded": continue
        group = (device, ident, b.get("_browser"))
        row = rows.setdefault(group, dict(b, id=ident, system=system, foreground=0,
            background=0, total=0, ids=[ident], devices=[b.get("_label", "")], mode=mode))
        f, bg = b["foreground"], b["background"]
        row["foreground"] += f
        row["background"] += bg
        row["total"] += (time_seconds(b, time_mode) if time_mode is not None else
                         {"Background only": bg, "Both": f+bg, "Excluded": 0}.get(mode, f))
    grouped = {}
    for r in rows.values():
        groups = grouped.setdefault(identity(r), [])
        match = next((x for x in groups if merged and r.get("_device", "local") not in x["sources"]), None)
        if match is None:
            r["device_modes"] = {r.get("_device", "local"): r["mode"]}
            r["sources"] = {r.get("_device", "local")}
            groups.append(r)
        else:
            match["device_modes"][r.get("_device", "local")] = r["mode"]
            match["sources"].add(r.get("_device", "local"))
            for field in ("foreground","background","total"): match[field] += r[field]
            match["devices"].extend(r["devices"])
            match["ids"].extend(r["ids"])
            match["system"] &= r["system"]
            if match["mode"] != r["mode"]: match["mode"] = "Mixed"
    result = [r for group in grouped.values() for r in group if not visible or r["total"] > 0]
    for r in result:
        if any(r["devices"]) and (not merged or len(r["sources"]) == 1):
            r["name"] += " · " + r["devices"][0]
    return sorted(result, key=lambda r: -r["total"])

def mode_breakdown(row, peers):
    lines = []
    for key, mode in row["device_modes"].items():
        peer = peers.get(key, {})
        name = "This Ubuntu PC" if key == "local" else " · ".join(
            part for part in (peer.get("name"), peer.get("platform")) if part)
        lines.append((key != "local", f"{name or 'Device'} — {mode}"))
    return "\n".join(line for _, line in sorted(lines))
