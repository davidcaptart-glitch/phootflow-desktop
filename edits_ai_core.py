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
import uuid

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
    if (skin > 0.5).sum() < 400:
        return None
    lays = [dict(l, clip=False) for l in lays]
    for l in lays:
        l.pop("parent", None)
    after = EE.compose(ctx.base, {"layers": lays}, [0.0, 0.0, 1.0, 1.0], ctx.key)[0]
    return _r(RTC.texture_kept(ctx.base, after, skin), 3)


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
