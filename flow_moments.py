"""IA narrativa de FLOW (sin Qt): qué momento del evento cuenta cada foto (preparativos, ceremonia, cóctel, baile…).

Con la IA de escena local de Events (`scene_ai`: CLIP ViT-B/32, la imagen se codifica en el equipo) y los textos
de los momentos ya calculados (`assets/flow/momentos_embeddings.npy`, con `tools/crear_embeddings_momentos.py`).
Sin el modelo o sin esos textos, `classifier` da None y STORY y la línea temporal siguen como antes (capítulos por
pausa en la hora).

Lo que hace, sin tocar las fotos ni la biblioteca:
- `analyze` → {id de la ficha: {"emb", "p"}} (vector de la imagen y probabilidad de cada momento), con `Cache` en
  disco por ruta + fecha + tamaño, para no volver a codificar la misma foto.
- `chapters` = los capítulos de `flow_story.chapters` (pausas en la hora), partidos donde el momento cambia de
  forma sostenida (al menos `MIN_RUN` fotos seguidas de otro momento, tras suavizar), y con nombre del momento
  («Ceremonia», «Cóctel»…) si se reconoce con confianza; si no, el de siempre (parte del día y hora). Los nombres
  que se pasan a mano mandan.
- `hero` elige la foto que abre cada capítulo (la mejor valorada y la más típica de su momento) y `boost` le sube
  la puntuación para que `flow_story.plan` la ponga sola. `diverse` reparte entre fotos distintas (máx-mín sobre
  los vectores): para que una parada de la línea temporal no muestre dos casi iguales.
Solo propone: no se guarda en el documento nada que no se pueda cambiar a mano (los nombres son texto normal).
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EMB = os.path.join(HERE, "assets", "flow", "momentos_embeddings.npy")

# clave estable → nombre en el documento (el orden es el habitual de una boda; los textos para CLIP, en la herramienta)
MOMENTS = {
    "preparativos": "Preparativos",
    "detalles": "Detalles",
    "ceremonia": "Ceremonia",
    "ceremonia_civil": "Ceremonia",
    "salida": "Salida",
    "pareja": "La pareja",
    "grupos": "Familia y amigos",
    "coctel": "Cóctel",
    "banquete": "Banquete",
    "discursos": "Discursos y brindis",
    "tarta": "La tarta",
    "primer_baile": "Primer baile",
    "fiesta": "Fiesta",
    "ninos": "Los niños",
    "exterior": "El lugar",
}
MIN_P = 0.30          # probabilidad mínima para dar por reconocido el momento de una foto
NAME_MIN = 0.35       # media del capítulo para ponerle nombre de momento
MIN_RUN = 4           # fotos seguidas de otro momento para partir un capítulo
SMOOTH = 2            # vecinos a cada lado al suavizar las etiquetas
SIDE = 448            # lado de la imagen que se codifica (CLIP la reduce a 224)


# ------------------------------------------------------------------ modelo
def available() -> bool:
    return os.path.isfile(EMB) and os.path.isfile(os.path.splitext(EMB)[0] + ".json")


def classifier(models_dir: str | None = None):
    """El clasificador de momentos (un `scene_ai.SceneAI`), o None si falta el modelo de CLIP o los textos."""
    if not available():
        return None
    import scene_ai
    from storage import home as H
    d = models_dir or H.models()                  # los modelos son del equipo
    model = os.path.join(d, scene_ai.MODEL_FILE)
    if not os.path.isfile(model):
        return None
    return scene_ai.SceneAI(model, EMB)


def load_small(path: str, side: int = SIDE) -> np.ndarray | None:
    """La foto en RGB 0..1 con el lado largo ≤ `side`. De un RAW, su JPEG incrustado (rápido); si no lo hay, el
    revelado de Graphics."""
    from PIL import Image, ImageOps
    im = None
    try:
        import engine as E
        if E.is_raw(path) and E.rawpy is not None:
            with E.rawpy.imread(path) as r:
                th = r.extract_thumb()
            if th.format == E.rawpy.ThumbFormat.JPEG:
                im = Image.open(io.BytesIO(th.data))
        else:
            im = Image.open(path)
        if im is not None:
            im.draft("RGB", (side * 2, side * 2))
            im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        im = None
    if im is None:
        import graphics_engine as G
        a = G.load_rgb(path, side)
        return None if a is None else a.astype(np.float32) / 255.0
    im.thumbnail((side, side), Image.BILINEAR)
    return np.asarray(im, dtype=np.float32) / 255.0


class Cache:
    """Vectores de imagen ya calculados, en un JSON (float16 en base64) por ruta + fecha + tamaño del archivo."""

    def __init__(self, path: str | None = None):
        self.path = path
        self.data: dict[str, str] = {}
        self.dirty = False
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.data = json.load(fh).get("emb", {})
            except Exception:
                self.data = {}

    @staticmethod
    def key(path: str) -> str:
        try:
            st = os.stat(path)
            return f"{os.path.normcase(os.path.abspath(path))}|{int(st.st_mtime)}|{st.st_size}"
        except OSError:
            return ""

    def get(self, path: str) -> np.ndarray | None:
        v = self.data.get(self.key(path))
        if not v:
            return None
        return np.frombuffer(base64.b64decode(v), np.float16).astype(np.float32)

    def put(self, path: str, emb: np.ndarray) -> None:
        k = self.key(path)
        if k:
            self.data[k] = base64.b64encode(np.asarray(emb, np.float16).tobytes()).decode("ascii")
            self.dirty = True

    def save(self) -> None:
        if not (self.path and self.dirty):
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "emb": self.data}, fh)
        os.replace(tmp, self.path)
        self.dirty = False


def default_cache() -> Cache:
    from storage import home as H                # de la persona activa (D-447)
    return Cache(H.data("flow", "momentos.json"))


def analyze(photos: list[dict], ai, load=None, cache: Cache | None = None, progress=None,
            cancel=None) -> dict[str, dict]:
    """{id: {"emb": vector, "p": {momento: probabilidad}}} de las fotos de `flow_story.photo_info` (o fichas con
    `path`). Las que no se pueden leer no salen."""
    load = load or load_small
    out: dict[str, dict] = {}
    for n, p in enumerate(photos):
        if cancel and cancel():
            break
        rec = p.get("rec", p)
        path = rec.get("path", "")
        emb = cache.get(path) if cache else None
        if emb is None:
            rgb = load(path) if path else None
            if rgb is not None:
                emb = np.asarray(ai.embed(rgb), np.float32)
                if cache:
                    cache.put(path, emb)
        if emb is not None:
            emb = emb / (np.linalg.norm(emb) + 1e-9)
            out[p["id"]] = {"emb": emb, "p": ai.scores_from_embed(emb)}
        if progress:
            progress(n + 1, len(photos))
    if cache:
        cache.save()
    return out


# ------------------------------------------------------------------ momentos
def label(scores: dict | None, min_p: float = MIN_P) -> str:
    """Momento reconocido de una foto ("" si ninguno pasa de `min_p`)."""
    if not scores:
        return ""
    k = max(scores, key=scores.get)
    return k if scores[k] >= min_p else ""


def _group(key: str) -> str:
    """Las dos ceremonias son el mismo momento a efectos de capítulos."""
    return "ceremonia" if key == "ceremonia_civil" else key


def smooth(labels: list[str], window: int = SMOOTH) -> list[str]:
    """Cada etiqueta, la más votada entre ella y `window` vecinas a cada lado (los huecos no votan)."""
    out = []
    for i in range(len(labels)):
        votes: dict[str, int] = {}
        for k in labels[max(0, i - window):i + window + 1]:
            if k:
                votes[k] = votes.get(k, 0) + 1
        out.append(max(votes, key=lambda k: (votes[k], k == labels[i])) if votes else "")
    return out


def _runs(labels: list[str]) -> list[tuple[str, int, int]]:
    runs: list[tuple[str, int, int]] = []
    for i, k in enumerate(labels):
        if runs and runs[-1][0] == k:
            runs[-1] = (k, runs[-1][1], i + 1)
        else:
            runs.append((k, i, i + 1))
    return runs


def split_points(labels: list[str], min_run: int = MIN_RUN) -> list[int]:
    """Índices donde empieza un tramo nuevo: tramos de un mismo momento de al menos `min_run` fotos; lo corto o sin
    reconocer se queda con el tramo de antes."""
    runs = [r for r in _runs(smooth([_group(k) for k in labels])) if r[0] and r[2] - r[1] >= min_run]
    cuts, last = [], None
    for k, a, _ in runs:
        if last is not None and k != last and a > 0:
            cuts.append(a)
        last = k
    return cuts


def chapter_moment(photos: list[dict], info: dict, min_mean: float = NAME_MIN) -> str:
    """El momento de un capítulo: el de más probabilidad media, si pasa de `min_mean`."""
    ps = [info[p["id"]]["p"] for p in photos if p["id"] in info]
    if not ps:
        return ""
    keys = ps[0].keys()
    m = {k: float(np.mean([q.get(k, 0.0) for q in ps])) for k in keys}
    if "ceremonia_civil" in m and "ceremonia" in m:
        m["ceremonia"] += m.pop("ceremonia_civil")
    k = max(m, key=m.get)
    return k if m[k] >= min_mean else ""


def _hour(t: float) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%H:%M") if t else ""


def chapters(photos: list[dict], info: dict, gap_min: float = 40, names: list[str] | None = None,
             min_run: int = MIN_RUN) -> list[dict]:
    """Capítulos con la IA: [{name, photos, moment}]. `photos` en orden (`flow_story.sort_photos`)."""
    import flow_story as FS
    base = FS.chapters(photos, gap_min)
    parts: list[list[dict]] = []
    for ch in base:
        ps = ch["photos"]
        cuts = split_points([label(info.get(p["id"], {}).get("p")) for p in ps], min_run)
        for a, b in zip([0] + cuts, cuts + [len(ps)]):
            parts.append(ps[a:b])
    out = []
    for n, ps in enumerate(parts):
        m = chapter_moment(ps, info)
        out.append({"photos": ps, "moment": m,
                    "name": MOMENTS.get(m, "") or FS._when(ps[0]["time"]) or f"Capítulo {n + 1}"})
    # el mismo nombre dos veces seguidas: con la hora para distinguirlos
    for a, b in zip(out, out[1:]):
        if a["moment"] and a["moment"] == b["moment"] and b["name"] == MOMENTS[b["moment"]]:
            h = _hour(b["photos"][0]["time"])
            if h:
                b["name"] = f"{b['name']} · {h}"
    for n, c in enumerate(out):
        if names and n < len(names) and names[n]:
            c["name"] = names[n]
    return out


def hero(photos: list[dict], info: dict, moment: str = "") -> dict | None:
    """La foto que abre un capítulo: puntuación propia (valoración, favorita, nitidez) + lo típica que es de su
    momento."""
    if not photos:
        return None

    def rank(p):
        q = info.get(p["id"], {}).get("p", {})
        typ = q.get(moment, 0.0) + (q.get("ceremonia_civil", 0.0) if moment == "ceremonia" else 0.0)
        return p.get("score", 0.0) + 0.6 * typ
    return max(photos, key=rank)


def boost(chs: list[dict], info: dict, bonus: float = 10.0) -> list[dict]:
    """Sube la puntuación de la foto que abre cada capítulo (copias de las fotos: las de partida no cambian) para
    que `flow_story.plan` la ponga sola."""
    for c in chs:
        h = hero(c["photos"], info, c.get("moment", ""))
        if h is None:
            continue
        c["photos"] = [dict(p, score=p.get("score", 0.0) + bonus) if p is h else p for p in c["photos"]]
        c["hero"] = h["id"]
    return chs


def diverse(photos: list[dict], info: dict, k: int, first: dict | None = None) -> list[dict]:
    """`k` fotos lo más distintas entre sí (máx-mín sobre los vectores), empezando por `first` (o la primera) y,
    a igualdad, en el orden dado. Las que no tienen vector cuentan como distintas de todo."""
    if k <= 0 or not photos:
        return []
    pool = list(photos)
    pick = [first if first in pool else pool[0]]
    pool.remove(pick[0])
    while pool and len(pick) < k:
        def dist(p):
            e = info.get(p["id"], {}).get("emb")
            if e is None:
                return 2.0
            ds = [1.0 - float(e @ info[q["id"]]["emb"]) for q in pick if q["id"] in info]
            return min(ds) if ds else 2.0
        best = max(pool, key=dist)
        pick.append(best)
        pool.remove(best)
    return pick
