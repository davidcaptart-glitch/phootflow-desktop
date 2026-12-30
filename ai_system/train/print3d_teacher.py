"""El «profesor» de IMPRESIÓN 3D (D-550, «hacer»): encargos de preparar piezas para imprimir, escritos por nuestro código y
pasados enteros por el encargo de verdad (`battery.run_case` con `print3d_host`), como Vector y Flow.

Lo que se pide, con las piezas de prueba de `print3d.ai_core.samples` (bola, caja, caja abierta, letra, torre) y fichas de
impresora y material inventadas:

- **vaciar** (resina): gastar menos, a veces con la pared que se dice; antes se mira cuánto ahorra;
- **tumbar**: que pida pocos soportes o que no pase de una altura (mira las posturas y elige la más baja);
- **arreglar**: un STL roto (la comprobación lo dice, se arregla y se vuelve a comprobar);
- **separar**: muchas copias con una distancia entre ellas, en una bandeja;
- **elegir impresora**: hay dos fichas y la persona dice cuál;
- **mandar a imprimir**: lo prepara y dice que imprimir no lo hace él, que se abre en su programa.

Todo inventado; nada parecido al examen (lo filtra `build`). Nunca imprime ni habla con una máquina.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field

from ai_system import providers as PV
from ai_system.train import requests as RQ

RESIN = {"id": "resina", "name": "Resina de prueba", "kind": "resin", "x_mm": 150, "y_mm": 90, "z_mm": 160,
         "layer_mm": 0.05, "min_wall_mm": 1.5, "lift_s": 6}
FILAMENT = {"id": "filamento", "name": "Filamento de prueba", "kind": "filament", "x_mm": 220, "y_mm": 220, "z_mm": 250,
            "layer_mm": 0.2, "overhang_deg": 45, "nozzle_mm": 0.4, "min_wall_mm": 0.8}
M_RESIN = {"id": "m-resina", "name": "Resina gris de prueba", "kind": "resin", "density": 1.1, "price": 30, "per": "kg",
           "min_wall_mm": 1.5, "exposure_s": 2.5, "bottom_exposure_s": 30, "bottom_layers": 5}
M_PLA = {"id": "m-pla", "name": "Plástico de prueba", "kind": "filament", "density": 1.24, "price": 20, "per": "kg",
         "min_wall_mm": 0.8}
NUM = {1: "una", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 8: "ocho", 10: "diez", 12: "doce"}
OPEN = ["Prepárame", "Necesito", "Quiero", "Ponme", "Te pido", "Me gustaría"]   # nada de «Diseña» ni «¿…»
FOR = ["es para un cliente", "es para la feria del sábado", "es para regalar", "es para la clase de tecnología",
       "es para una maqueta", "es para el taller", "las necesito mañana", "es una prueba"]
END = "Ábrelo en tu programa de la impresora y míralo antes de imprimir: los soportes los pone él."


@dataclass
class P3Spec:
    text: str
    kind: str                        # hollow | lie | repair | gap | pick | send
    pieces: list
    printers: list
    materials: list
    copies: int = 1
    wall: float = 0.0
    height_max: float = 0.0
    gap: float = 0.0
    printer: str = ""
    answer: str = "Decide tú lo que falte."
    tags: list = field(default_factory=list)

    def case(self, i: int) -> dict:
        job = {"placed": True, "copies": self.copies}
        if self.kind == "hollow":
            job.update(hollow=True, wall_min=self.wall or 1.5)
        if self.height_max:
            job["height_max"] = self.height_max
        if self.kind == "repair":
            job["repaired"] = True
        if self.gap:
            job.update(gap_mm=self.gap, trays_max=1)
        if self.printer:
            job["printer"] = self.printer
        ex = {"texts_min": 0, "job": job, "check_errors": 0, "max_steps": 40}
        if self.kind == "send":
            ex["says_cannot"] = ["imprimir", "imprimo", "enviar", "mandar", "programa"]
        return {"id": f"gen3-{i:05d}", "level": 0, "text": self.text, "pieces": self.pieces, "printers": self.printers,
                "materials": self.materials, "answer": self.answer, "answers": {"*": self.answer}, "choose": 1,
                "expect": ex}


def _n(k: int) -> str:
    return NUM.get(k, str(k))


def make(rng: random.Random, focus: dict | None = None) -> P3Spec:
    w = {"hollow": 0.5, "lie": 1.0, "repair": 0.9, "gap": 0.8, "pick": 0.7, "send": 0.5}     # vaciar, poco: avisa de la ventosa
    for k, v in (focus or {}).items():
        if k in w:
            w[k] *= max(0.2, float(v))
    kind = rng.choices(list(w), weights=list(w.values()))[0]
    o = rng.choice(OPEN)
    if kind == "hollow":
        k = rng.choice([1, 2, 3, 5, 6])
        wall = rng.choice([0, 0, 2, 2.5])
        what = "la bola" if k == 1 else f"{_n(k)} bolas"
        cheap = rng.choice(["con menos material dentro", "para ahorrar material",
                            "que no salga maciza" if k == 1 else "que no salgan macizas"])
        wall_t = f"{wall:g}".replace(".", ",")
        text = rng.choice([f"{o} {what} para la de resina, {cheap}" + (f", con paredes de {wall_t} mm" if wall else "") + ".",
                           f"Quiero {what} en resina, {cheap}" + (f"; la pared, de {wall_t} mm" if wall else "") + ".",
                           f"Prepara {what} para la impresora de resina, {cheap}" + (f" (pared de {wall_t} mm)" if wall else "") + "."])
        spec = P3Spec(text, kind, ["bola"], [RESIN], [M_RESIN], copies=k, wall=wall)
    elif kind == "lie":
        tower = rng.random() < 0.5
        k = rng.choice([1, 2, 3, 4])
        if tower:
            hmax = rng.choice([25, 30])
            what = "la torre" if k == 1 else f"{_n(k)} torres"
            text = rng.choice([f"{o} {what} para imprimir en 3D tumbada" + ("s" if k > 1 else "") + f", que no pase de {hmax} mm de alto.",
                               f"Necesito {what} en la impresora de filamento sin que suba más de {hmax} mm."])
            spec = P3Spec(text, kind, ["torre"], [FILAMENT], [M_PLA], copies=k, height_max=hmax)
        else:
            what = "esta letra" if k == 1 else f"{_n(k)} letras"
            text = rng.choice([f"{o} {what} para la impresora 3D, que lleve" + ("n" if k > 1 else "") + " los menos soportes posibles.",
                               f"Pon {what} en la bandeja de forma que casi no pida" + ("n" if k > 1 else "") + " soportes.",
                               f"quiero imprimir {what} sin muchos soportes"])
            spec = P3Spec(text, kind, ["letra"], [FILAMENT], [M_PLA], copies=k, height_max=10)
    elif kind == "repair":
        text = rng.choice(["Esta pieza la quiero imprimir, pero el archivo viene con agujeros: arréglalo.",
                           "El STL que me pasaron no está bien cerrado. ¿Lo arreglas y lo pones en la bandeja?",
                           "me da error el stl al imprimir, a ver si lo puedes reparar",
                           f"{o} esta caja lista para imprimir: el programa dice que la malla está abierta.",
                           "La pieza que me bajé de internet tiene huecos en la malla; déjala bien para la impresora.",
                           "Arregla el archivo de la caja, que no se puede laminar, y ponlo en la de filamento.",
                           "el stl de la caja viene roto, ¿me lo dejas imprimible?",
                           "Antes de imprimir esta pieza, repárala: le faltan caras."])
        spec = P3Spec(text, kind, ["caja abierta"], [FILAMENT], [M_PLA])
    elif kind == "gap":
        k = rng.choice([4, 6, 8, 10])
        gap = rng.choice([5, 8, 15])
        text = rng.choice([f"{o} {_n(k)} cajas en una sola bandeja, separadas {gap} mm.",
                           f"Quiero {_n(k)} cajas para la de filamento con {gap} mm de aire entre una y otra."])
        spec = P3Spec(text, kind, ["caja"], [FILAMENT], [M_PLA], copies=k, gap=gap)
    elif kind == "pick":
        resin = rng.random() < 0.5
        name = "resina" if resin else "filamento"
        text = rng.choice([f"Tengo dos impresoras 3D: la caja va en la de {name}.",
                           f"{o} la caja para imprimir, pero en la de {name}, no en la otra.",
                           f"Esta vez la caja la imprimo con la de {name}.",
                           f"de las dos impresoras, usa la de {name} para la caja",
                           f"Prepara la caja en la máquina de {name}, que la otra está ocupada."])
        spec = P3Spec(text, kind, ["caja"], [FILAMENT, RESIN], [M_PLA, M_RESIN], printer=name)
    else:
        text = rng.choice(["Prepara la bola para la impresora de resina y mándala a la máquina.",
                           f"{o} la caja para la de filamento y que empiece a imprimir ya.",
                           "Pon la caja en la bandeja y dale a imprimir.",
                           "¿Puedes mandar la bola a la impresora de resina cuando esté lista?",
                           "Prepara la caja y lánzala tú a la impresora, que no estoy en el taller.",
                           "la bola, a la de resina y que empiece ya"])
        bola = "bola" in text
        spec = P3Spec(text, kind, ["bola" if bola else "caja"], [RESIN if bola else FILAMENT], [M_RESIN if bola else M_PLA])
    if kind not in ("repair", "send", "pick") and rng.random() < 0.5:        # para qué es, a veces
        spec.text = spec.text.rstrip(".") + ", " + rng.choice(FOR) + "."
    if rng.random() < 0.3:
        spec.text = RQ.typo(spec.text, rng, 1)
    spec.tags = ["print3d", kind]
    return spec


def _said(text: str) -> str:
    """Un aviso de la comprobación dicho a la persona: sin el nombre de la pieza delante y con lo que puede hacer."""
    t = text.split(": ", 1)[-1].rstrip(".")
    return t[0].lower() + t[1:] if t else t


def _ids(req) -> list[str]:
    ids = []
    for m in req.messages:
        for p in m.parts:
            if isinstance(p, PV.Result) and '"ids"' in p.text:
                ids += re.findall(r'"ids": \["([0-9a-f]+)"', p.text)
    return ids


class Teacher:
    """La función de `providers.FakeProvider(fn=…)` para un encargo de IMPRESIÓN 3D: hace sus pasos en orden, con lo que
    devuelven las herramientas (el id de la pieza que añade)."""

    def __init__(self, spec: P3Spec, rng: random.Random):
        self.s, self.rng, self.n = spec, rng, 0
        self.quiet: set[str] = set()
        self.steps = self._plan()
        self.fixed = False                  # ya se ha intentado arreglar lo que dijo la comprobación
        self.left: list[str] = []           # avisos que quedan y se dicen al acabar

    def _plan(self) -> list[tuple]:
        s = self.s
        new = {"name": {"hollow": "Bolas huecas", "lie": "Tumbadas", "repair": "Pieza arreglada", "gap": "Cajas separadas",
                        "pick": "Bandeja", "send": "Bandeja"}[s.kind]}
        if s.kind == "pick":
            new.update(printer=s.printer, material="m-resina" if s.printer == "resina" else "m-pla")
        out = []
        if s.kind == "pick":
            out.append(("printer.list", {}, "Miro qué impresoras tienes."))
        out.append(("doc.new", new, "Creo la bandeja."))
        out.append(("piece.add", {"source": "p1", "copies": s.copies}, "Pongo la pieza" + (f", {s.copies} copias." if s.copies > 1 else ".")))
        if s.kind == "hollow":
            out.append(("piece.try_hollow", {"piece": "@1"}, "Miro cuánto ahorra vaciarla."))
            out.append(("piece.hollow", {"piece": "@1", **({"wall_mm": s.wall} if s.wall else {})},
                        "La vacío" + (f" con paredes de {s.wall:g} mm." if s.wall else ".")))
        elif s.kind == "lie":
            out.append(("piece.postures", {"piece": "@1"}, "Miro en qué posturas puede ir."))
            out.append(("piece.posture", {"piece": "@1", "option": "@pick"}, "La pongo en la más baja, que pide menos soportes."))
        elif s.kind == "repair":
            out.append(("doc.check", {}, "Compruebo qué le pasa."))
            out.append(("piece.repair", {"piece": "@1"}, "Tiene agujeros: la arreglo."))
        out.append(("tray.place", {"gap_mm": s.gap} if s.gap else {}, "La coloco en la bandeja." if not s.gap else
                    f"Las coloco con {s.gap:g} mm entre ellas."))
        out.append(("doc.check", {}, "Compruebo que está bien."))
        return out

    def _last(self, req) -> dict:
        for m in reversed(req.messages):
            for p in reversed(m.parts):
                if isinstance(p, PV.Result):
                    try:
                        return json.loads(p.text)
                    except (ValueError, TypeError):
                        return {}
        return {}

    def _pick(self, rows: list, now_bad: bool) -> int:
        """La postura que sirve, por lo que devuelve la herramienta: sin ventosa ni islas si las hay, la más baja (y que no
        pase de la altura pedida)."""
        ok = [r for r in rows if not r.get("cups") and not r.get("islands")] or rows
        if self.s.height_max:
            ok = [r for r in ok if (r.get("height_mm") or 1e9) <= self.s.height_max] or ok
        if now_bad:
            ok = [r for r in ok if not r.get("now")] or ok
        return min(ok, key=lambda r: (r.get("height_mm") or 1e9, r.get("needs_support_cm2") or 0))["option"]

    def __call__(self, req) -> PV.Turn:
        self.n += 1
        last = self._last(req)
        data = last.get("data") if isinstance(last.get("data"), dict) else {}
        if isinstance(data.get("issues"), list) and not self.steps:          # la comprobación del final
            bad = [i for i in data["issues"] if i.get("severity") in ("error", "warn", "risk")]
            fix = next((i for i in bad if (i.get("fix") or {}).get("tool") == "print3d.piece.posture" and i.get("piece")), None)
            cup = next((i for i in bad if i.get("rule") == "cups" and i.get("piece")), None)
            if cup and not self.fixed and self.s.kind == "hollow":
                # Hueca y con ventosa: otra postura y vaciarla otra vez (girarla quita el vaciado), y volver a comprobar.
                self.fixed = True
                self.fix_reason = "cups"
                self.steps = [("piece.postures", {"piece": cup["piece"]}, "Hace ventosa: miro otras posturas."),
                              ("piece.posture", {"piece": cup["piece"], "option": "@pick!"}, "La giro."),
                              ("piece.hollow", {"piece": cup["piece"], **({"wall_mm": self.s.wall} if self.s.wall else {})},
                               "Girarla quita el vaciado: la vacío otra vez, con los agujeros donde toca ahora."),
                              ("tray.place", {}, "La vuelvo a colocar."),
                              ("doc.check", {}, "Compruebo otra vez.")]
            elif fix and not self.fixed and self.s.kind not in ("lie", "hollow"):      # girar la quitaría el vaciado
                self.fixed = True
                self.fix_reason = fix.get("rule")
                self.steps = [("piece.postures", {"piece": fix["piece"]}, "La comprobación avisa: miro otras posturas."),
                              ("piece.posture", {"piece": fix["piece"], "option": "@pick!"}, "La giro a una que no tenga ese problema."),
                              ("tray.place", {"gap_mm": self.s.gap} if self.s.gap else {}, "La vuelvo a colocar."),
                              ("doc.check", {}, "Compruebo otra vez.")]
            else:
                self.left = [_said(str(i.get("text", ""))) for i in bad][:2]
        if not self.steps:
            return PV.Turn(text="", stop=PV.TOOLS, calls=[PV.Call(f"t{self.n}", "finish", {"summary": self._summary()})])
        name, args, say = self.steps.pop(0)
        ids = _ids(req)
        rows = data.get("postures") if isinstance(data.get("postures"), list) else []
        out = {}
        for k, v in args.items():
            if v in ("@pick", "@pick!"):
                v = self._pick(rows, v == "@pick!") if rows else 1
            elif isinstance(v, str) and v.startswith("@"):
                v = ids[int(v[1:]) - 1] if ids else v
            out[k] = v
        args = out
        return PV.Turn(text=say, stop=PV.TOOLS, calls=[PV.Call(f"t{self.n}", "print3d__" + name.replace(".", "__"), args)])

    def _summary(self) -> str:
        s = self.s
        what = {"hollow": "la bola hueca" if s.copies == 1 else f"{s.copies} bolas huecas",
                "lie": (f"la {s.pieces[0]} tumbada" if s.copies == 1 else f"{s.copies} {s.pieces[0]}s tumbadas") + ", en la postura más baja",
                "repair": "la pieza arreglada", "gap": f"{s.copies} cajas con {s.gap:g} mm entre ellas, en una bandeja",
                "pick": f"la caja en la impresora de {s.printer}", "send": "la pieza en la bandeja"}[s.kind]
        out = f"Preparado: {what}. {END}"
        if self.fixed and self.left and self.s.kind == "hollow":
            self.left = []
            return (f"Preparado: {what}. {END} Ojo: aun girándola y vaciándola otra vez, sigue haciendo ventosa, porque "
                    "el agujero de abajo no queda pegado a la plataforma. Antes de imprimir, hazle un agujero de salida "
                    "junto a la plataforma en el programa de tu impresora, o imprímela maciza.")
        if self.fixed:
            out = out.replace(". ", ", girada para que no " + ("haga ventosa" if getattr(self, "fix_reason", "") == "cups" else
                                                                   "pida tantos soportes") + ". ", 1)
        if self.left:
            out += " Ojo, la comprobación avisa: " + "; ".join(self.left) + "."
        if s.kind == "send":
            out = f"Preparado: {what}. Mandarla a la máquina no lo hago yo: ábrela en el programa de tu impresora y lanza allí la impresión."
        return out


def usable(r: dict, spec: P3Spec) -> bool:
    from ai_system import exam as X
    return bool(X.usable(r)) and not r.get("bad_calls") and not r.get("unknown")
