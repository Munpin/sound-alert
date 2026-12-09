// alert-rule.js
// 알림 규칙 (설계서 3절 '알림 화면'의 초깃값). 화면·소리와 떼어 두어 PC에서 따로 시험할 수 있게 한다.
//
// 규칙
//   1) 모델이 0.5초마다 6종 확률을 낸다. 가장 높은 클래스가 '그 외'가 아니고 확률이 0.7 이상이면 '들림'.
//   2) 같은 클래스가 2번 연속 '들림'이면 알림.
//   3) 한 번 알린 소리는 5초 동안 조용해져야(그 클래스가 '들림'이 아니어야) 다시 알린다.
//   4) 알림음·진동이 끝나고 0.5초가 지날 때까지 판단을 멈춘다(mute). 휴대폰이 자기 알림 소리를 듣지 않게.
//      멈춘 동안은 들을 수 없으므로 '조용함'으로 세지 않는다. 5초는 멈춤이 끝난 뒤부터 센다.

export const RULE = {
  threshold: 0.7,     // 확률 기준
  consecutive: 2,     // 연속 횟수
  quietMs: 5000,      // 같은 소리 다시 알리기 전 조용해야 하는 시간
  muteAfterMs: 500,   // 알림음·진동이 끝난 뒤 판단을 멈추는 시간
};

export class AlertRule {
  constructor(classes, rule = RULE) {
    this.classes = classes;
    this.rule = { ...rule };
    this.reset();
  }

  reset() {
    this.streakCls = null;   // 연속으로 들린 클래스
    this.streak = 0;         // 몇 번 연속인지
    this.lastHeard = {};     // 클래스별 마지막으로 '들림'이었던 시각 (ms)
    this.alerted = {};       // 클래스별 '알린 뒤 아직 조용해지지 않음'
    this.muteUntil = 0;      // 이 시각 전에는 판단하지 않음
  }

  isMuted(now) { return now < this.muteUntil; }

  /** 알림음·진동이 끝나는 시각(endAt)을 받아, 그 뒤 muteAfterMs까지 판단을 멈춘다 */
  muteUntilEnd(endAt) {
    this.muteUntil = Math.max(this.muteUntil, endAt + this.rule.muteAfterMs);
    this.streakCls = null; this.streak = 0;
  }

  /**
   * 모델 한 번의 결과를 넣는다.
   * @returns {{top:string, prob:number, heard:boolean, alert:null|{cls:string, prob:number}}}
   */
  step(probs, now) {
    let best = 0;
    for (let i = 1; i < probs.length; i++) if (probs[i] > probs[best]) best = i;
    const top = this.classes[best], prob = probs[best];
    const heard = top !== 'other' && prob >= this.rule.threshold;

    // 알린 클래스가 5초 조용했으면 다시 알릴 수 있게 푼다 (멈춘 시간은 조용함으로 세지 않음)
    for (const c of Object.keys(this.alerted)) {
      if (!this.alerted[c]) continue;
      const quietFrom = Math.max(this.lastHeard[c] ?? 0, this.muteUntil);
      if (now - quietFrom >= this.rule.quietMs) this.alerted[c] = false;
    }

    if (!heard) { this.streakCls = null; this.streak = 0; return { top, prob, heard, alert: null }; }

    this.lastHeard[top] = now;
    if (top === this.streakCls) this.streak++;
    else { this.streakCls = top; this.streak = 1; }

    let alert = null;
    if (this.streak >= this.rule.consecutive && !this.alerted[top]) {
      this.alerted[top] = true;
      alert = { cls: top, prob };
    }
    return { top, prob, heard, alert };
  }
}
