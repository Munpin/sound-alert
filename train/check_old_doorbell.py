"""예전(2주차 베이스라인) 휴대폰 녹음 앱 초인종 녹음 확인 (11/28, 초인종 고장으로 대안 검토).

old_sound-alert는 읽기만 한다. 파일을 복사하지 않고 그 자리에서 읽어 숫자와 그림만 만든다.
  - 파일마다: 표본율, 길이, 최댓값, 배경 크기(50 ms 조각 RMS 10번째 백분위), 벨 개수, 벨 크기(배경보다)
  - 벨 평균 스펙트럼을 11/26 크롬 경로 녹음(doorbell_1126_s01, 벨 10번)과 비교
  - 높은 주파수가 남아 있는지(4~8 kHz 대역 크기): 녹음 앱이 소리를 깎았는지 보는 용도

사용법: python train/check_old_doorbell.py
출력: docs/logs/old_doorbell_check_1128.txt, docs/figures/old_doorbell_1128.png
"""

import csv
import sys
import wave
from pathlib import Path

import av
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OLD = Path("C:/old_sound-alert/data/raw/doorbell")
NEW = ROOT / "data" / "raw" / "doorbell_1126_s01_desk_phone.wav"
NEW_SEG = ROOT / "data" / "segments" / "doorbell_1126_s01_desk_phone.csv"
LOG = ROOT / "docs" / "logs" / "old_doorbell_check_1128.txt"
FIG = ROOT / "docs" / "figures" / "old_doorbell_1128.png"
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
lines = []


def out(s=""):
    print(s)
    lines.append(s)


def read_m4a(p):
    c = av.open(str(p))
    st = c.streams.audio[0]
    sr = st.rate
    chunks = []
    for fr in c.decode(st):
        a = fr.to_ndarray().astype(np.float64)
        if a.ndim == 2 and a.shape[0] > 1 and not fr.format.is_planar:
            a = a.reshape(-1, len(fr.layout.channels)).T
        if a.ndim == 2:
            a = a.mean(axis=0) if a.shape[0] <= 8 else a.mean(axis=1)
        chunks.append(a)
    c.close()
    x = np.concatenate(chunks)
    if np.abs(x).max() > 1.5:   # 정수형이면
        x = x / 32768.0
    return x, sr


def read_wav(p):
    w = wave.open(str(p))
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768.0
    return x, sr


def frame_db(x, sr, hop=0.05):
    h = int(hop * sr)
    n = len(x) // h
    r = np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1))
    return 20 * np.log10(r + 1e-10), hop


def find_rings(db, hop, floor, margin=15.0, merge=1.0, min_len=0.3):
    on = db > floor + margin
    segs, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]:
                j += 1
            segs.append([i * hop, j * hop])
            i = j
        else:
            i += 1
    merged = []
    for a, b in segs:
        if merged and a - merged[-1][1] < merge:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [s for s in merged if s[1] - s[0] >= min_len]


def spectrum(x, sr, segs, nfft=4096):
    acc, n = None, 0
    win = np.hanning(nfft)
    for a, b in segs:
        y = x[int(a * sr):int(b * sr)]
        for k in range(0, len(y) - nfft, nfft // 2):
            p = np.abs(np.fft.rfft(y[k:k + nfft] * win)) ** 2
            acc = p if acc is None else acc + p
            n += 1
    f = np.fft.rfftfreq(nfft, 1 / sr)
    return f, 10 * np.log10(acc / n + 1e-20)


def band(f, s, lo, hi):
    m = (f >= lo) & (f < hi)
    return 10 * np.log10(np.mean(10 ** (s[m] / 10)))


def main():
    out("# 예전 휴대폰 녹음 앱 초인종 녹음 확인 (11/28)")
    out(f"# 원본 폴더(읽기만): {OLD}")
    out("# 배경 = 50 ms 조각 RMS의 10번째 백분위, 벨 = 배경보다 15 dB 넘는 구간(1초 안은 하나로, 0.3초 미만 버림)")
    out("")
    out(f"{'파일':32s} {'표본율':>7s} {'길이(초)':>8s} {'최댓값(dBFS)':>12s} {'배경(dB)':>9s} {'벨 수':>5s} {'벨 크기(배경보다)':>18s} {'벨 길이(초)':>12s}")
    items = []
    total = 0
    for p in sorted(OLD.glob("*.m4a")):
        x, sr = read_m4a(p)
        db, hop = frame_db(x, sr)
        floor = np.percentile(db, 10)
        rings = find_rings(db, hop, floor)
        peaks = [db[int(a / hop):int(b / hop)].max() - floor for a, b in rings]
        lens = [b - a for a, b in rings]
        total += len(rings)
        pk = 20 * np.log10(np.abs(x).max() + 1e-12)
        rng = f"+{min(peaks):.1f}~+{max(peaks):.1f}" if peaks else "-"
        lr = f"{min(lens):.2f}~{max(lens):.2f}" if lens else "-"
        out(f"{p.name:32s} {sr:7d} {len(x)/sr:8.1f} {pk:12.1f} {floor:9.1f} {len(rings):5d} {rng:>18s} {lr:>12s}")
        items.append((p.name, x, sr, rings))
    out(f"\n자동으로 찾은 벨 합계: {total}번")
    out("손으로 확인:")
    out("  - d2_bed 130.2초 구간(0.95초, +17.8 dB)은 벨이 아님(다른 벨은 모두 3.9~4.2초, +32~+33 dB) → 9번")
    out("  - d1_bath_fan은 환풍기 때문에 15 dB 기준으로 0개. 기준 8 dB로 보면 약 0.8, 11.9, 22.6, 35.8, 48.2초 근처에 5번")
    out("    ('삐'만 환풍기보다 약 +14 dB, '뽀'는 묻힘. 예전 작업 일지 19절 기록과 같음)")
    out("  → 진짜 벨: d0 5 + d1_desk 6 + d1_bath 5 + d2_bed 9 = 25번")
    out("  - 바로잡음(11/28): 위 표의 d0_04 벨 길이 2.90초는 잘못 잰 값. 5초짜리 짧은 파일에서 '하위 10% = 배경' 기준이 맞지 않음")
    out("    400~3000 Hz, 처음 0.4초 배경 +10 dB 기준으로 다시 재면 d0_01~05 = 3.96, 3.92, 3.95, 3.93, 3.96초. d0_04 끝은 배경 수준까지 내려감")
    out("    → 잘리지 않음 (docs/logs/doorbell_playlist_1128.txt)")

    # 11/26 크롬 경로
    x, sr = read_wav(NEW)
    rings = [(float(r["start"]), float(r["end"])) for r in csv.DictReader(open(NEW_SEG, encoding="utf-8"))
             if r["label"] == "doorbell"]
    db, hop = frame_db(x, sr)
    floor = np.percentile(db, 10)
    peaks = [db[int(a / hop):int(b / hop)].max() - floor for a, b in rings]
    out(f"\n비교: {NEW.name} (크롬 경로 16 kHz) 벨 {len(rings)}번, 배경 {floor:.1f} dB, 벨 크기 +{min(peaks):.1f}~+{max(peaks):.1f} dB")

    # 스펙트럼 비교 (0~8 kHz, 각 벨 평균을 500~700 Hz 대역 기준 0 dB로 맞춤)
    out("\n벨 평균 스펙트럼 대역 크기 (각 녹음의 500~700 Hz 대역을 0 dB로 맞춤)")
    bands = [(150, 400), (400, 1000), (1000, 2000), (2000, 4000), (4000, 6000), (6000, 7800)]
    out(f"{'녹음':32s} " + " ".join(f"{f'{lo}~{hi}':>10s}" for lo, hi in bands))
    specs = []
    for name, xx, ss, rr in items + [(NEW.name, x, sr, rings)]:
        if not rr:
            continue
        f, s = spectrum(xx, ss, rr)
        s = s - band(f, s, 500, 700)
        specs.append((name, f, s))
        out(f"{name:32s} " + " ".join(f"{band(f, s, lo, hi):10.1f}" for lo, hi in bands))

    # 그림
    fig, axes = plt.subplots(2, 1, figsize=(11, 8))
    ax = axes[0]
    for name, f, s in specs:
        m = f <= 8000
        k = 9
        sm = np.convolve(s[m], np.ones(k) / k, mode="same")
        ax.plot(f[m] / 1000, sm, label=name, lw=1.6 if "1126" in name else 1.0)
    ax.set_xlabel("주파수 (kHz)")
    ax.set_ylabel("크기 (dB, 500~700 Hz = 0)")
    ax.set_title("초인종 벨 평균 스펙트럼: 예전 휴대폰 녹음 앱 vs 11/26 크롬 경로")
    ax.set_ylim(-80, 15)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    name, xx, ss, rr = items[0]
    ax = axes[1]
    ax.specgram(xx, NFFT=1024, Fs=ss, noverlap=768, cmap="magma", vmin=-160)
    ax.set_ylim(0, 12000)
    ax.set_xlabel("시간 (초)")
    ax.set_ylabel("주파수 (Hz)")
    ax.set_title(f"{name} 스펙트로그램 (예전 녹음 앱, 원래 표본율)")
    fig.tight_layout()
    FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG, dpi=110)
    out(f"\n[저장] 그림: {FIG.relative_to(ROOT)}")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
