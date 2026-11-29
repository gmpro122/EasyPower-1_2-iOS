"""
Maakt alle iconen (PC + Android + installer) zonder externe afbeelding.
Draai vanuit de projectmap:   python tools/make_icons.py
Andere hoeken? Pas RADIUS aan. Ander symbool-formaat? Pas GLYPH aan.
"""
import base64
import io
import math
import os
import textwrap

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RADIUS = 0.24   # hoekafronding (0.5 = cirkel)
GLYPH = 0.46    # grootte van het aan/uit-symbool t.o.v. het icoon
PINK, PURPLE, CYAN = (245, 143, 180), (142, 124, 240), (91, 196, 232)
INDIGO = (46, 47, 107)


def gradient(size):
    """Roze -> paars -> cyaan, diagonaal (zelfde kleuren als de app-thema's)."""
    u = np.linspace(0, 1, size)[None, :]
    v = np.linspace(0, 1, size)[:, None]
    t = ((u + v) / 2)[..., None]
    a, b, c = (np.array(x, float) for x in (PINK, PURPLE, CYAN))
    lo = a + (b - a) * np.clip(t * 2, 0, 1)
    hi = b + (c - b) * np.clip((t - 0.5) * 2, 0, 1)
    return Image.fromarray(np.where(t < 0.5, lo, hi).astype("uint8"), "RGB").convert("RGBA")


def glyph(size, k, color=(255, 255, 255, 255)):
    """Het aan/uit-symbool (cirkel met opening boven + streepje), transparant, 4x supersampling."""
    ss = 4
    S = size * ss
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = S / 2
    r = S * k / 2
    cy = S / 2 + S * k * 0.06
    w = max(3, int(S * k * 0.15))
    d.arc((cx - r, cy - r, cx + r, cy + r), start=305, end=235, fill=color, width=w)
    rc = r - w / 2
    for ang in (305, 235):  # ronde uiteinden
        px, py = cx + rc * math.cos(math.radians(ang)), cy + rc * math.sin(math.radians(ang))
        d.ellipse((px - w / 2, py - w / 2, px + w / 2, py + w / 2), fill=color)
    y0, y1 = cy - r * 1.18, cy - r * 0.06
    d.line((cx, y0, cx, y1), fill=color, width=w)
    for y in (y0, y1):
        d.ellipse((cx - w / 2, y - w / 2, cx + w / 2, y + w / 2), fill=color)
    return im.resize((size, size), Image.LANCZOS)


def with_shadow(base, size, k):
    sh = glyph(size, k, INDIGO + (110,))
    sh = sh.filter(ImageFilter.GaussianBlur(size * 0.012))
    off = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    off.alpha_composite(sh, (0, int(size * 0.018)))
    base.alpha_composite(off)
    base.alpha_composite(glyph(size, k))
    return base


def rounded(img, size, radius=RADIUS):
    ss = 4
    big = img.resize((size * ss, size * ss), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size * ss - 1, size * ss - 1), radius=int(size * ss * radius), fill=255)
    big.putalpha(mask)
    return big.resize((size, size), Image.LANCZOS)


def icon(size):
    base = with_shadow(gradient(1024), 1024, GLYPH)
    return rounded(base, size)


def main():
    master = icon(512)
    master.save(os.path.join(ROOT, "assets", "icon_512_rounded.png"))

    pc = os.path.join(ROOT, "pc")
    os.makedirs(os.path.join(pc, "assets"), exist_ok=True)
    master.save(os.path.join(pc, "assets", "icon.ico"),
                sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    buf = io.BytesIO()
    icon(256).save(buf, "PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode()
    with open(os.path.join(pc, "icon_data.py"), "w") as f:
        f.write('"""Automatisch gemaakt door tools/make_icons.py - niet met de hand aanpassen."""\nICON_PNG_B64 = (\n')
        for line in textwrap.wrap(b64, 100):
            f.write(f'    "{line}"\n')
        f.write(")\n")

    res = os.path.join(ROOT, "android", "app", "src", "main", "res", "drawable-nodpi")
    os.makedirs(res, exist_ok=True)
    icon(192).save(os.path.join(res, "ic_logo.png"), optimize=True)
    fg = with_shadow(gradient(432), 432, 0.34).convert("RGB")  # adaptive icon: veilige zone = middelste 66%
    fg.save(os.path.join(res, "ic_launcher_foreground.png"), optimize=True)

    # installer-afbeeldingen (Inno Setup)
    inst = os.path.join(ROOT, "installer")
    os.makedirs(inst, exist_ok=True)
    large = gradient(314).crop((0, 0, 164, 314))
    large.alpha_composite(icon(120), (22, 24))
    large.convert("RGB").save(os.path.join(inst, "wizard_large.bmp"))
    small = Image.new("RGBA", (55, 55), (255, 255, 255, 255))
    small.alpha_composite(icon(55), (0, 0))
    small.convert("RGB").save(os.path.join(inst, "wizard_small.bmp"))
    print("Klaar: iconen gemaakt.")


if __name__ == "__main__":
    main()
