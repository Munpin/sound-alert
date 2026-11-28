"""보고서용 모델 구조 그림 (docs/figures/model_structure_1128.png).

블록별 출력 크기와 학습하는 값(파라미터) 수는 train/model.py 모델에서 직접 세어 넣는다(손으로 적지 않음).
사용법: python train/plot_model_structure.py
"""

import sys
from pathlib import Path

import torch
from matplotlib.patches import FancyBboxPatch

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from check_wav import load_pyplot  # noqa: E402
from model import SoundClassifier, load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def count(mods):
    return sum(p.numel() for m in mods for p in m.parameters())


def main():
    plt = load_pyplot()
    m = SoundClassifier(load_config(), pretrained=False).eval()
    feats = m.backbone.features
    x = m.frontend(torch.zeros(1, 32000)).expand(-1, 3, -1, -1)
    shapes = []
    with torch.no_grad():
        h = x
        for blk in feats:
            h = blk(h)
            shapes.append(tuple(h.shape[1:]))
    groups = [("블록 0", [0]), ("블록 1", [1]), ("블록 2~3", [2, 3]), ("블록 4~6", [4, 5, 6]),
              ("블록 7~8", [7, 8]), ("블록 9~11", [9, 10, 11]), ("블록 12", [12])]
    cls = m.backbone.classifier
    total = sum(p.numel() for p in m.parameters())
    feat_total = count(feats)

    fig, ax = plt.subplots(figsize=(10, 7.4))
    ax.set_xlim(-1.5, 100)
    ax.set_ylim(-4, 74)
    ax.axis("off")

    def box(x0, y0, w, hh, title, lines, fc, ec="#2b5797", fs=10.5):
        ax.add_patch(FancyBboxPatch((x0, y0), w, hh, boxstyle="round,pad=0.25,rounding_size=1.2", fc=fc, ec=ec, lw=1.2))
        ax.text(x0 + w / 2, y0 + hh - 2.1, title, ha="center", va="top", fontsize=fs, fontweight="bold", color="#1c3d6e")
        ax.text(x0 + w / 2, y0 + hh - 5.6, "\n".join(lines), ha="center", va="top", fontsize=fs - 1.5, color="#222", linespacing=1.35)

    def arrow(x0, y0, x1, y1):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", color="#2b5797", lw=1.6))

    # 1줄: 입력 → 전처리
    ax.text(1, 72.5, "① 전처리 (모델 안, 학습하는 값 0개)", fontsize=11.5, fontweight="bold", color="#1c3d6e", va="top")
    pre = [("입력 파형", ["16 kHz × 2초", "[1, 32000]"]),
           ("음량 맞추기", ["RMS → -20 dBFS", "[1, 32000]"]),
           ("STFT (합성곱)", ["25 ms 창, 10 ms 간격", "[201 × 201]"]),
           ("멜 필터 64개", ["낮은 소리 촘촘히", "[64 × 201]"]),
           ("로그 + 정규화", ["dB, 평균 -13.57", "표준편차 18.25", "[1 × 64 × 201]"]),
           ("3채널 복사", ["이미지 모델 입력", "[3 × 64 × 201]"])]
    w, gap, y = 14.6, 2.0, 52
    for i, (t, ls) in enumerate(pre):
        x0 = 1 + i * (w + gap)
        box(x0, y, w, 16, t, ls, "#eef2f8" if i else "#fff7e6")
        if i:
            arrow(x0 - gap + 0.2, y + 8, x0 - 0.2, y + 8)

    # 2줄: 특징 추출
    ax.text(1, 47.5, f"② MobileNetV3-Small 특징 추출 (ImageNet 사전학습, 학습하는 값 {feat_total:,}개)",
            fontsize=11.5, fontweight="bold", color="#1c3d6e", va="top")
    w, gap, y = 12.4, 1.75, 27
    for i, (t, idx) in enumerate(groups):
        c, hh, ww = shapes[idx[-1]]
        x0 = 1 + i * (w + gap)
        box(x0, y, w, 16, t, [f"{c} × {hh} × {ww}", "(채널×높이×시간)", f"{count([feats[k] for k in idx]):,}개"], "#e9f3ea", "#2e7d32", fs=10)
        if i:
            arrow(x0 - gap + 0.15, y + 8, x0 - 0.15, y + 8)
    def elbow(x_from, y_from, y_mid, y_to):
        ax.plot([x_from, x_from, -0.8, -0.8], [y_from, y_mid, y_mid, y_to], color="#2b5797", lw=1.6)
        arrow(-0.8, y_to, 0.8, y_to)
    elbow(1 + 5 * (14.6 + 2.0) + 7.3, 52, 50, 35)            # 3채널 복사 → 블록 0

    # 3줄: 분류부 → 출력
    ax.text(1, 22.5, "③ 분류부 → 6종 확률", fontsize=11.5, fontweight="bold", color="#1c3d6e", va="top")
    y = 2
    out = [("평균 풀링", ["2×7 칸을 평균", "[576]", "0개"], "#eef2f8"),
           ("Linear 576→1024", ["+ Hardswish", "+ Dropout 0.2", f"{count([cls[0]]):,}개"], "#e9f3ea"),
           ("Linear 1024→6", ["새로 만든 마지막 층", "(ImageNet 1000종 → 6종)", f"{count([cls[3]]):,}개"], "#fde9e7"),
           ("softmax", ["6종 확률 (합 1)", "[1, 6]", "0개"], "#eef2f8")]
    w, gap = 21.5, 3.2
    for i, (t, ls, fc) in enumerate(out):
        x0 = 1 + i * (w + gap)
        box(x0, y, w, 16, t, ls, fc)
        if i:
            arrow(x0 - gap + 0.2, y + 8, x0 - 0.2, y + 8)
    elbow(1 + 6 * (12.4 + 1.75) + 6.2, 27, 25, 10)           # 블록 12 → 평균 풀링
    ax.text(99, -3.2, f"전체 학습하는 값 {total:,}개 · 초인종 / 노크 / 아기 울음 / 사이렌 / 경적 / 그 외",
            ha="right", va="bottom", fontsize=10, color="#333")
    fig.tight_layout()
    out_p = ROOT / "docs" / "figures" / "model_structure_1128.png"
    fig.savefig(out_p, dpi=170)
    print(f"[저장] {out_p.relative_to(ROOT)}  전체 {total:,}, 특징 추출 {feat_total:,}")


if __name__ == "__main__":
    main()
