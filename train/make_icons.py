"""알림 앱(PWA) 아이콘을 만든다: 파란 바탕에 흰 점 하나와 소리 물결 세 줄.

사용법: python train/make_icons.py  → web/icons/icon-192.png, icon-512.png
'maskable'(휴대폰이 모서리를 둥글게 잘라 쓰는 아이콘)로도 쓰므로 그림은 가운데 60% 안에 둔다.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "icons"
BLUE = (31, 95, 191)
WHITE = (255, 255, 255)


def icon(size):
    s = 4  # 크게 그린 뒤 줄여 테두리를 부드럽게
    big = size * s
    im = Image.new("RGB", (big, big), BLUE)
    d = ImageDraw.Draw(im)
    cx, cy = big * 0.36, big * 0.5
    r = big * 0.07
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)
    w = int(big * 0.045)
    for k in (1, 2, 3):
        R = big * (0.07 + 0.085 * k)
        d.arc([cx - R, cy - R, cx + R, cy + R], start=-45, end=45, fill=WHITE, width=w)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for n in (192, 512):
        p = OUT / f"icon-{n}.png"
        icon(n).save(p)
        print(p.relative_to(ROOT), p.stat().st_size, "바이트")
