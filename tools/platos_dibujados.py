"""Platos dibujados para las capturas de COMIDA: hamburguesa, patatas, ensalada, tarta y croquetas. Ninguna foto real.
Misma mesa y mismo plato (sitio y tamaño) que `tests/food_synth.py`, así su recorte simulado encaja. Salen como la foto de un móvil: algo oscuros,
con un tono verdoso, migas y una mancha, para que «Mejorar» tenga qué hacer."""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from tests.food_synth import CRUMB_NEAR, CRUMBS, H, PLATE, STAIN, W


def _blob(im, shape, color, shade=.35, blur=0.0, texture=0.0, seed=0) -> None:
    """Una pieza con volumen: `shape(draw)` la pinta en una máscara; luz de arriba a la izquierda y sombra al otro lado."""
    m = Image.new("L", im.size, 0)
    shape(ImageDraw.Draw(m))
    m = m.filter(ImageFilter.GaussianBlur(1.2 + blur))
    box = m.getbbox()
    if not box:
        return
    r = max(6, min(box[2] - box[0], box[3] - box[1]) // 5)
    pad = (max(0, box[0] - 3 * r), max(0, box[1] - 3 * r), min(im.width, box[2] + 3 * r), min(im.height, box[3] + 3 * r))
    m = m.crop(pad)
    soft = m.filter(ImageFilter.GaussianBlur(r))
    lit = ImageChops.offset(soft, -r // 2, -r // 2)
    dark = ImageChops.subtract(m, ImageChops.offset(soft, -r // 2, -r // 2))
    body = Image.new("RGB", m.size, color)
    body = Image.composite(Image.new("RGB", m.size, tuple(int(c * (1 - shade)) for c in color)), body, dark.point(lambda v: min(255, int(v * 1.6))))
    hi = ImageChops.subtract(m, ImageChops.offset(soft, r // 2, r // 2)).filter(ImageFilter.GaussianBlur(r / 3))
    body = Image.composite(Image.new("RGB", m.size, tuple(min(255, int(c + (255 - c) * .55)) for c in color)), body, hi.point(lambda v: int(v * .55)))
    if texture:
        n = Image.effect_noise(m.size, 60).filter(ImageFilter.GaussianBlur(1.4)).point(lambda v: max(0, min(255, int(128 + (v - 128) * 2 * texture))))
        body = ImageChops.overlay(body, Image.merge("RGB", (n, n, n)))
    del lit
    im.paste(body, pad[:2], m)


def _shadow(im, box, blur=26, alpha=120) -> None:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse(box, fill=alpha)
    im.paste((24, 14, 8), (0, 0), m.filter(ImageFilter.GaussianBlur(blur)))


def _table(rnd) -> Image.Image:
    im = Image.new("RGB", (W, H), (126, 84, 52))
    d = ImageDraw.Draw(im)
    for i in range(6):                                           # tablas
        y = i * H // 6
        k = rnd.uniform(.86, 1.12)
        d.rectangle((0, y, W, y + H // 6), fill=tuple(int(c * k) for c in (128, 86, 54)))
        for _ in range(26):
            yy, a = y + rnd.randint(4, H // 6 - 4), rnd.uniform(.8, .97)
            pts = [(x, yy + 5 * math.sin(x / 210 + i + a * 9)) for x in range(0, W + 40, 40)]
            d.line(pts, fill=tuple(int(c * k * a) for c in (128, 86, 54)), width=rnd.randint(1, 4))
        d.line((0, y, W, y), fill=(66, 42, 26), width=5)
    im = im.filter(ImageFilter.GaussianBlur(1.6))
    cx, cy, rx, ry = PLATE
    _shadow(im, (cx - rx + 10, cy - ry + 40, cx + rx + 40, cy + ry + 60), 34, 170)
    _blob(im, lambda q: q.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255), (232, 229, 222), .18)
    _blob(im, lambda q: q.ellipse((cx - rx * .74, cy - ry * .72, cx + rx * .74, cy + ry * .74), fill=255), (240, 238, 232), .1)
    return im


def _leaf(q, x, y, s, a) -> None:
    pts = [(x + s * (math.cos(t) * (1 + .16 * math.sin(6 * t))) * math.cos(a) - s * .55 * math.sin(t) * math.sin(a),
            y + s * (math.cos(t) * (1 + .16 * math.sin(6 * t))) * math.sin(a) * .7 + s * .55 * math.sin(t) * math.cos(a))
           for t in [i * math.tau / 40 for i in range(40)]]
    q.polygon(pts, fill=255)


def burger(im, r) -> None:
    _shadow(im, (560, 640, 1050, 830))
    for x in range(590, 1020, 46):
        _blob(im, lambda q, x=x: _leaf(q, x, 672 + r.randint(-8, 8), 48, r.uniform(-.5, .5)), (92, 158, 52), .4)
    _blob(im, lambda q: q.rounded_rectangle((590, 690, 1010, 790), 48, fill=255), (214, 146, 74), .35, texture=.12)
    _blob(im, lambda q: q.rounded_rectangle((575, 610, 1025, 700), 42, fill=255), (98, 54, 32), .45, texture=.5)
    _blob(im, lambda q: q.polygon([(570, 592), (1030, 592), (1000, 632), (900, 640), (850, 682), (800, 640), (660, 636), (620, 662)], fill=255), (246, 186, 48), .2)
    for x in (660, 800, 935):
        _blob(im, lambda q, x=x: q.ellipse((x - 72, 556, x + 72, 604), fill=255), (206, 52, 38), .3)
    for x in range(600, 1010, 52):
        _blob(im, lambda q, x=x: _leaf(q, x, 552 + r.randint(-6, 6), 44, r.uniform(-.4, .4)), (108, 176, 62), .4)
    _blob(im, lambda q: q.pieslice((580, 330, 1020, 750), 180, 360, fill=255), (212, 138, 62), .42, texture=.08)
    for _ in range(46):
        a, k = r.uniform(math.pi * 1.1, math.pi * 1.9), r.uniform(.2, .86)
        x, y = 800 + 212 * k * math.cos(a), 535 + 200 * k * math.sin(a)
        _blob(im, lambda q, x=x, y=y: q.ellipse((x - 8, y - 5, x + 8, y + 5), fill=255), (250, 232, 190), .3)


def fries(im, r) -> None:
    _shadow(im, (520, 560, 1090, 820))
    for i in range(74):
        x, y, a, s = 800 + r.gauss(0, 118), 640 - i * 2.3 + r.gauss(0, 26), r.uniform(-1.2, 1.2), r.uniform(80, 128)
        dx, dy = s * math.cos(a), s * math.sin(a) * .7
        _blob(im, lambda q, x=x, y=y, dx=dx, dy=dy: q.line((x - dx, y - dy, x + dx, y + dy), fill=255, width=27),
              r.choice(((238, 186, 74), (228, 166, 58), (244, 200, 96))), .34, texture=.1)
    _blob(im, lambda q: q.ellipse((1020, 690, 1190, 800), fill=255), (236, 236, 232), .3)
    _blob(im, lambda q: q.ellipse((1038, 702, 1172, 782), fill=255), (188, 30, 22), .3)


def salad(im, r) -> None:
    _shadow(im, (520, 520, 1090, 830))
    for i in range(52):
        a, k = r.uniform(0, math.tau), r.uniform(0, 1) ** .6
        x, y = 800 + 270 * k * math.cos(a), 640 + 150 * k * math.sin(a) - 40
        _blob(im, lambda q, x=x, y=y: _leaf(q, x, y, r.uniform(48, 78), r.uniform(0, 3)), r.choice(((86, 150, 48), (124, 182, 70), (62, 116, 40), (150, 196, 88), (118, 44, 66))), .45)
    for i in range(9):
        a = i * math.tau / 9 + r.uniform(-.2, .2)
        x, y = 800 + 170 * math.cos(a), 600 + 100 * math.sin(a)
        _blob(im, lambda q, x=x, y=y: q.ellipse((x - 38, y - 33, x + 38, y + 33), fill=255), (214, 42, 34), .4)
    for _ in range(11):
        x, y, s = 800 + r.gauss(0, 120), 600 + r.gauss(0, 58), r.randint(22, 32)
        _blob(im, lambda q, x=x, y=y, s=s: q.rounded_rectangle((x - s, y - s, x + s, y + s * .7), 7, fill=255), (248, 244, 232), .22)
    for _ in range(8):
        x, y = 800 + r.gauss(0, 130), 610 + r.gauss(0, 66)
        _blob(im, lambda q, x=x, y=y: q.ellipse((x - 21, y - 17, x + 21, y + 17), fill=255), (52, 40, 48), .3)


def cake(im, r) -> None:
    _shadow(im, (540, 600, 1100, 850))
    side = lambda y0, y1: [(560, 560 + y0), (980, 690 + y0), (980, 690 + y1), (560, 560 + y1)]      # noqa: E731
    for y0, y1, c, t in ((0, 26, (248, 238, 226), 0), (24, 70, (196, 122, 60), .3), (68, 88, (248, 238, 226), 0), (86, 132, (196, 122, 60), .3)):
        _blob(im, lambda q, y0=y0, y1=y1: q.polygon(side(y0, y1), fill=255), c, .16, texture=t)
    _blob(im, lambda q: q.polygon([(980, 690), (1060, 520), (1060, 650), (980, 822)], fill=255), (250, 240, 228), .25)
    _blob(im, lambda q: q.polygon([(560, 560), (980, 690), (1060, 520)], fill=255), (252, 244, 236), .12)
    for x, y, s in ((930, 560, 54), (850, 585, 42), (985, 610, 40)):
        _blob(im, lambda q, x=x, y=y, s=s: q.polygon([(x - s, y - s * .5), (x - s * .5, y - s * .9), (x + s * .5, y - s * .9), (x + s, y - s * .5), (x, y + s)], fill=255), (212, 30, 42), .4, blur=5)
        _blob(im, lambda q, x=x, y=y, s=s: _leaf(q, x, y - s * .86, s * .5, .2), (88, 150, 54), .4)
    for x in (600, 655, 700):
        _blob(im, lambda q, x=x: q.ellipse((x, 730 + (x - 600) // 3, x + 36, 758 + (x - 600) // 3), fill=255), (170, 24, 44), .3)


def croquettes(im, r) -> None:
    _shadow(im, (520, 560, 1090, 820))
    for x, y in ((610, 690), (760, 720), (910, 715), (1010, 660), (680, 610), (835, 625), (960, 580), (760, 530)):
        a = r.uniform(-.5, .5)
        dx, dy = 62 * math.cos(a), 62 * math.sin(a)

        def body(q, x=x, y=y, dx=dx, dy=dy):
            q.line((x - dx, y - dy, x + dx, y + dy), fill=255, width=84)
            for k in (-1, 1):
                q.ellipse((x + k * dx - 42, y + k * dy - 42, x + k * dx + 42, y + k * dy + 42), fill=255)
        _shadow(im, (x - 100, y - 8, x + 112, y + 66), 14, 120)
        _blob(im, body, r.choice(((206, 134, 56), (194, 120, 48), (216, 148, 66))), .45, texture=.55)
    for x, y in ((600, 560), (1040, 760), (880, 505)):
        _blob(im, lambda q, x=x, y=y: _leaf(q, x, y, 34, r.uniform(0, 3)), (84, 150, 56), .4)


DISHES = {"Hamburguesa": burger, "Patatas": fries, "Ensalada": salad, "Tarta": cake, "Croquetas": croquettes}


def dish(name: str, size=(1600, 1200), phone: bool = True) -> Image.Image:
    r = random.Random(name)
    im = _table(r)
    DISHES[name](im, r)
    for x, y in [*CRUMBS, CRUMB_NEAR]:
        _blob(im, lambda q, x=x, y=y: q.ellipse((x - 8, y - 6, x + 8, y + 6), fill=255), (150, 92, 36), .4)
    _blob(im, lambda q: q.ellipse((STAIN[0] - 22, STAIN[1] - 13, STAIN[0] + 22, STAIN[1] + 13), fill=255), (164, 34, 24), .2)
    if phone:
        im = Image.merge("RGB", [c.point(lambda v, k=k: min(255, int(v * k))) for c, k in zip(im.split(), (.70, .77, .66))])
    return im if size == im.size else im.resize(size, Image.LANCZOS)


if __name__ == "__main__":
    import sys
    for n in DISHES:
        dish(n).save(f"{sys.argv[1]}/{n}.jpg", quality=92)
