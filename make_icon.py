"""
Generate the Aksarium brand images: desktop icon, web/PWA icons and a logo lockup.

The mark: a hooded golden miniature standing on the table, a horseshoe magnet under the
tabletop, and field lines rising through it — the table's trick, drawn as a sigil.
The figure's silhouette is also the letter A: the dark face opening is the A's counter,
the red sash its crossbar, the gap between the feet its legs.

Run:  python make_icon.py
Writes:
  assets/aksarium_icon.ico       multi-size Windows icon (16…256, small sizes simplified)
  assets/aksarium_icon.png       512 px
  assets/aksarium_logo.png       icon + "AKSARIUM" wordmark banner
  app.ico, app_icon.png          same icon at the old paths (kept for compatibility)
  dashboard/static/icons/*.png   favicon, touch and PWA icons
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
UNITS = 512  # drawing coordinates

FELT_TOP = (40, 78, 63)
FELT_BOTTOM = (12, 25, 20)
FELT_INK = (14, 26, 21)
BRASS = (212, 169, 79)
BRASS_LIGHT = (244, 214, 140)
BRASS_DARK = (128, 98, 44)
GOLD_SHADE = (176, 132, 52)
PARCHMENT = (236, 227, 204)
EMBER = (224, 81, 58)
EMBER_DARK = (146, 44, 30)
ARCANE = (105, 198, 207)
STEEL = (222, 228, 232)
STEEL_SHADE = (150, 160, 168)
WOOD = (120, 84, 50)


def _font(names, size):
    for n in names:
        p = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", n)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


class Canvas:
    """Draw in 512-unit coordinates on a supersampled RGBA image."""

    def __init__(self, px):
        self.k = px / UNITS
        self.img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def p(self, x, y):
        return (x * self.k, y * self.k)

    def pts(self, seq):
        return [self.p(x, y) for x, y in seq]

    def box(self, x0, y0, x1, y1):
        return [x0 * self.k, y0 * self.k, x1 * self.k, y1 * self.k]

    def w(self, units):
        return max(1, round(units * self.k))

    def layer(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def merge(self, layer, blur=0):
        if blur:
            layer = layer.filter(ImageFilter.GaussianBlur(blur * self.k))
        self.img.alpha_composite(layer)


def vertical_gradient(size, top, bottom):
    col = Image.new("RGBA", (1, 256))
    for y in range(256):
        f = y / 255
        col.putpixel((0, y), tuple(round(top[i] + (bottom[i] - top[i]) * f) for i in range(3)) + (255,))
    return col.resize(size, Image.BILINEAR)


def draw_mark(px, detail=True, full_bleed=False):
    """Render the icon at px×px. detail=False drops fine lines for 16–32 px."""
    c = Canvas(px)
    k = c.k

    # --- tile -------------------------------------------------------------
    inset, radius = (0, 0) if full_bleed else (26, 108)
    tile_box = c.box(inset, inset, UNITS - inset, UNITS - inset)
    mask = Image.new("L", c.img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(tile_box, radius=radius * k, fill=255)
    tile = vertical_gradient(c.img.size, FELT_TOP, FELT_BOTTOM)
    c.img.paste(tile, (0, 0), mask)

    if detail:
        # faint battle grid above the table
        grid = c.layer()
        gd = ImageDraw.Draw(grid)
        for i in range(1, 11):
            x = i * 48
            gd.line([c.p(x, 0), c.p(x, 318)], fill=PARCHMENT + (16,), width=c.w(2))
        for j in range(1, 7):
            y = j * 48 - 10
            gd.line([c.p(0, y), c.p(UNITS, y)], fill=PARCHMENT + (16,), width=c.w(2))
        grid.putalpha(Image.composite(grid.getchannel("A"), Image.new("L", c.img.size, 0), mask))
        c.merge(grid)

    # soft light pooled on the table behind the figure
    pool = c.layer()
    ImageDraw.Draw(pool).ellipse(c.box(120, 180, 392, 360), fill=BRASS_LIGHT + (46,))
    c.merge(pool, blur=40)

    d = c.d

    # --- horseshoe magnet under the table ------------------------------------
    arm = 42 if detail else 50
    x0, x1 = 256 - 80, 256 + 80
    top, bottom = 350, 470
    r_out = 80
    under = c.layer()
    ud = ImageDraw.Draw(under)
    ud.ellipse(c.box(172, 334, 340, 372), fill=EMBER + (60,))
    c.merge(under, blur=14)
    d.arc(c.box(x0, bottom - 2 * r_out, x1, bottom), 0, 180, fill=EMBER, width=c.w(arm))
    d.rectangle(c.box(x0, top, x0 + arm, bottom - r_out + 1), fill=EMBER)
    d.rectangle(c.box(x1 - arm, top, x1, bottom - r_out + 1), fill=EMBER)
    if detail:
        # a thin highlight along the outer edge gives the bar some roundness
        d.arc(c.box(x0 + 6, bottom - 2 * r_out + 6, x1 - 6, bottom - 6), 20, 160, fill=(240, 120, 96), width=c.w(5))
    tip = 30 if detail else 34
    d.rectangle(c.box(x0, top, x0 + arm, top + tip), fill=STEEL)
    d.rectangle(c.box(x1 - arm, top, x1, top + tip), fill=STEEL)
    if detail:
        d.rectangle(c.box(x0 + arm - 9, top, x0 + arm, top + tip), fill=STEEL_SHADE)
        d.rectangle(c.box(x1 - arm, top, x1 - arm + 9, top + tip), fill=STEEL_SHADE)

    # --- the tabletop ----------------------------------------------------------
    t_top, t_bot = 318, 338 if detail else 342
    d.rectangle(c.box(46, t_top, 466, t_bot), fill=BRASS)
    d.rectangle(c.box(46, t_top, 466, t_top + 5), fill=BRASS_LIGHT)
    d.rectangle(c.box(46, t_bot - 4, 466, t_bot), fill=BRASS_DARK)

    # --- field lines rising through the table ----------------------------------
    if detail:
        field = c.layer()
        fd = ImageDraw.Draw(field)
        cx, cy = 256, 352
        for rx, ry, alpha, width in ((120, 108, 170, 7), (172, 158, 80, 6)):
            fd.arc(c.box(cx - rx, cy - ry, cx + rx, cy + ry), 180, 360, fill=ARCANE + (alpha,), width=c.w(width))
        c.merge(field)
        glow = c.layer()
        ImageDraw.Draw(glow).ellipse(c.box(150, 296, 362, 344), fill=ARCANE + (120,))
        c.merge(glow, blur=16)

    # --- the miniature: base -----------------------------------------------------
    d = c.d
    bx0, bx1 = 162, 350
    d.ellipse(c.box(bx0, 296, bx1, 322), fill=BRASS_DARK)
    d.rectangle(c.box(bx0, 298, bx1, 309), fill=BRASS_DARK)
    d.ellipse(c.box(bx0, 286, bx1, 312), fill=FELT_INK, outline=BRASS, width=c.w(4))

    # --- cloak: the letter A --------------------------------------------------------
    cloak = [(256, 98), (266, 101), (280, 118), (296, 150), (340, 300),
             (284, 300), (268, 256), (244, 256), (228, 300),
             (172, 300), (216, 150), (232, 118), (246, 101)]
    d.polygon(c.pts(cloak), fill=BRASS)
    # shade the left half (light comes from the upper right)
    left = [(256, 98), (246, 101), (232, 118), (216, 150), (172, 300), (228, 300), (244, 256), (256, 256)]
    d.polygon(c.pts(left), fill=GOLD_SHADE)
    if detail:
        d.line(c.pts([(262, 104), (278, 124), (292, 156), (330, 286)]), fill=BRASS_LIGHT, width=c.w(5))

    # face opening = the A's counter
    face = [(256, 148), (266, 158), (278, 204), (234, 204), (246, 158)]
    d.polygon(c.pts(face), fill=FELT_INK)
    if detail:
        for ex in (248, 264):
            glow = c.layer()
            ImageDraw.Draw(glow).ellipse(c.box(ex - 9, 176, ex + 9, 194), fill=EMBER + (200,))
            c.merge(glow, blur=5)
        d = c.d
        for ex in (248, 264):
            d.ellipse(c.box(ex - 3.5, 181.5, ex + 3.5, 188.5), fill=(255, 196, 150))

    # sash = the A's crossbar
    def cloak_half_width(y):
        return 40 + (y - 150) * (84 - 40) / (300 - 150)

    s0, s1 = 222, 240
    sash = [(256 - cloak_half_width(s0) - 3, s0), (256 + cloak_half_width(s0) + 3, s0),
            (256 + cloak_half_width(s1) + 3, s1), (256 - cloak_half_width(s1) - 3, s1)]
    d.polygon(c.pts(sash), fill=EMBER)
    if detail:
        d.polygon(c.pts([(sash[0][0], s1 - 5), (sash[1][0] + 1, s1 - 5), sash[2], sash[3]]), fill=EMBER_DARK)

    # --- staff with an arcane orb ----------------------------------------------------
    if detail:
        d.line(c.pts([(366, 132), (350, 300)]), fill=WOOD, width=c.w(10))
        orb = c.layer()
        ImageDraw.Draw(orb).ellipse(c.box(338, 94, 398, 154), fill=ARCANE + (170,))
        c.merge(orb, blur=12)
        d = c.d
        d.ellipse(c.box(354, 110, 382, 138), fill=ARCANE, outline=(220, 250, 252), width=c.w(3))
        d.ellipse(c.box(360, 115, 368, 123), fill=(240, 255, 255))

    # --- tile rim ---------------------------------------------------------------------
    if not full_bleed:
        rim = 3 if detail else 5
        c.d.rounded_rectangle(tile_box, radius=radius * k, outline=BRASS_DARK, width=c.w(rim))
    return c.img


def render(size, full_bleed=False):
    """Supersample, then downscale to size×size."""
    detail = size >= 40
    big = draw_mark(max(size * 4, 1024), detail=detail, full_bleed=full_bleed)
    return big.resize((size, size), Image.LANCZOS)


def logo_lockup(path):
    w, h = 1800, 560
    out = vertical_gradient((w, h), (24, 45, 37), (12, 24, 19))
    icon = render(420)
    out.alpha_composite(icon, (70, 70))
    d = ImageDraw.Draw(out)
    title = _font(["palab.ttf", "georgiab.ttf"], 176)
    sub = _font(["pala.ttf", "georgia.ttf"], 64)
    x, y = 560, 150
    for ch in "AKSARIUM":
        d.text((x, y), ch, font=title, fill=PARCHMENT)
        x += title.getlength(ch) + 22
    d.line([(566, 360), (x - 22, 360)], fill=BRASS, width=4)
    d.text((566, 382), "DM Table", font=sub, fill=BRASS)
    out.save(path)


def main():
    assets = os.path.join(HERE, "assets")
    web = os.path.join(HERE, "dashboard", "static", "icons")
    os.makedirs(assets, exist_ok=True)
    os.makedirs(web, exist_ok=True)

    ico_sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    frames = {s: render(s) for s in ico_sizes}
    for ico_path in (os.path.join(assets, "aksarium_icon.ico"), os.path.join(HERE, "app.ico")):
        frames[256].save(ico_path, format="ICO", sizes=[(s, s) for s in ico_sizes],
                         append_images=[frames[s] for s in ico_sizes if s != 256])

    big = render(512)
    big.save(os.path.join(assets, "aksarium_icon.png"))
    frames[256].save(os.path.join(HERE, "app_icon.png"))

    render(32).save(os.path.join(web, "favicon-32.png"))
    render(64).save(os.path.join(web, "icon-64.png"))
    render(192).save(os.path.join(web, "icon-192.png"))
    big.save(os.path.join(web, "icon-512.png"))
    render(180, full_bleed=True).convert("RGB").save(os.path.join(web, "apple-touch-icon.png"))

    logo_lockup(os.path.join(assets, "aksarium_logo.png"))
    print("Wrote assets/aksarium_icon.ico (+ app.ico), aksarium_icon.png, aksarium_logo.png and web icons")


if __name__ == "__main__":
    main()
