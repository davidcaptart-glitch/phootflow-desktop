"""SIGNAGE STUDIO · El vehículo en 3D con sus láminas puestas, al día (sin ventanas).

    c = open_car(cfg, proyecto, variante)       # la escena de `render3d.link.vehicle_scene`: un objeto por cara y por pieza suelta
    c.changed()                                 # {"faces": [caras], "vehicle": bool}: qué se ha tocado desde que se pintó; no pinta nada
    c.refresh()                                 # repinta solo esas caras; el vehículo entero solo si ha cambiado su ficha
    c.notes                                     # lo que hay que saber: plantilla de otra versión, imágenes que faltan, medidas orientativas…

El arte va **a escala**: cada punto de la carrocería enseña el de su cara en la lámina (mm del vehículo), sin adaptarlo a la curva. Lo que
se separa de verdad por la curva lo dice `signage.stretch`. Es solo una vista: nada de producción sale de aquí (`signage.produce`).

`link` (RENDER) usa lo mismo: `face_sigs` para decir qué cara ha cambiado y `notes` para avisar igual.
"""
from __future__ import annotations

import os

from render3d import link as L
from render3d import scene as SC
from signage import catalog as C
from signage import mesh3d as M3
from signage import sheet as SH


def face_sigs(var: dict, v: dict, sheets: dict) -> dict[str, str]:
    """{cara: huella de lo que se ve en ella}, y «» = la del vehículo (su geometría y sus zonas)."""
    color = M3.body_color(sheets, var)
    out = {"": L._sig(v["sha256"], v.get("model_version"))}
    for f in SH.faces_of(v):
        d = sheets.get(f)
        seen = [d.get("w"), d.get("h"), (d.get("signage") or {}).get("origin"), SH.art_elements(d)] if d else None
        out[f] = L._sig(color, seen, L._files(L._images(seen[3])) if seen else [])
    return out


def notes(ref: dict | None, cat: C.Catalog, v: dict, sheets: dict) -> list[str]:
    """Avisos de la vista, en el orden en que importan."""
    names = lambda fs: ", ".join(L.FACE_NAMES[f].lower() for f in fs)  # noqa: E731
    faces = SH.faces_of(v)
    out = [t] if (t := C.check_ref(ref, cat)) else []
    if old := [f for f in faces if sheets.get(f) and SH.is_stale(sheets[f], v)]:
        out.append(f"La lámina se hizo con otra versión de este vehículo ({names(old)}): rehaz la plantilla y mira que todo siga en su sitio.")
    if none := [f for f in faces if not sheets.get(f)]:
        out.append(f"Sin lámina: {names(none)}. Se ven del color de la carrocería.")
    gone = sorted({p for d in sheets.values() if d for p in L._images(SH.art_elements(d)) if p and not os.path.isfile(p)})
    if gone:
        out.append("Faltan imágenes de la lámina: " + ", ".join(os.path.basename(p) for p in gone) + ".")
    return out + ([t] if (t := rough(v)) else [])


def rough(v: dict) -> str:
    """Si las medidas de alguna cara son orientativas, lo que hay que saber; si no, «»."""
    faces = SH.faces_of(v)
    soft = [f for f in faces if not C.production_ready(C.face_precision(v, f))]
    where = "" if soft == faces else " en " + ", ".join(L.FACE_NAMES[f].lower() for f in soft)
    return f"Medidas orientativas{where}: sirve para enseñar la idea, no para fabricar." if soft else ""


class Car:
    def __init__(self, cfg: str, pid: str, vid: str):
        self.cfg, self.src = cfg, {"kind": "vehicle", "project": pid, "item": vid}
        self.scene: dict = {}
        self.sigs: dict[str, str] = {}
        self.notes: list[str] = []
        self._draw(self._read())

    def _read(self) -> tuple:
        from signage.store import STORE
        var, v, sheets, folder, self.name = L._vehicle(self.cfg, self.src)
        return var, v, sheets, folder, STORE.load(self.cfg, self.src["project"])["vehicle"]

    def _draw(self, now: tuple) -> None:
        var, v, sheets, folder, ref = now
        self.scene, warn = L.vehicle_scene(var, v, sheets, folder)
        self.finish = var.get("finish", "gloss")
        self.sigs, self.vehicle = face_sigs(var, v, sheets), v
        self.notes = notes(ref, C.Catalog(self.cfg), v, sheets) + warn

    def _diff(self, sigs: dict) -> dict:
        faces = [f for f in sigs if f and sigs[f] != self.sigs.get(f)]
        return {"faces": faces, "vehicle": sigs[""] != self.sigs.get("") or set(sigs) != set(self.sigs)}

    def changed(self) -> dict:
        """Lanza `LookupError` si la variante o el vehículo ya no están."""
        return self._diff(face_sigs(*self._read()[:3]))

    def refresh(self) -> dict:
        """Lo pone al día y devuelve lo que ha cambiado. Los objetos de la escena siguen siendo los mismos si el vehículo no cambia."""
        import graphics_engine as G
        now = self._read()
        var, v, sheets, _folder, ref = now
        sigs = face_sigs(var, v, sheets)
        got = self._diff(sigs)
        if got["vehicle"]:
            self._draw(now)
            return got
        color, cache = M3.body_color(sheets, var), G.ImageCache()
        mats = {m["name"]: m for m in self.scene["materials"].values()}
        for f in got["faces"]:
            if m := mats.get(L.FACE_NAMES[f]):              # textura nueva y no la misma con otros datos: el visor la guarda por su id
                base, _orm, _rect = L._face_maps(v, f, sheets.get(f), color, cache)
                self.scene["textures"].pop(m["maps"]["base"], None)
                m["maps"]["base"] = SC.add_texture(self.scene, base, name=L.FACE_NAMES[f], wrap="clamp")
        if var.get("finish", "gloss") != self.finish:
            self.finish = var.get("finish", "gloss")
            L.set_finish(self.scene, self.finish)
            got["finish"] = True
        for m in self.scene["materials"].values():           # espejos, ruedas y demás van del color de la carrocería
            if m["name"] == "Pintura":
                m["color"] = color
        self.sigs, self.notes = sigs, notes(ref, C.Catalog(self.cfg), v, sheets) + [t for t in self.notes if t.startswith("La escala del modelo")]
        return got


def open_car(cfg: str, pid: str, vid: str) -> Car:
    return Car(cfg, pid, vid)
