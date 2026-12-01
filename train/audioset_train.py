"""4단계 (12/1): AudioSet 학습용 목록의 'Baby cry, infant cry'(/t/dd00002) → 아기 울음 학습·검증 데이터.

이유: v2 시험에서 아기 울음 재현율 0.375. 출처별 CryCeleb 0.970 vs AudioSet 0.314 · ESC-50 0.292.
      학습 아기 울음 600개 중 576개가 CryCeleb(병원 신생아) → 울음 종류가 한 가지뿐. 증강으로는 못 늘림.
      (12/1 Claude가 "새로 받지 않음"으로 정했다가, 시험 결과를 보고 사용자 위임으로 바꿈)

목록: balanced_train_segments.csv(60개) 먼저, 그다음 unbalanced_train_segments.csv(2,270개)에서 무작위(seed 0).
      평가용(시험 AudioSet) 영상 ID와 겹치면 뺌. 음악(/m/04rlf) 라벨이 붙은 것도 뺌(가장 큰 2초가 음악일 수 있음).
받기: audioset.py와 같음 — yt-dlp로 10초 구간 → 크롬 모양 필터(to_phone_16k) 16 kHz.
거르기: 저음질 = 대역폭 7 kHz 미만(2단계 기준). 대역폭 = 평균 스펙트럼이 1~3 kHz 평균보다 50 dB 넘게 작아지기 시작하는 주파수.
창: 가장 큰 2초(best_window, 2단계 AudioSet 시험 창과 같은 자동 방식, 사람이 다 보지는 않음 → 라벨 잡음 한계).
분할: 영상 단위로 학습 80% / 검증 20% (seed 0). 묶음 = audioset:<영상 ID>.

사용법
  python train/audioset_train.py download --max 600    # 시도 수(이어 받기 됨)
  python train/audioset_train.py windows                # 거르기·창·분할 → train_windows.csv
결과
  data/raw_public/audioset/babycry_train.csv         목록과 받기 결과
  data/raw_public/audioset/train_orig/, train_wav16k/
  data/raw_public/audioset/train_windows.csv         쓸 창 (build_meta가 읽음)
"""

import csv
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import SR, best_window, parse_wav, to_phone_16k, write_wav16  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw_public" / "audioset"
LABEL, MUSIC = "/t/dd00002", "/m/04rlf"
LIST_CSV = OUT / "babycry_train.csv"
WIN_CSV = OUT / "train_windows.csv"
MIN_BW_KHZ = 7.0
VAL_FRAC = 0.2
FIELDS = ["order", "list", "ytid", "start", "end", "labels", "file", "status", "reason"]


def read_segments(name):
    rows = []
    for line in (OUT / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        ytid, start, end, labels = [p.strip() for p in line.split(",", 3)]
        rows.append((ytid, float(start), float(end), labels.strip('"').split(",")))
    return rows


def build_list():
    eval_ids = {r[0] for r in read_segments("eval_segments.csv")}
    out, seen, skip = [], set(), {"평가용과 겹침": 0, "음악 라벨": 0}
    for name, tag in (("balanced_train_segments.csv", "balanced"), ("unbalanced_train_segments.csv", "unbalanced")):
        cand = [r for r in read_segments(name) if LABEL in r[3]]
        if tag == "unbalanced":
            random.Random(0).shuffle(cand)
        for ytid, s, e, labs in cand:
            if ytid in seen:
                continue
            if ytid in eval_ids:
                skip["평가용과 겹침"] += 1
                continue
            if MUSIC in labs:
                skip["음악 라벨"] += 1
                continue
            seen.add(ytid)
            out.append({"order": len(out) + 1, "list": tag, "ytid": ytid, "start": s, "end": e, "labels": ",".join(labs),
                        "file": f"audioset_{ytid}_{int(s)}.wav", "status": "", "reason": ""})
    return out, skip


def load_list():
    if LIST_CSV.exists():
        return list(csv.DictReader(open(LIST_CSV, encoding="utf-8")))
    rows, skip = build_list()
    print(f"목록 {len(rows)}개 (뺀 것: {skip})")
    save_list(rows)
    return rows


def save_list(rows):
    with open(LIST_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def cmd_download(max_try):
    import os
    import shutil

    import imageio_ffmpeg
    import yt_dlp
    from yt_dlp.utils import download_range_func
    tool_dir = ROOT / "data" / "checks" / "tools"
    if not (tool_dir / "ffmpeg.exe").exists():
        tool_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), tool_dir / "ffmpeg.exe")
    os.environ["PATH"] = str(tool_dir) + os.pathsep + os.environ.get("PATH", "")
    (OUT / "train_orig").mkdir(parents=True, exist_ok=True)
    rows = load_list()
    t0 = time.time()
    done = 0
    for r in rows[:max_try]:
        if r["status"]:
            continue
        name = Path(r["file"]).stem.replace("audioset_", "")
        wav = OUT / "train_orig" / f"{name}.wav"
        if not wav.exists():
            opts = {"format": "bestaudio/best", "quiet": True, "no_warnings": True, "noprogress": True,
                    "outtmpl": str(OUT / "train_orig" / f"{name}.%(ext)s"), "ffmpeg_location": str(tool_dir),
                    "download_ranges": download_range_func(None, [(float(r["start"]), float(r["end"]))]),
                    "force_keyframes_at_cuts": True,
                    "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
                    "js_runtimes": {"node": {}}}
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([f"https://www.youtube.com/watch?v={r['ytid']}"])
            except Exception as e:  # noqa: BLE001
                r["status"], r["reason"] = "실패", str(e).replace("\n", " ").split("ERROR: ")[-1][:160]
            time.sleep(1.0)
        if not r["status"]:
            if wav.exists():
                x, sr = parse_wav(wav.read_bytes())
                y = to_phone_16k(x, sr)[: 10 * SR]
                write_wav16(OUT / "train_wav16k" / r["file"], y)
                r["status"], r["reason"] = "성공", f"원본 {sr} Hz {x.shape[1]}ch {len(x) / sr:.2f}초 → 16k {len(y) / SR:.2f}초"
            else:
                r["status"], r["reason"] = "실패", "wav 파일이 만들어지지 않음"
        done += 1
        if done % 25 == 0:
            ok = sum(q["status"] == "성공" for q in rows)
            print(f"  {r['order']}번까지: 성공 누적 {ok}, 이번 {done}개 {time.time() - t0:.0f}초", flush=True)
            save_list(rows)
    save_list(rows)
    tried = [q for q in rows if q["status"]]
    ok = sum(q["status"] == "성공" for q in tried)
    print(f"\n시도 {len(tried)} / 목록 {len(rows)}, 성공 {ok}, 이번 {done}개 {time.time() - t0:.0f}초")
    reasons = {}
    for q in tried:
        if q["status"] != "성공":
            k = q["reason"][:50]
            reasons[k] = reasons.get(k, 0) + 1
    for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:8]:
        print(f"  실패 {v}개: {k}")


def bandwidth_khz(y):
    n = 1024
    k = len(y) // n
    if k < 2:
        return 0.0
    S = np.mean(np.abs(np.fft.rfft(y[:k * n].reshape(k, n) * np.hanning(n), axis=1)) ** 2, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    ref = 10 * np.log10(np.mean(S[(f >= 1000) & (f < 3000)]) + 1e-20)
    db = 10 * np.log10(S + 1e-20)
    above = np.nonzero((f >= 3000) & (db < ref - 50))[0]
    return float(f[above[0]] / 1000) if len(above) else float(f[-1] / 1000)


def cmd_windows():
    rows = [r for r in csv.DictReader(open(LIST_CSV, encoding="utf-8")) if r["status"] == "성공"]
    ids = sorted({r["ytid"] for r in rows})
    rng = random.Random(0)
    rng.shuffle(ids)
    val = set(ids[:round(len(ids) * VAL_FRAC)])
    out, low = [], 0
    for r in rows:
        x, _ = parse_wav((OUT / "train_wav16k" / r["file"]).read_bytes())
        y = x[:, 0]
        bw = bandwidth_khz(y)
        if bw < MIN_BW_KHZ:
            low += 1
            continue
        b = best_window(y, 2.0)
        if not b or len(y) < 2 * SR:
            continue
        out.append({"file": r["file"], "ytid": r["ytid"], "split": "val" if r["ytid"] in val else "train",
                    "win_start_sec": round(b[0] / SR, 3), "bandwidth_khz": round(bw, 1), "list": r["list"]})
    with open(WIN_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    n_tr = sum(o["split"] == "train" for o in out)
    print(f"성공 {len(rows)}개 → 저음질(대역폭 {MIN_BW_KHZ} kHz 미만) 뺌 {low}개 → 창 {len(out)}개 (학습 {n_tr}, 검증 {len(out) - n_tr})")
    print(f"저장: {WIN_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "download":
        cmd_download(int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 600)
    elif len(sys.argv) >= 2 and sys.argv[1] == "windows":
        cmd_windows()
    else:
        print(__doc__)
