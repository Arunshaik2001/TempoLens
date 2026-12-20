const api = globalThis.browser ?? globalThis.chrome;
const scheme = new URL(api.runtime.getURL("/")).protocol;
const fixedBrowser = scheme === "moz-extension:" ? "Firefox" :
  scheme === "safari-web-extension:" ? "Safari" : null;
const el = id => document.getElementById(id);
async function render() {
  let s = await api.storage.local.get(["status","tabCount","activeDomain","sites","paused","browser","error","platform"]);
  if (fixedBrowser) {
    el("browser").closest("label").hidden = true;
    el("browser").closest("label").style.display = "none";
    s.browser = fixedBrowser;
  } else if (!s.browser) {
    try { s.browser = navigator.brave && await navigator.brave.isBrave() ? "Brave" : "Chrome"; }
    catch (_) { s.browser = "Chrome"; }
    await api.storage.local.set({browser:s.browser});
    api.runtime.sendMessage({type:"refresh"}).catch(() => {});
  }
  el("status").className = "status " + (s.status === "connected" ? "connected" : "");
  el("status").querySelector("span").textContent = s.status === "connected" ? "Connected to " + (s.platform || "TempoLens") : "TempoLens disconnected";
  el("current").textContent = s.paused ? "Tracking paused" : s.activeDomain || "No active website";
  el("tabs").textContent = s.tabCount ?? "–";
  el("sites").textContent = s.sites ? s.sites.length : "–";
  el("pause").checked = !!s.paused;
  el("browser").value = s.browser;
  el("hint").textContent = s.status === "connected" ? "Activity is sent to the local tracker." : (s.error || "Open TempoLens and check browser setup.");
}
async function refresh() {
  try { await api.runtime.sendMessage({type:"refresh"}); } catch (_) {}
  await render();
}
el("pause").addEventListener("change", async () => {
  await api.storage.local.set({paused:el("pause").checked}); await refresh();
});
el("browser").addEventListener("change", async () => {
  await api.storage.local.set({browser:el("browser").value}); await refresh();
});
el("refresh").addEventListener("click", refresh);
api.storage.onChanged.addListener(render);
render();

let iconOrigins = [];
async function prepareIconAccess() {
  const tabs = await api.tabs.query({});
  const origins = new Set();
  for (const tab of tabs) {
    if (tab.incognito || !tab.favIconUrl) continue;
    try {
      const u = new URL(tab.favIconUrl);
      if (["http:", "https:"].includes(u.protocol)) origins.add(u.origin + "/*");
    } catch (_) {}
  }
  iconOrigins = [...origins];
}
el("icons").addEventListener("click", async () => {
  try {
    if (iconOrigins.length && !await api.permissions.request({origins:iconOrigins})) return;
    await api.runtime.sendMessage({type:"refresh-icons"});
    el("hint").textContent = "Website icons refreshed.";
  } catch (_) { el("hint").textContent = "Could not refresh website icons."; }
});
prepareIconAccess().catch(() => {});
