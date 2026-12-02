"""3차 발표 그림: 채택한 증강이 소리를 어떻게 바꾸는지 (train_v2.py의 Augmenter를 그대로 사용).

학습 분할의 AI Hub 사이렌 창 하나에 A4 방 울림 → A1 배경 섞기를 차례로 건다 (학습 때와 같은 순서).
보여 주기용으로 확률은 1, SNR은 10 dB, RT60은 0.4초로 고정한다(학습 때는 0~20 dB, 0.2~0.6초 무작위).
배경은 학습 분할 직접 녹음 빈 구간 창 중 첫 번째.
출력: docs/figures/aug_example_1203.png
사용법: python train/plot_aug_example.py
"""

import csv
import sys
from pathlib import Path

import matplotlib
import numpy as np
import torch

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import train_v2 as T  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


def main():
    rows = list(csv.DictReader(open(ROOT / "data" / "meta.csv", encoding="utf-8")))
    X = np.load(ROOT / "data" / "cache" / "windows.npz")["X"]
    i_sig = next(i for i, r in enumerate(rows) if r["split"] == "train" and r["class"] == "siren" and r["source"] == "aihub")
    i_bg = next(i for i, r in enumerate(rows) if r["split"] == "train" and r["source"] == "own" and r["subclass"] == "own gap")
    x = torch.from_numpy(X[[i_sig]]).float().cuda() / 32768.0
    bg = torch.from_numpy(X[[i_bg]]).float().cuda() / 32768.0
    T.A1.update(p=1.0, snr_db=(10.0, 10.0))
    T.A4.update(p=1.0, rt60_s=(0.4, 0.4), drr_db=(5.0, 5.0))
    pub = torch.ones(1, dtype=torch.bool, device="cuda")
    bi = torch.zeros(1, dtype=torch.long, device="cuda")
    x4 = T.Augmenter(("A4",), pub, bg, "cuda", 0)(x, bi)
    x41 = T.Augmenter(("A1",), pub, bg, "cuda", 0)(x4, bi)
    waves = [(x, "원본 (공개 데이터 사이렌)"), (x4, "+ A4 방 울림 (0.4초)"), (x41, "+ A1 집 배경 (SNR 10 dB)")]
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.4), sharey=True)
    for k, (w, title) in enumerate(waves):
        y = w[0].cpu().numpy()
        y = y / (np.sqrt(np.mean(y ** 2)) + 1e-9) * 0.1      # 모델처럼 음량을 맞춰서 비교
        ax[k].specgram(y + 1e-9, NFFT=400, Fs=16000, noverlap=240, cmap="magma", vmin=-120)
        ax[k].set_title(title, fontsize=12)
        ax[k].set_xlabel("시간 (초)")
    ax[0].set_ylabel("주파수 (Hz)")
    fig.tight_layout()
    out = ROOT / "docs" / "figures" / "aug_example_1203.png"
    fig.savefig(out, dpi=130)
    print(f"[저장] {out.relative_to(ROOT)}: 사이렌 {rows[i_sig]['file']} {rows[i_sig]['win_start']}초, 배경 {rows[i_bg]['file']} {rows[i_bg]['win_start']}초")


if __name__ == "__main__":
    main()
