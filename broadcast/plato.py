"""«Mi plató»: qué hay montado y qué hace cada cosa, sin Qt. Un JSON por plató en `<datos>/broadcast/platos`; `last` = el último usado, que vuelve solo.

    cams    [{id, name, dev, person, delay}]      person «» = general; delay = imágenes que se retrasa para ir a la vez que las demás
    mics    [{id, person, dev, gain, mute, level}]   gain en dB; level = lo alto que habla esa persona en su micrófono (la prueba «que hable Ana»), o None
    scenes  [{id, kind: cam|two|card, name, cams, title, sub}]
    titles  [{id, a, b}]                          rótulos: nombre y debajo
    mode    solo | offer | hand                   quién cambia de cámara
    turn    segundos entre cambios cuando no hay voces con que decidir (una persona sola con varias cámaras); 0 = no cambia
    title   el título de lo que se graba en «Una pantalla»
    host    la persona que presenta («» = nadie)

De un aparato solo se guarda su identificador del sistema y su nombre. Las claves que no se conocen se conservan."""
from __future__ import annotations

import copy
import json
import os
import uuid

SIZES = {"1080": (1920, 1080), "720": (1280, 720)}
MODES = ("solo", "offer", "hand")
RULES = {"wait": .6, "least": 2.5, "wide_every": 45.0}          # segundos: lo que espera, el plano más corto y cada cuánto respira con el general
LIMITS = {"wait": (.2, 2.0), "least": (1.0, 10.0), "wide_every": (0.0, 180.0)}
MAX_CAMS, MAX_MICS, MAX_SCENES, MAX_DELAY = 4, 4, 12, 12


def _id(k: str) -> str:
    return k + uuid.uuid4().hex[:8]


def _num(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if v == v else d


def _text(v, n: int = 80) -> str:
    return str(v or "").replace("\n", " ").strip()[:n]


def new(name: str = "Mi plató", cams=(), mics=()) -> dict:
    """`cams` y `mics` = [(aparato, nombre)]. Con varias cámaras, la primera es la general."""
    p = {"id": _id("p"), "name": name, "cams": [], "mics": [], "scenes": [], "titles": [], "mode": "solo" if len(mics) > 1 else "hand"}
    for i, (dev, n) in enumerate(cams):
        add_cam(p, dev, n, "" if i == 0 else f"Persona {i}")
    for i, (dev, _n) in enumerate(mics):
        add_mic(p, dev, f"Persona {i + 1}")
    p["scenes"] += [{"id": _id("s"), "kind": "card", "name": "Entrada", "title": "Empezamos enseguida", "sub": ""},
                    {"id": _id("s"), "kind": "card", "name": "Pausa", "title": "Volvemos ya", "sub": ""}]
    return normalize(p)


def one(dev: tuple[str, str] | None, mic: tuple[str, str] | None) -> dict:
    """«Una pantalla»: la cámara, el micrófono y a grabar."""
    p = new("Una pantalla", [dev] if dev else [], [mic] if mic else [])
    for m in p["mics"]:
        m["person"] = ""
    return normalize(dict(p, one=True, mode="hand", each=False))


def add_cam(p: dict, dev: str, name: str, person: str = "") -> dict:
    c = {"id": _id("c"), "dev": dev, "name": name, "person": person, "delay": 0}
    p["cams"].append(c)
    at = next((i for i, s in enumerate(p["scenes"]) if s["kind"] == "card"), len(p["scenes"]))
    p["scenes"].insert(at, {"id": _id("s"), "kind": "cam", "name": "", "cams": [c["id"]]})
    return c


def add_mic(p: dict, dev: str, person: str) -> dict:
    m = {"id": _id("m"), "dev": dev, "person": person, "gain": 0.0, "mute": False}
    p["mics"].append(m)
    return m


def drop(p: dict, what: str, i: str) -> None:
    """Quita una cámara (y las escenas que se quedan sin ella), un micrófono, una escena o un rótulo."""
    p[what] = [x for x in p[what] if x["id"] != i]
    if what == "cams":
        p["scenes"] = [s for s in p["scenes"] if i not in s.get("cams", ())]


def normalize(d: dict) -> dict:
    p = copy.deepcopy(d) if isinstance(d, dict) else {}
    p["id"] = _text(p.get("id"), 40) or _id("p")
    p["name"] = _text(p.get("name")) or "Mi plató"

    def rows(key, n):
        return [dict(x, id=_text(x.get("id"), 40) or _id(key[0])) for x in p.get(key) or () if isinstance(x, dict)][:n]
    p["cams"] = [dict(c, name=_text(c.get("name")) or f"Cámara {i + 1}", dev=str(c.get("dev") or ""), person=_text(c.get("person"), 40),
                      delay=int(_num(c.get("delay"), 0, 0, MAX_DELAY))) for i, c in enumerate(rows("cams", MAX_CAMS))]
    p["mics"] = [dict(m, dev=str(m.get("dev") or ""), person=_text(m.get("person"), 40), gain=_num(m.get("gain"), 0.0, -30, 30), mute=bool(m.get("mute")),
                      level=_num(m["level"], None, -90, 0) if isinstance(m.get("level"), (int, float)) else None)
                 for m in rows("mics", MAX_MICS)]
    have, out = {c["id"] for c in p["cams"]}, []
    for s in rows("scenes", MAX_SCENES):
        kind = s.get("kind")
        cams = [str(c) for c in s.get("cams") or ()]
        if kind == "card":
            s = dict(s, title=_text(s.get("title")), sub=_text(s.get("sub")))
        elif kind not in ("cam", "two") or len(cams) != (1 if kind == "cam" else 2) or not set(cams) <= have:
            continue
        out.append(dict(s, cams=cams if kind != "card" else [], name=_text(s.get("name"), 40)))
    p["scenes"] = out
    p["titles"] = [dict(t, a=_text(t.get("a"), 60), b=_text(t.get("b"), 80)) for t in rows("titles", 20)]
    p["mode"] = p.get("mode") if p.get("mode") in MODES else "hand"
    r = p.get("rules") if isinstance(p.get("rules"), dict) else {}
    p["rules"] = {k: _num(r.get(k), v, *LIMITS[k]) for k, v in RULES.items()}
    p["title"] = _text(p.get("title"))
    p["turn"] = int(_num(p.get("turn"), 0, 0, 300))
    p["host"] = p.get("host") if p.get("host") in people(p) else ""
    p["size"] = str(p.get("size")) if str(p.get("size")) in SIZES else "1080"
    p["fps"] = p.get("fps") if p.get("fps") in (25, 30) else 25
    p["each"] = p.get("each") is not False                       # cada cámara aparte
    p["soft"] = bool(p.get("soft"))
    p["simple"] = p.get("simple") is not False
    p["one"] = bool(p.get("one"))                                 # «Una pantalla»: una cámara y ya
    p["folder"] = str(p.get("folder") or "")                      # dónde se guarda; «» = Vídeos
    p["sound_delay"] = int(_num(p.get("sound_delay"), 0, 0, 500))  # ms que espera la voz a la imagen
    p["tv"] = str(p.get("tv") or "")                              # la pantalla donde se ve lo que sale
    return p


# ------------------------------------------------------------------ nombres
def cam(p: dict, i: str) -> dict | None:
    return next((c for c in p["cams"] if c["id"] == i), None)


def scene(p: dict, i: str) -> dict | None:
    return next((s for s in p["scenes"] if s["id"] == i), None)


def scene_name(p: dict, s: dict | None) -> str:
    if s is None:
        return ""
    if s["name"] or s["kind"] == "card":
        return s["name"] or s["title"] or "Cartel"
    return " y ".join((cam(p, c)["person"] or cam(p, c)["name"]) if s["kind"] == "two" else cam(p, c)["person"] or "Todos" for c in s["cams"])


def people(p: dict) -> list[str]:
    return list(dict.fromkeys(m["person"] for m in p["mics"] if m["person"]))


def for_two(p: dict, a: str, b: str) -> str:
    """La escena de esas dos personas a la vez, o «»."""
    want = {a.casefold(), b.casefold()}
    return next((s["id"] for s in p["scenes"] if s["kind"] == "two" and {cam(p, c)["person"].casefold() for c in s["cams"]} == want), "")


def for_person(p: dict, person: str) -> str:
    """La escena de esa persona sola; la de «» es la general. «» si no hay."""
    for s in p["scenes"]:
        if s["kind"] == "cam" and cam(p, s["cams"][0])["person"].casefold() == person.casefold():
            return s["id"]
    return ""


def can_auto(p: dict) -> str:
    """«» si el cambio automático puede funcionar; si no, qué falta."""
    if len(p["cams"]) < 2:
        return "Hacen falta al menos dos cámaras."
    who = people(p)
    if len(who) < 2:
        return "Hace falta un micrófono para cada persona: con uno solo no se sabe quién habla."
    if not any(for_person(p, x) for x in who):
        return "Pon en cada cámara a quién enseña, con el mismo nombre que en su micrófono."
    return ""


def bitrate(p: dict) -> tuple[int, int]:
    """(programa, cada cámara) en bits por segundo."""
    k = 1.0 if p["size"] == "1080" else .5
    return int(8e6 * k), int(10e6 * k)


def per_hour(p: dict) -> float:
    """Lo que ocupa una hora, en bytes."""
    prog, each = bitrate(p)
    return ((prog + 192e3 + (each * len(p["cams"]) if p["each"] else 0)) / 8 + 48000 * 2 * (2 + len(p["mics"]))) * 3600


# ------------------------------------------------------------------ guardar
def _dir(cfg: str) -> str:
    return os.path.join(cfg, "broadcast", "platos")


def _write(path: str, d) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(cfg: str, p: dict) -> None:
    p = normalize(p)
    _write(os.path.join(_dir(cfg), p["id"] + ".json"), p)
    _write(os.path.join(cfg, "broadcast", "ultimo.json"), {"plato": p["id"]})


def all_of(cfg: str) -> list[dict]:
    try:
        names = sorted(n for n in os.listdir(_dir(cfg)) if n.endswith(".json"))
    except OSError:
        return []
    got = [_read(os.path.join(_dir(cfg), n)) for n in names]
    return sorted((normalize(d) for d in got if isinstance(d, dict)), key=lambda p: p["name"].casefold())


def last(cfg: str) -> dict | None:
    """El último usado o, si no, cualquiera que haya."""
    every, d = all_of(cfg), _read(os.path.join(cfg, "broadcast", "ultimo.json"))
    want = d.get("plato") if isinstance(d, dict) else ""
    return next((p for p in every if p["id"] == want), every[0] if every else None)


def forget(cfg: str, i: str) -> None:
    """Quita un plató guardado (solo la ficha: lo grabado no se toca)."""
    if os.path.basename(i) == i:
        try:
            os.remove(os.path.join(_dir(cfg), i + ".json"))
        except OSError:
            pass


def away(p: dict, cams: list, mics: list) -> list[str]:
    """Lo del plató que hoy no está conectado, por su nombre. `cams` y `mics` = [(id, nombre)]."""
    a, b = {c[0] for c in cams}, {m[0] for m in mics}
    return [c["name"] for c in p["cams"] if c["dev"] not in a] + [f"Micrófono de {m['person'] or 'todos'}" for m in p["mics"] if m["dev"] not in b]


def rejoin(p: dict, cams: list, mics: list) -> int:
    """Un aparato enchufado en otro puerto cambia de identificador: si queda uno libre con el mismo nombre, y solo uno, es ese. Devuelve cuántos."""
    n = 0
    for rows, have in ((p["cams"], cams), (p["mics"], mics)):
        used = {r["dev"] for r in rows}
        for r in rows:
            if r["dev"] in {d for d, _n in have}:
                r["dev_name"] = next(x for d, x in have if d == r["dev"])
                continue
            free = [d for d, x in have if d not in used and x == r.get("dev_name")]
            if len(free) == 1:
                r["dev"] = free[0]
                used.add(free[0])
                n += 1
    return n
