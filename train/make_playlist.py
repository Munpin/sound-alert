"""6. 스피커 재녹음용 재생 파일 만들기.

meta.csv에서 고른 공개 데이터 2초 창들을 원본 음질(48 kHz)로 이어 붙인다.
  맨 앞: 시작 신호음 1 kHz 0.5초 → 2초 무음 → [창 2초 + 무음 2초] × n → 끝 신호음 1 kHz 0.5초
  (앞뒤 신호음 두 개로 재생기와 휴대폰의 시계 차이를 맞춘다)
  창마다 음량을 맞춘다(RMS −23 dBFS, 최고점 −1 dBFS 이하). 앞뒤 10 ms는 부드럽게 켜고 끈다.
결과
  data/raw/rerecord/playlists/<이름>.wav  (48 kHz 모노 16비트, 휴대폰 옆 스피커로 재생)
  data/raw/rerecord/playlists/<이름>.csv  (창마다 재생 파일 안 시작 시각과 원본 정보)

재녹음 파일은 원본의 분할을 그대로 따른다(설계서 4절). 그래서 같은 분할 안에서만 고른다.

사용법
  python train/make_playlist.py --split test --cls siren --n 30
  python train/make_playlist.py --split val --cls baby_cry --n 25 --sources audioset,cryceleb,esc50
  python train/make_playlist.py --split test --cls baby_cry --n 50 --fill-order audioset,esc50,cryceleb
  python train/make_playlist.py --split test --cls horn --n 30 --quota "2.이륜자동차/4.이륜차경적=15;1.자동차/1.차량경적=7;car_horn=8"
  python train/make_playlist.py --split train --cls siren,horn,baby_cry,other --n 5 --name train_trial
    (12/9 추가: 학습 분할 재녹음. --cls에 여러 클래스를 쉼표로 주면 클래스마다 --n개씩 골라 번갈아 놓는다)

--quota: 소분류(meta.csv subclass)마다 개수를 정한다. 경적은 차량(AI Hub 차량경적 + ESC-50 car_horn)과 이륜차를 반씩
--fill-order: 앞 출처를 모두 넣고 모자란 만큼만 다음 출처로 채운다(출처 안에서는 묶음을 돌아가며).
  아기 울음 시험 재녹음은 AudioSet → ESC-50 → CryCeleb 순서 (2026-11-27 사용자 요청: 실제 영상 소리를 먼저)
"""

import argparse
import collections
import csv
import io
import json
import random
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np
import soxr

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from audio_prep import parse_wav  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CFG = json.loads((ROOT / "train" / "config.json").read_text(encoding="utf-8"))
OUT = DATA / "raw" / "rerecord" / "playlists"
PLAY_SR = 48000
TONE_HZ, TONE_SEC, GAP_SEC, WIN = 1000.0, 0.5, 2.0, 2.0
TARGET_RMS_DB, PEAK_DB = -23.0, -1.0
PUBLIC = ("esc50", "aihub", "audioset", "cryceleb", "fsd50k")


def _lookup(path, key):
    return {r[key]: r for r in csv.DictReader(open(path, encoding="utf-8-sig"))} if Path(path).exists() else {}


def load_original(r, cache={}):
    """meta.csv 한 줄 → (원본 음질 2초 mono float, sr). 공개 데이터만."""
    src = r["source"]
    name = Path(r["file"]).name
    if src == "aihub":
        w = cache.setdefault("aihub", _lookup(DATA / "raw_public/aihub/windows.csv", "file"))[name]
        zroot = Path(CFG["paths"]["aihub_zip_root"]).expanduser()
        from aihub import real_name, INDEX_CSV
        idx = cache.setdefault("aihub_idx", _lookup(INDEX_CSV, "member"))[w["member"]]
        zf = cache.setdefault(("zip", idx["zip"]), zipfile.ZipFile(zroot / idx["zip"]))
        names = cache.setdefault(("names", idx["zip"]), {real_name(i): i for i in zf.infolist()})
        x, sr = parse_wav(zf.read(names[w["member"]]))
        st = float(w["win_start_sec"])
    elif src == "esc50":
        w = cache.setdefault("esc50", _lookup(DATA / "raw_public/esc50/windows.csv", "file"))[name]
        x, sr = parse_wav((DATA / "raw_public/esc50/ESC-50-master/audio" / w["orig"]).read_bytes())
        st = float(w["win_start_sec"])
    elif src == "audioset":
        x, sr = parse_wav((DATA / "raw_public/audioset/orig" / name.replace("audioset_", "")).read_bytes())
        st = float(r["win_start"])
    elif src in ("cryceleb", "fsd50k"):
        w = cache.setdefault(src, _lookup(DATA / f"raw_public/{src}/windows.csv", "file"))[name]
        x, sr = parse_wav((DATA / f"raw_public/{src}" / w["orig_path"]).read_bytes())
        st = float(w["orig_start_sec"])
    else:
        raise ValueError(f"재녹음 원본으로 쓸 수 없는 출처: {src}")
    x = x.mean(axis=1)
    i = int(round(st * sr))
    seg = x[i:i + int(WIN * sr)]
    if len(seg) < int(WIN * sr):
        seg = np.pad(seg, (0, int(WIN * sr) - len(seg)))
    return seg, sr


def level(seg):
    rms = np.sqrt(np.mean(seg ** 2) + 1e-12)
    g = 10 ** (TARGET_RMS_DB / 20) / rms
    peak = np.abs(seg).max() * g
    if peak > 10 ** (PEAK_DB / 20):
        g *= 10 ** (PEAK_DB / 20) / peak
    y = seg * g
    f = int(0.01 * PLAY_SR)
    ramp = np.linspace(0, 1, f)
    y[:f] *= ramp
    y[-f:] *= ramp[::-1]
    return y, 20 * np.log10(g)


def pick(rows, n, seed):
    """묶음을 돌아가며 n개 (출처도 돌아가며)"""
    rng = random.Random(seed)
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        by[r["source"]][r["group_id"]].append(r)
    queues = {}
    for s, gs in by.items():
        gl = list(gs.values())
        for g in gl:
            rng.shuffle(g)
        rng.shuffle(gl)
        queues[s] = gl
    out = []
    while len(out) < n and any(queues.values()):
        for s in sorted(queues):
            gl = queues[s]
            if gl and len(out) < n:
                g = gl.pop(0)
                out.append(g.pop(0))
                if g:
                    gl.append(g)
    return out


def pick_ordered(rows, n, seed, order):
    """order 순서대로: 앞 출처를 다 쓰고 모자라면 다음 출처"""
    out = []
    for src in order:
        if len(out) >= n:
            break
        out += pick([r for r in rows if r["source"] == src], n - len(out), seed)
    return out


def pick_quota(rows, seed, quota):
    """quota = {subclass: 개수}. 소분류마다 정한 개수만큼 (소분류 안에서는 묶음을 돌아가며)"""
    out = []
    for sub, k in quota.items():
        got = pick([r for r in rows if r["subclass"] == sub], k, seed)
        if len(got) < k:
            print(f"[경고] {sub}: 후보가 모자라 {len(got)} / {k}개")
        out += got
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["train", "val", "test"])
    ap.add_argument("--cls", required=True)
    ap.add_argument("--n", required=True, help="개수. 클래스가 여럿이면 쉼표로 클래스마다 (예: 100,100,100,300), 하나면 모두 같게")
    ap.add_argument("--exclude", default="", help="쉼표로 재생 파일 이름들: 그 파일에 쓴 원본은 고르지 않는다 (12/10)")
    ap.add_argument("--parts", type=int, default=1, help="고른 것을 N개 파일로 나눈다: <이름>_1 … <이름>_N (12/10)")
    ap.add_argument("--sources", default="", help="쉼표로 출처 제한 (기본: 공개 데이터 전부)")
    ap.add_argument("--name", default="")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--fill-order", default="", help="쉼표로 출처 순서 (앞 출처를 모두 넣고 모자란 만큼 다음 출처)")
    ap.add_argument("--quota", default="", help="소분류=개수;소분류=개수 (meta.csv subclass 칸). 합이 --n이어야 함")
    args = ap.parse_args()
    order = [x for x in args.fill_order.split(",") if x]
    quota = {k: int(v) for k, v in (x.rsplit("=", 1) for x in args.quota.split(";") if x)}
    classes = [c for c in args.cls.split(",") if c]
    ns = [int(v) for v in args.n.split(",")]
    ns = ns * len(classes) if len(ns) == 1 else ns
    assert len(ns) == len(classes), "--n 개수가 클래스 수와 달라요"
    assert not quota or sum(quota.values()) == ns[0], "--quota 합이 --n과 달라요"
    srcs = tuple(order) if order else (tuple(args.sources.split(",")) if args.sources else PUBLIC)
    assert len(classes) == 1 or not (quota or order), "--quota, --fill-order는 클래스 하나일 때만"
    excl = set()
    for nm in (x for x in args.exclude.split(",") if x):
        excl |= {r["meta_file"] for r in csv.DictReader(open(OUT / f"{nm}.csv", encoding="utf-8"))}
    meta_rows = list(csv.DictReader(open(DATA / "meta.csv", encoding="utf-8")))
    per_cls = []
    for cls, n in zip(classes, ns):
        rows = [r for r in meta_rows if r["split"] == args.split and r["class"] == cls and r["source"] in srcs
                and r["file"] not in excl]
        if quota:
            got = pick_quota(rows, args.seed, quota)
        elif order:
            got = pick_ordered(rows, n, args.seed, order)
        else:
            got = pick(rows, n, args.seed)
        if len(got) < n:
            print(f"[경고] {cls}: 후보가 {len(rows)}개라 {len(got)}개만 고름")
        per_cls.append(got)
    name = args.name or f"{args.cls.replace(',', '_')}_{args.split}"
    if args.parts == 1:
        write_playlist([per_cls], [name])
    else:
        # 클래스마다 j, j+N, j+2N… 번째를 j번째 파일로 (고른 순서가 묶음을 돌아가므로 파일마다 고르게 퍼진다)
        write_playlist([[g[j::args.parts] for g in per_cls] for j in range(args.parts)],
                       [f"{name}_{j + 1}" for j in range(args.parts)])


def interleave(per_cls):
    """클래스마다 k번째를 (k + 0.5) / 개수 위치에 놓고 정렬 (같은 위치면 클래스 순서).
    개수가 같으면 한 바퀴씩 번갈아 놓는 것과 같다. 개수가 다르면 적은 클래스도 파일 전체에 고르게 퍼진다 (12/10)."""
    keyed = [((k + 0.5) / len(g), ci, r) for ci, g in enumerate(per_cls) for k, r in enumerate(g)]
    return [r for _, _, r in sorted(keyed, key=lambda x: (x[0], x[1]))]


def write_playlist(parts_list, names):
    for per_cls, name in zip(parts_list, names):
        build_one(interleave([g for g in per_cls if g]), name)


def build_one(chosen, name):
    tone_t = np.arange(int(TONE_SEC * PLAY_SR)) / PLAY_SR
    tone = 0.5 * np.sin(2 * np.pi * TONE_HZ * tone_t)
    f = int(0.01 * PLAY_SR)
    tone[:f] *= np.linspace(0, 1, f)
    tone[-f:] *= np.linspace(1, 0, f)
    gap = np.zeros(int(GAP_SEC * PLAY_SR))
    parts, meta, t = [tone, gap], [], TONE_SEC + GAP_SEC
    for k, r in enumerate(chosen, 1):
        seg, sr = load_original(r)
        y = soxr.resample(seg, sr, PLAY_SR, quality="VHQ") if sr != PLAY_SR else seg
        y = y[: int(WIN * PLAY_SR)]
        y, gain_db = level(y)
        parts += [y, gap]
        meta.append({"idx": k, "start_sec": round(t, 4), "end_sec": round(t + WIN, 4), "meta_file": r["file"],
                     "meta_win_start": r["win_start"], "cls": r["class"], "group_id": r["group_id"], "split": r["split"],
                     "source": r["source"], "license": r["license"], "orig_sr": sr, "gain_db": round(gain_db, 2)})
        t += WIN + GAP_SEC
    end_tone_sec = t
    parts.append(tone)
    audio = np.concatenate(parts)
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(PLAY_SR)
        w.writeframes(np.clip(np.round(audio * 32767), -32768, 32767).astype("<i2").tobytes())
    for m in meta:
        m["end_tone_sec"] = round(end_tone_sec, 4)
    with open(OUT / f"{name}.csv", "w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(meta[0]))
        wr.writeheader()
        wr.writerows(meta)
    c = collections.Counter(m["source"] for m in meta)
    print(f"재생 파일: data/raw/rerecord/playlists/{name}.wav ({len(audio) / PLAY_SR:.1f}초, 창 {len(meta)}개, 출처 {dict(c)}, "
          f"묶음 {len({m['group_id'] for m in meta})}개)")


if __name__ == "__main__":
    main()
