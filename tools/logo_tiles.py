"""
Make competitor logo images for LEDit Radar.

    python tools/logo_tiles.py <ΑΦΜ> <logo.png|jpg> [--dark]

Writes assets/logos/<ΑΦΜ>_<h>.png for h in SIZES: the logo trimmed, on a transparent background,
scaled to height h (or narrower if very wide). The app and the web page show every logo on the same
light "company card", so logos made for dark backgrounds need --dark: their white/grey parts are
recoloured dark (brand colours are kept).
The ΑΦΜ is the company's key in competitors.json. SVG logos: rasterize to PNG first.
Needs Pillow (only for this tool, not for the app).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops

OUT = Path(__file__).resolve().parent.parent / "assets" / "logos"
SIZES = (64, 52, 42, 34, 28, 22, 18)  # = desktop_app.LOGO_SIZES
MAX_ASPECT = 4.2                       # wider logos are scaled down to this width
INK = (34, 36, 42)                     # dark colour for recoloured light logo parts


def load(src: Path, dark: bool) -> Image.Image:
    im = Image.open(src).convert("RGBA")
    r, g, b, a = im.split()
    if im.getextrema()[3][0] == 255:  # no transparency (e.g. JPEG): make the white backdrop transparent
        darkest = ImageChops.darker(ImageChops.darker(r, g), b)
        im.putalpha(ImageChops.multiply(a, darkest.point(lambda v: 0 if v > 245 else 255)))
    if dark:  # light, unsaturated pixels (white/grey lettering) -> dark ink; transparency unchanged
        alpha = im.getchannel("A")
        lightest = ImageChops.lighter(ImageChops.lighter(r, g), b)
        darkest = ImageChops.darker(ImageChops.darker(r, g), b)
        grey = ImageChops.subtract(lightest, darkest).point(lambda v: 255 if v < 45 else 0)
        light = lightest.point(lambda v: 255 if v > 90 else 0)
        im.paste(Image.new("RGBA", im.size, INK + (255,)), (0, 0), ImageChops.multiply(grey, light))
        im.putalpha(alpha)
    if box := im.getbbox():
        im = im.crop(box)
    return im


def make(afm: str, src: Path, dark: bool = False) -> None:
    im = load(src, dark)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob(f"{afm}_*.png"):
        old.unlink()
    for h in SIZES:
        s = min(h / im.height, h * MAX_ASPECT / im.width)
        lg = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
        lg.save(OUT / f"{afm}_{h}.png", optimize=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--dark"]
    if len(args) != 2:
        sys.exit(__doc__)
    make(args[0], Path(args[1]), dark="--dark" in sys.argv)
    print(f"OK: {OUT}/{args[0]}_*.png")
