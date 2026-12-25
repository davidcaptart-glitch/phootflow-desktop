"""Preflight de DTF PRODUCTION (sin Qt): revisa el trabajo, cada diseño y cada plancha antes de exportar.

Junta lo que ya sabe revisar cada parte (`prep.issues`, `white.issues`, `cut.issues`, `cut.sheet_issues`,
`sheet.conflicts`) y añade lo del trabajo y lo que compara con el perfil del taller, todo con el formato común de
`production_core` (qué, dónde, por qué y cómo arreglarlo) más `go` = la página donde se arregla. **Nunca cambia
nada**: ni diseños, ni planchas, ni ajustes. Mira los diseños preparados a ≤ `SIDE` px, no la plancha a tamaño real.

El informe se guarda en `doc["preflight"]` con la huella de lo que se revisó (`signature`): si después cambia un
diseño, un archivo, una plancha o el perfil, `state` dice «outdated» y hay que volver a revisar.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

import production_core as PC
from dtf import cut as DC
from dtf import model as DM
from dtf import prep as DP
from dtf import profile as DPF
from dtf import sheet as DSH
from dtf import white as DW
from textos import claro, coma

SIDE = DC.PREP_SIDE
STATES = {"never": "Sin revisar", "current": "Revisado", "outdated": "Ha cambiado algo desde la última revisión"}
MIN_WHITE_LINE = 0.3      # mm: punto de partida del aviso de trazos que se quedan sin blanco


class Cancelled(Exception):
    pass


def signature(doc: dict, profile: dict | None) -> str:
    """Huella de todo lo que cambia el resultado (no cuentan nombres, notas ni estado)."""
    def stat(p):
        try:
            st = os.stat(p)
            return [st.st_size, st.st_mtime_ns]
        except OSError:
            return None
    designs = [{k: d.get(k) for k in ("id", "asset", "size_mm", "qty", "mirror", "rotation", "steps", "white", "cut")}
               for d in doc["designs"]]
    sheets = [{k: v for k, v in s.items() if k not in ("name", "created")} for s in doc["sheets"]]
    files = {a: [r.get("path"), stat(r.get("path", ""))] for a, r in doc["assets"].items()}
    prof = DPF.for_issues(profile)
    data = [designs, sheets, files, doc.get("white"), doc.get("cut"), DPF.section(profile), prof["min_dpi"],
            prof["rec_dpi"], (profile or {}).get("cut")]
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def last(doc: dict) -> dict | None:
    r = doc.get("preflight") or []
    return r[-1] if r and isinstance(r[-1].get("issues"), list) else None


def state(doc: dict, profile: dict | None) -> str:
    r = last(doc)
    return "never" if r is None else "current" if r.get("sig") == signature(doc, profile) else "outdated"


# ------------------------------------------------------------------ reglas
def job_issues(doc: dict, profile: dict | None) -> list[dict]:
    out = []

    def add(level, code, msg, why, fix, go="job", **kw):
        out.append(PC.issue(level, code, msg, where="Trabajo", why=why, fix=fix, go=go, **kw))
    if not doc["designs"]:
        add(PC.ERROR, "no_designs", "El trabajo no tiene diseños.", "No hay nada que imprimir.",
            "Añade archivos en Diseños.", "designs")
        return out
    if not doc["sheets"]:
        add(PC.ERROR, "no_sheets", "No hay ninguna plancha.", "Lo que se exporta es la plancha.",
            "Pulsa «Colocar automáticamente» en Planchas.", "gang_sheet")
    else:
        names = {d["id"]: d["name"] for d in doc["designs"]}
        miss = DSH.missing(doc)
        if miss:
            add(PC.WARNING, "missing_copies", ("Falta " if sum(miss.values()) == 1 else "Faltan ") + PC.n_of(sum(miss.values()), "copia", "copias") + " por colocar: " +
                ", ".join(f"{names[k]} ×{n}" for k, n in list(miss.items())[:6]) + ("…" if len(miss) > 6 else "."),
                "El pedido saldría incompleto.", "Pulsa «Añadir los que faltan» en Planchas.", "gang_sheet")
        placed = DSH.placed_counts(doc)
        extra = {d["id"]: placed.get(d["id"], 0) - d["qty"] for d in doc["designs"] if placed.get(d["id"], 0) > d["qty"]}
        if extra:
            add(PC.INFO, "extra_copies", f"Hay {PC.n_of(sum(extra.values()), 'copia', 'copias')} de más: " +
                ", ".join(f"{names[k]} +{n}" for k, n in list(extra.items())[:6]) + ".", "Gastan film.",
                "Quítalas de la plancha o sube las copias en Diseños.", "gang_sheet")
    mir = [d for d in doc["designs"] if d["mirror"]]
    if mir:
        file_mirror = DPF.get(profile, "mirror") == "file"
        add(PC.WARNING, "design_mirror", PC.n_of(len(mir), "diseño va en espejo por su cuenta", "diseños van en espejo por su cuenta") +
            (" y el taller pide además toda la plancha en espejo: se anulan." if file_mirror else "."),
            "En la prenda saldrán al revés que los demás.", "Quita «Imprimir en espejo» en Diseños si no es a propósito.",
            "designs", design=mir[0]["id"])
    said, src = DPF.value(profile, "mirror")
    if src == DPF.STARTING:
        add(PC.WARNING, "mirror_unknown", "El taller no ha dicho quién hace el espejo.", "Si lo hacen los dos, o ninguno, el "
            "texto sale al revés.", "Pregúntalo y ponlo en «Valores de DTF…» del trabajo.")
    left = DPF.unknown(profile)
    if left:
        add(PC.INFO, "profile_unknown", f"El taller no ha dicho {len(left)} valores de DTF: se usa el punto de partida.",
            "Faltan: " + ", ".join(DPF.label(k) for k in left) + ".", "Pregúntalos y ponlos en «Valores de DTF…».")
    if not DPF.verified(profile):
        add(PC.INFO, "profile_unverified", "Los valores no están comprobados con una impresora y un RIP reales.",
            "PhootFlow no ha probado ninguno: ni la convención del blanco ni los canales.",
            "Haz una prueba pequeña con el taller y márcalo en su perfil.")
    for i in DPF.conflicts(profile):
        out.append(dict(i, go="job"))
    return out


def design_issues(doc: dict, d: dict, profile: dict | None, link: str = "ok", cache=None, cancel=None):
    """(incidencias, `Cut` o None) de un diseño: archivo, resolución, blanco y corte."""
    rec = DM.design_asset(doc, d)
    res = None
    if link != "missing":
        try:
            res = DP.prepare(rec, d, DPF.dpi(profile), max_side=SIDE, cache=cache, cancel=cancel)
        except InterruptedError:
            raise Cancelled from None
        except Exception as e:  # noqa: BLE001 — un archivo ilegible es una incidencia, no un fallo del preflight
            return [PC.issue(PC.ERROR, "unreadable", f"No se puede leer el diseño: {claro(e)}", where=d["name"], design=d["id"],
                             why="Sin él la plancha saldría con un hueco.", fix="Ábrelo en su editor y vuelve a guardarlo.",
                             go="designs")], None
    file_codes = {"missing", "modified", "no_size"}
    out = [dict(i, go="designs" if i["code"] in file_codes else "prep")
           for i in DP.issues(d, rec, res, link, DPF.for_issues(profile))]
    if res is None or not d.get("size_mm") or res.alpha_stats(DPF.semi(profile))["bbox"] is None:
        return out, None
    s = DM.white_settings(doc, d, profile)
    w = DW.build(res.img, s, DW.px_per_mm(res.img.shape[1], d["size_mm"]), DPF.semi(profile))
    semi = [i for i in out if i["code"] == "semi"]
    if semi and s["semi"] != "threshold":           # ya se ha decidido qué hacer con ellas en Tinta blanca
        out = [i for i in out if i["code"] != "semi"]
    out += [dict(i, go="white") for i in DW.issues(d, w, MIN_WHITE_LINE)]
    c = None
    cs = DM.cut_settings(doc, d, profile)
    if cs["on"]:
        c = DC.measure(res.img[..., 3], d["size_mm"], cs, profile)
        out += [dict(i, go="cut") for i in DC.issues(d, c, profile)]
    return out, c


def sheet_issues(doc: dict, s: dict, profile: dict | None, cuts: dict | None = None) -> list[dict]:
    """Incidencias de una plancha: colocación, medidas del film, tamaño del archivo y corte."""
    D = DM.designs_by_id(doc)
    out = []

    def add(level, code, msg, why, fix, **kw):
        out.append(PC.issue(level, code, msg, where=s["name"], why=why, fix=fix, sheet=s["id"], go="gang_sheet", **kw))
    if not s["items"]:
        add(PC.WARNING, "sheet_empty", "La plancha está vacía.", "No se exportará.", "Bórrala o coloca diseños.")
        return out
    c = DSH.conflicts(s, D)
    if c["overlap"]:
        r = DSH.rects(s, D)
        touch = [p for p in c["overlap"] if DSH._overlap(r[p[0]], r[p[1]], 0.0)]
        if touch:
            add(PC.ERROR, "overlap", PC.n_of(len(touch), "pareja de copias se solapa.", "parejas de copias se solapan."), "Una se imprimiría encima de la "
                "otra.", "Sepáralas o pulsa «Colocar automáticamente».", items=sorted({i for p in touch for i in p}))
        near = [p for p in c["overlap"] if p not in touch]
        if near:
            add(PC.WARNING, "near", f"{PC.n_of(len(near), 'pareja de copias está', 'parejas de copias están')} a menos de {coma(s['gap_mm']):g} mm.",
                "Cuesta cortarlas o pelarlas sin dañar la de al lado.", "Sepáralas o baja la separación de la plancha.",
                items=sorted({i for p in near for i in p}))
    if c["outside"]:
        add(PC.ERROR, "outside", PC.n_of(len(c["outside"]), "copia se sale", "copias se salen") + " de la zona imprimible.", "Saldrían cortadas.",
            "Mételas dentro, baja el margen o sube el largo.", items=c["outside"])
    if c["no_size"]:
        add(PC.ERROR, "items_no_size", PC.n_of(len(c["no_size"]), "copia es de un diseño", "copias son de diseños") + " sin tamaño.", "No se pueden imprimir.",
            "Dales ancho y alto en Diseños.", items=c["no_size"])
    L = DSH.used_length(s, D)
    p = DPF.section(profile)
    if p["roll_width_mm"] is not None and s["width_mm"] > p["roll_width_mm"] + 0.05:
        add(PC.ERROR, "too_wide", f"La plancha mide {coma(s['width_mm']):g} mm de ancho y el film del taller "
            f"{coma(p['roll_width_mm']):g} mm.", "Lo que sobra no se imprime.", "Pon el ancho del taller y vuelve a colocar.")
    if p["max_length_mm"] is not None and L > p["max_length_mm"] + 0.05:
        add(PC.ERROR, "too_long", f"La plancha mide {L:.0f} mm de largo y el taller admite {coma(p['max_length_mm']):g} mm.",
            "El taller no podrá abrirla o imprimirla de una vez.", "Reparte los diseños en dos planchas.")
    for key, code, text in (("margin_mm", "small_margin", "margen"), ("gap_mm", "small_gap", "separación")):
        if p[key] is not None and s[key] < p[key] - 0.01:
            add(PC.WARNING, code, f"La plancha tiene {coma(s[key]):g} mm de {text} y el taller pide {coma(p[key]):g} mm.",
                "El taller puede rechazarla.", "Pon el valor del taller y vuelve a colocar.")
    dpi = DPF.dpi(profile)
    side = max(PC.px_for_mm(s["width_mm"], dpi), PC.px_for_mm(L, dpi))
    if p["max_side_px"] is not None and side > p["max_side_px"]:
        add(PC.ERROR, "too_many_px", f"El archivo tendría {side} px de lado y el taller admite {p['max_side_px']}.",
            "Su RIP no lo abrirá.", "Reparte los diseños en dos planchas o baja la resolución con el taller.")
    if cuts:
        out += [dict(i, go="cut") for i in DC.sheet_issues(doc, s, DC.sheet_paths(doc, s, cuts))]
    return out


# ------------------------------------------------------------------ el informe
def run(doc: dict, profile: dict | None, cache=None, progress=None, cancelled=None) -> dict:
    """Revisa una copia del trabajo y devuelve el informe (no lo guarda). `progress(hechos, total, texto)`;
    `cancelled()` → True para parar (`Cancelled`)."""
    doc = copy.deepcopy(doc)
    stop = cancelled or (lambda: False)
    say = progress or (lambda *a: None)
    sig = signature(doc, profile)
    total = len(doc["designs"]) + len(doc["sheets"])
    out = job_issues(doc, profile)
    lk = DM.links(doc)
    used = DSH.placed_counts(doc)
    cuts = {}
    for n, d in enumerate(doc["designs"]):
        if stop():
            raise Cancelled
        say(n, total, d["name"])
        iss, c = design_issues(doc, d, profile, lk[d["id"]], cache, stop)
        if c is not None:
            cuts[d["id"]] = c
        if doc["sheets"] and not used.get(d["id"]):   # no se va a imprimir: se dice, pero no frena la plancha
            iss = [dict(i, level=PC.WARNING) if i["level"] == PC.ERROR else i for i in iss]
        out += iss
    for n, s in enumerate(doc["sheets"], len(doc["designs"])):
        if stop():
            raise Cancelled
        say(n, total, s["name"])
        out += sheet_issues(doc, s, profile, cuts)
    say(total, total, "")
    out = json.loads(json.dumps(PC.sort_issues(out), default=float))
    return {"when": time.time(), "sig": sig, "profile": (profile or {}).get("name") or "", "issues": out,
            "summary": PC.summary(out)}


def headline(report: dict) -> str:
    s = report["summary"]
    parts = [f"{s[lv]} {one if s[lv] == 1 else many}" for lv, one, many in (
        (PC.ERROR, "error", "errores"), (PC.WARNING, "aviso", "avisos"), (PC.INFO, "recomendación", "recomendaciones"))
        if s[lv]]
    return " · ".join(parts) if parts else "Nada que revisar"


def text(doc: dict, report: dict) -> str:
    """El informe en texto, para acompañar al archivo."""
    L = [f"Revisión técnica de «{doc['name']}»", time.strftime("%d/%m/%Y %H:%M", time.localtime(report["when"])),
         f"Perfil del taller: {report['profile']}", headline(report), ""]
    for i in report["issues"]:
        L += [f"[{PC.LEVELS[i['level']]}] {i['where']}: {i['message']}", f"    Por qué: {i['why']}",
              f"    Cómo arreglarlo: {i['fix']}"]
    L += ["", "PhootFlow no ha comprobado este trabajo con ninguna impresora ni con ningún RIP: confirma con el taller una "
          "prueba antes de imprimir el pedido.", ""]
    return "\n".join(L)
