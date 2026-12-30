"""El «profesor» de VECTOR (E1 de D-381): encargos de dibujo vectorial enteros, escritos por nuestro código.

Sigue los pasos de `small.VECTOR_STAGES` (ficha, ideas, la mesa a la medida, componer) con lo que devuelven las
herramientas de verdad:

- **logo**: un motivo de `vector.pieces` y el nombre debajo, en px;
- **sello**: un aro, el nombre en círculo arriba y una frase abajo (`vector.add.text_circle` con `bottom`);
- **icono**: una o dos piezas a 512 o 1024 px, sin texto;
- **tatuaje de línea**: en mm, sin fondo, solo trazo (`fill` none) de 0,5 mm o más;
- **dibujo para estampar**: en mm, sin fondo, piezas y a veces un nombre;
- **mandala**: un centro, una pieza encima y `vector.el.radial_repeat` alrededor del centro, con un aro;
- **insignia**: una estrella o un polígono (`vector.add.polygon`) con el nombre debajo;
- **vinilo de corte**: en mm, sin fondo, de un solo color, dos piezas unidas en un solo trazado (`vector.el.combine`).

En parte de los encargos (`slip`) se equivoca una vez a propósito y sale del error leyendo lo que le devuelven: una
pieza que no existe (la lista de las que hay viene en el error), una línea demasiado fina para tatuar (el aviso de la
comprobación) o un texto fuera de la mesa (el arreglo viene en el aviso). Esas llamadas van en `quiet`: el cuaderno
no las enseña, solo cómo se sale de ellas. Todo inventado; nada parecido al examen (lo filtra `build`).
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field

from ai_system import providers as PV
from ai_system.train import requests as RQ

SLIP = 0.3
INK = "#1B1B1B"

# negocio → (motivo, color); nombres inventados de las listas de requests
LOGOS = [("floristería", "flower", "#C2185B"), ("heladería", "drop", "#26A69A"), ("frutería", "leaf", "#43A047"),
         ("escuela de yoga", "sun", "#F9A825"), ("tienda de regalos", "ribbon", "#E53935"),
         ("gimnasio", "bolt", "#FB8C00"), ("estudio de diseño", "star", "#5E35B1"), ("guardería", "cloud", "#42A5F5"),
         ("taller de cerámica", "ring", "#8D6E63"), ("refugio de animales", "paw", "#6D4C41"),
         ("agencia de viajes", "arrow", "#1E88E5"), ("academia de baile", "spiral", "#AD1457")]
LOGO_ASK = ["{o} un logo para mi {x} {n}, con {m}.", "{o} el logotipo de la {x} {n}: que lleve {m}.",
            "Logo vectorial para un{a} {x} que se llama {n}, con {m}."]
MOTIF = {"flower": "una flor", "drop": "una gota", "leaf": "una hoja", "sun": "un sol", "ribbon": "un lazo",
         "bolt": "un rayo", "star": "una estrella", "cloud": "una nube", "ring": "un aro", "paw": "una pata",
         "arrow": "una flecha", "spiral": "una espiral", "moon": "una luna", "heart": "un corazón",
         "crown": "una corona", "gem": "una piedra preciosa", "mountains": "unas montañas", "wave": "una ola",
         "rose": "una rosa", "cat": "un gato", "laurel": "unas ramas de laurel", "drop2": ""}
SEALS = [("panadería", "Horno {n}", "desde {y}"), ("librería", "Libros {n}", "fundada en {y}"),
         ("bodega", "Bodegas {n}", "cosecha {y}"), ("barbería", "Barbería {n}", "est. {y}")]
ICONS = [(("moon", "star"), "de una luna con una estrella"), (("cloud",), "de una nube"), (("gem",), "de un diamante"),
         (("leaf",), "de una hoja"), (("paw",), "de una huella de perro"), (("sun", "cloud"), "de un sol tras una nube"),
         (("drop",), "de una gota de agua"), (("crown",), "de una corona"), (("arrow",), "de una flecha")]
TATTOOS = [("rose", "una rosa de líneas"), ("spiral", "una espiral"), ("wave", "una ola de líneas"),
           ("heart", "un corazón solo de contorno"), ("star", "una estrella de contorno"), ("paw", "una huella"),
           ("leaf", "una hoja de contorno"), ("crown", "una corona de líneas")]
PLACES = ["la muñeca", "el tobillo", "la clavícula", "la espalda", "el gemelo", "las costillas"]
TEES = [(("mountains", "sun"), "unas montañas al amanecer"), (("star",), "una estrella"),
        (("heart",), "un corazón"), (("wave", "sun"), "una ola con el sol"), (("crown",), "una corona"),
        (("bolt",), "un rayo")]
TEE_FOR = ["el equipo de baloncesto {n}", "la peña {n}", "la despedida de {a}", "el coro {n}", "la carrera de {n}"]
BAD_PIECES = ["ancla", "trébol", "espiga", "pez"]
DOC_NAME = {"logo": "Logo", "seal": "Sello", "icon": "Icono", "tattoo": "Tatuaje", "tee": "Estampado", "mandala": "Mandala",
            "badge": "Insignia", "vinyl": "Vinilo"}
MANDALA = [("leaf", "hojas"), ("drop", "gotas"), ("heart", "corazones"), ("star", "estrellas")]
MANDALA_FOR = ["una pared del salón", "la portada de una libreta", "un azulejo", "una camiseta", "un cuadro"]
BADGES = [("el club de senderismo", 5, 0.5), ("el equipo de petanca", 6, 0.55), ("la escuela de música", 8, 0.7),
          ("el grupo de scouts", 5, 0.45), ("la liga de dardos", 6, 0)]
VINYL = [(("sun", "cloud"), "un sol con una nube"), (("moon", "star"), "una luna con una estrella"),
         (("mountains", "sun"), "unas montañas con el sol"), (("heart", "star"), "un corazón con una estrella")]
VINYL_FOR = ["el cristal del coche", "la puerta de la tienda", "un portátil", "la nevera", "el casco de la moto"]


@dataclass
class VectorSpec:
    text: str
    answer: str
    kind: str                       # logo | seal | icon | tattoo | tee | mandala | badge | vinyl
    unit: str = "px"
    w: float = 1000
    h: float = 1000
    background: str = "#FFFFFF"
    pieces: tuple = ()
    color: str = INK
    texts: list = field(default_factory=list)   # [(texto, papel)] papel = name | top | bottom
    slip: str = ""                  # "" | piece | thin | outside
    count: int = 0                  # copias del mandala / lados de la insignia
    star: float = 0.0
    tags: list = field(default_factory=list)

    def case(self, i: int) -> dict:
        ex = {"check_errors": 0, "max_steps": 30, "unit": self.unit, "shapes_min": 1}
        if self.texts:
            ex["texts_contain"] = [self.texts[0][0][:20]]
        else:
            ex["texts_min"] = 0
        if self.kind in ("icon", "tattoo", "mandala", "vinyl"):
            ex["box"] = [self.w, self.h]
        if self.kind == "tattoo":
            ex["line_art"] = True
        if self.kind in ("tattoo", "tee", "vinyl"):
            ex["background"] = "none"
        return {"id": f"genv-{i:05d}", "level": 0, "text": self.text, "answer": self.answer,
                "answers": {"*": self.answer}, "choose": 1, "expect": ex}


def make(rng: random.Random, focus: dict | None = None) -> VectorSpec:
    w = {"logo": 1.0, "seal": 0.5, "icon": 0.8, "tattoo": 1.0, "tee": 0.8, "mandala": 0.9, "badge": 0.7, "vinyl": 0.8}
    for k, v in (focus or {}).items():
        if k in w:
            w[k] *= max(0.2, float(v))
    kind = rng.choices(list(w), weights=list(w.values()))[0]
    o = rng.choice(RQ.OPEN)
    n = rng.choice(RQ.PLACES)
    a = rng.choice(RQ.PEOPLE)
    answer = rng.choice([s[0] + "." for s in RQ.STYLES])
    if kind == "logo":
        x, motif, color = rng.choice(LOGOS)
        art = "a" if x.split()[0].endswith("a") else ""
        text = rng.choice(LOGO_ASK).format(o=o, x=x, n=n, m=MOTIF[motif], a=art)
        spec = VectorSpec(text=RQ.typo(text, rng, rng.choice([0, 0, 1])), answer=answer, kind="logo",
                          pieces=(motif,), color=color, texts=[(n, "name")])
    elif kind == "seal":
        x, top, bottom = rng.choice(SEALS)
        y = rng.randint(1950, 2015)
        top, bottom = top.format(n=n), bottom.format(y=y)
        text = f"{o} un sello redondo para la {x} {top.split()[-1]}: «{top}» arriba y «{bottom}» abajo."
        spec = VectorSpec(text=text, answer=answer, kind="seal", pieces=(rng.choice(["star", "gem", "leaf", "crown"]),),
                          color=rng.choice(["#3E2723", "#1A237E", "#263238"]),
                          texts=[(top, "top"), (bottom, "bottom")])
    elif kind == "icon":
        pieces, what = rng.choice(ICONS)
        side = rng.choice([512, 1024])
        text = f"{o} un icono {what}, de {side} px, para una app."
        spec = VectorSpec(text=text, answer=answer, kind="icon", w=side, h=side, pieces=pieces,
                          color=rng.choice(["#1E88E5", "#F9A825", "#43A047", "#8E24AA"]))
    elif kind == "tattoo":
        piece, what = rng.choice(TATTOOS)
        cm = rng.choice([4, 6, 7, 9, 12])
        text = f"{o} un tatuaje de {what}, línea fina, para {rng.choice(PLACES)}, de {cm} cm."
        spec = VectorSpec(text=RQ.typo(text, rng, rng.choice([0, 1])), answer="Línea fina y limpia.", kind="tattoo",
                          unit="mm", w=cm * 10, h=cm * 10, background="none", pieces=(piece,), color=INK)
    elif kind == "mandala":
        piece, many = rng.choice(MANDALA)
        k = rng.choice([6, 8, 10, 12])
        kw = {6: "seis", 8: "ocho", 10: "diez", 12: "doce"}[k]           # con letras: una cifra suelta sería un dato que escribir
        cm = rng.choice([20, 25, 30])
        where = rng.choice(MANDALA_FOR)
        text = rng.choice([f"{o} un mandala de {kw} {many} alrededor de un círculo, para {where}, de {cm} cm.",
                           f"Quiero un mandala sencillo con {kw} {many} repetidas en círculo ({cm} cm, para {where}).",
                           f"un mandala de {many} alrededor del centro, {kw} en total, de {cm} cm"])
        spec = VectorSpec(text=RQ.typo(text, rng, rng.choice([0, 1])), answer=answer, kind="mandala", unit="mm",
                          w=cm * 10, h=cm * 10, background="none", pieces=(piece,), count=k,
                          color=rng.choice(["#5E35B1", "#00897B", "#C2185B", "#3949AB"]))
    elif kind == "badge":
        club, sides, star = rng.choice(BADGES)
        name = f"{club.split()[1].capitalize()} {n}"
        shape = "estrella" if star else f"forma de {'hexágono' if sides == 6 else 'polígono'}"
        text = rng.choice([f"{o} una insignia con {shape} para {club} {n}, con el nombre debajo.",
                           f"Insignia para {club} {n}: {shape} y el nombre."])
        spec = VectorSpec(text=text, answer=answer, kind="badge", count=sides, star=star,
                          color=rng.choice(["#2E7D32", "#1565C0", "#AD1457", "#EF6C00"]), texts=[(name, "name")])
    elif kind == "vinyl":
        pieces, what = rng.choice(VINYL)
        cm = rng.choice([8, 10, 12, 15])
        where = rng.choice(VINYL_FOR)
        text = rng.choice([f"{o} una pegatina de vinilo de corte de un solo color con {what}, de {cm} cm, para {where}.",
                           f"Voy a cortar en vinilo {what} para {where}; que sea una sola pieza de {cm} cm."])
        spec = VectorSpec(text=text, answer=answer, kind="vinyl", unit="mm", w=cm * 10, h=cm * 10, background="none",
                          pieces=pieces, color="#111111")
    else:
        pieces, what = rng.choice(TEES)
        team = rng.choice(TEE_FOR).format(n=n, a=a)
        name = team.split(" ", 1)[1][0].upper() + team.split(" ", 1)[1][1:] if rng.random() < 0.6 else ""
        cm = rng.choice([20, 24, 28, 30])
        verb = rng.choice(["hazme", "prepárame", "dibújame", "necesito"])
        text = rng.choice([f"Vamos a estampar las camisetas de {team}: {verb} el dibujo, {what}, que mida {cm} cm",
                           f"Para las camisetas de {team}, {verb} {what} en vector, {cm} cm de ancho",
                           f"{o} el estampado de las camisetas de {team} ({what}, {cm} cm)"]) + \
            (", con el nombre." if name else ".")
        spec = VectorSpec(text=text, answer=answer, kind="tee", unit="mm", w=cm * 10, h=round(cm * 10 * 1.1),
                          background="none", pieces=pieces, color=rng.choice(["#E53935", "#1E88E5", "#212121"]),
                          texts=[(name, "name")] if name else [])
    spec.text = _sentence(spec.text)
    spec.tags = [kind]
    if rng.random() < SLIP * max(0.5, float((focus or {}).get("slip", 1.0))):
        options = ["piece", "outside"] + (["thin"] if spec.kind == "tattoo" else [])
        if spec.kind in ("seal", "mandala", "badge", "vinyl"):
            options = ["outside"] if spec.kind in ("seal", "badge") else ["piece"]
        spec.slip = rng.choice(options)
        spec.tags.append("slip")
    return spec


def _sentence(text: str) -> str:
    """«de el» → «del», y una pregunta que empieza por «¿» acaba en «?»."""
    text = text.replace(" de el ", " del ")
    if text.startswith("¿") and not text.rstrip().endswith("?"):
        text = text.rstrip().rstrip(".:") + "?"
    return text


def _results(req) -> list[dict]:
    out = []
    for p in (req.messages[-1].parts if req.messages else ()):
        if isinstance(p, PV.Result):
            try:
                out.append(json.loads(p.text))
            except (ValueError, TypeError):
                out.append({})
    return out


class Teacher:
    """La función de `providers.FakeProvider(fn=…)` para un encargo de VECTOR."""

    def __init__(self, spec: VectorSpec, rng: random.Random):
        self.s, self.rng = spec, rng
        self.n = 0
        self.created = False
        self.todo: list[tuple] = []
        self.quiet: set[str] = set()
        self.slipped = False
        self.checks = 0
        self.pending_fix: dict | None = None
        self.lines: list[str] = []          # ids de lo que es línea (tatuaje)
        self.made: list[str] = []           # ids de lo añadido, en orden

    def call(self, tool: str, say: str = "", **args) -> PV.Turn:
        self.n += 1
        return PV.Turn(text=say, stop=PV.TOOLS, calls=[PV.Call(f"t{self.n}", tool, args)])

    def _quiet(self, turn: PV.Turn) -> PV.Turn:
        self.quiet.update(c.id for c in turn.calls)
        return turn

    def __call__(self, req) -> PV.Turn:
        names = {t.name for t in req.tools}
        res = _results(req)
        last = res[-1] if res else {}
        if "brief" in names:
            return self._brief()
        if "propose_ideas" in names:
            return self.call("propose_ideas", "Te propongo estas ideas.", ideas=RQ.ideas(self.rng))
        if "vector__doc__new" in names and not self.created:
            return self._start()
        return self._fill(last)

    def _brief(self) -> PV.Turn:
        s = self.s
        size = f"{s.w:g} × {s.h:g} {s.unit}"
        facts = [{"key": "what", "label": "Qué", "value": s.text[:90], "source": "said"},
                 {"key": "size", "label": "Medida", "value": size,
                  "source": "said" if s.kind in ("icon", "tattoo", "tee") else "guess"}]
        if s.background == "none":
            facts.append({"key": "bg", "label": "Fondo", "value": "sin fondo (va sobre la piel o la prenda)",
                          "source": "guess"})
        if s.texts:
            facts.append({"key": "texts", "label": "Textos", "value": " / ".join(t for t, _ in s.texts),
                          "source": "said"})
        return self.call("brief", "", facts=facts)

    def _start(self) -> PV.Turn:
        s = self.s
        self.created = True
        self._plan()
        why = {"px": "en px, para pantalla", "mm": "en mm, para imprimir"}[s.unit]
        return self.call("vector__doc__new", f"Creo la mesa de {s.w:g} × {s.h:g} {s.unit} ({why}).", width=s.w,
                         height=s.h, unit=s.unit, background=s.background, name=(s.texts[0][0] if s.texts else
                                                                                   DOC_NAME.get(s.kind, "Dibujo"))[:60])

    def _plan(self) -> None:
        """Lo que se va a poner, en la unidad del dibujo, desde arriba a la izquierda de la mesa."""
        s = self.s
        w, h = s.w, s.h
        m = min(w, h)
        r = lambda v: round(v, 1)                                          # noqa: E731
        line = s.kind == "tattoo"
        stroke_w = r(max(0.6, m * 0.012)) if s.unit == "mm" else r(m * 0.012)
        style = ({"fill": "none", "stroke": INK, "stroke_w": stroke_w} if line else {"fill": s.color})
        if s.kind == "seal":
            self.todo.append(("vector__add__ellipse", {"cx": r(w / 2), "cy": r(h / 2), "rx": r(m * 0.44),
                                                       "fill": "none", "stroke": s.color, "stroke_w": r(m * 0.025)},
                              "El aro del sello."))
            self.todo.append(("vector__add__ellipse", {"cx": r(w / 2), "cy": r(h / 2), "rx": r(m * 0.30),
                                                       "fill": "none", "stroke": s.color, "stroke_w": r(m * 0.01)},
                              "Un aro fino por dentro."))
            for t, role in s.texts:
                self.todo.append(("vector__add__text_circle", {"text": t, "cx": r(w / 2), "cy": r(h / 2),
                                                               "r": r(m * 0.37), "size": r(m * 0.07),
                                                               "fill": s.color, "bottom": role == "bottom"},
                                  f"«{t}» {'abajo' if role == 'bottom' else 'arriba'}, siguiendo el aro."))
            for p in s.pieces:
                self.todo.append(("vector__add__piece", {"piece": p, "cx": r(w / 2), "cy": r(h / 2),
                                                         "size": r(m * 0.3), "fill": s.color},
                                  f"En el centro, {MOTIF.get(p, 'la pieza')}."))
            return
        if s.kind == "mandala":
            c = r(w / 2)
            self.todo.append(("vector__add__ellipse", {"cx": c, "cy": c, "rx": r(m * 0.08), "fill": s.color}, "El centro."))
            self.todo.append(("vector__add__piece", {"piece": s.pieces[0], "cx": c, "cy": r(h / 2 - m * 0.22),
                                                     "size": r(m * 0.2), "fill": s.color}, f"Una de las piezas, encima del centro."))
            self.todo.append(("vector__el__radial_repeat", {"ids": "@prev", "count": s.count, "cx": c, "cy": c},
                              f"La repito {s.count} veces alrededor del centro."))
            self.todo.append(("vector__add__ellipse", {"cx": c, "cy": c, "rx": r(m * 0.44), "fill": "none", "stroke": s.color,
                                                       "stroke_w": r(max(1.0, m * 0.008))}, "Un aro que lo cierra."))
            return
        if s.kind == "badge":
            self.todo.append(("vector__add__polygon", {"cx": r(w / 2), "cy": r(h * 0.42), "r": r(m * 0.32), "sides": s.count,
                                                       "star": s.star, "fill": s.color, "angle": 0 if s.star else 90 / s.count},
                              "La forma de la insignia."))
            for t, _role in s.texts:
                self.todo.append(("vector__add__text", {"text": t, "x": r(w / 2), "y": r(h * 0.88), "size": r(m * 0.09),
                                                        "align": "center", "weight": 700, "fill": s.color},
                                  f"El nombre, «{t}», debajo."))
            return
        if s.kind == "vinyl":
            a, b = s.pieces
            self.todo.append(("vector__add__piece", {"piece": a, "cx": r(w * 0.45), "cy": r(h * 0.55), "size": r(m * 0.6),
                                                     "fill": s.color, **({"count": 12} if a == "sun" else {})},
                              f"Pongo {MOTIF.get(a, 'la pieza')}."))
            self.todo.append(("vector__add__piece", {"piece": b, "cx": r(w * 0.62), "cy": r(h * 0.4), "size": r(m * 0.38),
                                                     "fill": s.color, **({"count": 12} if b == "sun" else {})},
                              f"Y {MOTIF.get(b, 'la pieza')}, que la toca."))
            self.todo.append(("vector__el__combine", {"ids": "@all", "op": "unite"},
                              "Las uno en un solo trazado: así se corta de una vez."))
            return
        has_text = bool(s.texts)
        k = len(s.pieces)
        for i, p in enumerate(s.pieces):
            if k == 1:
                cx, cy, size = w / 2, h * (0.4 if has_text else 0.5), m * (0.5 if has_text else 0.62)
            else:                                                          # el primero grande, el segundo encima
                cx, cy, size = (w / 2, h * (0.45 if has_text else 0.55), m * 0.55) if i == 0 else \
                    (w * 0.62, h * (0.3 if has_text else 0.38), m * 0.3)
            args = {"piece": p, "cx": r(cx), "cy": r(cy), "size": r(size), **style}
            if p in ("sun", "flower", "laurel") and not line:
                args["count"] = 12 if p == "sun" else (8 if p == "flower" else 7)
            self.todo.append(("vector__add__piece", args, f"Pongo {MOTIF.get(p, 'la pieza')}."))
        for t, role in s.texts:
            self.todo.append(("vector__add__text", {"text": t, "x": r(w / 2), "y": r(h * 0.86), "size": r(m * 0.11),
                                                    "align": "center", "weight": 700, "fill": s.color if
                                                    s.background != "#16202E" else "#FFFFFF"},
                              f"El nombre, «{t}», debajo."))

    def _fill(self, last: dict) -> PV.Turn:
        s = self.s
        data = last.get("data") if isinstance(last.get("data"), dict) else {}
        if last.get("ok") and isinstance(data.get("id"), str) and data["id"] not in self.made:
            self.made.append(data["id"])
        # salir de un error: lo que dice la herramienta manda
        if last.get("ok") is False and "pieza" in str(last.get("text", "")).lower() and self.todo:
            tool, args, say = self.todo.pop(0)
            return self.call(tool, "Esa pieza no la hay: uso una de la lista.", **args)
        if isinstance(data.get("issues"), list):
            fix = next((i for i in data["issues"] if i.get("severity") in ("error", "warn") and
                        i.get("rule") in ("outside", "thin_line") and i.get("element")), None)
            if fix and self.checks <= 3:
                self.checks += 1
                if fix["rule"] == "outside" and fix.get("fix"):
                    p = fix["fix"]["params"]
                    return self.call("vector__el__align", "Está fuera de la mesa: lo centro.", **p)
                if fix["rule"] == "thin_line":
                    return self.call("vector__el__set_style", "Esa línea es muy fina para tatuar: la engordo.",
                                     ids=fix["element"], stroke_w=round(max(0.6, min(s.w, s.h) * 0.012), 1))
            if not any(i.get("severity") == "error" for i in data["issues"]):
                return self._finish()
        chk = last.get("check") if isinstance(last.get("check"), dict) else {}
        if chk.get("errors") and self.checks <= 3:
            self.checks += 1
            return self.call("vector__doc__check", "La comprobación dice que hay un error: miro cuál.")
        if self.todo:
            if s.slip and not self.slipped:
                turn = self._slip()
                if turn:
                    return turn
            tool, args, say = self.todo.pop(0)
            return self.call(tool, say, **self._ids(args, last))
        if self.checks == 0 or s.slip == "thin" and self.checks < 2:
            self.checks += 1
            return self.call("vector__doc__check")
        return self._finish()

    def _ids(self, args: dict, last: dict) -> dict:
        """«@prev» = lo último que se añadió; «@all» = todo lo añadido (con los ids que devolvieron las herramientas)."""
        out = {}
        for k, v in args.items():
            if v == "@prev":
                v = self.made[-1] if self.made else v
            elif v == "@all":
                v = ",".join(self.made)
            out[k] = v
        return out

    def _slip(self) -> PV.Turn | None:
        s = self.s
        tool, args, say = self.todo[0]
        if s.slip == "piece" and tool == "vector__add__piece":
            self.slipped = True
            bad = dict(args, piece=self.rng.choice(BAD_PIECES))
            return self._quiet(self.call(tool, say, **bad))
        if s.slip == "thin" and tool == "vector__add__piece":
            self.slipped = True
            self.todo.pop(0)
            return self._quiet(self.call(tool, say, **dict(args, stroke_w=0.2)))
        if s.slip == "outside" and tool in ("vector__add__text", "vector__add__piece"):
            self.slipped = True
            self.todo.pop(0)
            far = dict(args)
            if tool == "vector__add__text":
                far["y"] = round(s.h * 1.4, 1)
            else:
                far["cy"] = round(s.h * 1.6, 1)
            return self._quiet(self.call(tool, say, **far))
        return None

    def _finish(self) -> PV.Turn:
        s = self.s
        what = {"logo": "el logo", "seal": "el sello", "icon": "el icono", "tattoo": "el tatuaje de línea",
                "tee": "el dibujo para estampar", "mandala": f"el mandala de {s.count}", "badge": "la insignia",
                "vinyl": "la pegatina en un solo trazado"}[s.kind]
        extra = " Sin fondo y de un color, lista para la máquina de corte." if s.kind == "vinyl" else \
            " Sin fondo, para la prenda." if s.kind == "tee" else (
            " Solo línea, sin fondo; probarlo en la piel y la hoja del stencil no los hago yo." if s.kind == "tattoo"
            else "")
        return self.call("finish", summary=f"Hecho: {what}, a {s.w:g} × {s.h:g} {s.unit}.{extra}")


def usable(r: dict, spec: VectorSpec) -> bool:
    """Se queda si sale bien, espera tu visto bueno, sin errores ni más de `exam.MAX_WARNINGS` avisos de verdad y sin
    más llamadas fallidas que la equivocación a propósito (la pieza que no existe)."""
    from ai_system import exam as X
    if not (r.get("ok") and r.get("state") == "awaiting_validation" and not r.get("check_errors")):
        return False
    if r.get("check_warn", r.get("check_warnings", 0)) > X.MAX_WARNINGS or r.get("unknown"):
        return False
    return r.get("bad_calls", 0) <= (1 if spec.slip == "piece" else 0)
