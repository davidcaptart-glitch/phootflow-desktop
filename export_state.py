"""Qué hay de verdad en la entrega de Events y qué hay que volver a hacer (sin Qt).

`exportadas.txt` solo dice qué fotos se exportaron: una foto exportada se saltaba para siempre, aunque después se le cambiara el recorte, y la
que se descartaba seguía en «Entrega». Aquí, `<salida>/.phootflow/exportadas.json` guarda por foto **con qué** se hizo y qué archivos dejó:

- `plan` compara con lo de ahora: `photos` (cambió algo de esa foto: recorte, look, B/N, luz, IA…), `settings` (cambió algo de la sesión:
  calidad, tamaños, formatos, estilo…) y `missing` (falta su JPG).
- `redo` las saca de `exportadas.txt`: la exportación de siempre las rehace. Se compara lo **decidido**, nunca lo calculado: la curva de la
  sesión o el recorte automático cambian solos al apartar descartadas, y eso no obliga a rehacer nada.
- `retire` y `record` nunca borran: el JPG que ya no va (foto descartada, formato quitado) o el que alguien retocó fuera pasa a «Retiradas»
  dentro de la salida, fuera de lo que se sube al cliente.

Lo exportado con una versión anterior no tiene ficha: `adopt` se la hace al abrir, antes de que se cambie nada.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading

import engine as E

RETIRED = "Retiradas"
FILE = "exportadas.json"
_lock = threading.Lock()

_SESSION = ("nr", "straighten", "ev_comp", "export_original_ratio", "quality", "keep_exif", "bw", "bw_style", "look", "uniform", "camera_look",
            "camera_profile", "bokeh", "portrait", "undereye", "smart_crop", "camera_match", "feature_sharp", "auto_enhance", "style_sig")


def _hash(d) -> str:
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def session_sig(st) -> str:
    """Los ajustes de la sesión que se ven en los JPG. Sin `style_sig` (lo exporta otro módulo) no se puede comparar: ""."""
    if not st.style_sig:
        return ""
    return _hash({**{k: getattr(st, k) for k in _SESSION}, "sizes": sorted(st.sizes), "ratios": sorted(st.ratios)})


def photo_sig(ph) -> str:
    """Lo decidido en esta foto."""
    d = {k: getattr(ph, k) for k in ("look", "bw_style", "lut_strength", "bokeh", "speed", "retouch")}
    if ph.hand.get("best") or ph.best == E.CUSTOM_CROP:
        d["best"] = ph.best
    if ph.best == E.CUSTOM_CROP:
        d["crop"] = [round(float(v), 4) for v in ph.crops.get(E.CUSTOM_CROP, ())]
    if ph.hand.get("enhance"):
        d["enhance"] = ph.enhance
    d.update({k: round(float(ph.hand[k]), 3) for k in ("ev", "angle") if k in ph.hand})
    d["live"] = {k: ph.live[k] for k in ("ev", "look", "crop") if k in ph.live}
    return _hash({k: v for k, v in d.items() if v not in (None, "", {}, [])})


# ------------------------------------------------------------------ la ficha
def _path(out: str) -> str:
    return os.path.join(out, ".phootflow", FILE)


def load(out: str) -> dict:
    try:
        with open(_path(out), encoding="utf-8") as f:
            d = json.load(f)
        rows = d.get("photos")
        return {k: v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}                       # dañada: se vuelve a hacer con `adopt`


def _save(out: str, rows: dict) -> None:
    os.makedirs(os.path.dirname(_path(out)), exist_ok=True)
    tmp = _path(out) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps({"v": 1, "photos": rows}, ensure_ascii=False))
    os.replace(tmp, _path(out))


def key(ph) -> str:
    return os.path.basename(ph.path)


def _stat(p: str) -> list | None:
    try:
        s = os.stat(p)
        return [s.st_size, s.st_mtime_ns]
    except OSError:
        return None


def outputs(out: str, subs=E.OUTPUT_DIRS) -> dict[str, list[str]]:
    """{nombre de foto en minúsculas: rutas relativas de sus JPG}, con una sola pasada por las carpetas."""
    got: dict[str, list[str]] = {}
    for sub in subs:
        for r, _d, fs in os.walk(os.path.join(out, sub)):
            for f in fs:
                stem = os.path.splitext(f)[0]
                rel = os.path.relpath(os.path.join(r, f), out)
                for s in {stem.lower(), E.OWN_OUTPUT.sub("", stem).lower()}:
                    got.setdefault(s, []).append(rel)
    return got


def _row(ph, st, out: str, files: list[str], by: str = "") -> dict:
    row = {"p": photo_sig(ph), "s": session_sig(st), "f": {f: _stat(os.path.join(out, f)) for f in sorted(set(files))}}
    if by:
        row["by"] = by
    return row


def adopt(photos: list, st, out: str) -> int:
    """Ficha para lo exportado sin ella: se da por hecho con lo que hay ahora."""
    done = E.exported_names(out)
    with _lock:
        rows = load(out)
        todo = [p for p in photos if key(p) in done and key(p) not in rows]
        if not todo:
            return 0
        have = outputs(out)
        for p in todo:
            rows[key(p)] = _row(p, st, out, have.get(p.name.lower(), []))
        try:
            _save(out, rows)
        except OSError:                 # solo lectura: se podrá mirar igual
            return 0
    return len(todo)


# ------------------------------------------------------------------ qué hay que rehacer
class Plan:
    def __init__(self):
        self.photos, self.settings, self.missing = [], [], []

    @property
    def all(self) -> list:
        return self.photos + self.settings + self.missing


def plan(photos: list, st, out: str) -> Plan:
    """Entre las ya exportadas y aprobadas, las que hoy saldrían de otra manera."""
    pl, rows, done, ss = Plan(), load(out), E.exported_names(out), session_sig(st)
    for p in photos:
        if not p.keep or p.error or key(p) not in done:
            continue
        r = rows.get(key(p))
        if not E._delivered(p, st, out):
            # otro tamaño de entrega (de «max» a 1080) también cambia de sitio el JPG: eso es de los ajustes
            (pl.settings if r and ss and r.get("s") and r["s"] != ss else pl.missing).append(p)
        elif r and r.get("p") != photo_sig(p):
            pl.photos.append(p)
        elif r and ss and r.get("s") and r["s"] != ss:
            pl.settings.append(p)
    return pl


def redo(out: str, photos: list) -> int:
    """La próxima exportación las rehace. Lo que alguien retocó fuera de PhootFlow se aparta antes de escribir encima."""
    if not photos:
        return 0
    import event_presets
    rows = load(out)
    for p in photos:
        r = rows.get(key(p)) or {}
        if not r.get("by"):
            retire_files(out, [f for f, s in (r.get("f") or {}).items() if s and _stat(os.path.join(out, f)) not in (None, s)])
    return event_presets.forget_exports(out, photos)


def record(out: str, done: list, st) -> None:
    """`done` = [(foto, rutas escritas)] recién exportadas. Lo que dejó la vez anterior y ya no sale, a «Retiradas»."""
    if not done:
        return
    with _lock:
        rows = load(out)
        for ph, files in done:
            rel = [os.path.relpath(f, out) for f in files if os.path.splitext(f)[1].lower() == ".jpg"]
            old = rows.get(key(ph)) or {}
            now = {os.path.normcase(f) for f in rel}
            stale = [f for f in (old.get("f") or {}) if os.path.normcase(f) not in now]
            if ph.same_name:            # ahora se llama de otra manera (DSC0001 → DSC0001_ARW): lo de antes se dice y no se mueve (`E.stale_outputs`)
                stale = [f for f in stale if E.OWN_OUTPUT.sub("", os.path.splitext(os.path.basename(f))[0]).lower() == ph.name.lower()]
            retire_files(out, stale)
            rows[key(ph)] = _row(ph, st, out, rel)
        _save(out, rows)


def others(out: str, photos: list, by: str) -> None:
    """Las que acaba de escribir Studio o Edits. Si un día se quita ese retoque, la foto se vuelve a hacer (`undone`)."""
    if not photos:
        return
    with _lock:
        rows, have = load(out), outputs(out)
        for p in photos:
            r = rows.setdefault(key(p), {"p": "", "s": ""})
            r["f"] = {f: _stat(os.path.join(out, f)) for f in have.get(p.name.lower(), [])}
            r["by"] = by
        _save(out, rows)


def undone(out: str, photos: list, still: set) -> list:
    """Las que llevaban un retoque de Studio o Edits y ya no (`still` = archivos que lo siguen llevando)."""
    rows = load(out)
    return [p for p in photos if p.keep and (rows.get(key(p)) or {}).get("by") and key(p) not in still]


# ------------------------------------------------------------------ lo que ya no va
def retire_files(out: str, rels: list[str]) -> list[str]:
    """Mueve esos JPG a «Retiradas», con sus carpetas y sin pisar nada. Devuelve los movidos (rutas de antes)."""
    moved = []
    for rel in rels:
        src, dst = os.path.join(out, rel), os.path.join(out, RETIRED, rel)
        if not os.path.isfile(src):
            continue
        base, ext = os.path.splitext(dst)
        n = 2
        while os.path.exists(dst):
            dst, n = f"{base}-{n}{ext}", n + 1
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            moved.append(rel)
        except OSError:                 # abierto en otro programa: se queda y se vuelve a intentar la próxima vez
            pass
    return moved


def retire(out: str, photos: list) -> list[str]:
    """Los JPG de las fotos que hoy están descartadas salen de la entrega (y de «Personas»)."""
    gone = [p for p in photos if not p.keep]
    if not gone or not os.path.isdir(out):
        return []
    have = outputs(out, E.OUTPUT_DIRS + ("Personas",))
    names = {p.name.lower() for p in photos if p.keep}
    moved = retire_files(out, [f for p in gone if p.name.lower() not in names for f in have.get(p.name.lower(), [])])
    if moved:
        import event_presets
        event_presets.forget_exports(out, gone)
        with _lock:
            rows = load(out)
            for p in gone:
                rows.pop(key(p), None)
            _save(out, rows)
    return moved


def keep_delivered(photos, out: str) -> int:
    """Una foto ya entregada no se descarta sola. `E.cull` compara con la media de la sesión: apartadas las malas, la media sube y al
    volver a abrirla caería alguna que ya se aprobó. Solo la descarta una persona. Devuelve cuántas ha conservado."""
    done, n = {f.lower() for f in E.exported_names(out)} | {f.lower() for f in load(out)}, 0
    for ph in photos:
        if not ph.keep and not ph.reviewed and not ph.error and not ph.live.get("out") and os.path.basename(ph.path).lower() in done:
            ph.keep, ph.reason, n = True, "", n + 1
    return n


def gone_from_delivery(out: str) -> list[str]:
    """Lo que está en «Retiradas» y ya no en la entrega: tampoco debe seguir en la nube."""
    base, got = os.path.join(out, RETIRED), []
    for r, _d, fs in os.walk(base):
        for f in fs:
            rel = os.path.relpath(os.path.join(r, f), base)
            if rel.split(os.sep)[0] in E.OUTPUT_DIRS and not os.path.exists(os.path.join(out, rel)):
                got.append(rel)
    return got


def text(moved: list[str]) -> str:
    n = len(moved)
    return "" if not n else f" {n} JPG que ya no van en la entrega {'está' if n == 1 else 'están'} en «{RETIRED}»."


def question(pl: Plan, photos: int) -> str:
    """Lo que se pregunta cuando hay que rehacer muchas. "" = no hace falta preguntar."""
    if not pl.settings and len(pl.photos) <= ASK:
        return ""
    n = len(pl.all)
    why = "has cambiado los ajustes de la sesión" if pl.settings else "has cambiado algo en ellas"
    return (f"{'Todas las fotos' if n == photos else f'{n} fotos'} ya exportadas saldrían ahora de otra manera: {why} después de exportar.\n\n"
            "¿Volver a hacerlas? Con «Solo lo nuevo», las que ya están se quedan como se exportaron.")


ASK = 60        # cambiadas una a una: hasta aquí se rehacen sin preguntar
