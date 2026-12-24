"""PORTRAIT STUDIO, retoque (sin Qt).

No hay retoque propio: son **capas de EDITS** (`skin` por separación de frecuencias, `portrait` automático, el
corrector `retouch` con las imperfecciones y un ajuste de enfoque en la cara) con tres niveles de intensidad
(Natural · Editorial · Beauty). Se guardan en el documento de Edits de cada foto (`<carpeta>/.phootflow/edits/`),
marcadas con `MARK` para poder cambiarlas o quitarlas sin tocar lo que el fotógrafo haya hecho a mano; después
se ajustan en EDITS como cualquier capa.

Identidad: ningún nivel licúa, cambia la forma de la cara, la edad aparente ni el color de ojos o labios; la piel
conserva siempre textura (`texture` ≥ `TEXTURE_MIN`, medido con `texture_kept`). Los lunares no se buscan a
propósito: el corrector automático solo quita manchas pequeñas y redondas, y queda en su capa para repasarlo.

Todo es reversible: `apply_photo`/`remove_photo` devuelven el documento anterior y `undo` lo deja como estaba.
"""
from __future__ import annotations

import copy
import os
from textos import claro

MARK = "portrait_studio"
TEXTURE_MIN = 40          # % de textura fina devuelta a la piel, en cualquier nivel
TEXTURE_KEEP = 0.65       # energía de alta frecuencia en la piel tras el retoque, frente a la de antes (mínimo)
LEVELS = {
    "natural": {"name": "Natural",
                "about": "Piel igualada sin perder poros, ojos y dientes con algo de luz, ojeras suaves. Sin "
                         "quitar granos: lo que es de la persona se queda.",
                "skin": {"amount": 30, "texture": 70},
                "portrait": {"teeth": 20, "eyes": 20, "whites": 15, "lips": 0, "blush": 0, "even": 15,
                             "sculpt": 15, "undereye": 20},
                "blemishes": False, "sharpen": 0},
    "editorial": {"name": "Editorial",
                  "about": "Granos y rojeces fuera, piel pulida con textura, volumen (dodge and burn) y mirada con "
                           "más luz. Lo habitual en corporativo, book y moda.",
                  "skin": {"amount": 45, "texture": 55},
                  "portrait": {"teeth": 40, "eyes": 35, "whites": 30, "lips": 10, "blush": 0, "even": 25,
                               "sculpt": 30, "undereye": 30},
                  "blemishes": True, "sharpen": 40},
    "beauty": {"name": "Beauty",
               "about": "Piel más pulida (aún con textura), tono igualado, volumen marcado y ojos y dientes "
                        "luminosos. Para belleza y primeros planos.",
               "skin": {"amount": 60, "texture": 50},
               "portrait": {"teeth": 50, "eyes": 45, "whites": 40, "lips": 15, "blush": 0, "even": 40,
                            "sculpt": 45, "undereye": 45},
               "blemishes": True, "sharpen": 55},
}
LAYER_NAMES = {"retouch": "Imperfecciones", "skin": "Piel", "portrait": "Retrato", "adjust": "Enfoque de la cara"}


def _EE():
    import edits_engine as EE
    return EE


def layer_name(kind: str, level: str) -> str:
    return f"Portrait · {LAYER_NAMES[kind]} ({LEVELS[level]['name']})"


def ours(lay: dict) -> bool:
    return bool(lay.get(MARK))


def level_of(doc: dict | None) -> str:
    """Nivel de Portrait que lleva el documento de Edits ("" si ninguno)."""
    for lay in (doc or {}).get("layers", []):
        if lay.get(MARK) in LEVELS:
            return lay[MARK]
    return ""


def remove_from_doc(doc: dict) -> int:
    """Quita las capas del retoque de Portrait (las demás, también las de luz y fondo de `portrait.light`, se
    quedan). Devuelve cuántas quitó."""
    n = len(doc["layers"])
    doc["layers"] = [l for l in doc["layers"] if l.get(MARK) not in LEVELS]
    return n - len(doc["layers"])


def apply_to_doc(doc: dict, level: str, blemish_ops: list | None = None) -> dict:
    """Pone (o cambia) el retoque de Portrait en el documento de Edits. Sin identidad tocada: los colores de iris
    y labios quedan sin cambiar y no hay licuar."""
    if level not in LEVELS:
        raise ValueError(f"Nivel de retoque desconocido: {level}")
    EE = _EE()
    lv = LEVELS[level]
    remove_from_doc(doc)
    if blemish_ops:
        lay = EE.add_layer(doc, "retouch", ops=copy.deepcopy(blemish_ops))
        lay.update(name=layer_name("retouch", level), **{MARK: level})
    skin = dict(lv["skin"], texture=max(TEXTURE_MIN, lv["skin"]["texture"]))
    lay = EE.add_layer(doc, "skin", **skin)
    lay.update(name=layer_name("skin", level), **{MARK: level})
    lay = EE.add_layer(doc, "portrait", **dict(lv["portrait"], iris_color="", lip_color=""))
    lay.update(name=layer_name("portrait", level), **{MARK: level})
    if lv["sharpen"]:
        lay = EE.add_layer(doc, "adjust", adj="sharpen")
        lay["p"].update(amount=float(lv["sharpen"]))
        lay["mask"] = {"shapes": [{"type": "part", "part": "face", "op": "add"}], "feather": 0.0}
        lay.update(name=layer_name("adjust", level), **{MARK: level})
    return doc


# ------------------------------------------------------------------ fotos (en disco, reversibles)

def _folder(path: str) -> str:
    return os.path.dirname(os.path.abspath(path))


def _snapshot(path: str) -> str | None:
    try:
        with open(_EE().doc_path(_folder(path), path), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def photo_level(path: str) -> str:
    return level_of(_EE().load(_folder(path), path))


def base_image(path: str, max_px: int = 2048):
    """El revelado de partida que usa Edits (sin recortar, a `max_px`): donde se buscan las imperfecciones."""
    EE = _EE()
    folder = _folder(path)
    return EE.render_base(path, EE.base_settings(folder, path, EE.load(folder, path)), full=False, max_px=max_px)


def apply_photo(path: str, level: str, blemishes: bool | None = None, deliver: bool = True, base=None) -> tuple:
    """Pone el nivel en la foto. `blemishes` None = lo del nivel. `deliver`: Events entrega la versión de Edits.
    Devuelve (ruta, documento anterior | None) para `undo`."""
    EE = _EE()
    folder = _folder(path)
    before = _snapshot(path)
    doc = EE.load(folder, path) or EE.new_doc()
    want = LEVELS[level]["blemishes"] if blemishes is None else blemishes
    ops = []
    if want:
        img = base if base is not None else base_image(path)
        ops = EE.blemish_ops(img, path + "#edits")
    apply_to_doc(doc, level, ops)
    if deliver:
        doc["_events_override"] = True
    EE.save(folder, path, doc)
    return path, before


def remove_photo(path: str) -> tuple | None:
    """Quita las capas de Portrait de la foto (lo demás de Edits se queda). None si no tenía."""
    EE = _EE()
    folder = _folder(path)
    doc = EE.load(folder, path)
    if not doc or not remove_from_doc(doc):
        return None
    before = _snapshot(path)
    EE.save(folder, path, doc)
    return path, before


def undo(entries: list) -> None:
    """Deja los documentos de Edits como estaban (si la foto no tenía, se quita el que se creó)."""
    EE = _EE()
    for path, before in reversed([e for e in entries if e]):
        p = EE.doc_path(_folder(path), path)
        if before is None:
            try:
                os.remove(p)
            except OSError:
                pass
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                f.write(before)
            os.replace(p + ".tmp", p)


def apply_many(paths: list[str], level: str, blemishes: bool | None = None, deliver: bool = True,
               progress=None, cancel=lambda: False) -> tuple[list, list]:
    """Lote: (entradas para `undo`, [(foto, error)]). Una foto que falla no para el lote ni se queda a medias."""
    entries, errors = [], []
    for i, p in enumerate(paths):
        if cancel():
            break
        try:
            entries.append(apply_photo(p, level, blemishes, deliver))
        except Exception as e:  # una foto rota no tumba el lote
            errors.append((p, claro(e)))
        if progress:
            progress(i + 1, len(paths))
    return entries, errors


# ------------------------------------------------------------------ vista previa y medida

def preview(path: str, level: str, max_px: int = 1200, blemishes: bool | None = None):
    """(antes, después) a `max_px`, recortados como en Edits: antes = el documento sin el retoque de Portrait,
    después = con este nivel. No guarda nada."""
    EE = _EE()
    folder = _folder(path)
    doc = EE.load(folder, path) or EE.new_doc()
    s = EE.base_settings(folder, path, doc)
    base = EE.render_base(path, s, full=False, max_px=max_px)
    key = path + "#portrait"
    plain = copy.deepcopy(doc)
    remove_from_doc(plain)
    before, _ = EE.compose(base, plain, EE.crop_box(s), key)
    want = LEVELS[level]["blemishes"] if blemishes is None else blemishes
    ops = EE.blemish_ops(base, key) if want else []
    after, _ = EE.compose(base, apply_to_doc(copy.deepcopy(plain), level, ops), EE.crop_box(s), key)
    return before, after


def texture_kept(before, after, mask=None, sigma: float = 1.5) -> float:
    """Energía de alta frecuencia (textura fina) que queda tras el retoque, frente a la de antes, dentro de
    `mask` (la piel). 1 = igual; por debajo de `TEXTURE_KEEP`, piel de plástico."""
    import cv2
    import numpy as np
    def hf(x):
        g = cv2.cvtColor(np.ascontiguousarray(x[..., :3], dtype=np.float32), cv2.COLOR_RGB2GRAY)
        return g - cv2.GaussianBlur(g, (0, 0), sigma)
    a, b = hf(before), hf(after)
    m = np.ones(a.shape, bool) if mask is None else (np.asarray(mask) > 0.5)
    if m.sum() < 16:
        return 1.0
    e0 = float(np.sqrt((a[m] ** 2).mean()))
    return 1.0 if e0 < 1e-6 else float(np.sqrt((b[m] ** 2).mean())) / e0

