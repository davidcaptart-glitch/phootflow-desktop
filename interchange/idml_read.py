"""IDML (InDesign, y Affinity al exportar a IDML) → documento nuevo de FLOW, con su informe (D-431).

Solo biblioteca estándar: el IDML es un ZIP de XML documentado por Adobe (IDML File Format Specification). Lo que
llega editable: páginas y medidas (también páginas de otro tamaño), sangrado, márgenes y páginas enfrentadas,
maestras (una por página de la maestra: izquierda y derecha), marcos de texto enlazados como historias de FLOW,
estilos de párrafo y de carácter con su herencia, colores con nombre, fotos enlazadas que estén en la carpeta del
IDML o en su «Links», formas (rectángulo, elipse, línea, polígono y curvas), grupos, giro, opacidad, ocultos y
bloqueados, y el número de página automático de las maestras. Lo demás va al informe como cambiado o no se ha
podido: nada se pierde en silencio. El archivo original no se toca; quien llama guarda el documento nuevo.

Límites de FLOW que se notan: un marco de texto = una fuente (los tramos con otra fuente van con la del marco, el
nombre de la fuente se dice), una columna por marco, sin sangrías ni espacio entre párrafos, sin sombras ni efectos.
"""
from __future__ import annotations

import math
import os
import re

import flow_assets as FA
import flow_model as FM
import flow_text as FT
import graphics_engine as G
from interchange import report as R
from interchange import safe as S

EXT = ".idml"
NOT_TESTED = ("Probado con 39 IDML de proyectos libres (uno comparado con el PDF de InDesign); todavía no con "
              "archivos exportados por Affinity. Una fuente que no tengas instalada se ve con otra.")

_ALIGN = {"LeftAlign": "left", "CenterAlign": "center", "RightAlign": "right", "LeftJustified": "justify",
          "CenterJustified": "justify", "RightJustified": "justify", "FullyJustified": "justify",
          "ToBindingSide": "left", "AwayFromBindingSide": "right"}
_SHAPES = {"Rectangle", "Oval", "Polygon", "GraphicLine"}
_FRAMES = _SHAPES | {"TextFrame", "Group"}
_GRAPHICS = {"Image", "PDF", "EPS", "ImportedPage", "WMF", "PICT"}
_ROOT_P = "ParagraphStyle/$ID/[No paragraph style]"
_ROOT_C = "CharacterStyle/$ID/[No character style]"
_PAGE_NUM = b"<?ACE 18?>"
_ACE = re.compile(rb"<\?ACE \d+\?>")


# ------------------------------------------------------------------ geometría
def _mat(s: str | None) -> tuple:
    try:
        v = [float(x) for x in (s or "").split()]
        return tuple(v) if len(v) == 6 else (1, 0, 0, 1, 0, 0)
    except ValueError:
        return (1, 0, 0, 1, 0, 0)


def _mul(m: tuple, n: tuple) -> tuple:
    """m · n (primero n, luego m), matrices IDML «a b c d tx ty»."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)


def _inv(m: tuple) -> tuple:
    a, b, c, d, e, f = m
    det = a * d - b * c or 1e-12
    return (d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det)


def _ap(m: tuple, p) -> tuple:
    return (m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5])


def _pts(s: str | None) -> tuple:
    try:
        x, y = (float(v) for v in (s or "0 0").split()[:2])
        return (x, y)
    except ValueError:
        return (0.0, 0.0)


def _subpaths(el) -> list[dict]:
    """Subtrazados del objeto en sus coordenadas: [{closed, nodes: [{p, i, o}]}]."""
    out = []
    for gp in el.iter():
        if S.local_name(gp.tag) != "GeometryPathType":
            continue
        nodes = []
        for pp in gp.iter():
            if S.local_name(pp.tag) == "PathPointType":
                p = _pts(pp.get("Anchor"))
                nodes.append({"p": p, "i": _pts(pp.get("LeftDirection", pp.get("Anchor"))),
                              "o": _pts(pp.get("RightDirection", pp.get("Anchor")))})
        if nodes:
            out.append({"closed": gp.get("PathOpen", "false") != "true", "nodes": nodes})
    if not out and el.get("GeometricBounds"):           # objetos escritos con caja en lugar de trazado
        t, l, b, r = (float(v) for v in el.get("GeometricBounds").split()[:4])
        out.append({"closed": True, "nodes": [{"p": q, "i": q, "o": q} for q in ((l, t), (r, t), (r, b), (l, b))]})
    return out


def _is_rect(subs) -> bool:
    if len(subs) != 1 or len(subs[0]["nodes"]) != 4:
        return False
    ns = subs[0]["nodes"]
    if any(n["i"] != n["p"] or n["o"] != n["p"] for n in ns):
        return False
    xs = sorted({round(n["p"][0], 3) for n in ns})
    ys = sorted({round(n["p"][1], 3) for n in ns})
    return len(xs) == 2 and len(ys) == 2


# ------------------------------------------------------------------ colores
def _has_qt_app() -> bool:
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        return False
    return QGuiApplication.instance() is not None


def _first(root, name: str):
    """El primer elemento `name` con «Self» (el envoltorio idPkg:<name> tiene el mismo nombre local y no lo lleva)."""
    return next((e for e in root.iter() if S.local_name(e.tag) == name and e.get("Self")), None)


def _cmyk_hex(c, m, y, k) -> str:
    r, g, b = (round(255 * (1 - v / 100) * (1 - k / 100)) for v in (c, m, y))
    return f"#{r:02X}{g:02X}{b:02X}"


def _lab_hex(L, a, b) -> str:
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200

    def f(t):
        return t ** 3 if t ** 3 > 0.008856 else (t - 16 / 116) / 7.787
    X, Y, Z = 0.95047 * f(fx), 1.0 * f(fy), 1.08883 * f(fz)
    rgb = (3.2406 * X - 1.5372 * Y - 0.4986 * Z, -0.9689 * X + 1.8758 * Y + 0.0415 * Z,
           0.0557 * X - 0.2040 * Y + 1.0570 * Z)

    def g(v):
        v = max(0.0, min(1.0, v))
        return round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))
    return "#{:02X}{:02X}{:02X}".format(*(g(v) for v in rgb))


class _Colors:
    def __init__(self, root, rep: R.Report):
        self.hex: dict[str, str | None] = {"Swatch/None": None, "Color/Paper": "#FFFFFF", "Color/Black": "#000000",
                                           "Color/Registration": "#000000"}
        self.info: dict[str, dict] = {}
        self.rep = rep
        if root is None:
            return
        for el in root.iter():
            tag = S.local_name(el.tag)
            sid = el.get("Self", "")
            if tag == "Color":
                space = el.get("Space", "RGB")
                try:
                    v = [float(x) for x in el.get("ColorValue", "0 0 0").split()]
                except ValueError:
                    v = [0, 0, 0]
                if space == "CMYK" and len(v) >= 4:
                    h = _cmyk_hex(*v[:4])
                elif space == "LAB" and len(v) >= 3:
                    h = _lab_hex(*v[:3])
                elif len(v) >= 3:
                    h = "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, round(x))) for x in v[:3]))
                else:
                    continue
                if sid not in ("Color/Paper",):
                    self.hex[sid] = h
                self.info[sid] = {"name": el.get("Name") or sid.split("/", 1)[-1], "space": space, "value": v,
                                  "model": el.get("Model", "Process"), "hex": h}
            elif tag == "Tint":
                self.info[sid] = {"tint_of": el.get("BaseColor", ""), "tint": float(el.get("TintValue", 100) or 100)}
            elif tag == "Gradient":
                stops = [st.get("StopColor", "") for st in el if S.local_name(st.tag) == "GradientStop"]
                self.info[sid] = {"gradient": stops, "name": el.get("Name", "")}

    def get(self, ref: str | None, tint: float = -1, where: str = "") -> str | None:
        if not ref:
            return None
        if ref in self.hex:
            h = self.hex[ref]
        elif ref.startswith("Tint/") and ref in self.info:
            t = self.info[ref]
            h = self._tinted(self.get(t["tint_of"]), t["tint"])
        elif ref.startswith("Gradient/") and ref in self.info:
            stops = self.info[ref]["gradient"]
            h = self.get(stops[0]) if stops else None
            self.rep.changed("Degradados", "con el color de su primera parada (el degradado se puede rehacer en "
                                           "FLOW)", where=where)
        else:
            self.rep.changed("Colores sin definir", "en negro", where=where)
            h = "#000000"
        if h and tint is not None and 0 <= float(tint) < 100:
            h = self._tinted(h, float(tint))
        return h

    @staticmethod
    def _tinted(h: str | None, t: float) -> str | None:
        if not h:
            return h
        r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
        f = max(0.0, min(1.0, t / 100))
        return "#{:02X}{:02X}{:02X}".format(*(round(255 - (255 - v) * f) for v in (r, g, b)))


# ------------------------------------------------------------------ estilos
def _font_bits(style: str | None) -> tuple[bool | None, bool | None]:
    if not style:
        return None, None
    s = style.lower()
    bold = any(w in s for w in ("bold", "black", "heavy", "semibold", "demi", "negrita"))
    italic = any(w in s for w in ("italic", "oblique", "cursiva"))
    return bold, italic


def _props(el) -> dict:
    """Atributos de formato de un estilo o tramo (solo lo que trae)."""
    out = {}
    for k in ("PointSize", "Leading", "FillColor", "FillTint", "Justification", "FontStyle", "Capitalization",
              "Underline", "StrikeThru", "Tracking", "SpaceBefore", "SpaceAfter", "LeftIndent", "RightIndent",
              "FirstLineIndent", "DropCapLines", "BulletsAndNumberingListType", "Position", "AppliedLanguage"):
        if el.get(k) is not None:
            out[k] = el.get(k)
    for p in el:
        if S.local_name(p.tag) != "Properties":
            continue
        for q in p:
            n = S.local_name(q.tag)
            if n == "AppliedFont" and q.text:
                out["AppliedFont"] = q.text.strip()
            elif n == "BasedOn" and q.text:
                out["BasedOn"] = q.text.strip()
            elif n == "Leading" and q.text:
                out.setdefault("Leading", q.text.strip())
    return out


class _Styles:
    def __init__(self, root):
        self.para: dict[str, dict] = {}
        self.char: dict[str, dict] = {}
        self.names: dict[str, str] = {}
        if root is None:
            return
        for el in root.iter():
            tag = S.local_name(el.tag)
            if tag in ("ParagraphStyle", "CharacterStyle"):
                sid = el.get("Self", "")
                (self.para if tag == "ParagraphStyle" else self.char)[sid] = _props(el)
                self.names[sid] = el.get("Name") or sid.split("/")[-1]

    def resolved(self, sid: str, kind: str = "para") -> dict:
        table = self.para if kind == "para" else self.char
        chain, seen = [], set()
        s = sid
        while s and s in table and s not in seen:
            seen.add(s)
            chain.append(table[s])
            s = table[s].get("BasedOn", "")
        out = {}
        for p in reversed(chain):
            out.update({k: v for k, v in p.items() if k != "BasedOn"})
        return out


# ------------------------------------------------------------------ lector
class _Reader:
    def __init__(self, path: str, fonts: set | None, rep: R.Report):
        self.path, self.folder = path, os.path.dirname(os.path.abspath(path))
        self.fonts = {f.lower() for f in fonts} if fonts is not None else None
        self.rep = rep
        self.z = S.SafeZip(path)
        self.used_fonts: dict[str, int] = {}

    def xml(self, name: str):
        data = self.z.read(name)
        if name.startswith(("Stories/", "MasterSpreads/")):
            n = data.count(_PAGE_NUM)
            if n:
                data = data.replace(_PAGE_NUM, b"{pagina}")
                self.n_pagenum = getattr(self, "n_pagenum", 0) + n
            other = _ACE.findall(data)
            if other:
                self.rep.changed("Caracteres especiales de InDesign", "quitados (número de la página siguiente, "
                                 "sección, tabuladores especiales…)", n=len(other))
                data = _ACE.sub(b"", data)
        return S.parse_xml(data, name)

    def maybe(self, name: str):
        return self.xml(name) if self.z.has(name) else None

    # -------------------------------------------------- documento
    def read(self) -> dict:
        if not self.z.has("designmap.xml"):
            raise S.UnsafeFile("no es un IDML: falta designmap.xml")
        mt = self.z.read("mimetype").strip() if self.z.has("mimetype") else b""
        if mt and mt != b"application/vnd.adobe.indesign-idml-package":
            raise S.UnsafeFile("no es un IDML (tipo de archivo distinto)")
        dm = self.xml("designmap.xml")
        src = {}
        for el in dm:
            n = S.local_name(el.tag)
            if el.get("src"):
                src.setdefault(n, []).append(el.get("src"))
        self.layers = {el.get("Self"): el for el in dm if S.local_name(el.tag) == "Layer"}
        if len(self.layers) > 1:
            self.rep.changed("Capas", "FLOW no tiene capas: todo va en el orden de cada página",
                             n=len(self.layers))
        prefs = self.maybe(next((s for s in src.get("Preferences", [])), "Resources/Preferences.xml"))
        dp = next((e for e in prefs.iter() if S.local_name(e.tag) == "DocumentPreference"), None) \
            if prefs is not None else None
        mp = next((e for e in prefs.iter() if S.local_name(e.tag) == "MarginPreference"), None) \
            if prefs is not None else None
        pw = float(dp.get("PageWidth", 612)) if dp is not None else 612.0
        ph = float(dp.get("PageHeight", 792)) if dp is not None else 792.0
        self.colors = _Colors(self.maybe(next(iter(src.get("Graphic", [])), "Resources/Graphic.xml")), self.rep)
        self.styles = _Styles(self.maybe(next(iter(src.get("Styles", [])), "Resources/Styles.xml")))
        self.font_status = {}
        fx = self.maybe(next(iter(src.get("Fonts", [])), "Resources/Fonts.xml"))
        if fx is not None:
            for f in fx.iter():
                if S.local_name(f.tag) == "Font":
                    self.font_status[f.get("FontFamily", "")] = f.get("Status", "")

        name = os.path.splitext(os.path.basename(self.path))[0]
        doc = FM.new_document(name, FM.MULTIPAGE, w=round(pw * 25.4 / 72, 3), h=round(ph * 25.4 / 72, 3),
                              unit="mm", pages=1)
        self.doc = doc
        self.k = doc["dpi"] / 72.0                     # puntos → px del documento
        doc["masters"] = []
        lay = doc["layout"]
        lay["spreads"] = bool(dp is not None and dp.get("FacingPages", "true") == "true")
        if dp is not None:
            bl = [float(dp.get(f"DocumentBleed{s}Offset", 0) or 0) for s in ("Top", "Bottom", "InsideOrLeft", "OutsideOrRight")]
            lay["bleed"] = round(max(bl) * self.k, 2)
            if len({round(v, 2) for v in bl}) > 1:
                self.rep.changed("Sangrado", "distinto por lados: se usa el mayor en todos", where=f"{max(bl):g} pt")
        if mp is not None:
            self._margins(mp)
        st = FT.styles(doc)
        st["para"], st["char"] = [], []         # solo los del IDML (los de partida de FLOW se llaman igual)
        self._make_styles()

        self.masters_by_self: dict[str, list[str]] = {}
        self.frames: list[dict] = []
        self.page_size = (pw, ph)
        for s_ in src.get("MasterSpread", []):
            self._master_spread(self.xml(s_))
        doc["pages"] = []
        first = True
        for s_ in src.get("Spread", []):
            self._spread(self.xml(s_), first)
            first = False
        if not doc["pages"]:
            FM.add_page(doc)
        for i, pg in enumerate(doc["pages"]):           # maestra de su lado
            mids = self.masters_by_self.get(pg.pop("_idml_master", "") or "", [])
            if mids:
                pg["master"] = mids[0] if (len(mids) == 1 or FM.is_left(doc, i)) else mids[-1]
            else:
                pg["master"] = None
        self.stories_xml = {}
        for s_ in src.get("Story", []):
            st = self.xml(s_)
            story = _first(st, "Story")
            if story is not None:
                self.stories_xml[story.get("Self")] = story
        self._build_stories()
        if _has_qt_app():           # aplicar estilos y repartir el texto miden con Qt: sin aplicación, al abrirlo
            try:
                FT.apply_styles(doc)
            except Exception as e:  # noqa: BLE001 — el maquetado no debe impedir abrir el documento
                self.rep.failed("Repartir el texto por los marcos", str(e)[:80])
        self._fonts_report()
        if getattr(self, "n_pagenum", 0):
            self.rep.kept("Número de página automático", self.n_pagenum)
        doc["interchange"] = {"from": "idml", "source": os.path.basename(self.path),
                              "colors": {k: v for k, v in self.colors.info.items() if "hex" in v}}
        doc["styles"].setdefault("colors", [])
        for v in self.colors.info.values():
            if v.get("hex") and v["hex"] not in doc["styles"]["colors"]:
                doc["styles"]["colors"].append(v["hex"])
        named = [v for k, v in self.colors.info.items() if "hex" in v and k not in ("Color/Black", "Color/Paper",
                                                                                     "Color/Registration")]
        if named:
            self.rep.kept("Colores con nombre", len(named))
            cm = sum(1 for v in named if v["space"] == "CMYK")
            if cm:
                self.rep.changed("Colores CMYK", "se ven en RGB; sus valores CMYK se guardan en el documento",
                                 n=cm)
            spots = sum(1 for v in named if v.get("model") == "Spot")
            if spots:
                self.rep.changed("Tintas planas", "como colores normales (la tinta plana se marca al exportar)",
                                 n=spots)
        self.rep.kept("Páginas", len(doc["pages"]), how=f"{pw * 25.4 / 72:.1f} × {ph * 25.4 / 72:.1f} mm")
        self.rep.note(NOT_TESTED)
        return doc

    def _margins(self, mp, page: dict | None = None):
        lay = self.doc["layout"]
        m = [float(mp.get(s, 0) or 0) * self.k for s in ("Top", "Right", "Bottom", "Left")]
        if page is None:
            lay["margins"] = [round(v, 2) for v in m]
            cols = int(float(mp.get("ColumnCount", 1) or 1))
            lay["columns"] = max(1, cols)
            lay["gutter"] = round(float(mp.get("ColumnGutter", 12) or 12) * self.k, 2)

    def _make_styles(self):
        doc, st = self.doc, self.styles
        self.pmap, self.cmap = {}, {}
        root = FT.new_para_style(doc, "[Sin estilo de párrafo]", **self._para_props(st.resolved(_ROOT_P)))
        self.pmap[_ROOT_P] = root["id"]
        for sid in st.para:
            if sid == _ROOT_P:
                continue
            p = st.resolved(sid)
            props = self._para_props(p)
            s = FT.new_para_style(doc, st.names.get(sid, sid), **props)
            self.pmap[sid] = s["id"]
        for sid, s in zip(list(self.pmap), [FT.para_style(doc, v) for v in self.pmap.values()]):
            base = st.para.get(sid, {}).get("BasedOn", "")   # el estilo raíz puede no venir en Styles.xml
            if base in self.pmap:
                s["based_on"] = self.pmap[base]
        for sid in st.char:
            if sid == _ROOT_C:
                continue
            c = st.char[sid]
            b, i = _font_bits(c.get("FontStyle"))
            props = {}
            if b is not None:
                props["b"], props["i"] = b, i
            if c.get("FillColor"):
                props["color"] = self.colors.get(c["FillColor"], float(c.get("FillTint", -1) or -1)) or "#000000"
            if c.get("Underline") == "true":
                props["u"] = True
            if c.get("StrikeThru") == "true":
                props["s"] = True
            self.cmap[sid] = FT.new_char_style(doc, st.names.get(sid, sid), **props)["id"]
        n_p, n_c = len(self.pmap) - 1, len(self.cmap)
        if n_p:
            self.rep.kept("Estilos de párrafo", n_p)
        if n_c:
            self.rep.kept("Estilos de carácter", n_c)
        extra = sum(1 for sid in st.para if sid != _ROOT_P and any(
            float(st.para[sid].get(k, 0) or 0) for k in ("SpaceBefore", "SpaceAfter", "LeftIndent", "RightIndent",
                                                          "FirstLineIndent")))
        if extra:
            self.rep.changed("Sangrías y espacio entre párrafos", "FLOW no los tiene todavía: el texto va sin ellos",
                             n=extra)

    def _para_props(self, p: dict) -> dict:
        out = {}
        font = p.get("AppliedFont")
        if font:
            out["font"] = font.split("\t")[0]
            self.used_fonts[out["font"]] = self.used_fonts.get(out["font"], 0) + 1
        size = float(p.get("PointSize", 12) or 12)
        out["size"] = round(size * self.k, 1)
        b, i = _font_bits(p.get("FontStyle"))
        if b is not None:
            out["bold"], out["italic"] = b, i
        if p.get("FillColor"):
            out["color"] = self.colors.get(p["FillColor"], float(p.get("FillTint", -1) or -1)) or "#000000"
        out["align"] = _ALIGN.get(p.get("Justification", "LeftAlign"), "left")
        lead = p.get("Leading", "Auto")
        try:
            out["line"] = round(float(lead) / size, 3) if lead not in ("Auto", "") else 1.2
        except ValueError:
            out["line"] = 1.2
        if p.get("Capitalization") == "AllCaps":
            out["upper"] = True
        lt = p.get("BulletsAndNumberingListType")
        if lt == "BulletList":
            out["list"] = "bullet"
        elif lt == "NumberedList":
            out["list"] = "number"
        return out

    # -------------------------------------------------- pliegos
    def _page_boxes(self, spread):
        out = []
        for pg in spread:
            if S.local_name(pg.tag) != "Page":
                continue
            try:
                t, l, b, r = (float(v) for v in pg.get("GeometricBounds", "0 0 792 612").split()[:4])
            except ValueError:
                t, l, b, r = 0, 0, *reversed(self.page_size)
            m = _mat(pg.get("ItemTransform"))
            out.append({"el": pg, "m": m, "inv": _inv(m), "box": (l, t, r, b)})
        return out

    def _master_spread(self, root):
        spread = _first(root, "MasterSpread")
        if spread is None:
            return
        pages = self._page_boxes(spread)
        base = (spread.get("NamePrefix", "") + "-" + spread.get("BaseName", "Maestra")).strip("-")
        mids = []
        for k, pb in enumerate(pages):
            side = "" if len(pages) == 1 else (" · izquierda" if k == 0 else " · derecha")
            m = FM.add_master(self.doc, base + side)
            pb["target"] = m["elements"]
            mids.append(m["id"])
        self.masters_by_self[spread.get("Self", "")] = mids
        if spread.get("AppliedMaster") not in (None, "", "n"):
            self.rep.changed("Maestras basadas en otra", "llevan solo lo suyo", where=base)
        self._items(spread, pages, (1, 0, 0, 1, 0, 0), master=True, group=None)
        self.rep.kept("Maestras", 1, where=base)

    def _spread(self, root, first: bool):
        spread = _first(root, "Spread")
        if spread is None:
            return
        pages = self._page_boxes(spread)
        doc = self.doc
        if first and doc["layout"]["spreads"]:
            doc["layout"]["first_right"] = len(pages) == 1
        for pb in pages:
            pg_el = pb["el"]
            i = FM.add_page(doc, master_id=None)
            pg = doc["pages"][i]
            pg["_idml_master"] = pg_el.get("AppliedMaster", "")
            l, t, r, b = pb["box"]
            w, h = r - l, b - t
            if abs(w - self.page_size[0]) > 0.01 or abs(h - self.page_size[1]) > 0.01:
                pg["w"], pg["h"] = round(w * self.k, 2), round(h * self.k, 2)
                self.rep.kept("Páginas de otro tamaño", where=f"página {i + 1}: {w:g} × {h:g} pt")
            pb["target"] = pg["elements"]
            pb["index"] = i
        self._items(spread, pages, (1, 0, 0, 1, 0, 0), master=False, group=None)

    def _page_of(self, pages, cx, cy):
        best, bd = None, None
        for pb in pages:
            px, py = _ap(pb["inv"], (cx, cy))
            l, t, r, b = pb["box"]
            d = max(l - px, px - r, t - py, py - b, 0)
            if bd is None or d < bd:
                best, bd = pb, d
        return best, bd

    def _items(self, parent, pages, m, master: bool, group):
        for el in parent:
            tag = S.local_name(el.tag)
            if tag in ("Page", "Properties", "FlattenerPreference", "TextWrapPreference", "InCopyExportOption"):
                continue
            if tag not in _FRAMES:
                if tag in ("Button", "MultiStateObject", "FormField", "TextBox", "CheckBox", "RadioButton",
                           "ListBox", "ComboBox", "SignatureField", "EPSText", "MediaItem", "Sound", "Movie"):
                    self.rep.failed("Objetos interactivos o de medios", tag)
                continue
            try:
                self._item(el, tag, pages, m, master, group)
            except (ValueError, ZeroDivisionError) as e:
                self.rep.failed("Objetos dañados", f"{tag}: {e}"[:80])

    def _item(self, el, tag, pages, parent_m, master, group):
        m = _mul(parent_m, _mat(el.get("ItemTransform")))
        if tag == "Group":
            if group:
                self.rep.changed("Grupos dentro de grupos", "quedan en un solo grupo")
            gid = group or G.new_id()
            self._items(el, pages, m, master, gid)
            return
        subs = _subpaths(el)
        if not subs:
            self.rep.failed("Objetos sin forma", tag)
            return
        loc = [n["p"] for s_ in subs for n in s_["nodes"]]
        lx0, ly0 = min(p[0] for p in loc), min(p[1] for p in loc)
        lx1, ly1 = max(p[0] for p in loc), max(p[1] for p in loc)
        c_sp = _ap(m, ((lx0 + lx1) / 2, (ly0 + ly1) / 2))
        pb, dist = self._page_of(pages, *c_sp)
        if pb is None:
            return
        where = (f"maestra" if master else f"página {pb.get('index', 0) + 1}")
        if dist and dist > 1:
            self.rep.changed("Objetos en la mesa de montaje", "van a la página más cercana, fuera de su área",
                             where=where)
        pm = _mul(pb["inv"], m)                     # objeto → página (pt)
        l, t = pb["box"][0], pb["box"][1]
        to_px = (self.k, 0, 0, self.k, -l * self.k, -t * self.k)
        pmp = _mul(to_px, pm)                       # objeto → página (px)
        a, b, c, d = pmp[:4]
        rot = math.degrees(math.atan2(b, a))
        sx, sy = math.hypot(a, b), math.hypot(c, d)
        skew = abs(a * c + b * d) > 1e-6 * max(1.0, sx * sy) or (a * d - b * c) < 0
        cx, cy = _ap(pmp, ((lx0 + lx1) / 2, (ly0 + ly1) / 2))
        w, h = (lx1 - lx0) * sx, (ly1 - ly0) * sy
        box = (cx - w / 2, cy - h / 2, w, h)
        common = {}
        if el.get("Visible") == "false" or self._layer_hidden(el):
            common["hidden"] = True
        if el.get("Locked") == "true":
            common["locked"] = True
        op = self._opacity(el, where)
        if op < 1:
            common["opacity"] = op
        if group:
            common["group"] = group
        if el.get("Name") and not el.get("Name", "").startswith("$ID/"):
            common["name"] = el.get("Name")
        if skew:
            self.rep.changed("Objetos sesgados o reflejados", "sin el sesgo ni el reflejo", where=where)
        target = pb["target"]
        fill = self.colors.get(el.get("FillColor"), float(el.get("FillTint", -1) or -1), where)
        stroke = self.colors.get(el.get("StrokeColor"), float(el.get("StrokeTint", -1) or -1), where)
        sw = float(el.get("StrokeWeight", 1) or 0) * self.k * (sx + sy) / 2 if stroke else 0.0
        if tag == "TextFrame":
            if fill or (stroke and sw):             # el fondo y el borde del marco, detrás del texto
                e = G.base_el("shape", *box, shape="rect", fill=fill or "#00000000", stroke=stroke or "#00000000",
                              stroke_w=round(sw, 2))
                e["rot"] = round(rot, 3)
                e.update({k: v for k, v in common.items() if k != "name"})
                target.append(e)
                self.rep.kept("Fondo y borde de los marcos de texto", where=where)
            self._text_frame(el, pb, box, rot, common, master, target, where)
            return
        graphic = next((g for g in el if S.local_name(g.tag) in _GRAPHICS), None)
        if graphic is not None:
            self._image(el, graphic, tag, subs, box, rot, common, target, where)
            return
        if tag == "TextFrame" or (tag in ("Rectangle", "Oval") and _is_rect(subs) or tag == "Oval"):
            kind = "ellipse" if tag == "Oval" else "rect"
            radius = 0.0
            if tag == "Rectangle":
                try:
                    radius = float(el.get("TopLeftCornerRadius", 0) or 0) * self.k \
                        if el.get("TopLeftCornerOption", "None") not in ("None", "") else 0.0
                except ValueError:
                    radius = 0.0
            e = G.base_el("shape", *box, shape=kind, fill=fill or "#00000000", stroke=stroke or "#00000000",
                          stroke_w=round(sw, 2), radius=round(radius, 2))
            e["rot"] = round(rot, 3)
            e.update(common)
            target.append(e)
            self.rep.kept("Formas", where=where)
            self._inside(el, pages, m, master, group, where)
            return
        # polígono, línea o curva: el trazado entero pasado a la página (con el giro dentro)
        px_subs = [{"closed": s_["closed"], "nodes": [{k_: list(_ap(pmp, n[k_])) for k_ in "pio"}
                                                      for n in s_["nodes"]]} for s_ in subs]
        if tag == "GraphicLine":
            for s_ in px_subs:
                s_["closed"] = False
        e = G.path_el(self.doc, px_subs, fill=fill or "#00000000", stroke=stroke or "#00000000", stroke_w=round(sw, 2))
        if e is None:
            self.rep.failed("Trazados vacíos", where=where)
            return
        sp = e["paths"][0]
        if fill and tag != "GraphicLine":       # InDesign rellena también los trazados abiertos (como si se cerraran)
            sp["fill"] = fill
        if not stroke:                          # sin trazo: nada de la línea fina que pone `path_el` a los abiertos
            sp["stroke_w"] = 0.0
        e.update(common)
        target.append(e)
        self.rep.kept("Líneas y trazados", where=where)
        self._inside(el, pages, m, master, group, where)

    def _inside(self, el, pages, m, master, group, where):
        """Lo pegado dentro de un marco (Pegar dentro): se trae, sin recortarlo al marco."""
        kids = [c for c in el if S.local_name(c.tag) in _FRAMES]
        if kids:
            self.rep.changed("Objetos pegados dentro de un marco", "sin recortar al marco", where=where)
            self._items(el, pages, m, master, group)

    def _layer_hidden(self, el) -> bool:
        ly = self.layers.get(el.get("ItemLayer", ""))
        return ly is not None and ly.get("Visible") == "false"

    def _opacity(self, el, where) -> float:
        op = 1.0
        for s_ in el.iter():
            n = S.local_name(s_.tag)
            if n == "BlendingSetting" and s_.get("Opacity"):
                try:
                    op = float(s_.get("Opacity")) / 100
                except ValueError:
                    pass
                if s_.get("BlendMode", "Normal") != "Normal":
                    self.rep.changed("Modos de fusión", "en normal", where=where)
            elif n in ("DropShadowSetting", "InnerShadowSetting", "OuterGlowSetting", "InnerGlowSetting",
                       "BevelAndEmbossSetting", "SatinSetting", "FeatherSetting", "DirectionalFeatherSetting",
                       "GradientFeatherSetting") and s_.get("Mode", s_.get("Applied", "None")) not in ("None", "false"):
                self.rep.failed("Sombras y efectos", n.replace("Setting", ""), where=where)
        return max(0.0, min(1.0, op))

    def _image(self, el, graphic, tag, subs, box, rot, common, target, where):
        link = next((k for k in graphic.iter() if S.local_name(k.tag) == "Link"), None)
        uri = link.get("LinkResourceURI", "") if link is not None else ""
        path, why = S.resolve_link(uri, self.folder)
        e = G.base_el("image", *box, path="", zoom=1.0, fx=0.5, fy=0.5, radius=0.0, bw=False)
        e["rot"] = round(rot, 3)
        e.update(common)
        name = os.path.basename(uri.replace("\\", "/")) if uri else ""
        if path:
            rec = FA.asset_record(path, "file")
            FA.place(self.doc, rec)
            e.update(asset=rec["id"], path=rec["path"], name=e.get("name") or rec.get("name", ""))
            self.rep.kept("Fotos enlazadas", where=where)
            self.rep.changed("Encuadre de las fotos", "centrado y rellenando el marco (se reajusta con doble "
                                                      "clic)", where=where)
        else:
            e["name"] = e.get("name") or name
            self.rep.failed("Fotos que no están", why + " — queda el marco vacío", where=where)
        if tag == "Oval" or (tag != "Rectangle" and not _is_rect(subs)) or (tag == "Rectangle" and not _is_rect(subs)):
            self.rep.changed("Fotos en marcos con forma", "en marco rectangular", where=where)
        if S.local_name(graphic.tag) in ("PDF", "EPS", "ImportedPage"):
            self.rep.changed("PDF, EPS o páginas colocadas", "como imagen del archivo enlazado", where=where)
        target.append(e)

    # -------------------------------------------------- texto
    def _text_frame(self, el, pb, box, rot, common, master, target, where):
        x, y, w, h = box
        for p in el:
            if S.local_name(p.tag) == "TextFramePreference":
                cols = int(float(p.get("TextColumnCount", 1) or 1))
                if cols > 1:
                    self.rep.changed("Marcos de texto con columnas", "en una sola columna", where=where)
                try:
                    ins = [float(v) * self.k for v in (p.get("InsetSpacing") or "0 0 0 0").split()]
                except ValueError:
                    ins = [0.0]
                if len(ins) == 1:
                    ins *= 4
                if len(ins) >= 4 and any(ins):
                    x, y, w, h = x + ins[1], y + ins[0], max(1.0, w - ins[1] - ins[3]), max(1.0, h - ins[0] - ins[2])
            if S.local_name(p.tag) == "TextPath" or any(S.local_name(q.tag) == "TextPath" for q in el):
                self.rep.failed("Texto en trazado", where=where)
        rec = {"self": el.get("Self"), "story": el.get("ParentStory", ""), "prev": el.get("PreviousTextFrame", "n"),
               "next": el.get("NextTextFrame", "n"), "box": (x, y, w, h), "rot": rot, "common": common,
               "master": master, "target": target, "page": pb.get("index"), "where": where}
        target.append({"id": G.new_id(), "_idml_frame": el.get("Self")})
        self.frames.append(rec)

    def _story_text(self, story) -> tuple[list[dict], list[str]]:
        """Tramos [{t, para, char, props}] y los estilos de párrafo de cada párrafo."""
        runs, paras = [], []
        cur_para = _ROOT_P

        def walk(node, para, char, props):
            for ch in node:
                n = S.local_name(ch.tag)
                if n == "ParagraphStyleRange":
                    p = ch.get("AppliedParagraphStyle", _ROOT_P)
                    walk(ch, p, char, dict(props, **_props(ch), _pp=_props(ch)))
                elif n == "CharacterStyleRange":
                    c = ch.get("AppliedCharacterStyle", _ROOT_C)
                    cp = _props(ch)
                    walk(ch, para, c, dict({k: v for k, v in props.items() if k == "_pp"}, **cp))
                elif n == "Content":
                    t = (ch.text or "").replace("\u2028", "\n").replace("\u2029", "\n")
                    if t:
                        runs.append({"t": t, "para": para, "char": char, "props": props})
                elif n == "Br":
                    runs.append({"t": "\n", "para": para, "char": char, "props": props})
                elif n == "Table":
                    self.rep.changed("Tablas", "como texto con tabuladores (la tabla se puede rehacer con "
                                     "Añadir › Tabla)")
                    rows = {}
                    for cell in ch.iter():
                        if S.local_name(cell.tag) == "Cell":
                            col, row = (int(v) for v in (cell.get("Name", "0:0").split(":") + ["0"])[:2])
                            txt = "".join((c2.text or "") for c2 in cell.iter() if S.local_name(c2.tag) == "Content")
                            rows.setdefault(row, {})[col] = txt
                    t = "\n".join("\t".join(r[c2] for c2 in sorted(r)) for _, r in sorted(rows.items()))
                    if t:
                        runs.append({"t": t + "\n", "para": para, "char": char, "props": props})
                elif n == "Footnote":
                    txt = "".join((c2.text or "") for c2 in ch.iter() if S.local_name(c2.tag) == "Content")
                    runs.append({"t": f" [{txt.strip()}]", "para": para, "char": char, "props": props})
                    self.rep.changed("Notas al pie", "su texto entre corchetes donde estaba la llamada")
                elif n in ("Rectangle", "Oval", "Polygon", "GraphicLine", "TextFrame", "Group"):
                    self.rep.failed("Objetos anclados en el texto", "no se traen (colócalos en la página)")
                elif n in ("HyperlinkTextSource", "XMLElement", "Change", "Note"):
                    if n == "Note":
                        self.rep.failed("Notas de InDesign", "no se traen")
                        continue
                    if n == "Change":
                        self.rep.changed("Cambios con control", "se trae el texto tal como está")
                    walk(ch, para, char, props)
        walk(story, cur_para, _ROOT_C, {})
        text = "".join(r["t"] for r in runs)
        if text.endswith("\n"):                    # el último salto de párrafo no lleva texto detrás
            runs[-1]["t"] = runs[-1]["t"][:-1]
            if not runs[-1]["t"]:
                runs.pop()
        # estilo de cada párrafo
        for r in runs:
            for k, part in enumerate(r["t"].split("\n")):
                if k == 0 and paras:
                    continue
                paras.append(r["para"])
        return runs, paras or [cur_para]

    def _eff(self, r: dict) -> dict:
        """Lo que vale en un tramo: estilo de párrafo, lo del párrafo, estilo de carácter y lo del tramo."""
        eff = dict(self.styles.resolved(r["para"]))
        eff.update({k: v for k, v in (r["props"].get("_pp") or {}).items()})
        eff.update(self.styles.resolved(r["char"], "char") if r["char"] != _ROOT_C else {})
        eff.update({k: v for k, v in r["props"].items() if k != "_pp"})
        return eff

    def _common(self, runs: list, base: dict) -> dict:
        """`base` con lo que tienen igual todos los tramos con texto (tamaño, fuente, mayúsculas…): es del marco."""
        effs = [self._eff(r) for r in runs if r["t"].strip()]
        out = dict(base)
        if effs:
            for k in ("PointSize", "AppliedFont", "FontStyle", "Capitalization", "FillColor", "FillTint", "Leading"):
                vals = {e.get(k) for e in effs}
                if len(vals) == 1 and None not in vals:
                    out[k] = vals.pop()
        return out

    def _flow_runs(self, runs, base: dict, where: str) -> list[dict]:
        out = []
        base_size = float(base.get("PointSize", 12) or 12)
        base_font = (base.get("AppliedFont") or "").split("\t")[0]
        bb, bi = _font_bits(base.get("FontStyle"))
        base_color = self.colors.get(base.get("FillColor", "Color/Black"), float(base.get("FillTint", -1) or -1))
        other_lead = False
        for r in runs:
            eff = self._eff(r)
            fr = {"t": r["t"]}
            if eff.get("Capitalization") == "AllCaps" and base.get("Capitalization") != "AllCaps" and r["t"].strip():
                fr["t"] = r["t"].upper()             # FLOW pone en mayúsculas el marco entero, no un tramo
                self.rep.changed("Mayúsculas en parte del texto", "escritas en mayúsculas", where=where)
            size = float(eff.get("PointSize", base_size) or base_size)
            if abs(size - base_size) > 0.01:
                fr["k"] = round(size / base_size, 4)
            b, i = _font_bits(eff.get("FontStyle"))
            if b is not None and b != bool(bb):
                fr["b"] = b
            if i is not None and i != bool(bi):
                fr["i"] = i
            col = self.colors.get(eff.get("FillColor"), float(eff.get("FillTint", -1) or -1), where) \
                if eff.get("FillColor") else base_color
            if col and col != base_color:
                fr["color"] = col
            if eff.get("Underline") == "true":
                fr["u"] = True
            if eff.get("StrikeThru") == "true":
                fr["s"] = True
            if eff.get("Position") in ("Superscript", "OTSuperscript"):
                fr["sup"] = True
            if r["char"] in self.cmap:
                fr["cs"] = self.cmap[r["char"]]
            font = (eff.get("AppliedFont") or base_font).split("\t")[0]
            if font:
                self.used_fonts[font] = self.used_fonts.get(font, 0) + 1
            if font and base_font and font != base_font and r["t"].strip():
                self.rep.changed("Tramos con otra fuente", "en la fuente del marco", where=f"{font} ({where})")
            if eff.get("Leading") not in (None, base.get("Leading")) and r["t"].strip():
                other_lead = True
            if eff.get("Tracking") not in (None, "0") and r["t"].strip():
                self.rep.changed("Espaciado entre letras (tracking)", "sin él", where=where)
            out.append(fr)
        if other_lead:
            self.rep.changed("Interlineado distinto dentro de una historia", "con el del primer párrafo",
                             where=where)
        merged = []
        for r in out:
            if merged and {k: v for k, v in merged[-1].items() if k != "t"} == {k: v for k, v in r.items() if k != "t"}:
                merged[-1]["t"] += r["t"]
            else:
                merged.append(r)
        return merged

    def _build_stories(self):
        doc = self.doc
        by_self = {f["self"]: f for f in self.frames}
        chains: dict[str, list[dict]] = {}
        for f in self.frames:
            if f["prev"] in ("n", "", None) or f["prev"] not in by_self:
                chain, cur, seen = [], f, set()
                while cur and cur["self"] not in seen:
                    seen.add(cur["self"])
                    chain.append(cur)
                    cur = by_self.get(cur["next"])
                chains.setdefault(f["story"], []).extend(chain)
        done = set()
        for sid, chain in chains.items():
            story = self.stories_xml.get(sid)
            runs, paras = self._story_text(story) if story is not None else ([], [_ROOT_P])
            if story is None:
                self.rep.failed("Historias que faltan en el archivo", where=sid)
            dom = max(set(paras), key=paras.count)
            base = dict(self.styles.resolved(dom))
            if runs and runs[0]["props"].get("_pp"):
                base.update(runs[0]["props"]["_pp"])
            base = self._common(runs, base)
            if len(set(paras)) > 1:
                self.rep.changed("Historias con varios estilos de párrafo",
                                 "todo en la fuente, el interlineado y la alineación del más usado; el tamaño, la "
                                 "negrita y el color de cada párrafo se conservan", where=chain[0]["where"])
            fruns = self._flow_runs(runs, base, chain[0]["where"])
            text = "".join(r["t"] for r in fruns)
            pstyle = self.pmap.get(dom, self.pmap[_ROOT_P])
            fonts = dict(self.used_fonts)
            own, styled = self._para_props(base), FT.resolve_para(self.doc, pstyle)
            self.used_fonts = fonts
            over = {k: v for k, v in own.items() if k in FT.PARA_KEYS and k != "list" and v != styled.get(k)}
            page_frames = [f for f in chain if not f["master"]]
            master_frames = [f for f in chain if f["master"]]
            for f in master_frames:            # en las maestras: texto suelto con su formato
                x, y, w, h = f["box"]
                e = G.base_el("text", x, y, w, h, text=text, runs=[dict(r) for r in fruns] if len(fruns) > 1 or
                              any(k != "t" for k in fruns[0]) else None, **dict(self._frame_fmt(pstyle), **over))
                if not e.get("runs"):
                    e.pop("runs", None)
                e["pstyle"] = pstyle
                e["rot"] = round(f["rot"], 3)
                e.update(f["common"])
                self._place(f, e)
                if len(master_frames) > 1:
                    self.rep.changed("Texto enlazado en maestras", "cada marco con todo el texto", where="maestra")
            if page_frames:
                st = {"id": FT._sid(), "text": text, "frames": [], "overflow": False, "fmt": {},
                      "pstyle": pstyle, "over": dict(over)}
                if text and (len(fruns) > 1 or any(k != "t" for k in fruns[0])):
                    st["runs"] = fruns
                FT.stories(doc)[st["id"]] = st
                for f in page_frames:
                    e = G.base_el("text", *f["box"], text="", **dict(self._frame_fmt(pstyle), **over))
                    e["story"] = st["id"]
                    st["frames"].append(e["id"])
                    e["rot"] = round(f["rot"], 3)
                    e.update(f["common"])
                    self._place(f, e)
                if len(page_frames) > 1:
                    self.rep.kept("Marcos de texto enlazados", len(page_frames))
                self.rep.kept("Historias de texto")
            done.update(f["self"] for f in chain)
        for f in self.frames:                  # marcos que no se han podido poner: fuera los huecos
            if f["self"] not in done:
                self._drop_placeholder(f)
                self.rep.failed("Marcos de texto sin historia", where=f["where"])

    def _frame_fmt(self, pstyle: str) -> dict:
        p = FT.resolve_para(self.doc, pstyle)
        return {k: p[k] for k in ("font", "size", "bold", "italic", "color", "align", "line", "spacing", "upper")
                if k in p}

    def _place(self, f, e):
        tgt = f["target"]
        for k, x in enumerate(tgt):
            if x.get("_idml_frame") == f["self"]:
                tgt[k] = e
                return
        tgt.append(e)

    def _drop_placeholder(self, f):
        f["target"][:] = [x for x in f["target"] if x.get("_idml_frame") != f["self"]]

    def _fonts_report(self):
        fonts = sorted(self.used_fonts)
        if not fonts:
            return
        self.rep.kept("Fuentes usadas", len(fonts), how=", ".join(fonts[:8]) + ("…" if len(fonts) > 8 else ""))
        miss = []
        for f in fonts:
            if self.fonts is not None:
                if f.lower() not in self.fonts:
                    miss.append(f)
            elif self.font_status.get(f) in ("NotAvailable", "Substituted"):
                miss.append(f)
        for f in miss:
            self.rep.changed("Fuentes que faltan en este equipo", "se ven con otra hasta instalarla; el nombre se "
                             "guarda", where=f)


def read(path: str, fonts: set | None = None) -> tuple[dict, R.Report]:
    """(documento de FLOW nuevo, informe). `fonts` = familias instaladas (para decir las que faltan); sin ella se
    usa lo que dice el propio IDML. Lanza `safe.UnsafeFile` si el archivo no se puede abrir con seguridad."""
    rep = R.Report(os.path.basename(path), "IDML", "open")
    r = _Reader(path, fonts, rep)
    try:
        doc = r.read()
    finally:
        r.z.z.close()
    return doc, rep
