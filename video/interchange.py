"""El montaje, para seguirlo en otro programa (OpenTimelineIO, `.otio`: texto JSON, sin librerías). Sin Qt.

Va lo que el formato sabe decir: qué trozo de cada archivo, dónde, en qué pista y los pasos suaves. Los originales van por
referencia, en su sitio; el sonido que solo vive dentro del proyecto (la voz grabada, la mezcla de la charla, las canciones)
se copia al lado, porque allí el programa lo quita cuando ya no lo usa. `lost` dice lo que no va: se enseña antes de guardar.

- Todo se cuenta en imágenes del vídeo. En PhootFlow un paso suave monta un trozo sobre otro; en OTIO los trozos se tocan y el
  paso ocupa un poco de cada uno: se corta por la mitad de lo montado y no cambia ni lo que dura ni qué imagen se ve.
- El sonido de los vídeos va en sus propias pistas, como lo esperan los demás. Lo callado no se lleva: hay programas que no
  hacen caso de la marca y sonaría dos veces.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import threading
import uuid

import video.export as X
import video.model as M
import video.sound as S

EXT = ".otio"
BLOCK = 4 << 20
SIDE = " - sonido"


def _t(doc: dict, n: int) -> dict:
    return {"OTIO_SCHEMA": "RationalTime.1", "rate": float(M.fps_of(doc)), "value": float(n)}


def _range(doc: dict, a: int, n: int) -> dict:
    return {"OTIO_SCHEMA": "TimeRange.1", "start_time": _t(doc, a), "duration": _t(doc, n)}


def _item(schema: str, name: str = "", **kw) -> dict:
    return {"OTIO_SCHEMA": schema, "metadata": {}, "name": name, **kw}


def _gap(doc: dict, n: int) -> dict:
    return _item("Gap.1", source_range=_range(doc, 0, n), effects=[], markers=[], enabled=True)


def _track(kind: str, name: str, children: list) -> dict:
    return _item("Track.1", name, kind=kind, source_range=None, effects=[], markers=[], enabled=True, children=children)


def _clip(doc: dict, m: dict, path: str, a: int, n: int) -> dict:
    whole = a + n if m["kind"] in M.SILENT else max(a + n, M.frame_at(doc, M.T(m.get("duration") or 0)))
    name = os.path.basename(path)
    ref = _item("ExternalReference.1", name, available_range=_range(doc, 0, whole), available_image_bounds=None, target_url=pathlib.Path(os.path.abspath(path)).as_uri())
    return _item("Clip.2", name, source_range=_range(doc, a, n), effects=[], markers=[], enabled=True,
                 media_references={"DEFAULT_MEDIA": ref}, active_media_reference_key="DEFAULT_MEDIA")


def _pieces(doc: dict, track: dict, end: int) -> list[dict]:
    """Cada trozo con las imágenes que le tocan una vez repartidos los pasos: {c, a, b, src, before, after}."""
    out = []
    steps = M.transitions(track) if track["kind"] == "video" else [M.F(0)] * len(track["clips"])
    for c, d in zip(track["clips"], steps):
        a, b, n = M.frame_at(doc, c["start"]), min(end, M.frame_at(doc, M.end(c))), M.frame_at(doc, d)
        first, src = a, M.frame_at(doc, c["in"])
        if n and out:
            out[-1]["b"] = a = a + n // 2
        if b > a:
            out.append({"c": c, "a": a, "b": b, "src": src + a - first, "before": n // 2, "after": n - n // 2, "step": n})
    return out


def _lay(doc: dict, pieces: list[dict], paths: dict, steps: bool, takes=lambda m: True) -> list[dict]:
    kids, at = [], 0
    for p in pieces:
        m = doc["media"][p["c"]["media"]]
        if not takes(m):
            continue
        if p["a"] > at:
            kids.append(_gap(doc, p["a"] - at))
        if steps and p["step"]:
            kids.append(_item("Transition.1", transition_type="SMPTE_Dissolve", in_offset=_t(doc, p["before"]), out_offset=_t(doc, p["after"])))
        kids.append(_clip(doc, m, paths[p["c"]["media"]], p["src"], p["b"] - p["a"]))
        at = p["b"]
    return kids


def _lanes(pieces: list[dict]) -> list[list[dict]]:
    """Dos sonidos a la vez en una pista: en OTIO, cada uno en la suya."""
    out: list[list[dict]] = []
    for p in pieces:
        lane = next((x for x in out if x[-1]["b"] <= p["a"]), None)
        if lane is None:
            out.append([p])
        else:
            lane.append(p)
    return out


def build(doc: dict, paths: dict | None = None) -> dict:
    """El vídeo como documento de OTIO. `paths` = dónde está cada archivo, si no es en su sitio."""
    paths = {i: (paths or {}).get(i) or m["path"] for i, m in doc["media"].items()}
    end, heard = M.frames(doc), {t["id"] for t in S.heard(doc)}
    video, audio, marks = [], [], []
    for t in doc["tracks"]:
        if t["kind"] == "title":
            for c in t["clips"]:
                a, b = M.frame_at(doc, c["start"]), min(end, M.frame_at(doc, M.end(c)))
                if b > a:
                    text = c["text"] if "text" in c else doc["media"][c["media"]].get("name") or "Animación"
                    marks.append(_item("Marker.2", " ".join(text.split()), color="PURPLE", marked_range=_range(doc, a, b - a), comment=text))
            continue
        ps, name = _pieces(doc, t, end), t.get("name") or ("Vídeo" if t["kind"] == "video" else "Sonido")
        if t["kind"] == "video":
            video.append(_track("Video", name, _lay(doc, ps, paths, True)))
        if t["id"] in heard:
            for lane in _lanes(ps):
                kids = _lay(doc, lane, paths, False, lambda m: m["kind"] == "audio" or (m["kind"] == "video" and m.get("sound", True)))
                if kids:
                    audio.append(_track("Audio", name if t["kind"] == "audio" else "Sonido del vídeo", kids))
    w, h = M.FORMATS[doc["format"]]
    stack = _item("Stack.1", "tracks", source_range=None, effects=[], markers=marks, enabled=True, children=video + audio)
    out = _item("Timeline.1", doc["name"] or "Vídeo sin título", global_start_time=None, tracks=stack)
    out["metadata"] = {"phootflow": {"width": w, "height": h, "fps": str(doc["fps"])}}
    return out


def lost(doc: dict) -> list[str]:
    """Lo que este vídeo tiene y el archivo no sabe llevar, en palabras."""
    v = [c for t in M.tracks(doc, "video") for c in t["clips"]]
    snd = [(t, c) for t in S.heard(doc) for c in t["clips"]]
    over = [c for t in M.tracks(doc, "title") for c in t["clips"]]
    out = []
    if any("text" in c for c in over):
        out.append("Los textos: van como marcas, con lo que dicen y dónde.")
    if any("media" in c for c in over):
        out.append("Las animaciones de Motion: van como marcas. Sácalas desde Motion con fondo transparente.")
    if any((c.get("color") or {}).get(k) for c in v for k in (*M.COLOR_KEYS, "look")):
        out.append("El color rápido.")
    if any((c.get("frame") or {}).get(doc["format"], M.clean_frame({})) != M.clean_frame({}) for c in v):
        out.append("El encuadre de cada trozo.")
    if any((c.get("trans") or {}).get("kind") == "black" for c in v):
        out.append("Los pasos por negro: van como pasos suaves.")
    if any(c.get("fade_in") or c.get("fade_out") for c in [*v, *(c for _t, c in snd)]):
        out.append("Los principios y finales suaves.")
    if any(c.get("volume", 1) != 1 or c.get("points") or c.get("even") or t.get("volume", 1) != 1 or t.get("pan") for t, c in snd) or (doc.get("final") or {}).get("target"):
        out.append("El volumen.")
    if any(c.get("clean") for _t, c in snd):
        out.append("La limpieza del sonido.")
    if len(S.heard(doc)) < sum(t["kind"] != "title" for t in doc["tracks"]):
        out.append("Las pistas calladas.")
    return out


class Export:
    """Guarda el `.otio` y, al lado, el sonido propio del proyecto. Mismos mandos que `video.export.Export`."""
    noted = True                                           # no es una pieza de Library

    def __init__(self, doc: dict, out: str):
        self.doc, self.out = M.clone(doc), out if out.lower().endswith(EXT) else out + EXT
        self.state, self.stage, self.progress, self.error, self.path = X.RUNNING, "Guardando el montaje", 0.0, "", ""
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="video-otio", daemon=True)

    def start(self) -> "Export":
        self._thread.start()
        return self

    def cancel(self) -> None:
        self._stop.set()

    def wait(self, timeout: float | None = None) -> str:
        self._thread.join(timeout)
        return self.state

    def _place(self) -> tuple[str, str]:
        """El archivo y su carpeta de sonido, sin pisar ninguno de los dos."""
        root, k = self.out[:-len(EXT)], 1
        while True:
            r = root if k == 1 else f"{root} ({k})"
            if not os.path.exists(r + EXT) and not os.path.exists(r + SIDE):
                return r + EXT, r + SIDE
            k += 1

    def _run(self) -> None:
        part, side, made = "", "", False
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.out)), exist_ok=True)
            path, side = self._place()
            used = {c["media"] for t in S.heard(self.doc) for c in t["clips"] if c.get("media")}
            own = {i: m for i, m in self.doc["media"].items() if i in used and m.get("own") and m["kind"] == "audio"}
            total, done, paths, names = sum(os.path.getsize(m["path"]) for m in own.values()) or 1, 0, {}, set()
            if shutil.disk_usage(os.path.dirname(path) or ".").free < total * 1.02:
                raise M.VideoError("No hay sitio en el disco para copiar el sonido.")
            import export_visible as EV
            for i, m in own.items():
                os.makedirs(side, exist_ok=made)
                made = True
                stem, ext, k = EV.safe_name(m.get("name") or "Sonido"), os.path.splitext(m["path"])[1], 1
                stem = stem[:-len(ext)] if ext and stem.lower().endswith(ext.lower()) else stem
                while (name := stem + (f" ({k})" if k > 1 else "") + ext).lower() in names:
                    k += 1
                names.add(name.lower())
                paths[i] = os.path.join(side, name)
                with open(m["path"], "rb") as a, open(paths[i], "xb") as b:
                    while chunk := a.read(BLOCK):
                        if self._stop.is_set():
                            raise M.VideoError("Cancelado.")
                        b.write(chunk)
                        done += len(chunk)
                        self.progress = done / total * .98
            part = f"{path}.{uuid.uuid4().hex[:8]}.part"
            with open(part, "w", encoding="utf-8", newline="\n") as f:
                json.dump(build(self.doc, paths), f, ensure_ascii=False, indent=1)
            if self._stop.is_set():
                raise M.VideoError("Cancelado.")
            os.rename(part, path)
            self.path, self.progress, self.state = path, 1.0, X.DONE
        except Exception as e:  # noqa: BLE001 - se dice en la ventana
            if part and os.path.exists(part):
                os.remove(part)
            if made:
                shutil.rmtree(side, ignore_errors=True)   # la hizo este mismo trabajo, con copias
            if not self._stop.is_set():
                why = f"No se encuentra «{os.path.basename(e.filename or '')}»" if isinstance(e, FileNotFoundError) else getattr(e, "strerror", None) or e
                self.error = str(e) if isinstance(e, M.VideoError) else f"No se ha podido guardar el montaje: {why}."
            self.state = X.CANCELLED if self._stop.is_set() else X.FAILED
