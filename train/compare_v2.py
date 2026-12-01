"""4단계 증강 실험 비교표: v1(E1)과 각 증강의 시드 3개 검증 점수 (docs/step4_augment.md 1절 남기는 기준).

남기는 기준: 휴대폰 경로 검증 macro-F1 평균 > 비교 대상(앞에서 남긴 것, 처음은 v1)
            그리고 검증 전체 macro-F1 평균 >= 비교 대상 − 0.01
사용법: python train/compare_v2.py A1 [A1+A2 ...]   (앞 것이 다음 것의 비교 대상)
"""

import json
import statistics as st
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]


def load(d):
    v = [json.loads((d.parent / f"{d.name}_s{s}" / "summary.json").read_text(encoding="utf-8")) for s in range(3)]
    return dict(val=[x["best_val_f1"] for x in v], phone=[x["best_val_phone_f1"] for x in v],
                ep=[x["best_epoch"] for x in v], train=[x["best_train_f1"] for x in v], sec=[x["total_sec"] for x in v])


def fmt(xs):
    return f"{st.mean(xs):.4f} ± {st.stdev(xs):.4f} ({', '.join(f'{x:.4f}' for x in xs)})"


def main():
    runs = [("v1 (E1)", load(ROOT / "results" / "v1" / "E1"))]
    runs += [(n, load(ROOT / "results" / "v2" / n)) for n in sys.argv[1:]]
    print("# 4단계 증강 비교 (시드 0·1·2, 평균 ± 표준편차 (시드별)). 시험은 쓰지 않음")
    for n, r in runs:
        print(f"\n[{n}]")
        print(f"  검증 전체 macro-F1     {fmt(r['val'])}")
        print(f"  휴대폰 경로 검증 F1    {fmt(r['phone'])}")
        print(f"  학습 F1 (고른 에폭)    {fmt(r['train'])}")
        print(f"  고른 에폭 {r['ep']}, 걸린 시간 {r['sec']}초")
    print("\n# 남기는 기준 (휴대폰 경로 평균 > 비교 대상, 검증 전체 평균 >= 비교 대상 − 0.01)")
    base_n, base = runs[0]
    for n, r in runs[1:]:
        dp = st.mean(r["phone"]) - st.mean(base["phone"])
        dv = st.mean(r["val"]) - st.mean(base["val"])
        keep = dp > 0 and dv >= -0.01
        print(f"  {n} vs {base_n}: 휴대폰 경로 {dp:+.4f}, 검증 전체 {dv:+.4f} → {'남김' if keep else '뺌'}")
        if keep:
            base_n, base = n, r


if __name__ == "__main__":
    main()
