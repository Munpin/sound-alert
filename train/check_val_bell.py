"""검증용 진짜 벨 확인 (12/1, 4단계). 시험을 보지 않고 초인종을 확인하려고 만든다.

v2 시험에서 진짜 벨 초인종 재현율이 0.756 → 0.511로 떨어졌다. 검증 초인종은 섞기 20개뿐이라 모두 맞아 검증으로는 못 봤다.
검증 분할의 진짜 벨 = d0_door_quiet_phone_04.m4a 원본(예전 휴대폰 녹음 앱, 검증 섞기 재료). 섞기 전 그대로를
시험 예전 벨(old_doorbell.py)과 같은 방식으로 창을 만든다: 크롬 모양 필터(to_phone_16k) → rings(margin 15 dB, 최소 2초)
→ 벨 구간마다 에너지가 가장 큰 2초.
meta.csv와 검증 분할은 바꾸지 않는다(에폭 고르기 기준이 그대로이도록). 이 창은 보고·비교용 따로 점수.

사용법: python train/check_val_bell.py v1/E1 v2/A1 v2/A4+A1
출력: 실험마다 시드 0·1·2가 맞힌 수와 틀린 것이 어디로 갔는지
"""

import collections
import sys
from pathlib import Path

import numpy as np
import torch

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import SR, best_window, to_phone_16k  # noqa: E402
from model import SoundClassifier, load_config  # noqa: E402
from old_doorbell import OLD, read_m4a, rings  # noqa: E402
from train_v1 import predict  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VAL_BELL = ("d0_door_quiet_phone_04.m4a", 15, 2.0)


def windows():
    name, margin, min_len = VAL_BELL
    x, sr = read_m4a(OLD / name)
    y = to_phone_16k(x, sr)
    out = []
    for a, b in rings(y, margin, min_len):
        seg = y[int(a * SR):int(b * SR)]
        i, _ = best_window(seg)
        w = seg[i:i + 2 * SR]
        if len(w) == 2 * SR:
            out.append(w)
    return np.stack(out).astype(np.float32)


def main():
    cfg = load_config()
    C = cfg["classes"]
    X = windows()
    Xi = torch.from_numpy(np.round(X * 32768).clip(-32768, 32767).astype(np.int16))   # 학습 캐시와 같은 int16
    print(f"# 검증용 진짜 벨: {VAL_BELL[0]} (예전 녹음 앱, 검증 분할) → 2초 창 {len(X)}개. 시험 안 씀")
    for run in sys.argv[1:]:
        hits, wrong = [], collections.Counter()
        for s in range(3):
            m = SoundClassifier(cfg, pretrained=False).to("cuda")
            m.load_state_dict(torch.load(ROOT / "results" / f"{run}_s{s}" / "best.pt", map_location="cuda"))
            p = predict(m, Xi, "cuda")
            hits.append(int(np.sum(p == C.index("doorbell"))))
            wrong.update(C[q] for q in p if q != C.index("doorbell"))
        tot = sum(hits)
        print(f"  {run:10s} 맞힌 수 (시드별) {hits} / {len(X)} → 재현율 {tot / (3 * len(X)):.3f}  틀린 것: {dict(wrong.most_common())}")


if __name__ == "__main__":
    main()
