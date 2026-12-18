const HOST = "com.tempolens.host";
let pending = false;
let running = false;

async function browserName() {
  const saved = await chrome.storage.local.get("browser");
  if (saved.browser) return saved.browser;
  try { if (navigator.brave && await navigator.brave.isBrave()) return "Brave"; } catch (_) {}
  return "Chrome";
}

function domainOf(url) {
  try {
    const u = new URL(url);
    return ["http:", "https:"].includes(u.protocol) ? u.hostname.toLowerCase() : null;
  } catch (_) { return null; }
}

async function collectIcons(tabs, reports) {
  const { iconAttempts = {} } = await chrome.storage.local.get("iconAttempts");
  const added = {};
  const now = Date.now();
  let count = 0;
  const seen = new Set();
  for (let i = 0; i < reports.length && count < 12; i++) {
    const domain = reports[i].domain;
    if (seen.has(domain) || (iconAttempts[domain] && now - iconAttempts[domain] < 86400000)) continue;
    seen.add(domain);
    count++;
    added[domain] = now;
    try {
      const url = new URL(chrome.runtime.getURL("/_favicon/"));
      url.searchParams.set("pageUrl", tabs[i].url);
      url.searchParams.set("size", "32");
      const response = await fetch(url.toString());
      if (!response.ok) continue;
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (!bytes.length || bytes.length > 16384) continue;
      reports[i].icon = btoa(String.fromCharCode(...bytes));
    } catch (_) {}
  }
  return added;
}

async function snapshot() {
  pending = true;
  if (running) return;
  running = true;
  while (pending) {
    pending = false;
    try {
      const browser = await browserName();
      const { paused = false } = await chrome.storage.local.get("paused");
      const windows = await chrome.windows.getAll({populate: true});
      const sourceTabs = paused ? [] : windows.flatMap(w => (w.tabs || [])
        .filter(t => !t.incognito && domainOf(t.url))
        .map(t => ({url:t.url, id:String(t.id), domain:domainOf(t.url), selected:!!t.active && !!w.focused})));
      const tabs = sourceTabs.map(({id, domain, selected}) => ({id, domain, selected}));
      const attempts = await collectIcons(sourceTabs, tabs);
      const response = await chrome.runtime.sendNativeMessage(HOST, {type:"snapshot", browser, paused, tabs});
      if (!response || !response.ok) throw new Error(response?.error || "Local app connection failed");
      if (Object.keys(attempts).length) {
        const {iconAttempts = {}} = await chrome.storage.local.get("iconAttempts");
        await chrome.storage.local.set({iconAttempts:{...iconAttempts, ...attempts}});
      }
      await chrome.storage.local.set({status:"connected", platform:response.platform || "TempoLens", lastSync:Date.now(), tabCount:tabs.length,
        activeDomain:(tabs.find(t => t.selected) || {}).domain || "", sites: [...new Set(tabs.map(t => t.domain))].sort()});
    } catch (e) {
      await chrome.storage.local.set({status:"disconnected", error:String(e.message || e)});
    }
  }
  running = false;
}

chrome.tabs.onActivated.addListener(snapshot);
chrome.tabs.onUpdated.addListener((_id, change) => {
  if (change.url || change.status === "complete") snapshot();
});
chrome.tabs.onRemoved.addListener(snapshot);
chrome.tabs.onCreated.addListener(snapshot);
chrome.tabs.onReplaced.addListener(snapshot);
chrome.windows.onFocusChanged.addListener(snapshot);
chrome.windows.onRemoved.addListener(snapshot);
chrome.runtime.onStartup.addListener(snapshot);
chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create("heartbeat", {periodInMinutes:1});
  snapshot();
});
chrome.alarms.onAlarm.addListener(a => { if (a.name === "heartbeat") snapshot(); });
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message.type === "refresh") {
    snapshot().then(() => reply({ok:true}));
    return true;
  }
});
