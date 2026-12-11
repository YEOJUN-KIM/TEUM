// Tiny adb + uiautomator helpers for driving the REAL system document picker on the AVD (dev/verification only).
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';

export const ADB = path.join(os.homedir(), 'AppData/Local/Android/Sdk/platform-tools/adb.exe');
export const adb = (...a) => execFileSync(ADB, a, { encoding: 'utf8', maxBuffer: 1 << 28 }).replace(/\r/g, '');
export const adbBuf = (...a) => execFileSync(ADB, a, { maxBuffer: 1 << 28 });
export const sleep = ms => new Promise(r => setTimeout(r, ms));

export function dump() {
  let xml = '';
  for (let i = 0; i < 4 && !xml; i++) {           // uiautomator is occasionally killed by the system; just retry
    try { adb('shell', 'uiautomator', 'dump', '/sdcard/ui.xml'); xml = adb('exec-out', 'cat', '/sdcard/ui.xml'); }
    catch (e) { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 1500); }
  }
  const nodes = [];
  for (const m of xml.matchAll(/<node ([^>]*?)\/?>/g)) {
    const at = {};
    for (const a of m[1].matchAll(/([\w-]+)="([^"]*)"/g)) at[a[1]] = a[2].replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
    const b = /\[(\d+),(\d+)\]\[(\d+),(\d+)\]/.exec(at.bounds || '');
    if (b) { at.cx = (+b[1] + +b[3]) / 2; at.cy = (+b[2] + +b[4]) / 2; at.x1 = +b[1]; at.y1 = +b[2]; at.x2 = +b[3]; at.y2 = +b[4]; }
    nodes.push(at);
  }
  return nodes;
}
export const find = (nodes, pred) => nodes.find(pred);
export const tap = n => adb('shell', 'input', 'tap', String(Math.round(n.cx)), String(Math.round(n.cy)));
export const focus = () => (adb('shell', 'dumpsys', 'window').match(/mCurrentFocus=.*$/m) || [''])[0];
export const inPicker = () => /documentsui/i.test(focus());

if (process.argv[1] && process.argv[1].endsWith('avd_ui.mjs')) {
  console.log(focus());
  for (const n of dump()) if (n.text || n['content-desc'] || n['resource-id']) console.log(JSON.stringify({ t: n.text, d: n['content-desc'], id: n['resource-id'], c: n.clickable, at: [n.cx, n.cy] }));
}
