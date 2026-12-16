"""Señales de una carpeta para el WORKSPACE CONTEXT ENGINE (sin Qt; niveles 2 y 3 de la arquitectura §2.10).

Todo es barato y de solo lectura: nunca se mueve, revela ni escribe nada.
- **Nombre**: palabras de la carpeta y de sus dos carpetas de arriba (estas cuentan menos), y la descripción y
  etiquetas que se den (el contexto del proyecto, fase 4).
- **Archivos**: solo el primer nivel de la carpeta, como Events (`engine.list_photos`): fotos RAW e imagen y
  documentos de otros entornos o workspaces (`.pfvector`, `.pftattoo`…).
- **EXIF de una muestra** (`deep=True`): hasta `sample` fotos repartidas por la carpeta, con `engine.read_meta`
  (cámaras, objetivos, días de captura, ISO y focal medianas) y la orientación de las que no son RAW (cabecera
  con Pillow, sin decodificar).
- **Análisis guardado** de Events (`<salida>/.phootflow/analisis.json`): reparto de tipos de escena de la IA (voto
  de cada foto, como `styles.detect_scene`), fotos con pelota o personas y con caras. Se lee el JSON tal cual,
  sin comprobar la firma de cada foto: es una pista, no un resultado.
"""
from __future__ import annotations

import json
import os
import statistics
import time
from collections import Counter
from dataclasses import dataclass, field

from workspace_context.model import words

ANALYSIS = "analisis.json"
OBJ_MIN = 0.3          # puntuación mínima de un objeto del análisis para contarlo
_DOC_EXTS = None       # se rellena con las extensiones de los entornos y workspaces registrados


@dataclass
class FolderSignals:
    folder: str
    name_words: tuple = ()          # de la carpeta (y de la descripción/etiquetas que se pasen)
    parent_words: tuple = ()        # de las dos carpetas de arriba
    n_photos: int = 0
    n_raw: int = 0
    exts: dict = field(default_factory=dict)      # {".arw": 812, ".pftattoo": 2}
    docs: dict = field(default_factory=dict)      # solo documentos de PhootFlow: {".pftattoo": 2}
    sampled: int = 0                # fotos con EXIF leído
    cameras: list = field(default_factory=list)   # «SONY ILCE-6700» por frecuencia
    lenses: list = field(default_factory=list)
    days: int = 0                   # días distintos de captura en la muestra
    iso: float = 0.0                # mediana
    focal: float = 0.0              # mediana en mm
    portrait_share: float = 0.0     # fotos en vertical (de la muestra con tamaño)
    analyzed: int = 0               # fotos del análisis guardado
    scenes: dict = field(default_factory=dict)    # {"Deporte": 0.62, …}: fracción de fotos por su tipo más probable
    objects: dict = field(default_factory=dict)   # {"pelota": 0.4, "persona": 0.9}: fracción de fotos con ello
    faces: float = 0.0              # fracción de fotos con alguna cara
    ai: dict = field(default_factory=dict)        # lo mismo que `scenes`, de la IA al abrir (nivel 4, opcional)
    ai_n: int = 0
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def doc_exts() -> set:
    """Extensiones de documentos de PhootFlow: las de los entornos y las de los workspaces registrados."""
    from workspace_context import targets as T
    out = {e for ex in T.ENV_EXTS.values() for e in ex}
    from workspaces import registry as R
    out |= {w.file_ext.lower() for w in R.catalog() if w.file_ext}
    return out


def _photo_exts() -> tuple[set, set]:
    import engine as E
    return set(E.RAW_EXT), set(E.IMG_EXT)


def _sample(items: list, n: int) -> list:
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def _exif(paths: list, out: FolderSignals) -> None:
    import engine as E
    cams, lenses, days, isos, focals = Counter(), Counter(), set(), [], []
    vertical = sized = 0
    for p in paths:
        ph = E.Photo(p)
        try:
            E.read_meta(ph)
        except Exception:  # noqa: BLE001  (una foto rara no corta la muestra)
            continue
        m = ph.meta or {}
        if not m and not ph.when:
            continue
        out.sampled += 1
        cam = " ".join(str(m.get(k, "")).strip() for k in ("make", "model")).strip()
        if cam:
            cams[cam] += 1
        if m.get("lens"):
            lenses[str(m["lens"]).strip()] += 1
        if ph.when:
            days.add(ph.when.date())
        if ph.iso:
            isos.append(ph.iso)
        f = _num(m.get("focal"))
        if f:
            focals.append(f)
        wh = _size(p)
        if wh:
            sized += 1
            vertical += wh[1] > wh[0]
    out.cameras = [c for c, _ in cams.most_common()]
    out.lenses = [c for c, _ in lenses.most_common()]
    out.days = len(days)
    out.iso = float(statistics.median(isos)) if isos else 0.0
    out.focal = float(statistics.median(focals)) if focals else 0.0
    out.portrait_share = vertical / sized if sized else 0.0


def _size(path: str):
    """(ancho, alto) como se ve la foto, leyendo solo la cabecera; None con los RAW o si no se puede."""
    import engine as E
    if E.is_raw(path):
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            if (im.getexif() or {}).get(0x0112, 1) in (5, 6, 7, 8):
                w, h = h, w
        return w, h
    except Exception:  # noqa: BLE001
        return None


def _num(v) -> float:
    """«200», «[200]», «35/2», [Ratio(35, 2)] -> número; 0 si no se entiende."""
    if v is None:
        return 0.0
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
        if v is None:
            return 0.0
    s = str(v).strip("[] ")
    try:
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(s)
    except ValueError:
        return 0.0


def read_analysis(work_dir: str, out: FolderSignals) -> None:
    """Reparto de escenas, objetos y caras del análisis que Events guardó (si lo hay)."""
    try:
        with open(os.path.join(work_dir, ANALYSIS), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(rows, dict):
        return
    votes, objs, n, n_faces = Counter(), Counter(), 0, 0
    for r in rows.values():
        d = (r or {}).get("data") if isinstance(r, dict) else None
        if not isinstance(d, dict):
            continue
        n += 1
        sa = d.get("scene_ai")
        if isinstance(sa, dict) and sa:
            try:
                votes[max(sa, key=lambda k: float(sa[k]))] += 1
            except (TypeError, ValueError):
                pass
        seen = set()
        for o in d.get("objects") or []:
            try:
                if float(o[1]) >= OBJ_MIN:
                    seen.add(str(o[0]))
            except (TypeError, ValueError, IndexError):
                continue
        objs.update(seen)
        if d.get("face_boxes") or d.get("faces"):
            n_faces += 1
    out.analyzed = n
    if n:
        nv = sum(votes.values())
        out.scenes = {k: round(v / nv, 3) for k, v in votes.most_common()} if nv else {}
        out.objects = {k: round(v / n, 3) for k, v in objs.most_common()}
        out.faces = round(n_faces / n, 3)


def collect(folder: str, out_dir: str = "", description: str = "", tags=(), deep: bool = True,
            sample: int = 24) -> FolderSignals:
    """Las señales de `folder`. `out_dir` = carpeta de salida de Events (por defecto «<carpeta>/Editadas»).
    `deep=False` se salta el EXIF (lo único que abre archivos de fotos)."""
    t0 = time.perf_counter()
    folder = os.path.normpath(folder)
    out = FolderSignals(folder)
    out.name_words = words(" ".join([os.path.basename(folder), description or "", *map(str, tags or ())]))
    parents, p = [], folder
    for _ in range(2):
        p2 = os.path.dirname(p)
        if not p2 or p2 == p:
            break
        parents.append(os.path.basename(p2))
        p = p2
    out.parent_words = tuple(w for w in words(" ".join(parents)) if w not in out.name_words)
    raw, img = _photo_exts()
    docs = doc_exts()
    photos, exts = [], Counter()
    try:
        with os.scandir(folder) as it:
            for e in it:
                if not e.is_file():
                    continue
                ext = os.path.splitext(e.name)[1].lower()
                if not ext:
                    continue
                exts[ext] += 1
                if ext in raw or ext in img:
                    photos.append(e.path)
    except OSError:
        pass
    out.exts = dict(exts.most_common())
    out.docs = {e: n for e, n in out.exts.items() if e in docs}
    # un RAW con su JPG gemelo es una foto (como engine.list_photos)
    stems = Counter(os.path.splitext(os.path.basename(p))[0].lower() for p in photos)
    out.n_photos = len(stems)
    out.n_raw = sum(1 for p in photos if os.path.splitext(p)[1].lower() in raw)
    if deep and photos:
        photos.sort()
        _exif(_sample(photos, sample), out)
    read_analysis(os.path.join(out_dir or os.path.join(folder, "Editadas"), ".phootflow"), out)
    out.elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    return out


def with_ai(sig: FolderSignals, scores: list) -> FolderSignals:
    """Nivel 4 (opcional): añade el voto de la IA sobre miniaturas. `scores` = lista de {escena: probabilidad},
    una por miniatura (lo que da `scene_ai.SceneAI.scores`). Quien llama decide si se puede usar la IA."""
    votes = Counter()
    for s in scores or []:
        if isinstance(s, dict) and s:
            votes[max(s, key=s.get)] += 1
    n = sum(votes.values())
    sig.ai = {k: round(v / n, 3) for k, v in votes.most_common()} if n else {}
    sig.ai_n = n
    return sig
