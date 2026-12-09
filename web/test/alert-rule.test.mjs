// 알림 규칙 시험: node web/test/alert-rule.test.mjs
import assert from 'node:assert/strict';
import { AlertRule } from '../alert-rule.js';

const C = ['doorbell', 'knock', 'baby_cry', 'siren', 'horn', 'other'];
const P = (cls, p) => C.map((c) => (c === cls ? p : (1 - p) / 5));
const run = (r, seq, t0 = 0) => seq.map(([cls, p], i) => r.step(P(cls, p), t0 + i * 500).alert?.cls ?? null);
let n = 0;
const ok = (name, fn) => { fn(); n++; console.log('통과', name); };

ok('1번만 들리면 알리지 않음', () => {
  assert.deepEqual(run(new AlertRule(C), [['siren', 0.9], ['other', 0.9], ['siren', 0.9], ['other', 0.9]]), [null, null, null, null]);
});
ok('2번 연속이면 두 번째에 알림', () => {
  assert.deepEqual(run(new AlertRule(C), [['siren', 0.9], ['siren', 0.9]]), [null, 'siren']);
});
ok('0.7 미만은 들림이 아님 (0.69 두 번)', () => {
  assert.deepEqual(run(new AlertRule(C), [['siren', 0.69], ['siren', 0.69]]), [null, null]);
});
ok('0.7 정확히는 들림', () => {
  assert.deepEqual(run(new AlertRule(C), [['horn', 0.7], ['horn', 0.7]]), [null, 'horn']);
});
ok('다른 클래스가 끼면 연속이 끊김', () => {
  assert.deepEqual(run(new AlertRule(C), [['siren', 0.9], ['horn', 0.9], ['siren', 0.9]]), [null, null, null]);
});
ok('그 외는 확률이 높아도 알리지 않음', () => {
  assert.deepEqual(run(new AlertRule(C), [['other', 0.99], ['other', 0.99]]), [null, null]);
});
ok('계속 들리면 한 번만 알림', () => {
  const out = run(new AlertRule(C), Array(30).fill(['siren', 0.9]));
  assert.equal(out.filter(Boolean).length, 1);
});
ok('5초 조용해진 뒤에는 다시 알림, 4.5초면 안 함', () => {
  const r = new AlertRule(C);
  // 0, 0.5초 사이렌 → 알림. 마지막 들림 0.5초
  assert.deepEqual(run(r, [['siren', 0.9], ['siren', 0.9]]), [null, 'siren']);
  // 1.0~4.5초 조용 (8번). 5.0초에 다시 들림: 마지막 들림(0.5초)에서 4.5초 → 아직 못 풂
  const a = run(r, [...Array(8).fill(['other', 0.9]), ['siren', 0.9], ['siren', 0.9]], 1000);
  assert.deepEqual(a.filter(Boolean), []);
  // 5.5초가 마지막 들림. 6.0~10.5초 조용(10번) → 11.0초에 5.5초 지남 → 풀림, 11.5초에 알림
  const b = run(r, [...Array(10).fill(['other', 0.9]), ['siren', 0.9], ['siren', 0.9]], 6000);
  assert.deepEqual(b.slice(-2), [null, 'siren']);
});
ok('다른 소리는 따로 알림 (사이렌 뒤 바로 경적)', () => {
  const out = run(new AlertRule(C), [['siren', 0.9], ['siren', 0.9], ['horn', 0.9], ['horn', 0.9]]);
  assert.deepEqual(out, [null, 'siren', null, 'horn']);
});
ok('멈춤: 알림 끝 + 0.5초 전에는 멈춤, 멈춘 시간은 조용함으로 안 셈', () => {
  const r = new AlertRule(C);
  run(r, [['siren', 0.9], ['siren', 0.9]]);       // 0.5초에 알림
  r.muteUntilEnd(500 + 3400);                       // 사이렌 진동 3.4초 → 3.9초에 끝, 4.4초까지 멈춤
  assert.equal(r.isMuted(4399), true);
  assert.equal(r.isMuted(4400), false);
  // 멈춤 끝(4.4초) 뒤 5초 = 9.4초 전에는 다시 알리지 않음
  assert.equal(r.step(P('siren', 0.9), 9000).alert, null);
  assert.equal(r.step(P('siren', 0.9), 9500).alert, null);   // 9.0초에 들림 → 다시 5초 필요
});
console.log(`모두 통과 (${n}개)`);
