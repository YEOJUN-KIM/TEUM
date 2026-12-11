// Tiny Chrome-DevTools-Protocol helper for the debuggable WebView (adb forward tcp:9333 ...). Dev/verification only.
// usage: node cdp.mjs '<js expression>'   (awaits promises, prints JSON)
const list = await (await fetch('http://localhost:9333/json')).json();
const page = list.find(p => p.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener('open', r));
let n = 0;
const send = (method, params = {}) => new Promise(res => {
  const id = ++n;
  const h = ev => { const m = JSON.parse(ev.data); if (m.id === id) { ws.removeEventListener('message', h); res(m); } };
  ws.addEventListener('message', h);
  ws.send(JSON.stringify({ id, method, params }));
});
const r = await send('Runtime.evaluate', { expression: process.argv[2], awaitPromise: true, returnByValue: true });
console.log(JSON.stringify(r.result?.result?.value ?? r.result ?? r, null, 1));
ws.close();
