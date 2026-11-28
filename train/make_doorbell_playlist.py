"""초인종 스피커 재생 파일 만들기 (11/28, 초인종 고장 이후).

예전 휴대폰 녹음 앱으로 녹음한 진짜 벨(old_sound-alert/data/raw/doorbell/d0_door_quiet_phone_0N.m4a)을
벨 본체 자리에 둔 스피커로 틀고, 휴대폰 크롬 웹앱으로 녹음한다(설계서 4절, 9절 11/28).
  원본 나눔: 학습 d0_01~03, 검증 d0_04, 시험 d0_05 (같은 원본이 두 분할에 들어가지 않게)
  벨 구간: 400~3000 Hz 에너지가 처음 0.4초 배경보다 10 dB 넘게 큰 가장 긴 구간(10 ms 단위), 앞 0.3초·뒤 0.3초 포함
  음량: 벨 구간 RMS를 −23 dBFS로 맞춤(최고점 −1 dBFS 이하). 앞뒤 20 ms는 부드럽게 켜고 끔
  구성: 30초 대기 → 벨 10번(벨 시작 간격 10초) → 10초 대기. 48 kHz 모노 16비트
  빈 시간에는 아주 작은 잡음(−70 dBFS)을 깔아 블루투스 스피커가 절전으로 소리 앞부분을 먹지 않게 함
  볼륨 맞추기 파일: 학습 원본 d0_02 벨 3번(10초 간격). d0_01은 높은 소리가 유난히 커서(가장 가까이서 녹음한 듯) 기준으로 안 씀

old_sound-alert는 읽기만 한다. 결과는 data/raw/doorbell_playback/ (저장소에 안 올림)

사용법: python train/make_doorbell_playlist.py
"""

import csv
import sys
import wave
from pathlib import Path

import av
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OLD = Path("C:/old_sound-alert/data/raw/doorbell")
OUT = ROOT / "data" / "raw" / "doorbell_playback"
SR = 48000
LEAD, STEP, TAIL, N = 30.0, 10.0, 10.0, 10
PAD = 0.3
RMS_DB, PEAK_DB, FLOOR_DB, FADE = -23.0, -1.0, -70.0, 0.02
LISTS = {
    "train": [1, 2, 3, 1, 2, 3, 1, 2, 3, 1],
    "val": [4] * 10,
    "test": [5] * 10,
    "calibrate": [2, 2, 2],
}


def read_m4a(p):
    c = av.open(str(p))
    st = c.streams.audio[0]
    assert st.rate == SR, f"{p.name}: 표본율 {st.rate}"
    chunks = []
    for fr in c.decode(st):
        a = fr.to_ndarray().astype(np.float64)
        if a.ndim == 2:
            a = a.mean(axis=0)
        chunks.append(a)
    c.close()
    x = np.concatenate(chunks)
    return x / 32768.0 if np.abs(x).max() > 1.5 else x


def ring_span(x):
    h = int(0.01 * SR)
    n = len(x) // h
    X = np.fft.rfft(x[:n * h].reshape(n, h) * np.hanning(h), axis=1)
    f = np.fft.rfftfreq(h, 1 / SR)
    m = (f >= 400) & (f < 3000)
    e = 10 * np.log10(np.mean(np.abs(X[:, m]) ** 2, axis=1) + 1e-20)
    bg = np.median(e[:40])
    on = e > bg + 10
    best, i = (0, 0), 0
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            if j - i > best[1] - best[0]:
                best = (i, j)
            i = j
        else:
            i += 1
    # 벨은 '딩'과 '동' 두 덩어리(사이 0.1초쯤 끊김) → 0.3초 안에 이어지는 덩어리는 합침
    a, b = best
    while True:
        k = b
        while k < n and not on[k]:
            k += 1
        if k < n and k - b <= 30:
            j = k
            while j < n and on[j]:
                j += 1
            b = j
        else:
            break
    while True:
        k = a - 1
        while k >= 0 and not on[k]:
            k -= 1
        if k >= 0 and a - 1 - k <= 30:
            j = k
            while j >= 0 and on[j]:
                j -= 1
            a = j + 1
        else:
            break
    return a * 0.01, b * 0.01


def clip(k):
    x = read_m4a(OLD / f"d0_door_quiet_phone_0{k}.m4a")
    a, b = ring_span(x)
    s, e = max(0, int((a - PAD) * SR)), min(len(x), int((b + PAD) * SR))
    y = x[s:e].copy()
    ring = x[int(a * SR):int(b * SR)]
    g = 10 ** (RMS_DB / 20) / np.sqrt(np.mean(ring ** 2))
    g = min(g, 10 ** (PEAK_DB / 20) / np.abs(y).max())
    y *= g
    nf = int(FADE * SR)
    ramp = np.linspace(0, 1, nf)
    y[:nf] *= ramp
    y[-nf:] *= ramp[::-1]
    return y, a, b, s / SR, 20 * np.log10(g)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    clips = {}
    print("원본 벨 구간 (400~3000 Hz, 처음 0.4초 배경 +10 dB)")
    for k in range(1, 6):
        y, a, b, s, gdb = clip(k)
        clips[k] = (y, a - s)
        print(f"  d0_0{k}: 벨 {a:.2f}~{b:.2f}초 = {b - a:.2f}초, 자른 길이 {len(y) / SR:.2f}초, 음량 조정 {gdb:+.1f} dB")
    for name, order in LISTS.items():
        step = STEP
        lead = 5.0 if name == "calibrate" else LEAD
        total = lead + step * (len(order) - 1) + max(len(clips[k][0]) for k in order) / SR + (5.0 if name == "calibrate" else TAIL)
        out = rng.standard_normal(int(total * SR)) * 10 ** (FLOOR_DB / 20)
        rows = []
        for i, k in enumerate(order):
            y, off = clips[k]
            t_ring = lead + i * step              # 벨 시작 시각
            t0 = t_ring - off
            s = int(round(t0 * SR))
            out[s:s + len(y)] += y
            rows.append(dict(n=i + 1, source=f"d0_door_quiet_phone_0{k}.m4a", ring_start_sec=round(t_ring, 3),
                             clip_start_sec=round(t0, 3), clip_len_sec=round(len(y) / SR, 3)))
        pcm = np.clip(np.round(out * 32767), -32768, 32767).astype(np.int16)
        p = OUT / f"doorbell_{name}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        with open(OUT / f"doorbell_{name}.csv", "w", encoding="utf-8", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)
        srcs = sorted(set(order))
        print(f"[저장] {p.relative_to(ROOT)}: {len(pcm) / SR:.1f}초, 벨 {len(order)}번, 원본 d0_" + ",".join(f"0{k}" for k in srcs))


if __name__ == "__main__":
    main()
