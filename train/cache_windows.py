"""3단계 준비: meta.csv의 2초 창을 한 파일로 읽어 두고, 학습 분할로 로그 멜 정규화 값을 계산한다.

1) data/cache/windows.npz
   X     int16 [N, 32000]  meta.csv 줄 순서 그대로 (16 kHz 2초)
   y     int64 [N]          config classes 순서의 번호
   rows  meta.csv 줄 번호 (0부터)
   파일 끝을 넘는 창은 뒤를 0으로 채우고 개수를 센다.
2) 정규화 값 (설계서 5절, step3 문서 1절): 학습 분할 전체 창을 모델 전처리(음량 정규화 → STFT → 멜 → dB)에 넣어
   모든 칸의 평균·표준편차를 구해 config.json log_mel.norm_mean / norm_std에 넣는다. 검증·시험은 쓰지 않는다.

사용법: python train/cache_windows.py
        python train/cache_windows.py --keep-norm   (12/1: 창만 다시 만들고 정규화 값은 그대로)
출력 로그: docs/logs/cache_norm_1128.txt (수동으로 tee)

--keep-norm (12/1, 4단계 AudioSet 학습 데이터 추가 때): 모델은 정규화 값을 체크포인트가 아니라 config에서 읽는다.
  값을 다시 계산해 덮어쓰면 이미 학습한 v1·v2를 채점할 때 조용히 다른 값이 들어간다. 그래서 값은 11/28 값 그대로 둔다.
"""

import csv
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np
import torch

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from model import CONFIG_PATH, LogMelFrontend, load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "cache" / "windows.npz"
SR, N = 16000, 32000


def main():
    t0 = time.time()
    cfg = load_config()
    cls_idx = {c: i for i, c in enumerate(cfg["classes"])}
    rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    X = np.zeros((len(rows), N), dtype=np.int16)
    y = np.zeros(len(rows), dtype=np.int64)
    cache, short = {}, 0
    for i, r in enumerate(rows):
        p = DATA / r["file"]
        if p not in cache:
            w = wave.open(str(p))
            assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, p
            cache = {p: np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)}   # 같은 파일 연속일 때만 재사용
        a = cache[p]
        s = int(round(float(r["win_start"] or 0) * SR))
        seg = a[s:s + N]
        if len(seg) < N:
            short += 1
        X[i, :len(seg)] = seg
        y[i] = cls_idx[r["class"]]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez(OUT, X=X, y=y, rows=np.arange(len(rows)))
    print(f"[저장] {OUT.relative_to(ROOT)}: {len(rows)}개 창, 끝이 모자라 0으로 채운 창 {short}개, {time.time() - t0:.1f}초")
    if "--keep-norm" in sys.argv:
        print(f"정규화 값은 그대로 (--keep-norm): 평균 {cfg['log_mel']['norm_mean']}, 표준편차 {cfg['log_mel']['norm_std']}")
        return

    # 정규화 값: 학습 분할만
    tr = np.array([r["split"] == "train" for r in rows])
    cfg2 = json.loads(json.dumps(cfg))
    cfg2["log_mel"]["norm_mean"], cfg2["log_mel"]["norm_std"] = 0.0, 1.0
    fe = LogMelFrontend(cfg2).eval()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    fe.to(dev)
    s1 = s2 = n = 0.0
    with torch.no_grad():
        Xt = X[tr]
        for k in range(0, len(Xt), 256):
            b = torch.from_numpy(Xt[k:k + 256].astype(np.float32) / 32768.0).to(dev)
            f = fe(b).double()
            s1 += f.sum().item()
            s2 += (f * f).sum().item()
            n += f.numel()
    mean = s1 / n
    std = (s2 / n - mean * mean) ** 0.5
    print(f"정규화 값 (학습 분할 {int(tr.sum())}개 창, 로그 멜 칸 {int(n)}개): 평균 {mean:.4f} dB, 표준편차 {std:.4f} dB")
    print(f"  이전 임시값: 평균 {cfg['log_mel']['norm_mean']}, 표준편차 {cfg['log_mel']['norm_std']}")

    s = CONFIG_PATH.read_text(encoding="utf-8")
    old = (f'"norm_mean": {json.dumps(cfg["log_mel"]["norm_mean"])},\n    "norm_std": {json.dumps(cfg["log_mel"]["norm_std"])},\n'
           f'    "norm_is_temporary": {json.dumps(cfg["log_mel"]["norm_is_temporary"])}')
    assert old in s, "config.json log_mel 부분을 찾지 못함"
    s = s.replace(old, f'"norm_mean": {round(mean, 4)},\n    "norm_std": {round(std, 4)},\n    "norm_is_temporary": false')
    CONFIG_PATH.write_text(s, encoding="utf-8")
    json.loads(s)
    print("[저장] train/config.json log_mel.norm_mean / norm_std (norm_is_temporary false)")
    print(f"걸린 시간 {time.time() - t0:.1f}초")


if __name__ == "__main__":
    main()
