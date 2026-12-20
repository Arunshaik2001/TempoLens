const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const script = name => fs.readFileSync("shared/browser-extension/" + name + ".js", "utf8");
const event = {addListener() {}};
const store = {browser:"Brave", profileId:"profile", activeDomain:"", status:"connected"};
let tab = {active:true, url:"https://example.org/page?private=yes"};
const elements = {};
const document = {getElementById(id) {
  return elements[id] ??= {querySelector(){return this;},addEventListener(name, fn){this[name]=fn;}};
}};
let release, sends = 0, listener;
const chrome = {
  storage:{local:{get:async()=>({...store}),set:async data=>Object.assign(store,data)},onChanged:event},
  runtime:{getURL:()=>"chrome-extension://test/", onInstalled:event,
    onMessage:{addListener(fn){listener=fn;}},
    sendMessage:msg=>new Promise(resolve=>listener(msg,{},resolve)),
    sendNativeMessage:async(_, data)=>{
      assert.equal(data.tabs[0].selected,false);
      if (++sends === 1) await new Promise(resolve=>{release=resolve;});
      return {ok:true};
    }},
  alarms:{onAlarm:event},
  windows:{getAll:async()=>[{focused:false,tabs:[tab]}],onFocusChanged:event,onRemoved:event},
  tabs:{onActivated:event,onUpdated:event,onCreated:event,onRemoved:event,
    query:async opts=>opts.active && opts.currentWindow ? [tab] : []}
};
(async()=>{
  const worker = vm.createContext({chrome,URL});
  const popup = vm.createContext({chrome,URL,document});
  vm.runInContext(script("worker"),worker);
  vm.runInContext(script("popup"),popup);
  await vm.runInContext("render()",popup);
  assert.equal(elements.current.textContent,"example.org");
  const heartbeat = vm.runInContext("snapshot()",worker);
  await new Promise(resolve=>setImmediate(resolve));
  let finished = false;
  const refresh = elements.refresh.click().then(()=>{finished=true;});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(finished,false);
  release();
  await Promise.all([heartbeat,refresh]);
  assert.equal(sends,2);
  assert.equal(store.activeDomain,"");
  assert.equal(elements.current.textContent,"example.org");
  for (const [input, expected] of [
    [{url:"https://other.org/test"},"other.org"],
    [{url:"brave://settings/"},"This page isn’t tracked"],
    [{incognito:true,url:"https://secret.example/"},"Private tab"],
    [undefined,"No active tab"]]) {
    tab=input;
    await vm.runInContext("render()",popup);
    assert.equal(elements.current.textContent,expected);
  }
  store.paused=true;
  await vm.runInContext("render()",popup);
  assert.equal(elements.current.textContent,"Tracking paused");
  console.log("Popup focus, concurrent refresh and privacy checks passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
