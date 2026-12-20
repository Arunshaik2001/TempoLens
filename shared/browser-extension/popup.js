const api = globalThis.browser ?? globalThis.chrome;
const scheme = new URL(api.runtime.getURL("/")).protocol;
const fixedBrowser = scheme === "moz-extension:" ? "Firefox" :
  scheme === "safari-web-extension:" ? "Safari" : null;
const el = id => document.getElementById(id);
// The popup can take window focus. Its owning tab is still current, even
// when the tracker correctly has no foreground window.
async function currentTabLabel() {
  try {
    const [tab] = await api.tabs.query({active:true, currentWindow:true});
    if (!tab) return "No active tab";
    if (tab.incognito) return "Private tab";
    const url = new URL(tab.url || tab.pendingUrl);
    if (url.protocol === "https:" || url.protocol === "http:") return url.hostname;
    return "This page isn’t tracked";
  } catch (_) {
    return "Tab unavailable";
  }
}

let generation = 0;
async function render() {
  const request = ++generation;
  let s = await api.storage.local.get(["status","tabCount","sites","paused","browser","error","platform"]);
  const label = s.paused ? "Tracking paused" : await currentTabLabel();
  if (request !== generation) return;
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
  if (request !== generation) return;
  el("status").className = "status " + (s.status === "connected" ? "connected" : "");
  el("status").querySelector("span").textContent = s.status === "connected" ? "Connected to " + (s.platform || "TempoLens") : "TempoLens disconnected";
  el("current").textContent = label;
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
