"""검증 분할 자세히 보기: 클래스별 재현율(검증 전체 / 휴대폰 경로)과 아기 울음 출처별 재현율. 시험은 쓰지 않는다.

각 실험의 시드 0·1·2 best.pt로 검증 창을 예측해 시드 3개 합으로 센다.
출처: 공개 원본은 source(cryceleb, esc50), 휴대폰 경로 재녹음은 'rerecord:' 뒤 원본 출처(재녹음 cryceleb / esc50)
사용법: python train/val_detail_v2.py v1/E1 v2/A1
"""

import collections
import csv
import sys
from pathlib import Path

import numpy as np
import torch

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from model import SoundClassifier, load_config  # noqa: E402
from train_v1 import PHONE_SRC, macro_f1, predict, src  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def baby_src(r):
    s = r["source"]
    if s.startswith("rerecord:"):
        return "재녹음 " + Path(s.split(":", 1)[1]).parts[1]   # raw_public/<출처>/...
    return s


def main():
    cfg = load_config()
    cls = cfg["classes"]
    rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    z = np.load(DATA / "cache" / "windows.npz")
    va = np.array([i for i, r in enumerate(rows) if r["split"] == "val"])
    Xva = torch.from_numpy(z["X"][va])
    yva = z["y"][va]
    ph = np.array([src(rows[i]) in PHONE_SRC for i in va])
    bsrc = np.array([baby_src(rows[i]) if rows[i]["class"] == "baby_cry" else "" for i in va])
    rro = np.array([rows[i]["class"] == "other" and rows[i]["source"].startswith("rerecord:") for i in va])
    print("# 검증 분할 자세히 (시드 0·1·2 합, 시험 안 씀)")
    print("검증 창 수: " + ", ".join(f"{c} {int((yva == k).sum())} (휴대폰 경로 {int(((yva == k) & ph).sum())})" for k, c in enumerate(cls)))
    print(f"검증 '그 외' 재녹음 창 수: {int(rro.sum())}")
    for run in sys.argv[1:]:
        preds = []
        for s in range(3):
            m = SoundClassifier(cfg, pretrained=False).to("cuda")
            m.load_state_dict(torch.load(ROOT / "results" / f"{run}_s{s}" / "best.pt", map_location="cuda"))
            preds.append(predict(m, Xva, "cuda"))
        fv = [macro_f1(yva, p, len(cls))[0] for p in preds]
        fp = [macro_f1(yva[ph], p[ph], len(cls))[0] for p in preds]
        print(f"\n[{run}] 지금 meta.csv 검증으로 다시 잰 macro-F1 (시드 0·1·2): 검증 전체 {np.mean(fv):.4f} ± {np.std(fv, ddof=1):.4f} "
              f"({', '.join(f'{v:.4f}' for v in fv)}), 휴대폰 경로 {np.mean(fp):.4f} ± {np.std(fp, ddof=1):.4f} ({', '.join(f'{v:.4f}' for v in fp)})")
        P = np.concatenate(preds)
        Y = np.tile(yva, 3)
        PH = np.tile(ph, 3)
        B = np.tile(bsrc, 3)
        print(f"\n[{run}] 클래스별 재현율 (맞힌 수 / 창 수×3)")
        for k, c in enumerate(cls):
            a = Y == k
            b = a & PH
            print(f"  {c:9s} 검증 전체 {np.mean(P[a] == k):.3f} ({int(np.sum(P[a] == k))}/{int(a.sum())})"
                  + (f", 휴대폰 경로 {np.mean(P[b] == k):.3f} ({int(np.sum(P[b] == k))}/{int(b.sum())})" if b.any() else ""))
        # 기준 3 (step4_2 6절, 12/10): 스피커를 거친 검증 '그 외'를 알림 소리(그 외가 아닌 5종)로 판단한 비율
        rr = np.tile(rro, 3)
        if rr.any():
            o = cls.index("other")
            wrong = collections.Counter(cls[p] for p in P[rr] if p != o)
            print(f"  기준 3: 검증 '그 외' 재녹음 → 알림 소리 {np.mean(P[rr] != o):.3f} ({int(np.sum(P[rr] != o))}/{int(rr.sum())})"
                  + (f"  어디로: {dict(wrong.most_common())}" if wrong else ""))
        print("  아기 울음 출처별:")
        for s in sorted(set(bsrc) - {""}):
            a = B == s
            wrong = collections.Counter(cls[p] for p in P[a] if p != cls.index("baby_cry"))
            print(f"    {s:14s} {np.mean(P[a] == cls.index('baby_cry')):.3f} ({int(np.sum(P[a] == cls.index('baby_cry')))}/{int(a.sum())})"
                  + (f"  틀린 것: {dict(wrong.most_common())}" if wrong else ""))


if __name__ == "__main__":
    main()
