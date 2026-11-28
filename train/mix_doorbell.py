"""초인종 섞기 데이터 (11/28, 초인종 고장 이후 — 사용자 결정, 설계서 9절).

진짜 벨 녹음(예전 휴대폰 녹음 앱, 크롬 모양 필터)을 휴대폰 크롬 경로로 녹음한 직접 녹음 회차의 빈 구간(배경)에 더한다.
  벨 원본: 학습 d0_01~03 / 검증 d0_04 / 합성 시험 d0_05 (같은 원본이 두 분할에 안 들어감)
           (11/28 저녁: d1_desk는 진짜 벨 시험으로 옮겨 학습 원본에서 뺌)
  배경: 같은 분할의 직접 녹음 회차(노크 회차, 배경만 녹음한 other 회차)에서 'gap' 구간, 노크 앞 0.3초·뒤 1초는 뺌
        학습: 진짜 벨 시험과 같은 (장소, 배경) 조합(config meta.doorbell_real_test_combos)은 뺌 → 11/26 s02(책상+fan) 안 씀
              2초 조각을 1초씩 겹쳐 자르고, 배경 회차마다 고르게
        검증 s12(화장실+조용함), 합성 시험 s16(침대+음악)·s17(현관+환풍기)·s18(현관+음악): 2초씩 겹치지 않게
  분할: 학습 train, 검증 val, 합성 시험 test_synth (참고 시험, 따로 채점. 6종 macro-F1에는 안 넣음)
  벨 창: 벨 구간에서 에너지가 가장 큰 2초 (직접 녹음 창과 같은 방식)
  벨 크기: 400~3000 Hz 50 ms 최댓값을 −37.5~−27.5 dBFS 사이 무작위로
           (기준 11/26 s01 진짜 벨, 책상 자리 −32.5 dBFS ± 5 dB, docs/logs/doorbell_level_1128_v25.txt)
  묶음(group_id)은 배경 회차 → 분할 검사에서 배경 회차와 같은 분할
  개수: 학습 70, 검증 20, 시험 30. seed 0

출력: data/mixed/doorbell/wav16k/*.wav, data/mixed/doorbell/windows.csv, 그림 docs/figures/doorbell_mix_1128.png
사용법: python train/mix_doorbell.py
"""

import csv
import random
import sys
import wave
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import SR, best_window, to_phone_16k, write_wav16  # noqa: E402
from old_doorbell import OLD, read_m4a, rings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "mixed" / "doorbell"
FIG = ROOT / "docs" / "figures" / "doorbell_mix_1128.png"
N = {"train": 70, "val": 20, "test": 30}
OUT_SPLIT = {"train": "train", "val": "val", "test": "test_synth"}
HOP_SEC = {"train": 1.0, "val": 2.0, "test": 2.0}
BELLS = {
    "train": [("d0_door_quiet_phone_01.m4a", 15, 2.0), ("d0_door_quiet_phone_02.m4a", 15, 2.0),
              ("d0_door_quiet_phone_03.m4a", 15, 2.0)],
    "val": [("d0_door_quiet_phone_04.m4a", 15, 2.0)],
    "test": [("d0_door_quiet_phone_05.m4a", 15, 2.0)],
}
CFG = __import__("json").loads((Path(__file__).resolve().parents[1] / "train" / "config.json").read_text(encoding="utf-8"))
REAL_COMBOS = {tuple(c) for c in CFG["meta"]["doorbell_real_test_combos"]}
SAME_PLACE = {"kitchen": "entrance"}
LEVEL = (-37.5, -27.5)
GUARD_BEFORE, GUARD_AFTER = 0.3, 1.0
HOP = 0.05
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


def read_wav(p):
    w = wave.open(str(p))
    assert w.getframerate() == SR
    return np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768.0


def band_peak(y):
    h = int(HOP * SR)
    n = len(y) // h
    X = np.fft.rfft(y[:n * h].reshape(n, h) * np.hanning(h), axis=1)
    f = np.fft.rfftfreq(h, 1 / SR)
    m = (f >= 400) & (f < 3000)
    p = np.sum(np.abs(X[:, m]) ** 2, axis=1) / np.sum(np.hanning(h) ** 2) * 2 / h
    return float(10 * np.log10(p.max() + 1e-20))


def bell_clips(split):
    out = []
    for name, margin, min_len in BELLS[split]:
        x, sr = read_m4a(OLD / name)
        y = to_phone_16k(x, sr)
        for k, (a, b) in enumerate(rings(y, margin, min_len), 1):
            seg = y[int(a * SR):int(b * SR)]
            i, _ = best_window(seg)
            out.append((f"{Path(name).stem}#{k}", seg[i:i + 2 * SR].copy()))
    return out


def backgrounds(split):
    sess = [r for r in csv.DictReader(open(DATA / "sessions.csv", encoding="utf-8"))
            if r["split"] == split and r["source"] == "own" and r["class"] in ("knock", "other")]
    by = {}
    for s in sess:
        combo = (SAME_PLACE.get(s["place"], s["place"]), s["background"])
        if split == "train" and combo in REAL_COMBOS:
            print(f"  [뺌] 학습 배경 {s['group_id']} {combo}: 진짜 벨 시험과 같은 조합")
            continue
        wav = DATA / "raw" / s["file"]
        if not wav.exists():
            wav = DATA / "raw" / "self_record" / s["file"]
        seg = DATA / "segments" / (Path(s["file"]).stem + ".csv")
        y = read_wav(wav)
        segs = list(csv.DictReader(open(seg, encoding="utf-8")))
        bad = [(float(r["start"]) - GUARD_BEFORE, float(r["end"]) + GUARD_AFTER) for r in segs if r["label"] != "other"]
        chunks = []
        for r in segs:
            if r["label"] != "other" or (r["note"] or "gap") != "gap":
                continue
            a, b = float(r["start"]), float(r["end"])
            for ba, bb in bad:
                if ba < b and bb > a:
                    if ba <= a:
                        a = max(a, bb)
                    else:
                        b = min(b, ba)
            t = a
            while t + 2.0 <= b:
                chunks.append((round(t, 3), y[int(t * SR):int(t * SR) + 2 * SR]))
                t += HOP_SEC[split]
        by[s["group_id"]] = (s, chunks)
    return by


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    example = {}
    print("# 초인종 섞기 (벨 = 예전 녹음 앱 진짜 벨 + 크롬 모양 필터, 배경 = 같은 분할 직접 녹음 회차 빈 구간)")
    for split in ("train", "val", "test"):
        rng = random.Random(f"mix-{split}")
        bells = bell_clips(split)
        bgs = backgrounds(split)
        print(f"\n[{split}] 벨 원본 {len(bells)}개: " + ", ".join(n for n, _ in bells))
        for g, (s, ch) in bgs.items():
            print(f"  배경 {g} ({s['place']}+{s['background']}): 2초 조각 {len(ch)}개")
        pools = {g: rng.sample(ch, len(ch)) for g, (s, ch) in bgs.items()}
        order = sorted(pools)
        for n in range(N[split]):
            g = order[n % len(order)]
            if not pools[g]:
                raise SystemExit(f"{g} 배경 조각이 모자람")
            t0, bg = pools[g].pop()
            s = bgs[g][0]
            bname, bell = bells[n % len(bells)]
            target = rng.uniform(*LEVEL)
            gain = 10 ** ((target - band_peak(bell)) / 20)
            mix = bg + bell * gain
            peak = np.abs(mix).max()
            if peak > 0.99:
                mix *= 0.99 / peak
            fn = f"mix_{OUT_SPLIT[split]}_{n + 1:03d}.wav"
            write_wav16(OUT / "wav16k" / fn, mix)
            rows.append(dict(file=fn, cls="doorbell", group_id=g, split=OUT_SPLIT[split], license="own",
                             note=f"섞기: 벨 {bname} ({target:.1f} dBFS) + 배경 {s['file']} {t0:.2f}초부터 2초",
                             win_start=0.0, subclass="doorbell mix", orig_source="mix:old_app",
                             place=s["place"], background=s["background"], phone_state=s["phone_state"],
                             bell_src=bname, bg_file=s["file"], bg_start=t0, bell_level_db=round(target, 2)))
            if split not in example:
                example[split] = (bg, bell * gain, mix, s, bname, target)
        c = {}
        for r in rows:
            if r["split"] == OUT_SPLIT[split]:
                c[r["group_id"]] = c.get(r["group_id"], 0) + 1
        print(f"  만든 수 {N[split]}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    with open(OUT / "windows.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\n[저장] {(OUT / 'windows.csv').relative_to(ROOT)} ({len(rows)}줄)")

    # 그림: 시험 예시 (배경 / 섞은 것) + 진짜 벨 11/26 s01 창
    real = read_wav(DATA / "raw" / "doorbell_1126_s01_desk_phone.wav")
    seg = [r for r in csv.DictReader(open(DATA / "segments" / "doorbell_1126_s01_desk_phone.csv", encoding="utf-8"))
           if r["label"] == "doorbell"][0]
    a, b = float(seg["start"]), float(seg["end"])
    i, _ = best_window(real[int(a * SR):int(b * SR)])
    rw = real[int(a * SR) + i:int(a * SR) + i + 2 * SR]
    bg, bl, mx, s, bname, target = example["test"]
    fig, ax = plt.subplots(1, 3, figsize=(14, 4), sharey=True)
    for k, (y, t) in enumerate([(bg, f"배경만: {s['place']}+{s['background']} (s16)"),
                                (mx, f"섞은 것: + 벨 {bname.split('#')[0].replace('d0_door_quiet_phone_', 'd0_')} ({target:.1f} dBFS)"),
                                (rw, "진짜 벨: 11/26 s01 (크롬 경로)")]):
        ax[k].specgram(y + 1e-9, NFFT=512, Fs=SR, noverlap=384, cmap="magma", vmin=-130)
        ax[k].set_title(t, fontsize=10)
        ax[k].set_xlabel("시간 (초)")
    ax[0].set_ylabel("주파수 (Hz)")
    fig.suptitle("초인종 섞기 예시 (시험 분할) vs 진짜 벨, 2초 창, 16 kHz")
    fig.tight_layout()
    fig.savefig(FIG, dpi=100)
    print(f"[저장] 그림 {FIG.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
