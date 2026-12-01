"""4단계 증강 실험 학습 (docs/step4_augment.md, 설계서 5절). 학습 설정은 v1(E1)과 같고 증강만 더한다.

증강 (학습 창에만, 배치마다 무작위로 새로. 검증·시험은 그대로)
  A1 배경 섞기: 공개 데이터 창(source가 own·rerecord·mix가 아닌 것)에 확률 0.5로
                학습 분할 직접 녹음 빈 구간 창(split train, source own, subclass 'own gap', 7회차 355개) 하나를
                SNR 0~20 dB(고르게)로 더한다. SNR = 10·log10(소리 창 평균 제곱 / 배경 창 평균 제곱)
                배경 창은 '그 외' 학습 창으로도 그대로 쓰인다(v1과 같음).
  A2 필터 (12/1, 음량 변화는 뺌): 모든 학습 창에 확률 0.3으로 저역 통과 필터. 기준 주파수 1~4 kHz(고르게)
                4차 버터워스 크기 |H| = 1/√(1+(f/fc)^8) (옥타브당 −24 dB)를 FFT로 곱함(위상 그대로, 시간 어긋남 없음)
                A1 뒤에 창 전체(소리+배경)에 건다 — 휴대폰이 주머니 속에 있을 때처럼 전체가 먹먹한 경우
  A4 방 울림 (12/1 추가, 사용자 승인): 공개 데이터 창에 확률 0.5로, A1 **전에** 소리에만 건다(배경 녹음엔 이미 방 울림).
                임펄스 응답 h = 직접 소리 δ[0] + 꼬리 g·잡음·exp(−6.908·t/RT60) (t>0, 길이 RT60, 최대 0.6초)
                RT60 0.2~0.6초, DRR(직접 소리 에너지 / 꼬리 에너지) 0~10 dB, 고르게. FFT로 합성곱, 앞 2초만 씀
  A3 끊김 넣기: 모든 학습 창에 확률 0.3으로, 무작위 위치 t에서 40~50 ms(640~800샘플)를 빼고 뒤를 당긴다.
                끝의 빈 곳은 창 끝 같은 길이를 거꾸로 뒤집어 채운다(0으로 채우면 '끝이 조용함' 단서가 생김.
                공개 데이터 파일은 2초로 잘려 있어 다음 소리가 없음 — 12/1 사용자 승인). A1·A2 뒤에 넣는다

E1 설정: 마지막 Linear(1024→6) 1e-3, 나머지 1e-4, AdamW weight decay 0.01, 스케줄 없음, 배치 32, 30에폭,
         손실 가중치 1/√(학습 수)(평균 1). 에폭 고르기 = 검증 전체 macro-F1 (v1과 같음)
학습 F1은 증강 없는 학습 창으로 잰다.

출력 results/v2/<증강>_s<seed>/ (epochs.csv, best.pt, summary.json — v1과 같은 형식)
사용법: python train/train_v2.py --aug A1 --seed 0
"""

import argparse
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
from train_v1 import PHONE_SRC, macro_f1, predict, src  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
AUGS = ("A1", "A2", "A3", "A4")
A4 = dict(p=0.5, rt60_s=(0.2, 0.6), drr_db=(0.0, 10.0))
A3 = dict(p=0.3, drop_samples=(640, 800))
A1 = dict(p=0.5, snr_db=(0.0, 20.0))
A2 = dict(p=0.3, cutoff_hz=(1000.0, 4000.0), order=4)
SR = 16000


class Augmenter:
    def __init__(self, augs, is_pub, bg, dev, seed):
        self.augs = augs
        self.is_pub = is_pub      # [N학습] bool, GPU
        self.bg = bg              # [N배경, 32000] float, GPU
        self.g = torch.Generator(device=dev).manual_seed(1000 + seed)
        self.dev = dev

    def rand(self, *shape):
        return torch.rand(*shape, generator=self.g, device=self.dev)

    def rir(self, k):
        """방 울림 임펄스 응답 k개 [k, L] (L = 최대 RT60 길이)"""
        L = int(A4["rt60_s"][1] * SR)
        rt = A4["rt60_s"][0] + self.rand(k) * (A4["rt60_s"][1] - A4["rt60_s"][0])
        drr = A4["drr_db"][0] + self.rand(k) * (A4["drr_db"][1] - A4["drr_db"][0])
        t = torch.arange(L, device=self.dev)[None, :] / SR
        noise = torch.randn(k, L, generator=self.g, device=self.dev)
        tail = noise * torch.exp(-6.908 * t / rt[:, None]) * (t < rt[:, None])
        tail[:, 0] = 0.0
        g = torch.sqrt(1.0 / (tail.pow(2).sum(1) * torch.pow(10.0, drr / 10.0)))   # 직접 소리 에너지 1 / 꼬리 = 10^(DRR/10)
        h = tail * g[:, None]
        h[:, 0] = 1.0
        return h, rt, drr

    def __call__(self, x, bi):
        if "A4" in self.augs:   # A1 전에, 소리에만
            on = self.is_pub[bi] & (self.rand(len(x)) < A4["p"])
            k = int(on.sum())
            if k:
                h, _, _ = self.rir(k)
                n = x.shape[1]
                m = 1 << (n + h.shape[1] - 1).bit_length()
                y = torch.fft.irfft(torch.fft.rfft(x[on], m, dim=1) * torch.fft.rfft(h, m, dim=1), m, dim=1)[:, :n]
                x = x.clone()
                x[on] = y
        if "A1" in self.augs:
            on = self.is_pub[bi] & (self.rand(len(x)) < A1["p"])
            k = int(on.sum())
            if k:
                pick = (self.rand(k) * len(self.bg)).long().clamp(max=len(self.bg) - 1)
                b = self.bg[pick]
                snr = A1["snr_db"][0] + self.rand(k) * (A1["snr_db"][1] - A1["snr_db"][0])
                ps = x[on].pow(2).mean(1)
                pb = b.pow(2).mean(1).clamp(min=1e-12)
                scale = torch.sqrt(ps / (pb * torch.pow(10.0, snr / 10.0)))
                x = x.clone()
                x[on] = x[on] + b * scale[:, None]
        if "A2" in self.augs:
            on = self.rand(len(x)) < A2["p"]
            k = int(on.sum())
            if k:
                fc = A2["cutoff_hz"][0] + self.rand(k) * (A2["cutoff_hz"][1] - A2["cutoff_hz"][0])
                n = x.shape[1]
                f = torch.fft.rfftfreq(n, 1.0 / SR).to(self.dev)
                h = 1.0 / torch.sqrt(1.0 + (f[None, :] / fc[:, None]) ** (2 * A2["order"]))
                x = x.clone()
                x[on] = torch.fft.irfft(torch.fft.rfft(x[on], dim=1) * h, n=n, dim=1)
        if "A3" in self.augs:
            on = self.rand(len(x)) < A3["p"]
            k = int(on.sum())
            if k:
                n = x.shape[1]
                lo, hi = A3["drop_samples"]
                d = (lo + self.rand(k) * (hi - lo + 1)).long().clamp(max=hi)[:, None]
                t = (self.rand(k)[:, None] * (n - d + 1)).long()
                i = torch.arange(n, device=self.dev)[None, :]
                # 출력 i ← 입력: i<t 그대로, t≤i<n−d 는 i+d (당김), i≥n−d 는 끝 d개를 뒤집어 (2n−d−1−i)
                src_i = torch.where(i < t, i, torch.where(i < n - d, i + d, 2 * n - d - 1 - i))
                x = x.clone()
                x[on] = torch.gather(x[on], 1, src_i)
        return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aug", required=True, help="쉼표로: A1 (예: A1)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--bs", type=int, default=32)
    ap.add_argument("--tag", default="", help="결과 폴더 이름표 (예: as = 12/1 AudioSet 학습 데이터 추가 뒤)")
    args = ap.parse_args()
    augs = tuple(a.strip() for a in args.aug.split(","))
    assert all(a in AUGS for a in augs), f"증강은 {AUGS} 중에서"
    name = f"{'+'.join(augs)}{'_' + args.tag if args.tag else ''}_s{args.seed}"
    out = ROOT / "results" / "v2" / name
    out.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    random.seed(args.seed)
    dev = "cuda"
    cfg = load_config()
    assert not cfg["log_mel"]["norm_is_temporary"]
    n_cls = len(cfg["classes"])

    rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    z = np.load(DATA / "cache" / "windows.npz")
    X, y = z["X"], z["y"]
    assert len(rows) == len(X)
    tr = np.array([i for i, r in enumerate(rows) if r["split"] == "train"])
    va = np.array([i for i, r in enumerate(rows) if r["split"] == "val"])
    va_ph = np.array([k for k, i in enumerate(va) if src(rows[i]) in PHONE_SRC])
    bg_idx = np.array([i for i, r in enumerate(rows)
                       if r["split"] == "train" and r["source"] == "own" and r["subclass"] == "own gap"])
    bg_groups = sorted({rows[i]["group_id"] for i in bg_idx})
    is_pub = np.array([src(rows[i]) not in PHONE_SRC for i in tr])
    cnt = np.bincount(y[tr], minlength=n_cls)
    w = 1.0 / np.sqrt(np.maximum(cnt, 1))
    w = w / w.mean()
    print(f"[{name}] 학습 {len(tr)}개 (공개 데이터 {int(is_pub.sum())}개), 검증 {len(va)}개 (휴대폰 경로 {len(va_ph)}개)")
    print(f"  증강 {augs}" + (f", A1 {A1}" if "A1" in augs else "") + (f", A2 {A2}" if "A2" in augs else "")
          + (f", A3 {A3}" if "A3" in augs else "") + (f", A4 {A4}" if "A4" in augs else ""))
    print(f"  A1 배경 창 {len(bg_idx)}개, 회차 {len(bg_groups)}개: {', '.join(bg_groups)}")

    Xtr = torch.from_numpy(X[tr]).to(dev)
    ytr = torch.from_numpy(y[tr]).to(dev)
    Xva = torch.from_numpy(X[va])
    yva = y[va]
    aug = Augmenter(augs, torch.from_numpy(is_pub).to(dev),
                    torch.from_numpy(X[bg_idx]).to(dev).float() / 32768.0, dev, args.seed)

    model = SoundClassifier(cfg, pretrained=True).to(dev)
    last = model.backbone.classifier[-1]
    last_ids = {id(p) for p in last.parameters()}
    rest = [p for p in model.parameters() if id(p) not in last_ids]
    opt = torch.optim.AdamW([{"params": rest, "lr": 1e-4}, {"params": list(last.parameters()), "lr": 1e-3}],
                            weight_decay=0.01)
    lossf = nn.CrossEntropyLoss(weight=torch.tensor(w, dtype=torch.float32, device=dev))

    log = []
    best = (-1.0, -1)
    t_start = time.time()
    g = torch.Generator(device="cpu").manual_seed(args.seed)
    for ep in range(1, args.epochs + 1):
        t0 = time.time()
        model.train()
        perm = torch.randperm(len(tr), generator=g).to(dev)
        tot, nb = 0.0, 0
        for k in range(0, len(tr), args.bs):
            bi = perm[k:k + args.bs]
            xb = aug(Xtr[bi].float() / 32768.0, bi)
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
    summary = dict(aug=list(augs), seed=args.seed, n_train=int(len(tr)), train_counts=dict(zip(cfg["classes"], cnt.tolist())),
                   best_epoch=best[1], best_val_f1=bl["val_f1"], best_val_phone_f1=bl["val_phone_f1"],
                   best_train_f1=bl["train_f1"], total_sec=round(total, 1), gpu=torch.cuda.get_device_name(0),
                   settings=dict(lr_last=1e-3, lr_rest=1e-4, weight_decay=0.01, batch=args.bs, epochs=args.epochs,
                                 scheduler=None, loss_weight="1/sqrt(n), mean 1",
                                 A1=dict(A1, bg_windows=int(len(bg_idx)), bg_groups=bg_groups) if "A1" in augs else None,
                                 A2=dict(A2) if "A2" in augs else None,
                                 A3=dict(A3) if "A3" in augs else None,
                                 A4=dict(A4) if "A4" in augs else None))
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{name}] 가장 좋은 에폭 {best[1]}: 검증 F1 {bl['val_f1']}, 휴대폰 경로 검증 F1 {bl['val_phone_f1']}, 학습 F1 {bl['train_f1']} / 걸린 시간 {total:.0f}초")


if __name__ == "__main__":
    main()
