"""«Adelanto» de EVENTS (C5 de D-405, lámina Tanda1, D-408), sin Qt: 24 fotos hoy mismo, mientras se prepara el resto.

La elección es la de «Entrégame» (`events_pick.Pick`), sin mínimos por persona: variadas, nítidas, con los ojos abiertos y sin
repetidas. Lo propio de aquí:

- **Quién no puede salir** (`check`): un adelanto se enseña y acaba en redes, así que un «no publicar» no entra (la regla común,
  `module_share.plan`, con lo que saben LIBRARY y los espacios). De quien aún no ha contestado se avisa (`unanswered`).
- **No cuenta como entregado.** Se revela en su propia carpeta de trabajo (`stage`), con su propio `exportadas.json`: el de la
  sesión no se entera, y al exportar el resto estas fotos salen como las demás. Repetirlo solo rehace lo que haya cambiado
  (`export_state`, el mismo motor).
- Los JPG quedan en `<salida>/Adelanto/`; lo que ya no va pasa a «Retiradas», nunca se borra. El enlace (`publish`) es una
  galería de Drive propia, con su caducidad: no toca el de la entrega.
- En `entregas.json`, clave `adelanto`: lo elegido a medias, las opciones y los adelantos hechos. Nunca en `deliveries`.
"""
from __future__ import annotations

import copy
import dataclasses
import os
import time
import uuid

import events_pick as P

N, SIZES = 24, (20, 24, 30)
DIR = "Adelanto"
MOBILE, FULL = "2048", "max"
MARK = "basic"                       # el perfil de la marca pequeña (una esquina)
MESSAGE = "¡Un adelanto mientras preparo el resto!"
OPTIONS = {"size": MOBILE, "mark": False, "mark_text": "", "way": "folder", "days": 30, "comments": False, "message": MESSAGE,
           "name": ""}
REF = "#adelanto"


# ------------------------------------------------------------------ quién puede salir
@dataclasses.dataclass
class Check:
    """Lo que se sabe antes de proponer. `blocked` = {foto: motivo}; `asking` = {foto: [nombres sin respuesta]};
    `sure` = las de `asking` en las que consta que sale (no solo que estuvo en ese momento)."""
    blocked: dict = dataclasses.field(default_factory=dict)
    lost: list = dataclasses.field(default_factory=list)
    asking: dict = dataclasses.field(default_factory=dict)
    sure: set = dataclasses.field(default_factory=set)
    unknown: int = 0
    errors: list = dataclasses.field(default_factory=list)

    def names(self, keys) -> list[str]:
        return sorted({n for k in keys for n in self.asking.get(k, ())})


def check(cfg: str, folder: str, photos) -> Check:
    """Lee LIBRARY y los espacios; no cambia nada. Puede tardar: en un hilo."""
    from collab.transport import module_share as MS
    c, items = Check(), []
    for p in photos:
        k = os.path.basename(p.path)
        if os.path.isfile(p.path):
            items.append(MS.Item(p.path, k, source=p.path))
        else:
            c.lost.append(k)
    if items:
        pl = MS.plan(cfg, items)
        c.blocked = {it.name: why for it, why in zip(pl["blocked"], pl["blocked_why"])}
        c.errors = list(pl["errors"])
    c.asking, c.sure = unanswered(cfg, folder, photos)
    return c


def unanswered(cfg: str, folder: str, photos) -> tuple[dict, set]:
    """({foto: [nombres]}, {fotos en las que consta}) de quien no ha contestado, si la carpeta está en un proyecto de
    CELEBRATION. Solo se lee."""
    try:
        import celebration.model as CM
        import celebration.photos as CPH
        import celebration.store as CS
        if not os.path.isdir(os.path.join(cfg, "celebration")):
            return {}, set()
        me = os.path.normcase(os.path.abspath(folder))
        for it in CS.list_projects(cfg):
            doc = CS.load(cfg, it["id"])
            src = next((s for s in doc["sources"] if os.path.normcase(os.path.abspath(s["folder"])) == me), None)
            if src is None:
                continue
            wait = [x for x in doc["participants"] if CM.consent_state(x) in ("pending", "tutor")]
            if not wait:
                return {}, set()
            rows = P.rows_of(photos)
            _ms, assigned = P.celebration_moments(cfg, folder, rows) or ([], {})
            where = {x["id"]: CPH.person_moments(doc, x["id"]) for x in wait}
            who, out, sure = doc.get("who") or {}, {}, set()
            for r in rows:
                said = who.get(f"{src['id']}/{r['key']}", {})
                for x in wait:
                    s = said.get(x["id"])
                    if s is True or s is None and assigned.get(r["key"]) in where[x["id"]]:
                        out.setdefault(r["key"], []).append(x["name"])
                        if s is True:
                            sure.add(r["key"])
            return out, sure
    except Exception:  # noqa: BLE001 — sin CELEBRATION o con un proyecto dañado, no se sabe nada más
        pass
    return {}, set()


def why_text(blocked: dict) -> list[tuple[str, int]]:
    """[(motivo en corto, cuántas)], de más a menos. Sin nombres: quién es va en la ayuda de cada una."""
    out: dict = {}
    for w in blocked.values():
        t = "Marcadas para no compartirse." if "no compartir" in w else "Son «Solo referencia»." if "Solo referencia" in w \
            else "Sale alguien que no se puede publicar."
        out[t] = out.get(t, 0) + 1
    return sorted(out.items(), key=lambda x: -x[1])


# ------------------------------------------------------------------ elegir
def request(n: int = N) -> dict:
    return dict(P.default_request(n), person=0, team=0, team_auto=False)


def make_pick(photos, ck: Check, cfg: str, folder: str, people=(None, None), teams=(None, None)) -> P.Pick:
    """La elección, sin las que no pueden salir. Los momentos se miran con todas: quitar unas no los cambia."""
    rows = P.rows_of(photos)
    ms, assigned = P.celebration_moments(cfg, folder, rows) or P.split_moments(rows)
    out = set(ck.blocked) | set(ck.lost)
    rows = [r for r in rows if r["key"] not in out]
    used = {assigned.get(r["key"]) for r in rows}
    return P.Pick(rows, [m for m in ms if m["id"] in used], assigned, *people, *teams, request=request())


def propose(p: P.Pick, n: int | None = None) -> P.Result:
    """`n` fotos y ninguna casi igual a otra. Lo cambiado a mano se queda. Con más ★ que fotos, las ★ compiten."""
    p.set_request(n=n or p.request["n"], favs=True, person=0, team=0, team_auto=False)
    if p.result.over and any(p.by_key[k]["fav"] and p.hand.get(k) != "in" for k in p.sel):
        p.request["favs"] = False
        p.propose()
    varied(p)
    return p.result


def varied(p: P.Pick) -> int:
    """Cambia la peor de cada pareja casi igual por la siguiente buena que no se parezca a ninguna. Cuántas."""
    n = 0
    for _ in range(len(p.sel)):
        pairs = [ab for ab in p.alike() if any(p.hand.get(k) != "in" for k in ab)]
        moved = False
        for a, b in pairs:
            k = min((x for x in (a, b) if p.hand.get(x) != "in"), key=lambda x: (p.by_key[x]["fav"], p.scores[x]["score"]))
            rest = [p.by_key[x]["dhash"] for x in p.sel if x != k]
            new = next((x for x in p.candidates(k, 60) if all(
                not (h and p.by_key[x]["dhash"]) or P.CU._ham(h, p.by_key[x]["dhash"]) > P.ALIKE_BITS for h in rest)), None)
            if new:
                p.sel[p.sel.index(k)] = new
                p.cover.pop(k, None)
                n, moved = n + 1, True
                break
        if not moved:
            break
    if n:
        p._refresh()
    return n


def others(p: P.Pick, k: str, top: int = 6) -> list[str]:
    """Las otras buenas de su momento; si no quedan, las de los demás."""
    if k not in p.by_key:
        return []
    got = p.candidates(k, 400)
    same = [x for x in got if p.assigned[x] == p.assigned[k]]
    return (same or got)[:top]


def swap_asking(p: P.Pick, ck: Check) -> int:
    """Cambia las elegidas en las que consta que sale alguien sin respuesta por otras en las que no puede salir. Cuántas."""
    n = 0
    for k in [k for k in p.sel if k in ck.sure]:
        new = next((x for x in p.candidates(k, 400) if x not in ck.asking), None)
        if new and p.swap(k, new):
            p.hand.pop(new, None)                # la puso el programa: puede volver a cambiar
            n += 1
    return n


# ------------------------------------------------------------------ disco
def load(wd: str) -> dict:
    a = P.load(wd).get("adelanto")
    a = a if isinstance(a, dict) else {}
    o = a.get("options") if isinstance(a.get("options"), dict) else {}
    return {"draft": a.get("draft") if isinstance(a.get("draft"), dict) else None,
            "options": clean_options(o), "made": [x for x in a.get("made") or [] if isinstance(x, dict) and x.get("id")]}


def clean_options(o: dict) -> dict:
    out = dict(OPTIONS)
    out.update({k: v for k, v in o.items() if k in OPTIONS and (type(v) is type(OPTIONS[k]) or k == "days" and v is None)})
    if out["size"] not in (MOBILE, FULL):
        out["size"] = MOBILE
    if out["way"] not in ("folder", "link"):
        out["way"] = "folder"
    return out


def store(wd: str, **ch) -> None:
    d = P.load(wd)
    d["adelanto"] = {**(d["adelanto"] if isinstance(d.get("adelanto"), dict) else {}), **ch}
    P.save(wd, d)


def save_draft(wd: str, pick: P.Pick | None) -> None:
    store(wd, draft=pick.to_json() if pick is not None else None)


# ------------------------------------------------------------------ revelar aparte
def stage(out: str) -> str:
    """Donde se revelan, aparte de la entrega."""
    return os.path.join(out, ".phootflow", "adelanto")


def settings(st):
    """Los ajustes de la sesión, solo con lo que lleva un adelanto: un JPG por foto. Salen los dos tamaños de una vez: así cambiar
    de tamaño no vuelve a editar nada, y la foto que mide menos de 2048 px (que no se amplía) también sale."""
    return dataclasses.replace(st, sizes=[FULL, MOBILE], ratios=[], export_original_ratio=False, bw=False, write_xmp=False,
                               archive_originals=False, trash_originals=False, delete_discards=False, move_discards=False)


def _paths(st_dir: str, st, p, size: str) -> list[str]:
    import engine as E
    return [E.delivery_path(st_dir, p.name, size, bw, st.sizes) for bw in (False, True)]


def forget_retouched(st_dir: str, st, photos, retouched) -> None:
    """Las de Studio y Edits se revelan siempre de nuevo: su edición puede haber cambiado sin que Events lo sepa. Solo quita la
    copia de trabajo."""
    want = {os.path.normcase(x) for x in retouched}
    for p in photos:
        if os.path.normcase(p.path) in want:
            for f in _paths(st_dir, st, p, FULL) + _paths(st_dir, st, p, MOBILE):
                try:
                    os.remove(f)
                except OSError:
                    pass


def staged(st_dir: str, st, p, size: str = MOBILE) -> str:
    """El JPG recién revelado de una foto (en color o, si su look es de B/N, en su carpeta), o ""."""
    full = [f for f in _paths(st_dir, st, p, FULL) if os.path.isfile(f)]
    if not full:
        return ""
    i = max(full, key=os.path.getmtime)
    if size == FULL:
        return i
    small = [f for f in _paths(st_dir, st, p, MOBILE) if os.path.isfile(f) and os.path.getmtime(f) > os.path.getmtime(i) - 30]
    return max(small, key=os.path.getmtime) if small else i          # sin él, la foto ya medía menos


def finish(out: str, st_dir: str, st, photos, opts: dict, cfg: str, progress=None, cancel=lambda: False) -> dict:
    """Deja los JPG en `Adelanto/`, con la marca si se pidió. {files: [(original, jpg)], missing: [nombre], folder}."""
    from protection import profiles as PP
    from protection import renditions as RN
    base = os.path.join(out, DIR)
    os.makedirs(base, exist_ok=True)
    prof = dict(PP.get(MARK, cfg), max_px=0) if opts["mark"] else None
    files, missing = [], []
    for i, p in enumerate(photos):
        if cancel():
            break
        src = "" if p.error else staged(st_dir, st, p, opts["size"])
        if not src:
            missing.append(p.name)
            continue
        if prof:
            src = RN.render(src, prof, RN.default_dir(cfg), fields={"studio": opts["mark_text"]})["path"]
        dst = os.path.join(base, p.name + ".jpg")
        n, bad = P.copy_delivery([(src, dst)])
        if bad:
            missing.append(p.name)
        else:
            files.append((p.path, dst))
        if progress:
            progress(i + 1, len(photos))
    if not cancel():
        import export_state as ES
        keep = {os.path.normcase(p.name + ".jpg") for p in photos}
        ES.retire_files(out, [os.path.join(DIR, f) for f in os.listdir(base) if f.lower().endswith(".jpg")
                              and os.path.normcase(f) not in keep])
    return {"files": files, "missing": missing, "folder": base}


# ------------------------------------------------------------------ el enlace
def ref_of(out: str) -> str:
    from collab.transport import events as CTE
    return CTE.ref_of(out) + REF


def link_now(cfg: str, out: str) -> dict | None:
    """El enlace del adelanto si sigue abierto. Mirar no crea nada."""
    if not cfg or not os.path.isfile(os.path.join(cfg, "colaboracion", "colab.db")):
        return None
    from collab.transport import drive as LD
    links = LD.Links.for_cfg(cfg)
    try:
        r = links.find("events", ref_of(out))
    finally:
        links.close()
    return r if r and r["revoked_at"] is None else None


def publish(drive, cfg: str, out: str, title: str, files, opts: dict, progress=None) -> dict:
    """Sube solo esas (o pone al día el mismo enlace) y vuelve a mirar los permisos: lo que hoy no puede salir, no sale."""
    from collab.transport import module_share as MS
    items = [MS.Item(jpg, os.path.basename(jpg), source=src, final=True) for src, jpg in files]
    return MS.publish(drive, cfg, "events", ref_of(out), f"{title} · {DIR}", items, kind="gallery",
                      profile=MARK if opts["mark"] else "delivery", days=opts["days"], comments=opts["comments"],
                      progress=progress, prune=True)


def record(wd: str, keys, res: dict, url: str = "") -> dict:
    """Apunta el adelanto hecho. Va aparte de las entregas: no cuenta como entregado."""
    it = {"id": "a" + uuid.uuid4().hex[:10], "created": time.time(), "keys": list(keys), "n": len(res["files"]), "url": url}
    store(wd, made=(load(wd)["made"] + [it])[-20:])
    return copy.deepcopy(it)
