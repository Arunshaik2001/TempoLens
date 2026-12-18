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
  const { iconCache = {} } = await chrome.storage.local.get("iconCache");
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
             await chrome.permissions.contains({origins:[iconUrl.origin + "/*"]}))) {
          data = await pngIcon(tab.favIconUrl);
        }
      } catch (_) {}
    }
    if (!data) {
      try {
        const url = new URL(chrome.runtime.getURL("/_favicon/"));
        url.searchParams.set("pageUrl", tab.url);
        url.searchParams.set("size", "32");
        data = await pngIcon(url.toString());
      } catch (_) {}
    }
    iconCache[domain] = {at:now, data};
  }));
  if (candidates.length) {
    const recent = Object.entries(iconCache).sort((a,b) => b[1].at - a[1].at).slice(0, 300);
    await chrome.storage.local.set({iconCache:Object.fromEntries(recent)});
  }
  let bytes = 0;
  const sent = new Set();
  for (const i of order) {
    const domain = reports[i].domain;
    const data = iconCache[domain]?.data;
    if (data && !sent.has(domain) && bytes + data.length < 700000) {
      reports[i].icon = data;
      sent.add(domain);
      bytes += data.length;
    }
  }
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
        .map(t => ({url:t.url, favIconUrl:t.favIconUrl, id:String(t.id), domain:domainOf(t.url), selected:!!t.active && !!w.focused})));
      const tabs = sourceTabs.map(({id, domain, selected}) => ({id, domain, selected}));
      await collectIcons(sourceTabs, tabs);
      const response = await chrome.runtime.sendNativeMessage(HOST, {type:"snapshot", browser, paused, tabs});
      if (!response || !response.ok) throw new Error(response?.error || "Local app connection failed");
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
  if (message.type === "refresh-icons") {
    chrome.storage.local.remove("iconCache").then(() => snapshot()).then(() => reply({ok:true}));
    return true;
  }
  if (message.type === "refresh") {
    snapshot().then(() => reply({ok:true}));
    return true;
  }
});
