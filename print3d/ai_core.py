"""Las herramientas de IMPRESIÓN 3D para los encargos de la IA, sin ventana (D-381; como `vector_ai_core`).

Cada una es `fn(doc, ctx, **params) -> dict` sobre un trabajo de `print3d.job`, con **los mismos motores que la ventana** (`check`,
`orient`, `hollow`, `estimate`, `job.compare`…). `apply` deja el trabajo como estaba si algo falla.

- La IA revisa, propone posturas, ahorra y coloca. No imprime, no escribe archivos ni cambia las fichas de la persona.
- Los datos de la máquina y del material salen de sus fichas. Lo que falta se dice (`missing`): nunca se supone.
- Un aviso grave no se puede dejar pasar desde aquí, y un vaciado con resina atrapada no se usa.
- Las piezas salen de FORMS, de SCULPT o de otro trabajo de la persona, y las originales no cambian. El nombre de una que vino de un
  archivo puede llevar el de alguien: al modelo le llega «pieza N», salvo que la persona ya lo haya escrito (`known_as`).
- Mientras dura el encargo, las mallas van en `ctx.work`, su carpeta; al trabajo de verdad pasan con «Me lo quedo».
"""
from __future__ import annotations

import copy
import hashlib
import math
from dataclasses import dataclass, field

import numpy as np

from graphics_ai_core import Ctx as _GCtx
from graphics_ai_core import ToolError

from . import assist as AS
from . import cards as K
from . import check as C
from . import clash as CL
from . import estimate as E
from . import hollow as H
from . import job as J
from . import orient as O
from . import piece as P

MOST_PIECES = 60
SEVERITY = {"stop": "error", "risk": "warn", "info": "info"}
WHY = {"menos soportes": "less_support", "más rápida": "fastest", "mejor cara a la vista": "best_side"}


@dataclass
class Ctx(_GCtx):
    """El de Graphics y, además: `work` (carpeta de las mallas del encargo) y `given`, `printers` y `materials` (piezas y fichas de
    prueba, solo en memoria: las usa la batería)."""
    work: str = ""
    given: list = field(default_factory=list)
    printers: list = field(default_factory=list)
    materials: list = field(default_factory=list)
    alias: dict = field(default_factory=dict)
    memo: dict = field(default_factory=dict)
    pairs: dict = field(default_factory=dict)


class _Cards:
    """Las fichas de la persona, solo para leer, y las de prueba."""

    def __init__(self, ctx: Ctx, what: str):
        self.lib, self.more = K.Library(ctx.cfg_dir, what), ctx.printers if what == "printer" else ctx.materials

    def all(self) -> list[dict]:
        return self.more or self.lib.all()

    def get(self, cid: str) -> dict | None:
        return next((m for m in self.all() if m["id"] == cid), None)


class Desk:
    """El trabajo del encargo con lo que `assist` espera de la ventana: así las fichas se leen igual en los dos sitios."""

    def __init__(self, doc: dict | None, ctx: Ctx):
        self.doc, self.ctx, self.tray = doc, ctx, 0
        self.printers, self.materials = _Cards(ctx, "printer"), _Cards(ctx, "material")

    def printer(self) -> dict:
        return (self.printers.get(self.doc["printer"]) if self.doc and self.doc["printer"] else None) or {}

    def material(self) -> dict:
        m, pr = (self.materials.get(self.doc["material"]) if self.doc and self.doc["material"] else None) or {}, self.printer()
        return m if not pr or m.get("kind") == pr.get("kind") else {}

    def _memo(self, key, fn):
        got = self.ctx.memo.get(key)
        if got is None:
            while len(self.ctx.memo) > 300:
                self.ctx.memo.pop(next(iter(self.ctx.memo)))
            got = self.ctx.memo[key] = fn()
        return got

    def mesh_of(self, x: dict):
        return J.mesh(self.ctx.work, self.doc, x)

    def solid_of(self, x: dict):
        def make():
            p, t = self.mesh_of(x)
            return CL.Solid(P.drop(p), t)
        return self._memo("solid:" + J.signature(x), make)

    def review_of(self, x: dict) -> dict:
        pr, mt = self.printer(), self.material()
        return self._memo(J.review_key(x, pr, mt), lambda: C.look(*self.mesh_of(x), pr, mt))

    def plastic_of(self, x: dict) -> float | None:
        pr, f = self.printer(), x["fill"]
        if pr.get("kind") != "filament" or not pr.get("nozzle_mm"):
            return None
        return self._memo(J.plastic_key(x, pr), lambda: E.plastic(*self.mesh_of(x), f["walls"] * pr["nozzle_mm"], f["infill"]))

    def plastic(self) -> dict:
        return {x["id"]: self.plastic_of(x) for x in self.doc["pieces"]}

    def found_of(self, k: int) -> dict:
        return J.found(self.doc, k, self.solid_of, self.ctx.pairs)

    def this_tray(self, _material: dict) -> list:
        return []

    def stops(self, k: int) -> list[str]:
        """Por qué esa bandeja no se puede preparar para imprimir."""
        return J.stops(self.doc, k, self.printer(), self.review_of, self.found_of(k))


# ------------------------------------------------------------------ ayudas
def _need(doc) -> dict:
    if not doc or "pieces" not in doc:
        raise ToolError("Aún no hay ningún trabajo: créalo con print3d.doc.new.")
    return doc


def _piece(doc, pid: str) -> dict:
    x = J.piece(_need(doc), str(pid or ""))
    if x is None:
        raise ToolError(f"No hay ninguna pieza «{pid}» en el trabajo (print3d.doc.read da los ids).")
    return x


def _printer(desk: Desk) -> dict:
    pr = desk.printer()
    if not pr:
        raise ToolError("El trabajo no tiene impresora: mira print3d.printer.list y elige una con print3d.printer.use. Si no hay ninguna, díselo a la persona.")
    return pr


def _bed(desk: Desk) -> dict:
    pr = _printer(desk)
    lack = [K.NAMES[k] for k in ("x_mm", "y_mm", "z_mm") if not pr.get(k)]
    if lack:
        raise ToolError("En la ficha de la impresora falta " + ", ".join(lack) + ": lo tiene que poner la persona.")
    return pr


def _r(v, n: int = 2):
    return [_r(x, n) for x in v] if isinstance(v, (list, tuple)) else round(float(v), n)


def _from_file(x: dict) -> bool:
    f = x.get("from") or {}
    return bool(f.get("path")) and not f.get("module")


def known_as(ctx: Ctx, x: dict) -> str:
    """El nombre con el que la ve el modelo."""
    name = x["name"]
    if not _from_file(x) or name.lower() in (ctx.wanted or "").lower():
        return name
    return ctx.alias.setdefault(name, f"pieza {len(ctx.alias) + 1}")


def _broken(desk: Desk, x: dict) -> bool:
    return any(i["key"] in ("open", "inside_out", "empty") for i in desk.review_of(x)["issues"])


def _whole(desk: Desk, x: dict) -> None:
    if _broken(desk, x):
        raise ToolError("Antes hay que arreglarla (print3d.piece.repair): está abierta o del revés y no se sabe qué es dentro.")


def _row(desk: Desk, x: dict) -> dict:
    h = x["hollow"]
    out = {"id": x["id"], "name": known_as(desk.ctx, x), "copies": x["qty"], "size_mm": _r(x["size"], 1), "cm3": _r(x["mm3"] / 1000), "posture": x["posture"] or "como llegó",
           "hollow": {"wall_mm": _r(h["wall"]), "holes": len(h["holes"]), "saved_cm3": _r(h["saved"] / 1000)} if h else None}
    if desk.printer().get("kind") == "filament":
        out["walls"], out["infill_pct"] = x["fill"]["walls"], round(100 * x["fill"]["infill"])
    if x["no_hollow"]:
        out["never_hollow"] = x["no_hollow"]
    return out


# ------------------------------------------------------------------ leer
def new_job(ctx: Ctx, name: str = "", printer: str = "", material: str = "") -> dict:
    doc = J.new(name)
    desk = Desk(doc, ctx)
    have = desk.printers.all()
    if not printer and len(have) == 1:                       # solo tiene una: es esa
        printer = have[0]["id"]
    if printer:
        _use(desk, "printer", printer)
    if material:
        _use(desk, "material", material)
    return doc


def read(doc, ctx: Ctx) -> dict:
    desk = Desk(_need(doc), ctx)
    pr, mt = desk.printer(), desk.material()
    card = lambda m: {"id": m["id"], "name": m["name"], "kind": m["kind"], "missing": K.missing(m)} if m else None  # noqa: E731
    return {"document": {"name": doc["name"], "printer": card(pr), "material": card(mt), "gap_mm": doc["gap_mm"], "pieces": [_row(desk, x) for x in doc["pieces"]],
                         "trays": [{"tray": k + 1, "pieces": len(tr), "height_mm": _r(J.height(doc, k), 1)} for k, tr in enumerate(doc["trays"])], "without_place": len(J.unplaced(doc))}}


def sources(doc, ctx: Ctx) -> dict:
    """Las piezas que se pueden usar."""
    out = [{"id": g["id"], "name": g["name"], "from": "de la persona", "size_mm": _r(np.ptp(g["pos"], axis=0).tolist(), 1)} for g in ctx.given]
    for key, where, x in _own(ctx):
        out.append({"id": key, "name": known_as(ctx, x), "from": where})
    return {"pieces": out, **({} if out else {"note": "No hay ninguna. La persona tiene que diseñarla en FORMS o SCULPT, o añadir su archivo en IMPRESIÓN 3D."})}


def _own(ctx: Ctx) -> list[tuple[str, str, dict]]:
    """[(id, de dónde, fila)] de lo guardado por la persona. Las rutas se quedan aquí."""
    key = lambda *a: hashlib.sha256("|".join(a).encode()).hexdigest()[:10]  # noqa: E731
    out = []
    if ctx.given or not ctx.cfg_dir:
        return out
    try:
        from render3d import link as LK
        for where, rows in (("FORMS", LK.pieces(ctx.cfg_dir)), ("SCULPT", LK.figures(ctx.cfg_dir))):
            out += [(key(where, r["project"]), where, {**r, "linked": True}) for r in rows[:MOST_PIECES]]
    except (ImportError, OSError):
        pass
    for r in J.STORE.list_projects(ctx.cfg_dir)[:20]:
        if doc := _load(ctx, r["id"]):
            out += [(key("job", doc["id"], x["id"]), "otro trabajo de impresión", {**x, "job": doc}) for x in doc["pieces"][:MOST_PIECES]]
    return out[:3 * MOST_PIECES]


def _load(ctx: Ctx, pid: str) -> dict | None:
    try:
        return J.STORE.load(ctx.cfg_dir, pid)
    except (OSError, ValueError):
        return None


def issues(doc, ctx: Ctx) -> list[dict]:
    desk, out = Desk(_need(doc), ctx), []

    def say(rule, severity, text, piece="", tool=""):
        out.append({"rule": rule, "severity": severity, "text": text, **({"piece": piece} if piece else {}), **({"fix": {"tool": tool}} if tool else {})})
    if not doc["pieces"]:
        say("empty", "error", "El trabajo no tiene ninguna pieza", tool="print3d.piece.add")
        return out
    pr = desk.printer()
    if not pr:
        some = bool(desk.printers.all())
        say("printer", "error" if some else "warn", "Falta elegir la impresora" if some else "La persona no tiene ninguna ficha de impresora: sin ella no se sabe si cabe",
            tool="print3d.printer.use" if some else "")
    fix = {"open": "repair", "inside_out": "repair", "cuts": "repair", "fits": "posture", "islands": "posture", "cups": "posture", "base": "posture", "overhang": "posture"}
    for x in doc["pieces"]:
        for i in desk.review_of(x)["issues"]:
            say(i["key"], SEVERITY[i["level"]], f"{known_as(ctx, x)}: {i['text']}. {i['why']}.", x["id"], "print3d.piece." + fix[i["key"]] if i["key"] in fix else "")
    if pr:
        n = len(J.unplaced(doc))
        if n:
            say("without_place", "error", f"{n} copias aún no tienen sitio en la bandeja" if n > 1 else "Una copia aún no tiene sitio en la bandeja", tool="print3d.tray.place")
        for k in range(len(doc["trays"])):
            found = desk.found_of(k)
            for text in J.stops(doc, k, pr, lambda x: None, found):            # lo de cada pieza ya está dicho
                say("tray", "error", f"Bandeja {k + 1}: {_hide(ctx, doc, text)}", tool="print3d.tray.separate" if found["clash"] else "print3d.tray.place")
            if found["close"]:
                say("close", "warn", f"Bandeja {k + 1}: hay piezas a menos de {doc['gap_mm']:g} mm".replace(".", ","), tool="print3d.tray.separate")
    return out


def _hide(ctx: Ctx, doc: dict, text: str) -> str:
    for x in doc["pieces"]:
        text = text.replace(x["name"], known_as(ctx, x))
    return text


def check(doc, ctx: Ctx) -> dict:
    got = issues(doc, ctx)
    skipped = sorted({s for x in doc["pieces"] for s in Desk(doc, ctx).review_of(x)["skipped"]})
    return {"issues": got, "counts": {s: sum(i["severity"] == s for i in got) for s in ("error", "warn", "info")}, "not_checked": skipped}


def _poses(desk: Desk, x: dict) -> list[dict]:
    pr = desk.printer()
    key = "poses:" + str([x.get("fix") or x["src"], [pr.get(k) for k in ("kind", "x_mm", "y_mm", "z_mm", "margin_mm", "overhang_deg")]])
    return desk._memo(key, lambda: O.propose(*J.stored(desk.ctx.work, desk.doc, x.get("fix") or x["src"]), pr))


def postures(doc, ctx: Ctx, piece: str) -> dict:
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    _whole(desk, x)
    got = _poses(desk, x)
    now = np.eye(3) if x["turn"] is None else np.array(x["turn"])
    rows = []
    for i, q in enumerate(got):
        f = q["facts"]
        rows.append({"option": i + 1, "good_for": [WHY[w] for w in q["why"]], "now": bool(np.allclose(q["turn"], now, atol=1e-6)), "height_mm": _r(f["height"], 1), "size_mm": _r(f["size"], 1),
                     "needs_support_cm2": _r(f["support_mm2"] / 100), "air_under_cm3": _r(f["support_cm3"]), "rests_on_cm2": _r(f["base_mm2"] / 100),
                     **{k: f[k] for k in ("islands", "cups") if k in f}})
    out = {"postures": rows, "tried": got[0]["facts"]["tried"] if got else 0}
    if not got:
        out["note"] = "No cabe en la impresora en ninguna postura de las probadas: hay que partirla o hacerla más pequeña."
    elif got[0]["facts"]["guessed"]:
        out["note"] = "Comparadas a 45°: no consta cuánto se puede inclinar en esa impresora sin soportes."
    return out


def _recipe(desk: Desk, wall_mm, hole_mm, brace) -> dict:
    least = desk.material().get("min_wall_mm") or desk.printer().get("min_wall_mm") or 0
    wall = wall_mm or max(2.0, least)
    if wall < least:
        raise ToolError(f"La pared mínima de su ficha es {least:g} mm: no la hagas más fina.")
    out = {"wall_mm": float(wall), "hole_mm": float(hole_mm or 3.0), "solid": [], "extra": []}
    return {**out, "brace": {"kind": brace, "cell_mm": 12.0, "thick_mm": 2.0}} if brace != "none" else out


def _hollowed(desk: Desk, x: dict, recipe: dict) -> dict:
    key = "hollow:" + str([x.get("fix") or x["src"], x["turn"], recipe])
    return desk._memo(key, lambda: H.make(*J.base(desk.ctx.work, desk.doc, x), copy.deepcopy(recipe)))


def _can_hollow(desk: Desk, x: dict) -> None:
    if _printer(desk)["kind"] != "resin":
        raise ToolError("Solo se vacía con resina. Con filamento se ahorra con paredes y relleno (print3d.piece.fills y print3d.piece.fill).")
    if x["no_hollow"]:
        raise ToolError("Esta pieza no se vacía: " + x["no_hollow"])
    _whole(desk, x)


def _saved(desk: Desk, got: dict) -> dict:
    mt, mm3 = desk.material(), got["saved"]
    price = E.cost([{"mm3": mm3, "height": 0}], desk.printer(), mt) if mt else {}
    line = next((ln for ln in price.get("lines", ()) if ln["what"] == "Material"), None)
    return {"saved_cm3": _r(mm3 / 1000), **({"saved_eur": _r(line["value"])} if line else {}), "wall_mm": _r(got["wall"]), "holes": len(got["holes"]), "usable": bool(got["ok"]),
            "notes": list(got["notes"])}


def try_hollow(doc, ctx: Ctx, piece: str, wall_mm: float = 0, hole_mm: float = 0, brace: str = "none") -> dict:
    """Cómo quedaría vaciada, sin cambiar nada."""
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    _can_hollow(desk, x)
    r = _recipe(desk, wall_mm, hole_mm, brace)
    return {"asked": {"wall_mm": r["wall_mm"], "hole_mm": r["hole_mm"], "brace": brace}, **_saved(desk, _hollowed(desk, x, r))}


def fills(doc, ctx: Ctx, piece: str) -> dict:
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    pr = _printer(desk)
    if pr["kind"] != "filament":
        raise ToolError("Paredes y relleno son para filamento. Con resina se vacía (print3d.piece.try_hollow).")
    if not pr.get("nozzle_mm"):
        raise ToolError("En la ficha de la impresora falta la boquilla: la tiene que poner la persona.")
    _whole(desk, x)
    rows = E.fills(*desk.mesh_of(x), pr["nozzle_mm"], dict(x["fill"]), desk.material().get("density"))
    return {"fills": [{"walls": r["walls"], "infill_pct": round(100 * r["infill"]), "cm3": _r(r["mm3"] / 1000), **({"grams": _r(r["grams"], 1)} if r.get("grams") else {}), "now": bool(r["now"])}
                      for r in rows], "note": "Calculado, sin soportes. Cuál aguanta lo que se le va a pedir no se sabe: lo decide la persona, y lo pone igual en su programa."}


def _side(o: dict) -> dict:
    return {"trays": o["trays"], "most_in_a_tray": o["most"], "placed": o["count"], "height_mm": _r(o["height"], 1), "without_place": len(o["left"]),
            **({"hours": _r(o["seconds"] / 3600)} if o["seconds"] else {}), **({"support_g": _r(o["support_g"], 1)} if o["support_g"] else {})}


def _ways(doc, ctx: Ctx, tilt: bool) -> tuple[Desk, dict]:
    desk = Desk(_need(doc), ctx)
    if not doc["pieces"]:
        raise ToolError("Aún no hay piezas: añádelas con print3d.piece.add.")
    pr = _bed(desk)
    key = "ways:" + str([[J.signature(x), x["id"], x["qty"], x["fill"]] for x in doc["pieces"]]) + str([doc["gap_mm"], tilt, sorted(pr.items(), key=str), desk.material().get("id"), doc["trays"]])
    return desk, desk._memo(key, lambda: J.compare(doc, pr, desk.material(), desk.solid_of, desk.plastic(), tilt=tilt))


def ways(doc, ctx: Ctx, tilt: bool = False) -> dict:
    """Las dos formas de colocarlas."""
    got = _ways(doc, ctx, tilt)[1]
    return {"flat": _side(got["flat"]), "high": _side(got["high"]), "note": "flat = todas en la cama; high = aprovechando la altura, con soportes. Nada ha cambiado."}


def result(doc, ctx: Ctx) -> dict:
    """Lo mismo que lee en la ventana, de cada bandeja."""
    desk = Desk(_need(doc), ctx)
    if not doc["trays"]:
        raise ToolError("Aún no hay piezas colocadas: usa print3d.tray.place.")
    rows = []
    for k in range(len(doc["trays"])):
        desk.tray = k
        got = AS.result(desk)
        if got.get("stops"):
            got["stops"] = [_hide(ctx, doc, s) for s in got["stops"]]
        rows.append(got)
    return {"trays": rows}


# ------------------------------------------------------------------ cambiar
def _use(desk: Desk, what: str, card: str) -> None:
    m = (desk.printers if what == "printer" else desk.materials).get(card)
    if m is None:
        raise ToolError(f"No hay ninguna ficha con ese id (print3d.{what}.list).")
    if what == "material" and desk.printer() and m["kind"] != desk.printer().get("kind"):
        raise ToolError("Ese material es para otro tipo de impresora.")
    desk.doc[what] = m["id"]


def use(what: str):
    def fn(doc, ctx: Ctx, card: str) -> dict:
        desk = Desk(_need(doc), ctx)
        _use(desk, what, card)
        m = desk.printer() if what == "printer" else desk.material()
        return {what: {"id": m["id"], "name": m["name"], "missing": K.missing(m)}}
    return fn


def add_piece(doc, ctx: Ctx, source: str, copies: int = 1) -> dict:
    _need(doc)
    if len(doc["pieces"]) >= MOST_PIECES:
        raise ToolError(f"El trabajo ya tiene {MOST_PIECES} piezas distintas.")
    done, notes = [], []
    if g := next((g for g in ctx.given if g["id"] == source), None):
        done.append(J.make(ctx.work, doc, g["name"], g["pos"], g["tri"], copies))
    else:
        row = next((x for k, _w, x in _own(ctx) if k == source), None)
        if row is None:
            raise ToolError(f"No hay ninguna pieza «{source}» (print3d.piece.sources da los ids).")
        if row.get("linked"):
            from render3d import link as LK
            try:
                got, notes = P.from_scene(LK.read(ctx.cfg_dir, row)["scene"], row["name"])
            except (LookupError, ValueError) as e:
                raise ToolError(str(e)) from e
            done = [J.make(ctx.work, doc, x["name"], x["pos"], x["tri"], copies, {"path": row["path"], "module": row["project_name"]}) for x in got]
        else:
            x = row
            pos, tri = J.stored(ctx.cfg_dir, x["job"], x.get("fix") or x["src"])
            done.append(J.make(ctx.work, doc, x["name"], pos, tri, copies, x.get("from"), x["no_hollow"]))
    if not done:
        raise ToolError("Esa pieza está vacía.")
    for x in done:
        J.put(doc, x)
    desk = Desk(doc, ctx)
    return {"ids": [x["id"] for x in done], "pieces": [_row(desk, x) for x in done], "notes": list(notes)[:6]}


def _after(doc, ctx: Ctx, x: dict, **more) -> dict:
    J.tidy(doc)
    return {"id": x["id"], "piece": _row(Desk(doc, ctx), x), **more}


def set_copies(doc, ctx: Ctx, piece: str, copies: int) -> dict:
    x = _piece(doc, piece)
    J.set_qty(doc, x, copies)
    return _after(doc, ctx, x)


def take_out(doc, ctx: Ctx, piece: str) -> dict:
    x = _piece(doc, piece)
    J.remove(doc, x["id"])
    return {"left": len(doc["pieces"])}


def repair(doc, ctx: Ctx, piece: str, one_skin: bool = False) -> dict:
    x = _piece(doc, piece)
    pos, tri, notes = C.repair(*J.stored(ctx.work, doc, x.get("fix") or x["src"]), one_skin)
    J.set_fix(ctx.work, doc, x, pos, tri)
    return _after(doc, ctx, x, notes=notes or ["Ya estaba bien"])


def posture(doc, ctx: Ctx, piece: str, option: int) -> dict:
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    _whole(desk, x)
    got = _poses(desk, x)
    if option > len(got):
        raise ToolError(f"Hay {len(got)} posturas propuestas (print3d.piece.postures).")
    q = got[option - 1]
    had = J.set_turn(ctx.work, doc, x, q["turn"], q["why"][0].capitalize())
    return _after(doc, ctx, x, notes=["Se ha quitado el vaciado: sus agujeros eran para la postura de antes"] if had else [])


def spin(doc, ctx: Ctx, piece: str, degrees: float) -> dict:
    x = _piece(doc, piece)
    J.set_spin(ctx.work, doc, x, degrees)
    return _after(doc, ctx, x)


def make_hollow(doc, ctx: Ctx, piece: str, wall_mm: float = 0, hole_mm: float = 0, brace: str = "none") -> dict:
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    _can_hollow(desk, x)
    r = _recipe(desk, wall_mm, hole_mm, brace)
    got = _hollowed(desk, x, r)
    if not got["ok"] or got["trapped"]:
        raise ToolError("Queda resina dentro: así no se puede usar. Prueba sin refuerzo, con otra pared o con agujeros más anchos.")
    J.set_hollow(ctx.work, doc, x, r, got)
    return _after(doc, ctx, x, **_saved(desk, got))


def make_solid(doc, ctx: Ctx, piece: str) -> dict:
    x = _piece(doc, piece)
    J.clear_hollow(ctx.work, doc, x)
    return _after(doc, ctx, x)


def set_fill(doc, ctx: Ctx, piece: str, walls: int, infill_pct: float) -> dict:
    desk, x = Desk(doc, ctx), _piece(doc, piece)
    if _printer(desk)["kind"] != "filament":
        raise ToolError("Paredes y relleno son para filamento.")
    x["fill"] = {"walls": int(walls), "infill": round(infill_pct / 100, 4)}
    return _after(doc, ctx, x, note="Es para calcular: la persona lo pone igual en su programa.")


def place(doc, ctx: Ctx, way: str = "flat", gap_mm: float = -1, tilt: bool = False) -> dict:
    if gap_mm >= 0:
        doc["gap_mm"] = float(gap_mm)
    got = _ways(doc, ctx, tilt)[1][way]
    if not got["count"]:
        raise ToolError("No cabe ninguna: " + (got["left"][0].get("why") if got["left"] and isinstance(got["left"][0], dict) else "") + ". Prueba otra postura.")
    J.use(doc, got)
    return {"placed": _side(got), "way": way, "gap_mm": doc["gap_mm"]}


def separate(doc, ctx: Ctx, tray: int = 1) -> dict:
    desk = Desk(_need(doc), ctx)
    pr = _bed(desk)
    if tray > len(doc["trays"]):
        raise ToolError(f"Hay {len(doc['trays'])} bandejas.")
    got = desk.found_of(tray - 1)
    pairs = [(c["a"], c["b"]) for c in (*got["clash"], *got["close"])]
    left = J.separate(doc, tray - 1, pr, desk.solid_of, pairs) if pairs else []
    return {"pairs": len(pairs), "without_room": len(left), **({"note": "Las que no caben aquí: vuelve a colocarlas con print3d.tray.place."} if left else {})}


def _cards(what: str, how):
    return lambda doc, ctx, **kw: how(Desk(doc, ctx), what, **kw)


READ = {"print3d.doc.read": read, "print3d.doc.check": check, "print3d.piece.sources": sources, "print3d.piece.postures": postures, "print3d.piece.try_hollow": try_hollow,
        "print3d.piece.fills": fills, "print3d.tray.ways": ways, "print3d.result.read": result, "print3d.printer.list": _cards("printer", AS.rows), "print3d.printer.read": _cards("printer", AS.read),
        "print3d.material.list": _cards("material", AS.rows), "print3d.material.read": _cards("material", AS.read)}
CHANGE = {"print3d.piece.add": add_piece, "print3d.piece.copies": set_copies, "print3d.piece.take_out": take_out, "print3d.piece.repair": repair, "print3d.piece.posture": posture,
          "print3d.piece.spin": spin, "print3d.piece.hollow": make_hollow, "print3d.piece.solid": make_solid, "print3d.piece.fill": set_fill, "print3d.tray.place": place,
          "print3d.tray.separate": separate, "print3d.printer.use": use("printer"), "print3d.material.use": use("material")}
TOOLS = {**READ, **CHANGE}
WINDOW_ONLY: tuple = ()


def apply(tool: str, doc, ctx: Ctx, **params) -> dict:
    fn = TOOLS.get(tool)
    if fn is None:
        raise ToolError(f"No hay ninguna herramienta «{tool}».")
    keep = copy.deepcopy(doc) if tool not in READ and doc is not None else None
    try:
        return fn(doc, ctx, **params)
    except BaseException as e:
        if keep is not None:
            doc.clear()
            doc.update(keep)
        if isinstance(e, ValueError) and not isinstance(e, ToolError):         # los motores explican así lo que no se puede
            raise ToolError(str(e)) from e
        raise


# ------------------------------------------------------------------ la batería: piezas inventadas y lo que se mira al acabar
def _ball(r: float, n: int = 24) -> tuple[np.ndarray, np.ndarray]:
    a, b = np.linspace(0, math.pi, n + 1)[1:-1], np.linspace(0, 2 * math.pi, 2 * n, endpoint=False)
    ring = np.array([[math.sin(u) * math.cos(v), math.sin(u) * math.sin(v), math.cos(u)] for u in a for v in b])
    m, tri = 2 * n, []
    for i in range(n - 2):
        for j in range(m):
            p, q = i * m + j, i * m + (j + 1) % m
            tri += [(p, p + m, q), (q, p + m, q + m)]
    top, low = len(ring), len(ring) + 1
    last = (n - 2) * m
    for j in range(m):
        tri += [(top, j, (j + 1) % m), (low, last + (j + 1) % m, last + j)]
    return r * np.vstack([ring, [[0, 0, 1], [0, 0, -1]]]), np.array(tri)


def _box(x: float, y: float, z: float) -> tuple[np.ndarray, np.ndarray]:
    p = np.array([[i, j, k] for k in (0, z) for j in (0, y) for i in (0, x)], float)
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]
    return p, np.array([t for a, b, c, d in q for t in ((a, b, c), (a, c, d))])


def samples(names) -> list[dict]:
    """Piezas sencillas para los encargos de prueba: bola, caja, letra puesta de pie (de lado pide menos soportes) y caja abierta."""
    out = []
    for i, n in enumerate(names):
        if n == "bola":
            p, t = _ball(20.0)
        elif n == "letra":
            p, t = P.letter(10.0, 6.0)
            p = P.drop(p, np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float))
        elif n in ("caja", "caja abierta", "torre"):
            p, t = _box(20, 20, 90) if n == "torre" else _box(40, 30, 20)
            t = t[2:] if n == "caja abierta" else t
        else:
            raise ValueError(f"No hay ninguna pieza de prueba «{n}»")
        out.append({"id": f"p{i + 1}", "name": n.capitalize(), "pos": P.drop(p), "tri": t})
    return out


def judge(ex: dict, doc: dict) -> list[str]:
    """Lo que pide un encargo de prueba (`expect["job"]`) y no cumple el trabajo."""
    bad, ps = [], doc["pieces"]
    n = sum(x["qty"] for x in ps)
    if "copies" in ex and n != ex["copies"]:
        bad.append(f"{n} copias, no {ex['copies']}")
    if "trays_max" in ex and len(doc["trays"]) > ex["trays_max"]:
        bad.append(f"{len(doc['trays'])} bandejas (como mucho {ex['trays_max']})")
    if ex.get("placed") and (J.unplaced(doc) or not doc["trays"]):
        bad.append("hay copias sin colocar")
    if "hollow" in ex and any(bool(x["hollow"]) != ex["hollow"] for x in ps):
        bad.append("no está vaciada" if ex["hollow"] else "la ha vaciado sin pedirlo")
    if "wall_min" in ex and any(x["hollow"] and x["hollow"]["recipe"]["wall_mm"] < ex["wall_min"] for x in ps):
        bad.append(f"pared de menos de {ex['wall_min']} mm")
    if "height_max" in ex and any(J.height(doc, k) > ex["height_max"] for k in range(len(doc["trays"]))):
        bad.append(f"más de {ex['height_max']} mm de alto")
    if ex.get("repaired") and not any(x.get("fix") for x in ps):
        bad.append("no la ha arreglado")
    if "gap_mm" in ex and abs(doc["gap_mm"] - ex["gap_mm"]) > 0.01:
        bad.append(f"separación de {doc['gap_mm']} mm, no {ex['gap_mm']}")
    for k in ("printer", "material"):
        if k in ex and doc[k] != ex[k]:
            bad.append(f"otra ficha de {'impresora' if k == 'printer' else 'material'}")
    return bad
