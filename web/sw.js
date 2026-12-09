// sw.js — 서비스 워커 (설계서 3절 ③: 한 번 연 뒤에는 인터넷 없이 동작)
// 서비스 워커는 브라우저가 페이지와 따로 돌리는 작은 프로그램이다. 여기서는 파일을 휴대폰에 저장해 두는 일만 한다.
//
// - 모델(.onnx)과 wasm처럼 크고 잘 안 바뀌는 파일: 저장해 둔 것을 먼저 쓴다(빠름).
//   모델을 바꿀 때는 파일 이름을 바꾼다(v3.onnx → v4.onnx).
// - 페이지와 js: 인터넷이 되면 새로 받고(고친 내용이 바로 보이게), 안 되면 저장해 둔 것을 쓴다.

const CACHE = 'sound-alert-1210a';
const PRECACHE = [
  './alert.html', './alert-rule.js', './audio-input.js', './recorder.js', './manifest.webmanifest',
  './vendor/ort.wasm.min.mjs', './vendor/ort-wasm-simd-threaded.mjs', './vendor/ort-wasm-simd-threaded.wasm',
  './models/v3.onnx', './test/fixtures_v3.json', './icons/icon-192.png', './icons/icon-512.png',
];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  const big = /\.(onnx|wasm)$/.test(new URL(req.url).pathname);
  e.respondWith(big ? cacheFirst(req) : networkFirst(req));
});

async function cacheFirst(req) {
  const hit = await caches.match(req, { ignoreSearch: true });
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) (await caches.open(CACHE)).put(req, res.clone());
  return res;
}

async function networkFirst(req) {
  try {
    const res = await fetch(req);
    if (res.ok) (await caches.open(CACHE)).put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await caches.match(req, { ignoreSearch: true });
    if (hit) return hit;
    throw err;
  }
}
