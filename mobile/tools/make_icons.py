"""Makes the Android launcher icons from packaging/mdview.png (run from mobile/: python3 tools/make_icons.py).
Adaptive icon = the M-arrow glyph (foreground, background colour taken out) on the icon's dark colour;
legacy icons = the whole picture."""
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT.parent / "packaging" / "mdview.png"
RES = ROOT / "android/app/src/main/res"
BG = (13, 17, 23)            # the icon's dark fill (#0d1117, also the dark theme background)
DENSITY = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def glyph(img):
    """The white M and blue arrow with the dark fill made transparent (edges keep partial alpha)."""
    img = img.convert("RGBA")
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    px, po = img.load(), out.load()
    w, h = img.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 250 or (r, g, b) == BG:
                continue
            target = (68, 147, 248) if b - r > 60 else (255, 255, 255)
            span = sum(abs(t - c) for t, c in zip(target, BG))
            alpha = min(1.0, sum(abs(c - k) for c, k in zip((r, g, b), BG)) / span)
            if alpha > 0.04:
                po[x, y] = target + (round(alpha * 255),)
    return out.crop(out.getbbox())


def main():
    src = Image.open(SRC).convert("RGBA")
    g = glyph(src.crop((80, 120, 460, 380)))   # the glyph area, clear of the border
    for name, d in DENSITY.items():
        folder = RES / f"mipmap-{name}"
        size = round(108 * d)                 # adaptive icon canvas: 108 dp, safe zone 66 dp
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        gw = round(60 * d)
        gh = round(g.height * gw / g.width)
        canvas.alpha_composite(g.resize((gw, gh), Image.LANCZOS), ((size - gw) // 2, (size - gh) // 2))
        canvas.save(folder / "ic_launcher_foreground.png")
        legacy = round(48 * d)
        src.resize((legacy, legacy), Image.LANCZOS).save(folder / "ic_launcher.png")
        src.resize((legacy, legacy), Image.LANCZOS).save(folder / "ic_launcher_round.png")
    print("icons written")


if __name__ == "__main__":
    main()
