const api = globalThis.browser ?? globalThis.chrome;
const scheme = new URL(api.runtime.getURL("/")).protocol;
const fixedBrowser = scheme === "moz-extension:" ? "Firefox" :
  scheme === "safari-web-extension:" ? "Safari" : null;
const HOST = "com.tempolens.host";
let pending = false;
let running = null;

async function browserName() {
  if (fixedBrowser) return fixedBrowser;
  const saved = await api.storage.local.get("browser");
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

async function pngIcon(url) {
  const response = await fetch(url, {credentials:"omit", referrerPolicy:"no-referrer",
    redirect:"error", signal:AbortSignal.timeout(4000)});
  if (!response.ok) return null;
  const bitmap = await createImageBitmap(await response.blob());
  try {
    const canvas = new OffscreenCanvas(32, 32);
    const context = canvas.getContext("2d");
    context.drawImage(bitmap, 0, 0, 32, 32);
    const bytes = new Uint8Array(await (await canvas.convertToBlob({type:"image/png"})).arrayBuffer());
    return bytes.length <= 16384 ? btoa(String.fromCharCode(...bytes)) : null;
  } finally { bitmap.close(); }
}

async function collectIcons(tabs, reports) {
  const { iconCache = {} } = await api.storage.local.get("iconCache");
  const now = Date.now();
  const candidates = [];
  const seen = new Set();
  const order = tabs.map((_, i) => i).sort((a,b) => Number(tabs[b].selected) - Number(tabs[a].selected));
  for (const i of order) {
    const domain = reports[i].domain;
    if (seen.has(domain)) continue;
    seen.add(domain);
    const cached = iconCache[domain];
    if (!cached || now - cached.at > (cached.data ? 86400000 : 300000)) candidates.push(i);
  }
  // Limit concurrent decoding and retry failures sooner than successful icons.
  await Promise.all(candidates.slice(0, 12).map(async i => {
    const domain = reports[i].domain;
    let data = null;
    const tab = tabs[i];
    if (tab.favIconUrl) {
      try {
        const iconUrl = new URL(tab.favIconUrl);
        if (iconUrl.protocol === "data:" ||
            (["https:", "http:"].includes(iconUrl.protocol) &&
             await api.permissions.contains({origins:[iconUrl.origin + "/*"]}))) {
          data = await pngIcon(tab.favIconUrl);
        }
      } catch (_) {}
    }
    if (!data && !fixedBrowser) {
      try {
        const url = new URL(api.runtime.getURL("/_favicon/"));
        url.searchParams.set("pageUrl", tab.url);
        url.searchParams.set("size", "32");
        data = await pngIcon(url.toString());
      } catch (_) {}
    }
    iconCache[domain] = {at:now, data};
  }));
  if (candidates.length) {
    const recent = Object.entries(iconCache).sort((a,b) => b[1].at - a[1].at).slice(0, 300);
    await api.storage.local.set({iconCache:Object.fromEntries(recent)});
  }
  let bytes = 0;
  const sent = new Set();
  for (const i of order) {
    const domain = reports[i].domain;
    const data = iconCache[domain]?.data;
    if (data && now - (iconCache[domain].sentAt || 0) >= 900000 &&
        !sent.has(domain) && bytes + data.length < 700000) {
      reports[i].icon = data;
      sent.add(domain);
      bytes += data.length;
    }
  }
  return {iconCache, sent};
}

function snapshot() {
  pending = true;
  // Refresh callers must wait for the queued pass, even during a heartbeat.
  if (!running) running = drainSnapshots();
  return running;
}

async function drainSnapshots() {
  try {
    while (pending) {
      pending = false;
      await sendSnapshot();
    }
  } finally {
    running = null;
  }
}

async function sendSnapshot() {
  try {
    const browser = await browserName();
    // Local storage is isolated by browser profile and survives restarts.
    const { paused = false, profileId } = await api.storage.local.get(["paused", "profileId"]);
    const profile = profileId || crypto.randomUUID();
    if (!profileId) await api.storage.local.set({profileId:profile});
    const windows = await api.windows.getAll({populate: true});
    const sourceTabs = paused ? [] : windows.flatMap(w => (w.tabs || [])
      .filter(t => !w.incognito && !t.incognito && domainOf(t.url))
      .map(t => ({url:t.url, favIconUrl:t.favIconUrl, id:String(t.id), domain:domainOf(t.url), selected:!!t.active && !!w.focused})));
    const tabs = sourceTabs.map(({id, domain, selected}) => ({id, domain, selected}));
    const {iconCache, sent} = await collectIcons(sourceTabs, tabs);
    const response = await api.runtime.sendNativeMessage(browser === "Safari" ? "com.tempolens.mac" : HOST, {type:"snapshot", browser, profile, paused, tabs});
    if (!response || !response.ok) throw new Error(response?.error || "Local app connection failed");
    const updates = {};
    if (sent.size) {
      for (const domain of sent) iconCache[domain].sentAt = Date.now();
      updates.iconCache = iconCache;
    }
    await api.storage.local.set({...updates, status:"connected", platform:response.platform || "TempoLens", lastSync:Date.now(), tabCount:tabs.length,
      activeDomain:(tabs.find(t => t.selected) || {}).domain || "", sites: [...new Set(tabs.map(t => t.domain))].sort()});
  } catch (e) {
    await api.storage.local.set({status:"disconnected", error:String(e.message || e)});
  }
}

let scheduled;
function scheduleSnapshot() {
  clearTimeout(scheduled);
  scheduled = setTimeout(snapshot, 300);
}
async function configureHeartbeat() {
  const platform = await api.runtime.getPlatformInfo?.() ?? {};
  const minutes = platform.os === "mac" ? 2 : 1;
  const alarm = await api.alarms.get("heartbeat");
  if (!alarm || alarm.periodInMinutes !== minutes) {
    await api.alarms.create("heartbeat", {periodInMinutes:minutes});
  }
}
api.tabs.onActivated.addListener(scheduleSnapshot);
api.tabs.onUpdated.addListener((_id, change) => {
  if (change.url || change.status === "complete") scheduleSnapshot();
});
api.tabs.onRemoved.addListener(scheduleSnapshot);
api.tabs.onCreated.addListener(scheduleSnapshot);
api.tabs.onReplaced?.addListener(scheduleSnapshot);
api.windows.onFocusChanged.addListener(scheduleSnapshot);
api.windows.onRemoved.addListener(scheduleSnapshot);
api.runtime.onStartup?.addListener(() => { configureHeartbeat(); snapshot(); });
api.runtime.onInstalled.addListener(() => { configureHeartbeat(); snapshot(); });
api.alarms.onAlarm.addListener(a => { if (a.name === "heartbeat") snapshot(); });
api.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message.type === "refresh-icons") {
    api.storage.local.remove("iconCache").then(() => snapshot()).then(() => reply({ok:true}));
    return true;
  }
  if (message.type === "refresh") {
    snapshot().then(() => reply({ok:true}));
    return true;
  }
});
