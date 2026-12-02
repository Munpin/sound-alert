"""3차 발표(12/3) 그림: 증강 비교 막대, v2 혼동 행렬.

입력 (모두 기존 결과, 새로 계산하지 않음)
  results/v1/E1_s*/summary.json, results/v2/<실험>_s*/summary.json  (휴대폰 경로 검증 macro-F1, 학습 때 기록)
  results/v2/cm_v2.npy  (시험 A 혼동 행렬, 시드 3개 합, eval_v1.py --dir v2 --name v2)
출력
  docs/figures/aug_compare_1201.png
  docs/figures/v2_confusion_1201.png
사용법: python train/plot_v2_slides.py
"""

import json
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "docs" / "figures"
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
KO = ["초인종", "노크", "아기 울음", "사이렌", "경적", "그 외"]


def phone_f1(d):
    v = [json.loads((d.parent / f"{d.name}_s{s}" / "summary.json").read_text(encoding="utf-8"))["best_val_phone_f1"]
         for s in range(3)]
    return np.mean(v), np.std(v, ddof=1)


def aug_bars():
    runs = [("v1\n(증강 없음)", ROOT / "results/v1/E1", "#9e9e9e"),
            ("A1\n배경 섞기", ROOT / "results/v2/A1", "#1f77b4"),
            ("A1 + A2\n필터", ROOT / "results/v2/A1+A2", "#c7c7c7"),
            ("A1 + A3\n끊김", ROOT / "results/v2/A1+A3", "#c7c7c7"),
            ("A1 + A4\n방 울림 (v2)", ROOT / "results/v2/A4+A1", "#1f77b4")]
    m = [phone_f1(p) for _, p, _ in runs]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    x = np.arange(len(runs))
    ax.bar(x, [a for a, _ in m], yerr=[b for _, b in m], capsize=5, color=[c for _, _, c in runs])
    for i, (a, b) in enumerate(m):
        ax.text(i, a + b + 0.008, f"{a:.3f}", ha="center", fontsize=11)
    ax.set_xticks(x, [n for n, _, _ in runs], fontsize=10)
    ax.set_ylim(0.5, 0.95)
    ax.set_ylabel("휴대폰 경로 검증 macro-F1")
    ax.set_title("증강별 휴대폰 경로 검증 점수 (3번 학습 평균 ± 표준편차, 파랑 = 채택)", fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    out = FIG / "aug_compare_1201.png"
    fig.savefig(out, dpi=150)
    print(f"[저장] {out.relative_to(ROOT)}: " + ", ".join(f"{n.split(chr(10))[0]} {a:.4f}±{b:.4f}" for (n, _, _), (a, b) in zip(runs, m)))


def confusion():
    cm = np.load(ROOT / "results/v2/cm_v2.npy")
    pct = cm / cm.sum(1, keepdims=True) * 100
    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    ax.imshow(pct, cmap="Blues", vmin=0, vmax=100)
    for i in range(6):
        for j in range(6):
            if cm[i, j]:
                ax.text(j, i, f"{pct[i, j]:.0f}%\n({cm[i, j]})", ha="center", va="center", fontsize=9,
                        color="white" if pct[i, j] > 55 else "black")
    ax.set_xticks(range(6), KO)
    ax.set_yticks(range(6), KO)
    ax.set_xlabel("모델 판단")
    ax.set_ylabel("정답")
    ax.set_title("v2 혼동 행렬 (휴대폰 시험 329개 × 3번 학습, 줄마다 %)", fontsize=11)
    fig.tight_layout()
    out = FIG / "v2_confusion_1201.png"
    fig.savefig(out, dpi=150)
    print(f"[저장] {out.relative_to(ROOT)}: 줄 합 {cm.sum(1).tolist()}")


if __name__ == "__main__":
    aug_bars()
    confusion()
