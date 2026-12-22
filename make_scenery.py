"""
Generate the built-in scenery objects (top-down art) for the battle map.

Each object is drawn for its footprint in grid squares at 128 px per square and saved as a
transparent PNG in media_library/scenery/. The dashboard places them snapped to the grid and
the projector shows them like any other map image.

Run:  python make_scenery.py
"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "media_library", "scenery")
PX = 128  # pixels per grid square
SS = 3    # supersampling


def canvas(w_sq, h_sq):
    img = Image.new("RGBA", (w_sq * PX * SS, h_sq * PX * SS), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def S(v):
    return v * SS


def shadow(img, blur=10, offset=(8, 10), alpha=110):
    """Soft drop shadow under whatever is drawn so objects sit on the map."""
    a = img.getchannel("A")
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: min(alpha, v)))
    sh = sh.filter(ImageFilter.GaussianBlur(S(blur)))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(sh, (S(offset[0]), S(offset[1])))
    out.alpha_composite(img)
    return out


def finish(img, name):
    img = shadow(img)
    w, h = img.size
    img = img.resize((w // SS, h // SS), Image.LANCZOS)
    img.save(os.path.join(OUT, name + ".png"))


def blob(d, cx, cy, r, fill, rng, bumps=9, jitter=0.18):
    """A soft, cloud-like shape: a disc with overlapping round lobes around its edge."""
    inner = r * (1 - jitter)
    d.ellipse([S(cx - inner), S(cy - inner), S(cx + inner), S(cy + inner)], fill=fill)
    phase = rng.random() * 6.28
    lobe = r * jitter * 2.2 + r * 0.18
    for i in range(bumps):
        a = phase + 2 * math.pi * i / bumps
        lr = lobe * rng.uniform(0.85, 1.15)
        x, y = cx + (r - lr) * math.cos(a), cy + (r - lr) * math.sin(a)
        d.ellipse([S(x - lr), S(y - lr), S(x + lr), S(y + lr)], fill=fill)


def tree(seed=1):
    rng = random.Random(seed)
    img, d = canvas(2, 2)
    c = PX
    blob(d, c, c, 112, (34, 84, 44, 255), rng, 10, 0.12)
    for _ in range(9):
        a, r = rng.random() * 6.28, rng.random() * 60
        blob(d, c + r * math.cos(a), c + r * math.sin(a), 38 + rng.random() * 18, (52, 112, 58, 255), rng, 7, 0.2)
    for _ in range(7):
        a, r = rng.random() * 6.28, rng.random() * 55
        blob(d, c - 14 + r * math.cos(a), c - 16 + r * math.sin(a), 18 + rng.random() * 12, (88, 150, 78, 255), rng, 6, 0.25)
    finish(img, "tree")


def bush(seed=4):
    rng = random.Random(seed)
    img, d = canvas(1, 1)
    c = PX / 2
    blob(d, c, c, 50, (40, 96, 48, 255), rng, 8, 0.2)
    for _ in range(5):
        a, r = rng.random() * 6.28, rng.random() * 22
        blob(d, c - 6 + r * math.cos(a), c - 6 + r * math.sin(a), 16, (84, 146, 72, 255), rng, 6, 0.25)
    for _ in range(4):
        x, y = c + rng.uniform(-28, 28), c + rng.uniform(-28, 28)
        d.ellipse([S(x - 4), S(y - 4), S(x + 4), S(y + 4)], fill=(196, 64, 72, 255))
    finish(img, "bush")


def rock(name="rock", sq=1, seed=7):
    rng = random.Random(seed)
    img, d = canvas(sq, sq)
    c, r = sq * PX / 2, sq * PX * 0.40
    pts = []
    for i in range(9):
        a = 2 * math.pi * i / 9 + rng.uniform(-0.2, 0.2)
        rr = r * rng.uniform(0.78, 1.05)
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    d.polygon([(S(x), S(y)) for x, y in pts], fill=(118, 118, 122, 255))
    # facets: light on the upper-left, dark on the lower-right
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        mid_a = math.atan2((y1 + y2) / 2 - c, (x1 + x2) / 2 - c)
        shade = int(118 + 55 * math.cos(mid_a + 2.3))
        d.polygon([(S(c - r * 0.12), S(c - r * 0.1)), (S(x1), S(y1)), (S(x2), S(y2))],
                  fill=(shade, shade, shade + 4, 255))
    d.polygon([(S(x), S(y)) for x, y in pts], outline=(62, 62, 66, 255), width=S(3))
    finish(img, name)


def house():
    img, d = canvas(4, 3)
    w, h = 4 * PX, 3 * PX
    m = 14
    # roof: two slopes meeting at a ridge along the long side
    d.rectangle([S(m), S(m), S(w - m), S(h / 2)], fill=(150, 62, 44, 255))
    d.rectangle([S(m), S(h / 2), S(w - m), S(h - m)], fill=(118, 46, 34, 255))
    for y in range(m + 18, h - m, 18):
        col = (126, 50, 36, 255) if y < h / 2 else (96, 36, 26, 255)
        d.line([S(m), S(y), S(w - m), S(y)], fill=col, width=S(2))
    for i, y in enumerate(range(m, h - m, 18)):
        off = 0 if i % 2 else 13
        for x in range(m + off, w - m, 26):
            col = (126, 50, 36, 255) if y < h / 2 else (96, 36, 26, 255)
            d.line([S(x), S(y), S(x), S(min(y + 18, h - m))], fill=col, width=S(2))
    d.line([S(m), S(h / 2), S(w - m), S(h / 2)], fill=(86, 32, 24, 255), width=S(7))
    d.rectangle([S(m), S(m), S(w - m), S(h - m)], outline=(70, 28, 20, 255), width=S(5))
    # chimney
    d.rectangle([S(w * 0.7), S(h * 0.2), S(w * 0.7 + 34), S(h * 0.2 + 34)], fill=(110, 104, 98, 255), outline=(60, 56, 52, 255), width=S(3))
    d.rectangle([S(w * 0.7 + 9), S(h * 0.2 + 9), S(w * 0.7 + 25), S(h * 0.2 + 25)], fill=(30, 26, 24, 255))
    finish(img, "house")


def tower():
    img, d = canvas(2, 2)
    c, r = PX, PX * 0.9
    d.ellipse([S(c - r), S(c - r), S(c + r), S(c + r)], fill=(96, 92, 100, 255), outline=(52, 50, 56, 255), width=S(5))
    # conical roof seen from above: slices
    for i in range(16):
        a0, a1 = 2 * math.pi * i / 16, 2 * math.pi * (i + 1) / 16
        shade = 70 + int(40 * (0.5 + 0.5 * math.cos((a0 + a1) / 2 + 2.3)))
        rr = r * 0.8
        d.polygon([(S(c), S(c)), (S(c + rr * math.cos(a0)), S(c + rr * math.sin(a0))),
                   (S(c + rr * math.cos(a1)), S(c + rr * math.sin(a1)))], fill=(shade + 40, shade - 10, shade - 20, 255))
    d.ellipse([S(c - 8), S(c - 8), S(c + 8), S(c + 8)], fill=(212, 169, 79, 255))
    finish(img, "tower")


def wall():
    img, d = canvas(4, 1)
    w, h = 4 * PX, PX
    y0, y1 = h * 0.28, h * 0.72
    d.rectangle([S(0), S(y0), S(w), S(y1)], fill=(112, 108, 104, 255))
    bh = (y1 - y0) / 2
    for row in range(2):
        yy = y0 + row * bh
        off = 0 if row % 2 else 22
        for x in range(-22 + off, int(w), 44):
            shade = 100 + (x * 7 + row * 13) % 28
            d.rectangle([S(max(0, x + 2)), S(yy + 2), S(min(w, x + 42)), S(yy + bh - 2)], fill=(shade, shade - 3, shade - 6, 255))
    d.rectangle([S(0), S(y0), S(w), S(y1)], outline=(58, 56, 54, 255), width=S(3))
    finish(img, "wall")


def door():
    img, d = canvas(1, 1)
    s = PX
    d.rectangle([S(6), S(s * 0.3), S(s - 6), S(s * 0.7)], fill=(112, 108, 104, 255))  # wall stub
    d.rectangle([S(18), S(s * 0.34), S(s - 18), S(s * 0.66)], fill=(128, 86, 48, 255), outline=(70, 44, 22, 255), width=S(3))
    for x in range(30, s - 18, 16):
        d.line([S(x), S(s * 0.34), S(x), S(s * 0.66)], fill=(96, 62, 32, 255), width=S(2))
    d.ellipse([S(s - 34), S(s / 2 - 5), S(s - 24), S(s / 2 + 5)], fill=(212, 169, 79, 255))
    finish(img, "door")


def pillar():
    img, d = canvas(1, 1)
    c = PX / 2
    d.ellipse([S(c - 46), S(c - 46), S(c + 46), S(c + 46)], fill=(170, 164, 150, 255), outline=(96, 92, 84, 255), width=S(4))
    d.ellipse([S(c - 34), S(c - 34), S(c + 34), S(c + 34)], outline=(132, 126, 114, 255), width=S(3))
    d.ellipse([S(c - 30), S(c - 34), S(c + 10), S(c)], fill=(196, 190, 176, 255))
    finish(img, "pillar")


def pond():
    rng = random.Random(3)
    img, d = canvas(3, 2)
    cx, cy = 1.5 * PX, PX
    pts = []
    for i in range(24):
        a = 2 * math.pi * i / 24
        pts.append((S(cx + 1.3 * PX * math.cos(a) * rng.uniform(0.86, 1.0)), S(cy + 0.82 * PX * math.sin(a) * rng.uniform(0.86, 1.0))))
    d.polygon(pts, fill=(112, 96, 64, 255))  # muddy bank
    inner = [(cx + (x / SS - cx) * 0.9, cy + (y / SS - cy) * 0.88) for x, y in pts]
    d.polygon([(S(x), S(y)) for x, y in inner], fill=(40, 92, 138, 255))
    deep = [(cx + (x - cx) * 0.6, cy + (y - cy) * 0.55) for x, y in inner]
    d.polygon([(S(x), S(y)) for x, y in deep], fill=(30, 72, 118, 255))
    for i in range(6):
        x, y = cx + rng.uniform(-90, 90), cy + rng.uniform(-40, 40)
        d.arc([S(x - 18), S(y - 5), S(x + 18), S(y + 5)], 200, 340, fill=(150, 196, 226, 255), width=S(2))
    finish(img, "pond")


def crate():
    img, d = canvas(1, 1)
    s, m = PX, 22
    d.rectangle([S(m), S(m), S(s - m), S(s - m)], fill=(164, 118, 66, 255), outline=(92, 60, 28, 255), width=S(5))
    d.rectangle([S(m + 8), S(m + 8), S(s - m - 8), S(s - m - 8)], outline=(122, 84, 42, 255), width=S(3))
    d.line([S(m + 8), S(m + 8), S(s - m - 8), S(s - m - 8)], fill=(110, 74, 36, 255), width=S(7))
    d.line([S(s - m - 8), S(m + 8), S(m + 8), S(s - m - 8)], fill=(110, 74, 36, 255), width=S(7))
    finish(img, "crate")


def barrel():
    img, d = canvas(1, 1)
    c = PX / 2
    d.ellipse([S(c - 40), S(c - 40), S(c + 40), S(c + 40)], fill=(136, 90, 48, 255), outline=(60, 50, 44, 255), width=S(6))
    d.ellipse([S(c - 28), S(c - 28), S(c + 28), S(c + 28)], outline=(84, 72, 64, 255), width=S(4))
    for i in range(6):
        a = math.pi * i / 6
        d.line([S(c - 28 * math.cos(a)), S(c - 28 * math.sin(a)), S(c + 28 * math.cos(a)), S(c + 28 * math.sin(a))], fill=(112, 72, 36, 255), width=S(2))
    finish(img, "barrel")


def table():
    img, d = canvas(2, 1)
    w, h = 2 * PX, PX
    d.rectangle([S(14), S(24), S(w - 14), S(h - 24)], fill=(150, 104, 58, 255), outline=(84, 54, 26, 255), width=S(4))
    for y in range(38, h - 24, 14):
        d.line([S(16), S(y), S(w - 16), S(y)], fill=(126, 86, 46, 255), width=S(2))
    d.ellipse([S(60), S(40), S(84), S(64)], fill=(222, 216, 200, 255))           # a plate
    d.rectangle([S(150), S(46), S(166), S(62)], fill=(200, 170, 90, 255))       # a mug
    finish(img, "table")


def chest():
    img, d = canvas(1, 1)
    s = PX
    d.rectangle([S(22), S(34), S(s - 22), S(s - 34)], fill=(122, 74, 36, 255), outline=(66, 38, 16, 255), width=S(4))
    for x in (40, s - 40):
        d.rectangle([S(x - 5), S(34), S(x + 5), S(s - 34)], fill=(212, 169, 79, 255))
    d.rectangle([S(s / 2 - 9), S(s / 2 - 12), S(s / 2 + 9), S(s / 2 + 8)], fill=(236, 200, 110, 255), outline=(120, 90, 30, 255), width=S(2))
    finish(img, "chest")


def campfire():
    img, d = canvas(1, 1)
    c = PX / 2
    for i in range(9):
        a = 2 * math.pi * i / 9
        x, y = c + 42 * math.cos(a), c + 42 * math.sin(a)
        d.ellipse([S(x - 10), S(y - 9), S(x + 10), S(y + 9)], fill=(120, 116, 110, 255), outline=(70, 68, 64, 255), width=S(2))
    for a in (0.5, 2.1, 3.7):
        d.line([S(c - 26 * math.cos(a)), S(c - 26 * math.sin(a)), S(c + 26 * math.cos(a)), S(c + 26 * math.sin(a))], fill=(96, 60, 30, 255), width=S(9))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([S(c - 30), S(c - 30), S(c + 30), S(c + 30)], fill=(255, 150, 40, 200))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(S(8))))
    d = ImageDraw.Draw(img)
    d.polygon([(S(c), S(c - 24)), (S(c + 15), S(c + 8)), (S(c), S(c + 16)), (S(c - 15), S(c + 8))], fill=(255, 120, 30, 255))
    d.polygon([(S(c), S(c - 12)), (S(c + 8), S(c + 8)), (S(c - 8), S(c + 8))], fill=(255, 220, 90, 255))
    finish(img, "campfire")


def stairs():
    img, d = canvas(2, 2)
    s, m = 2 * PX, 14
    d.rectangle([S(m), S(m), S(s - m), S(s - m)], fill=(128, 122, 114, 255), outline=(66, 62, 58, 255), width=S(4))
    steps = 8
    for i in range(steps):
        y = m + (s - 2 * m) * i / steps
        shade = 150 - i * 11
        d.rectangle([S(m + 3), S(y + 2), S(s - m - 3), S(y + (s - 2 * m) / steps)], fill=(shade, shade - 4, shade - 10, 255))
        d.line([S(m + 3), S(y + 2), S(s - m - 3), S(y + 2)], fill=(200, 194, 184, 255), width=S(2))
    finish(img, "stairs")


def fence():
    img, d = canvas(3, 1)
    w, h = 3 * PX, PX
    d.line([S(8), S(h / 2 - 8), S(w - 8), S(h / 2 - 8)], fill=(136, 96, 54, 255), width=S(6))
    d.line([S(8), S(h / 2 + 8), S(w - 8), S(h / 2 + 8)], fill=(136, 96, 54, 255), width=S(6))
    for x in range(14, int(w), 42):
        d.rectangle([S(x - 7), S(h / 2 - 16), S(x + 7), S(h / 2 + 16)], fill=(112, 76, 40, 255), outline=(70, 46, 22, 255), width=S(2))
    finish(img, "fence")


def tent():
    img, d = canvas(2, 2)
    c = PX
    d.polygon([(S(c), S(22)), (S(2 * PX - 22), S(c)), (S(c), S(2 * PX - 22)), (S(22), S(c))], fill=(186, 170, 128, 255), outline=(110, 96, 66, 255))
    d.polygon([(S(c), S(22)), (S(2 * PX - 22), S(c)), (S(c), S(c))], fill=(208, 192, 148, 255))
    d.polygon([(S(22), S(c)), (S(c), S(2 * PX - 22)), (S(c), S(c))], fill=(160, 144, 104, 255))
    d.line([S(c), S(22), S(c), S(2 * PX - 22)], fill=(110, 96, 66, 255), width=S(4))
    d.line([S(22), S(c), S(2 * PX - 22), S(c)], fill=(110, 96, 66, 255), width=S(3))
    finish(img, "tent")


def main():
    os.makedirs(OUT, exist_ok=True)
    tree(); bush(); rock(); rock("boulder", 2, 11); house(); tower(); wall(); door(); pillar()
    pond(); crate(); barrel(); table(); chest(); campfire(); stairs(); fence(); tent()
    print(f"Wrote {len(os.listdir(OUT))} scenery images to {OUT}")


if __name__ == "__main__":
    main()
