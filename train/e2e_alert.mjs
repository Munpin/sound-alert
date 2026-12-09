// 헤드리스 크롬 + 가짜 마이크(wav 파일)로 web/alert.html을 끝까지 돌려 본다 (12/10).
// 크롬이 wav 파일을 마이크 소리처럼 넣어 주므로, 마이크 → 판단 → 알림 규칙 → 알림 화면까지 실제 페이지 코드가 돈다.
// 1) python train/serve_web.py 8765 web      (윈도의 python http.server는 .js를 text/plain으로 보내 모듈이 안 열림)
// 2) node train/e2e_alert.mjs <wav> <초> <디버그 포트> [모든 판단을 저장할 json]
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [wav, secs = '60', port = '9333'] = process.argv.slice(2);
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const prof = mkdtempSync(join(tmpdir(), 'e2e-'));
const chrome = spawn(CHROME, [
  '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`,
  '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${wav}`,
  '--autoplay-policy=no-user-gesture-required', 'about:blank',
], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let tabs;
for (let i = 0; i < 50; i++) {
  try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (tabs.length) break; } catch (_) {}
  await sleep(200);
}
const page = tabs.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const wait = new Map();
const errors = [], logs = [];
ws.addEventListener('message', (m) => {
  const d = JSON.parse(m.data);
  if (d.id && wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); }
  if (d.method === 'Log.entryAdded') logs.push(d.params.entry.level + ' ' + d.params.entry.text + ' ' + (d.params.entry.url || ''));
  if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
  if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') errors.push(d.params.args.map((a) => a.value ?? a.description).join(' '));
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true, userGesture: true })).result?.result?.value;

await send('Runtime.enable');
await send('Page.enable');
await send('Log.enable');
await send('Page.navigate', { url: 'http://127.0.0.1:8765/alert.html' });
for (let i = 0; i < 100; i++) { if (await ev(`!!document.getElementById('startBtn') && !document.getElementById('startBtn').disabled`)) break; await sleep(200); }
const dbg = await send('Runtime.evaluate', { expression: `JSON.stringify({u: location.href, b: document.getElementById('startBtn')?.textContent, e: document.getElementById('errBanner')?.textContent, a: typeof window.alertApp})`, returnByValue: true });
console.log('상태:', JSON.stringify(dbg.result));
const f2 = await send('Runtime.evaluate', { expression: `Promise.all(['./audio-input.js','./recorder.js','./alert-rule.js','./vendor/ort.wasm.min.mjs','./models/v3.onnx'].map(u => fetch(u).then(r => u + ' ' + r.status + ' ' + r.headers.get('content-type')).catch(e => u + ' ERR ' + e)))`, awaitPromise: true, returnByValue: true });
console.log('파일:', JSON.stringify(f2.result));
console.log('로그:', JSON.stringify(logs));
console.log('모델 확인:', JSON.stringify(await ev('window.alertApp.log.selfCheck')));
await ev(`document.getElementById('startBtn').click()`);
await sleep(Number(secs) * 1000);
const out = await ev(`(() => { const L = window.alertApp.log; const runs = L.runs.filter(r => !r.muted);
  const ms = runs.map(r => r.ms); return {
  state: document.getElementById('stateText').textContent, err: document.getElementById('errBanner').textContent,
  method: L.sessions[0] && L.sessions[0].methodLabel, runs: runs.length, muted: L.runs.length - runs.length,
  msMean: ms.reduce((a,b)=>a+b,0)/ms.length, msMax: Math.max(...ms),
  alerts: L.alerts.map(a => [((a.perf - L.sessions[0].startPerf)/1000).toFixed(1) + 's', a.cls, a.prob.toFixed(3)]),
  overlay: document.getElementById('overlay').className, ovName: document.getElementById('ovName').textContent,
  listItems: document.querySelectorAll('#alertList li').length,
  sw: navigator.serviceWorker.controller ? 'controlled' : 'not yet' }; })()`);
console.log(JSON.stringify(out, null, 1));
console.log('페이지 오류:', errors.length ? errors : '없음');
if (process.argv[5]) {
  const full = await ev(`JSON.stringify({start: window.alertApp.log.sessions[0].startPerf, runs: window.alertApp.log.runs, alerts: window.alertApp.log.alerts})`);
  (await import('node:fs')).writeFileSync(process.argv[5], full);
}
ws.close(); chrome.kill();
