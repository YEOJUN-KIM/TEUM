const list = await (await fetch('http://localhost:9333/json')).json();
const ws = new WebSocket(list.find(p => p.type === 'page').webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener('open', r));
let n = 0; const send = (method, params = {}) => new Promise(res => { const id = ++n; const h = ev => { const m = JSON.parse(ev.data); if (m.id === id) { ws.removeEventListener('message', h); res(m); } }; ws.addEventListener('message', h); ws.send(JSON.stringify({ id, method, params })); });
for (const url of ['about:blank', 'data:text/html,<title>x</title>', 'https://example.com/', 'file:///data/data/dev.studypoc.tum/files/m02/data/study.sqlite3', 'https://appassets.androidplatform.net/../etc/passwd', 'https://appassets.androidplatform.net/data/x.sqlite3']) {
  const nav = await send('Page.navigate', { url });
  await new Promise(r => setTimeout(r, 1500));
  const t = await send('Runtime.evaluate', { expression: 'JSON.stringify([location.href, typeof window.StudyBridge, document.body?document.body.innerText.slice(0,40):null])', returnByValue: true });
  console.log(url, '=>', t.result?.result?.value ?? JSON.stringify(t.result));
}
ws.close();
