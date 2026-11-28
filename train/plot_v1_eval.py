"""3단계 채점 그림 (eval_v1.py 결과에서):
  docs/figures/v1_confusion_1128.png  시험 A 혼동 행렬 (시드 3개 합, 줄마다 비율, 칸 숫자 = 개수)
  docs/figures/v1_doorbell_1128.png   초인종 맞힌 수: 진짜 벨 전체 30 / 크롬 경로 10 / 녹음 앱 20 / 합성 참고 30 (E1·E2·E3, 시드 평균과 시드별 점)
사용법: python train/plot_v1_eval.py
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from check_wav import load_pyplot  # noqa: E402
from model import load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "results" / "v1"
KO = {"doorbell": "초인종", "knock": "노크", "baby_cry": "아기 울음", "siren": "사이렌", "horn": "경적", "other": "그 외"}


def main():
    plt = load_pyplot()
    C = load_config()["classes"]
    cm = np.load(R / "cm_v1.npy")
    rate = cm / cm.sum(1, keepdims=True)
    fig, ax = plt.subplots(figsize=(6.8, 5.6))
    im = ax.imshow(rate, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(C)):
        for j in range(len(C)):
            ax.text(j, i, f"{cm[i, j]}\n({rate[i, j]:.0%})", ha="center", va="center", fontsize=8,
                    color="white" if rate[i, j] > 0.6 else "black")
    ax.set_xticks(range(len(C)), [KO[c] for c in C])
    ax.set_yticks(range(len(C)), [KO[c] for c in C])
    ax.set_xlabel("모델 판단")
    ax.set_ylabel("정답")
    ax.set_title("v1 시험 A 혼동 행렬 (시드 3개 합, 칸 = 개수(줄 비율))", fontsize=10)
    fig.colorbar(im, ax=ax, fraction=0.046, label="줄 비율")
    fig.tight_layout()
    fig.savefig(ROOT / "docs" / "figures" / "v1_confusion_1128.png", dpi=110)

    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    groups = [("db_real30_hits", "진짜 벨 전체 (30)", 30), ("db_chrome10_hits", "크롬 경로 (10)", 10),
              ("db_app20_hits", "녹음 앱 (20)", 20), ("db_synth30_hits", "합성 참고 (30)", 30)]
    exps = [("v1", "E1 (v1)"), ("E2", "E2 마지막 층만"), ("E3_f50", "E3 50%"), ("E3_f25", "E3 25%")]
    w = 0.2
    for k, (name, lab) in enumerate(exps):
        ev = json.loads((R / f"eval_{name}.json").read_text(encoding="utf-8"))
        rates = [np.array(ev[g]) / n for g, _, n in groups]
        x = np.arange(len(groups)) + (k - 1.5) * w
        ax.bar(x, [r.mean() for r in rates], w, label=lab)
        for xi, r in zip(x, rates):
            ax.scatter([xi] * len(r), r, color="black", s=8, zorder=3)
    ax.set_xticks(range(len(groups)), [g[1] for g in groups])
    ax.set_ylabel("맞힌 비율 (재현율)")
    ax.set_ylim(0, 1.05)
    ax.set_title("초인종 맞힌 비율: 막대 = 시드 3개 평균, 점 = 시드별", fontsize=10)
    ax.legend(fontsize=8, ncol=4, loc="lower center")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(ROOT / "docs" / "figures" / "v1_doorbell_1128.png", dpi=110)
    print("[저장] docs/figures/v1_confusion_1128.png, v1_doorbell_1128.png")


if __name__ == "__main__":
    main()
