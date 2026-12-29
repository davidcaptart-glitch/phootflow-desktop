"""SIGNAGE STUDIO · Producción desde la lámina (sin ventanas): paños, líneas de corte, comprobación e informe.

    fs = check(cfg, doc, propuesta, perfil)      # {cara: Face}: el reparto en paños, los avisos y si es apta; no escribe nada
    rec = produce(cfg, doc, propuesta, perfil)   # los archivos, en una carpeta nueva; el registro lo guarda quien llama en doc["exports"]
    state(cfg, doc, rec)                        # ok | modified | missing: si la lámina o el vehículo han cambiado desde entonces

- **Todo sale de la lámina** de cada cara, en mm del vehículo y con lo vectorial en vector; nunca de la vista 3D ni de una textura.
- **Una cara es apta** solo si sus medidas lo son (`catalog.ready_panels` de la ficha de **ahora**, no de lo que guardó la lámina) y no queda ningún
  error. En un vehículo medido por el usuario (`signage.survey`) solo cuentan los paneles comprobados: si hay diseño en otro, la cara no es apta. Si no, sale como PRUEBA: el nombre del archivo empieza por «PRUEBA_», cada paño lo lleva impreso encima y **no hay archivos de corte**, porque
  en ellos no se puede poner una marca que alguien vea.
- Ancho del rollo, solape y material de más son los del proyecto o los del perfil del taller; si faltan, se dice y no se inventan.
- El corte es el contorno de la cara y va por paño, a tamaño real. Cristales, zonas y juntas van aparte, como guía. El borde del paño cierra el contorno.
- El reparto y el PDF son los de `production` (los mismos que usa Flow). Un paño de más de `MAX_PAGE_MM` no cabe en un PDF a tamaño real: va a 1:10.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field

import production as PR
from signage import catalog as C
from signage import handover as HO
from signage import sheet as SH
from signage import store as SS
from textos import coma

MAX_PAGE_MM = 5000.0             # el PDF llega a 14 400 puntos (5080 mm) por lado
MAX_RES = 1500                   # ppp del archivo cuando va a escala
MOUNTING = "Para colocar.pdf"
MARK = "PRUEBA · NO APTA PARA PRODUCCIÓN"
SKIP = {"bleed", "no_bleed", "safe_area", "cut_missing", "page_size", "dimensions", "empty", "pages"}      # de un impreso de medida fija, no de un vehículo
BACKDROP = 0.25                  # lo que cubre más de esta parte de la cara se toma por fondo: puede cruzar juntas y paños
KEYS = ("roll_mm", "overlap_mm", "excess_mm", "direction")


@dataclass
class Face:
    face: str
    name: str
    plan: dict
    issues: list[dict] = field(default_factory=list)
    ready: bool = False
    scale: int = 1
    sig: str = ""

    @property
    def errors(self) -> list[str]:
        return [i["message"] for i in self.issues if i["level"] == PR.ERROR]


def settings(doc: dict, profile: dict, face: str | None = None) -> dict:
    """Los paños de este proyecto: lo decidido en él y, lo que no, lo del perfil del taller. El sentido puede ser de una sola cara."""
    out, t = PR.panel_settings(profile), doc["production"]["tiling"]
    out.update({k: v for k in KEYS if (v := t.get(k)) is not None})
    if way := (t.get("faces") or {}).get(face):
        out["direction"] = way
    if doc["production"].get("icc"):
        out["icc"] = doc["production"]["icc"]
    return out


# ---------------------------------------------------------------------------------------------- la cara como documento
def page_doc(d: dict, name: str, scale: int = 1, paint: str = "", icc: str = "") -> dict:
    """La lámina de una cara como documento de imprenta de una página (1 px = 1 mm real, también a escala). `paint` = el color de la
    carrocería: si el fondo de la lámina es ese, es la chapa que se ve, no tinta, y no se imprime."""
    import copy

    import flow_model as FM
    out = FM.new_document(name, FM.MULTIPAGE, w=100, h=100, unit="mm")
    out.update(w=float(d["w"]), h=float(d["h"]), dpi=SH.SHEET_DPI * scale)
    out["layout"].update(bleed=0.0, margins=[0.0] * 4, spreads=False)
    out["pages"][0].update(master=None, bg="#FFFFFF" if (d.get("bg") or "").upper() in ("", paint.upper()) else d["bg"], elements=copy.deepcopy([e for e in SH.art_elements(d) if not e.get("hidden")]))
    out["production"] = PR.new_spec(scale=float(scale), bleed_mm=0.0, safe_mm=0.0, icc=icc)
    return out


def half(poly: list, axis: int, at: float, keep: int) -> list[list]:
    """La parte de un polígono a un lado de una recta (`keep` 1 = lo mayor, -1 = lo menor), en tantos trozos como salgan: uno cóncavo no
    deja tiras de ida y vuelta sobre la recta, que la cuchilla cortaría dos veces."""
    pts = [tuple(map(float, p)) for p in poly]
    s = [(p[axis] - at) * keep for p in pts]
    if all(x >= 0 for x in s):
        return [pts]
    if not any(x > 0 for x in s):
        return []
    n = len(pts)
    first = next(k for k in range(n) if s[k] <= 0 < s[(k + 1) % n])
    runs, run = [], []
    for q in range(1, n + 1):
        a, b = (first + q - 1) % n, (first + q) % n
        if (s[a] > 0) != (s[b] > 0):
            t = s[a] / (s[a] - s[b])
            c = [pts[a][k] + (pts[b][k] - pts[a][k]) * t for k in (0, 1)]
            c[axis] = at
            run.append(tuple(c))
            if s[b] <= 0:
                runs.append(run)
                run = []
        if s[b] > 0:
            run.append(pts[b])
    other = 1 - axis
    ends = sorted([(r[0][other], k, 0) for k, r in enumerate(runs)] + [(r[-1][other], k, 1) for k, r in enumerate(runs)])
    to = {}
    for x, y in zip(ends[::2], ends[1::2]):                              # a lo largo de la recta, dentro y fuera se alternan
        to[x[1:]], to[y[1:]] = y[1:], x[1:]
    out, left = [], set(range(len(runs)))
    while left:
        k = start = min(left)
        ring: list = []
        for _ in range(len(runs)):
            left.discard(k)
            ring += runs[k]
            k, end = to[(k, 1)]
            if end or k == start:
                break
        clean = [p for i, p in enumerate(ring) if abs(p[0] - ring[i - 1][0]) + abs(p[1] - ring[i - 1][1]) > 1e-6]
        if len(clean) > 2:
            out.append(clean)
    return out


def inside(poly: list, x0: float, y0: float, x1: float, y1: float) -> list[list]:
    out = [poly]
    for axis, at, keep in ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1)):
        out = [q for p in out for q in half(p, axis, at, keep)]
    return out


def used_panels(d: dict, v: dict, face: str, bg: bool = False) -> list[str]:
    """Los paneles rotulables donde cae algo de tinta (por la caja de cada elemento: puede contar uno de más, nunca uno de menos)."""
    from signage import parametric as P
    u0, _v0, _u1, v1 = SH._box(v, face)
    boxes = [SH._el_box(e) for e in SH.art_elements(d) if not e.get("hidden")]
    out = []
    for k, p in v["panels"].items():
        if p.get("face") == face and p.get("printable", True):
            poly = [(u - u0, v1 - w) for u, w in p["poly_mm"]]
            if bg or any((q := P.clip_rect(poly, *r)) and abs(P.area(q)) > SH.HIT_MIN_MM2 for r in boxes):
                out.append(k)
    return out


def cut_shapes(v: dict, face: str, used: list[str]) -> list:
    """Lo que se corta: el contorno de la cara si está comprobada entera; si no, uno por uno los paneles con diseño (ya comprobados)."""
    if C.production_ready(C.face_precision(v, face)):
        return [v["faces"][face]["outline_mm"]]
    return [v["panels"][p]["poly_mm"] for p in used]


def lines(v: dict, face: str, pn: dict, shapes: list | None = None) -> list[tuple[str, list, bool]]:
    """Las líneas de un paño en mm desde su esquina de arriba a la izquierda: [("cut" | "guide", [polígonos], cerrado)]."""
    u0, _v0, _u1, v1 = SH._box(v, face)
    r = pn["x"], pn["y"], pn["x"] + pn["w"], pn["y"] + pn["h"]

    def put(poly) -> list[list]:
        return [[(x - r[0], y - r[1]) for x, y in q] for q in inside([(u - u0, v1 - w) for u, w in poly], *r)]
    out = [("cut", [q for s in shapes or [v["faces"][face]["outline_mm"]] for q in put(s)], True)]
    out.append(("guide", [q for z in v.get("zones") or [] if z.get("face") == face and z.get("poly_mm") for q in put(z["poly_mm"])], True))
    return [x for x in out if x[1]]


# ---------------------------------------------------------------------------------------------- comprobar
def _hits(a, b, r) -> bool:
    """¿Cruza el segmento a-b el rectángulo (x0, y0, x1, y1)?"""
    t0, t1 = 0.0, 1.0
    for k in (0, 1):
        d = b[k] - a[k]
        if abs(d) < 1e-9:
            if not r[k] < a[k] < r[k + 2]:
                return False
            continue
        p, q = sorted(((r[k] - a[k]) / d, (r[k + 2] - a[k]) / d))
        t0, t1 = max(t0, p), min(t1, q)
    return t0 < t1


def _front(d: dict) -> list[dict]:
    """Lo que se lee o se mira: textos, logos y dibujos; no los fondos."""
    def big(e):
        x0, y0, x1, y1 = SH._el_box(e)
        return (min(x1, d["w"]) - max(x0, 0)) * (min(y1, d["h"]) - max(y0, 0)) > BACKDROP * d["w"] * d["h"]
    return [e for e in SH.art_elements(d) if not e.get("hidden") and (e.get("type") in ("text", "qr") or e.get("brand") == "logo" or not big(e))]


def _issues(d: dict, v: dict, face: str, plan: dict, st: dict, page: dict, profile: dict, cache, stretch, limit, fonts) -> list[dict]:
    from signage import parametric as P
    out: list[dict] = []
    add = lambda level, code, msg, el=None: out.append(PR._issue(level, code, msg, 0, el))  # noqa: E731
    level, good = C.face_precision(v, face), C.ready_panels(v, face)
    used = used_panels(d, v, face, page["pages"][0]["bg"].upper() != "#FFFFFF")
    if v.get("survey"):
        from signage import survey as SV
        bad = [v["panels"][k]["name"] for k in used if k not in good]
        if bad or not used:
            add(PR.ERROR, "unverified_geometry", (f"Hay diseño en partes sin comprobar: {', '.join(bad)}. " if bad else "Aquí no hay ningún panel comprobado. ")
                + "Solo puede salir como prueba hasta que acabes de medirlas.")
        elif pairs := SV.joined(v, face, used):
            add(PR.ERROR, "unverified_joint", "Falta medir cómo están entre sí los paneles con diseño: " + ", ".join(f"{a}–{b}" for a, b in pairs) + ".")
        elif len(good) < len([1 for p in v["panels"].values() if p.get("face") == face and p.get("printable", True)]):
            add(PR.INFO, "partial", "Solo está comprobada una parte de la cara: se corta cada panel comprobado por separado, no el contorno entero.")
    elif not C.production_ready(level):
        add(PR.ERROR, "unverified_geometry", f"Medidas de esta cara: {C.precision_label(level).lower()}. Solo puede salir como prueba: mide el vehículo o usa una plantilla comprobada.")
    if SH.is_stale(d, v):
        add(PR.ERROR, "stale_sheet", "La lámina se hizo con otra versión del vehículo: rehaz la plantilla y revísala.")
    if not plan["ok"]:
        add(PR.ERROR, "panels", plan["reason"])
    elif plan["count"] > 1 and st.get("overlap_mm") is None:
        add(PR.ERROR, "overlap", f"Salen {plan['count']} paños y falta el solape: ponlo en el proyecto o en el perfil de tu taller (lo decide el taller).")
    for i in PR.preflight(page, profile, cache, "pdf", fonts):
        if i["code"] not in SKIP:
            low = i["code"] == "dpi" and profile.get("id") == PR.GENERIC_ID             # ese mínimo no es de ningún taller: avisa, no impide
            out.append({**i, "level": PR.WARNING if low else i["level"], "message": re.sub(r"^Página 1: ", "", i["message"])})
    names = {e["id"]: e.get("name") or (e.get("text") or "")[:24].strip() or SH._kind_name(e) for e in d["elements"]}
    for e in SH.art_elements(d):
        if e.get("type") == "image" and not e.get("hidden") and not os.path.isfile(e.get("path") or ""):
            add(PR.ERROR, "image_missing", f"Falta la imagen de «{names[e['id']]}» ({os.path.basename(e.get('path') or 'sin archivo')}).", e["id"])
    if page["pages"][0]["bg"].upper() != "#FFFFFF":
        add(PR.WARNING, "background", "El fondo de la lámina se imprimirá en toda la cara. Si es el color de la carrocería, ponlo como color de la propuesta y no gastará tinta.")
    seen = set()
    for h in SH.zone_hits(d, v, face):
        if (h["element"], h["zone"]) not in seen and h["element"] in {e["id"] for e in _front(d)}:
            seen.add((h["element"], h["zone"]))
            add(PR.ERROR if h["zone"] == "no_print" else PR.WARNING, "in_no_print", f"«{names[h['element']]}» cae sobre {SH.ZONE_TEXT[h['zone']]}.", h["element"])
    u0, _v0, _u1, v1 = SH._box(v, face)
    outline = [(u - u0, v1 - w) for u, w in v["faces"][face]["outline_mm"]]
    gaps = [[(u - u0, v1 - w) for u, w in g["line_mm"]] for g in v.get("gaps") or [] if g.get("face") == face and g.get("line_mm")]
    ax = 0 if plan.get("direction") == "v" else 1
    for e in _front(d):
        r, nm = SH._el_box(e), names[e["id"]]
        size = (r[2] - r[0]) * (r[3] - r[1])
        if size - abs(P.area(P.clip_rect(outline, *r)) if size else 0) > max(SH.HIT_MIN_MM2, size * .001):
            add(PR.WARNING, "face_seam", f"«{nm}» se sale de la cara: ahí se corta. Si sigue en la de al lado, ponlo también en su lámina.", e["id"])
        if any(_hits(a, b, r) for g in gaps for a, b in zip(g, g[1:])):
            add(PR.WARNING, "over_gap", f"«{nm}» cruza una junta entre paneles: quedará partido.", e["id"])
        cut = [p["n"] for p in plan["panels"] if p["join_after"] is not None and r[ax] < p["join_after"] < r[ax + 2]]
        if cut:
            add(PR.WARNING, "over_join", f"«{nm}» queda repartido entre los paños {cut[0]} y {cut[-1] + 1}.", e["id"])
        if stretch and limit is not None:
            from signage import stretch as ST
            got = ST.under(stretch, face, (r[0] + u0, v1 - r[3], r[2] + u0, v1 - r[1]))
            if got and got["p95"] > limit:
                add(PR.WARNING, "high_stretch", f"«{nm}» está en una zona que lo alarga un {got['p95'] * 100:.0f} % ({got['panel']}); pusiste un máximo del {coma(limit * 100):g} %.", e["id"])
    order = {PR.ERROR: 0, PR.WARNING: 1, PR.INFO: 2}
    return sorted(out, key=lambda i: order[i["level"]])


def _sig(d: dict, v: dict, face: str, st: dict, profile: dict) -> str:
    from render3d import link as L
    art = SH.art_elements(d)
    return L._sig(v["sha256"], C.face_precision(v, face), sorted(C.ready_panels(v, face)), d["w"], d["h"], d.get("bg"), art, st, profile, L._files(L._images(art)))


def _vehicle(cfg: str, doc: dict) -> dict:
    v = C.Catalog(cfg).get((doc["vehicle"] or {}).get("id", "")) if doc["vehicle"] else None
    if v is None:
        raise ValueError("Este proyecto no tiene vehículo, o ya no está en el catálogo")
    return v


def _look(cfg: str, doc: dict, variant: dict, profile: dict, faces, limit, cache, fonts) -> tuple[dict, dict, dict[str, Face]]:
    v = _vehicle(cfg, doc)
    sheets = {f: d for f in SH.faces_of(v) if (faces is None or f in faces) and (d := SH.load_face(cfg, doc["id"], variant["id"], f)) and (faces or SH.art_elements(d))}
    if not sheets:
        raise ValueError("No hay nada que producir: ninguna cara tiene diseño en su lámina")
    stretch, out = None, {}
    if limit is not None:
        from signage import stretch as ST
        stretch = ST.measure(v, C.Catalog(cfg).folder(v["id"]), flat=False)
    ref, icc = C.check_ref(doc["vehicle"], C.Catalog(cfg)), doc["production"]["icc"]
    for f, d in sheets.items():
        name, st = v["faces"][f].get("name") or C.FACES[f], settings(doc, profile, f)
        plan = PR.panel_plan(d["w"], d["h"], {**st, "overlap_mm": st.get("overlap_mm") or 0.0, "excess_mm": st.get("excess_mm") or 0.0})
        scale = 10 if plan["ok"] and max(max(p["w"], p["h"]) for p in plan["panels"]) + 2 * PR.PANEL_SLUG_MM > MAX_PAGE_MM else 1
        if profile.get("id") != PR.GENERIC_ID and float(profile.get("scale", 1)) == 10:
            scale = 10
        got = Face(f, name, plan, scale=scale, sig=_sig(d, v, f, st, profile))
        got.issues = _issues(d, v, f, plan, st, page_doc(d, name, scale, SH._base_color(variant), icc), profile, cache, stretch, limit, fonts)
        if ref:
            got.issues.insert(0, PR._issue(PR.ERROR, "vehicle_changed", ref, 0))
        if not variant.get("approved"):
            got.issues.append(PR._issue(PR.WARNING, "not_approved", "Esta propuesta aún no está aprobada.", 0))
        got.ready = bool(C.ready_panels(v, f)) and not got.errors
        out[f] = got
    return v, sheets, out


def check(cfg: str, doc: dict, variant: dict, profile: dict, faces=None, stretch_max: float | None = None, cache=None, fonts=None) -> dict[str, Face]:
    """`faces` = las que se piden (por defecto, las que tienen diseño); `stretch_max` = lo que admite tu vinilo (0,05 = 5 %), si se quiere avisar."""
    import graphics_engine as G
    return _look(cfg, doc, variant, profile, faces, stretch_max, cache or G.ImageCache(), fonts)[2]


# ---------------------------------------------------------------------------------------------- escribir
def _file(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", text).strip(" .")[:80] or "cara"


def report(doc: dict, variant: dict, v: dict, got: dict[str, Face], st: dict, profile: dict, files: dict) -> str:
    num = lambda x: "sin decidir" if x is None else f"{coma(x):g} mm"  # noqa: E731
    out = [f"{doc['name']} · {variant['name']}", f"Vehículo: {v['name']} (versión {v['model_version']}, huella {v['sha256'][:12]})",
           f"Taller: {profile.get('name', '')}",
           f"Rollo {num(st.get('roll_mm'))} · solape {num(st.get('overlap_mm'))} · material de más {num(st.get('excess_mm'))}", ""]
    if not all(f.ready for f in got.values()):
        out += ["HAY CARAS QUE SOLO SON PRUEBA: no las mandes a imprimir ni a cortar.", ""]
    for f in got.values():
        out.append(f"== {f.name}: " + ("APTA PARA PRODUCCIÓN" if f.ready else MARK))
        if f.plan["ok"]:
            tall = "desde la izquierda" if f.plan["direction"] == "v" else "desde arriba"
            out += [f"   {f.plan['count']} {'paño' if f.plan['count'] == 1 else 'paños'}, " + ("tiras verticales" if f.plan["direction"] == "v" else "tiras horizontales") + (f", archivo a escala 1:{f.scale} (imprimir al {f.scale * 100} %)" if f.scale > 1 else ", a tamaño real")]
            for p in f.plan["panels"]:
                out.append(f"   Paño {p['label']}: {p['w']:.0f} × {p['h']:.0f} mm, empieza a {(p['x'] if f.plan['direction'] == 'v' else p['y']):.0f} mm {tall}"
                           + (f"; el siguiente se monta a {p['join_after']:.0f} mm" if p["join_after"] is not None else ""))
            if f.plan["count"] > 1 and st.get("overlap_print") == "one":
                out.append("   Cada paño va encima del anterior: el anterior no lleva tinta en la franja que queda tapada.")
        out += [f"   [{ {PR.ERROR: 'Error', PR.WARNING: 'Aviso', PR.INFO: 'Nota'}[i['level']] }] {i['message']}" for i in f.issues]
        out += [f"   {x}" for x in files.get(f.face, [])] + [""]
    out.append("El corte es el contorno exacto de lo comprobado, sin el material de más. Los archivos de corte (DXF, en mm) van a tamaño real y traen cristales y zonas como guía, sin cortar.")
    return "\n".join(out) + "\n"


def produce(cfg: str, doc: dict, variant: dict, profile: dict, faces=None, folder: str | None = None, stretch_max: float | None = None, cache=None,
            progress=None, cancel=None, fonts=None) -> dict:
    """Escribe cada cara (su PDF de paños y, si es apta, el corte de cada uno) y el informe en una carpeta **nueva** dentro de `folder`
    (por defecto, la salida del proyecto). Si algo falla o se cancela no queda nada. Devuelve {id, when, variant, folder, ready, faces: {cara:
    {sig, ready, files}}}, para `doc["exports"]`."""
    import free_export as FE
    import graphics_engine as G
    if why := FE.blocked("graphics", FE.PRINT, "La producción de SIGNAGE"):
        raise PermissionError(why)
    cache = cache or G.ImageCache()
    v, sheets, got = _look(cfg, doc, variant, profile, faces, stretch_max, cache, fonts)
    if not any(f.plan["ok"] for f in got.values()):
        raise ValueError(next(iter(got.values())).plan["reason"])
    base = folder or SS.output_dir(cfg, doc["id"])
    os.makedirs(base, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".produciendo-", dir=base)
    files: dict[str, list[str]] = {}
    icc = doc["production"]["icc"]
    try:
        for n, (f, x) in enumerate(got.items()):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Cancelado: no se ha escrito nada")
            if progress:
                progress(n / len(got), x.name)
            if not x.plan["ok"]:
                continue
            name, st = f"{doc['name']} · {variant['name']} · {x.name}", settings(doc, profile, f)
            st = {**st, "overlap_mm": st.get("overlap_mm") or 0.0, "excess_mm": st.get("excess_mm") or 0.0}
            stem = ("" if x.ready else "PRUEBA_") + _file(x.name)
            res = min(int(profile.get("export", {}).get("pdf_res", 300)) * x.scale, MAX_RES)
            files[f] = [stem + "_paños.pdf"]
            rep = PR.export_panels_pdf(page_doc(sheets[f], name, x.scale, SH._base_color(variant), icc), 0, os.path.join(tmp, files[f][0]), cache, profile, st, res=res, mark="" if x.ready else MARK)
            if rep.get("errors"):
                raise ValueError(f"{x.name}: " + "; ".join(rep["errors"]))
            for p in x.plan["panels"] if x.ready else ():
                files[f].append(f"{stem}_corte_{p['n']}de{x.plan['count']}.dxf")
                PR.write_tech_dxf(lines(v, f, p, cut_shapes(v, f, used_panels(sheets[f], v, f))), p["w"], p["h"], os.path.join(tmp, files[f][-1]), profile)
            if x.ready:
                more, left = HO.write_vinyl(sheets[f], v, f, tmp, stem, name)
                files[f] += more
                if left:
                    x.issues.append(PR._issue(PR.INFO, "vinyl_photo", "En el vinilo de corte no van las fotos: " + ", ".join(f"«{t}»" for t in left) + ".", 0))
        good = [f for f, x in got.items() if x.ready and x.plan["ok"]]
        if good:
            one = settings(doc, profile).get("overlap_print") == "one"
            HO.write_mounting(os.path.join(tmp, MOUNTING), [(f, got[f].name, sheets[f], got[f].plan, SH._base_color(variant)) for f in good], v,
                              f"{doc['name']} · {variant['name']}", "Cada paño va encima del anterior." if one else "")
            for f in good:
                files[f].append(MOUNTING)
        with open(os.path.join(tmp, "informe.txt"), "w", encoding="utf-8") as h:
            h.write(report(doc, variant, v, got, settings(doc, profile), profile, files))
        with open(os.path.join(tmp, "informe.json"), "w", encoding="utf-8") as h:
            json.dump({"project": doc["id"], "variant": variant["id"], "vehicle": {k: v[k] for k in ("id", "model_version", "sha256")}, "settings": settings(doc, profile),
                       "faces": {f: {"ready": x.ready, "scale": x.scale, "sig": x.sig, "plan": x.plan, "issues": x.issues} for f, x in got.items()}}, h, ensure_ascii=False, indent=1)
        stem = ("" if all(x.ready for x in got.values()) else "PRUEBA ") + time.strftime("%Y-%m-%d %H.%M ") + _file(variant["name"])
        dest, k = os.path.join(base, stem), 2
        while os.path.exists(dest):
            dest, k = os.path.join(base, f"{stem}-{k}"), k + 1
        os.rename(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    from signage.model import new_id
    return {"id": new_id("ex"), "when": time.time(), "variant": variant["id"], "profile": profile.get("id", ""), "folder": dest,
            "ready": all(x.ready for x in got.values()), "faces": {f: {"sig": x.sig, "ready": x.ready, "files": files.get(f, [])} for f, x in got.items()}}


def state(cfg: str, doc: dict, rec: dict, profile: dict) -> str:
    """¿Lo que se exportó sigue siendo lo que hay en la lámina? Nunca rehace nada."""
    if not all(os.path.isfile(os.path.join(rec["folder"], x)) for f in rec["faces"].values() for x in f["files"]):
        return "missing"
    try:
        v = _vehicle(cfg, doc)
        for f, was in rec["faces"].items():
            d = SH.load_face(cfg, doc["id"], rec["variant"], f)
            if d is None or _sig(d, v, f, settings(doc, profile, f), profile) != was["sig"]:
                return "modified"
    except (ValueError, OSError, KeyError):
        return "modified"
    return "ok"
