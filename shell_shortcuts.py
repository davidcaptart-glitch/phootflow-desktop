"""Atajos propios a un sitio de trabajo (D-441), sin ventana: guardar «esta pantalla» y volver a ella con un botón.

No es otro sistema de vistas ni otra puerta. Un atajo es una ficha pequeña que se abre con lo que ya hay:
- a dónde: un módulo («vector») o un espacio («ws:tattoo»), por `Shell.switch`, que pregunta a `workspaces.gate`;
- su sección (`WorkspaceFrame.go`) y cómo está por dentro (`inner`: en Tattoo «2D + 3D», en Vector el modo);
- el reparto: `shell_views` (Dividida, Cuatro) y ventanas sueltas de `shell_detach`. Un espacio no cabe en un panel: ocupa la ventana;
- con qué se empieza (`start`): «stay» lo que haya, «last» lo último, «new» algo nuevo de un tipo (`choices`) o «file» un archivo, por
  `shell_open.open_in`.

Lleva y prepara: nunca cambia un trabajo hecho. «new» crea siempre un documento aparte. Si falta el módulo, la licencia, el tipo o el
archivo, `plan` lo dice y deja en lo más cercano; `run` hace lo que el plan dice y devuelve los avisos. Los fijados de espacios (`ws_pins`) y
la pantalla al abrir (`start_env`) siguen siendo suyos: aquí no se tocan.

    st = Store(cfg); sc = capture(shell, "Tatuaje 2D + 3D"); st.add(sc); run(shell, sc)

Se guardan en `%APPDATA%\\PhootFlow\\atajos_inicio.json` en su orden; un archivo dañado se aparta y no se pierde.
"""
from __future__ import annotations

import copy
import json
import os
import time
import uuid
from dataclasses import dataclass, field

import settings_link as SL
import shell_views as SV
from shell_open import ENVS, LIBRARY
from textos import claro

tr = SL.tr
FILE = "atajos_inicio.json"
STARTS = ("stay", "last", "new", "file")
MAX_ITEMS, MAX_NAME = 60, 60
UI_MODE = {"split": "split", "quad": "four"}
TATTOO_MM = (80.0, 120.0)
# dónde se pone un tatuaje nuevo: articulaciones entre las que está, a qué altura y desde dónde se mira
TATTOO_SPOTS = {
    "forearm": ("Antebrazo", "lowerarm01.L", "wrist.L", 0.4, (0.9, 0.0, 0.5)),
    "upperarm": ("Brazo", "upperarm01.L", "lowerarm01.L", 0.45, (0.9, 0.0, 0.3)),
    "calf": ("Gemelo", "lowerleg01.L", "foot.L", 0.35, (0.5, 0.0, -0.9)),
}


# ------------------------------------------------------------------ la ficha
def new_id() -> str:
    return "at" + uuid.uuid4().hex[:10]


def _is_target(t) -> bool:
    return isinstance(t, str) and (t in ENVS or t == LIBRARY or (t.startswith("ws:") and len(t) > 3))


def clean(d) -> dict | None:
    """Completo y con lo que vale; lo que no conoce se conserva. None si no dice a dónde lleva."""
    if not isinstance(d, dict) or not _is_target(d.get("target")):
        return None
    out = copy.deepcopy(d)
    t = out["target"]
    out["id"] = out["id"] if isinstance(out.get("id"), str) and out["id"] else new_id()
    out["name"] = " ".join(str(out.get("name") or "").split())[:MAX_NAME] or target_name(t)
    out["icon"] = out["icon"] if isinstance(out.get("icon"), str) and out["icon"] else t
    for k in ("section", "inner"):
        out[k] = out[k] if isinstance(out.get(k), str) else ""
    s = out.get("start") if isinstance(out.get("start"), dict) else {}
    kind = s.get("kind") if s.get("kind") in STARTS else "stay"
    val = s.get("value") if isinstance(s.get("value"), str) else ""
    out["start"] = {**s, "kind": "stay" if kind in ("new", "file") and not val else kind, "value": val}
    v = out.get("views")
    out["views"] = SV.from_dict(v) if not t.startswith("ws:") and isinstance(v, dict) and v.get("mode") in UI_MODE else None
    if out["views"]:
        for p in out["views"]["panes"]:            # los documentos los decide `start`: la vista solo dice qué módulo va en cada panel
            p.update(doc=None, readonly=False)
    out["windows"] = [{"env": w["env"], "screen": str(w.get("screen") or ""), "rect": _rect(w.get("rect")), "max": w.get("max") is True}
                      for w in out.get("windows") or [] if isinstance(w, dict) and (w.get("env") in ENVS or w.get("env") == LIBRARY)]
    return out


def _rect(r) -> list[int] | None:
    try:
        r = [int(v) for v in r]
    except (TypeError, ValueError, OverflowError):
        return None
    return r if len(r) == 4 and r[2] > 0 and r[3] > 0 else None


def target_name(t: str) -> str:
    if t == LIBRARY:
        return "Library"
    if t.startswith("ws:"):
        from workspaces import registry as R
        ws = R.get(t)
        if ws is None:
            return t[3:]
        import shell_spaces as SS
        return SS.nice_name(ws)
    from shell_welcome import MODULE_NAMES
    return MODULE_NAMES.get(t, t.capitalize())


# ------------------------------------------------------------------ guardar
class Store:
    def __init__(self, cfg: str):
        self.path = os.path.join(cfg, FILE)
        self.items: list[dict] = []
        self.note = ""
        self._extra: dict = {}
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("items"), list):
                raise ValueError("formato")
        except FileNotFoundError:
            return
        except ValueError:
            bad = os.path.splitext(self.path)[0] + time.strftime(".dañado-%Y%m%d-%H%M%S.json")
            try:
                os.replace(self.path, bad)
                self.note = tr("El archivo de tus atajos estaba dañado: se ha apartado en {p}.").format(p=bad)
            except OSError:
                pass
            return
        self._extra = {k: v for k, v in d.items() if k != "items"}
        seen = set()
        for x in map(clean, d["items"]):
            if x is not None and x["id"] not in seen:
                seen.add(x["id"])
                self.items.append(x)

    def save(self) -> None:
        from flow_store import _write_json
        _write_json(self.path, {"version": 1, **self._extra, "items": self.items}, compact=False)

    def get(self, sid: str) -> dict | None:
        return next((x for x in self.items if x["id"] == sid), None)

    def _put(self, items: list[dict]) -> None:
        old, self.items = self.items, items
        try:
            self.save()
        except OSError:
            self.items = old                       # lo que se ve es lo que hay en el disco
            raise

    def add(self, sc: dict) -> dict:
        x = clean({**sc, "id": new_id()})
        if x is None:
            raise ValueError(tr("Este atajo no dice a dónde lleva."))
        if len(self.items) >= MAX_ITEMS:
            raise ValueError(tr("Ya tienes {n} atajos: borra alguno antes.").format(n=MAX_ITEMS))
        self._put([*self.items, x])
        return x

    def update(self, sid: str, **ch) -> dict:
        x = clean({**(self.get(sid) or {}), **ch, "id": sid})
        if x is None or self.get(sid) is None:
            raise KeyError(sid)
        self._put([x if y["id"] == sid else y for y in self.items])
        return x

    def remove(self, sid: str) -> dict | None:
        """Quita el botón, no el trabajo al que lleva. Lo devuelve para poder deshacer con `insert`."""
        x = self.get(sid)
        if x is not None:
            self._put([y for y in self.items if y["id"] != sid])
        return x

    def insert(self, sc: dict, index: int) -> None:
        self._put([*self.items[:index], sc, *self.items[index:]])

    def move(self, sid: str, to: int) -> None:
        x = self.get(sid)
        if x is None:
            return
        rest = [y for y in self.items if y["id"] != sid]
        to = max(0, min(int(to), len(rest)))
        self._put([*rest[:to], x, *rest[to:]])

    def search(self, text: str) -> list[dict]:
        """Para Ctrl+K: por el nombre o por el sitio, sin tildes ni mayúsculas."""
        from shell_welcome import norm
        words = norm(text).split()
        return [x for x in self.items if all(w in norm(x["name"] + " " + target_name(x["target"]) + " " + describe(x)) for w in words)]


# ------------------------------------------------------------------ con qué se empieza
def choices(target: str, cfg: str = "") -> list[tuple[str, str, str]]:
    """Lo nuevo que se puede empezar sin preguntar nada: [(id, nombre, grupo)]. Vacío = ese sitio solo admite lo último o un archivo."""
    if target == "ws:jewelry":
        from jewelry.pages import models
        d = models()
        names = {g["id"]: g["name"] for g in d.get("groups") or [] if isinstance(g, dict) and "id" in g and "name" in g}
        return [(m["id"], m["name"], names.get(m.get("group"), "")) for m in d["models"]]
    if target == "ws:tattoo":
        return [(k, v[0], "Sobre la piel") for k, v in TATTOO_SPOTS.items()]
    if target == "graphics":
        import graphics_engine as G
        import graphics_templates  # noqa: F401  (registra las plantillas)
        return [("t:" + n, n, G.TEMPLATE_GROUP.get(n, "")) for n in G.TEMPLATES if n in G.TEMPLATE_SIZE]
    if target == "flow":
        import flow_templates as TP
        return [(t[0], t[1], t[2]) for t in TP.TEMPLATES]
    if target == "vector":
        import vector_model as VM
        return [(n, n, "Tamaño de la mesa") for n, _w, _h in VM.ARTBOARD_PRESETS]
    if target == "fashion":
        import fashion_garments as FG
        return [(g["id"], g["name"], "Prenda") for g in FG.catalog(cfg or None).values()]
    if target in ("forms", "sculpt", "render"):
        return [("blank", {"forms": "Pieza nueva", "sculpt": "Figura nueva", "render": "Escena nueva"}[target], "")]
    return []


def _start_new(shell, target: str, value: str) -> None:
    """Un documento nuevo y aparte, con las mismas funciones que los botones de cada módulo. Lo abierto se guarda antes."""
    view = _view(shell, target)
    if target == "ws:jewelry":
        from jewelry.pages import models
        view.new_project(copy.deepcopy(next(m for m in models()["models"] if m["id"] == value)["ring"]))
    elif target == "ws:tattoo":
        _new_tattoo(view, value)
    elif target == "graphics":
        view.save_now()
        view.new_from_template(value[2:])
    elif target == "flow":
        import flow_store as FS
        import flow_templates as TP
        view.save_now()
        doc = TP.create(value)
        view.load_doc(doc, FS.doc_path(view.cfg_dir, doc["id"]))
        view.save_now()
    elif target == "vector":
        import vector_model as VM
        view.save_now()
        n, w, h = next(p for p in VM.ARTBOARD_PRESETS if p[0] == value)
        doc, path = VM.new_document(w, h, "Sin título"), view._unique_path("Sin título")
        doc["name"] = os.path.splitext(os.path.basename(path))[0]
        view.set_document(doc, path)
    elif target == "fashion":
        import fashion_doc as FD
        view.save_now()
        g = view.cat[value]
        doc = FD.new_project(g["name"])
        FD.add_garment(doc, g)
        view.set_doc(doc, new=True)
    elif target == "render":
        view.new_scene()
    else:
        view.new_doc()


def _new_tattoo(view, spot: str) -> None:
    """Proyecto nuevo con un dibujo en blanco de 80 × 120 mm ya puesto en la piel: «Probar en 3D» se abre con las dos mitades."""
    import tattoo.model as TM
    import tattoo.store as TS
    import tattoo.styles as ST
    from tattoo import body as TB
    from tattoo import placement as PL
    from body3d import source as BS
    if not BS.ready():
        raise ValueError(tr("falta el cuerpo en 3D, que se descarga una vez. Pulsa «Probar en 3D» para traerlo."))
    label, a, b, k, side = TATTOO_SPOTS[spot]
    view.save_now()
    doc = TM.new_project(f"Tatuaje · {label.lower()}", ST.DEFAULT)
    m = TB.add(doc)
    body = TB.Body(m)
    p, q = body.figure.joint(a), body.figure.joint(b)
    at = body.surface.hit(p + (q - p) * k + [v * 300 for v in side], [-v for v in side])
    if at is None:
        raise ValueError(tr("No se ha encontrado la piel en ese sitio."))
    d = TM.new_vector_design(doc, TS.designs_dir(view.cfg, doc["id"]), "Dibujo", *TATTOO_MM, doc["style"],
                             palette=ST.get(view.cfg, doc["style"])["tools"]["palette"])
    PL.place(doc, m, d["id"], at)
    TS.save(view.cfg, doc)
    view._set_doc(doc)
    view.try3d.open_map(m["id"])


# ------------------------------------------------------------------ lo que se ve ahora
def _view(shell, target: str):
    if target.startswith("ws:"):
        return shell._ws_views().get(target)
    return getattr(shell, target, None)


def _frame(view):
    fr = getattr(view, "frame", None)
    return fr if hasattr(fr, "go") and hasattr(fr, "keys") else None


def _inner(target: str, view, section: str) -> str:
    if target == "ws:tattoo" and section == "body_mapping":
        return view.try3d.mode
    return str(getattr(view, "persona", "") or "") if target == "vector" else ""


def open_file(shell, target: str) -> str:
    """El archivo que hay abierto en ese sitio, para ofrecer «Este archivo». "" si no hay o aún no está guardado."""
    if not target.startswith("ws:"):
        import shell_open as SO
        ref = SO.current_ref(shell) if SO.current(shell) == target else None
        return ref if ref and os.path.isabs(ref) and os.path.isfile(ref) else ""
    view = _view(shell, target)
    try:
        if hasattr(view, "current_path"):
            return view.current_path() or ""
        doc = getattr(view, "doc", None)
        if not doc:
            return ""
        import importlib
        mod = importlib.import_module(type(view).__module__.split(".")[0] + ".store")
        fn = getattr(mod, "path_of", None) or mod.STORE.path_of
        p = fn(view.cfg, doc["id"])
        return p if os.path.isfile(p) else ""
    except (ImportError, AttributeError, KeyError, TypeError, OSError):
        return ""


def capture(shell, name: str = "") -> dict:
    """«Guardar esta pantalla como atajo»: el sitio, su sección, cómo está por dentro y el reparto. Empieza con lo último;
    la ventanita ofrece además lo nuevo (`choices`) y este archivo (`open_file`). No guarda ni cambia nada."""
    import shell_open as SO
    target = SO.current(shell)
    out = {"name": name, "target": target, "start": {"kind": "stay" if target == LIBRARY else "last"}}
    view = _view(shell, target) if target != LIBRARY else None
    fr = _frame(view)
    if fr is not None:
        sec = fr.current()
        out["section"] = sec if sec in fr.keys() else ""       # las prestadas y ocultas no son un sitio al que volver
        out["inner"] = _inner(target, view, sec)
    elif view is not None:
        out["inner"] = _inner(target, view, "")
    panes = getattr(shell, "panes", None)
    if panes is not None and panes.active() and not target.startswith("ws:"):
        out["views"] = SV.to_dict(panes.host.state)
    det = getattr(shell, "detach", None)
    if det is not None and getattr(det, "wins", None):
        import shell_windows as SWN
        det.save()
        out["windows"] = [SWN.get(det.state, w.wid) for w in det.wins.values()]
    return clean(out)


# ------------------------------------------------------------------ qué va a pasar
@dataclass
class Plan:
    ok: bool                       # lleva a donde dice el atajo
    target: str                    # a dónde lleva de verdad ("" = se queda en la pantalla de inicio)
    start: dict = field(default_factory=lambda: {"kind": "stay", "value": ""})
    section: str = ""
    inner: str = ""
    views: dict | None = None
    windows: list = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _access(target: str, ent) -> tuple[bool, str]:
    if target == LIBRARY:
        return True, ""
    from workspaces import gate as WG
    if ent is None:
        if target.startswith("ws:"):
            from workspaces import registry as R
            ws = R.get(target)
            return (True, "") if ws is not None and ws.functional else (False, tr("Ese espacio ya no está en PhootFlow."))
        return True, ""
    a = WG.target_access(target, ent)
    return a.ok, a.message


def plan(sc: dict, ent=None, cfg: str = "", screens=None) -> Plan:
    """Lo que haría el atajo hoy, sin tocar nada: vale también para pintar el botón con su candado y decir por qué. `screens` = ids de
    las pantallas conectadas."""
    sc = clean(sc)
    if sc is None:
        return Plan(False, "", notes=[tr("Este atajo no dice a dónde lleva.")])
    t = sc["target"]
    ok, why = _access(t, ent)
    if not ok:
        near = ""
        if t.startswith("ws:"):
            from workspaces import registry as R
            ws = R.get(t)
            near = next((e for e in (ws.requires if ws is not None else ()) if _access(e, ent)[0]), "")
        tail = tr("Te llevo a {m}, que es con lo que trabaja.").format(m=target_name(near)) if near else tr("Te quedas en la pantalla de inicio.")
        return Plan(False, near, notes=[f"{why} {tail}".strip()])
    p = Plan(True, t, dict(sc["start"]), sc["section"], sc["inner"])
    if p.start["kind"] == "file" and not os.path.exists(p.start["value"]):
        p.notes.append(tr("No encuentro «{f}»: se ha movido o borrado. Te dejo en {m}.").format(
            f=os.path.basename(p.start["value"]), m=target_name(t)))
        p.start = {"kind": "last", "value": ""}
    elif p.start["kind"] == "new" and p.start["value"] not in {c[0] for c in choices(t, cfg)}:
        p.notes.append(tr("Lo que abría este atajo ya no existe en {m}. Te dejo allí sin empezar nada.").format(m=target_name(t)))
        p.start = {"kind": "stay", "value": ""}
    if sc["views"]:
        v = copy.deepcopy(sc["views"])
        for q in v["panes"]:
            good, why = _access(q["env"], ent)
            if not good:
                p.notes.append(tr("{why} Su panel queda vacío.").format(why=why))
        p.views = v
    for w in sc["windows"]:
        good, why = _access(w["env"], ent)
        if not good:
            p.notes.append(tr("{why} Su ventana no se abre.").format(why=why))
            continue
        w = dict(w)
        if screens is not None and w["screen"] and w["screen"] not in screens:
            p.notes.append(tr("La pantalla donde estaba {m} no está conectada: se abre en las que hay.").format(m=target_name(w["env"])))
            w.update(screen="", rect=None, max=False)
        p.windows.append(w)
    return p


def describe(sc: dict) -> str:
    """«Una ventana · algo nuevo», para la línea pequeña del botón."""
    v, w = sc.get("views"), len(sc.get("windows") or [])
    bits = [{"both": "Dibujo y 3D a la vez", "3d": "Solo el 3D"}.get(sc.get("inner"), "")] if sc["target"] == "ws:tattoo" else []
    if v:
        bits.append(" + ".join(target_name(p["env"]) for p in v["panes"]))
    if w:
        bits.append("1 ventana suelta" if w == 1 else f"{w} ventanas sueltas")
    s = sc["start"]
    bits.append({"last": "lo último", "file": os.path.basename(s["value"])}.get(s["kind"], ""))
    if s["kind"] == "new":
        try:
            bits.append("nuevo: " + next(n for i, n, _g in choices(sc["target"]) if i == s["value"]))
        except (StopIteration, ImportError, OSError, ValueError):
            bits.append("algo nuevo")
    return " · ".join(b for b in bits if b)


# ------------------------------------------------------------------ ir
@dataclass
class Result:
    ok: bool                       # se llegó a donde dice el atajo, entero
    target: str
    notes: list[str]


def run(shell, sc: dict) -> Result:
    """Abre el atajo. Nunca lanza por algo que falte: lo dice en `notes`."""
    det = getattr(shell, "detach", None)
    screens = None
    if det is not None and (sc.get("windows") or []):
        import shell_detach as SD
        screens = {s.id for s in SD.screens()[0]}
    ent = shell._entitlements() if hasattr(shell, "_entitlements") else None
    p = plan(sc, ent, getattr(shell, "cfg_dir", "") or _cfg(shell), screens)
    if not p.target:
        return Result(False, "", p.notes)
    if not _go(shell, p.target):
        return Result(False, "", p.notes or [tr("No se ha podido abrir {m}.").format(m=target_name(p.target))])
    ok = p.ok and not p.notes
    for step, text in ((_layout, tr("No se ha podido repartir la pantalla")), (_begin, tr("No se ha podido empezar")),
                       (_place, tr("No se ha podido abrir su sección"))):
        try:
            step(shell, p)
        except Exception as e:  # noqa: BLE001  (un paso que falla no quita los demás: ya estás en el sitio)
            p.notes.append(f"{text}: {claro(e)}")
            ok = False
    return Result(ok and not p.notes, p.target, p.notes)


def _cfg(shell) -> str:
    from shell_welcome_host import _cfg as cfg
    return cfg(shell)


def _go(shell, target: str) -> bool:
    if target == LIBRARY:
        import shell_wiring as SW
        return bool(SW.show_library(shell))
    return bool(shell.switch(target))


def _layout(shell, p: Plan) -> None:
    det, panes = getattr(shell, "detach", None), getattr(shell, "panes", None)
    if det is not None:
        import shell_windows as SWN
        for w in p.windows:
            if w["env"] == p.target:
                continue
            win = det.wins.get(w["env"]) or det.detach(w["env"], w["screen"] or None)
            if win is not None and w["rect"] and w["screen"]:
                import shell_detach as SD
                det.state = SWN.set_geometry(det.state, win.wid, w["screen"], w["rect"], w["max"])
                win.showNormal()
                det._place(win, SWN.get(det.state, win.wid), SD.screens()[0])
        if p.windows:
            det.save()
            _go(shell, p.target)
    if panes is None or p.target.startswith("ws:") or p.target == LIBRARY:
        return
    if p.views:
        for q in p.views["panes"]:
            if det is not None and q["env"] in det.wins and q["env"] not in {w["env"] for w in p.windows}:
                det.take_back(q["env"])            # estaba en una ventana suelta: el atajo lo quiere en su panel
        panes.host.state = p.views
        panes.set_mode(UI_MODE[p.views["mode"]])
        i = next((k for k, q in enumerate(p.views["panes"]) if q["env"] == p.target), None)
        if i is not None:
            panes.host.activate(i)
    elif panes.active():
        panes.set_mode("one")


def _begin(shell, p: Plan) -> None:
    kind, val = p.start["kind"], p.start["value"]
    if kind == "new":
        _start_new(shell, p.target, val)
        return
    if kind == "last":
        val = _last(shell, p.target)
    if kind in ("last", "file") and val:
        import shell_open as SO
        if not SO.open_in(shell, p.target, val):
            p.notes.append(tr("No se ha podido abrir «{f}».").format(f=os.path.basename(val)))


def _last(shell, target: str) -> str:
    """Lo último de ese sitio; "" si ya hay algo abierto (se deja como está) o si no hay nada."""
    if target == LIBRARY or open_file(shell, target):
        return ""
    if target.startswith("ws:") and getattr(_view(shell, target), "doc", None):
        return ""
    from shell_welcome_host import _recents
    r = next((r for r in _recents(shell) if r.icon == target and r.kind != "order" and r.path and os.path.exists(r.path)), None)
    return r.path if r is not None else ""


def _place(shell, p: Plan) -> None:
    if p.target == LIBRARY:
        return
    view = _view(shell, p.target)
    fr = _frame(view)
    if p.section and fr is not None:
        fr.go(p.section) if p.section in fr.keys() else None
        if fr.current() != p.section:
            if p.notes:                             # ya se ha dicho qué falta: esto es lo mismo otra vez
                return
            p.notes.append(tr("Esa sección de {m} aún no se puede abrir: falta un trabajo abierto.").format(m=target_name(p.target)))
            return
    if not p.inner:
        return
    if p.target == "ws:tattoo":
        if view.try3d.placed() is None and p.inner != "3d":
            p.notes.append(tr("Este proyecto aún no tiene un dibujo puesto en la piel: elige uno para verlos a la vez."))
        elif p.inner in ("2d", "both", "3d"):
            view.try3d.set_mode(p.inner)
    elif p.target == "vector":
        view.set_persona(p.inner)
