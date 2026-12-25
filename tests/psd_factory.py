"""Archivos PSD y PSB sintéticos para las pruebas, escritos con psd-tools: capas, grupos, máscaras, ajustes, efectos y
texto. La imagen acoplada la calcula psd-tools con su propio compositor, así que sirve de referencia independiente del nuestro.
No sustituyen a archivos hechos en Photoshop."""
import io

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from psd_tools import PSDImage
from psd_tools.constants import BlendMode, Tag
from psd_tools.psd import adjustments as PA
from psd_tools.psd import descriptor as D
from psd_tools.psd.engine_data import EngineData
from psd_tools.psd.tagged_blocks import TypeToolObjectSetting

W, H = 480, 320
try:
    import scipy  # noqa: F401 - psd-tools la usa para curvas, tono y efectos; PhootFlow no la lleva
    SCIPY = True
except ImportError:
    SCIPY = False


def scene(w=W, h=H, seed=1):
    """Una «foto» suave de colores."""
    import cv2
    rng = np.random.default_rng(seed)
    a = cv2.resize(rng.uniform(20, 235, (5, 7, 3)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(a, 0, 255).astype(np.uint8)


def disc(w, h, color, soft=0.0):
    im = Image.new("RGBA", (w, h), tuple(color) + (0,))
    ImageDraw.Draw(im).ellipse((0, 0, w - 1, h - 1), fill=tuple(color) + (255,))
    a = np.asarray(im).copy()
    if soft:
        import cv2
        a[..., 3] = cv2.GaussianBlur(a[..., 3], (0, 0), soft)
    return a


def new(mode="RGB", size=(W, H), depth=8, big=False):
    p = PSDImage.new(mode, size, depth=depth, **({"version": 2} if big else {}))
    return p


def layer(p, a, name, x=0, y=0, opacity=255, blend=BlendMode.NORMAL, parent=None, mask=None, clip=False, visible=True, fill=None):
    l = (p if parent is None else parent).create_pixel_layer_from_array(a, name=name, top=y, left=x, opacity=opacity, blend_mode=blend)
    if mask is not None:
        m, mx, my = mask
        l.create_mask(Image.fromarray(m), top=my, left=mx)
    l.clipping = clip
    l.visible = visible
    if fill is not None:
        l.fill_opacity = fill
    return l


def adjust(p, tag, data, name, parent=None, **kw):
    """Capa de ajuste (una capa sin píxeles con el bloque de su ajuste)."""
    l = layer(p, np.zeros((1, 1, 4), np.uint8), name, parent=parent, **kw)
    _put(l, tag, data)
    r = l.low_level
    r.top = r.left = r.bottom = r.right = 0
    return l


def _put(l, tag, data):
    from psd_tools.psd.tagged_blocks import TaggedBlock
    l.tagged_blocks[tag] = TaggedBlock(key=tag, data=data)


def levels(floor=0, ceiling=255, gamma=1.0, out=(0, 255)):
    recs = [PA.LevelRecord(floor, ceiling, out[0], out[1], int(gamma * 100))]
    recs += [PA.LevelRecord(0, 255, 0, 255, 100) for _ in range(28)]
    return PA.Levels(items=recs, version=2, extra_version=3)


def curves(points):
    ex = PA.CurvesExtraMarker(version=4, items=[PA.CurvesExtraItem(0, [(b, a) for a, b in points])])
    return PA.Curves(is_map=False, version=1, count_map=1, data=[[(b, a) for a, b in points]], extra=ex)


def hue_sat(h, s, li):
    rng = [[(315, 345, 15, 45), (0, 0, 0)], [(15, 45, 75, 105), (0, 0, 0)], [(75, 105, 135, 165), (0, 0, 0)],
           [(135, 165, 195, 225), (0, 0, 0)], [(195, 225, 255, 285), (0, 0, 0)], [(255, 285, 315, 345), (0, 0, 0)]]
    return PA.HueSaturation(version=2, enable=0, colorization=(0, 25, 0), master=(h, s, li), items=rng)


def _color(c):
    return D.Descriptor(classID=b"RGBC", items={b"Rd  ": D.Double(float(c[0])), b"Grn ": D.Double(float(c[1])),
                                                b"Bl  ": D.Double(float(c[2]))}.items())


def _pc(v):
    from psd_tools.terminology import Unit
    return D.UnitFloat(value=float(v), unit=Unit.Percent)


def _px(v):
    from psd_tools.terminology import Unit
    return D.UnitFloat(value=float(v), unit=Unit.Pixels)


def effects(l, shadow=None, stroke=None, overlay=None, bevel=False):
    it = {b"Scl ": _pc(100), b"masterFXSwitch": D.Bool(True)}

    def base(mode):
        return {b"enab": D.Bool(True), b"present": D.Bool(True), b"showInDialog": D.Bool(True),
                b"Md  ": D.Enumerated(b"BlnM", mode), b"Opct": _pc(80)}
    if shadow:
        d = base(b"Mltp")
        d.update({b"Clr ": _color(shadow["color"]), b"uglg": D.Bool(False), b"lagl": D.UnitFloat(value=float(shadow["angle"]), unit=_angle()),
                  b"Dstn": _px(shadow["distance"]), b"Ckmt": _px(0), b"blur": _px(shadow["size"]), b"Nose": _pc(0),
                  b"AntA": D.Bool(False), b"layerConceals": D.Bool(True)})
        it[b"DrSh"] = D.Descriptor(classID=b"DrSh", items=d.items())
    if stroke:
        d = base(b"Nrml")
        d.update({b"Styl": D.Enumerated(b"FStl", stroke.get("where", b"OutF")), b"PntT": D.Enumerated(b"FrFl", b"SClr"), b"Opct": _pc(100),
                  b"Sz  ": _px(stroke["size"]), b"Clr ": _color(stroke["color"])})
        it[b"FrFX"] = D.Descriptor(classID=b"FrFX", items=d.items())
    if overlay:
        d = base(b"Nrml")
        d.update({b"Opct": _pc(100), b"Clr ": _color(overlay)})
        it[b"SoFi"] = D.Descriptor(classID=b"SoFi", items=d.items())
    if bevel:
        it[b"ebbl"] = D.Descriptor(classID=b"ebbl", items=base(b"Nrml").items())
    _put(l, Tag.OBJECT_BASED_EFFECTS_LAYER_INFO, D.DescriptorBlock2(classID=b"null", items=it.items()))


def _angle():
    from psd_tools.terminology import Unit
    return Unit.Angle


ENGINE = """<< /EngineDict << /Editor << /Text (%(text)s) >>
 /ParagraphRun << /DefaultRunData << /ParagraphSheet << /DefaultStyleSheet 0 /Properties << >> >> >>
  /RunArray [ << /ParagraphSheet << /DefaultStyleSheet 0 /Properties << /Justification %(just)d >> >> >> ]
  /RunLengthArray [ %(n)d ] /IsJoinable 1 >>
 /StyleRun << /DefaultRunData << /StyleSheet << /StyleSheetData << >> >> >>
  /RunArray [ << /StyleSheet << /StyleSheetData << /Font 0 /FontSize %(size).2f /FauxBold false /FauxItalic false
   /AutoLeading true /Tracking 0 /HorizontalScale 1.0 /VerticalScale 1.0 /Underline false /Strikethrough false
   /FillColor << /Type 1 /Values [ 1.0 %(r).4f %(g).4f %(b).4f ] >> /FillFlag true >> >> >> ]
  /RunLengthArray [ %(n)d ] /IsJoinable 2 >>
 /Rendered << /Version 1 /Shapes << /WritingDirection 0 /Children [ << /ShapeType 0 /Cookie << /Photoshop << /ShapeType 0 >> >> >> ] >> >> >>
 /ResourceDict << /FontSet [ << /Name (%(font)s) /Script 0 /FontType 0 /Synthetic 0 >> ]
  /StyleSheetSet [ << /Name (@N) /StyleSheetData << /Font 0 /FontSize 12.0 >> >> ]
  /ParagraphSheetSet [ << /Name (@N) /DefaultStyleSheet 0 /Properties << /Justification 0 >> >> ]
  /TheNormalStyleSheet 0 /TheNormalParagraphSheet 0 >> >>"""


def text(p, t, x, y, size, color=(255, 255, 255), font="ArialMT", file="arial.ttf", angle=0.0, scale=1.0, parent=None, **kw):
    """Capa de texto con su imagen (pintada con la misma fuente) en (x, y). `scale`: el texto mide `size`/`scale` puntos y la
    capa lo agranda, como cuando se escala con Transformar."""
    f = ImageFont.truetype(file, size)
    l0, t0, r0, b0 = ImageDraw.Draw(Image.new("L", (4, 4))).multiline_textbbox((0, 0), t, font=f, spacing=int(size * 0.2))
    im = Image.new("RGBA", (r0 - l0, b0 - t0), tuple(color) + (0,))
    ImageDraw.Draw(im).multiline_text((-l0, -t0), t, font=f, fill=tuple(color) + (255,), spacing=int(size * 0.2))
    im = im.crop(im.getbbox())                   # Photoshop guarda la caja justa de la tinta
    if angle:
        im = im.rotate(angle, expand=True)
    l = layer(p, np.asarray(im), t.split("\n")[0], x, y, parent=parent, **kw)
    body = t.replace("\n", "\r")
    raw = ENGINE % dict(text="@@", n=len(body) + 1, size=size / scale, just=0, font="##", r=color[0] / 255, g=color[1] / 255, b=color[2] / 255)
    raw = raw.encode("latin1")
    for mark, s in ((b"@N", "Normal RGB"), (b"@@", body + "\r"), (b"##", font)):
        e = b"\xfe\xff" + s.encode("utf-16-be")
        raw = raw.replace(mark, e.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)"))
    buf = io.BytesIO()
    EngineData.frombytes(raw).write(buf)
    items = {b"Txt ": D.String(body + "\x00"), b"EngineData": D.RawData(buf.getvalue())}
    c, s = np.cos(np.deg2rad(angle)) * scale, np.sin(np.deg2rad(angle)) * scale
    warp = {b"warpStyle": D.Enumerated(b"warpStyle", b"warpNone")}
    _put(l, Tag.TYPE_TOOL_OBJECT_SETTING, TypeToolObjectSetting(
        version=1, transform=(c, -s, s, c, float(x), float(y + size)), text_version=50,
        text_data=D.DescriptorBlock(classID=b"TxLr", items=items.items()), warp_version=1,
        warp=D.DescriptorBlock(classID=b"warp", items=warp.items()), left=0, top=0, right=0, bottom=0))
    return l


def save(p, path):
    """Escribe el archivo con su imagen acoplada, calculada por psd-tools ya con los ajustes y efectos reconocidos."""
    buf = io.BytesIO()
    p.save(buf)
    q = PSDImage.open(io.BytesIO(buf.getvalue()))
    q.mark_updated()
    q.save(path)
    return path
