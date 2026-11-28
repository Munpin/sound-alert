"""3단계 그림과 비교표 (검증 기준). 시험 점수는 eval_v1.py 결과(results/v1/eval_*.json)가 있으면 표에 함께 넣는다(보고용).

1) docs/figures/v1_curves_1128.png: E1·E2 에폭별 학습 F1, 검증 전체 F1, 휴대폰 경로 검증 F1 (시드 3개 평균, 옅은 띠 = 최소~최대)
2) docs/figures/v1_learning_curve_1128.png: 학습 데이터 25·50·100% (E3, E3, E1)의 검증 F1 (가장 좋은 에폭, 시드 평균 ± 표준편차)
3) 표: docs/logs/v1_compare_1128.txt

사용법: python train/plot_v1.py
"""

import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from check_wav import load_pyplot  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "results" / "v1"
EXPS = [("E1 전체 학습 (100%)", "E1"), ("E2 마지막 층만 (100%)", "E2"), ("E3 50%", "E3_f50"), ("E3 25%", "E3_f25")]


def runs(prefix):
    return sorted(p for p in R.glob(f"{prefix}_s*") if p.is_dir())


def main():
    plt = load_pyplot()
    lines = ["# 3단계 실험 비교 (검증으로 고른 에폭, 시드 3개 평균 ± 표준편차)", ""]
    ev = {}
    for name in ("v1", "E2", "E3_f50", "E3_f25"):
        p = R / f"eval_{name}.json"
        if p.exists():
            ev[name] = json.loads(p.read_text(encoding="utf-8"))
    head = "| 실험 | 학습 창 | 학습하는 값 | 고른 에폭 | 학습 F1 | 검증 전체 F1 | 휴대폰 경로 검증 F1 | 학습−검증 차이 | 시험 A macro-F1 (보고용) |"
    lines += [head, "|" + "---|" * 9]
    summ = {}
    for label, pre in EXPS:
        ss = [json.loads((r / "summary.json").read_text(encoding="utf-8")) for r in runs(pre)]
        if not ss:
            continue
        summ[pre] = ss
        f = lambda k: np.array([s[k] for s in ss], dtype=float)  # noqa: E731
        ms = lambda v: f"{v.mean():.4f} ± {v.std(ddof=1):.4f}"  # noqa: E731
        gap = f("best_train_f1") - f("best_val_f1")
        key = {"E1": "v1", "E2": "E2", "E3_f50": "E3_f50", "E3_f25": "E3_f25"}[pre]
        ta = ms(np.array(ev[key]["A_macro"])) if key in ev else "미채점"
        lines.append(f"| {label} | {ss[0]['n_train']} | {ss[0]['trainable_params']:,} | {', '.join(str(s['best_epoch']) for s in ss)} | "
                     f"{ms(f('best_train_f1'))} | {ms(f('best_val_f1'))} | {ms(f('best_val_phone_f1'))} | {gap.mean():.4f} | {ta} |")
    text = "\n".join(lines)
    print(text)
    (ROOT / "docs" / "logs" / "v1_compare_1128.txt").write_text(text + "\n", encoding="utf-8")

    # 1) 에폭 곡선
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
    for ax, (label, pre) in zip(axes, EXPS[:2]):
        logs = [list(csv.DictReader(open(r / "epochs.csv", encoding="utf-8"))) for r in runs(pre)]
        ep = np.array([int(x["epoch"]) for x in logs[0]])
        for key, name, col in [("train_f1", "학습 F1", "#1f77b4"), ("val_f1", "검증 전체 F1", "#d62728"), ("val_phone_f1", "휴대폰 경로 검증 F1", "#2ca02c")]:
            v = np.array([[float(x[key]) for x in lg] for lg in logs])
            ax.plot(ep, v.mean(0), color=col, label=name)
            ax.fill_between(ep, v.min(0), v.max(0), color=col, alpha=0.15)
        ax.set_title(f"{label}: 시드 3개 평균 (띠 = 최소~최대)")
        ax.set_xlabel("에폭")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("macro-F1")
    axes[0].legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(ROOT / "docs" / "figures" / "v1_curves_1128.png", dpi=110)

    # 2) 학습 곡선
    pts = [(25, "E3_f25"), (50, "E3_f50"), (100, "E1")]
    if all(p in summ for _, p in pts):
        fig, ax = plt.subplots(figsize=(6.5, 4.5))
        for key, name, col in [("best_val_f1", "검증 전체 F1", "#d62728"), ("best_val_phone_f1", "휴대폰 경로 검증 F1", "#2ca02c"), ("best_train_f1", "학습 F1", "#1f77b4")]:
            m = [np.mean([s[key] for s in summ[p]]) for _, p in pts]
            sd = [np.std([s[key] for s in summ[p]], ddof=1) for _, p in pts]
            ax.errorbar([x for x, _ in pts], m, yerr=sd, marker="o", capsize=4, color=col, label=name)
        ax.set_xlabel("학습 데이터 비율 (%)")
        ax.set_ylabel("macro-F1 (검증으로 고른 에폭)")
        ax.set_xticks([25, 50, 100])
        ax.set_title("학습 곡선 (E1 설정, 시드 3개 평균 ± 표준편차)")
        ax.grid(alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(ROOT / "docs" / "figures" / "v1_learning_curve_1128.png", dpi=110)
    print("[저장] docs/figures/v1_curves_1128.png, v1_learning_curve_1128.png, docs/logs/v1_compare_1128.txt")


if __name__ == "__main__":
    main()
