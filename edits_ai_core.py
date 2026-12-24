"""EDITS para la IA (sin Qt ni ventana): leer, comprobar y cambiar el documento de capas de una foto con funciones que
cualquiera puede llamar. Ni IA en la nube ni red: solo los motores y los modelos locales **que ya estén** en el equipo
(si falta uno, se dice; desde aquí nunca se descarga nada).

El patrón es el de `graphics_ai_core`: cada herramienta es `fn(doc, ctx, **params) -> dict` y todo pasa por
`apply(tool, doc, ctx, **params)`: si algo falla (`ToolError`, sin rutas), `doc` queda como estaba. La ventana llama a
la misma función y luego pinta y apunta un paso de Ctrl+Z (`edits_actions.ViewHost`); sin ventana, `Host` guarda el
documento en memoria hasta `save()`.

Posiciones: `x`, `y` y las cajas van de 0 a 1 sobre la foto **como se ve** (con su recorte); 0, 0 es arriba a la
izquierda. Los tamaños, en las unidades de los reguladores de la ventana (% del ancho, % del alto para el texto).

Naturalidad (D-165 y PORTRAIT STUDIO): los topes son los del nivel Beauty y la piel conserva siempre al menos el 65 %
de su textura (`TEXTURE_KEEP`, medido). No hay ninguna herramienta que licúe, ni que cambie la forma de la cara o del
cuerpo, el color de los ojos o de los labios, ni que borre una parte de una persona.
"""
from __future__ import annotations

import copy
import json
import math
import os

import cv2
import numpy as np

import edits_adjust as A
import edits_engine as EE
import engine as E
import masks as M
import studio_ai_core as SAC
import studio_engine as SE
from portrait import retouch as RTC

PROXY_PX = 2048            # como la ventana (`edits.PROXY_PX`): las cuentas del retoque dan lo mismo
LOOK_PX = 1280             # lado de la foto compuesta con que se mide
TEXTURE_KEEP = RTC.TEXTURE_KEEP
TEXTURE_MIN = RTC.TEXTURE_MIN
TOP = RTC.LEVELS["beauty"]                       # nada pasa de este nivel
FACE_CAPS = {k: v for k, v in TOP["portrait"].items() if k != "blush"}
SKIN_MAX = TOP["skin"]["amount"]
RETOUCH = ("skin", "portrait")                   # capas que pueden dejar la piel de plástico
BY_HAND = ("liquify",)                           # lo hace una persona: desde aquí no se toca
IMAGE_EXT = tuple(EE.IMAGE_EXT)
_NEEDS_PERSON = ("person", "face", "skin", "hair", "clothes", "background")


class ToolError(ValueError):
    """Lo que no se puede hacer, dicho para quien lo pidió (qué vale), sin rutas."""


def _list(xs, n: int = 14) -> str:
    return SAC._list(xs, n)


def _r(v, n: int = 1) -> float:
    return round(float(v), n)


def _num(name: str, v, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ToolError(f"{name}: se esperaba un número de {lo:g} a {hi:g}.")
    if not lo <= v <= hi:
        raise ToolError(f"{name}: {v:g} se sale; va de {lo:g} a {hi:g}.")
    return float(v)


def _one(name: str, v, options) -> str:
    if v not in options:
        raise ToolError(f"{name}: «{v}» no vale. Vale: {_list(options, 30)}.")
    return v


def _color(name: str, v: str) -> str:
    s = str(v or "").strip()
    if len(s) != 7 or s[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in s[1:]):
        raise ToolError(f"{name}: un color como «#1A2B3C».")
    return s.lower()


# ------------------------------------------------------------------ modelos locales (nunca se descargan)
def person_ready() -> bool:
    d = M._CFG.get("model_dir") or ""
    return bool(d) and os.path.isfile(os.path.join(d, M.SEG_FILE))


def mesh_ready() -> bool:
    import eyes
    return os.path.isfile(eyes._cfg.get("model_path") or "")


def _need_person(what: str) -> None:
    if not person_ready():
        raise ToolError(f"{what} usa el modelo que separa a las personas y no está en este equipo. Se descarga al usarlo "
                        "por primera vez en la ventana de EDITS; desde aquí no se descarga nada.")


def _need_mesh(what: str) -> None:
    if not mesh_ready():
        raise ToolError(f"{what} usa el modelo de los puntos de la cara y no está en este equipo; desde aquí no se "
                        "descarga nada.")


def _missing_model(lay: dict) -> bool:
    """¿Pintar esta capa necesita un modelo que no está (y lo intentaría descargar)?"""
    k = lay["kind"]
    shapes = (lay.get("mask") or {}).get("shapes", [])
    person = (k == "skin" and lay.get("auto", True)) or k == "portrait" or k in ("speed", "atmosphere", "motion") or \
        (k == "background" and lay.get("detect", "person") == "person") or lay.get("cut") == "person" or \
        any(s.get("type") == "subject" or s.get("type") == "part" and s.get("part") in _NEEDS_PERSON + ("beard",)
            for s in shapes)
    mesh = k == "portrait" or any(s.get("type") == "part" and s.get("part") not in _NEEDS_PERSON for s in shapes)
    return (person and not person_ready()) or (mesh and not mesh_ready())


# ------------------------------------------------------------------ la foto
class Ctx:
    """Lo de fuera que necesitan las herramientas, de una foto.

    path      la foto          folder   su carpeta (ahí se copian las imágenes que se ponen)
    base      su revelado sin recortar, a PROXY_PX   box  el recorte (0..1)   key  clave de las cachés de análisis
    cfg_dir   LIBRARY y referencias
    photo     `photo(ctx, source) -> (ruta, id)` para poner una imagen; por defecto `default_photo`
    """

    def __init__(self, path: str, base: np.ndarray, box=None, cfg_dir: str = "", key: str = "", folder: str = "",
                 photo=None):
        self.path, self.base, self.box = path, base, list(box or [0.0, 0.0, 1.0, 1.0])
        self.folder = folder or os.path.dirname(os.path.abspath(path))
        self.cfg_dir, self.photo = cfg_dir, photo
        self.key = key or path + "#edits"
        f = LOOK_PX / max(base.shape[:2])
        self.small = cv2.resize(base, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else base
        self._seen: dict = {}

    @classmethod
    def open(cls, path: str, cfg_dir: str = "", photo=None) -> tuple["Ctx", dict]:
        """(ctx, documento) de una foto sin ventana: el revelado de Studio si lo tiene, el del documento o el
        automático, igual que al abrirla en EDITS."""
        folder = os.path.dirname(os.path.abspath(path))
        doc = EE.load(folder, path) or EE.new_doc()
        try:
            if SE.load(folder, path) is not None or doc.get("base"):
                s = EE.base_settings(folder, path, doc)
            elif not E.is_raw(path):
                s = dict(EE.ORIGINAL)
            else:
                s = EE.auto_base(SAC.load_proxy(path))
            base = EE.render_base(path, s, full=False, max_px=PROXY_PX, key=path + "#edits")
        except Exception as ex:  # noqa: BLE001 — sin la ruta en el mensaje
            raise ToolError(f"No se pudo abrir «{os.path.basename(path)}» ({type(ex).__name__}).") from None
        if SE.load(folder, path) is None:
            doc["base"] = {k: v for k, v in s.items() if k != "masks" or v}
        return cls(path, base, EE.crop_box(s), cfg_dir, photo=photo), doc

    def look(self, doc: dict, skip=()) -> np.ndarray:
        """La foto compuesta y recortada a LOOK_PX, sin las capas de `skip`. Lo que necesite un modelo que no está o
        tarde un minuto («Mejorar con IA») no se pinta: `hidden` lo dice."""
        d = {"layers": [l for l in doc.get("layers", []) if l["id"] not in skip and not self._hide(l)]}
        k = json.dumps(d["layers"], sort_keys=True, default=str) + str(EE.lama_ready())
        if k not in self._seen:
            self._seen[k] = EE.compose(self.small, d, self.box, self.key + "#mide")[0]
            while len(self._seen) > 4:
                self._seen.pop(next(iter(self._seen)))
        return self._seen[k]

    @staticmethod
    def _hide(lay: dict) -> bool:
        return lay["kind"] == "enhance" or _missing_model(lay)

    def hidden(self, doc: dict) -> list[str]:
        return [l["name"] for l in doc.get("layers", []) if EE._layer_active(l) and self._hide(l)]

    def frame(self) -> tuple[int, int]:
        """(alto, ancho) de lo que se ve, en píxeles de la vista de medir."""
        return EE.apply_crop(self.small, self.box).shape[:2]

    def to_photo(self, x: float, y: float) -> tuple[float, float]:
        """De lo que se ve (0..1) a la foto sin recortar (0..1), donde viven las máscaras y el retoque."""
        x0, y0, x1, y1 = self.box
        return x0 + x * (x1 - x0), y0 + y * (y1 - y0)

    def person(self) -> np.ndarray | None:
        """Dónde hay personas en lo que se ve (0..1), o None si no está el modelo."""
        if not person_ready():
            return None
        pr = EE.person_probs(self.small, self.key + "#mide")
        return None if pr is None else EE.apply_crop(np.clip(1 - pr[..., 0], 0, 1), self.box)

    def use_photo(self, source: str) -> tuple[str, str]:
        try:
            return (self.photo or default_photo)(self, source)
        except ToolError:
            raise
        except ValueError as ex:              # el mismo aviso, venga de quien venga
            raise ToolError(str(ex)) from None


def folder_images(ctx: Ctx) -> list[str]:
    try:
        return sorted(n for n in os.listdir(ctx.folder) if n.lower().endswith(IMAGE_EXT))
    except OSError:
        return []


def default_photo(ctx: Ctx, source: str) -> tuple[str, str]:
    """(ruta, id) de una imagen que se puede poner: «carpeta:<archivo>» (de la carpeta de la foto) o un id de LIBRARY.
    Nunca una ruta suelta, ni una referencia «Solo referencia» (D-254)."""
    import graphics_ai_core as GC            # la misma regla que GRAPHICS para LIBRARY y las referencias
    gctx = GC.Ctx(cfg_dir=ctx.cfg_dir)
    s = str(source or "").strip()
    if not s.lower().startswith("carpeta:"):
        if s.lower().startswith("subidos:") or not s:
            raise ToolError("source: «carpeta:<archivo>» o un id de LIBRARY.")
        return GC.default_photo(gctx, s)
    name = s.split(":", 1)[1].strip()
    if name not in folder_images(ctx):
        raise ToolError(f"No hay ninguna imagen «{name}» en la carpeta de la foto. Hay: "
                        + (_list(folder_images(ctx)) or "ninguna") + ". (Los RAW se revelan antes en STUDIO.)")
    path = os.path.join(ctx.folder, name)
    if GC.is_reference(gctx, path):
        raise ToolError("Esa imagen es una referencia «Solo referencia»: sirve para inspirarse, no se pone en la foto.")
    return path, "carpeta:" + name


# ------------------------------------------------------------------ capas: buscar y contar
def find(doc: dict, id: str) -> dict:
    for l in doc.get("layers", []):
        if l["id"] == str(id or "").strip():
            return l
    have = _list(f"{l['id']} ({l['name']})" for l in doc.get("layers", []))
    raise ToolError(f"No hay ninguna capa «{id}». " + (f"Hay: {have}." if have else "La foto no tiene ninguna."))


def _mine(lay: dict) -> dict:
    if lay["kind"] in BY_HAND:
        raise ToolError(f"«{lay['name']}» cambia la forma y la hizo una persona: desde aquí no se toca.")
    return lay


def boxes(doc: dict, ctx: Ctx) -> dict:
    vis = {"layers": [l for l in doc.get("layers", []) if not Ctx._hide(l)]}
    return EE.layer_boxes(vis, ctx.small.shape, ctx.box)


def mask_text(m: dict | None) -> str:
    if not m:
        return ""
    names = []
    for s in m.get("shapes", []):
        t = s.get("type")
        names.append(EE.PARTS.get(s.get("part"), "") if t == "part" else
                     {"subject": "Sujeto", "all": "Todo", "rect": "Rectángulo", "ellipse": "Elipse"}.get(t, "A mano"))
    return ("todo menos " if m.get("invert") else "") + (" + ".join(dict.fromkeys(names)) or "Pincel")


def layer_info(lay: dict, box=None) -> dict:
    k = lay["kind"]
    d = {"id": lay["id"], "kind": k, "name": lay["name"], "visible": bool(lay.get("visible", True)),
         "opacity": _r(lay.get("opacity", 100)), "blend": lay.get("blend", "normal")}
    if box is not None:
        d["box"] = [_r(v, 3) for v in box]
    if lay.get("mask"):
        d["mask"] = mask_text(lay["mask"])
    if lay.get("clip"):
        d["clip"] = True
    if k == "text":
        d.update({x: lay.get(x) for x in ("text", "font", "size", "color", "x", "y", "anchor", "shadow")})
        if (lay.get("on_path") or {}).get("bend"):
            d["curve"] = lay["on_path"]["bend"]
    elif k in ("image", "logo"):
        d.update(file=os.path.basename(lay.get("path") or ""), **{x: lay.get(x) for x in ("x", "y", "width", "angle", "cut",
                                                                                         "flip", "harmonize")
                                                                 if lay.get(x) is not None})
    elif k == "adjust":
        d.update(adjust=lay.get("adj"), values=adjust_values(lay))
    elif k == "skin":
        d.update(amount=lay.get("amount"), texture=lay.get("texture"))
    elif k == "portrait":
        d.update(values={x: lay.get(x, EE.PORTRAIT_OLD.get(x, EE.PORTRAIT_DEFAULTS[x])) for x in FACE_CAPS})
    elif k == "retouch":
        d.update(operations=len(lay.get("ops", [])))
    elif k == "background":
        d.update(mode=lay.get("mode"), subject=lay.get("detect"))
    return d


def adjust_values(lay: dict) -> dict:
    """Los valores de un ajuste que se pueden cambiar desde aquí, con los nombres de `ADJUST`."""
    p, kind = lay.get("p") or {}, lay.get("adj")
    if kind == "curves":
        return {"points_" + c: points_text(v) for c, v in (p.get("curves") or {}).items() if v != [[0.0, 0.0], [1.0, 1.0]]}
    if kind == "levels":
        lv = (p.get("levels") or {}).get("rgb", [0, 1, 1, 0, 1])
        return {"black": _r(lv[0] * 255), "gamma": _r(lv[1], 2), "white": _r(lv[2] * 255)}
    if kind == "color_balance":
        return {t + "_" + n: _r(v) for t in ("shadows", "mid", "highlights")
                for n, v in zip(("red", "green", "blue"), p.get(t, [0, 0, 0])) if v}
    return {k: v for k, v in p.items() if k in ADJUST.get(kind, {})}


def points_text(pts) -> str:
    return ", ".join(f"{x * 100:g}:{y * 100:g}" for x, y in pts)


# ------------------------------------------------------------------ leer
def read(doc: dict, ctx: Ctx) -> dict:
    """Qué hay en el documento: tamaño y capas de abajo arriba, sin rutas."""
    b = boxes(doc, ctx)
    h, w = out_size(ctx)
    return {"photo": os.path.basename(ctx.path), "width": w, "height": h, "cropped": ctx.box != [0.0, 0.0, 1.0, 1.0],
            "layers": [layer_info(l, b.get(l["id"])) for l in doc.get("layers", [])], "order": "de abajo arriba"}


def out_size(ctx: Ctx) -> tuple[int, int]:
    """(alto, ancho) de lo que se entrega, en píxeles de la foto original."""
    h, w = EE.apply_crop(np.empty(ctx.base.shape[:2], np.uint8), ctx.box).shape
    try:
        fw, fh = E.full_size(ctx.path)
        k = max(1.0, max(fw, fh) / max(ctx.base.shape[:2]))
    except Exception:  # noqa: BLE001
        k = 1.0
    return int(round(h * k)), int(round(w * k))


ZONES = {"top": (0, 0, 1, 1 / 3), "middle": (0, 1 / 3, 1, 2 / 3), "bottom": (0, 2 / 3, 1, 1), "left": (0, 0, 1 / 3, 1),
         "right": (2 / 3, 0, 1, 1), "top-left": (0, 0, .5, 1 / 3), "top-right": (.5, 0, 1, 1 / 3),
         "bottom-left": (0, 2 / 3, .5, 1), "bottom-right": (.5, 2 / 3, 1, 1)}


def busy_map(img: np.ndarray) -> np.ndarray:
    """Cuánto detalle hay en cada punto (0 liso): sobre un sitio con mucho no se lee un texto."""
    L = cv2.cvtColor(np.ascontiguousarray(img, np.float32), cv2.COLOR_RGB2GRAY) * 100
    s = max(img.shape[:2]) / 100
    m = cv2.GaussianBlur(L, (0, 0), s)
    return np.sqrt(np.maximum(cv2.GaussianBlur(L * L, (0, 0), s) - m * m, 0))


def free_zones(img: np.ndarray, faces: list, person: np.ndarray | None) -> list[dict]:
    """Los sitios libres para poner algo, del mejor al peor: sin caras, con poca persona y poco detalle."""
    h, w = img.shape[:2]
    busy, L = busy_map(img), E._luma(img) * 100
    out = []
    for n, (x0, y0, x1, y1) in ZONES.items():
        sl = (slice(int(y0 * h), max(int(y0 * h) + 1, int(y1 * h))), slice(int(x0 * w), max(int(x0 * w) + 1, int(x1 * w))))
        face = sum(max(0, min(x1, f["box"][2]) - max(x0, f["box"][0])) * max(0, min(y1, f["box"][3]) - max(y0, f["box"][1]))
                   for f in faces) / ((x1 - x0) * (y1 - y0)) * 100
        who = float(person[sl].mean()) * 100 if person is not None else None
        d, li = float(busy[sl].mean()), float(np.median(L[sl]))
        score = max(0.0, 100 - 5 * d - 4 * face - (who or 0))
        out.append({"zone": n, "box": [_r(v, 3) for v in (x0, y0, x1, y1)], "free": _r(score, 0), "faces": _r(face),
                    "people": None if who is None else _r(who), "detail": _r(d), "lightness": _r(li, 0),
                    "text_color": "#ffffff" if li < 55 else "#101010"})
    return sorted(out, key=lambda z: -z["free"])


def measure(doc: dict, ctx: Ctx) -> dict:
    """La foto con sus capas en números: caras (solo dónde están: no se reconoce a nadie), personas, sitios libres,
    luz, color y qué pide retoque."""
    img = ctx.look(doc)
    faces = SAC.faces_of(img)
    pe = ctx.person()
    h, w = out_size(ctx)
    out = {"width": w, "height": h, "faces": faces, "people": None if pe is None else _r(pe.mean() * 100),
           "zones": free_zones(img, faces, pe), "tone": SAC.tone_stats(img), "color": SAC.color_stats(img),
           "models": {"people": person_ready(), "face_points": mesh_ready(), "remove": EE.lama_ready()},
           "not_painted": ctx.hidden(doc)}
    if faces and mesh_ready() and person_ready():
        t = EE.retouch_hints(ctx.base, ctx.key)
        out["retouch"] = {"blemishes": t["blemishes"], "undereye": _r(t["undereye"]), "teeth": _r(t["teeth"]),
                          "text": t["texts"]}
    k = texture(doc, ctx)
    if k is not None:
        out["skin_texture"] = k
    return out


# ------------------------------------------------------------------ comprobar
def texture(doc: dict, ctx: Ctx) -> float | None:
    """Textura de la piel que dejan las capas de retoque, solas sobre la foto (1 = toda). None sin retoque o sin piel."""
    lays = [l for l in doc.get("layers", []) if l["kind"] in RETOUCH and EE._layer_active(l) and not Ctx._hide(l)]
    if not lays:
        return None
    skin = EE.skin_mask(ctx.base, {"auto": person_ready(), "strokes": []}, ctx.key) if person_ready() else \
        EE._skin_fallback(ctx.base)
    if mesh_ready() and person_ready():                    # sin ojos, cejas ni labios: ahí no hay poros
        faces = [f for f in M.faces_scaled(ctx.base, ctx.key) if len(f) >= 468]
        clean = EE.blemish_skin(ctx.base, faces, ctx.key) if faces else skin
        skin = clean if (clean > 0.5).sum() >= 400 else skin
    if (skin > 0.5).sum() < 400:
        return None
    lays = [dict(l, clip=False) for l in lays]
    for l in lays:
        l.pop("parent", None)
    seen = ctx.__dict__.setdefault("_textures", {})          # una misma orden lo pregunta dos o tres veces: revelarlo es lo caro
    key = repr((person_ready(), mesh_ready(), lays))
    if key not in seen:
        after = EE.compose(ctx.base, {"layers": lays}, [0.0, 0.0, 1.0, 1.0], ctx.key)[0]
        if len(seen) >= 32:
            seen.clear()
        seen[key] = _r(pores_kept(ctx.base, after, skin), 3)
    return seen[key]


def pores_kept(before: np.ndarray, after: np.ndarray, mask: np.ndarray, sigma: float = 1.5) -> float:
    """Como `portrait.retouch.texture_kept`, pero solo en la piel lisa y con la mediana: en la media de energía mandan
    los bordes (ojos, labios, una sombra) y una piel alisada del todo parecía conservar el 89 %."""
    def fine(x):
        g = cv2.cvtColor(np.ascontiguousarray(x[..., :3], np.float32), cv2.COLOR_RGB2GRAY)
        return g, np.abs(g - cv2.GaussianBlur(g, (0, 0), sigma))
    g, a = fine(before)
    _g, b = fine(after)
    s = cv2.GaussianBlur(g, (0, 0), 4 * sigma)
    edge = np.hypot(cv2.Sobel(s, cv2.CV_32F, 1, 0), cv2.Sobel(s, cv2.CV_32F, 0, 1))
    m = mask > 0.5
    m &= edge <= np.percentile(edge[m], 70)
    e0 = float(np.median(a[m]))
    return 1.0 if e0 < 1e-5 else float(np.median(b[m])) / e0


def _rel_lum(c) -> np.ndarray:
    c = np.asarray(c, np.float32)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def contrast(a, b):
    la, lb = _rel_lum(a), _rel_lum(b)
    return (np.maximum(la, lb) + 0.05) / (np.minimum(la, lb) + 0.05)


SEEN_PX = 1080             # una foto se ve, como mucho, a este lado en el móvil o en redes
TEXT_MIN = 14              # y ahí una letra de menos píxeles de alto no se lee


def _text_seen(doc: dict, ctx: Ctx, lay: dict, img: np.ndarray) -> tuple[float, float] | None:
    """(contraste de las letras con lo que tienen alrededor, alto en píxeles a SEEN_PX)."""
    h, w = img.shape[:2]
    plain = EE.text_rgba((h, w), dict(lay, shadow=False))
    if plain is None:
        return None
    ink = plain[0][..., 3] > 0.6
    if ink.sum() < 4:
        return None
    px = float(lay.get("size", 3)) / 100 * h
    ring = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=max(1, int(px * 0.08))) > 0
    ring &= ~(plain[0][..., 3] > 0.02)
    if not ring.any():
        return None
    r = contrast(np.median(img[ink], 0), img[ring])
    return float(np.percentile(r, 25)), px * SEEN_PX / max(h, w)


def _out(b, lo: float = -0.002, hi: float = 1.002) -> float:
    """Qué parte (0..1) de una caja cae fuera de la foto."""
    a = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    if b[0] >= lo and b[1] >= lo and b[2] <= hi and b[3] <= hi:
        return 0.0
    iw, ih = max(0.0, min(1, b[2]) - max(0, b[0])), max(0.0, min(1, b[3]) - max(0, b[1]))
    return 1 - iw * ih / a


FACE_KEEP = 0.90           # de una cara, lo menos que tiene que quedar fuera de un cambio de fondo


def face_kept(ctx: Ctx, alpha: np.ndarray) -> float:
    """De la cara peor parada, qué parte deja `alpha` (0..1, foto entera) como sujeto. 1 = no hay caras. Cuentan las de
    un tamaño parecido a la mayor: un cartel con una cara al fondo puede desenfocarse."""
    h, w = alpha.shape[:2]
    masks = []
    if mesh_ready():
        for f in M.faces_scaled(ctx.base, ctx.key):
            if len(f) >= 468:
                p = f[M.FACE_OVAL] * [w / ctx.base.shape[1], h / ctx.base.shape[0]]
                one = np.zeros((h, w), np.uint8)
                cv2.fillPoly(one, [np.round(p).astype(np.int32)], 1)
                masks.append(one > 0)
    if not masks:                                          # sin puntos de la cara: el óvalo dentro de su caja
        for f in SAC.faces_of(ctx.small):
            x0, y0, x1, y1 = f
            one = np.zeros((h, w), np.uint8)
            cv2.ellipse(one, (int((x0 + x1) / 2 * w), int((y0 + y1) / 2 * h)),
                        (max(1, int((x1 - x0) * 0.4 * w)), max(1, int((y1 - y0) * 0.45 * h))), 0, 0, 360, 1, -1)
            masks.append(one > 0)
    big = max((int(m.sum()) for m in masks), default=0)
    return min((float((alpha[m] > 0.5).mean()) for m in masks if m.sum() >= max(20, 0.12 * big)), default=1.0)


def _cover(b, f) -> float:
    """Qué parte de la cara `f` tapa la caja `b`."""
    iw, ih = max(0.0, min(b[2], f[2]) - max(b[0], f[0])), max(0.0, min(b[3], f[3]) - max(b[1], f[1]))
    return iw * ih / max(1e-9, (f[2] - f[0]) * (f[3] - f[1]))


def check(doc: dict, ctx: Ctx) -> dict:
    """Lo que está mal en el montaje o en el retoque, con la capa y la cifra."""
    out = []

    def add(rule, sev, text, lay=None, **kw):
        out.append({"rule": rule, "severity": sev, "text": text, **({"layer": lay["id"]} if lay else {}), **kw})
    img, plain = ctx.look(doc), EE.apply_crop(ctx.small, ctx.box)
    live = [l for l in doc.get("layers", []) if EE._layer_active(l)]
    b, faces = boxes(doc, ctx), SAC.faces_of(plain)
    fonts = EE.list_fonts()
    oh, ow = out_size(ctx)
    for l in live:
        n, k = l["name"], l["kind"]
        if k in ("image", "logo") and not os.path.isfile(l.get("path") or ""):
            add("missing_image", "error", f"«{n}»: ya no está su imagen.", l)
            continue
        if k in ("text", "image", "logo"):
            if l["id"] not in b:
                if not Ctx._hide(l):
                    add("off_canvas", "error", f"«{n}» está entera fuera de la foto: no se ve.", l)
                continue
            bx = b[l["id"]]
            o = _out(bx)
            if o >= 0.999:
                add("off_canvas", "error", f"«{n}» está entera fuera de la foto: no se ve.", l)
                continue
            if o > 0 and k != "image":
                add("off_canvas", "error", f"«{n}» se sale de la foto y sale cortado ({o * 100:.0f} %).", l, value=_r(o * 100))
            elif o > 0.05:
                add("off_canvas", "info", f"«{n}» se sale de la foto en un {o * 100:.0f} %.", l, value=_r(o * 100))
            hid = max([_cover(bx, f["box"]) for f in faces] or [0])
            if hid > 0.15 and l.get("blend", "normal") == "normal" and l.get("opacity", 100) > 40:
                add("covers_face", "warn", f"«{n}» tapa una cara ({hid * 100:.0f} %).", l, value=_r(hid * 100))
        if k == "text":
            if l.get("font") not in fonts:
                add("font", "warn", f"«{n}»: la fuente «{l.get('font')}» no está en este equipo; se pinta con otra.", l)
            seen = _text_seen(doc, ctx, l, img)
            if seen:
                c, px = seen
                if c < 3:
                    add("contrast", "error" if c < 2 else "warn", f"«{n}» se lee mal: contraste {c:.1f} con lo que tiene "
                        "debajo (hace falta 3). Cambia el color, el sitio o pon sombra.", l, value=_r(c))
                if px < TEXT_MIN:
                    add("small_text", "warn", f"«{n}» es muy pequeño: {px:.0f} px de alto en una pantalla de móvil "
                        f"(mínimo {TEXT_MIN}).", l, value=_r(px))
        elif k == "image" and not l.get("quad"):
            iw = _width_px(l["path"])
            up = float(l.get("width", 40)) / 100 * ow / iw if iw else 0
            if up > 1.5:
                add("low_res", "warn", f"«{n}» se agranda {up:.1f} veces: saldrá blanda.", l, value=_r(up))
            import edits_smart as ES
            if ES.state(l) == "modified":
                add("outdated", "info", f"«{n}»: su original ha cambiado desde que se puso.", l)
        elif k in BY_HAND:
            add("shape", "info", f"«{n}» cambia la forma: lo hizo una persona, no se toca desde aquí.", l)
        elif k == "portrait":
            over = [EE.PORTRAIT_LABELS[x] for x, top in FACE_CAPS.items()
                    if float(l.get(x, EE.PORTRAIT_OLD.get(x, EE.PORTRAIT_DEFAULTS[x])) or 0) > top]
            if over:
                add("overdone", "warn", f"«{n}» pasa del tope natural en {_list(over)}.", l)
    texts = [l for l in live if l["kind"] == "text" and l["id"] in b]
    for i, l in enumerate(texts):
        for m in texts[i + 1:]:
            if _cover(b[l["id"]], b[m["id"]]) > 0.1:
                add("overlap", "warn", f"«{l['text'][:20]}» y «{m['text'][:20]}» se pisan.", m)
    for l in live:
        if l["kind"] == "background" and l.get("detect") != "color":
            a = EE.subject_alpha(ctx.small, l, ctx.key + "#mide")[0]
            k = 1.0 if a is None else face_kept(ctx, a)
            if k < FACE_KEEP:
                add("face_in_background", "error", f"«{l['name']}» trata como fondo el {(1 - k) * 100:.0f} % de una cara.", l,
                    value=_r((1 - k) * 100))
    kept = texture(doc, ctx)
    if kept is not None and kept < TEXTURE_KEEP:
        add("plastic_skin", "error", f"La piel ha perdido demasiada textura: queda el {kept * 100:.0f} % (mínimo "
            f"{TEXTURE_KEEP * 100:.0f} %).", value=_r(kept * 100))
    t0, t1 = SAC.tone_stats(plain), SAC.tone_stats(img)
    for k, name in (("clipped_highlights", "quemado"), ("clipped_shadows", "negro sin detalle")):
        adj = [l for l in live if l["kind"] in ("adjust", "rays", "light")]
        if adj and t1[k] - t0[k] > 2:
            add(k, "warn", f"Con los ajustes hay más {name}: {t1[k]:.1f} % (antes, {t0[k]:.1f} %).", value=t1[k])
    skip = ctx.hidden(doc)
    if skip:
        add("not_measured", "info", f"Sin medir, porque aquí no se pintan: {_list(skip)}.")
    order = {"error": 0, "warn": 1, "info": 2}
    out.sort(key=lambda i: order[i["severity"]])
    return {"ok": not any(i["severity"] == "error" for i in out), "issues": out, "skin_texture": kept}


def _width_px(path: str) -> int:
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.width
    except Exception:  # noqa: BLE001
        return 0


# ------------------------------------------------------------------ ajustes: nombres y límites (los de sus reguladores)
_P100 = (-100, 100)
ADJUST = {
    "brightness": {"brightness": (-150, 150), "contrast": (-50, 100)},
    "levels": {"black": (0, 253), "gamma": (0.1, 9.99), "white": (2, 255)},
    "curves": {},
    "exposure": {"exposure": (-5, 5), "offset": (-0.5, 0.5), "gamma": (0.01, 9.99)},
    "vibrance": {"vibrance": _P100, "saturation": _P100},
    "hue_sat": {"hue": (-180, 180), "saturation": _P100, "lightness": _P100},
    "color_balance": {"red": _P100, "green": _P100, "blue": _P100},
    "black_white": {}, "invert": {}, "solid": {"color": ""},
    "photo_filter": {"color": "", "density": (0, 100)},
    "posterize": {"levels": (2, 255)}, "threshold": {"level": (1, 255)},
    "clarity": {"amount": (-30, 100), "radius": (0.3, 8)},               # muy negativa, alisa la piel sin medida
    "dehaze": {"amount": _P100},
    "grain": {"amount": (0, 100), "size": (0.4, 4), "rough": (0, 100)},
    "relight": {"x": (0, 1), "y": (0, 1), "color": "", "intensity": (0, 200), "radius": (3, 120), "ambient": _P100,
                "relief": (0, 100)},
    "look": {"look": "", "amount": (0, 150)},
    "sharpen": {"amount": (0, 200), "radius": (0.3, 4), "threshold": (0, 20)},
    "vignette": {"amount": _P100, "midpoint": (0, 100), "roundness": _P100, "feather": (0, 100)},
    "hair": {"smooth": (0, 100), "shine": (0, 100), "define": (0, 100)},  # sin «densidad»: rellenaría pelo que no hay
}
MASK_ZONES = ("all", "subject", "background", "face", "skin", "hair", "clothes", "beard", "lips", "teeth", "eyes", "iris",
              "brows", "rect", "ellipse")
CUTS = tuple(EE.CUTS)
BLENDS = tuple(A.BLEND_MODES)
ANCHORS = tuple(EE.ANCHORS)
CHANNELS = {"all": "rgb", "red": "r", "green": "g", "blue": "b"}
TONES = {"shadows": "shadows", "midtones": "mid", "highlights": "highlights"}
FEATHER = 0.01


def _done(doc: dict, ctx: Ctx, step: str, lay: dict | None = None, **extra) -> dict:
    EE.normalize(doc)
    out = {"step": step, **extra}
    if lay is not None:
        out["layer"] = layer_info(lay, boxes(doc, ctx).get(lay["id"]))
    return out


def _wanted(params: dict) -> dict:
    got = {k: v for k, v in params.items() if v is not None}
    if not got:
        raise ToolError(f"Falta qué cambiar: {_list(params, 30)}.")
    return got


# ------------------------------------------------------------------ capas
def _above(doc: dict, above: str) -> str | None:
    """Encima de esa capa; vacío = lo más arriba (bajo los textos)."""
    if above:
        lay = find(doc, above)
        if lay["kind"] in EE.OVERLAY:
            raise ToolError("above: los textos y logos van siempre encima de todo; elige otra capa.")
        return lay["id"]
    pix = [l for l in doc["layers"] if l["kind"] not in EE.OVERLAY]
    return pix[-1]["id"] if pix else None


def add_image(doc: dict, ctx: Ctx, source: str, x: float = 0.5, y: float = 0.5, width: float = 40, angle: float = 0,
              cut: str = "none", harmonize: float = 0, above: str = "") -> dict:
    """Pone una imagen encima de la foto (se copia junto a la sesión: el original no se toca)."""
    vals = {"x": _num("x", x, -0.5, 1.5), "y": _num("y", y, -0.5, 1.5), "width": _num("width", width, 1, 150),
            "angle": _num("angle", angle, -180, 180), "cut": _one("cut", cut, CUTS)}
    harmonize = _num("harmonize", harmonize, 0, 100)
    if cut == "person":
        _need_person("Quitar el fondo a una persona")
    ref = _above(doc, above)
    path, _sid = ctx.use_photo(source)
    if not path.lower().endswith(IMAGE_EXT):
        raise ToolError("Un RAW no se puede poner como capa: antes hay que revelarlo en STUDIO.")
    try:
        copy_ = EE.import_image(ctx.folder, path)
    except OSError:
        raise ToolError("No se pudo copiar la imagen junto a la foto.") from None
    lay = EE.add_layer(doc, "image", above=ref, path=copy_, anchor="mm", **vals)
    if harmonize:
        lay["harmonize"] = harmonize
    lay["name"] = "Imagen: " + os.path.splitext(os.path.basename(path))[0]
    import edits_smart as ES
    ES.make_smart(lay, path)
    return _done(doc, ctx, "Añadir imagen", lay)


def _font(name: str) -> str:
    fonts = EE.list_fonts()
    if name in fonts:
        return name
    low = str(name or "").strip().casefold()
    same = [f for f in fonts if f.casefold() == low]
    if same:
        return same[0]
    near = [f for f in fonts if low and low.split()[0] in f.casefold()]
    raise ToolError(f"font: «{name}» no está en este equipo. " + (f"Parecidas: {_list(near)}." if near else
                                                                 "Mira edits.fonts.list."))


def _text(v: str) -> str:
    v = str(v or "").strip("\n")
    if not v.strip():
        raise ToolError("text: está vacío.")
    return v


def add_text(doc: dict, ctx: Ctx, text: str, x: float = 0.5, y: float = 0.9, size: float = 6, font: str = "Arial",
             color: str = "#ffffff", anchor: str = "mm", shadow: bool = True, curve: float = 0) -> dict:
    vals = {"text": _text(text), "x": _num("x", x, 0, 1), "y": _num("y", y, 0, 1), "size": _num("size", size, 0.5, 20),
            "font": _font(font), "color": _color("color", color), "anchor": _one("anchor", anchor, ANCHORS),
            "shadow": bool(shadow)}
    curve = _num("curve", curve, -100, 100)
    lay = EE.add_layer(doc, "text", **vals)
    if curve:
        lay["on_path"] = {"bend": curve}
    return _done(doc, ctx, "Nueva capa: texto", lay)


def set_text(doc: dict, ctx: Ctx, id: str, text: str | None = None, size: float | None = None, font: str | None = None,
             color: str | None = None, shadow: bool | None = None, curve: float | None = None) -> dict:
    lay = find(doc, id)
    if lay["kind"] != "text":
        raise ToolError(f"«{lay['name']}» no es un texto.")
    for k, v in _wanted({"text": text, "size": size, "font": font, "color": color, "shadow": shadow, "curve": curve}).items():
        if k == "text":
            lay["text"] = _text(v)
            lay.pop("runs", None)                      # el formato por tramos era de las letras de antes
        elif k == "size":
            lay["size"] = _num("size", v, 0.5, 20)
        elif k == "font":
            lay["font"] = _font(v)
        elif k == "color":
            lay["color"] = _color("color", v)
        elif k == "shadow":
            lay["shadow"] = bool(v)
        else:
            bend = _num("curve", v, -100, 100)
            if bend:
                lay["on_path"] = dict(lay.get("on_path") or {}, bend=bend)
            else:
                lay.pop("on_path", None)
    return _done(doc, ctx, "Cambiar el texto", lay)


def place(doc: dict, ctx: Ctx, id: str, x: float | None = None, y: float | None = None, width: float | None = None,
          angle: float | None = None, flip: bool | None = None, anchor: str | None = None) -> dict:
    """Mueve, agranda o gira una imagen, un logo o un texto."""
    lay = find(doc, id)
    k = lay["kind"]
    if k not in ("image", "logo", "text"):
        raise ToolError(f"«{lay['name']}» no tiene sitio propio: solo se mueven imágenes, logos y textos.")
    if lay.get("quad"):
        raise ToolError(f"«{lay['name']}» está deformada a mano (Ctrl+T): se mueve en la ventana.")
    got = _wanted({"x": x, "y": y, "width": width, "angle": angle, "flip": flip, "anchor": anchor})
    if k == "text" and set(got) & {"width", "angle", "flip"}:
        raise ToolError("Un texto no tiene width, angle ni flip: su tamaño se cambia con edits.text.set (size).")
    lo, hi = (0, 1) if k != "image" else (-0.5, 1.5)
    for n, v in got.items():
        lay[n] = _num(n, v, lo, hi) if n in "xy" else _num(n, v, 1, 150 if k == "image" else 60) if n == "width" else \
            _num(n, v, -180, 180) if n == "angle" else bool(v) if n == "flip" else _one("anchor", v, ANCHORS)
    return _done(doc, ctx, "Mover o transformar", lay)


def set_image(doc: dict, ctx: Ctx, id: str, cut: str | None = None, harmonize: float | None = None,
              shadow: float | None = None, shadow_size: float | None = None, shadow_distance: float | None = None,
              shadow_angle: float | None = None) -> dict:
    """Quitar el fondo de una imagen, igualar su luz y color con la foto y su sombra."""
    lay = find(doc, id)
    if lay["kind"] != "image":
        raise ToolError(f"«{lay['name']}» no es una imagen.")
    got = _wanted({"cut": cut, "harmonize": harmonize, "shadow": shadow, "shadow_size": shadow_size,
                   "shadow_distance": shadow_distance, "shadow_angle": shadow_angle})
    if "cut" in got:
        if _one("cut", cut, CUTS) == "person":
            _need_person("Quitar el fondo a una persona")
        lay["cut"] = cut
    if "harmonize" in got:
        lay["harmonize"] = _num("harmonize", harmonize, 0, 100)
    if any(k.startswith("shadow") for k in got):
        fx = lay.setdefault("fx", {})
        sh = dict(EE.FX_DEFAULTS["shadow"], **fx.get("shadow", {}))
        for k, f, lo, hi in (("shadow", "opacity", 0, 100), ("shadow_size", "size", 0, 8),
                             ("shadow_distance", "distance", 0, 10), ("shadow_angle", "angle", -180, 180)):
            if k in got:
                sh[f] = _num(k, got[k], lo, hi)
        sh["on"] = sh["opacity"] > 0
        fx["shadow"] = sh
    return _done(doc, ctx, "Imagen: " + _list(got), lay)


def set_layer(doc: dict, ctx: Ctx, id: str, opacity: float | None = None, blend: str | None = None,
              visible: bool | None = None, name: str | None = None) -> dict:
    lay = _mine(find(doc, id))
    got = _wanted({"opacity": opacity, "blend": blend, "visible": visible, "name": name})
    if "opacity" in got:
        lay["opacity"] = round(_num("opacity", opacity, 0, 100))
    if "blend" in got:
        lay["blend"] = _one("blend", blend, BLENDS)
    if "visible" in got:
        lay["visible"] = bool(visible)
    if "name" in got:
        lay["name"] = _text(name).replace("\n", " ")[:80]
    return _done(doc, ctx, "Capa: " + _list({"opacity": "opacidad", "blend": "fusión", "visible": "ver u ocultar",
                                            "name": "nombre"}[k] for k in got), lay)


def order(doc: dict, ctx: Ctx, id: str, to: str) -> dict:
    """Sube o baja una capa. Los textos y logos van siempre encima de las demás; lo de un grupo, dentro de él."""
    _one("to", to, ("up", "down", "top", "bottom"))
    EE.normalize(doc)
    lay = find(doc, id)
    over = lay["kind"] in EE.OVERLAY
    same = [l for l in doc["layers"] if (l["kind"] in EE.OVERLAY) == over and l.get("parent") == lay.get("parent")]
    i = same.index(lay)
    j = {"up": i + 1, "down": i - 1, "top": len(same) - 1, "bottom": 0}[to]
    j = max(0, min(len(same) - 1, j))
    if i != j:
        same.insert(j, same.pop(i))
        top = [l for l in doc["layers"] if l not in same]
        if lay.get("parent"):                              # normalize junta cada grupo con los suyos, en este orden
            doc["layers"] = same + top
        else:
            kids = [l for l in top if l.get("parent")]
            rest = [l for l in top if not l.get("parent")]
            doc["layers"] = kids + (rest + same if over else same + rest)
    return _done(doc, ctx, "Ordenar capas", lay)


def clip(doc: dict, ctx: Ctx, id: str, on: bool = True) -> dict:
    """Recorta una imagen o un ajuste a la imagen que tiene justo debajo (solo se ve donde está ella)."""
    lay = find(doc, id)
    if lay["kind"] not in EE.CLIPPABLE:
        raise ToolError(f"«{lay['name']}» no se puede recortar a otra: solo ajustes, imágenes y pinturas.")
    if not on:
        lay.pop("clip", None)
        return _done(doc, ctx, "Soltar máscara de recorte", lay)
    pix = [l for l in doc["layers"] if l["kind"] not in EE.OVERLAY and l.get("parent") == lay.get("parent")
           and l["kind"] != "group"]
    for l in reversed(pix[:pix.index(lay)]):
        if l["kind"] in EE.CLIP_BASES and not l.get("clip"):
            lay["clip"] = True
            return _done(doc, ctx, "Recortar a " + l["name"], lay)
        if not (l.get("clip") and l["kind"] in EE.CLIPPABLE):
            break
    raise ToolError("Para recortarla, justo debajo tiene que haber una imagen.")


# ------------------------------------------------------------------ máscaras
def _shape(ctx: Ctx, zone: str, box: str = "") -> dict:
    _one("zone", zone, MASK_ZONES)
    if zone in ("rect", "ellipse"):
        x0, y0, x1, y1 = _box(box)
        a, b = ctx.to_photo(x0, y0), ctx.to_photo(x1, y1)
        return {"type": zone, "op": "add", "box": [round(v, 5) for v in (*a, *b)]}
    if box:
        raise ToolError("box solo vale con zone rect o ellipse.")
    if zone == "all":
        return {"type": "all", "op": "add"}
    if zone in _NEEDS_PERSON + ("subject", "beard"):
        _need_person(f"La máscara «{zone}»")
    if zone not in _NEEDS_PERSON + ("subject",):
        _need_mesh(f"La máscara «{zone}»")
    return {"type": "subject", "op": "add"} if zone == "subject" else {"type": "part", "part": zone, "op": "add"}


def _box(text: str) -> list[float]:
    try:
        v = [float(p) for p in str(text).replace(";", ",").split(",")]
    except ValueError:
        v = []
    if len(v) != 4 or not all(math.isfinite(a) and 0 <= a <= 1 for a in v) or v[2] - v[0] < 0.002 or v[3] - v[1] < 0.002:
        raise ToolError("box: izquierda, arriba, derecha, abajo; de 0 a 1 sobre la foto como se ve.")
    return v


def _mask(ctx: Ctx, zone: str, box: str = "", invert: bool = False, edge: float = 0) -> dict:
    m = {"shapes": [_shape(ctx, zone, box)], "feather": _num("edge", edge, 0, 10) / 100}
    a = EE.selection_mask(ctx.small.shape, m, ctx.small, ctx.key + "#mide")
    if float(a.max()) < 0.3 or float(a.mean()) < 0.0002:
        raise ToolError(f"No se encuentra «{zone}» en la foto: la máscara no cogería nada.")
    if invert:
        m["invert"] = True
    return m


def set_mask(doc: dict, ctx: Ctx, id: str, zone: str, box: str = "", invert: bool = False, edge: float = 0) -> dict:
    lay = _mine(find(doc, id))
    if lay["kind"] in EE.OVERLAY or lay["kind"] == "group":
        raise ToolError("Los textos, los logos y los grupos no llevan máscara.")
    lay["mask"] = _mask(ctx, zone, box, invert, edge)
    return _done(doc, ctx, "Máscara: " + mask_text(lay["mask"]), lay)


def clear_mask(doc: dict, ctx: Ctx, id: str) -> dict:
    lay = _mine(find(doc, id))
    lay.pop("mask", None)
    return _done(doc, ctx, "Quitar la máscara", lay)


# ------------------------------------------------------------------ ajustes
def _adjust(ctx: Ctx, lay: dict, params: dict, points: str = "", channel: str = "all", tone: str = "midtones") -> None:
    kind, p = lay["adj"], lay["p"]
    specs = ADJUST[kind]
    got = {k: v for k, v in params.items() if v is not None}
    bad = [k for k in got if k not in specs]
    if bad:
        raise ToolError(f"{_list(bad)} no es de «{kind}». Vale: {_list(specs) or ('points, channel' if kind == 'curves' else 'nada: no tiene opciones')}.")
    if points and kind != "curves":
        raise ToolError("points solo vale con adjust curves.")
    for k, v in got.items():
        got[k] = _color(k, v) if k == "color" else _one("look", v, tuple(A.LOOKS)) if k == "look" else _num(k, v, *specs[k])
    if kind == "curves":
        if points:
            try:
                pts = SAC.parse_points(points)
            except ValueError as ex:
                raise ToolError(str(ex)) from None
            p["curves"][CHANNELS[_one("channel", channel, tuple(CHANNELS))]] = [list(q) for q in pts]
    elif kind == "levels":
        lv = p["levels"]["rgb"]
        for i, (k, d) in enumerate((("black", 255), ("gamma", 1), ("white", 255))):
            if k in got:
                lv[i] = got[k] / d
        if lv[2] - lv[0] < 2 / 255:
            raise ToolError("black tiene que quedar por debajo de white.")
    elif kind == "color_balance":
        v = p[TONES[_one("tone", tone, tuple(TONES))]]
        for i, k in enumerate(("red", "green", "blue")):
            if k in got:
                v[i] = got[k]
    else:
        if kind == "relight" and set(got) & {"x", "y"}:
            x0, y0, x1, y1 = ctx.box
            now = {"x": (p["x"] - x0) / (x1 - x0), "y": (p["y"] - y0) / (y1 - y0)}
            got["x"], got["y"] = ctx.to_photo(got.get("x", now["x"]), got.get("y", now["y"]))
        p.update({k: int(v) if k in ("levels", "level") else v for k, v in got.items()})


def add_adjust(doc: dict, ctx: Ctx, adjust: str, zone: str = "all", box: str = "", invert: bool = False,
               edge: float = 0, above: str = "", points: str = "", channel: str = "all", tone: str = "midtones",
               **params) -> dict:
    """Una capa de ajuste, de toda la foto o solo de una zona."""
    _one("adjust", adjust, tuple(ADJUST))
    n = 1 + sum(1 for l in doc["layers"] if l["kind"] == "adjust" and l.get("adj") == adjust)
    lay = EE.add_layer(doc, "adjust", above=_above(doc, above), adj=adjust)
    lay["name"] = f"{A.ADJUSTMENTS[adjust][0]} {n}"
    _adjust(ctx, lay, params, points, channel, tone)
    if zone != "all" or invert:
        lay["mask"] = _mask(ctx, zone, box, invert, edge)
    return _done(doc, ctx, "Nueva capa de ajuste: " + lay["name"], lay)


def set_adjust(doc: dict, ctx: Ctx, id: str, points: str = "", channel: str = "all", tone: str = "midtones", **params) -> dict:
    lay = find(doc, id)
    if lay["kind"] != "adjust" or lay.get("adj") not in ADJUST:
        raise ToolError(f"«{lay['name']}» no es un ajuste.")
    if not points:
        _wanted({**{k: None for k in ADJUST[lay["adj"]]}, **params})
    _adjust(ctx, lay, params, points, channel, tone)
    return _done(doc, ctx, "Ajustar " + lay["name"], lay)


# ------------------------------------------------------------------ retoque
MARK = RTC.MARK                                  # la marca de PORTRAIT STUDIO: su panel las reconoce y las cambia
BLEMISHES = "Imperfecciones (automático)"        # la capa de «Quitar imperfecciones» de la ventana
LEVELS = tuple(RTC.LEVELS)
BACKDROPS = ("gris_estudio", "blanco", "negro", "corporativo", "calido", "old_master")
MODES = ("blur", "bw", "color", "studio", "transparent")
SUBJECTS = ("person", "object", "color")
PART_MAX = 0.10            # de una zona a quitar, lo más que puede caer sobre alguien que se queda


def _need_face(ctx: Ctx, what: str) -> list:
    _need_person(what)
    _need_mesh(what)
    faces = [f for f in M.faces_scaled(ctx.base, ctx.key) if len(f) >= 468]
    if not faces:
        raise ToolError(f"{what}: no se encuentra ninguna cara en la foto.")
    return faces


def _keep_texture(doc: dict, ctx: Ctx, lay: dict, asked: float) -> dict:
    """Baja la cantidad de la capa de piel hasta que quede la textura mínima. Dice si la ha bajado."""
    for k in (1.0, 0.8, 0.6, 0.45, 0.3, 0.15):
        lay["amount"] = round(asked * k)
        t = texture(doc, ctx)
        if t is None or t >= TEXTURE_KEEP:
            return {"skin_texture": t, **({"limited": f"piel al {lay['amount']} en vez de {asked:g}, para conservar la "
                                                      "textura"} if k < 1 else {})}
    raise ToolError(f"Con el retoque que ya tiene, la piel no admite más: quedaría por debajo del {TEXTURE_KEEP * 100:.0f} % "
                    "de su textura.")


def portrait(doc: dict, ctx: Ctx, level: str = "natural", blemishes: bool | None = None) -> dict:
    """El retoque de retrato de PORTRAIT STUDIO (piel, dientes, ojos, ojeras, volumen) en uno de sus niveles. Volver a
    llamarla cambia el nivel; «off» lo quita. No toca lo hecho a mano."""
    _one("level", level, (*LEVELS, "off"))
    if level == "off":
        n = RTC.remove_from_doc(doc)
        return _done(doc, ctx, "Quitar el retoque de retrato", removed=n)
    faces = _need_face(ctx, "El retoque de retrato")
    want = RTC.LEVELS[level]["blemishes"] if blemishes is None else bool(blemishes)
    ops = EE.blemish_ops(ctx.base, ctx.key, faces) if want else []
    RTC.apply_to_doc(doc, level, ops)
    skin = next(l for l in doc["layers"] if l["kind"] == "skin" and l.get(MARK) == level)
    more = _keep_texture(doc, ctx, skin, skin["amount"])
    mine = [layer_info(l) for l in doc["layers"] if l.get(MARK) == level]
    return _done(doc, ctx, f"Retoque de retrato ({RTC.LEVELS[level]['name']})", faces=len(faces), blemishes=len(ops),
                 layers=mine, **more)


def _own(doc: dict, kind: str) -> dict | None:
    return next((l for l in reversed(doc["layers"]) if l["kind"] == kind), None)


def skin(doc: dict, ctx: Ctx, amount: float = 30, texture: float = 70) -> dict:
    """Suaviza la piel conservando su textura. Con una capa de piel ya puesta, la cambia."""
    amount, tex = _num("amount", amount, 0, SKIN_MAX), _num("texture", texture, TEXTURE_MIN, 100)
    _need_person("Suavizar la piel")
    lay = _own(doc, "skin") or EE.add_layer(doc, "skin")
    lay.update(texture=tex, visible=True)
    more = _keep_texture(doc, ctx, lay, amount)
    return _done(doc, ctx, "Suavizar piel", lay, **more)


def face(doc: dict, ctx: Ctx, **params) -> dict:
    """Dientes, ojos, blanco de los ojos, labios, ojeras, tono de la piel y volumen, en todas las caras. Solo luz y
    color: ni la forma, ni el color de ojos y labios."""
    got = {_one("face", k, tuple(FACE_CAPS)): _num(k, v, 0, FACE_CAPS.get(k, 0)) for k, v in _wanted(params).items()}
    _need_face(ctx, "El retrato")
    lay = _own(doc, "portrait")
    if lay is None:
        lay = EE.add_layer(doc, "portrait", **{k: 0 for k in FACE_CAPS})
    lay.update(got, visible=True)
    return _done(doc, ctx, "Retrato: " + _list(EE.PORTRAIT_LABELS[k] for k in got), lay)


def blemishes(doc: dict, ctx: Ctx) -> dict:
    """Quita granos, puntos y rojeces de las caras con el corrector, en su capa (como en la ventana). Los lunares no se
    buscan."""
    faces = _need_face(ctx, "Quitar imperfecciones")
    ops = EE.blemish_ops(ctx.base, ctx.key, faces)
    old = next((l for l in doc["layers"] if l["kind"] == "retouch" and l.get("name") == BLEMISHES), None)
    if not ops:
        return _done(doc, ctx, "Quitar imperfecciones", old, found=0)
    if old is None:
        old = EE.add_layer(doc, "retouch", ops=ops, name=BLEMISHES)
    else:
        old["ops"] = [o for o in old["ops"] if not o.get("auto")] + ops
    return _done(doc, ctx, "Quitar imperfecciones", old, found=len(ops))


def remove(doc: dict, ctx: Ctx, x: float | None = None, y: float | None = None, box: str = "") -> dict:
    """Quita lo que hay en un punto (se busca su contorno) o dentro de una caja, con el relleno local, en una capa
    nueva. A una persona solo se la quita entera: nunca una parte de su cuerpo o de su cara."""
    import edits_remove as ER
    if not EE.lama_ready():
        raise ToolError("El modelo que rellena lo que se quita no está en este equipo. Se descarga al usar «Quitar con un "
                        "clic» en la ventana de EDITS; desde aquí no se descarga nada.")
    _need_person("Quitar algo (para no borrar una parte de nadie)")
    if box:
        if x is not None or y is not None:
            raise ToolError("Un punto (x, y) o una caja (box), no los dos.")
        sel, why = {"shapes": [_shape(ctx, "rect", box)], "feather": 0.0}, "zona"
    else:
        if x is None or y is None:
            raise ToolError("Falta dónde: x e y de un punto, o box.")
        got = ER.propose(ctx.base, ctx.to_photo(_num("x", x, 0, 1), _num("y", y, 0, 1)), ctx.key)
        if not got:
            raise ToolError("Ahí no hay nada que se pueda separar (o ocupa demasiado): prueba con box.")
        sel, why = got["sel"], got["why"]
    zone = EE.selection_mask(ctx.small.shape, sel, ctx.small) > 0.5
    if not zone.any() or zone.mean() > ER.MAX_AREA:
        raise ToolError(f"Esa zona es demasiado grande: como mucho, el {ER.MAX_AREA * 100:.0f} % de la foto.")
    _whole_people(ctx, zone)
    op = ER.remove_op(ctx.base.shape, sel, ctx.base)
    lay = ER.remove_layer(doc, op, why)
    under = EE.layer_input(EE.Compositor(limit=0), ctx.base, {"layers": [l for l in doc["layers"] if not Ctx._hide(l)]}, lay,
                           ctx.key, ctx.box)
    op["src"] = EE.find_source(under, op) or [0.0, 0.0]      # lo que la vista buscaría al pintar
    return _done(doc, ctx, "Quitar", lay, what=why, area=_r(zone.mean() * 100))


def _whole_people(ctx: Ctx, zone: np.ndarray) -> None:
    pr = EE.person_probs(ctx.small, ctx.key + "#mide")
    if pr is None:
        raise ToolError("No se ha podido comprobar dónde hay personas: no se quita nada.")
    who = ((1 - pr[..., 0]) > 0.5).astype(np.uint8)
    n, lab, st, _c = cv2.connectedComponentsWithStats(who, connectivity=8)
    stay = np.zeros(zone.shape, bool)                        # quien se queda, aunque la zona lo toque
    for i in range(1, n):
        one = lab == i
        if st[i, cv2.CC_STAT_AREA] >= 0.0005 * zone.size and zone[one].mean() < 0.9:
            stay |= one
    if (zone & stay).sum() > PART_MAX * zone.sum():
        raise ToolError("Esa zona coge una parte de una persona. Aquí solo se quitan personas enteras u objetos: el cuerpo y "
                        "la cara de nadie se cambian. Los granos, con edits.retouch.blemishes.")


def background(doc: dict, ctx: Ctx, mode: str = "blur", amount: float = 40, color: str = "#ffffff",
               backdrop: str = "gris_estudio", shadow: float = 40, subject: str = "person") -> dict:
    """El fondo: desenfocado, en B/N, de un color, de estudio o transparente. Con una capa de fondo puesta, la cambia."""
    import backdrops as BD
    _one("mode", mode, MODES)
    _one("subject", subject, SUBJECTS)
    amount, shadow = _num("amount", amount, 0, 100), _num("shadow", shadow, 0, 100)
    color, bd = _color("color", color), BD.PRESETS[_one("backdrop", backdrop, BACKDROPS)]
    if subject == "person":
        _need_person("Separar a la persona del fondo")
    lay = _own(doc, "background") or EE.add_layer(doc, "background")
    lay.update(mode="replace" if mode == "studio" else mode, detect=subject, visible=True, blur=amount, color=color)
    if mode == "studio":
        lay.update(backdrop=dict(bd[2], kind=bd[1]), shadow=shadow, match=25.0)
    a = EE.subject_alpha(ctx.small, lay, ctx.key + "#mide")[0]
    got = 0.0 if a is None else float((a > 0.5).mean())
    if not 0.005 < got < 0.97:
        raise ToolError("No se separa bien al sujeto del fondo en esta foto: prueba con otro subject.")
    k = face_kept(ctx, a)
    if k < FACE_KEEP:
        raise ToolError(f"No se separa bien a la persona: el {(1 - k) * 100:.0f} % de una cara quedaría como fondo. En esta "
                        "foto, el fondo se cambia a mano en la ventana (pincel de máscara).")
    return _done(doc, ctx, "Fondo: " + {"blur": "desenfocar", "bw": "blanco y negro", "color": "color liso",
                                        "studio": bd[0], "transparent": "transparente"}[mode], lay, subject=_r(got * 100))


def fill_light(doc: dict, ctx: Ctx, kind: str = "fill", amount: float = 40) -> dict:
    """Luz sobre la persona según cómo le da la que hay: «fill» levanta el lado en sombra (ajuste fotográfico); «rim»
    añade una luz de contorno que no había (simulación)."""
    from portrait import lighting as LT
    _one("kind", kind, ("fill", "rim"))
    amount = _num("amount", amount, 0, 70)
    pts = max(_need_face(ctx, "La luz de la cara"), key=lambda p: float(np.ptp(p[:, 0])))
    res = LT.analyze_face(ctx.base, pts)
    LT.apply_to_doc(doc, kind, res, amount)
    lay = next(l for l in doc["layers"] if l.get(MARK) == kind)
    return _done(doc, ctx, LT.LIGHT_MARKS[kind], lay, light=res.get("pattern", ""), stops=_r(res.get("stops") or 0),
                 nature=LT.KIND_LABEL[kind])


# ------------------------------------------------------------------ las llamadas
def fonts(doc: dict, ctx: Ctx, search: str = "") -> dict:
    return {"fonts": SAC._search(EE.list_fonts(), search)}


def images(doc: dict, ctx: Ctx) -> dict:
    """Las imágenes de la carpeta que se pueden poner como capa."""
    me = os.path.basename(ctx.path)
    return {"images": ["carpeta:" + n for n in folder_images(ctx) if n != me]}


READ = {"edits.photo.read": read, "edits.photo.measure": measure, "edits.photo.check": check, "edits.fonts.list": fonts,
        "edits.images.list": images}
CHANGE = {
    "edits.image.add": add_image, "edits.image.set": set_image, "edits.text.add": add_text, "edits.text.set": set_text,
    "edits.layer.place": place, "edits.layer.set": set_layer, "edits.layer.order": order, "edits.layer.clip_to": clip,
    "edits.mask.set": set_mask, "edits.mask.clear": clear_mask, "edits.adjust.add": add_adjust,
    "edits.adjust.set": set_adjust,
    "edits.retouch.portrait": portrait, "edits.retouch.skin": skin, "edits.retouch.face": face,
    "edits.retouch.blemishes": blemishes, "edits.retouch.remove": remove, "edits.retouch.background": background,
    "edits.retouch.light": fill_light,
}


def apply(tool: str, doc: dict, ctx: Ctx, **params) -> dict:
    """La herramienta `tool` sobre `doc`. Si falla, `doc` queda exactamente como estaba. Las que cambian devuelven
    `changed` y `step` (el nombre del paso de Ctrl+Z)."""
    if tool in READ:
        return READ[tool](doc, ctx, **params)
    fn = CHANGE.get(tool)
    if fn is None:
        raise ToolError(f"No hay ninguna herramienta «{tool}».")
    keep = copy.deepcopy(doc)
    try:
        out = fn(doc, ctx, **params)
        _natural(doc, keep, ctx)
    except BaseException:
        doc.clear()
        doc.update(keep)
        raise
    changed = doc != keep
    return {"photo": os.path.basename(ctx.path), "changed": changed, **out, "step": out["step"] if changed else ""}


def _natural(doc: dict, was: dict, ctx: Ctx) -> None:
    """La piel conserva su textura haga lo que haga la llamada (subir la opacidad, volver a encender una capa…)."""
    def kin(d):
        return [l for l in d.get("layers", []) if l["kind"] in RETOUCH]
    if kin(doc) == kin(was):
        return
    k = texture(doc, ctx)
    if k is not None and k < TEXTURE_KEEP and k < (texture(was, ctx) or 1) - 0.005:
        raise ToolError(f"La piel perdería demasiada textura: quedaría el {k * 100:.0f} % (mínimo {TEXTURE_KEEP * 100:.0f} %). "
                        "Baja amount o la opacidad.")


class Host:
    """Una foto sin ventana: el documento en memoria (nada en el disco hasta `save`), con sus pasos de deshacer.
    Poner una imagen sí la copia junto a la sesión, como la ventana."""

    def __init__(self, path: str, cfg_dir: str = "", photo=None):
        self.ctx, self.doc = Ctx.open(path, cfg_dir, photo)
        self.steps: list = []

    def call(self, tool: str, **params) -> dict:
        keep = copy.deepcopy(self.doc)
        out = apply(tool, self.doc, self.ctx, **params)
        if out.get("changed"):
            self.steps.append((out["step"], keep))
        return out

    def undo(self) -> str:
        if not self.steps:
            return ""
        step, self.doc = self.steps.pop()
        return step

    def save(self) -> None:
        EE.save(self.ctx.folder, self.ctx.path, self.doc)
