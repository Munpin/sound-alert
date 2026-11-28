"""예전 휴대폰 녹음 앱 초인종 녹음 → 2초 창 (11/28, 초인종 고장 이후, 2주차 데이터 예외 — 사용자 결정).

old_sound-alert는 읽기만 한다. 크롬 모양 필터(to_phone_16k)를 씌워 16 kHz로 바꾼다.
  학습(train): d0_door_quiet_01~03 (벨 1번씩), d1_desk_quiet (6번), d1_bath_fan (5번) = 14번
               d1_desk·d1_bath의 벨 사이 빈 구간은 같은 묶음의 '그 외'로 (배경 단서 방지, 설계서 4절 원칙 3)
  보조 시험(test_aux): d2_bed_quiet (9번). 벨만 채점
  d0_04·05는 검증·시험 섞기 원본이라 넣지 않는다.
벨 구간: 400~3000 Hz 50 ms 크기가 파일 중앙값(10초 미만 파일은 처음 0.4초 중앙값)보다 margin dB 넘는 곳, 2.5초 안은 하나로, min_len초 미만 버림
창: 벨 구간 안에서 에너지가 가장 큰 2초 (build_meta의 직접 녹음과 같은 방식)

출력: data/old_doorbell/wav16k/*.wav, data/old_doorbell/windows.csv
사용법: python train/old_doorbell.py
"""

import csv
import sys
from pathlib import Path

import av
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import SR, best_window, to_phone_16k, write_wav16  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OLD = Path("C:/old_sound-alert/data/raw/doorbell")
OUT = ROOT / "data" / "old_doorbell"
HOP = 0.05
GUARD_BEFORE, GUARD_AFTER = 0.3, 1.0
FILES = [  # (파일, 분할, 묶음, margin dB, 최소 길이 초, 기대 벨 수, '그 외'도 만들지)
    ("d0_door_quiet_phone_01.m4a", "train", "old:d0_train", 15, 2.0, 1, False),
    ("d0_door_quiet_phone_02.m4a", "train", "old:d0_train", 15, 2.0, 1, False),
    ("d0_door_quiet_phone_03.m4a", "train", "old:d0_train", 15, 2.0, 1, False),
    ("d1_desk_quiet_phone_01.m4a", "train", "old:d1_desk", 15, 2.0, 6, True),
    ("d1_bath_fan_phone_01.m4a", "train", "old:d1_bath", 8, 0.5, 5, True),
    ("d2_bed_quiet_phone_01.m4a", "test_aux", "old:d2_bed", 15, 2.0, 9, False),
]


def read_m4a(p):
    c = av.open(str(p))
    st = c.streams.audio[0]
    sr = st.rate
    ch = []
    for fr in c.decode(st):
        a = fr.to_ndarray().astype(np.float64)
        if a.ndim == 2:
            a = a.mean(axis=0)
        ch.append(a)
    c.close()
    x = np.concatenate(ch)
    return (x / 32768.0 if np.abs(x).max() > 1.5 else x), sr


def band_db(y):
    h = int(HOP * SR)
    n = len(y) // h
    X = np.fft.rfft(y[:n * h].reshape(n, h) * np.hanning(h), axis=1)
    f = np.fft.rfftfreq(h, 1 / SR)
    m = (f >= 400) & (f < 3000)
    return 10 * np.log10(np.mean(np.abs(X[:, m]) ** 2, axis=1) + 1e-20)


def rings(y, margin, min_len):
    e = band_db(y)
    # 짧은 파일(d0, 5~6초)은 벨이 절반 넘게 차지해 중앙값이 벨 크기가 됨 → 처음 0.4초를 배경으로
    ref = np.median(e[:int(0.4 / HOP)]) if len(y) / SR < 10 else np.median(e)
    on = e > ref + margin
    segs, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]:
                j += 1
            if segs and i * HOP - segs[-1][1] < 2.5:
                segs[-1][1] = j * HOP
            else:
                segs.append([i * HOP, j * HOP])
            i = j
        else:
            i += 1
    return [s for s in segs if s[1] - s[0] >= min_len]


def main():
    out_dir = OUT / "wav16k"
    rows = []
    print("# 예전 녹음 앱 초인종 → 2초 창 (크롬 모양 필터)")
    for name, split, group, margin, min_len, expect, with_other in FILES:
        x, sr = read_m4a(OLD / name)
        y = to_phone_16k(x, sr)
        rr = rings(y, margin, min_len)
        flag = "통과" if len(rr) == expect else "문제"
        print(f"[{flag}] {name}: 벨 {len(rr)}번 (기대 {expect}) " + ", ".join(f"{a:.1f}~{b:.1f}" for a, b in rr))
        if len(rr) != expect:
            raise SystemExit("벨 개수가 다름")
        stem = Path(name).stem
        for k, (a, b) in enumerate(rr, 1):
            seg = y[int(a * SR):int(b * SR)]
            if len(seg) >= 2 * SR:
                i, _ = best_window(seg)
                st = a + i / SR
            else:
                st = max(0.0, min((a + b) / 2 - 1.0, len(y) / SR - 2.0))
            w = y[int(st * SR):int(st * SR) + 2 * SR]
            fn = f"{stem}_ring{k:02d}.wav"
            write_wav16(out_dir / fn, w)
            rows.append(dict(file=fn, cls="doorbell", group_id=group, split=split, license="own",
                             note=f"예전 휴대폰 녹음 앱 {name}, 벨 {k}번 {a:.2f}~{b:.2f}초 중 {st:.2f}초부터 2초",
                             win_start=0.0, subclass="doorbell old_app", orig_source="old_app"))
        if with_other:
            dur = len(y) / SR
            bad = [(a - GUARD_BEFORE, b + GUARD_AFTER) for a, b in rr]
            gaps, t = [], 0.0
            for a, b in sorted(bad):
                if a > t:
                    gaps.append((t, a))
                t = max(t, b)
            if t < dur:
                gaps.append((t, dur))
            n = 0
            for a, b in gaps:
                t = a
                while t + 2.0 <= b:
                    w = y[int(t * SR):int(t * SR) + 2 * SR]
                    n += 1
                    fn = f"{stem}_gap{n:02d}.wav"
                    write_wav16(out_dir / fn, w)
                    rows.append(dict(file=fn, cls="other", group_id=group, split=split, license="own",
                                     note=f"예전 휴대폰 녹음 앱 {name}, 벨 사이 빈 구간 {t:.2f}초부터 2초",
                                     win_start=0.0, subclass="own gap (old_app)", orig_source="old_app"))
                    t += 2.0
            print(f"      '그 외' 빈 구간 {n}개")
    with open(OUT / "windows.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    c = {}
    for r in rows:
        c[(r["split"], r["cls"])] = c.get((r["split"], r["cls"]), 0) + 1
    print("합계: " + ", ".join(f"{s} {k} {v}" for (s, k), v in sorted(c.items())))
    print(f"[저장] {(OUT / 'windows.csv').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
