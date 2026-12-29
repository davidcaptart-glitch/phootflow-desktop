"""Herramientas de GRAPHICS sin ventana (D-249, D-250, D-251): funciones puras `fn(d, ctx, **params) -> dict`.

`d` es el diseño (el dict de `graphics_engine`); `ctx` (`Ctx`) trae lo de fuera: la marca, la caché de imágenes, qué
fotos se pueden usar y qué es solo referencia, las fuentes instaladas y lo elegido en el lienzo (solo la ventana).
Las llaman los dos que diseñan:
- la ventana (`graphics_ai.handlers`): la función sobre `GraphicsView.d` y luego su commit y repintado;
- la IA en segundo plano (la sesión de IA): la función sobre el documento del encargo, con su historial, sin tocar lo
  que la persona tiene abierto.
No hay otro camino: el mismo `apply(tool, d, ctx, **params)` (`TOOLS`) para los dos.

- Ids de elemento estables y medidas en la **unidad del documento** (`unit`: px o mm; también la letra), a 0,1.
- Todo queda editable: textos, formas, fotos y QR de siempre; nunca una imagen plana.
- Un valor malo o un id que no existe lanza `ToolError` con lo que sí vale; `apply` deja `d` como estaba. Los
  mensajes llevan ids y nombres de capa, nunca rutas.
- Fotos solo por id de LIBRARY o de Subidos («subidos:<archivo>»); lo que es «Solo referencia» se rechaza.
- Lo que cambia devuelve `page` y `select` (la página tocada y qué elegir): la ventana los usa para ir allí.
- QtGui sin ventanas (QImage, QPainter, QFontDatabase) solo en la miniatura, la medida del texto y las fuentes; nada
  de QPixmap ni widgets: vale en un hilo de trabajo.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import difflib
import os
import re
import threading
from dataclasses import dataclass, field

import graphics_engine as G
import graphics_ai_templates as AT

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".arw", ".nef", ".cr2", ".cr3", ".dng",
             ".raf", ".heic", ".hif", ".avif")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
SHRUNK = 0.6          # un texto que se encogió por debajo del 60 % de su tamaño ya «no cabe»
MARGIN_PX = 0.03      # margen de seguridad en diseños de pantalla: 3 % del lado corto
SPACE_SIDE = 768      # lado de la foto al buscar sitio para el texto


class ToolError(ValueError):
    """Lo que el que llama ha pedido mal (un id, un valor): el mensaje dice lo que sí vale. Nada ha cambiado."""


class Refused(ToolError):
    """Una foto que se ha dicho que no (referencia, privacidad, «Sin fotos», proveedor sin fotos): ningún otro camino
    la puede colocar (p. ej. la biblioteca de Flow)."""


# ------------------------------------------------------------------ contexto
@dataclass
class Ctx:
    """Lo de fuera que necesitan las herramientas.

    cfg_dir      carpeta de ajustes (LIBRARY, marca activa, referencias)
    brand        el kit de marca (title_font, body_font, colors, palettes, logos)
    cache        `graphics_engine.ImageCache` (None = una nueva)
    uploads_dir  carpeta de Subidos ("" = sin Subidos)
    links        fotos enlazadas de Subidos (RAW que no se copian)
    fonts        familias instaladas en minúsculas (None = las de este equipo)
    selection    ids elegidos en el lienzo (solo la ventana)
    photo        `photo(ctx, source) -> (ruta, id)` para usar una foto en el diseño; por defecto `default_photo`
                 (Subidos y LIBRARY; lo que es «Solo referencia» se rechaza). Quien llama puede limitarlo más.
    """
    cfg_dir: str = ""
    brand: dict = field(default_factory=dict)
    cache: object = None
    uploads_dir: str = ""
    links: list = field(default_factory=list)
    fonts: set | None = None
    selection: list = field(default_factory=list)
    photo: object = None
    wanted: str = ""        # lo que ha pedido la persona: un texto de ejemplo que también está ahí no es un olvido

    def __post_init__(self):
        if self.cache is None:
            self.cache = G.ImageCache()

    def font_set(self) -> set:
        if self.fonts is None:
            self.fonts = fonts_available()
        return self.fonts

    def use_photo(self, source: str) -> tuple[str, str]:
        return (self.photo or default_photo)(self, source)

    def full_brand(self) -> dict | None:
        """La marca activa entera de brand_core (logotipos con variante, fondo, tamaño mínimo y área de protección);
        None sin marca. Se lee una vez por contexto."""
        if not hasattr(self, "_brand_doc"):
            self._brand_doc = None
            if self.cfg_dir:
                try:
                    import brand_core.kit as BK
                    self._brand_doc = BK.active(self.cfg_dir)
                except Exception:  # noqa: BLE001
                    self._brand_doc = None
        return self._brand_doc


# ------------------------------------------------------------------ unidades y textos
def _k(d: dict) -> float:
    """px internos por unidad del documento."""
    return G.mm_to_px(1.0, d.get("dpi", G.PRINT_DPI)) if d.get("unit") == "mm" else 1.0


def out_len(d: dict, v) -> float:
    return round(float(v) / _k(d), 1)


def in_len(d: dict, v) -> float:
    return float(v) * _k(d)


def _list(xs, n: int = 12) -> str:
    xs = list(xs)
    more = f"… (y {len(xs) - n} más)" if len(xs) > n else ""
    return ", ".join(str(x) for x in xs[:n]) + more


def _color(v: str, what: str = "color") -> str:
    if not isinstance(v, str) or not _COLOR.match(v.strip()):
        raise ToolError(f"{what}: «{v}» no es un color; usa #RRGGBB (o #RRGGBBAA con transparencia).")
    return v.strip().upper()


def _need(d) -> dict:
    if not d:
        raise ToolError("No hay ningún diseño: crea uno antes.")
    return d


def fonts_available() -> set:
    """Las fuentes del equipo en minúsculas: cada familia y también «familia estilo». Windows da «Arial Black» o
    «Bahnschrift Light» como familias; Qt sin ventana (offscreen, el examen) los da como estilos de Arial o
    Bahnschrift, y la comprobación decía que faltaban fuentes que están (examen de GRAPHICS del 25-12-2026)."""
    try:
        from PySide6.QtGui import QFontDatabase
        import graphics_fonts as GF
        out = {f.lower() for f in GF.load()}
        for f in QFontDatabase.families():
            out.add(f.lower())
            for s in QFontDatabase.styles(f):
                if s.lower() not in ("regular", "normal", "roman", "book"):
                    out.add(f"{f} {s}".lower())
        return out
    except Exception:  # noqa: BLE001 — sin Qt no se comprueba la fuente
        return set()


FALLBACK_FONT = "Segoe UI"


def installed_font(ctx: Ctx, font: str) -> str:
    """La misma fuente si está; si no, la instalada que más se le parece (por el nombre), o Segoe UI."""
    fams = ctx.font_set()
    if not font or not fams or font.lower() in fams:
        return font
    base = font.split()[0].lower()
    same = sorted(f for f in fams if f.split()[0] == base and " " not in f)          # la familia de la que viene
    close = same or difflib.get_close_matches(font.lower(), sorted(fams), n=1, cutoff=0.7)
    if close:
        from PySide6.QtGui import QFontDatabase
        names = {f.lower(): f for f in QFontDatabase.families()}
        return names.get(close[0], close[0].title())
    return FALLBACK_FONT


def check_font(ctx: Ctx, font: str) -> str:
    fams = ctx.font_set()
    if fams and font.lower() not in fams:
        close = difflib.get_close_matches(font.lower(), sorted(fams), n=5, cutoff=0.6)
        raise ToolError(f"No está la fuente «{font}» en este equipo."
                        + (f" Parecidas: {_list(close)}." if close else " Usa una instalada (p. ej. Segoe UI)."))
    return font


# ------------------------------------------------------------------ fotos: lo que se puede usar
def upload_files(ctx: Ctx) -> list[str]:
    up = ctx.uploads_dir
    files = []
    if up and os.path.isdir(up):
        files = [os.path.join(up, n) for n in sorted(os.listdir(up))
                 if n.lower().endswith(IMAGE_EXT) and not n.endswith("-svg.png")]
    return files + [p for p in ctx.links if os.path.exists(p)]


def is_reference(ctx: Ctx, path: str) -> bool:
    """¿Es una referencia «Solo referencia» (inspiración de otro, no para poner en el diseño)?"""
    if not ctx.cfg_dir:
        return False
    try:
        import references_calco as RCA
        b, _it = RCA.find_reference(path, ctx.cfg_dir)
        return b is not None
    except Exception:  # noqa: BLE001
        return False


REF_ONLY = ("Esa imagen es una referencia «Solo referencia»: sirve para inspirarse, no se pone en el diseño. Si es "
            "tuya, márcala como tuya en Referencias.")


def photo_block(ctx: Ctx, path: str, aid: str = "") -> str:
    """Por qué esta foto no se puede poner en un diseño de la IA ('' = se puede), venga de donde venga (Subidos,
    LIBRARY, la biblioteca de Flow, un adjunto): «Solo referencia», o la regla común de compartir
    (`ai_attachments.leave_why` → `module_share.leave_block`: un «no» de LIBRARY o de cualquier espacio —un menor sin
    quién firme, una persona sin consentimiento, una retirada a petición—, un documento sensible). Si un espacio no se
    puede leer, no."""
    if is_reference(ctx, path):
        return REF_ONLY
    import ai_attachments as AT
    why = AT.leave_why(ctx.cfg_dir, path, aid)
    if not why:
        return ""
    from collab.transport import module_share as MS
    if why in (AT.LEAVE_UNKNOWN, MS.UNREAD):
        return "Esa foto no se puede poner en el diseño: " + why
    return PHOTO_NO                           # sin el motivo: llevaría el nombre de quien dijo que no


PHOTO_NO = ("Esa foto no se puede poner en el diseño: sale alguien que no ha dado permiso, o está marcada para no "
            "compartirse (lo dice LIBRARY o su espacio). Usa otra; la persona puede cambiarlo allí si tiene permiso.")


# ------------------------------------------------------------------ nombres neutros hacia el proveedor
class Names:
    """Nombres neutros de lo que el modelo no debe leer tal cual: cada foto es «foto N» (por su ruta) y cada logo
    «logo N». La correspondencia se queda en el equipo (en el encargo); `real` la deshace cuando el modelo usa el
    nombre neutro (`subidos:foto 2`). `pairs` = [(texto de verdad, neutro)] para limpiar lo que salga: nombre del
    archivo y la ruta entera de la foto y de sus carpetas."""

    def __init__(self):
        self.by_path: dict[str, str] = {}
        self.by_alias: dict[str, str] = {}
        self.count: dict[str, int] = {}

    def alias(self, path: str, kind: str = "foto") -> str:
        key = os.path.normcase(os.path.abspath(path))
        got = self.by_path.get(key)
        if got is None:
            self.count[kind] = self.count.get(kind, 0) + 1
            got = f"{kind} {self.count[kind]}"
            self.by_path[key] = got
            self.by_alias[got] = path
        return got

    def real(self, alias: str) -> str:
        return self.by_alias.get((alias or "").strip().lower(), "")

    def pairs(self) -> list[tuple[str, str]]:
        out = {}
        for alias, path in self.by_alias.items():
            out[os.path.abspath(path)] = alias
            out[os.path.basename(path)] = alias      # con su extensión: un texto del diseño no se toca
            d = os.path.dirname(os.path.abspath(path))
            while d and os.path.dirname(d) != d:     # sus carpetas (suelen llevar el cliente o el evento), como ruta
                out.setdefault(d, "una carpeta")
                d = os.path.dirname(d)
        return sorted(out.items(), key=lambda kv: -len(kv[0]))


_NAMES = threading.local()


@contextlib.contextmanager
def naming(names: Names | None):
    """Mientras dura (las herramientas de un encargo), las fotos y logos se leen con nombre neutro (`neutral`). Sin
    `naming` (la ventana), todo como siempre."""
    old = getattr(_NAMES, "t", None)
    _NAMES.t = names
    try:
        yield
    finally:
        _NAMES.t = old


def neutral(path: str, kind: str = "foto") -> str:
    """El nombre con que el modelo ve esta foto: «foto N» dentro de un encargo; si no, el nombre del archivo."""
    t = getattr(_NAMES, "t", None)
    if t is None or not path:
        return os.path.basename(path or "")
    return t.alias(path, kind)


def _upload_name(ctx: Ctx, name: str) -> str:
    """El archivo de Subidos al que se refiere el modelo: su nombre de verdad o el neutro («foto 2»)."""
    t = getattr(_NAMES, "t", None)
    if t is not None:
        real = t.real(name)
        if real:
            return os.path.basename(real)
    return name


def default_photo(ctx: Ctx, source: str) -> tuple[str, str]:
    """(ruta, id) de una foto de Subidos o LIBRARY que se puede usar en el diseño; nunca una ruta suelta."""
    s = (source or "").strip()
    if s.lower().startswith("subidos:"):
        name = _upload_name(ctx, s.split(":", 1)[1])
        path = next((p for p in upload_files(ctx) if os.path.basename(p) == name), "")
        if not path:
            raise ToolError(f"No hay ninguna foto «{s.split(':', 1)[1]}» en Subidos. Hay: "
                            + (_list(neutral(p) for p in upload_files(ctx)) or "ninguna") + ".")
        sid = "subidos:" + name
    elif os.path.isabs(s) or "\\" in s or "/" in s:
        raise ToolError("Las fotos se ponen por su id de LIBRARY o de Subidos («subidos:<archivo>»), "
                        "no por una ruta.")
    else:
        from library import catalog as LC
        db = LC.default_path(ctx.cfg_dir) if ctx.cfg_dir else ""
        if not db or not os.path.exists(db):
            raise ToolError("LIBRARY está vacía: no hay ninguna foto con ese id. Usa una de Subidos "
                            "(graphics.uploads.list).")
        from library import schema as LS
        cat = LC.Catalog(db, LS.Schema(ctx.cfg_dir), [])
        try:
            a = cat.asset(s)
        finally:
            cat.close()
        if not a:
            raise ToolError(f"No hay ningún activo «{s}» en LIBRARY.")
        path = a.get("path") or ""
        if not path.lower().endswith(IMAGE_EXT):
            raise ToolError(f"«{s}» no es una foto ni una imagen.")
        if not os.path.exists(path):
            raise ToolError(f"«{s}» ya no está en su sitio.")
        sid = s
    why = photo_block(ctx, path, "" if sid.startswith("subidos:") else sid)
    if why:
        raise Refused(why)
    return path, sid


def source_of(el: dict, uploads: str = "") -> str:
    """De dónde es una foto, sin rutas: «lib:…», «subidos:<archivo>» o solo el nombre del archivo."""
    p = el.get("path") or ""
    s = el.get("source") or ""
    if s and not s.lower().startswith("subidos:"):
        return s                                         # «lib:…», «adj:…»: ids que no dicen nada
    if not p:
        return s if getattr(_NAMES, "t", None) is None else ""
    if s or (uploads and os.path.normcase(os.path.dirname(p)) == os.path.normcase(uploads)):
        return "subidos:" + neutral(p)
    return neutral(p)


# ------------------------------------------------------------------ leer
def el_info(d: dict, el: dict, page: int, uploads: str = "") -> dict:
    t = el.get("type")
    name = G.layer_name(el) if t else ""
    if t == "image" and getattr(_NAMES, "t", None) is not None:      # nunca el nombre del archivo hacia fuera
        name = "Foto  " + (neutral(el["path"]) if el.get("path") else "(hueco)")
    out = {"id": el["id"], "type": t, "name": name, "page": page,
           "x": out_len(d, el["x"]), "y": out_len(d, el["y"]), "w": out_len(d, el["w"]), "h": out_len(d, el["h"]),
           "rot": round(float(el.get("rot", 0.0)), 1), "opacity": round(float(el.get("opacity", 1.0)), 2),
           "locked": bool(el.get("locked")), "hidden": bool(el.get("hidden"))}
    if el.get("group"):
        out["group"] = el["group"]
    if t == "text":
        out.update(text=el.get("text", ""), font=el.get("font", ""), size=out_len(d, el.get("size", 0)),
                   bold=bool(el.get("bold")), italic=bool(el.get("italic")), upper=bool(el.get("upper")),
                   color=el.get("color", ""), align=el.get("align", "center"))
        if (el.get("tfx") or {}).get("type"):
            out["effect"] = el["tfx"]["type"]
        styled = [r for r in G.text_runs(el) if len(r) > 1]
        if styled:
            out["styled"] = [dict({k: v for k, v in r.items() if k != "t" and k != "k"}, text=r["t"],
                                  **({"size": out_len(d, float(el.get("size", 0)) * float(r["k"]))} if "k" in r
                                     else {})) for r in styled]
    elif t == "shape":
        out.update(shape=el.get("shape", ""), fill=el.get("fill", ""), stroke=el.get("stroke", ""),
                   stroke_w=out_len(d, el.get("stroke_w", 0.0)), radius=out_len(d, el.get("radius", 0.0)))
    elif t == "image":
        out.update(source=source_of(el, uploads), empty=not el.get("path"),
                   crop={"zoom": round(float(el.get("zoom", 1.0)), 3), "fx": round(float(el.get("fx", .5)), 3),
                         "fy": round(float(el.get("fy", .5)), 3)})
    elif t == "vector" and el.get("qr"):
        out["qr"] = el["qr"]
    return out


def doc_info(d: dict, page: int = -1, uploads: str = "") -> dict:
    G.sync_page(d)
    pages = []
    for i, pg in enumerate(d["pages"]):
        info = {"index": i, "background": pg.get("bg", "#FFFFFF"), "count": len(pg["elements"])}
        if page < 0 or page == i:
            info["elements"] = [el_info(d, e, i, uploads) for e in pg["elements"]]
        pages.append(info)
    return {"id": d.get("id", ""), "name": d.get("name", ""), "unit": d.get("unit", "px"),
            "width": out_len(d, d["w"]), "height": out_len(d, d["h"]), "dpi": d.get("dpi"),
            "size": G.size_label(d), "page": d.get("page", 0), "pages": pages}


def find(d: dict, eid) -> tuple[int, dict]:
    """(página, elemento) del id; si no está, ToolError con los ids de la página activa."""
    G.sync_page(d)
    for i, pg in enumerate(d["pages"]):
        for e in pg["elements"]:
            if e["id"] == eid:
                return i, e
    ids = [f"{e['id']} ({G.layer_name(e)[:30]})" for e in d["elements"]]
    raise ToolError(f"No hay ningún elemento «{eid}». En la página {d.get('page', 0)}: "
                    + (_list(ids) if ids else "ninguno") + ".")


def parse_ids(d: dict, ids: str, need: int = 1) -> tuple[int, list[dict]]:
    """«a, b, c» → (página, elementos); todos de la misma página."""
    parts = [x.strip() for x in str(ids or "").replace(";", ",").split(",") if x.strip()]
    if len(parts) < need:
        raise ToolError(f"Hacen falta al menos {need} ids separados por comas.")
    found = [find(d, x) for x in dict.fromkeys(parts)]
    pages = {p for p, _ in found}
    if len(pages) > 1:
        raise ToolError("Los elementos tienen que estar en la misma página (están en " + _list(sorted(pages)) + ").")
    return found[0][0], [e for _, e in found]


def _page(d: dict, page: int) -> int:
    G.sync_page(d)
    if page < 0:
        return d.get("page", 0)
    if page >= len(d["pages"]):
        raise ToolError(f"La página {page} no existe: hay {len(d['pages'])} (de 0 a {len(d['pages']) - 1}).")
    return page


def _editable(el: dict) -> None:
    if el.get("locked"):
        raise ToolError(f"«{G.layer_name(el)[:30]}» está bloqueado: desbloquéalo antes.")


def _changed(d, ctx, page: int, els: list[dict], **extra) -> dict:
    out = {"page": page, "select": [e["id"] for e in els], "unit": d.get("unit", "px")}
    if len(els) == 1:
        out.update(id=els[0]["id"], element=el_info(d, els[0], page, ctx.uploads_dir))
    else:
        out.update(ids=[e["id"] for e in els], elements=[el_info(d, e, page, ctx.uploads_dir) for e in els])
    out.update(extra)
    return out


def read(d, ctx: Ctx, page: int = -1) -> dict:
    d = _need(d)
    if page >= 0:
        _page(d, page)
    return {"document": doc_info(d, page, ctx.uploads_dir)}


def selection(d, ctx: Ctx) -> dict:
    d = _need(d)
    p = d.get("page", 0)
    els = []
    for eid in ctx.selection:
        try:
            els.append(find(d, eid)[1])
        except ToolError:
            pass
    return {"page": p, "unit": d.get("unit", "px"), "ids": [e["id"] for e in els],
            "elements": [el_info(d, e, p, ctx.uploads_dir) for e in els]}


def brand_info(d, ctx: Ctx) -> dict:
    kit = ctx.brand or {}
    name = ""
    if ctx.cfg_dir:
        try:
            import brand_core.kit as BK
            name = (BK.active(ctx.cfg_dir) or {}).get("name", "")
        except Exception:  # noqa: BLE001
            pass
    return {"brand": {"name": name, "title_font": kit.get("title_font", ""), "body_font": kit.get("body_font", ""),
                      "colors": list(kit.get("colors") or []),
                      "palettes": [{"index": i, "name": p.get("name", ""), "colors": list(p.get("colors") or [])}
                                   for i, p in enumerate(kit.get("palettes") or [])],
                      "logos": [neutral(x, "logo") for x in kit.get("logos") or []]}}


def templates(d, ctx: Ctx, group: str = "", size: str = "", query: str = "") -> dict:
    if AT.on():
        return _templates_by_size(size, query, group)
    tps = [{"name": n, "group": G.TEMPLATE_GROUP.get(n, ""), "size": G.TEMPLATE_SIZE.get(n, "")}
           for n in G.TEMPLATES if not group or G.TEMPLATE_GROUP.get(n, "").lower() == group.lower()]
    if group and not tps:
        raise ToolError(f"No hay plantillas del grupo «{group}». Grupos: "
                        + _list(sorted({g for g in G.TEMPLATE_GROUP.values() if g}), 30) + ".")
    sizes = [{"name": n, "group": g, "width": w, "height": h, "unit": u} for g, n, w, h, u in G.PRESETS]
    import graphics_magic as M
    return {"templates": tps, "sizes": sizes, "styles": list(M.STYLE_NAMES)}


_PHOTOS: dict = {}


def template_photos(name: str) -> int:
    """Cuántos marcos de foto lleva una plantilla (montada en pequeño; en caché)."""
    if name not in _PHOTOS:
        try:
            _PHOTOS[name] = len(_slots(_small_template(name), 0)[1])
        except Exception:  # noqa: BLE001
            _PHOTOS[name] = 0
    return _PHOTOS[name]


def _templates_by_size(size: str, query: str = "", group: str = "") -> dict:
    """`templates.list` con el interruptor encendido (graphics_ai_templates): solo las de la medida, ordenadas."""
    if not size:
        raise ToolError("Di la medida («size», la del encargo, p. ej. «Instagram cuadrado»).")
    _size(size, 0, 0, "px")                                    # el error de siempre si no existe
    names = [n for n in AT.names() if AT.size(n) == size and (not group or AT.group(n).lower() == group.lower())]
    ranked = AT.rank(names, query, template_photos)
    out = [{"name": n, "group": AT.group(n), "photos": template_photos(n)} for n in ranked[:AT.LIST_MAX]]
    res = {"size": size, "templates": out, "more": max(0, len(ranked) - len(out))}
    if not out:
        res["note"] = "No hay plantillas de esa medida: crea el diseño solo con `size`."
    return res


def uploads(d, ctx: Ctx) -> dict:
    out = []
    for p in upload_files(ctx):
        if is_reference(ctx, p):
            continue
        w, h = ctx.cache.full_size(p)
        out.append({"id": "subidos:" + neutral(p), "name": neutral(p), "w": w, "h": h})
    return {"uploads": out}


def thumbnail(d, ctx: Ctx, page: int = -1, side: int = 512) -> dict:
    """La página como PNG (QImage y QPainter, sin ventana: vale en un hilo de trabajo)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    d = _need(d)
    page = _page(d, page)
    img = G.thumbnail(G.page_views(d)[page], ctx.cache, max(16, min(int(side), 1024)))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return {"image": {"mime": "image/png", "base64": base64.b64encode(bytes(ba)).decode("ascii"),
                      "w": img.width(), "h": img.height(), "page": page}}


# ------------------------------------------------------------------ comprobar (lo que ya hay + lo que faltaba)
def _issue(rule, sev, text, page=None, element=None, fix=None) -> dict:
    """Un aviso. `fix` = {"tool", "params"} cuando hay un arreglo que se hace con una herramienta tal cual."""
    out = {"rule": rule, "severity": sev, "page": page, "element": element, "text": text}
    if fix:
        out["fix"] = fix
    return out


# ---- lo que hay de verdad detrás de las letras
BACK_SIDE = 1024      # lado de la página pintada sin textos al medir
PHONE_PX = 400        # un diseño de pantalla de más de 400 px de ancho se ve en el móvil a unos 400 px
SPLIT_DE = 10.0       # dos zonas vecinas del fondo de un texto más distintas que esto (ΔE76) = queda partido por un
                      # borde (un degradado cambia poco de una zona a la de al lado y no cuenta)
LOOK_COLORS = ("#FFFFFF", "#05070F")
AIR = 0.35            # aire alrededor de las letras que tampoco debe cruzar un borde (fracción de su alto)
_OWN_BACK = ("background", "outline", "hollow")     # efectos de texto que ponen su propio fondo o borde


def _lin(v):
    import numpy as np
    v = np.asarray(v, np.float64) / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _lum(rgb) -> "np.ndarray":
    li = _lin(rgb)
    return li[..., 0] * 0.2126 + li[..., 1] * 0.7152 + li[..., 2] * 0.0722


def _ratio(a, b):
    import numpy as np
    hi, lo = np.maximum(a, b), np.minimum(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _hex_rgb(c: str):
    c = c.lstrip("#")
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def _lab(rgb):
    import cv2
    import numpy as np
    a = np.asarray(rgb, np.uint8).reshape(-1, 1, 3)
    lab = cv2.cvtColor(a, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float64)
    lab[:, 0] *= 100 / 255
    lab[:, 1:] -= 128
    return lab


def _seen_px(d: dict, size_px: float) -> float:
    """Tamaño de letra como se verá, en px de pantalla (96 ppp): en un diseño de pantalla, reducido al ancho de un
    móvil; en uno de imprenta, su tamaño real."""
    if d.get("unit") == "mm":
        return size_px / G.mm_to_px(1.0, d.get("dpi", G.PRINT_DPI)) * 96 / 25.4
    return size_px * min(1.0, PHONE_PX / max(d["w"], 1.0))


def _large(d: dict, el: dict) -> bool:
    """WCAG: texto grande = 18 pt (24 px) o 14 pt (18,7 px) en negrita, como se verá."""
    px = _seen_px(d, float(el.get("size", 0)))
    return px >= 24 or (bool(el.get("bold")) and px >= 18.7)


def _backdrop(view: dict, cache):
    """La página pintada sin ningún texto, como array RGB, y la escala (px de la imagen por px del diseño)."""
    from export_formats import qimage_to_array
    bare = dict(view, elements=[e for e in view["elements"] if e.get("type") != "text"])
    img = G.thumbnail(bare, cache, BACK_SIDE)
    return qimage_to_array(img)[..., :3], img.width() / view["w"]


def _profile(back, s, box):
    """El fondo de la caja a «grano fino» para ver bordes: una fila cada ~2 px de la imagen (hasta 48) y columnas de
    un alto de letra; un degradado cambia poco entre filas cercanas y un borde salta en pocas."""
    import cv2
    import numpy as np
    x0, y0, x1, y1 = (int(round(v * s)) for v in box)
    H, W = back.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    rows = max(1, min(48, (y1 - y0) // 2))
    cols = max(1, min(12, round((x1 - x0) / max(1, (y1 - y0)))))
    return cv2.resize(np.ascontiguousarray(back[y0:y1, x0:x1]), (cols, rows),
                      interpolation=cv2.INTER_AREA).astype(np.float64)


def _cells(back, s, box):
    """Medias del fondo por zonas (de un alto de texto de lado) dentro de la caja: array filas × columnas × 3."""
    import numpy as np
    x0, y0, x1, y1 = (int(round(v * s)) for v in box)
    H, W = back.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    part = back[y0:y1, x0:x1].astype(np.float64)
    rows = max(1, min(4, (y1 - y0) // 3))
    cols = max(1, min(12, round((x1 - x0) / max(1, (y1 - y0)))))
    return np.array([[c.reshape(-1, 3).mean(axis=0) for c in np.array_split(r, cols, axis=1)]
                     for r in np.array_split(part, rows, axis=0)])


def _judge(cells, color: str):
    """(peor contraste, mayor salto entre dos zonas vecinas en ΔE76)."""
    import numpy as np
    worst = float(_ratio(_lum(np.array([_hex_rgb(color)], np.float64))[0], _lum(cells)).min())
    rows, cols = cells.shape[:2]
    lab = _lab(np.clip(cells, 0, 255)).reshape(rows, cols, 3)
    jumps = [0.0]
    for k in (1, 2, 3):                 # vecinas y a dos y tres: un borde suavizado reparte su salto
        if cols > k:
            jumps.append(float(np.sqrt(((lab[:, k:] - lab[:, :-k]) ** 2).sum(-1)).max()))
        if rows > k:
            jumps.append(float(np.sqrt(((lab[k:] - lab[:-k]) ** 2).sum(-1)).max()))
    return worst, max(jumps)


def _text_box(el):
    """La caja del texto (sin el giro; un texto girado no se mide)."""
    return el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]


def _ink_box(view: dict, el: dict, cache):
    """La caja de lo que pintan de verdad las letras (sin el aire del interlineado), en px del diseño: el texto solo,
    en negro sobre blanco. Sin tinta, la caja del texto."""
    import numpy as np
    from export_formats import qimage_to_array
    solo = dict(el, color="#000000", tfx=None, runs=None, opacity=1.0)
    img = G.thumbnail(dict(view, bg="#FFFFFF", elements=[solo]), cache, BACK_SIDE)
    a = qimage_to_array(img)[..., :3].min(axis=2) < 128
    ys, xs = np.nonzero(a.any(axis=1))[0], np.nonzero(a.any(axis=0))[0]
    if not len(ys):
        return _text_box(el)
    s = img.width() / view["w"]
    return xs[0] / s, ys[0] / s, (xs[-1] + 1) / s, (ys[-1] + 1) / s


def _aired(ink, h_extra=None):
    pad = AIR * (ink[3] - ink[1]) if h_extra is None else h_extra
    return ink[0], ink[1] - pad, ink[2], ink[3] + pad


def _better_y(d, back, s, el, ink, others=()):
    """El y más cercano (en px del diseño, el de la caja del texto) donde sus letras quedarían enteras sobre un solo
    fondo, dentro de la página y sin montarse en otro texto (`others` = sus cajas)."""
    h = el["h"]
    pad = AIR * (ink[3] - ink[1])
    top, bottom = ink[1] - el["y"] - pad, ink[3] - el["y"] + pad
    step = max(1.0, h / 8)
    best = None
    # sin saltar por encima de otro texto que tenga al lado: el título no pasa debajo de su subtítulo
    side = [o for o in others if min(el["x"] + el["w"], o[2]) > max(el["x"], o[0])]
    lo = max([o[3] for o in side if o[3] <= el["y"] + 1e-6] or [0.0])
    hi = min([o[1] for o in side if o[1] >= el["y"] + h - 1e-6] or [d["h"]])
    for k in range(1, int(d["h"] / step) + 1):
        for y in (el["y"] + k * step, el["y"] - k * step):
            if y < lo or y + h > hi:
                continue
            if any(min(el["x"] + el["w"], o[2]) > max(el["x"], o[0]) and min(y + h, o[3]) > max(y, o[1])
                   for o in others):
                continue
            c = _profile(back, s, (ink[0], y + top, ink[2], y + bottom))
            if c is None:
                continue
            j = _judge(c, el.get("color", "#000000"))
            if j[1] < SPLIT_DE and j[0] >= 3.0:               # entero sobre un fondo y que se lea en él
                best = y
                break
        if best is not None:
            return best
    return None


def _better_color(cells, need, brand):
    cand = list(LOOK_COLORS) + [c for c in (brand or {}).get("colors") or [] if _COLOR.match(str(c))]
    scored = sorted(((_judge(cells, c)[0], c) for c in dict.fromkeys(cand)), reverse=True)
    return scored[0] if scored and scored[0][0] >= need else None


def backdrop_issues(d: dict, cache, brand: dict | None = None) -> tuple[list[dict], set]:
    """Contraste y fondo partido medidos sobre lo que hay de verdad detrás de cada texto: la página pintada sin
    textos, por zonas; manda la peor. Devuelve (avisos, ids medidos) — los medidos sustituyen al contraste por color de
    `brand_core.check`, que no ve fotos ni degradados."""
    out, seen = [], set()
    unit = d.get("unit", "px")
    for i, view in enumerate(G.page_views(d)):
        texts = [e for e in view["elements"] if e.get("type") == "text" and not e.get("hidden")
                 and not float(e.get("rot", 0)) % 360 and (e.get("tfx") or {}).get("type") not in _OWN_BACK
                 and _COLOR.match(str(e.get("color", "")))]
        if not texts:
            continue
        try:
            back, s = _backdrop(view, cache)
        except Exception:  # noqa: BLE001 — sin pintor no se mide: queda el de brand_core
            continue
        for el in texts:
            ink = _ink_box(view, el, cache)
            cells = _cells(back, s, ink)
            if cells is None:
                continue
            around = _profile(back, s, _aired(ink))
            seen.add(el["id"])
            large = _large(d, el)
            need = 3.0 if large else 4.5
            inks = [el["color"]] + [r["color"] for r in G.text_runs(el) if r.get("color") and r.get("t", "").strip()
                                    and _COLOR.match(str(r["color"]))]
            worst, ink_bad = min((_judge(cells, c)[0], c) for c in dict.fromkeys(inks))
            split = _judge(around if around is not None else cells, el["color"])[1]
            nm = G.layer_name(el)[:40]
            size_txt = (f"{_seen_px(d, el['size']):.0f} px en un móvil" if unit != "mm"
                        else f"{out_len(d, el['size']):g} mm")
            if split >= SPLIT_DE:
                y = _better_y(d, back, s, el, ink, [_text_box(o) for o in texts if o is not el])
                where = ""
                if y is not None:
                    where = (f" Muévelo a y = {out_len(d, y):g} {unit} (graphics.el.set_box) para que quede entero "
                             "sobre un solo fondo.")
                out.append(_issue("text_split", "warn", f"«{nm}» queda partido entre dos fondos distintos detrás de "
                                  "las letras (un borde de la foto o de una forma lo cruza)." + (where or
                                  " Ponle debajo una forma lisa (graphics.el.add_shape) que lo cubra entero."),
                                  i, el["id"], {"tool": "graphics.el.set_box",
                                                "params": {"id": el["id"], "y": out_len(d, y)}} if y is not None
                                  else None))
            if worst < need:
                fix = _better_color(cells, need, brand)
                frag = "" if ink_bad == el["color"] else next(
                    (r["t"].strip() for r in G.text_runs(el) if r.get("color") == ink_bad and r["t"].strip()), "")
                tool = "graphics.el.style_text" if frag else "graphics.el.set_color"
                tip = (f" Con {fix[1]} se leería ({fix[0]:.1f}:1): {tool}." if fix else
                       " Ningún color se lee en todo ese fondo: muévelo o ponle debajo una forma lisa "
                       "(graphics.photo.shade).")
                part = f" (el trozo «{frag[:30]}», en {ink_bad})" if frag else ""
                params = {"id": el["id"], "color": fix[1]} if fix else None
                if params and frag:
                    params["fragment"] = frag
                out.append(_issue("text_contrast", "warn", f"«{nm}»{part} se lee mal: contraste {worst:.1f}:1 en la "
                                  f"peor zona de lo que tiene detrás (pide {need:g}:1 con letra de {size_txt})." + tip,
                                  i, el["id"], {"tool": tool, "params": params} if params else None))
    return out, seen


OVERLAP_BAD = 0.35     # dos textos que comparten más de esto de la caja del menor ya no se leen: error
LETTER_BAD = 0.15      # lo que pintan dos textos se cruza más que esto de la letra menor: unas caen sobre otras
COVER_BAD = 0.25       # una forma o una foto encima que tapa más de esto de un texto: error


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def overlaps(texts: list, page: int) -> list[dict]:
    """Avisos de textos que se montan: `texts` = [(elemento, caja x0, y0, x1, y1)] de una página. Mucho = error."""
    out = []
    for a in range(len(texts)):
        for c in range(a + 1, len(texts)):
            (ea, ba), (ec, bc) = texts[a], texts[c]
            share = _inter(ba, bc) / max(min(_area(ba), _area(bc)), 1e-9)
            ix = min(ba[2], bc[2]) - max(ba[0], bc[0])
            iy = min(ba[3], bc[3]) - max(ba[1], bc[1])
            letter = min(float(ea.get("size") or 0), float(ec.get("size") or 0))
            touch = ix > 1 and letter > 0 and iy > LETTER_BAD * letter     # unas letras caen sobre las otras
            if share > 0.15 or touch:
                bad = share > OVERLAP_BAD or touch
                out.append(_issue("overlap", "error" if bad else "warn", f"«{G.layer_name(ea)[:40]}» y "
                                  f"«{G.layer_name(ec)[:40]}» se montan" + (": así no se leen. Separa uno de otro "
                                                                           "(graphics.el.set_box)." if bad else "."),
                                  page, ea["id"]))
    return out


_TPL_TEXTS: tuple | None = None    # (encendido, textos)


def _norm_text(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return " ".join("".join(c for c in t if c.isalnum() or c.isspace()).split())


_SEPS = re.compile(r"[\n·|,;–—•]+")


def _pieces(t: str) -> list[str]:
    """Las líneas de un texto y sus trozos entre separadores («Finca El Olivar · Sevilla», «@tuestudio · tuweb.com»)."""
    return [x for x in _SEPS.split(str(t or "")) if x.strip()]


def _placeholder(n: str) -> bool:
    """Una palabra de relleno de plantilla: «tuestudio», «tuwebcom», «tumarca»… (de «@tuestudio», «tuweb.com»)."""
    return len(n.split()) == 1 and n.startswith("tu") and len(n) >= 6


TEXTS_SIDE = 48     # lado largo con que se monta cada plantilla solo para leer sus textos


def _small_template(tid: str) -> dict:
    """La plantilla montada en pequeño (misma proporción, TEXTS_SIDE de lado largo): los textos son los mismos y lo que
    pinta (el fondo de «Equipo de la temporada», 2 000 px) sale de unos píxeles. A tamaño real, la primera
    comprobación de un encargo de GRAPHICS tardaba 23 s pintando fondos que nadie ve (25-12-2026)."""
    w, h, u, _n = _size(AT.size(tid), 0, 0, "px")
    full = G.new_design(w, h, u)
    k = min(1.0, TEXTS_SIDE / max(full["w"], full["h"]))
    d = G.new_design(w * k, h * k, u, name=tid)
    AT.apply(d, tid)
    return G.ensure_pages(d)


def template_texts() -> set:
    """Los textos de ejemplo de todas las plantillas (normalizados; de dos palabras o más)."""
    global _TPL_TEXTS
    if _TPL_TEXTS is None or _TPL_TEXTS[0] != AT.on():
        out = set()
        for tid in AT.names():
            try:
                t = _small_template(tid)
            except Exception:  # noqa: BLE001
                continue
            for pg in t["pages"]:
                for e in pg["elements"]:
                    if e.get("type") == "text":
                        for line in [e.get("text", "")] + _pieces(e.get("text", "")):
                            n = _norm_text(line)
                            if len(n.split()) >= 2 or _placeholder(n):
                                out.add(n)
        _TPL_TEXTS = (AT.on(), out)
    return _TPL_TEXTS[1]


def _painted(e: dict) -> bool:
    """Una imagen que pinta PhootFlow al montar la plantilla (fondo de «Equipo de la temporada» y su oscurecido): un
    degradado suave, no una foto. Su resolución no la puede arreglar nadie, y a pocos ppp no se nota."""
    ch = e.get("champ") or {}
    return e.get("type") == "image" and ((ch.get("role") == "bg" and ch.get("painted")) or ch.get("role") == "shade")


def _opaque(e: dict) -> bool:
    """¿Tapa lo que tiene debajo? Una forma con relleno casi opaco o una foto."""
    if e.get("hidden") or float(e.get("opacity", 1.0)) < 0.85:
        return False
    if e.get("type") == "image":
        return True
    if e.get("type") != "shape":
        return False
    f = str(e.get("fill") or "")
    return bool(_COLOR.match(f)) and (len(f) < 9 or int(f[7:9], 16) >= 0xD9)


_NUM_WORDS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}
_PAGES = re.compile(r"\b(\d{1,2}|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+(?:paginas|diapositivas|hojas|caras)\b")


def pages_asked(wanted: str) -> int:
    """Cuántas páginas pidió la persona («de dos páginas», «tres diapositivas», «4 hojas»), o 0 si no lo dice (29-12-2026:
    en las tres pasadas del examen, `varias-paginas` y `ex-tres-paginas` salían con una sola página)."""
    m = _PAGES.search(_norm_text(wanted))
    if not m:
        return 0
    g = m.group(1)
    n = int(g) if g.isdigit() else _NUM_WORDS[g]
    return n if 2 <= n <= 60 else 0


def design_issues(d: dict, page: int, els: list, wanted: str = "") -> list[dict]:
    """Lo que un diseño entregado no puede tener y no se ve en el contraste ni en la imprenta: textos de ejemplo de la
    plantilla sin cambiar, el mismo texto dos veces, una forma o una foto tapando un texto y marcos de foto vacíos."""
    out = []
    asked = _norm_text(wanted)
    tpl = {t for t in template_texts() if t not in asked} if asked else template_texts()
    seen = {}
    for k, e in enumerate(els):
        if e.get("hidden"):
            continue
        nm = G.layer_name(e)[:40]
        if e.get("type") == "text":
            lines = [x for x in (_norm_text(s) for s in _pieces(e.get("text", ""))) if x]
            left = [x for x in lines if x in tpl]
            if left and (len(" ".join(left)) >= 0.5 * len(" ".join(lines)) or _norm_text(e.get("text", "")) in tpl):
                out.append(_issue("template_text", "error", f"«{nm}» sigue con el texto de ejemplo de la plantilla: "
                                  "cámbialo por el de la persona (graphics.el.set_text) o, si sobra, ocúltalo "
                                  "(graphics.el.hide; graphics.page.hide_examples oculta de una vez todos los que "
                                  "sobran).", page, e["id"], fix={"tool": "graphics.el.hide", "params": {"id": e["id"]}}))
            whole = _norm_text(e.get("text", ""))
            if len(whole.split()) >= 2:
                if whole in seen:
                    out.append(_issue("repeated_text", "warn", f"«{nm}» está dos veces en la página: oculta uno (graphics.el.hide).",
                                      page, e["id"]))
                seen.setdefault(whole, e["id"])
            box = G.bbox(e)
            for o in els[k + 1:]:                              # lo que está encima
                if _opaque(o) and _inter(box, G.bbox(o)) > COVER_BAD * max(_area(box), 1e-9):
                    out.append(_issue("covered_text", "error", f"«{G.layer_name(o)[:40]}» tapa a «{nm}»: muévelo, "
                                      "bájalo de capa (graphics.el.set_order) o ocúltalo (graphics.el.hide).", page, e["id"]))
                    break
        elif e.get("type") == "image" and not e.get("path") and not e.get("src"):
            out.append(_issue("empty_frame", "info", f"«{nm}» es un marco de foto vacío: al exportar no sale. Si hay "
                              "fotos, pon una (graphics.page.fill); si no, déjalo: la persona puede ponerla después.",
                              page, e["id"]))
    return out


def issues(d: dict, cache, brand: dict | None = None, fonts: set | None = None, page: int = -1,
           wanted: str = "") -> list[dict]:
    """Texto que no cabe o se sale, solapes de textos, contraste, margen, fuentes que faltan y ppp de las fotos.
    Reutiliza `brand_core.check` (contraste, margen, marca) y `production.preflight` (fuera de página, ppp, fuente
    que falta, letra pequeña); lo de Graphics que no tenía comprobador (texto encogido o fuera, solapes, margen en
    pantalla, foto ampliada) se mira aquí. No cambia nada."""
    from brand_core import check as BC
    import production as PR
    G.sync_page(d)
    sev = {"error": "error", "warning": "warn", "info": "info"}
    out = []
    b = brand if brand and brand.get("id") else {"id": "", "name": "", "rules": []}
    measured, seen = backdrop_issues(d, cache, brand)
    out.extend(measured)
    try:
        for x in BC.check(d, b):
            if x.get("code") == "stale_brand" and not brand:
                continue
            if x.get("code") == "text_contrast" and x.get("element") in seen:
                continue                                        # medido de verdad arriba
            out.append(_issue(x.get("code") or x.get("rule", ""), sev.get(x.get("level"), "info"), x["message"],
                              x.get("page"), x.get("element")))
    except Exception as ex:  # noqa: BLE001 — una marca rara no impide el resto
        out.append(_issue("brand", "info", f"No se pudo comprobar la marca: {type(ex).__name__}"))
    mm = d.get("unit") == "mm"
    keep = {"outside", "font_missing", "dpi", "small_text"} if mm else {"outside", "font_missing"}
    try:
        pd = dict(d, layout={"bleed": 0.0, "margins": [0.0] * 4}, assets={})    # un diseño de Graphics, sin sangrado
        painted = {e["id"] for pg in d["pages"] for e in pg["elements"] if _painted(e)}
        for x in PR.preflight(pd, PR.generic_profile(), cache, "pdf", fonts=fonts):
            if x.get("code") in keep:
                level = sev.get(x.get("level"), "info")
                msg = x["message"]
                if x.get("code") == "dpi" and x.get("element") in painted:     # un degradado que pinta PhootFlow:
                    level = "info"                                            # a pocos ppp no se nota (29-12-2026)
                    msg += " Es un fondo pintado por PhootFlow (degradado suave): no se nota al imprimir."
                out.append(_issue(x["code"], level, msg, x.get("page"), x.get("element")))
    except Exception as ex:  # noqa: BLE001
        out.append(_issue("preflight", "info", f"No se pudo hacer la comprobación de imprenta: {type(ex).__name__}"))
    W, H = d["w"], d["h"]
    m = MARGIN_PX * min(W, H)
    views = G.page_views(d)
    for i, pg in enumerate(d["pages"]):
        texts = []
        for e in pg["elements"]:
            if e.get("hidden"):
                continue
            x0, y0, x1, y1 = G.bbox(e)
            nm = G.layer_name(e)[:40]
            if e.get("type") == "text":
                texts.append((e, (x0, y0, x1, y1)))
                top = float(e.get("size_max") or 0)
                if top and float(e.get("size", top)) < top * SHRUNK:
                    out.append(_issue("text_shrunk", "warn", f"«{nm}» no cabe en su caja: la letra ha bajado de "
                                      f"{out_len(d, top):g} a {out_len(d, e['size']):g} {d.get('unit', 'px')}.",
                                      i, e["id"]))
                inside = x1 > 0 and y1 > 0 and x0 < W and y0 < H
                if inside and (x0 < -0.5 or y0 < -0.5 or x1 > W + 0.5 or y1 > H + 0.5):
                    out.append(_issue("text_outside", "error", f"«{nm}» se sale de la página.", i, e["id"]))
                elif inside and not mm and (x0 < m or y0 < m or x1 > W - m or y1 > H - m):
                    out.append(_issue("margins", "info", f"«{nm}» está a menos de {out_len(d, m):g} px del "
                                      "borde.", i, e["id"]))
            elif e.get("type") == "image" and e.get("path") and not mm and os.path.exists(e["path"]):
                iw, ih = cache.full_size(e["path"])
                if iw:
                    _x, _y, cw, _ch = G.cover_box(iw, ih, e["w"], e["h"], e.get("zoom", 1.0))
                    if cw < e["w"] * 0.9:
                        out.append(_issue("dpi", "warn", f"«{nm}» se ve ampliada ×{e['w'] / max(cw, 1):.1f}: "
                                          "puede verse borrosa.", i, e["id"]))
        inked = []                                  # lo que pintan las letras: un texto que no cabe se sale de su caja
        for e, box in texts:
            try:
                inked.append((e, _ink_box(views[i], e, cache) if not float(e.get("rot", 0)) % 360 else box))
            except Exception:  # noqa: BLE001 — sin pintor, la caja
                inked.append((e, box))
        out.extend(overlaps(inked, i))
        out.extend(design_issues(d, i, pg["elements"], wanted))
    n = pages_asked(wanted)
    if n and len(d["pages"]) < n:
        out.append(_issue("pages", "error", f"La persona pidió {n} páginas y el diseño tiene {len(d['pages'])}: "
                          "añade las que faltan (graphics.page.add) y escribe en cada una lo suyo.", None, None,
                          fix={"tool": "graphics.page.add", "params": {}}))
    order = {"error": 0, "warn": 1, "info": 2}
    out = [x for x in out if page < 0 or x["page"] in (None, -1, page)]
    return sorted(out, key=lambda x: (order[x["severity"]], x["page"] if isinstance(x["page"], int) else -1))


def check(d, ctx: Ctx, page: int = -1) -> dict:
    d = _need(d)
    if page >= 0:
        _page(d, page)
    b = None
    if ctx.cfg_dir:
        try:
            import brand_core.kit as BK
            b = BK.active(ctx.cfg_dir)
        except Exception:  # noqa: BLE001
            b = None
    found = issues(d, ctx.cache, b, ctx.font_set(), page, ctx.wanted)
    counts = {k: sum(1 for x in found if x["severity"] == k) for k in ("error", "warn", "info")}
    return {"issues": found, "counts": counts}


# ------------------------------------------------------------------ dónde hay sitio para texto en una foto
ZONES = (("arriba", 0.0, 0.0, 1.0, 1 / 3), ("abajo", 0.0, 2 / 3, 1.0, 1 / 3), ("izquierda", 0.0, 0.0, 1 / 3, 1.0),
         ("derecha", 2 / 3, 0.0, 1 / 3, 1.0), ("franja de arriba", 0.0, 0.0, 1.0, 0.22),
         ("franja de abajo", 0.0, 0.78, 1.0, 0.22), ("centro", 0.2, 0.3, 0.6, 0.4))


def text_space(d, ctx: Ctx, id: str) -> dict:
    """Zonas de una foto colocada donde un texto no tapa nada importante (caras ni lo que destaca), sin enseñar la
    foto: lo mira aquí, en local, con la saliencia de `smartcrop` y las caras de YuNet. Cada zona en la unidad del
    documento, con lo tranquila que es (0..1), si taparía al sujeto y el color de letra que se leería encima."""
    import numpy as np
    import smartcrop as SC
    from export_formats import qimage_to_array
    d = _need(d)
    page, el = find(d, id)
    if el.get("type") != "image" or not el.get("path"):
        raise ToolError(f"«{G.layer_name(el)[:30]}» no es una foto.")
    img = ctx.cache.get(el["path"], SPACE_SIDE)
    if img is None or img.isNull():
        raise ToolError(f"No se puede leer la foto de «{G.layer_name(el)[:30]}».")
    rgb = qimage_to_array(img)[..., :3]
    ih, iw = rgb.shape[:2]
    x, y, cw, ch = G.cover_box(iw, ih, el["w"], el["h"], el.get("zoom", 1.0), el.get("fx", 0.5), el.get("fy", 0.5))
    crop = np.ascontiguousarray(rgb[int(y):int(y + ch), int(x):int(x + cw)])
    if crop.size == 0:
        raise ToolError("La foto no tiene nada a la vista en su marco.")
    sal = SC.saliency(crop.astype(np.float32) / 255.0)
    gh, gw = sal.shape
    busy = sal.copy()
    subject = np.zeros_like(sal, dtype=bool)
    try:
        import engine as E
        faces = E.faces_raw_shared(crop)
    except Exception:  # noqa: BLE001 — sin el detector, solo la saliencia
        faces = np.zeros((0, 15), np.float32)
    H_, W_ = crop.shape[:2]
    for f in faces:
        fx0, fy0, fw, fh = f[:4]
        pad = 0.35
        x0 = int(max(0, (fx0 - fw * pad) / W_ * gw))
        y0 = int(max(0, (fy0 - fh * pad) / H_ * gh))
        x1 = int(min(gw, np.ceil((fx0 + fw * (1 + pad)) / W_ * gw)))
        y1 = int(min(gh, np.ceil((fy0 + fh * (1 + pad)) / H_ * gh)))
        busy[y0:y1, x0:x1] = 1.0
        subject[y0:y1, x0:x1] = True
    subject |= sal > 0.6
    gray = crop.mean(axis=2) / 255.0
    zones = []
    for name, zx, zy, zw, zh in ZONES:
        a0, a1 = int(zx * gw), max(int(zx * gw) + 1, int(round((zx + zw) * gw)))
        b0, b1 = int(zy * gh), max(int(zy * gh) + 1, int(round((zy + zh) * gh)))
        part = busy[b0:b1, a0:a1]
        quiet = float(1.0 - min(1.0, part.mean() * 1.6 + (part > 0.6).mean()))
        g0, g1 = int(zy * H_), max(int(zy * H_) + 1, int((zy + zh) * H_))
        h0, h1 = int(zx * W_), max(int(zx * W_) + 1, int((zx + zw) * W_))
        lum = float(gray[g0:g1, h0:h1].mean())
        zones.append({"zone": name, "x": out_len(d, el["x"] + zx * el["w"]), "y": out_len(d, el["y"] + zy * el["h"]),
                      "w": out_len(d, zw * el["w"]), "h": out_len(d, zh * el["h"]), "quiet": round(quiet, 2),
                      "covers_subject": bool(subject[b0:b1, a0:a1].any()),
                      "text_color": "#FFFFFF" if lum < 0.55 else "#05070F"})
    zones.sort(key=lambda z: (z["covers_subject"], -z["quiet"]))
    best = zones[0] if zones and not zones[0]["covers_subject"] else None
    return {"id": el["id"], "page": page, "unit": d.get("unit", "px"), "zones": zones,
            "best": best["zone"] if best else "", "note": "" if best else
            "Toda la foto tiene algo importante: pon el texto sobre una forma o fuera de la foto."}


# ------------------------------------------------------------------ documento y páginas
def _size(size: str, width: float, height: float, unit: str):
    if size:
        p = G.preset_info(size)
        if p is None:
            close = difflib.get_close_matches(size, [x[1] for x in G.PRESETS], n=5, cutoff=0.4)
            raise ToolError(f"No hay ningún tamaño «{size}»." + (f" Parecidos: {_list(close)}." if close else "")
                            + " Todos: " + _list([x[1] for x in G.PRESETS], 40) + ".")
        return p[2], p[3], p[4], p[1]
    if not width or not height:
        raise ToolError("Da un tamaño («size», p. ej. «Instagram cuadrado») o width, height y unit.")
    if unit not in ("px", "mm"):
        raise ToolError("unit: px o mm.")
    return width, height, unit, ""


def new_design(ctx: Ctx, size: str = "", width: float = 0, height: float = 0, unit: str = "px",
               template: str = "", name: str = "", background: str = "", brand: bool = True) -> dict:
    """Un diseño nuevo (el dict), por tamaño con nombre, a medida o desde una plantilla. No abre nada: quien llama
    decide dónde vive (la ventana lo abre; la IA lo guarda como documento del encargo)."""
    if template and not AT.known(template):
        _no_template(template)
    if template and not size and not width:
        size = AT.size(template)
    w, h, u, pname = _size(size, width, height, unit)
    bg = _color(background, "background") if background else "#FFFFFF"
    d = G.new_design(w, h, u, name=name or template or pname or "Diseño sin título", bg=bg)
    if template:
        AT.apply(d, template)
        for els in [d.get("elements", [])] + [pg.get("elements", []) for pg in d.get("pages", [])]:
            for e in els:                           # una plantilla nunca deja una fuente que no está en el equipo
                if e.get("type") == "text" and e.get("font"):
                    e["font"] = installed_font(ctx, e["font"])
        b = ctx.full_brand() if brand else None
        if b:
            for i in range(len(d["pages"])):
                _brand_page(d, i, b)
        if background:
            d["bg"] = bg
            G.sync_page(d)
    return G.ensure_pages(d)


def resize(d, ctx: Ctx, size: str = "", width: float = 0, height: float = 0, unit: str = "") -> dict:
    d = _need(d)
    w, h, u, _n = _size(size, width, height, unit or d.get("unit", "px"))
    nd = G.new_design(w, h, u)
    G.sync_page(d)
    G.reflow(d, nd["w"], nd["h"])
    d.update(unit=nd["unit"], dpi=nd["dpi"])
    return {"page": d.get("page", 0), "select": [], "all_pages": True, "resized": True,
            "document": doc_info(d, -1, ctx.uploads_dir)}


def add_page(d, ctx: Ctx, duplicate: bool = False) -> dict:
    d = _need(d)
    i = G.add_page(d, duplicate)
    return {"page": i, "pages": len(d["pages"]), "select": []}


def go_page(d, ctx: Ctx, page: int) -> dict:
    d = _need(d)
    page = _page(d, page)
    G.set_page(d, page)
    return {"page": page}


def background(d, ctx: Ctx, color: str, page: int = -1) -> dict:
    d = _need(d)
    c = _color(color)
    page = _page(d, page)
    d["pages"][page]["bg"] = c
    if page == d.get("page", 0):
        d["bg"] = c
    return {"page": page, "background": c, "select": [], "all_pages": True}


# ------------------------------------------------------------------ plantillas: huecos, usar y rellenar
def _reading(els: list[dict]) -> list[dict]:
    """En orden de lectura: de arriba abajo (en franjas de un 2 % del alto) y de izquierda a derecha."""
    if not els:
        return []
    H = max(G.bbox(e)[3] for e in els) or 1.0
    return sorted(els, key=lambda e: (round(G.bbox(e)[1] / (0.02 * H)), G.bbox(e)[0]))


def _slots(d: dict, page: int) -> tuple[list[dict], list[dict]]:
    els = d["pages"][page]["elements"]
    texts = _reading([e for e in els if e.get("type") == "text" and not e.get("hidden")])
    frames = _reading([e for e in els if e.get("type") == "image" and e.get("brand") != "logo"])
    return texts, frames


def _slot_info(d: dict, texts: list[dict], frames: list[dict]) -> dict:
    m = min(d["w"], d["h"])
    return {"texts": [{"index": i, "id": e["id"], "text": e.get("text", ""), "size": out_len(d, e.get("size", 0)),
                       "role": "title" if e.get("size", 0) >= 0.06 * m else "body"} for i, e in enumerate(texts)],
            "photos": [{"index": i, "id": e["id"], "empty": not e.get("path"),
                        "aspect": round(e["w"] / max(e["h"], 1e-6), 3)} for i, e in enumerate(frames)]}


def _no_template(template: str):
    close = difflib.get_close_matches(template, AT.names(), n=5, cutoff=0.4)
    raise ToolError(f"No hay ninguna plantilla «{template}»." + (f" Parecidas: {_list(close)}." if close else "")
                    + " Mira graphics.templates.list.")


def template_slots(d, ctx: Ctx, template: str) -> dict:
    """Lo que hay que rellenar en una plantilla: sus textos (con lo que dicen de ejemplo) y sus marcos de foto (con
    su proporción), en orden de lectura. No cambia nada."""
    if not AT.known(template):
        _no_template(template)
    t = new_design(Ctx(), template=template)
    return dict(_slot_info(t, *_slots(t, 0)), template=template, size=AT.size(template),
                pages=len(t["pages"]))


def _brand_page(d: dict, page: int, b: dict) -> None:
    """La marca (fuentes y, si tiene paleta, colores) solo en esa página."""
    from brand_core.apply import apply_graphics
    import brand_core.model as BM
    pg = d["pages"][page]
    tmp = dict(d, pages=[pg], page=0, elements=pg["elements"], bg=pg.get("bg", "#FFFFFF"))
    apply_graphics(tmp, b, recolor=bool(BM.palette(b)))
    pg["bg"] = tmp["pages"][0].get("bg", pg.get("bg"))
    if page == d.get("page", 0):
        d["bg"] = pg["bg"]
    if tmp.get("brand"):
        d["brand"] = tmp["brand"]


def use_template(d, ctx: Ctx, template: str, page: int = -1, brand: bool = True) -> dict:
    """Pone en una página los elementos de una plantilla, adaptada al tamaño del diseño (lo que hubiera en esa página
    se sustituye; Ctrl+Z lo devuelve). Con brand, toma las fuentes y colores de la marca activa."""
    d = _need(d)
    if not AT.known(template):
        _no_template(template)
    pg = _page(d, page)
    before = len(d["pages"])
    keep = d.get("page", 0)
    G.set_page(d, pg)
    AT.apply(d, template)
    G.set_page(d, keep if keep < len(d["pages"]) else pg)
    b = ctx.full_brand() if brand else None
    if b:
        for i in [pg] + list(range(before, len(d["pages"]))):
            _brand_page(d, i, b)
    G.sync_page(d)
    return dict(_slot_info(d, *_slots(d, pg)), page=pg, select=[], all_pages=True, brand=bool(b),
                pages=len(d["pages"]), unit=d.get("unit", "px"))


def fill(d, ctx: Ctx, texts: str = "", photos: str = "", page: int = -1) -> dict:
    """Rellena los huecos de una página en orden de lectura (los de graphics.templates.slots): `texts` separados por
    « | » («-» deja ese como está; «\\n» es salto de línea) y `photos` separadas por comas (ids de LIBRARY o
    «subidos:…»; «-» salta un marco). Cada texto conserva su fuente, color y caja: la letra baja si no cabe."""
    d = _need(d)
    pg = _page(d, page)
    tx, fr = _slots(d, pg)
    want_t = [t.strip().replace("\\n", "\n") for t in texts.split("|")] if texts.strip() else []
    want_p = [p_.strip() for p_ in photos.split(",")] if photos.strip() else []
    if not want_t and not want_p:
        raise ToolError("Da texts (separados por « | ») o photos (separadas por comas).")
    if len(want_t) > len(tx):
        raise ToolError(f"Hay {len(tx)} textos en la página y has dado {len(want_t)}: "
                        + _list(f"{i}: «{e.get('text', '')[:25]}»" for i, e in enumerate(tx)) + ".")
    if len(want_p) > len(fr):
        raise ToolError(f"Hay {len(fr)} marcos de foto en la página y has dado {len(want_p)}.")
    resolved = [(None if s_ in ("", "-") else ctx.use_photo(s_)) for s_ in want_p]   # antes de tocar nada
    changed = []
    for e, t in zip(tx, want_t):
        if t in ("", "-"):
            continue
        e["text"] = t
        e.pop("runs", None)
        G.fit_text(e)
        changed.append(e)
    for e, got in zip(fr, resolved):
        if got is None:
            continue
        e.update(path=got[0], source=got[1], zoom=1.0, fx=0.5, fy=0.5)
        e.pop("orig", None)
        changed.append(e)
    G.sync_page(d)
    return dict(_slot_info(d, tx, fr), page=pg, select=[e["id"] for e in changed], filled=len(changed),
                unit=d.get("unit", "px"))


def write(d, ctx: Ctx, title: str = "", lines: str = "", page: int = -1) -> dict:
    """Un paso grande para el modelo pequeño (29-12-2026): el título y los datos, y PhootFlow los pone. El título va al
    hueco de título más grande; cada línea de `lines` (una por línea), a los huecos de texto que siguen, en orden de
    lectura; lo que no quepa se junta, una línea cada dato, en el último hueco, que crece hacia abajo sin montarse en
    lo de debajo y baja la letra lo justo (sin huecos, un texto nuevo bajo el título); los textos de ejemplo que
    sobren se ocultan (siguen en Capas). Nada se borra."""
    d = _need(d)
    pg = _page(d, page)
    want = [x.strip() for x in str(lines or "").replace("\\n", "\n").split("\n") if x.strip()]
    title = str(title or "").strip()
    if not title and not want:
        raise ToolError("Da title y/o lines (una línea por dato).")
    tx, _fr = _slots(d, pg)
    m = min(d["w"], d["h"])
    titles = [e for e in tx if e.get("size", 0) >= 0.06 * m]
    head = max(titles or tx[:1], key=lambda e: e.get("size", 0), default=None) if title else None
    rest = [e for e in tx if e is not head]
    changed, placed = [], []
    if head is not None:
        head["text"] = title
        head.pop("runs", None)
        G.fit_text(head)
        changed.append(head)
        placed.append({"id": head["id"], "text": title})
    elif title:
        want.insert(0, title)
    used = list(zip(rest, want))
    for e, t in used:
        e["text"] = t
        e.pop("runs", None)
        G.fit_text(e)
        changed.append(e)
        placed.append({"id": e["id"], "text": t})
    extra = want[len(rest):]
    added = []
    bottom = 0.94 * d["h"]
    if extra and used:                      # lo que sobra, una línea más cada uno en el último hueco, que crece hacia
        last = used[-1][0]                  # abajo hasta el margen y baja la letra lo justo
        last["text"] = "\n".join([last["text"]] + extra)
        lx0, ly0, lx1, ly1 = G.bbox(last)
        for o in d["pages"][pg]["elements"]:            # sin pasar por encima de lo que tiene debajo
            if o is last or o.get("hidden"):
                continue
            ox0, oy0, ox1, oy1 = G.bbox(o)
            if oy0 >= ly1 - 1 and ox0 < lx1 and ox1 > lx0 and (ox1 - ox0) * (oy1 - oy0) < 0.5 * d["w"] * d["h"]:
                bottom = min(bottom, oy0 - 0.01 * d["h"])
        last["fit_h"] = max(bottom - last["y"], last.get("h", 0))
        G.fit_text(last)
        placed[-1]["text"] = last["text"]
    elif extra:                             # sin huecos de texto: un texto nuevo debajo del título (o arriba)
        y = (G.bbox(head)[3] + 0.02 * d["h"]) if head is not None else 0.1 * d["h"]
        if bottom - y < 0.08 * d["h"]:
            y = 0.1 * d["h"]
        kw = {k: head[k] for k in ("font", "color", "align") if head is not None and head.get(k)}
        kw.setdefault("color", "#FFFFFF" if _dark(d, pg) else "#05070F")
        el = G.text_el(d, "\n".join(extra), "body", **kw)
        el["w"] = 0.8 * d["w"]
        el["x"] = 0.1 * d["w"]
        el["fit_h"] = bottom - y
        G.fit_text(el)
        el["y"] = y
        d["pages"][pg]["elements"].append(el)
        changed.append(el)
        added.append({"id": el["id"], "text": el["text"]})
    # Los textos de la plantilla que no han recibido nada y siguen con su ejemplo, fuera (como hide_examples).
    G.sync_page(d)
    left = {i["element"] for i in check(d, ctx, pg)["issues"] if i.get("rule") == "template_text" and i.get("element")}
    left |= {e["id"] for e in rest[len(want):] if _norm_text(e.get("text", "")) in template_texts()}
    hidden = []
    for e in d["pages"][pg]["elements"]:
        if e.get("id") in left and not e.get("hidden") and e not in changed:
            e["hidden"] = True
            hidden.append({"id": e["id"], "text": str(e.get("text", ""))[:60]})
    G.sync_page(d)
    return dict(_changed(d, ctx, pg, changed), placed=placed, added=added, hidden=hidden,
                unit=d.get("unit", "px"))


# ------------------------------------------------------------------ crear
def _box(d: dict, el: dict, x=None, y=None, w=None, h=None) -> None:
    for k, val in (("w", w), ("h", h)):
        if val is not None and val <= 0:
            raise ToolError(f"{k} tiene que ser mayor que 0.")
    if x is not None:
        el["x"] = in_len(d, x)
    if y is not None:
        el["y"] = in_len(d, y)
    if el.get("type") == "text":
        if w is not None:
            el["w"] = in_len(d, w)
        if h is not None:
            el["fit_h"] = in_len(d, h)
        G.fit_text(el)
    else:
        if w is not None:
            el["w"] = in_len(d, w)
        if h is not None:
            el["h"] = in_len(d, h)


def _put(d, ctx, el: dict, page: int) -> dict:
    page = _page(d, page)
    d["pages"][page]["elements"].append(el)
    return _changed(d, ctx, page, [el])


def _dark(d: dict, page: int) -> bool:
    return G.qcolor(d["pages"][page].get("bg", "#FFFFFF")).lightness() < 110


def add_text(d, ctx: Ctx, text: str, role: str = "body", x=None, y=None, w=None, max_h=None, font: str = "",
             size=None, color: str = "", bold=None, italic=None, align: str = "", page: int = -1) -> dict:
    d = _need(d)
    pg = _page(d, page)
    if not text.strip():
        raise ToolError("text: está vacío.")
    if w is not None and w <= 0 or max_h is not None and max_h <= 0:
        raise ToolError("w y max_h tienen que ser mayores que 0.")
    kw = {}
    if font:
        kw["font"] = check_font(ctx, font)
    else:
        bf = (ctx.brand or {}).get("title_font" if role == "title" else "body_font") or ""
        if bf:
            kw["font"] = bf
    kw["color"] = _color(color) if color else ("#FFFFFF" if _dark(d, pg) else "#05070F")
    if size is not None:
        if size <= 0:
            raise ToolError("size tiene que ser mayor que 0.")
        kw["size"] = in_len(d, size)
    for k, val in (("bold", bold), ("italic", italic)):
        if val is not None:
            kw[k] = bool(val)
    if align:
        kw["align"] = align
    el = G.text_el(d, text, role, **kw)
    if w is not None:
        el["w"] = in_len(d, w)
        el["x"] = (d["w"] - el["w"]) / 2
    if max_h is not None:
        el["fit_h"] = in_len(d, max_h)
    G.fit_text(el)
    if x is not None:
        el["x"] = in_len(d, x)
    if y is not None:
        el["y"] = in_len(d, y)
    return _put(d, ctx, el, pg)


def add_photo(d, ctx: Ctx, source: str, x=None, y=None, w=None, h=None, into: str = "", page: int = -1) -> dict:
    d = _need(d)
    path, sid = ctx.use_photo(source)
    if into:
        pg, target = find(d, into)
        if target.get("type") != "image":
            raise ToolError(f"«{G.layer_name(target)[:30]}» no es un marco de foto.")
        _editable(target)
        old = copy.deepcopy(target)
        try:
            target.update(path=path, source=sid, zoom=1.0, fx=0.5, fy=0.5)
            target.pop("orig", None)
            _box(d, target, x, y, w, h)
        except ToolError:
            target.clear()
            target.update(old)
            raise
        return _changed(d, ctx, pg, [target])
    pg = _page(d, page)
    iw, ih = ctx.cache.full_size(path)
    aspect = iw / ih if iw and ih else 1.5
    el = G.image_el(d, path, aspect, source=sid)
    if w is not None and h is None:
        h = w / aspect
    elif h is not None and w is None:
        w = h * aspect
    _box(d, el, x, y, w, h)
    if x is None and w is not None:
        el["x"] = (d["w"] - el["w"]) / 2
    if y is None and h is not None:
        el["y"] = (d["h"] - el["h"]) / 2
    return _put(d, ctx, el, pg)


def add_shape(d, ctx: Ctx, shape: str, x=None, y=None, w=None, h=None, fill: str = "", stroke: str = "",
              stroke_w=None, radius=None, page: int = -1) -> dict:
    d = _need(d)
    pg = _page(d, page)
    kw = {}
    if fill:
        kw["fill"] = _color(fill, "fill")
    if stroke:
        kw["stroke"] = _color(stroke, "stroke")
    if stroke_w is not None:
        kw["stroke_w"] = in_len(d, max(0.0, stroke_w))
    if radius is not None:
        kw["radius"] = in_len(d, max(0.0, radius))
    el = G.shape_el(d, shape, **kw)
    _box(d, el, x, y, w, h)
    return _put(d, ctx, el, pg)


def add_qr(d, ctx: Ctx, text: str, x=None, y=None, size=None, color: str = "", background: str = "",
           page: int = -1) -> dict:
    d = _need(d)
    pg = _page(d, page)
    if not text.strip():
        raise ToolError("text: está vacío.")
    fg = _color(color) if color else "#05070F"
    bg = _color(background, "background") if background else "#FFFFFF"
    if size is not None and size <= 0:
        raise ToolError("size tiene que ser mayor que 0.")
    try:
        el = G.qr_el(d, text.strip(), fg, bg)
    except Exception as ex:  # noqa: BLE001
        raise ToolError(f"No se pudo crear el código QR: {ex}") from ex
    el["qr"] = text.strip()
    if size is not None:
        el["w"] = el["h"] = in_len(d, size)
    _box(d, el, x, y)
    return _put(d, ctx, el, pg)


# ------------------------------------------------------------------ cambiar por id
def _edit(d, ctx, eid: str, fn) -> dict:
    d = _need(d)
    page, el = find(d, eid)
    _editable(el)
    fn(el)                                   # valida y cambia (`apply` deshace si falla a medias)
    return _changed(d, ctx, page, [el])


def _text_only(el):
    if el.get("type") != "text":
        raise ToolError(f"«{G.layer_name(el)[:30]}» no es un texto.")


def set_text(d, ctx: Ctx, id: str, text: str) -> dict:
    if not text.strip():                     # vacío = ocultarlo: borrar es de la persona, ocultar se deshace
        _text_only(find(_need(d), id)[1])
        return hide(d, ctx, id)

    def fn(el):
        _text_only(el)
        el["text"] = text
        el.pop("runs", None)
        G.fit_text(el)
    return _edit(d, ctx, id, fn)


def hide(d, ctx: Ctx, id: str) -> dict:
    """Oculta un elemento (texto de ejemplo que sobra, forma que tapa, uno repetido): no se pinta ni se exporta y
    sigue en Capas para que la persona lo vuelva a mostrar o lo borre. La IA no borra nada."""
    def fn(el):
        if el.get("hidden"):
            raise ToolError(f"«{G.layer_name(el)[:30]}» ya está oculto.")
        el["hidden"] = True
    return _edit(d, ctx, id, fn)


def hide_examples(d, ctx: Ctx) -> dict:
    """Oculta de una vez, en todas las páginas, los textos que siguen con el de ejemplo de la plantilla (los que la
    comprobación da por template_text). Siguen en Capas; nada se borra. Para lo que la persona sí quiere, antes
    graphics.el.set_text o graphics.page.fill."""
    d = _need(d)
    ids = {i["element"] for i in check(d, ctx)["issues"] if i.get("rule") == "template_text" and i.get("element")}
    if not ids:
        raise ToolError("No queda ningún texto de ejemplo sin cambiar.")
    G.sync_page(d)
    hidden = []
    for els in [d.get("elements", [])] + [pg.get("elements", []) for pg in d.get("pages", [])]:
        for el in els:
            if el.get("id") in ids and not el.get("hidden"):
                el["hidden"] = True
                if el["id"] not in [h["id"] for h in hidden]:
                    hidden.append({"id": el["id"], "text": str(el.get("text", ""))[:60]})
    G.sync_page(d)
    return {"hidden": hidden, "count": len(hidden), "select": [h["id"] for h in hidden]}


def _spans(text: str, fragment: str, occurrence: int) -> list[tuple[int, int]]:
    """Dónde está el fragmento: todas sus apariciones (occurrence 0) o la n-ésima (desde 1). Sin distinguir
    mayúsculas si tal cual no está."""
    if not fragment:
        raise ToolError("fragment: está vacío.")
    hay, nee = text, fragment
    if fragment not in text:
        hay, nee = text.lower(), fragment.lower()
    found, i = [], hay.find(nee)
    while i >= 0:
        found.append((i, i + len(nee)))
        i = hay.find(nee, i + len(nee))
    if not found:
        raise ToolError(f"«{fragment}» no está en el texto, que dice: «{text[:120]}{'…' if len(text) > 120 else ''}».")
    if occurrence:
        if occurrence > len(found):
            raise ToolError(f"«{fragment}» sale {len(found)} {'vez' if len(found) == 1 else 'veces'}: occurrence "
                            f"de 1 a {len(found)} (0 = todas).")
        return [found[occurrence - 1]]
    return found


def style_text(d, ctx: Ctx, id: str, fragment: str, occurrence: int = 0, bold=None, italic=None, underline=None,
               color: str = "", size=None) -> dict:
    """Da estilo propio (negrita, cursiva, subrayado, color, tamaño) a un trozo de un texto, buscado por lo que dice
    (no por posición). Lo demás del texto no cambia."""
    if bold is None and italic is None and underline is None and not color and size is None:
        raise ToolError("Da al menos uno de bold, italic, underline, color o size.")
    col = _color(color) if color else ""
    if size is not None and size <= 0:
        raise ToolError("size tiene que ser mayor que 0.")

    def fn(el):
        _text_only(el)
        text = el.get("text", "")
        spans = _spans(text, fragment, occurrence)
        chars = []                                         # el formato de cada letra
        for r in G.text_runs(el):
            fmt = {k: r[k] for k in G.RUN_KEYS if k in r}
            chars += [fmt] * len(r.get("t", ""))
        new = {}
        if bold is not None:
            new["b"] = bool(bold)
        if italic is not None:
            new["i"] = bool(italic)
        if underline is not None:
            new["u"] = bool(underline)
        if col:
            new["color"] = col
        if size is not None:
            new["k"] = round(in_len(d, size) / max(float(el.get("size", 1)), 1e-6), 4)
        for a_, b_ in spans:
            for k in range(a_, b_):
                chars[k] = dict(chars[k], **new)
        runs, prev = [], None
        for ch, fmt in zip(text, chars):
            if runs and fmt == prev:
                runs[-1]["t"] += ch
            else:
                runs.append(dict(fmt, t=ch))
                prev = fmt
        G.set_runs(el, runs)
        G.fit_text(el)
    return _edit(d, ctx, id, fn)


def clear_text_styles(d, ctx: Ctx, id: str) -> dict:
    def fn(el):
        _text_only(el)
        if not el.get("runs"):
            raise ToolError(f"«{G.layer_name(el)[:30]}» no tiene trozos con estilo propio.")
        G.set_runs(el, None)
        G.fit_text(el)
    return _edit(d, ctx, id, fn)


def set_box(d, ctx: Ctx, id: str, x=None, y=None, w=None, h=None) -> dict:
    if x is None and y is None and w is None and h is None:
        raise ToolError("Da al menos uno de x, y, w, h.")

    def fn(el):
        before = dict(el)
        _box(d, el, x, y, w, h)
        bx, by, bw, bh = G.bbox(el)
        pw, ph = d["w"], d["h"]
        if bx + bw <= 0 or by + bh <= 0 or bx >= pw or by >= ph or min(bw, bh) <= 1e-4 * max(pw, ph):
            el.clear()
            el.update(before)
            raise ToolError("Así queda fuera de la página o casi sin tamaño. Para quitar algo que sobra, ocúltalo "
                            "(graphics.el.hide).")
    return _edit(d, ctx, id, fn)


def set_rotation(d, ctx: Ctx, id: str, degrees: float) -> dict:
    return _edit(d, ctx, id, lambda el: el.update(rot=float(degrees) % 360.0))


def set_order(d, ctx: Ctx, id: str, to: str) -> dict:
    d = _need(d)
    page, el = find(d, id)
    els = d["pages"][page]["elements"]
    i = next(k for k, e in enumerate(els) if e["id"] == id)
    j = {"front": len(els) - 1, "back": 0, "forward": min(i + 1, len(els) - 1), "backward": max(i - 1, 0)}[to]
    els.insert(j, els.pop(i))
    return {"page": page, "select": [id], "id": id, "index": j, "count": len(els)}


def set_color(d, ctx: Ctx, id: str, color: str, part: str = "auto") -> dict:
    c = _color(color)

    def fn(el):
        t = el.get("type")
        key = part
        if part == "auto":
            key = {"text": "text", "shape": "stroke" if el.get("shape") == "line" else "fill",
                   "vector": "fill"}.get(t)
        if t == "text" and key == "text":
            el["color"] = c
            runs = [dict(r) for r in el.get("runs") or []]
            for r in runs:
                r.pop("color", None)
            if runs:
                G.set_runs(el, runs)
        elif t == "shape" and key in ("fill", "stroke"):
            el.pop("grad", None)
            el[key] = c
        elif t == "vector" and key == "fill":
            for sp in el.get("paths") or []:
                G.set_path_fill(sp, c)
        else:
            raise ToolError(f"«{G.layer_name(el)[:30]}» ({t}) no tiene color de «{part}»: textos = text, formas = "
                            "fill o stroke, vectores y QR = fill.")
    return _edit(d, ctx, id, fn)


def set_font(d, ctx: Ctx, id: str, font: str = "", size=None, bold=None, italic=None, upper=None,
             line=None, spacing=None) -> dict:
    if font:
        check_font(ctx, font)
    if size is not None and size <= 0:
        raise ToolError("size tiene que ser mayor que 0.")

    def fn(el):
        _text_only(el)
        if font:
            el["font"] = font
            for r in el.get("runs") or []:
                r.pop("font", None)
        if size is not None:
            el["size"] = in_len(d, size)
            el.pop("size_max", None)
        for k, val in (("bold", bold), ("italic", italic), ("upper", upper)):
            if val is not None:
                el[k] = bool(val)
        if line is not None:
            el["line"] = float(line)
        if spacing is not None:
            el["spacing"] = float(spacing)
        G.fit_text(el)
    return _edit(d, ctx, id, fn)


def set_align(d, ctx: Ctx, id: str, align: str) -> dict:
    def fn(el):
        if el.get("type") != "text":
            raise ToolError(f"«{G.layer_name(el)[:30]}» no es un texto: para colocarlo usa graphics.el.align.")
        el["align"] = align
    return _edit(d, ctx, id, fn)


def set_opacity(d, ctx: Ctx, id: str, opacity: float) -> dict:
    return _edit(d, ctx, id, lambda el: el.update(opacity=float(opacity)))


def set_crop(d, ctx: Ctx, id: str, zoom=None, fx=None, fy=None) -> dict:
    def fn(el):
        if el.get("type") != "image" or not el.get("path"):
            raise ToolError(f"«{G.layer_name(el)[:30]}» no es una foto.")
        for k, val in (("zoom", zoom), ("fx", fx), ("fy", fy)):
            if val is not None:
                el[k] = float(val)
    return _edit(d, ctx, id, fn)


def set_text_fx(d, ctx: Ctx, id: str, effect: str) -> dict:
    def fn(el):
        _text_only(el)
        old = el.get("tfx") or {}
        el["tfx"] = None if effect == "none" else (dict(old) if old.get("type") == effect else {"type": effect})
    return _edit(d, ctx, id, fn)


def align(d, ctx: Ctx, ids: str, how: str, to: str = "auto") -> dict:
    d = _need(d)
    page, els = parse_ids(d, ids)
    for e in els:
        _editable(e)
    if to == "page" and len(els) > 1:
        for e in els:
            G.align(d, [e], how)
    else:
        G.align(d, els, how)
    return _changed(d, ctx, page, els)


def distribute(d, ctx: Ctx, ids: str, axis: str) -> dict:
    d = _need(d)
    page, els = parse_ids(d, ids, 3)
    for e in els:
        _editable(e)
    G.distribute(els, axis)
    return _changed(d, ctx, page, els)


def group(d, ctx: Ctx, ids: str) -> dict:
    d = _need(d)
    page, els = parse_ids(d, ids, 2)
    gid = G.new_id()
    for e in els:
        e["group"] = gid
    return {"page": page, "select": [e["id"] for e in els], "group": gid, "ids": [e["id"] for e in els]}


def ungroup(d, ctx: Ctx, id: str) -> dict:
    d = _need(d)
    page, el = find(d, id)
    gid = el.get("group")
    if not gid:
        raise ToolError(f"«{G.layer_name(el)[:30]}» no está en ningún grupo.")
    ids = [e["id"] for e in d["pages"][page]["elements"] if e.get("group") == gid]
    for e in d["pages"][page]["elements"]:
        if e.get("group") == gid:
            e.pop("group", None)
    return {"page": page, "select": ids, "ids": ids}


def select(d, ctx: Ctx, ids: str = "") -> dict:
    """Solo comprueba los ids: elegirlos es cosa de la ventana."""
    d = _need(d)
    if not ids.strip():
        return {"page": d.get("page", 0), "select": [], "ids": []}
    page, els = parse_ids(d, ids)
    return {"page": page, "select": [e["id"] for e in els], "ids": [e["id"] for e in els]}


# ------------------------------------------------------------------ fotos: ajustes, sombra para el texto, recortes
SHADE_EDGES = ("auto", "top", "bottom", "left", "right")
CUT_SIDE = 2400       # lado al quitar el fondo (como la ventana)
_GRAD_ANGLE = {"top": 90.0, "bottom": 270.0, "left": 0.0, "right": 180.0}   # c1 (opaco) en ese borde


def _photo(el: dict) -> dict:
    if el.get("type") != "image" or not (el.get("path") or el.get("orig")):
        raise ToolError(f"«{G.layer_name(el)[:30]}» no es una foto.")
    if el.get("brand") == "logo":
        raise ToolError("Eso es el logotipo de la marca: no se retoca.")
    return el


def photo_adjust(d, ctx: Ctx, id: str, bright=None, contrast=None, sat=None, warm=None, vignette=None) -> dict:
    """Ajustes rápidos de una foto (los de «Editar foto › Ajustar»), de -100 a 100 (viñeta, de 0 a 100). Solo cambia
    los que se den; 0 los quita."""
    vals = {"bright": bright, "contrast": contrast, "sat": sat, "warm": warm, "vignette": vignette}
    if all(v is None for v in vals.values()):
        raise ToolError("Da al menos uno de bright, contrast, sat, warm o vignette.")

    def fn(el):
        _photo(el)
        adj = dict(el.get("adj") or {})
        for k, v in vals.items():
            if v is None:
                continue
            v = float(v)
            if abs(v) < 0.5:
                adj.pop(k, None)
            else:
                adj[k] = round(v)
        if adj:
            el["adj"] = adj
        else:
            el.pop("adj", None)
    return _edit(d, ctx, id, fn)


def shade(d, ctx: Ctx, id: str, kind: str = "gradient", color: str = "#05070F", opacity: float = 0.6,
          edge: str = "auto", pad=None) -> dict:
    """Oscurece (o aclara, con un color claro) la zona de un texto para que se lea: una forma lisa detrás de él
    («box») o un degradado editable desde el borde más cercano de la página que pasa por detrás («gradient»). Va justo
    debajo del texto: la foto no cambia."""
    d = _need(d)
    c = _color(color)[:7]
    page, el = find(d, id)
    els = d["pages"][page]["elements"]
    x0, y0, x1, y1 = G.bbox(el)
    W, H = d["w"], d["h"]
    p_ = in_len(d, pad) if pad is not None else (0.35 if kind == "box" else 0.5) * (y1 - y0)
    alpha = "{:02X}".format(max(0, min(255, round(float(opacity) * 255))))
    if kind == "box":
        sh = G.shape_el(d, "rect", fill=c, stroke_w=0.0, radius=min(p_, (y1 - y0) / 2))
        sh.update(x=x0 - p_, y=y0 - p_, w=(x1 - x0) + 2 * p_, h=(y1 - y0) + 2 * p_, opacity=float(opacity))
    elif kind == "gradient":
        side = edge
        if side == "auto":
            near = {"top": y0, "bottom": H - y1, "left": x0, "right": W - x1}
            side = min(("top", "bottom"), key=lambda k: near[k])
        if side not in _GRAD_ANGLE:
            raise ToolError(f"edge: {_list(SHADE_EDGES)}.")
        reach = 0.6                                         # el fundido mide el 60 % del texto (más el aire)
        # parte lisa detrás del texto (del borde hasta pasado el texto) y fundido más allá: dos formas agrupadas
        fade = reach * ((y1 - y0) if side in ("top", "bottom") else (x1 - x0)) + p_
        if side == "top":
            solid, soft = (0, 0, W, y1 + p_), (0, y1 + p_, W, fade)
        elif side == "bottom":
            solid, soft = (0, y0 - p_, W, H - y0 + p_), (0, y0 - p_ - fade, W, fade)
        elif side == "left":
            solid, soft = (0, 0, x1 + p_, H), (x1 + p_, 0, fade, H)
        else:
            solid, soft = (x0 - p_, 0, W - x0 + p_, H), (x0 - p_ - fade, 0, fade, H)
        if min(solid[2], solid[3], soft[2], soft[3]) <= 0:
            raise ToolError("No hay sitio para el degradado en ese borde.")
        gid = G.new_id()
        a1 = G.shape_el(d, "rect", fill=c + alpha, stroke_w=0.0)
        a1.update(x=solid[0], y=solid[1], w=solid[2], h=solid[3], group=gid, name="Sombra para el texto")
        a2 = G.shape_el(d, "rect", fill=c + alpha, stroke_w=0.0)
        a2.update(x=soft[0], y=soft[1], w=soft[2], h=soft[3], group=gid, name="Sombra para el texto (fundido)",
                  grad={"c1": c + alpha, "c2": c + "00", "angle": _GRAD_ANGLE[side]})
        i = els.index(el)
        els[i:i] = [a2, a1]
        G.sync_page(d)
        return _changed(d, ctx, page, [a1, a2], under=el["id"], group=gid)
    else:
        raise ToolError("kind: box o gradient.")
    sh["name"] = "Sombra para el texto"
    els.insert(els.index(el), sh)
    G.sync_page(d)
    return _changed(d, ctx, page, [sh], under=el["id"])


def cut_photo(d, ctx: Ctx, id: str, shapes: str, mode: str = "intersect") -> dict:
    """Recorta una foto con formas, vectores o textos: «intersect» la deja solo dentro de ellos, «subtract» abre su
    hueco. Las formas pasan a la foto (se recuperan con graphics.photo.uncut): todo sigue editable."""
    d = _need(d)
    page, img = find(d, id)
    _photo(img)
    _editable(img)
    pg2, cutters = parse_ids(d, shapes)
    if pg2 != page:
        raise ToolError("La foto y las formas tienen que estar en la misma página.")
    for c in cutters:
        if c is img or c.get("type") not in ("shape", "vector", "text"):
            raise ToolError(f"«{G.layer_name(c)[:30]}» no recorta: valen formas, vectores y textos.")
    x0, y0, x1, y1 = G.bbox(img)
    if not any(G.bbox(c)[0] < x1 and G.bbox(c)[2] > x0 and G.bbox(c)[1] < y1 and G.bbox(c)[3] > y0
               for c in cutters):
        raise ToolError("Las formas no tocan la foto.")
    G.cut_image(img, cutters, mode)
    ids = {c["id"] for c in cutters}
    els = d["pages"][page]["elements"]
    els[:] = [e for e in els if e["id"] not in ids]             # en su sitio: la página activa comparte la lista
    return _changed(d, ctx, page, [img], cuts=len(img.get("cuts") or []))


def uncut_photo(d, ctx: Ctx, id: str) -> dict:
    d = _need(d)
    page, img = find(d, id)
    if not img.get("cuts"):
        raise ToolError(f"«{G.layer_name(img)[:30]}» no tiene recortes.")
    back = G.uncut_image(img)
    els = d["pages"][page]["elements"]
    i = els.index(img)
    els[i + 1:i + 1] = back
    G.sync_page(d)
    return _changed(d, ctx, page, [img] + back)


def _person_model() -> str:
    """Ruta del modelo de personas si ya está en el equipo; "" si no (nunca se descarga desde aquí)."""
    import masks as M
    p = os.path.join(M._CFG.get("model_dir") or "", M.SEG_FILE)
    return p if M._CFG.get("model_dir") and os.path.exists(p) and os.path.getsize(p) > 1_000_000 else ""


def remove_background(d, ctx: Ctx, id: str, method: str = "auto") -> dict:
    """Quita el fondo de una foto: un PNG nuevo en diseños/recortes (el original no se toca) y la foto pasa a usarlo;
    graphics.photo.restore_background la devuelve. Liso («color») y objeto («object», GrabCut) no necesitan nada; las
    personas («person») usan el modelo de segmentación si ya está en el equipo: si no, se dice (nada se descarga)."""
    import masks as M
    d = _need(d)
    page, el = find(d, id)
    _photo(el)
    _editable(el)
    if not ctx.cfg_dir:
        raise ToolError("Quitar el fondo necesita la carpeta de PhootFlow (cfg_dir) para guardar el recorte.")
    M.configure(os.path.join(ctx.cfg_dir, "modelos"))
    src = el.get("orig") or el["path"]
    rgb = G.load_rgb(src, CUT_SIDE)
    if rgb is None:
        raise ToolError(f"No se puede abrir la foto de «{G.layer_name(el)[:30]}».")
    a = rgb[..., :3].astype("uint8")
    used = method
    if method == "auto":
        used = "color" if G._border_stats(a)[1] < 6.0 else ("person" if _person_model() else "object")
    if used == "person":
        if not _person_model():
            raise ToolError("Para recortar personas hace falta el modelo de segmentación (unos 16 MB), y no está en "
                            "este equipo. Descárgalo en Ajustes › IA y modelos, o usa method=object.")
        alpha = G._alpha_person(a)
    elif used == "color":
        alpha = G._alpha_color(a, 18.0)
    elif used == "object":
        alpha = G._alpha_object(a)
    else:
        raise ToolError("method: auto, color, object o person.")
    import cv2
    import numpy as np
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), max(a.shape[:2]) / 1500)
    if float((alpha > 0.5).mean()) < 0.01:
        raise ToolError("No se ha encontrado nada que recortar en esa foto: prueba otro method.")
    out = np.dstack([a, np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)])
    path = G.save_cutout(out, G.cutout_path(ctx.cfg_dir, src, used))
    el["orig"] = src
    el["path"] = path
    return _changed(d, ctx, page, [el], method=used)


def restore_background(d, ctx: Ctx, id: str) -> dict:
    def fn(el):
        if not el.get("orig"):
            raise ToolError(f"«{G.layer_name(el)[:30]}» no tiene el fondo quitado.")
        el["path"] = el.pop("orig")
    return _edit(d, ctx, id, fn)


# ------------------------------------------------------------------ logotipos de la marca
PLACES = ("top-left", "top-right", "bottom-left", "bottom-right", "top-center", "bottom-center", "center")
LOGO_SIDE = 0.18      # ancho de partida de un logo: el 18 % del lado menor de la página
LOGO_EDGE = 0.04      # y como poco a un 4 % del lado menor del borde (5 mm en imprenta), además de su protección


def _logo_rows(ctx: Ctx) -> tuple[dict, list[dict]]:
    b = ctx.full_brand()
    if not b:
        raise ToolError("No hay ninguna marca activa: elígela en el panel Marca de Graphics o en Brand Studio.")
    logos = [lg for lg in b.get("logos") or [] if os.path.isfile((lg.get("asset") or {}).get("path", ""))]
    if not logos:
        raise ToolError(f"La marca «{b.get('name', '')}» no tiene ningún logotipo con su archivo: añádelo en "
                        "Brand Studio › Logotipos.")
    return b, logos


def _logo_min(d: dict, lg: dict) -> float:
    """Ancho mínimo del logo en px del diseño (0 = sin mínimo)."""
    mn = lg.get("min") or {}
    if d.get("unit") == "mm":
        return G.mm_to_px(float(mn.get("mm") or 0), d.get("dpi", G.PRINT_DPI))
    return float(mn.get("px") or 0)


def _clear_pad(d: dict, lg: dict, w: float, h: float) -> float:
    """El área de protección alrededor del logo, en px del diseño (como la mide brand_core.check)."""
    cs = lg.get("clear_space") or {}
    v = float(cs.get("value") or 0)
    ppmm = G.mm_to_px(1.0, d.get("dpi", G.PRINT_DPI)) if d.get("unit") == "mm" else G.SCREEN_DPI / 25.4
    return {"pct": min(w, h) * v / 100.0, "mm": v * ppmm, "x": h * 0.25 * v}.get(cs.get("unit"), 0.0)


def _logo_info(d: dict, lg: dict) -> dict:
    import brand_core.model as BM
    mn = _logo_min(d, lg)
    cs = lg.get("clear_space") or {}
    return {"id": lg["id"], "name": (lg.get("asset") or {}).get("name") or BM.LOGO_VARIANTS.get(lg["variant"], ""),
            "variant": lg["variant"], "background": lg["background"],
            "for": BM.BACKGROUNDS.get(lg["background"], ""), "min_w": out_len(d, mn) if mn else 0,
            "clear_space": {"unit": cs.get("unit", "x"), "value": float(cs.get("value") or 0)}}


def brand_logos(d, ctx: Ctx) -> dict:
    """Los logotipos de la marca activa: variante, para qué fondo sirve cada uno, ancho mínimo en la unidad del
    documento y área de protección."""
    d = _need(d)
    b, logos = _logo_rows(ctx)
    return {"brand": b.get("name", ""), "unit": d.get("unit", "px"), "logos": [_logo_info(d, lg) for lg in logos]}


def _tone_under(d: dict, ctx: Ctx, page: int, box) -> tuple[str, str]:
    """(«light»|«dark», color medio) de lo que hay pintado en la caja de la página."""
    import numpy as np
    from export_formats import qimage_to_array
    view = G.page_views(d)[page]
    img = G.thumbnail(view, ctx.cache, BACK_SIDE)
    a = qimage_to_array(img)[..., :3]
    s = img.width() / view["w"]
    x0, y0, x1, y1 = (int(round(v * s)) for v in box)
    part = a[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3)
    mean = part.mean(axis=0) if len(part) else np.array([255, 255, 255])
    lum = float(_lum(np.array([mean]))[0])
    return ("dark" if lum < 0.35 else "light"), "#{:02X}{:02X}{:02X}".format(*(int(round(v)) for v in mean))


def add_logo(d, ctx: Ctx, place: str = "top-left", x=None, y=None, w=None, logo: str = "",
             page: int = -1) -> dict:
    """Coloca el logotipo de la marca que toca para el fondo de ese sitio, a su tamaño mínimo o más y con su área
    de protección libre del borde. Si la marca no tiene variante para ese fondo, lo dice: un logo nunca se
    recolorea."""
    import brand_core.applications as BA
    import brand_core.model as BM
    d = _need(d)
    pg = _page(d, page)
    b, logos = _logo_rows(ctx)
    if logo:
        lg = next((x_ for x_ in logos if x_["id"] == logo), None)
        if lg is None:
            raise ToolError(f"No hay ningún logotipo «{logo}». Hay: "
                            + _list(f"{x_['id']} ({x_['variant']}, {x_['background']})" for x_ in logos) + ".")
        cands = [lg]
    else:
        order = {"principal": 0, "horizontal": 1, "secundario": 2}
        cands = sorted(logos, key=lambda x_: order.get(x_["variant"], 9))
    first = cands[0]
    got = BA.logo_png(ctx.cfg_dir, b, first)
    if not got:
        raise ToolError(f"No se puede pintar el logotipo «{_logo_info(d, first)['name']}».")
    aspect = got[1]
    W, H = d["w"], d["h"]
    mn = max(_logo_min(d, lg_) for lg_ in cands)
    width = in_len(d, w) if w is not None else max(mn, LOGO_SIDE * min(W, H))
    if width < mn - 0.5:
        raise ToolError(f"El logotipo no puede medir menos de {out_len(d, mn):g} {d.get('unit', 'px')} de ancho "
                        "(tamaño mínimo de la marca).")
    height = width / max(aspect, 1e-6)
    pad = _clear_pad(d, first, width, height)
    edge = max(pad, LOGO_EDGE * min(W, H),
               G.mm_to_px(5.0, d.get("dpi", G.PRINT_DPI)) if d.get("unit") == "mm" else 0.0)
    if x is not None or y is not None:
        lx = in_len(d, x) if x is not None else edge
        ly = in_len(d, y) if y is not None else edge
    else:
        if place not in PLACES:
            raise ToolError(f"place: {_list(PLACES)}.")
        lx = {"left": edge, "right": W - edge - width}.get(place.split("-")[-1], (W - width) / 2)
        ly = {"top": edge, "bottom": H - edge - height}.get(place.split("-")[0], (H - height) / 2)
    tone, mean = _tone_under(d, ctx, pg, (lx, ly, lx + width, ly + height))
    fit = [lg_ for lg_ in cands if lg_["background"] in (tone, "any", "color")]
    if not fit:
        other = [_logo_info(d, x_)["name"] + f" ({BM.BACKGROUNDS.get(x_['background'], '').lower()})" for x_ in logos
                 if x_["background"] in (tone, "any", "color")]
        what = "oscuro" if tone == "dark" else "claro"
        raise ToolError(f"Ahí el fondo es {what} ({mean}) y " + (f"«{_logo_info(d, first)['name']}» es para "
                        f"{BM.BACKGROUNDS.get(first['background'], '').lower()}." if logo else
                        "la marca no tiene ningún logotipo para ese fondo.")
                        + (f" Para fondo {what} hay: {_list(other)}." if other else
                           " No se recolorea un logotipo: crea su variante en Brand Studio › Logotipos, o ponlo "
                           "sobre una zona del otro tono (o una forma lisa debajo)."))
    lg = fit[0]
    got = BA.logo_png(ctx.cfg_dir, b, lg)
    if not got:
        raise ToolError(f"No se puede pintar el logotipo «{_logo_info(d, lg)['name']}».")
    path, aspect = got
    height = width / max(aspect, 1e-6)
    el = G.image_el(d, path, aspect, name="Logotipo", source="brand:" + lg["id"])
    el.update(x=float(lx), y=float(ly), w=float(width), h=float(height), brand="logo", brand_logo=lg["id"],
              brand_bg=mean)
    d["pages"][pg]["elements"].append(el)
    G.sync_page(d)
    return _changed(d, ctx, pg, [el], logo=_logo_info(d, lg), background=tone,
                    clear_space=out_len(d, _clear_pad(d, lg, width, height)))


# ------------------------------------------------------------------ marca y estilo
def use_palette(d, ctx: Ctx, index: int = -1, name: str = "") -> dict:
    import graphics_magic as M
    d = _need(d)
    kit = ctx.brand or {}
    pals = kit.get("palettes") or []
    if not pals:
        raise ToolError("La marca activa no tiene paletas: créalas en el panel Marca o usa graphics.style.apply.")
    if name:
        i = next((k for k, p in enumerate(pals) if p.get("name", "").lower() == name.lower()), None)
        if i is None:
            raise ToolError(f"No hay ninguna paleta «{name}». Hay: {_list(p.get('name', '') for p in pals)}.")
    else:
        i = 0 if index < 0 else index
        if i >= len(pals):
            raise ToolError(f"La paleta {i} no existe: hay {len(pals)} (de 0 a {len(pals) - 1}).")
    pal = pals[i]
    G.sync_page(d)
    M.restyle(d, M.style_from_palette(pal.get("name", ""), pal.get("colors", []), kit.get("title_font", ""),
                                      kit.get("body_font", "")))
    return {"page": d.get("page", 0), "select": [], "all_pages": True, "palette": pal.get("name", ""),
            "document": doc_info(d, -1, ctx.uploads_dir)}


def use_fonts(d, ctx: Ctx) -> dict:
    d = _need(d)
    kit = ctx.brand or {}
    if not (kit.get("title_font") or kit.get("body_font")):
        raise ToolError("La marca activa no tiene fuentes: elígelas en el panel Marca.")
    b = None
    if ctx.cfg_dir:
        import brand_core.kit as BK
        b = BK.active(ctx.cfg_dir)
    n = G.apply_brand(d, b or kit)
    G.ensure_pages(d)
    return {"page": d.get("page", 0), "select": [], "all_pages": True, "changed": n,
            "title_font": kit.get("title_font", ""), "body_font": kit.get("body_font", "")}


def style(d, ctx: Ctx, name: str) -> dict:
    import graphics_magic as M
    d = _need(d)
    G.sync_page(d)
    M.restyle(d, name)
    return {"page": d.get("page", 0), "select": [], "all_pages": True, "style": name,
            "document": doc_info(d, -1, ctx.uploads_dir)}


# ------------------------------------------------------------------ la tabla y el único camino
READ = {
    "graphics.doc.read": read, "graphics.doc.selection": selection, "graphics.brand.read": brand_info,
    "graphics.templates.list": templates, "graphics.uploads.list": uploads, "graphics.page.thumbnail": thumbnail,
    "graphics.doc.check": check, "graphics.photo.text_space": text_space, "graphics.brand.logos": brand_logos,
    "graphics.templates.slots": template_slots,
}
CHANGE = {
    "graphics.doc.resize": resize, "graphics.page.add": add_page, "graphics.page.go": go_page,
    "graphics.page.background": background, "graphics.page.use_template": use_template, "graphics.page.fill": fill, "graphics.page.write": write,
    "graphics.el.add_text": add_text, "graphics.el.add_photo": add_photo, "graphics.el.add_shape": add_shape,
    "graphics.el.add_qr": add_qr,
    "graphics.photo.adjust": photo_adjust, "graphics.photo.shade": shade, "graphics.photo.cut": cut_photo,
    "graphics.photo.uncut": uncut_photo, "graphics.photo.remove_background": remove_background,
    "graphics.photo.restore_background": restore_background,
    "graphics.el.set_text": set_text, "graphics.el.hide": hide, "graphics.page.hide_examples": hide_examples, "graphics.el.style_text": style_text,
    "graphics.el.clear_text_styles": clear_text_styles, "graphics.el.set_box": set_box, "graphics.el.set_rotation": set_rotation,
    "graphics.el.set_order": set_order, "graphics.el.set_color": set_color, "graphics.el.set_font": set_font,
    "graphics.el.set_align": set_align, "graphics.el.set_opacity": set_opacity, "graphics.el.set_crop": set_crop,
    "graphics.el.set_text_fx": set_text_fx, "graphics.el.align": align, "graphics.el.distribute": distribute,
    "graphics.el.group": group, "graphics.el.ungroup": ungroup, "graphics.el.select": select,
    "graphics.brand.add_logo": add_logo, "graphics.brand.use_palette": use_palette, "graphics.brand.use_fonts": use_fonts, "graphics.style.apply": style,
}
TOOLS = {**READ, **CHANGE}
WINDOW_ONLY = ("graphics.doc.selection", "graphics.el.select")   # dependen del lienzo; en segundo plano, vacíos
# `graphics.doc.new` no está aquí: `new_design(ctx, …)` da el dict y quien llama decide dónde vive.


def apply(tool: str, d, ctx: Ctx, **params) -> dict:
    """La herramienta `tool` sobre `d`. Si falla (ToolError u otra cosa), `d` queda exactamente como estaba."""
    fn = TOOLS.get(tool)
    if fn is None:
        raise ToolError(f"No hay ninguna herramienta «{tool}».")
    if tool in READ or d is None:
        return fn(d, ctx, **params)
    keep = copy.deepcopy(d)
    try:
        return fn(d, ctx, **params)
    except BaseException:
        d.clear()
        d.update(keep)
        G.ensure_pages(d)
        raise
