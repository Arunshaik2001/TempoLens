// Capture the real popup in an isolated Brave profile with synthetic demo state.
// Usage: BRAVE_BINARY=/path/to/Brave node capture-preview.cjs OUTPUT_DIR
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const source = path.resolve(__dirname, '../../shared/browser-extension');
const output = path.resolve(process.argv[2] || 'preview-captures');
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'tempolens-preview-'));
const extension = path.join(temp, 'extension');
const profile = path.join(temp, 'profile');
fs.mkdirSync(output, {recursive:true});
fs.cpSync(source, extension, {recursive:true});
const manifestPath = path.join(extension, 'manifest.json');
const manifest = JSON.parse(fs.readFileSync(manifestPath));
const digest = crypto.createHash('sha256').update(Buffer.from(manifest.key, 'base64')).digest('hex').slice(0, 32);
const id = [...digest].map(c => String.fromCharCode(97 + parseInt(c, 16))).join('');
manifest.background.service_worker = 'preview-worker.js';
fs.writeFileSync(manifestPath, JSON.stringify(manifest));
fs.writeFileSync(path.join(extension, 'preview-worker.js'),
  "chrome.runtime.onInstalled.addListener(() => chrome.storage.local.set({status:'connected',platform:'TempoLens for macOS',browser:'Brave',tabCount:4,sites:['youtube.com','openai.com','github.com'],activeDomain:'github.com',paused:false}));");
const binary = process.env.BRAVE_BINARY || '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser';
const proc = spawn(binary, ['--headless=new','--no-first-run','--no-default-browser-check',
  '--disable-background-networking','--remote-debugging-port=0','--user-data-dir='+profile,
  '--disable-extensions-except='+extension,'--load-extension='+extension,'about:blank'], {stdio:'ignore'});
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  let ws;
  try {
    let port;
    for (let i=0; i<100; i++) {
      try { port = fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]; break; } catch {}
      await sleep(100);
    }
    if (!port) throw Error('Brave debugging port unavailable');
    const target = await (await fetch('http://127.0.0.1:'+port+'/json/new?'+
      encodeURIComponent('chrome-extension://'+id+'/popup.html'), {method:'PUT'})).json();
    ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve,reject) => {ws.onopen=resolve;ws.onerror=reject;});
    let sequence=0;
    const calls=new Map();
    ws.onmessage=e => { const v=JSON.parse(e.data); if(calls.has(v.id)) { calls.get(v.id)(v); calls.delete(v.id); } };
    const send=(method,params={}) => new Promise(resolve => {
      const id=++sequence; calls.set(id,resolve); ws.send(JSON.stringify({id,method,params}));
    });
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride',{width:310,height:600,deviceScaleFactor:2,mobile:false});
    await sleep(1800);
    async function capture(name) {
      const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
      fs.writeFileSync(path.join(output,name),Buffer.from(shot.result.data,'base64'));
    }
    await capture('popup.png');
    await send('Runtime.evaluate',{expression:'chrome.storage.local.set({paused:true})',awaitPromise:true});
    await sleep(600);
    await capture('paused.png');
  } finally {
    if(ws) ws.close();
    proc.kill('SIGTERM');
    await new Promise(resolve => proc.once('exit',resolve));
    fs.rmSync(temp,{recursive:true,force:true});
  }
})().catch(e => {console.error(e);process.exitCode=1;});
