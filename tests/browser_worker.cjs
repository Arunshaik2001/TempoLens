const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const crypto = require("node:crypto").webcrypto;
const worker = fs.readFileSync("shared/browser-extension/worker.js", "utf8");

async function run(scheme, storage, brave=false) {
  let message;
  const event = {addListener() {}};
  const api = {
    runtime: {getURL: () => scheme + "://example/", onInstalled:event, onMessage:event,
      sendNativeMessage: async (host, data) => {message = {host, data}; return {ok:true};}},
    alarms:{onAlarm:event}, storage:{local:{get:async()=>storage,set:async data=>Object.assign(storage,data)}},
    windows:{onFocusChanged:event,onRemoved:event,getAll:async()=>[
      {focused:true,tabs:[{id:1,url:"https://example.com/private?q=secret",active:true},
                          {id:2,url:"https://private.org/",incognito:true}]},
      {incognito:true,tabs:[{id:3,url:"https://private.net/"}]}]},
    tabs:{onActivated:event,onRemoved:event,onUpdated:event,onCreated:event}
  };
  const ctx = vm.createContext({[scheme === "chrome-extension" ? "chrome":"browser"]:api,
    navigator:{brave:{isBrave:async()=>brave}}, crypto, URL});
  await vm.runInContext(worker + "\nsnapshot()", ctx);
  assert.equal(message.data.tabs.length,1);
  assert.equal(message.data.tabs[0].domain,"example.com");
  assert.equal(JSON.stringify(message).includes("secret"),false);
  assert.ok(message.data.profile);
  return message;
}
(async()=>{
  for (const [scheme, name] of [["chrome-extension","Chrome"],["chrome-extension","Brave"],
                               ["moz-extension","Firefox"],["safari-web-extension","Safari"]]) {
    const storage = {};
    const first = await run(scheme,storage,name==="Brave");
    assert.equal(first.data.browser,name);
    assert.equal(first.host,name==="Safari"?"com.tempolens.mac":"com.tempolens.host");
    assert.equal(first.data.profile,(await run(scheme,storage)).data.profile);
    assert.notEqual(first.data.profile,(await run(scheme,{})).data.profile);
  }
  console.log("Browser profile isolation and domain filtering passed");
})();
