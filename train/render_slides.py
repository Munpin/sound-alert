"""발표 HTML → PDF (크롬 headless) → 쪽마다 PNG (확인용, scratchpad 등 지정 폴더).

사용법: python train/render_slides.py docs/progress/slides3_1203.html <png 폴더> [접두어]
"""

import subprocess
import sys
from pathlib import Path

import pypdfium2

sys.stdout.reconfigure(encoding="utf-8")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def main():
    html = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2])
    prefix = sys.argv[3] if len(sys.argv) > 3 else "p"
    pdf = html.with_suffix(".pdf")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()], capture_output=True, check=True)
    doc = pypdfium2.PdfDocument(str(pdf))
    out_dir.mkdir(parents=True, exist_ok=True)
    for i in range(len(doc)):
        doc[i].render(scale=0.6).to_pil().save(out_dir / f"{prefix}{i}.png")
    print(f"PDF {pdf.name}: {len(doc)}쪽, PNG → {out_dir}")


if __name__ == "__main__":
    main()
