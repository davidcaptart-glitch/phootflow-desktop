"""La piel de cada cliente: su cuerpo y sus tatuajes, con su permiso (D-533; sin Qt).

    cid = create(cfg, "lib:e123…", permission(who, adult=True, agrees=True))   # la persona es la ficha «cliente» de LIBRARY: aquí no hay otra
    save_body(cfg, cid, spec, {"arm": {"mm": 338, "how": "tape"}})
    t = propose(cfg, cid, doc, mid, pid)            # propuesto: sigue al diseño del proyecto
    done(cfg, cid, t, png(doc, p), "2026-12-29")    # hecho: el dibujo se guarda tal como se tatuó y ya no cambia
    had(cfg, cid, png, "Olas", zone="calf")         # ya lo tenía
    what(cfg, cid); erase(cfg, cid, sure=True)      # lo que hay de esa persona; y borrarlo de verdad

- Sin permiso con fecha de una persona adulta no se guarda nada. Retirarlo (`withdraw`) es borrarlo todo.
- Un sitio aparte, `<cfg>/.piel/<id>/`: cada archivo con AES-GCM y una clave por cliente que solo abre este usuario en este equipo, como los
  escaneos de rostro y antebrazo (`scan.store`). El punto del nombre lo deja fuera de la nube, de las copias a disco y del modo híbrido
  (`storage.sync.blocked_reason`). En LIBRARY no se apunta nada del cuerpo ni de los tatuajes: solo se lee quién es.
- Nada se deja en claro en el disco, ni un momento: los dibujos se dan en memoria (`drawing`).
- `erase` tira primero la clave y después los archivos; y quita lo de esa persona de los proyectos, sus versiones, el autoguardado, la papelera, los
  cuerpos con nombre y los escaneos. La ficha de LIBRARY y los diseños del tatuador se quedan: no son del cuerpo de nadie.

Es un parecido, no una medida: antes de tatuar se mide sobre la piel.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid

from body3d import figure as F
from scan import crypt as X
from scan import store as SS

HOME, SHEET, KEYFILE = ".piel", "ficha", "clave.bin"
ENTROPY = b"PhootFlow-piel-v1"
STATES = {"proposed": "Propuesto", "done": "Hecho", "had": "Ya lo tenía"}
HOW = {"tape": "con cinta", "eye": "a ojo"}
ORIGINS = ("project", "scan", "photo")
SIDES = {"": "", "L": "izquierdo", "R": "derecho"}
TEXT = 1                                     # versión del texto del permiso
NEEDS = "Hace falta el permiso de una persona adulta para guardar su cuerpo o sus tatuajes."
_LOCK = threading.RLock()


class ClientError(ValueError):
    """El texto lo dice para el usuario."""


def root(cfg: str) -> str:
    return os.path.join(cfg, HOME)


def permission(who: str = "", adult: bool = False, agrees: bool = False) -> dict:
    return {**SS.consent(who, adult, agrees), "text": TEXT}


# ------------------------------------------------------------------ el sitio cifrado
def _home(cfg: str, cid: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", cid or ""):
        raise ClientError("Esa ficha no existe.")
    d = os.path.join(root(cfg), cid)
    if not os.path.isfile(os.path.join(d, KEYFILE)):
        raise ClientError("Esa ficha ya no está.")
    return d


def _key(cfg: str, cid: str) -> bytes:
    from storage import secrets as S
    try:
        with open(os.path.join(_home(cfg, cid), KEYFILE), "rb") as f:
            return S.unprotect(f.read(), ENTROPY)
    except (OSError, S.SecretError):
        raise ClientError("La ficha de este cliente solo se abre con el usuario y en el equipo donde se hizo.") from None


def _put(cfg: str, cid: str, name: str, data: bytes) -> None:
    SS._write(os.path.join(_home(cfg, cid), name), X.seal(_key(cfg, cid), data, f"{cid}/{name}".encode()))


def _get(cfg: str, cid: str, name: str) -> bytes:
    try:
        with open(os.path.join(_home(cfg, cid), name), "rb") as f:
            return X.unseal(_key(cfg, cid), f.read(), f"{cid}/{name}".encode())
    except OSError:
        raise ClientError("Falta una parte de la ficha de este cliente.") from None
    except X.CryptError:
        raise ClientError("La ficha de este cliente está dañada.") from None


def load(cfg: str, cid: str) -> dict:
    try:
        d = json.loads(_get(cfg, cid, SHEET).decode("utf-8"))
    except ValueError as e:
        raise e if isinstance(e, ClientError) else ClientError("La ficha de este cliente está dañada.") from None
    if not isinstance(d, dict) or d.get("id") != cid:
        raise ClientError("La ficha de este cliente está dañada.")
    return d


class _change:
    """with _change(cfg, cid) as d: …  Se guarda entera al salir; si algo falla, no se guarda nada."""

    def __init__(self, cfg, cid, note=""):
        self.cfg, self.cid, self.note = cfg, cid, note

    def __enter__(self):
        _LOCK.acquire()
        try:
            self.d = load(self.cfg, self.cid)
        except BaseException:
            _LOCK.release()
            raise
        return self.d

    def __exit__(self, kind, _e, _t):
        try:
            if kind is None:
                if self.note:
                    self.d["log"].append({"at": _now(), "what": self.note})
                _put(self.cfg, self.cid, SHEET, json.dumps(self.d, ensure_ascii=False).encode("utf-8"))
        finally:
            _LOCK.release()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ------------------------------------------------------------------ quién es
def _person(cfg: str, ref: str) -> dict:
    """La ficha de LIBRARY, solo leída."""
    from library.catalog import Catalog
    cat = Catalog.for_cfg(cfg, with_adapters=False)
    try:
        e = cat.entity(ref) if isinstance(ref, str) and ref else None
    finally:
        cat.close()
    if not e or e["type"] != "client":
        raise ClientError("Elige antes un cliente de Library.")
    return e


def create(cfg: str, ref: str, consent: dict) -> str:
    """La ficha de piel de ese cliente. Una por cliente: si ya la tiene, es esa."""
    if not (isinstance(consent, dict) and consent.get("adult") is True and consent.get("agrees") is True and consent.get("at")):
        raise ClientError(NEEDS)
    e = _person(cfg, ref)
    if (e.get("data") or {}).get("minor"):
        raise ClientError("Este cliente consta como menor de edad: su cuerpo y sus tatuajes no se guardan.")
    from storage import secrets as S
    with _LOCK:
        old = find(cfg, ref)
        if old:
            return old
        cid = uuid.uuid4().hex
        SS._write(os.path.join(root(cfg), cid, KEYFILE), S.protect(X.new_key(), ENTROPY))
        d = {"v": 1, "id": cid, "client": ref, "consent": {k: consent.get(k) for k in ("who", "adult", "agrees", "at", "text")}, "body": None,
             "tattoos": [], "links": {"projects": [], "maps": [], "bodies": [], "scans": []}, "log": [{"at": _now(), "what": "permiso"}]}
        _put(cfg, cid, SHEET, json.dumps(d, ensure_ascii=False).encode("utf-8"))
        return cid


def _ids(cfg: str) -> list[str]:
    d = root(cfg)
    return [n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n, KEYFILE))] if os.path.isdir(d) else []


def find(cfg: str, ref: str) -> str | None:
    for cid in _ids(cfg):
        try:
            if load(cfg, cid)["client"] == ref:
                return cid
        except ClientError:
            continue
    return None


def listing(cfg: str) -> list[dict]:
    """Las fichas que hay, con el nombre que tiene hoy en LIBRARY. Lo que no se puede abrir también sale, con su motivo."""
    out = []
    for cid in _ids(cfg):
        try:
            d = load(cfg, cid)
        except ClientError as e:
            out.append({"id": cid, "name": "No se puede abrir", "error": str(e)})
            continue
        try:
            name, gone = _person(cfg, d["client"])["name"], False
        except ClientError:
            name, gone = "Ya no está en Library", True
        out.append({"id": cid, "client": d["client"], "name": name, "gone": gone, "since": d["consent"]["at"],
                    **{s: sum(t["state"] == s for t in d["tattoos"]) for s in STATES}})
    return sorted(out, key=lambda r: r["name"].casefold())


# ------------------------------------------------------------------ su cuerpo
def save_body(cfg: str, cid: str, spec: dict, measured: dict | None = None, was: str = "") -> dict:
    """`measured`: {"arm": {"mm": 338, "how": "tape" | "eye"}}; lo que no esté se enseña como calculado. `was`: el cuerpo con nombre
    (`body3d.bodies`) del que sale, para borrarlo también."""
    from body3d import fit as FT
    spec = F.clean(spec)
    if spec.get("toon"):
        raise ClientError("El cuerpo de un cliente no puede ser un personaje de cómic.")
    m = {}
    for k, v in (measured or {}).items():
        mm = float(v.get("mm") or 0)
        if k in FT.NAMES and v.get("how") in HOW and math.isfinite(mm) and mm > 0:
            m[k] = {"mm": round(mm, 1), "how": v["how"], "at": v.get("at") or _now()}
    with _change(cfg, cid, "cuerpo") as d:
        d["body"] = {"spec": spec, "measured": m, "saved": _now()}
        if was:
            _link(d, "bodies", was)
        return copy.deepcopy(d["body"])


def _link(d: dict, kind: str, v) -> None:
    if v and v not in d["links"][kind]:
        d["links"][kind].append(v)


def link(cfg: str, cid: str, project: str = "", map: str = "", scan: str = "") -> None:  # noqa: A002
    """De dónde salen cosas suyas: es lo que `erase` irá a limpiar."""
    with _change(cfg, cid) as d:
        for k, v in (("projects", project), ("maps", map), ("scans", scan)):
            _link(d, k, v)


# ------------------------------------------------------------------ sus tatuajes
def _date(v: str) -> str:
    """AAAA, AAAA-MM o AAAA-MM-DD; "" si no se sabe. De un tatuaje de antes a menudo solo se sabe el año."""
    v = str(v or "").strip()
    if not v:
        return ""
    if not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", v):
        raise ClientError("Esa fecha no vale.")
    try:
        d = datetime.date(*(int(x) for x in (v.split("-") + ["1", "1"])[:3]))
    except ValueError:
        raise ClientError("Esa fecha no vale.") from None
    if d > datetime.date.today() or d.year < 1900:
        raise ClientError("La fecha tiene que ser de hoy o de antes.")
    return v


def _facts(kw: dict) -> dict:
    from tattoo import model as TM
    out = {}
    for k, v in kw.items():
        if k == "date":
            out[k] = _date(v)
        elif k == "size_mm":
            out[k] = TM._size(v) if v is not None else None
            if v is not None and out[k] is None:
                raise ClientError("La medida del tatuaje tiene que ser mayor que 0 mm.")
        elif k == "zone":
            if v not in TM.ZONES:
                raise ClientError("Esa zona no se conoce.")
            out[k] = v
        elif k == "side":
            out[k] = v if v in SIDES else ""
        elif k in ("name", "note"):
            out[k] = " ".join(str(v or "").split())[:120 if k == "name" else 500]
        elif k == "place":
            out[k] = _place(v)
        else:
            raise ClientError("Ese dato no se conoce.")
    return out


def _place(p: dict | None) -> dict | None:
    """Dónde va en el cuerpo, sin nada del proyecto: el mismo sitio de la piel aunque el cuerpo se ajuste."""
    if not p:
        return None
    from tattoo import placement as PL
    c = PL._clean({"asset": "", **p, "size_mm": p.get("size_mm") or [10, 10]})
    if c is None:
        raise ClientError("Ese sitio del cuerpo no vale.")
    return {k: c[k] for k in ("anchor", "size_mm", "rot", "opacity", "band") if k in c}


def tattoo(d: dict, tid: str) -> dict:
    t = next((t for t in d["tattoos"] if t["id"] == tid), None)
    if t is None:
        raise ClientError("Ese tatuaje ya no está en la ficha.")
    return t


def _new(d: dict, state: str, origin: str, **facts) -> dict:
    t = {"id": "t" + uuid.uuid4().hex[:12], "state": state, "origin": origin, "added": _now(), "name": "Tatuaje", "zone": "", "side": "", "size_mm": None,
         "date": "", "note": "", "place": None, "drawing": None, "source": None, **facts}
    d["tattoos"].append(_tidy(t))
    return t


def _tidy(t: dict) -> dict:
    t["name"] = t["name"] or "Tatuaje"
    if t["place"] and t["size_mm"]:                                                          # se ve en el cuerpo con la medida escrita
        t["place"] = {**t["place"], "size_mm": list(t["size_mm"])}
    return t


def propose(cfg: str, cid: str, doc: dict, mid: str, pid: str) -> str:
    """El tatuaje `pid` colocado en el modelo `mid` del proyecto, propuesto a este cliente. No se copia: `current` lo lee del proyecto."""
    from tattoo import placement as PL
    m = next(x for x in doc["bodymaps"] if x["id"] == mid)
    if m["kind"] not in ("body", "scan"):
        raise ClientError("Para la ficha hace falta el cuerpo de una persona, no un objeto ni un personaje.")
    f = _from_project(doc, m, PL.get(m, pid))
    with _change(cfg, cid, "propuesto") as d:
        t = next((t for t in d["tattoos"] if t["state"] == "proposed" and t["source"] == {"project": doc["id"], "map": mid, "placement": pid}), None)
        if t is None:
            t = _new(d, "proposed", "project", source={"project": doc["id"], "map": mid, "placement": pid}, **f)
        t.update(f)
        _link(d, "projects", doc["id"])
        _link(d, "maps", mid)
        return t["id"]


def _from_project(doc: dict, m: dict, p: dict) -> dict:
    from tattoo import model as TM
    x = TM.design(doc, p.get("design") or "")
    return {"name": p["name"], "zone": x["zone"] if x else "", "size_mm": list(p["size_mm"]), "place": _place(p) if m["kind"] == "body" else None}


def current(cfg: str, cid: str, tid: str, doc: dict | None = None) -> dict:
    """Un tatuaje como está hoy. Uno propuesto sale del proyecto (`doc`, si está abierto), con `gone` si ya no está allí."""
    t = copy.deepcopy(tattoo(load(cfg, cid), tid))
    if t["state"] != "proposed":
        return t
    from tattoo import store as TS
    s = t["source"]
    try:
        doc = doc if doc and doc["id"] == s["project"] else TS.load(cfg, s["project"])
        m = next(x for x in doc["bodymaps"] if x["id"] == s["map"])
        p = next(x for x in m["placements"] if x["id"] == s["placement"])
    except (OSError, ValueError, StopIteration):
        return {**t, "gone": True}
    f = _from_project(doc, m, p)
    return {**t, **f, "zone": f["zone"] or t["zone"]}


def png(doc: dict, p: dict) -> bytes:
    """El dibujo de esa colocación como está ahora, en memoria: lo que `done` guarda."""
    from tattoo import placement as PL
    a = PL.art(doc["assets"][p["asset"]]["path"], p["size_mm"], PL.COPY_PX / max(p["size_mm"]), p["board"], crop=p.get("crop"))
    return _png(a)


def _png(rgba) -> bytes:
    import cv2
    ok, b = cv2.imencode(".png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    if not ok:
        raise ClientError("No se ha podido guardar el dibujo.")
    return b.tobytes()


def _keep(cfg: str, cid: str, picture: bytes) -> dict:
    import cv2
    import numpy as np
    a = cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_UNCHANGED) if picture and picture[:8] == b"\x89PNG\r\n\x1a\n" else None
    if a is None:
        raise ClientError("Ese dibujo no se puede leer.")
    h = hashlib.sha256(picture).hexdigest()
    name = "d" + h[:32]
    if not os.path.isfile(os.path.join(_home(cfg, cid), name)):
        _put(cfg, cid, name, picture)
    return {"file": name, "sha": h, "px": [a.shape[1], a.shape[0]]}


def done(cfg: str, cid: str, tid: str, picture: bytes, date: str, **facts) -> dict:
    """«Ya está hecho»: fecha, medida y zona de verdad (`facts`), y el dibujo tal como se tatuó. Desde aquí no sigue al proyecto ni cambia."""
    now = current(cfg, cid, tid)
    f = _facts({**{k: now[k] for k in ("name", "zone", "size_mm", "place")}, **facts, "date": date})
    if not f["date"] or len(f["date"]) != 10:
        raise ClientError("Falta el día en que se hizo.")
    if not f["size_mm"]:
        raise ClientError("Falta la medida del tatuaje.")
    with _change(cfg, cid, "hecho") as d:
        t = tattoo(d, tid)
        if t["state"] != "proposed":
            raise ClientError("Ese tatuaje ya está hecho: su dibujo no cambia.")
        t.update(f, state="done", drawing=_keep(cfg, cid, picture))
        _tidy(t)
        return copy.deepcopy(t)


def had(cfg: str, cid: str, picture: bytes | None, name: str = "", origin: str = "photo", **facts) -> str:
    """Uno que ya tenía. `picture`: cómo se ve en la piel, recto; no es un dibujo limpio para volver a tatuar."""
    if origin not in ORIGINS[1:]:
        raise ClientError("Un tatuaje que ya tenía sale de un escaneo o de una foto.")
    f = _facts({"name": name, **facts})
    with _change(cfg, cid, "ya lo tenía") as d:
        return _new(d, "had", origin, **f, drawing=_keep(cfg, cid, picture) if picture else None)["id"]


def from_scan(cfg: str, cid: str, sid: str, items: list[dict], keep: bool = False) -> list[str]:
    """Los marcados en un escaneo. Al terminar, el escaneo se borra (de fábrica); si algo falla, sigue ahí para no repetirlo."""
    link(cfg, cid, scan=sid)
    out = [had(cfg, cid, origin="scan", **i) for i in items]
    if not keep:
        SS.Store(cfg).delete(sid)
        with _change(cfg, cid, "escaneo borrado") as d:
            d["links"]["scans"].remove(sid)
    return out


def correct(cfg: str, cid: str, tid: str, **facts) -> dict:
    """Nombre, fecha, medida, zona, lado, nota o sitio. El dibujo de uno hecho no: ese es el que lleva puesto."""
    f = _facts(facts)
    with _change(cfg, cid, "corregido") as d:
        t = tattoo(d, tid)
        if t["state"] == "proposed" and set(f) - {"zone", "side", "note"}:
            raise ClientError("Un tatuaje propuesto se cambia en su proyecto.")
        if t["state"] == "done" and "date" in f and len(f["date"]) != 10:
            raise ClientError("Falta el día en que se hizo.")
        t.update(f)
        return copy.deepcopy(_tidy(t))


def forget(cfg: str, cid: str, tid: str) -> None:
    """Quita un tatuaje de la ficha, con su dibujo si nadie más lo usa. El proyecto no se toca."""
    with _change(cfg, cid, "quitado") as d:
        t = tattoo(d, tid)
        d["tattoos"].remove(t)
        w = t["drawing"]
        if w and not any((x["drawing"] or {}).get("file") == w["file"] for x in d["tattoos"]):
            _drop(os.path.join(_home(cfg, cid), w["file"]))


def drawing(cfg: str, cid: str, tid: str) -> bytes | None:
    """El PNG guardado, comprobado. None en uno propuesto (se ve en su proyecto) o en uno sin imagen."""
    w = tattoo(load(cfg, cid), tid)["drawing"]
    if not w:
        return None
    b = _get(cfg, cid, w["file"])
    if hashlib.sha256(b).hexdigest() != w["sha"]:
        raise ClientError("El dibujo guardado no es el que se tatuó: la ficha está dañada.")
    return b


def layer(cfg: str, cid: str, tid: str, body) -> tuple | None:
    """(parche, dibujo RGBA, opacidad) para pintarlo en su cuerpo (`tattoo.body.Body`). None si no tiene sitio o imagen."""
    import cv2
    import numpy as np
    t, b = tattoo(load(cfg, cid), tid), drawing(cfg, cid, tid)
    if not (t["place"] and b):
        return None
    a = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)
    a = cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA if a.ndim == 3 and a.shape[2] == 4 else cv2.COLOR_BGR2RGBA if a.ndim == 3 else cv2.COLOR_GRAY2RGBA)
    return body.lay(t["place"]), a, t["place"].get("opacity", 1.0)


def timeline(cfg: str, cid: str) -> list[dict]:
    """De lo más antiguo a hoy: {"date", "kind", "tattoo"}. Lo que no tiene fecha va al principio; lo propuesto, al final."""
    d = load(cfg, cid)
    rows = [{"date": t["date"], "kind": t["state"], "tattoo": t["id"], "name": t["name"]} for t in d["tattoos"] if t["state"] != "proposed"]
    rows.append({"date": d["consent"]["at"][:10], "kind": "consent", "tattoo": "", "name": ""})
    if d["body"]:
        rows.append({"date": d["body"]["saved"][:10], "kind": "body", "tattoo": "", "name": ""})
    rows.sort(key=lambda r: r["date"])
    return rows + [{"date": "", "kind": "proposed", "tattoo": t["id"], "name": t["name"]} for t in d["tattoos"] if t["state"] == "proposed"]


# ------------------------------------------------------------------ el cuerpo dentro de un proyecto
def without(doc: dict) -> dict:
    """El proyecto como puede ir al disco: donde está el cuerpo de un cliente (`m["client"]`), uno corriente de su sexo y sin sus medidas.
    Los proyectos sí van a la nube de quien la tenga; el cuerpo de nadie, no."""
    if not any(m.get("client") for m in doc.get("bodymaps") or []):
        return doc
    doc = copy.deepcopy(doc)
    for m in doc["bodymaps"]:
        if m.get("client") and isinstance(m.get("body"), dict):
            m["body"] = F.clean({"sex": m["body"].get("sex")})
            m["name"] = "Cuerpo del cliente"
    return doc


def within(cfg: str, doc: dict) -> dict:
    """Al abrir: su cuerpo de verdad, si la ficha sigue aquí. En otro equipo, o ya borrada, se queda el corriente."""
    for m in doc.get("bodymaps") or []:
        if m.get("client"):
            try:
                b = load(cfg, m["client"])["body"]
            except ClientError:
                b = None
            if b:
                m["body"] = copy.deepcopy(b["spec"])
    return doc


def keep(cfg: str, doc: dict) -> None:
    """Al guardar el proyecto: lo cambiado en el cuerpo de un cliente va a su ficha, porque al proyecto no puede ir. Lo medido con cinta es un
    dato y se queda; lo puesto a ojo que ya no es así, no."""
    for m in doc.get("bodymaps") or []:
        if not (m.get("client") and isinstance(m.get("body"), dict)):
            continue
        _follow(cfg, m["client"], doc, m)
        b, spec = load(cfg, m["client"])["body"], F.clean(m["body"])
        if b and b["spec"] == spec:
            continue
        from body3d import fit as FT
        now = FT.measures(spec)
        save_body(cfg, m["client"], spec, {k: v for k, v in ((b or {}).get("measured") or {}).items() if v["how"] == "tape" or abs(now[k] - v["mm"]) < 1})


def _follow(cfg: str, cid: str, doc: dict, m: dict) -> None:
    """Lo colocado en su cuerpo está propuesto en su ficha; lo que se quita del proyecto sin haberse hecho deja de estarlo."""
    src, here = [(t["id"], t["state"], t["source"]) for t in load(cfg, cid)["tattoos"] if t["source"]], {p["id"] for p in m["placements"]}
    mine = {s["placement"]: (t, st) for t, st, s in src if s["project"] == doc["id"] and s["map"] == m["id"]}
    for pid in here - set(mine):
        propose(cfg, cid, doc, m["id"], pid)
    for pid, (tid, st) in mine.items():
        if pid not in here and st == "proposed":
            forget(cfg, cid, tid)


def wear(cfg: str, cid: str, doc: dict, mid: str) -> dict:
    """Pone el cuerpo del cliente en ese modelo del proyecto; los tatuajes siguen en su trozo de piel."""
    m = next(x for x in doc["bodymaps"] if x["id"] == mid)
    b = load(cfg, cid)["body"]
    if m["kind"] != "body" or not b:
        raise ClientError("Este cliente todavía no tiene su cuerpo guardado.")
    link(cfg, cid, project=doc["id"], map=mid)
    m["client"], m["adult"], m["name"] = cid, True, "Cuerpo del cliente"
    m["body"] = copy.deepcopy(b["spec"])
    _scrub(cfg, doc["id"], mid, cid)
    return m


def _scrub(cfg: str, pid: str, mid: str, cid: str) -> None:
    """Mientras se ajustaba, ese cuerpo aún no era de nadie y se guardaba con el proyecto. Desde que es de un cliente, tampoco en lo guardado antes."""
    import flow_store as FS
    for p in _files(cfg):
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            mine = [m for m in doc.get("bodymaps") or [] if isinstance(m, dict) and m.get("id") == mid and m.get("client") != cid]
        except (OSError, ValueError, AttributeError):
            continue
        if doc.get("id") != pid or not mine:
            continue
        for m in mine:
            m["client"] = cid
        when = os.path.getmtime(p)
        FS._write_json(p, without(doc))
        os.utime(p, (when, when))


# ------------------------------------------------------------------ borrarlo todo
def _files(cfg: str):
    """Todo archivo donde puede haber una copia de un proyecto: guardado, autoguardado, dañado, versiones y papelera."""
    top = os.path.join(cfg, "tattoo")
    for sub in ("proyectos", "versiones", "papelera"):
        for base, _d, names in os.walk(os.path.join(top, sub)):
            for n in names:
                if ".pftattoo" in n and not n.endswith((".tmp", ".part")):
                    yield os.path.join(base, n)


def _copies(cfg: str, d: dict) -> list[tuple[str, dict]]:
    """[(ruta, proyecto sin lo de esta persona)] de los que la tienen, también los duplicados (mismo modelo, otro proyecto)."""
    out, maps, projects = [], set(d["links"]["maps"]), set(d["links"]["projects"])
    for p in _files(cfg):
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            old = [m for m in doc.get("bodymaps") or [] if isinstance(m, dict)]
        except (OSError, ValueError, AttributeError):
            continue
        keep = [m for m in old if m.get("id") not in maps and m.get("client") != d["id"]]
        own = len(keep) != len(old) or doc.get("id") in projects
        if own and (len(keep) != len(old) or any((doc.get("client") or {}).values())):
            out.append((p, {**doc, "bodymaps": keep, "client": {"alias": "", "notes": ""}}))
    return out


def what(cfg: str, cid: str) -> dict:
    """Lo que hay de esta persona, para enseñarlo antes de borrar. `unread`: proyectos dañados que no se han podido mirar."""
    d = load(cfg, cid)
    copies = _copies(cfg, d)
    return {"body": bool(d["body"]), "tattoos": len(d["tattoos"]), "drawings": len({t["drawing"]["file"] for t in d["tattoos"] if t["drawing"]}),
            "scans": len(_scans(cfg, d)), "named_bodies": len(_bodies(cfg, d)), "copies": len(copies),
            "projects": sorted({doc.get("name") or "" for _p, doc in copies}), "unread": _unread(cfg)}


def _unread(cfg: str) -> list[str]:
    out = []
    for p in _files(cfg):
        try:
            with open(p, encoding="utf-8") as f:
                json.load(f)
        except (OSError, ValueError):
            out.append(p)
    return out


def _scans(cfg: str, d: dict) -> list[str]:
    s, out = SS.Store(cfg), []
    for sid in d["links"]["scans"]:
        try:
            s.folder(sid)
            out.append(sid)
        except ValueError:
            continue
    return out


def _bodies(cfg: str, d: dict) -> list[str]:
    from body3d import bodies as BB
    f = BB.folder(cfg)
    return [p for b in d["links"]["bodies"] for p in (os.path.join(f, b + ".json"), os.path.join(f, "quitados", b + ".json")) if os.path.isfile(p)]


def erase(cfg: str, cid: str, sure: bool = False) -> dict:
    """Para siempre y sin Papelera. Devuelve lo que se ha borrado, los proyectos cambiados (`ids`: si uno está abierto, hay que volver a leerlo)
    y lo que no se ha podido (`left`). La ficha es lo último: si algo se queda, se puede repetir."""
    if sure is not True:
        raise ClientError("Hay que confirmarlo: no se puede recuperar.")
    import flow_store as FS
    from tattoo import store as TS
    with _LOCK:
        try:
            d = load(cfg, cid)
        except ClientError:                                                                  # dañada: sin saber qué más había, al menos esto
            _shred(cfg, cid)
            return {"left": ["No se ha podido leer la ficha: mira tú los proyectos de este cliente."], "ids": []}
        r, left, ids = what(cfg, cid), [], set()
        for p, doc in _copies(cfg, d):
            try:
                for m in _maps(p, set(d["links"]["maps"]), cid):                             # el escaneo cifrado del proyecto, si lo hay
                    q = os.path.join(_project_folder(p, TS, cfg), "privado", os.path.basename(m.get("path") or ""))
                    if m.get("kind") == "scan" and m.get("path") and os.path.isfile(q):
                        _drop(q)
                when = os.path.getmtime(p)
                FS._write_json(p, doc)
                os.utime(p, (when, when))
                ids.add(doc.get("id"))
            except OSError:
                left.append(p)
        for sid in _scans(cfg, d):
            try:
                SS.Store(cfg).delete(sid)
            except ValueError as e:
                left.append(str(e))
        for p in _bodies(cfg, d):
            try:
                _drop(p)
            except OSError:
                left.append(p)
        if not left:
            _shred(cfg, cid)
        return {**r, "left": left, "ids": sorted(i for i in ids if i)}


def withdraw(cfg: str, cid: str, sure: bool = False) -> dict:
    """El cliente retira su permiso: se borra todo lo suyo, con confirmación (David, 29/12/2026)."""
    return erase(cfg, cid, sure)


def _maps(path: str, maps: set, cid: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [m for m in json.load(f).get("bodymaps") or [] if m.get("id") in maps or m.get("client") == cid]


def _project_folder(path: str, TS, cfg: str) -> str:
    d = os.path.dirname(path)
    v = os.path.normcase(os.path.join(TS.root(cfg), "versiones")) + os.sep
    return TS.project_dir(cfg, os.path.basename(d)) if os.path.normcase(d).startswith(v) else d


def _drop(path: str) -> None:
    """Se escribe encima antes de quitarlo. En un SSD eso no asegura nada por sí solo: lo que lo asegura es que iba cifrado y sin su clave."""
    if os.path.isfile(path):
        with open(path, "r+b") as f:
            f.write(os.urandom(os.path.getsize(path)))
            f.flush()
            os.fsync(f.fileno())
        os.remove(path)


def _shred(cfg: str, cid: str) -> None:
    home = _home(cfg, cid)
    _drop(os.path.join(home, KEYFILE))
    SS._gone(home)
    try:
        os.rmdir(root(cfg))                                                                  # si era el último, no queda ni la carpeta
    except OSError:
        pass
