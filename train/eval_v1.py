"""3단계 채점 (docs/step3_baseline_v1.md 3·4절). v1을 검증으로 정한 뒤에만 돌린다.

시험 A = split test 중 source own·rerecord·old (휴대폰 경로 + 진짜 벨 예전 녹음). 6종 macro-F1이 주 점수
시험 B = split test 중 공개 데이터 원본 (esc50·aihub·audioset·cryceleb·fsd50k)
나눠서 볼 점수
  초인종 재현율: 진짜 벨 전체(test) / 크롬 경로(own) / 녹음 앱(old) / 합성 참고(test_synth)
  아기 울음 재현율: orig_source별 (시험 A·B 합쳐)
  경적 재현율: subclass별 (시험 A·B 합쳐)
  재녹음 창: drop_in_window 1·near를 뺀 시험 A macro-F1 (참고)
지름길 확인
  1) 시험 A '그 외' 창을 알림 클래스(그 외가 아닌 것)로 판단한 비율. 직접 녹음(own) / 녹음 앱(old) 따로
  2) 시험 '그 외' 창을 8 kHz로 낮췄다 16 kHz로 올렸을 때 판단이 바뀐 비율 (시험 A, 시험 전체)
  3) 출처별 점수는 위 나눠서 볼 점수로

사용법: python train/eval_v1.py --runs E1_s0,E1_s1,E1_s2 --name v1
        (E2·E3 보고용 표: python train/eval_v1.py --runs E2_s0,E2_s1,E2_s2 --name E2 --brief)
출력: results/v1/eval_<name>.json, docs/logs/eval_<name>_1128.txt, 그림은 --fig일 때 docs/figures/
4단계 (12/1): --dir v2 --date 1201 → results/v2/<run>/best.pt를 읽고 results/v2/eval_<name>.json, docs/logs/eval_<name>_1201.txt
        python train/eval_v1.py --dir v2 --date 1201 --runs A4+A1_s0,A4+A1_s1,A4+A1_s2 --name v2
"""

import argparse
import collections
import csv
import json
import sys
from pathlib import Path

import numpy as np
import soxr
import torch

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from model import SoundClassifier, load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
A_SRC = ("own", "rerecord", "old")
B_SRC = ("esc50", "aihub", "audioset", "cryceleb", "fsd50k")


def src(r):
    return r["source"].split(":")[0]


def prf(y, p, n):
    out = []
    for c in range(n):
        tp = np.sum((p == c) & (y == c))
        fp = np.sum((p == c) & (y != c))
        fn = np.sum((p != c) & (y == c))
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
        out.append((pr, rc, f1))
    return out


def predict(model, X, dev, bs=256):
    model.eval()
    res = []
    with torch.no_grad():
        for k in range(0, len(X), bs):
            b = torch.from_numpy(X[k:k + bs]).to(dev)
            res.append(model.logits(b).argmax(1).cpu())
    return torch.cat(res).numpy()


def ms(v):
    v = np.asarray(v, dtype=float)
    return f"{v.mean():.4f} ± {v.std(ddof=1) if len(v) > 1 else 0:.4f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--dir", default="v1")
    ap.add_argument("--date", default="1128")
    args = ap.parse_args()
    RES = ROOT / "results" / args.dir
    runs = args.runs.split(",")
    cfg = load_config()
    C = cfg["classes"]
    n = len(C)
    oth = C.index("other")
    dev = "cuda"
    rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    z = np.load(DATA / "cache" / "windows.npz")
    X = z["X"].astype(np.float32) / 32768.0
    y = z["y"]
    idx = lambda f: np.array([i for i, r in enumerate(rows) if f(r)])  # noqa: E731
    A = idx(lambda r: r["split"] == "test" and src(r) in A_SRC)
    B = idx(lambda r: r["split"] == "test" and src(r) in B_SRC)
    Anodrop = idx(lambda r: r["split"] == "test" and src(r) in A_SRC and r.get("drop_in_window", "") not in ("1", "near"))
    db_all = idx(lambda r: r["split"] == "test" and r["class"] == "doorbell")
    db_own = idx(lambda r: r["split"] == "test" and r["class"] == "doorbell" and src(r) == "own")
    db_old = idx(lambda r: r["split"] == "test" and r["class"] == "doorbell" and src(r) == "old")
    db_syn = idx(lambda r: r["split"] == "test_synth" and r["class"] == "doorbell")
    T = idx(lambda r: r["split"] in ("test", "test_synth"))
    oA = idx(lambda r: r["split"] == "test" and src(r) in A_SRC and r["class"] == "other")
    oA_own = idx(lambda r: r["split"] == "test" and src(r) == "own" and r["class"] == "other")
    oA_old = idx(lambda r: r["split"] == "test" and src(r) == "old" and r["class"] == "other")
    o_all = idx(lambda r: r["split"] == "test" and r["class"] == "other")

    # 8 kHz로 낮췄다 올린 '그 외' (시험 전체 '그 외')
    lowq = np.stack([soxr.resample(soxr.resample(X[i].astype(np.float64), 16000, 8000), 8000, 16000)[:32000]
                     for i in o_all]).astype(np.float32)

    res = collections.defaultdict(list)
    cms = []
    for run in runs:
        model = SoundClassifier(cfg, pretrained=False).to(dev)
        model.load_state_dict(torch.load(RES / run / "best.pt", map_location=dev))
        p = np.full(len(rows), -1)
        p[T] = predict(model, X[T], dev)
        pl = predict(model, lowq, dev)
        sA = prf(y[A], p[A], n)
        res["A_macro"].append(np.mean([s[2] for s in sA]))
        for c in range(n):
            res[f"A_P_{C[c]}"].append(sA[c][0])
            res[f"A_R_{C[c]}"].append(sA[c][1])
            res[f"A_F1_{C[c]}"].append(sA[c][2])
        res["A_macro_nodrop"].append(np.mean([s[2] for s in prf(y[Anodrop], p[Anodrop], n)]))
        sB = prf(y[B], p[B], n)
        res["B_macro"].append(np.mean([s[2] for s in sB]))
        for c in range(n):
            res[f"B_R_{C[c]}"].append(sB[c][1])
            res[f"B_F1_{C[c]}"].append(sB[c][2])
        for k, ii in [("db_real30", db_all), ("db_chrome10", db_own), ("db_app20", db_old), ("db_synth30", db_syn)]:
            res[f"{k}_hits"].append(int(np.sum(p[ii] == C.index("doorbell"))))
        for k, ii in [("bg_alert_A", oA), ("bg_alert_own", oA_own), ("bg_alert_app", oA_old)]:
            res[f"{k}"].append(float(np.mean(p[ii] != oth)))
        res["bg_alert_app_to_doorbell"].append(int(np.sum(p[oA_old] == C.index("doorbell"))))
        po = p[o_all]
        res["lowq_change_all"].append(float(np.mean(pl != po)))
        inA = np.isin(o_all, oA)
        res["lowq_change_A"].append(float(np.mean(pl[inA] != po[inA])))
        res["lowq_to_alert_all"].append(float(np.mean((pl != oth) & (po == oth))))
        for key, cls in [("baby", "baby_cry"), ("horn", "horn")]:
            field = "orig_source" if key == "baby" else "subclass"
            ii = idx(lambda r: r["split"] == "test" and r["class"] == cls)
            for g in sorted({rows[i][field] for i in ii}):
                jj = np.array([i for i in ii if rows[i][field] == g])
                res[f"{key}_R_{g}"].append(float(np.mean(p[jj] == C.index(cls))))
                res[f"{key}_n_{g}"] = [len(jj)]
        cm = np.zeros((n, n), dtype=int)
        for t, q in zip(y[A], p[A]):
            cm[t, q] += 1
        cms.append(cm)

    L = []
    o = L.append
    o(f"# {'3' if args.dir == 'v1' else '4'}단계 채점: {args.name} (실행 {', '.join(runs)}), 시드 평균 ± 표준편차")
    o(f"시험 A {len(A)}개: " + ", ".join(f"{c} {int(np.sum(y[A] == i))}" for i, c in enumerate(C)))
    o(f"\n시험 A 6종 macro-F1: {ms(res['A_macro'])}")
    o(f"  (재녹음 빠짐 1·near 뺀 시험 A, 참고: {ms(res['A_macro_nodrop'])}, {len(Anodrop)}개)")
    o("\n클래스 | 정밀도 | 재현율 | F1")
    for c in C:
        o(f"  {c:9s} | {ms(res[f'A_P_{c}'])} | {ms(res[f'A_R_{c}'])} | {ms(res[f'A_F1_{c}'])}")
    o(f"\n초인종 맞힌 수 (시드별): 진짜 벨 전체 {res['db_real30_hits']}/{len(db_all)}, 크롬 경로 {res['db_chrome10_hits']}/{len(db_own)}, "
      f"녹음 앱 {res['db_app20_hits']}/{len(db_old)}, 합성 참고 {res['db_synth30_hits']}/{len(db_syn)}")
    o(f"\n시험 B(공개 원본) macro-F1: {ms(res['B_macro'])}")
    for c in C:
        if np.sum(y[B] == C.index(c)):
            o(f"  {c:9s} 재현율 {ms(res[f'B_R_{c}'])}, F1 {ms(res[f'B_F1_{c}'])}")
    o("\n아기 울음 재현율 (원래 출처별, 시험 A·B 합쳐)")
    for k in sorted(k for k in res if k.startswith("baby_R_")):
        g = k[7:]
        o(f"  {g:12s} {ms(res[k])} (n={res['baby_n_' + g][0]})")
    o("경적 재현율 (소분류별, 시험 A·B 합쳐)")
    for k in sorted(k for k in res if k.startswith("horn_R_")):
        g = k[7:]
        o(f"  {g:24s} {ms(res[k])} (n={res['horn_n_' + g][0]})")
    o("\n지름길 확인")
    o(f"  1) 시험 A '그 외'를 알림 클래스로 판단한 비율: 전체 {ms(res['bg_alert_A'])} ({len(oA)}개), 직접 녹음 {ms(res['bg_alert_own'])} ({len(oA_own)}개), "
      f"녹음 앱 {ms(res['bg_alert_app'])} ({len(oA_old)}개, 그중 초인종으로 {res['bg_alert_app_to_doorbell']})")
    o(f"  2) 8 kHz로 낮췄다 올린 '그 외'에서 판단이 바뀐 비율: 시험 A {ms(res['lowq_change_A'])}, 시험 전체 {ms(res['lowq_change_all'])} ({len(o_all)}개), "
      f"그 외 → 알림으로 바뀐 비율(전체) {ms(res['lowq_to_alert_all'])}")
    cm = np.sum(cms, axis=0)
    o("\n혼동 행렬 (시험 A, 시드 합, 줄 = 정답, 칸 = 판단)")
    o("            " + " ".join(f"{c[:8]:>8s}" for c in C))
    for i, c in enumerate(C):
        o(f"  {c:9s} " + " ".join(f"{v:8d}" for v in cm[i]))
    text = "\n".join(L)
    print(text)
    (ROOT / "docs" / "logs" / f"eval_{args.name}_{args.date}.txt").write_text(text + "\n", encoding="utf-8")
    (RES / f"eval_{args.name}.json").write_text(
        json.dumps({k: v for k, v in res.items()}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    np.save(RES / f"cm_{args.name}.npy", cm)


if __name__ == "__main__":
    main()
