"""초인종 스피커 볼륨 맞추기 (11/28).

휴대폰을 11/26 s01을 녹음한 책상 자리에 두고, 벨 본체 자리의 스피커로 doorbell_calibrate.wav(벨 3번)를 틀어
크롬 웹앱으로 녹음한 파일을 넣으면, 벨 크기를 11/26 s01(진짜 벨, 같은 책상 자리)과 비교한다.
  벨 크기 = 400~3000 Hz 대역의 50 ms 조각 크기 중 벨 구간 최댓값 (dBFS)
  11/26 s01 벨 구간은 data/segments/doorbell_1126_s01_desk_phone.csv의 doorbell 줄
  맞추기 녹음의 벨 구간은 대역 크기가 파일 중앙값보다 15 dB 넘게 큰 구간(1.5초 안은 하나로, 1초 미만 버림)

사용법: python train/check_doorbell_level.py data/raw/self_record/<맞추기 녹음>.wav
"""

import csv
import sys
import wave
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "data" / "raw" / "doorbell_1126_s01_desk_phone.wav"
REF_SEG = ROOT / "data" / "segments" / "doorbell_1126_s01_desk_phone.csv"
HOP = 0.05


def read(p):
    w = wave.open(str(p))
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768.0
    if w.getnchannels() > 1:
        x = x.reshape(-1, w.getnchannels()).mean(axis=1)
    return x, sr


def band_db(x, sr):
    h = int(HOP * sr)
    n = len(x) // h
    X = np.fft.rfft(x[:n * h].reshape(n, h) * np.hanning(h), axis=1)
    f = np.fft.rfftfreq(h, 1 / sr)
    m = (f >= 400) & (f < 3000)
    p = np.sum(np.abs(X[:, m]) ** 2, axis=1) / np.sum(np.hanning(h) ** 2) * 2 / h
    return 10 * np.log10(p + 1e-20)


def peaks(e, spans):
    return [float(e[int(a / HOP):max(int(a / HOP) + 1, int(b / HOP))].max()) for a, b in spans]


def find(e):
    on = e > np.median(e) + 15
    segs, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]:
                j += 1
            if segs and i * HOP - segs[-1][1] < 1.5:   # 벨은 딩(약 0.75초)과 동 사이가 끊김 → 1.5초 안은 하나로
                segs[-1][1] = j * HOP
            else:
                segs.append([i * HOP, j * HOP])
            i = j
        else:
            i += 1
    return [s for s in segs if s[1] - s[0] >= 1.0]


def main():
    x, sr = read(REF)
    spans = [(float(r["start"]), float(r["end"])) for r in csv.DictReader(open(REF_SEG, encoding="utf-8")) if r["label"] == "doorbell"]
    ref = peaks(band_db(x, sr), spans)
    y, sr2 = read(Path(sys.argv[1]))
    e = band_db(y, sr2)
    found = find(e)
    got = peaks(e, found)
    print(f"기준 11/26 s01 진짜 벨 {len(ref)}번: 중앙값 {np.median(ref):.1f} dBFS (범위 {min(ref):.1f}~{max(ref):.1f})")
    print(f"맞추기 녹음 {Path(sys.argv[1]).name}: 벨 {len(got)}번 찾음 " + ", ".join(f"{a:.1f}초 {g:.1f}" for (a, _), g in zip(found, got)))
    if not got:
        print("벨을 못 찾음. 볼륨을 올려 다시 녹음")
        return
    d = np.median(got) - np.median(ref)
    print(f"차이: {d:+.1f} dB → ", end="")
    if abs(d) <= 3:
        print("통과(±3 dB 안). 이 볼륨으로 고정")
    else:
        print(f"스피커 볼륨을 약 {abs(d):.0f} dB {'내리기' if d > 0 else '올리기'}")


if __name__ == "__main__":
    main()
