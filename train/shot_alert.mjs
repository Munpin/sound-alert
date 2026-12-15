// 발표용 알림 앱 화면 캡처 (12/10): 휴대폰 크기(412×915) 헤드리스 크롬, wav를 가짜 마이크로 넣어 알림이 뜨면 찍는다.
// python train/serve_web.py 8765 web  →  node train/shot_alert.mjs <wav> <포트> <알림 화면 png> <목록 화면 png>
import { spawn } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [wav, port, outAlert, outMain] = process.argv.slice(2);
const prof = mkdtempSync(join(tmpdir(), 'shot-'));
const chrome = spawn('C:/Program Files/Google/Chrome/Application/chrome.exe', [
  '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`,
  '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${wav}`,
  '--lang=ko-KR', 'about:blank',
], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let tabs;
for (let i = 0; i < 50; i++) { try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (tabs.length) break; } catch (_) {} await sleep(200); }
const ws = new WebSocket(tabs.find((t) => t.type === 'page').webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const wait = new Map();
ws.addEventListener('message', (m) => { const d = JSON.parse(m.data); if (d.id && wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true, userGesture: true })).result?.result?.value;
const shot = async (file) => writeFileSync(file, Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).result.data, 'base64'));

await send('Emulation.setDeviceMetricsOverride', { width: 412, height: 915, deviceScaleFactor: 2, mobile: true });
await send('Page.navigate', { url: `http://127.0.0.1:8765/alert.html` });
for (let i = 0; i < 100; i++) { if (await ev(`!document.getElementById('startBtn').disabled`)) break; await sleep(200); }
await ev(`document.getElementById('startBtn').click()`);
for (let i = 0; i < 240; i++) { if (await ev(`!document.getElementById('overlay').classList.contains('hidden')`)) break; await sleep(500); }
await sleep(3200);   // 깜빡임(3초)이 끝난 뒤
await shot(outAlert);
await ev(`document.getElementById('overlay').click()`);
await sleep(1200);
await shot(outMain);
console.log('알림:', JSON.stringify(await ev(`window.alertApp.log.alerts.map(a => [a.cls, +a.prob.toFixed(3)])`)));
ws.close(); chrome.kill();
