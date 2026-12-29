"""AI VECTORIZATION ENGINE: el único contrato que usan los entornos (sin Qt).

    eng = get_engine()
    job = eng.submit("foto.jpg", profile="logo_icon", module="graphics", on_update=cb)   # no bloquea
    eng.get(job.id) / eng.record(job.id)        # estado, progreso, avisos, métricas
    eng.cancel(job.id)
    eng.import_as(job.id, "graphics_vector")    # o "svg", "vector_nodes", "file_svg", "file_png", "library"
    eng.profiles()                              # perfiles con el proveedor que los haría ahora

Equivale a los endpoints de la especificación (POST /vectorize, GET /{id}, POST /{id}/import, POST /{id}/cancel,
GET /profiles) en un programa de escritorio. El original nunca se toca: solo se lee.
"""
from __future__ import annotations

import copy
import os
import shutil
import threading
import time
from typing import Callable

import numpy as np

from ai_core.jobs import DONE, Job, JobQueue, new_id

from . import profiles as P
from . import render as R
from . import optimize as OPT
from . import sanitize as S
from .classic import ClassicProvider
from .store import Store, cache_key, library_dir, write_png, write_text

MODULES = ("vector", "graphics", "edits", "studio", "events", "flow", "fashion", "tattoo")
TARGETS = ("svg", "graphics_vector", "vector_nodes", "file_svg", "file_png", "library")
MAX_FILE_BYTES = 300 * 1024 * 1024
MAX_PIXELS = 100_000_000
MIN_SIDE = 32
LOAD_SIDE = 2048          # lado largo con que se lee la imagen (ningún perfil pide más)
PREVIEW_SIDE = 1024


class VectorizeError(ValueError):
    """Petición no válida (origen, perfil, módulo, proveedor o destino)."""


def load_source(source, crop=None) -> tuple[np.ndarray, dict]:
    """Ruta o array → RGB/RGBA uint8 a ≤ LOAD_SIDE, con su procedencia. Valida tamaños y formato."""
    info: dict = {}
    if isinstance(source, np.ndarray):
        a = source
        if a.ndim != 3 or a.shape[2] not in (3, 4):
            raise VectorizeError("La imagen tiene que ser RGB o RGBA")
        if a.dtype != np.uint8:
            a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8) if a.dtype.kind == "f" else a.astype(np.uint8)
        info["path"] = ""
    else:
        path = os.path.abspath(str(source))
        if not os.path.isfile(path):
            raise VectorizeError("No se encuentra la imagen")
        st = os.stat(path)
        if st.st_size > MAX_FILE_BYTES:
            raise VectorizeError("La imagen pesa demasiado (máx. 300 MB)")
        info.update(path=path, mtime=st.st_mtime, size=st.st_size)
        import engine as E
        ext = os.path.splitext(path)[1].lower()
        if ext in E.RAW_EXT:
            import graphics_engine as G
            a = G.load_rgb(path, LOAD_SIDE)
            if a is None:
                raise VectorizeError("No se pudo revelar el RAW")
        elif ext in E.IMG_EXT or ext in (".heic", ".heif", ".hif"):
            from PIL import Image, ImageOps
            with Image.open(path) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise VectorizeError("La imagen tiene demasiados píxeles (máx. 100 MP)")
                im = ImageOps.exif_transpose(im)
                im.thumbnail((LOAD_SIDE, LOAD_SIDE))
                has_a = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
                a = np.asarray(im.convert("RGBA" if has_a else "RGB"))
        else:
            raise VectorizeError(f"Formato no admitido: {ext or 'sin extensión'}")
    if a.shape[0] * a.shape[1] > MAX_PIXELS:
        raise VectorizeError("La imagen tiene demasiados píxeles (máx. 100 MP)")
    if crop:
        x, y, w, h = (float(v) for v in crop)  # fracciones 0..1 del original
        H, W = a.shape[:2]
        x0, y0 = int(np.clip(x, 0, 1) * W), int(np.clip(y, 0, 1) * H)
        x1, y1 = int(np.clip(x + w, 0, 1) * W), int(np.clip(y + h, 0, 1) * H)
        a = a[y0:y1, x0:x1]
        info["crop"] = [x, y, w, h]
    if min(a.shape[:2]) < MIN_SIDE:
        raise VectorizeError(f"La imagen es demasiado pequeña (mín. {MIN_SIDE} px)")
    if max(a.shape[:2]) > LOAD_SIDE:
        import cv2
        s = LOAD_SIDE / max(a.shape[:2])
        a = cv2.resize(a, (round(a.shape[1] * s), round(a.shape[0] * s)), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(a), info


def svg_to_graphics_vector(svg: str) -> dict:
    """SVG saneado → elemento `vector` de Graphics ({"viewbox", "paths": [{fill, d[, grad]}]}), si es solo trazados
    rellenos sin transformaciones (lo que da el proveedor clásico). Si no, VectorizeError. Un relleno con degradado
    lineal pasa a `grad` del trazado (en coordenadas del viewbox, lo pinta `graphics_engine.path_brush`) y `fill`
    queda con el color medio de sus paradas, para lo que no sabe de degradados; se cuentan en `"gradients"`."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(svg.split("?>", 1)[-1])
    vb = [float(v) for v in root.get("viewBox").split()]
    grads: dict[str, dict] = {}
    for el in root.iter():
        if S._local(el.tag) == "linearGradient" and el.get("id"):
            stops = []
            for c in el:
                col = c.get("stop-color", "")
                if S._local(c.tag) != "stop" or not (len(col) == 7 and col.startswith("#")):
                    continue
                off = c.get("offset", "0").strip()
                o = float(off[:-1]) / 100 if off.endswith("%") else float(off or 0)
                stops.append({"o": min(1.0, max(0.0, o)), "c": col.upper()})
            if len(stops) >= 2 and el.get("gradientUnits") == "userSpaceOnUse":
                rgb = [[int(s["c"][i:i + 2], 16) for i in (1, 3, 5)] for s in stops]
                g = {"type": "linear", "stops": stops}
                for k in ("x1", "y1", "x2", "y2"):
                    g[k] = float(el.get(k, "0"))
                grads[el.get("id")] = {"grad": g, "mean": "#%02X%02X%02X" % tuple(round(v) for v in np.mean(rgb, 0))}
    paths, n_grad = [], 0
    for el in root.iter():
        name = S._local(el.tag)
        if name in ("svg", "defs", "linearGradient", "stop"):
            continue
        fill, grad = el.get("fill") or "", None
        if fill.startswith("url(#") and fill[5:-1] in grads:
            ref = grads[fill[5:-1]]
            fill, grad, n_grad = ref["mean"], copy.deepcopy(ref["grad"]), n_grad + 1
        if name != "path" or el.get("transform") or not fill.startswith("#") or len(el):
            raise VectorizeError("Este SVG tiene partes que Graphics no edita como trazados: insértalo como SVG")
        sp = {"fill": fill, "d": OPT.to_abs(el.get("d")) or el.get("d")}  # Graphics lee absoluto
        if grad:
            sp["grad"] = grad
        paths.append(sp)
    if vb[0] or vb[1]:
        raise VectorizeError("viewBox desplazado: insértalo como SVG")
    out = {"viewbox": [vb[2], vb[3]], "paths": paths}
    if n_grad:
        out["gradients"] = n_grad
    return out


class VectorizeEngine:
    def __init__(self, base: str | None = None, providers=None, workers: int = 1):
        self.store = Store(base)
        self.providers = {p.id: p for p in (providers or [ClassicProvider()])}
        self.queue = JobQueue(workers, "vectorize")
        self._lock = threading.Lock()
        self.store.mark_interrupted()
        self.store.cleanup()

    # ------------------------------------------------------------- consulta
    def profiles(self, module: str | None = None) -> list[dict]:
        out = []
        for p in P.PROFILES.values():
            prov = self._pick(p, "auto", raise_=False)
            out.append({**p.to_dict(), "provider": prov.id if prov else None, "available": prov is not None})
        return out

    def provider_info(self) -> list[dict]:
        return [{"id": p.id, "name": p.name, "model": p.model, "version": p.version, "local": p.local,
                 "available": p.available()[0], "reason": p.available()[1]} for p in self.providers.values()]

    def _pick(self, profile: P.Profile, wanted: str, raise_: bool = True):
        if wanted != "auto":
            p = self.providers.get(wanted)
            if p is None:
                if raise_:
                    raise VectorizeError(f"Proveedor desconocido: {wanted}")
                return None
            ok, why = p.available()
            if not ok or not p.supports(profile):
                if raise_:
                    raise VectorizeError(why or f"{p.name} no hace el perfil «{profile.name}»")
                return None
            return p
        for p in self.providers.values():
            if p.available()[0] and p.supports(profile):
                return p
        if raise_:
            raise VectorizeError(f"Ningún proveedor disponible para «{profile.name}»")
        return None

    # ------------------------------------------------------------- trabajos
    def submit(self, source, profile: str = P.DEFAULT, module: str = "vector", params: dict | None = None,
               provider: str = "auto", on_update: Callable[[Job], None] | None = None,
               origin: dict | None = None) -> Job:
        """`origin`: procedencia cuando `source` es un array ya leído ({"path", "asset_id", "node"…})."""
        if module not in MODULES:
            raise VectorizeError(f"Módulo desconocido: {module}")
        prof = P.get(profile)
        prov = self._pick(prof, provider)
        params = dict(params or {})
        crop = params.pop("crop", None)
        if isinstance(source, (str, os.PathLike)) and not os.path.isfile(str(source)):
            raise VectorizeError("No se encuentra la imagen")
        job = Job("vz", new_id("vz"), on_update)
        job.data["record"] = rec = {
            "id": job.id, "status": "queued", "progress": 0.0, "created": job.created,
            "started": None, "finished": None, "user": "local", "module": module,
            "source": {"path": os.path.abspath(str(source)) if not isinstance(source, np.ndarray) else "",
                       **(origin or {})},
            "profile": prof.id, "params": {k: v for k, v in params.items() if not isinstance(v, np.ndarray)},
            "provider": prov.id, "model": prov.model, "model_version": prov.version, "local": prov.local,
            "metrics": {}, "warnings": [], "error": None, "outputs": {}, "imported_into": [],
            "saved_to_library": None, "cached_from": None,
        }
        self.store.save_job(rec)
        job.data["_args"] = (source, crop, prof, prov, params)
        return self.queue.submit(job, self._run, on_final=self._final)

    def _run(self, job: Job):
        source, crop, prof, prov, params = job.data.pop("_args")
        rec = job.data["record"]
        rec["status"], rec["started"] = "running", time.time()
        job.report(0.02, "Abriendo la imagen")
        img, info = load_source(source, crop)
        rec["source"].update({k: v for k, v in info.items() if v or k not in rec["source"]})
        rec["source"]["work_size"] = [int(img.shape[1]), int(img.shape[0])]
        h, w = img.shape[:2]
        job.check()
        d = self.store.job_dir(job.id)
        write_png(os.path.join(d, "input.png"), img)

        key = cache_key(img, prof.id, rec["params"], prov.id, f"{prov.version}+opt{OPT.VERSION}")
        hit = self.store.cache_get(key) if not any(isinstance(v, np.ndarray) for v in params.values()) else None
        if hit:
            for name in ("raw.svg", "clean.svg", "preview.png"):
                shutil.copyfile(self.store.path(hit, name), os.path.join(d, name))
            old = self.store.load_job(hit) or {}
            rec["metrics"] = {**old.get("metrics", {}), "seconds": 0.0}
            rec["cached_from"] = hit
            for wtxt in old.get("warnings", []):
                job.warn(wtxt)
            job.report(1.0, "Recuperado de un trabajo anterior igual")
        else:
            def progress(f, msg):
                job.report(0.05 + 0.75 * f, msg)
            raw = prov.run(img, prof, params, progress, job.cancel_event)
            job.check()
            write_text(os.path.join(d, "raw.svg"), raw.svg)  # intacto, no se vuelve a abrir
            for wtxt in raw.warnings:
                job.warn(wtxt)
            job.report(0.82, "Validando y limpiando el SVG")
            res = S.sanitize(raw.svg, size=(w, h), simplify=prof.simplify)
            for wtxt in res.warnings:
                job.warn(wtxt)
            write_text(os.path.join(d, "clean.svg"), res.svg)
            job.report(0.9, "Comprobando que se pinta bien")
            pw, ph = R.fit(w, h, PREVIEW_SIDE)
            prev = R.render(res.svg, pw, ph)
            write_png(os.path.join(d, "preview.png"), prev)
            fid = R.fidelity(img, prev)
            sim = R.ssim(img, prev)
            if (prof.min_fidelity and fid < prof.min_fidelity) or (prof.min_ssim and sim < prof.min_ssim):
                job.warn(f"Poco fiel al original (color {fid:.0f}/100, forma {sim * 100:.0f}/100): prueba "
                         "«Fiel al original» o «Máximo detalle»")
            rec["metrics"] = {**raw.metrics, **res.stats, "fidelity": fid, "ssim": sim, "truncated": res.truncated,
                              "bytes_raw": len(raw.svg.encode("utf-8"))}
            self.store.cache_put(key, job.id)
        rec["outputs"] = {"raw": "raw.svg", "clean": "clean.svg", "preview": "preview.png", "input": "input.png"}
        return {"svg": self.store.path(job.id, "clean.svg"), "preview": self.store.path(job.id, "preview.png")}

    def _final(self, job: Job):
        rec = job.data["record"]
        rec.update(status=job.status, error=job.error, warnings=list(job.warnings), finished=time.time(),
                   progress=1.0 if job.status == DONE else job.progress)
        if job.data.get("traceback"):
            rec["traceback"] = job.data["traceback"]
        self.store.save_job(rec)

    def get(self, job_id: str) -> Job | None:
        return self.queue.get(job_id)

    def record(self, job_id: str) -> dict | None:
        j = self.queue.get(job_id)
        if j is not None and not j.is_final:
            return {**j.data["record"], "status": j.status, "progress": j.progress, "message": j.message}
        return self.store.load_job(job_id)

    def jobs(self) -> list[dict]:
        return self.store.list_jobs()

    def cancel(self, job_id: str) -> bool:
        j = self.queue.get(job_id)
        if j is None or j.is_final:
            return False
        j.cancel()
        if j.status == "cancelled":  # no había empezado: _final no llega a correr
            self._final(j)
        return True

    def wait(self, job_id: str, timeout: float | None = None) -> dict | None:
        j = self.queue.get(job_id)
        if j is not None:
            j.wait(timeout)
        return self.record(job_id)

    # ------------------------------------------------------------- resultados
    def clean_svg(self, job_id: str) -> str:
        rec = self.store.load_job(job_id)
        if not rec or rec.get("status") != "done":
            raise VectorizeError("El trabajo no ha terminado bien")
        with open(self.store.path(job_id, "clean.svg"), encoding="utf-8") as f:
            return f.read()

    def import_as(self, job_id: str, target: str, dest: str = "", module: str = "", size: int = 0,
                  name: str = "", library=None):
        """Prepara el resultado para el destino; el entorno lo inserta. Nunca toca el original.

        svg → texto saneado · graphics_vector → dict de Graphics · vector_nodes → (grupo, ImportReport) de VECTOR
        · file_svg/file_png → escribe en `dest` · library → copia a la biblioteca de vectores y devuelve la ficha.
        """
        if target not in TARGETS:
            raise VectorizeError(f"Destino desconocido: {target}")
        svg = self.clean_svg(job_id)
        rec = self.store.load_job(job_id)
        out = None
        if target == "svg":
            out = svg
        elif target == "graphics_vector":
            out = svg_to_graphics_vector(svg)
        elif target == "vector_nodes":
            import vector_svg
            out = vector_svg.parse_svg(svg, untrusted=True)  # ya saneado; y aun así, como SVG de fuera
        elif target == "file_svg":
            if not dest:
                raise VectorizeError("Falta el archivo de destino")
            write_text(dest, svg)
            out = dest
        elif target == "file_png":
            if not dest:
                raise VectorizeError("Falta el archivo de destino")
            res = S.sanitize(svg)
            pw, ph = R.fit(res.width, res.height, size or max(res.width, res.height))
            write_png(dest, R.render(svg, pw, ph))
            out = dest
        elif target == "library":
            out = self.save_to_library(job_id, name=name, library=library)
        if target in ("graphics_vector", "vector_nodes") and module:
            rec.setdefault("imported_into", []).append({"module": module, "target": target, "at": time.time()})
            self.store.save_job(rec)
        return out

    def save_to_library(self, job_id: str, name: str = "", library=None) -> dict:
        """Copia clean.svg y su vista previa a `ia/vectores/` y la registra (con su origen) en la biblioteca común
        de FLOW si se pasa `library` (flow_assets.Library). Devuelve la ficha del recurso."""
        svg = self.clean_svg(job_id)
        rec = self.store.load_job(job_id)
        lib_dir = library_dir(self.store.base)
        os.makedirs(lib_dir, exist_ok=True)
        stem = "".join(c for c in (name or os.path.splitext(os.path.basename(rec["source"].get("path") or "vector"))[0])
                       if c.isalnum() or c in " -_").strip() or "vector"
        path = os.path.join(lib_dir, f"{stem} ({rec['profile']}) {job_id[-6:]}.svg")
        write_text(path, svg)
        shutil.copyfile(self.store.path(job_id, "preview.png"), path[:-4] + ".png")
        meta = {"job": job_id, "source": rec["source"].get("path", ""), "profile": rec["profile"],
                "provider": rec["provider"], "model": rec["model"], "model_version": rec["model_version"]}
        try:
            import flow_assets
            asset = flow_assets.asset_record(path, module="ai_vector", kind="vector", **meta)
        except Exception:  # biblioteca de FLOW no disponible: ficha mínima
            asset = {"id": "", "kind": "vector", "module": "ai_vector", "path": path, "meta": meta}
        if library is not None:
            asset = library.add(asset)
        rec["saved_to_library"] = asset.get("id") or path
        self.store.save_job(rec)
        return asset

    def shutdown(self):
        self.queue.shutdown()


_ENGINE: VectorizeEngine | None = None
_ENGINE_LOCK = threading.Lock()


def get_engine() -> VectorizeEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = VectorizeEngine()
        return _ENGINE
