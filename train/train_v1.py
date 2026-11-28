"""3단계 기준 모델 v1 학습 (docs/step3_baseline_v1.md, 설계서 5절). 증강 없음.

실험
  E1  전체 학습: 마지막 Linear(1024→6)만 1e-3, 나머지 1e-4 (AdamW, weight decay 0.01, 스케줄 없음)
  E2  마지막 층만: 앞부분 고정, BatchNorm 평균·분산도 고정(항상 eval). 마지막 Linear만 1e-3 학습(약 6천 개)
  E3  E1 설정, 학습 데이터 --frac (0.25, 0.5)만. 클래스마다 묶음(group_id) 단위로 무작위로 골라 비율에 맞춤(고르는 seed 0 고정)
공통: 배치 32, 30에폭, 손실 가중치 1/√(학습 수)(평균 1로 맞춤), 입력 data/cache/windows.npz
에폭 고르기: 검증 전체(val) macro-F1이 가장 높은 에폭. 휴대폰 경로 검증(source own·rerecord·mix) macro-F1도 매 에폭 기록
시험(test, test_synth)은 여기서 쓰지 않는다.

출력 results/v1/<실험>_s<seed>/
  epochs.csv  에폭별 학습 손실, 학습 macro-F1(eval 모드로 다시 잼), 검증 전체·휴대폰 경로 macro-F1, 걸린 초
  best.pt     검증 전체 macro-F1이 가장 높은 에폭의 가중치
  summary.json

사용법: python train/train_v1.py --exp E1 --seed 0
        python train/train_v1.py --exp E3 --frac 0.25 --seed 0
"""

import argparse
import collections
import csv
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from model import SoundClassifier, load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PHONE_SRC = ("own", "rerecord", "mix")


def macro_f1(y, p, n_cls):
    f1s = []
    for c in range(n_cls):
        tp = np.sum((p == c) & (y == c))
        fp = np.sum((p == c) & (y != c))
        fn = np.sum((p != c) & (y == c))
        d = 2 * tp + fp + fn
        f1s.append(2 * tp / d if d else 0.0)
    return float(np.mean(f1s)), f1s


def src(r):
    return r["source"].split(":")[0]


def subset_groups(rows, idx, frac, seed=0):
    """클래스마다 묶음을 무작위 순서로 넣어 창 수가 frac×(클래스 학습 수)에 처음 닿을 때까지"""
    rng = random.Random(seed)
    keep = []
    by_cls = collections.defaultdict(lambda: collections.defaultdict(list))
    for i in idx:
        by_cls[rows[i]["class"]][rows[i]["group_id"]].append(i)
    for c, gs in sorted(by_cls.items()):
        total = sum(len(v) for v in gs.values())
        order = sorted(gs)
        rng.shuffle(order)
        got = []
        for g in order:
            if len(got) >= frac * total:
                break
            got += gs[g]
        keep += got
    return np.array(sorted(keep))


def predict(model, X, dev, bs=256):
    model.eval()
    out = []
    with torch.no_grad():
        for k in range(0, len(X), bs):
            b = X[k:k + bs].to(dev, non_blocking=True).float() / 32768.0
            out.append(model.logits(b).argmax(1).cpu())
    return torch.cat(out).numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True, choices=["E1", "E2", "E3"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--frac", type=float, default=1.0)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--bs", type=int, default=32)
    args = ap.parse_args()
    if args.exp == "E3":
        assert args.frac < 1.0
    name = f"{args.exp}{'_f' + str(int(args.frac * 100)) if args.exp == 'E3' else ''}_s{args.seed}"
    out = ROOT / "results" / "v1" / name
    out.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    random.seed(args.seed)
    dev = "cuda"
    cfg = load_config()
    assert not cfg["log_mel"]["norm_is_temporary"], "정규화 값이 임시값 — cache_windows.py 먼저"
    n_cls = len(cfg["classes"])

    rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    z = np.load(DATA / "cache" / "windows.npz")
    X, y = z["X"], z["y"]
    assert len(rows) == len(X)
    tr = np.array([i for i, r in enumerate(rows) if r["split"] == "train"])
    va = np.array([i for i, r in enumerate(rows) if r["split"] == "val"])
    va_ph = np.array([k for k, i in enumerate(va) if src(rows[i]) in PHONE_SRC])
    if args.exp == "E3":
        tr = subset_groups(rows, tr, args.frac)
    cnt = np.bincount(y[tr], minlength=n_cls)
    w = 1.0 / np.sqrt(np.maximum(cnt, 1))
    w = w / w.mean()
    print(f"[{name}] 학습 {len(tr)}개 (클래스별 {dict(zip(cfg['classes'], cnt.tolist()))}), 검증 {len(va)}개 (휴대폰 경로 {len(va_ph)}개)")
    print("  손실 가중치 " + ", ".join(f"{c} {v:.3f}" for c, v in zip(cfg["classes"], w)))

    Xtr = torch.from_numpy(X[tr]).to(dev)
    ytr = torch.from_numpy(y[tr]).to(dev)
    Xva = torch.from_numpy(X[va])
    yva = y[va]

    model = SoundClassifier(cfg, pretrained=True).to(dev)
    last = model.backbone.classifier[-1]
    if args.exp == "E2":
        for p in model.parameters():
            p.requires_grad = False
        for p in last.parameters():
            p.requires_grad = True
        opt = torch.optim.AdamW(last.parameters(), lr=1e-3, weight_decay=0.01)
    else:
        last_ids = {id(p) for p in last.parameters()}
        rest = [p for p in model.parameters() if id(p) not in last_ids]
        opt = torch.optim.AdamW([{"params": rest, "lr": 1e-4}, {"params": list(last.parameters()), "lr": 1e-3}],
                                weight_decay=0.01)
    n_train_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"  학습하는 값 {n_train_params:,}개")
    lossf = nn.CrossEntropyLoss(weight=torch.tensor(w, dtype=torch.float32, device=dev))

    log = []
    best = (-1.0, -1)
    t_start = time.time()
    g = torch.Generator(device="cpu").manual_seed(args.seed)
    for ep in range(1, args.epochs + 1):
        t0 = time.time()
        model.train()
        if args.exp == "E2":   # BatchNorm 평균·분산 고정
            for m in model.modules():
                if isinstance(m, nn.BatchNorm2d):
                    m.eval()
        perm = torch.randperm(len(tr), generator=g).to(dev)
        tot, nb = 0.0, 0
        for k in range(0, len(tr), args.bs):
            bi = perm[k:k + args.bs]
            xb = Xtr[bi].float() / 32768.0
            loss = lossf(model.logits(xb), ytr[bi])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            tot += loss.item()
            nb += 1
        ptr = predict(model, Xtr, dev)
        pva = predict(model, Xva, dev)
        f_tr, _ = macro_f1(y[tr], ptr, n_cls)
        f_va, f_va_cls = macro_f1(yva, pva, n_cls)
        f_ph, _ = macro_f1(yva[va_ph], pva[va_ph], n_cls)
        dt = time.time() - t0
        log.append(dict(epoch=ep, train_loss=round(tot / nb, 5), train_f1=round(f_tr, 4), val_f1=round(f_va, 4),
                        val_phone_f1=round(f_ph, 4), sec=round(dt, 1),
                        **{f"val_f1_{c}": round(v, 4) for c, v in zip(cfg["classes"], f_va_cls)}))
        mark = ""
        if f_va > best[0]:
            best = (f_va, ep)
            torch.save(model.state_dict(), out / "best.pt")
            mark = " *"
        print(f"  에폭 {ep:2d}: 손실 {tot / nb:.4f}, 학습 F1 {f_tr:.4f}, 검증 F1 {f_va:.4f}, 휴대폰 경로 검증 F1 {f_ph:.4f} ({dt:.1f}초){mark}")
    total = time.time() - t_start
    with open(out / "epochs.csv", "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(log[0]))
        wr.writeheader()
        wr.writerows(log)
    bl = log[best[1] - 1]
    summary = dict(exp=args.exp, frac=args.frac, seed=args.seed, n_train=int(len(tr)), train_counts=dict(zip(cfg["classes"], cnt.tolist())),
                   trainable_params=n_train_params, best_epoch=best[1], best_val_f1=bl["val_f1"], best_val_phone_f1=bl["val_phone_f1"],
                   best_train_f1=bl["train_f1"], total_sec=round(total, 1), gpu=torch.cuda.get_device_name(0),
                   settings=dict(lr_last=1e-3, lr_rest=None if args.exp == "E2" else 1e-4, weight_decay=0.01, batch=args.bs,
                                 epochs=args.epochs, scheduler=None, loss_weight="1/sqrt(n), mean 1",
                                 bn_frozen=args.exp == "E2", subset_seed=0 if args.exp == "E3" else None))
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{name}] 가장 좋은 에폭 {best[1]}: 검증 F1 {bl['val_f1']}, 휴대폰 경로 검증 F1 {bl['val_phone_f1']}, 학습 F1 {bl['train_f1']} / 걸린 시간 {total:.0f}초")


if __name__ == "__main__":
    main()
