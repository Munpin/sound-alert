"""학습용 재녹음 확인 (step4_2 3절, 12/10). 학습 전에 사용자가 의심 창만 듣고 뺄지 정한다.

의심 표시 (하나라도 맞으면):
  - 알림 소리(그 외가 아닌 것) 중 무음 대비 15 dB 미만  (10 dB 미만은 align이 이미 뺌)
  - 일치도 0.8 미만 (모든 클래스. '그 외'는 align이 빼지 않으므로 위치가 틀렸을 수 있음)
  - 창 안 소리 빠짐 1 또는 near
그림: 의심 창마다 왼쪽 원본(재생 파일의 같은 2초), 오른쪽 휴대폰 녹음 창. 가로 시간(초), 세로 주파수(kHz).

사용법
  python train/review_rerecord.py sheet other_1210_s03_bed_phone [다른 녹음 ...]
      → docs/figures/review_rerecord_<녹음>_<쪽>_1210.png, docs/logs/review_rerecord_1210.csv(의심 목록)
  python train/review_rerecord.py remove <창 파일 이름> [...]
      → rerecord_index.csv에서 그 줄과 wav를 지운다 (사용자가 빼기로 정한 것만)
"""

import csv
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import parse_wav  # noqa: E402
from check_wav import load_pyplot, spectrogram_db  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RR = ROOT / "data" / "raw" / "rerecord"
INDEX = RR / "rerecord_index.csv"
OUT_CSV = ROOT / "docs" / "logs" / "review_rerecord_1210.csv"
PER_PAGE = 10


def reasons(r):
    why = []
    if r["cls"] != "other" and float(r["snr_db"]) < 15:
        why.append(f"알림 {float(r['snr_db']):.1f} dB")
    if float(r["corr"]) < 0.8:
        why.append(f"일치도 {float(r['corr']):.2f}")
    if r["drop_in_window"] in ("1", "near"):
        why.append(f"빠짐 {r['drop_in_window']}")
    return why


def load(p):
    x, sr = parse_wav(p.read_bytes())
    return x[:, 0], sr


def cmd_sheet(recs):
    # --alarms: 알림 소리(그 외가 아닌 것) 의심 창만 그림으로 (그 외는 라벨이 틀릴 수 없음: 재생 파일의 소리 사이 무음이
    # 2초라 위치가 조금 어긋나도 옆 알림이 들어오지 않음). 의심 목록 csv는 고치지 않는다
    alarms = "--alarms" in recs
    recs = [r for r in recs if r != "--alarms"]
    plt = load_pyplot()
    rows = list(csv.DictReader(open(INDEX, encoding="utf-8")))
    flagged_all = []
    for rec in recs:
        mine = [r for r in rows if Path(r["phone_recording"]).stem == rec]
        if not mine:
            print(f"[{rec}] 목록에 없음 (align을 먼저 실제로 돌렸는지 확인)")
            continue
        flagged = [(r, reasons(r)) for r in mine if reasons(r) and not (alarms and r["cls"] == "other")]
        print(f"[{rec}] 창 {len(mine)}개 중 의심 {len(flagged)}개" + (" (알림만)" if alarms else ""))
        plist = mine[0]["playlist"]
        pl_rows = {r["idx"]: r for r in csv.DictReader(open(RR / "playlists" / f"{plist}.csv", encoding="utf-8"))}
        pl_y, pl_sr = load(RR / "playlists" / f"{plist}.wav")
        for page in range(0, len(flagged), PER_PAGE):
            chunk = flagged[page:page + PER_PAGE]
            fig, axes = plt.subplots(len(chunk), 2, figsize=(10, 2.2 * len(chunk)), squeeze=False)
            for j, (r, why) in enumerate(chunk):
                s = float(pl_rows[r["idx"]]["start_sec"])
                orig = pl_y[int(s * pl_sr):int((s + 2.0) * pl_sr)]
                ph, ph_sr = load(RR / r["file"])
                for ax, (y, sr, name) in zip(axes[j], [(orig, pl_sr, "원본(재생)"), (ph, ph_sr, "휴대폰 녹음")]):
                    db, f, t = spectrogram_db(y, sr)
                    vmax = np.percentile(db, 99.5)
                    ax.pcolormesh(t, f / 1000, db, shading="auto", cmap="magma", vmin=vmax - 70, vmax=vmax)
                    ax.set_ylim(0, 8)
                    ax.set_xlabel("시간 (초)", fontsize=7)
                    ax.set_ylabel("주파수 (kHz)", fontsize=7)
                    ax.tick_params(labelsize=6)
                    ax.set_title(f"[{r['idx']}] {r['cls']} {name} — {', '.join(why)}", fontsize=8)
                flagged_all.append({"recording": rec, "idx": r["idx"], "file": r["file"], "cls": r["cls"],
                                    "orig_file": Path(r["orig_file"]).name, "snr_db": r["snr_db"], "corr": r["corr"],
                                    "drop_in_window": r["drop_in_window"], "why": "; ".join(why), "remove": ""})
            fig.suptitle(f"{rec} 의심 창 ({page // PER_PAGE + 1}쪽) — 왼쪽 원본, 오른쪽 휴대폰 녹음", fontsize=10)
            fig.tight_layout(rect=(0, 0, 1, 0.97))
            kind = "review_rerecord_alarm" if alarms else "review_rerecord"
            out = ROOT / "docs" / "figures" / f"{kind}_{rec}_{page // PER_PAGE + 1}_1210.png"
            fig.savefig(out, dpi=90)
            plt.close(fig)
            print(f"  그림: {out.relative_to(ROOT)}")
    if alarms:
        return
    old =[r for r in csv.DictReader(open(OUT_CSV, encoding="utf-8-sig"))] if OUT_CSV.exists() else []
    old = [r for r in old if r["recording"] not in recs]
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["recording", "idx", "file", "cls", "orig_file", "snr_db", "corr",
                                          "drop_in_window", "why", "remove"])
        w.writeheader()
        w.writerows(old + flagged_all)
    print(f"의심 목록: {OUT_CSV.relative_to(ROOT)} (이번 {len(flagged_all)}개)")


def cmd_remove(names):
    rows = list(csv.DictReader(open(INDEX, encoding="utf-8")))
    cols = list(rows[0].keys())
    missing = set(names) - {r["file"] for r in rows}
    assert not missing, f"목록에 없는 이름: {sorted(missing)}"
    keep = [r for r in rows if r["file"] not in names]
    with open(INDEX, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(keep)
    for n in names:
        (RR / n).unlink(missing_ok=True)
    print(f"지움 {len(names)}개: {names} (목록 {len(rows)} → {len(keep)})")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("sheet", "remove"):
        print(__doc__)
        sys.exit(1)
    (cmd_sheet if sys.argv[1] == "sheet" else cmd_remove)(sys.argv[2:])
