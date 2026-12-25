"""PORTRAIT STUDIO, comp card de actor o modelo (sin Qt propio): un diseño **de Graphics** de dos caras en A5.

La plantilla es «Comp card» de `graphics_templates` (portada con una foto; dorso con cuatro, medidas y contacto): se
edita en Graphics como cualquier otro diseño, sin necesitar Flow. Aquí solo se rellena con las fotos acabadas
(`portrait.delivery.render`) y con lo que se haya escrito; lo que no se sabe no se pone ni se inventa, y su hueco se
quita.

Hace falta el permiso vigente de «casting» (`profiles.EXPORTS["comp_card"]`). En una sesión sensible no se hace: el
diseño quedaría en Graphics, a la vista fuera de su espacio.

Las fotos y el PDF van a `<salida>/Entrega de retrato/Comp card/` y se apuntan en `doc["deliveries"]` con su
`design`: así se pueden borrar después con las demás copias.
"""
from __future__ import annotations

import os
import time

import portrait.delivery as DV
import portrait.model as RM
import portrait.profiles as RP
from workspaces import photo_sessions as PS

PROFILE = "comp_card"
TEMPLATE = "Comp card"
FOLDER = "Comp card"
PHOTOS = 5
FIELDS = {"height": "Altura", "bust": "Pecho", "waist": "Cintura", "hips": "Cadera", "size": "Talla", "shoe": "Calzado",
          "hair": "Pelo", "eyes": "Ojos"}
SENSITIVE = ("En una sesión sensible no se hace comp card: el diseño se guardaría en Graphics y se vería fuera de "
             "Portrait Studio.")


def data(doc: dict) -> dict:
    """Lo escrito para la comp card: {name, contact, <FIELDS>}, saneado."""
    c = doc.get("comp") if isinstance(doc.get("comp"), dict) else {}
    out = {k: str(c.get(k) or "").strip()[:40] for k in FIELDS}
    out["contact"] = str(c.get("contact") or "").strip()[:200]
    out["name"] = str(c.get("name") or doc["client"]["name"] or "").strip()[:80]
    return out


def set_data(doc: dict, **values) -> None:
    doc["comp"] = {**data(doc), **{k: str(v or "").strip() for k, v in values.items() if k in {*FIELDS, "name", "contact"}}}
    doc["comp"] = data(doc)


def state(doc: dict) -> tuple[bool, str]:
    """(se puede hacer, por qué no)."""
    if doc["privacy"]["sensitive"]:
        return False, SENSITIVE
    return DV.profile_state(doc, PROFILE)


def offered(doc: dict, profile: dict | None) -> bool:
    """¿Tiene sentido enseñarla? En los tipos de retrato que la llevan o si ya se hizo una."""
    return PROFILE in (profile or {}).get("exports", []) or last(doc) is not None


def last(doc: dict) -> dict | None:
    return next((e for e in reversed(doc["deliveries"]) if e.get("design")), None)


def best(rows: list[dict]) -> list[dict]:
    """Las fotos que entran: primero las que eligió el cliente y las mejor valoradas, en el orden de la sesión."""
    return sorted(rows, key=lambda r: (not r["marks"]["client"], -r["marks"]["rating"]))[:PHOTOS]


def _focus(path: str, box: tuple[float, float], faces) -> tuple[float, float]:
    """(fx, fy) para que la cara quede dentro del hueco y no en el centro justo."""
    rgb = DV._read(path)
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = DV.crop_box(w, h, box, faces(rgb))
    fx = x0 / (w - (x1 - x0)) if w - (x1 - x0) > 1 else 0.5
    fy = y0 / (h - (y1 - y0)) if h - (y1 - y0) > 1 else 0.5
    return min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy))


def build(doc: dict, photos: list[str], faces=DV.find_face) -> dict:
    """El diseño de Graphics con esas fotos (ya acabadas), sin guardar."""
    import graphics_engine as G
    d = G.design_from_preset(G.TEMPLATE_SIZE[TEMPLATE])
    G.apply_template(d, TEMPLATE)
    info = data(doc)
    text = {"name": info["name"], "contact": info["contact"],
            "data": "  ·  ".join(f"{t} {info[k]}" for k, t in FIELDS.items() if info[k])}
    for pg in d["pages"]:
        keep = []
        for el in pg["elements"]:
            cc = el.get("cc", "")
            if cc.startswith("photo"):
                i = int(cc[5:])
                if i < len(photos):
                    el["path"] = photos[i]
                    el["fx"], el["fy"] = _focus(photos[i], (el["w"], el["h"]), faces)
                    keep.append(el)
            elif cc in text:
                if text[cc]:
                    el["text"] = text[cc]
                    G.fit_text(el)
                    keep.append(el)
            else:
                keep.append(el)
        pg["elements"][:] = keep
    if len(photos) < 2 and len(d["pages"]) > 1 and not (text["data"] or text["contact"]):
        del d["pages"][1]                                       # sin nada que poner detrás, una sola cara
    G.set_page(d, 0)
    d["name"] = f"{info['name'] or doc['name']} · comp card"
    d["portrait"] = {"project": doc["id"]}
    return d


def create(cfg: str, doc: dict, rows: list[dict], progress=None, cancel=lambda: False, faces=DV.find_face) -> dict:
    """Prepara las fotos, crea el diseño en Graphics y lo apunta. Uno nuevo cada vez: el anterior, que quizá se retocó
    a mano, no se toca. Lanza `delivery.NotAllowed` si no se puede."""
    import free_export as FE
    import graphics_engine as G
    ok, why = state(doc)
    if not ok:
        raise DV.NotAllowed(why)
    rows = best(rows)
    if not rows:
        raise DV.NotAllowed("No hay fotos elegidas para la comp card.")
    use_ai = RM.ai_allowed(doc)
    taken, files = set(), []
    for i, r in enumerate(rows):
        if cancel():
            _discard(files)
            raise DV.NotAllowed("Cancelado: no se ha creado la comp card.")
        dest = DV._free(os.path.join(PS.out_dir(r["session"]), DV.OUT_DIR, FOLDER, f"Foto {i + 1:02d}.jpg"), {}, r["path"],
                        taken)                                  # nunca encima: un diseño anterior puede usar la suya
        how = DV.render(r, dest, 2600 if i == 0 else 1500, 95)
        FE.finish("studio", [dest])
        taken.add(os.path.normcase(dest))
        files.append(_file(dest, r["path"], how))
        if progress:
            progress(i + 1, len(rows))
    d = build(doc, [f["path"] for f in files], faces if use_ai else (lambda _a: None))
    path = G.save(d, G.designs_dir(cfg))
    e = {"id": RM.new_id("e"), "at": time.time(), "profiles": [PROFILE], "files": files,
         "uses": [RP.EXPORTS[PROFILE]["use"]], "ref": "", "url": "", "design": path}
    doc["deliveries"].append(e)
    RM.log(doc, "delivery", f"Comp card con {len(files)} fotos")
    return e


def moved(doc: dict, old: str, new: str) -> int:
    """Las fotos del diseño iban en la carpeta que se ha movido: se apuntan en su sitio. Cuántos diseños."""
    import json
    n = 0
    for e in doc["deliveries"]:
        p = e.get("design") or ""
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        els = [el for pg in [d, *(d.get("pages") or [])] for el in pg.get("elements") or [] if isinstance(el.get("path"), str)]
        gone = [(el, q) for el in els if (q := PS.rebase(el["path"], old, new)) != el["path"]]
        if (d.get("portrait") or {}).get("project") != doc["id"] or not gone:
            continue
        for el, q in gone:
            el["path"] = q
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(p + ".part", p)
        n += 1
    return n


def _file(path: str, source: str, how: str) -> dict:
    st = os.stat(path)
    return {"path": path, "source": source, "profile": PROFILE, "size": st.st_size, "mtime": st.st_mtime, "how": how}


def _discard(files: list[dict]) -> None:
    """Lo que acaba de escribir esta misma llamada, a medias."""
    for f in files:
        if DV.same_file(f):
            os.remove(f["path"])


def export_pdf(doc: dict, entry: dict) -> tuple[str, list[str]]:
    """(PDF de imprenta con sangrado y marcas, avisos), con el diseño tal como esté ahora en Graphics."""
    import free_export as FE
    import graphics_engine as G
    ok, why = state(doc)
    why = why or FE.blocked("graphics", FE.PRINT, "El PDF de imprenta")
    if why:
        raise DV.NotAllowed(why)
    if not os.path.isfile(entry["design"]):
        raise DV.NotAllowed("El diseño ya no está en Graphics: vuelve a crear la comp card.")
    d = G.load(entry["design"])
    folder = os.path.dirname(entry["files"][0]["path"])
    name = DV._clean_name(RP.EXPORTS[PROFILE]["file"].replace("{cliente}", data(doc)["name"] or doc["name"])) + ".pdf"
    old = {os.path.normcase(f["path"]): f for f in entry["files"]}
    dest = DV._free(os.path.join(folder, name), old, entry["design"], set())
    notes: list[str] = []
    os.makedirs(folder, exist_ok=True)
    G.export_pdf(d, dest, G.ImageCache(), notes=notes)
    entry["files"] = [f for f in entry["files"] if os.path.normcase(f["path"]) != os.path.normcase(dest)] + \
        [_file(dest, entry["design"], "graphics")]
    RM.log(doc, "delivery", "Comp card en PDF")
    return dest, notes
