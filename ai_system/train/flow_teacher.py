"""El «profesor» de FLOW (D-362, examen del PC del 24-12-2026): encargos de Flow enteros, escritos por nuestro código.

En el examen, con lo aprendido solo de Graphics, el modelo se quedaba en bucles (el álbum de boda: 39 llamadas
rechazadas), agotaba las vueltas y no usaba `flow.data.merge`. Aquí aprende tres cosas, siempre por los pasos de
`small.FLOW_STAGES`:

- **encargos de Flow enteros**: un documento de varias páginas (álbum, librito, revista, dossier, presentación), un
  catálogo o una hoja de tarifas a partir de una hoja de datos (campos {{Campo}} + `flow.data.merge`) y cartelería
  (`product` exacto de `flow.signage.products`, la misma pieza en otra medida con `flow.signage.campaign`);
- **salir de un error**: en parte de los encargos (`slip`) se equivoca a propósito una vez y lo arregla leyendo lo que
  devuelve la herramienta (dos textos que se montan → `flow.doc.check` → `flow.el.set_box`; un campo que la hoja no
  tiene → `flow.el.set_text` con el de la hoja → combinar otra vez). Nunca repite la misma llamada;
- **saber terminar**: en cuanto la comprobación no tiene errores, `finish` (los avisos no obligan).

Todo inventado (nombres de las listas de `requests`). Decide leyendo lo que devuelven las herramientas de verdad:
la medida del documento sale de `flow.doc.new` (la cartelería grande va a 1:10) y los ids, de la comprobación.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field

from ai_system import providers as PV
from ai_system.train import requests as RQ

SLIP = 0.3                      # parte de los encargos que se equivocan una vez a propósito

# (formas de pedirlo, preset de Flow, páginas posibles, de qué)
DOCS = [
    (["un álbum de boda", "el álbum de la boda", "un álbum para la boda"], "Álbum 30×30 cm", (16, 20, 24), "boda"),
    (["un álbum de comunión", "el álbum de la comunión"], "Álbum 20×20 cm", (8, 12, 16), "comunion"),
    (["un álbum apaisado del viaje", "un álbum de viaje apaisado"], "Álbum apaisado 30×20 cm", (10, 12, 20), "viaje"),
    (["un cancionero A5", "un fanzine A5 de canciones", "un cuadernillo A5 de canciones"], "Fanzine A5", (8, 12, 16),
     "librito"),
    (["una revista A4", "la revista del club", "un boletín A4 de varias páginas"], "Revista A4", (8, 12), "revista"),
    (["un dossier A4", "un dosier de presentación A4"], "Dossier A4", (4, 6, 8), "dossier"),
    (["una presentación", "unas diapositivas", "una presentación en 16:9"], "Presentación 16:9", (4, 5, 6, 8),
     "presentacion"),
]
TOPICS = {
    "boda": ["{a} y {b}", "{d}"],
    "comunion": ["Primera comunión de {a}", "{d}"],
    "viaje": ["Nuestro viaje a {p}", "{m} de 2026"],
    "librito": ["Cancionero del coro {p}", "temporada 2026"],
    "revista": ["Revista del club {p}", "número {n} · {m}"],
    "dossier": ["Estudio {p}", "quiénes somos y qué hacemos"],
    "presentacion": ["Reunión del equipo de {p}", "{d}"],
}
SLIDES = ["Bienvenida", "Resultados del trimestre", "Clientes nuevos", "Lo que no salió", "Objetivos",
          "Próximos pasos", "Calendario", "Presupuesto"]
SONGS = ["Canción de cuna", "Al alba", "La barca", "Noche de ronda", "El río", "Primavera", "Campanas"]

# hojas de datos: (de qué, cabecera, filas posibles, preset)
SHEETS = [
    ("catálogo de plantas", ["Planta", "Riego"], [["Helecho", "cada 3 días"], ["Cactus", "una vez al mes"],
                                                  ["Potus", "semanal"], ["Lavanda", "cada 10 días"]],
     "Catálogo A4 horizontal"),
    ("etiquetas de mermelada", ["Sabor", "Peso"], [["Fresa", "250 g"], ["Higo", "250 g"], ["Naranja amarga", "300 g"],
                                                   ["Melocotón", "250 g"]], "Fanzine A5"),
    ("tarjetas de mesa", ["Invitado", "Mesa"], [["Elena", "Mesa 2"], ["Bruno", "Mesa 5"], ["Gael", "Mesa 1"],
                                                ["Claudia", "Mesa 3"]], "Fanzine A5"),
    ("listado de socios", ["Socio", "Número"], [["Iván", "014"], ["Noelia", "027"], ["Hugo", "031"], ["Inés", "045"]],
     "Dossier A4"),
    ("carta de vinos", ["Vino", "Precio"], [["Tinto joven", "14 €"], ["Rosado", "13 €"], ["Blanco seco", "15 €"],
                                            ["Crianza", "19 €"]], "Fanzine A5"),
    ("fichas de alumnos", ["Alumno", "Curso"], [["Lucía", "3.º A"], ["Hugo", "3.º B"], ["Inés", "4.º A"],
                                                ["Mateo", "4.º B"]], "Dossier A4"),
]
SHEET_ASK = ["{o} {x}, una para cada {u}, sacadas de esta lista: {s}",
             "Tengo estos datos ({s}). {o} {x}: cada {u} en su página.",
             "{o} {x} con estos datos, cada {u} en su hoja: {s}"]
UNIT = {"catálogo de plantas": "planta", "etiquetas de mermelada": "sabor", "tarjetas de mesa": "invitado",
        "listado de socios": "socio", "carta de vinos": "vino", "fichas de alumnos": "alumno"}

# cartelería: (formas de pedirlo, producto de flow.signage.products)
SIGNS = [
    (["una lona de 3 × 1 m", "una lona de 3 por 1 metros", "una pancarta de lona de 3 x 1"], "Lona PVC 300×100"),
    (["un roll-up", "un roll up", "un expositor enrollable"], "Roll-up 85×200"),
    (["un póster A2", "un cartel A2"], "Póster A2"),
    (["un póster 50 × 70", "un cartel de 50 x 70"], "Póster 50×70"),
    (["un póster A3", "un cartel A3"], "Póster A3"),
]
ALSO = [("con su versión para el expositor roll-up", "Roll-up 85×200"), ("y también en cartel A3", "Póster A3"),
        ("y una copia en póster 50 × 70", "Póster 50×70")]
SIGN_FOR = ["las fiestas de {p}", "la carrera solidaria", "el mercadillo de {p}", "la inauguración de la tienda {p}",
            "el torneo de pádel", "la exposición de pintura de {a}", "el concierto de la banda {p}"]


@dataclass
class FlowSpec:
    text: str
    answer: str
    kind: str                                   # doc | merge | sign
    preset: str = ""
    product: str = ""
    pages: int = 1
    texts: list = field(default_factory=list)   # [(página, texto, papel title|body)]
    sheet: str = ""
    fields: list = field(default_factory=list)
    campaign: str = ""
    name: str = ""
    slip: bool = False
    tags: list = field(default_factory=list)

    def case(self, i: int) -> dict:
        ex = {"check_errors": 0, "max_steps": 30}
        if self.kind == "doc":
            ex.update(pages_min=self.pages, editable=True, texts_contain=[self.texts[0][1][:20]])
        elif self.kind == "merge":
            ex.update(texts_min=1, made_min=1, used_tools=["flow.data.merge"])
        else:
            ex.update(product=self.product, texts_contain=[self.texts[0][1][:20]])
            if self.campaign:
                ex.update(made_min=1, used_tools=["flow.signage.campaign"])
        return {"id": f"genf-{i:05d}", "level": 0, "text": self.text, "answer": self.answer,
                "answers": {"*": self.answer}, "choose": 1, "expect": ex}


def _date(rng) -> str:
    return f"{rng.randint(1, 28)} de {rng.choice(RQ.MONTHS)} de 2026"


def make(rng: random.Random, focus: dict | None = None) -> FlowSpec:
    """Un encargo de Flow inventado. `focus` = {etiqueta: peso} (las del examen: doc, merge, sign, slip)."""
    w = {"doc": 1.0, "merge": 0.8, "sign": 0.8}
    for k, v in (focus or {}).items():
        if k in w:
            w[k] *= max(0.2, float(v))
    kind = rng.choices(list(w), weights=list(w.values()))[0]
    opener = rng.choice(RQ.OPEN)
    a, b = rng.sample(RQ.PEOPLE, 2)
    p = rng.choice(RQ.PLACES)
    slip_p = SLIP * max(0.5, float((focus or {}).get("slip", 1.0)))
    answer = rng.choice([s[0] + "." for s in RQ.STYLES])
    if kind == "doc":
        asks, preset, pages, topic = rng.choice(DOCS)
        pages = rng.choice(pages)
        fill = dict(a=a, b=b, p=p, d=_date(rng), m=rng.choice(RQ.MONTHS), n=rng.randint(2, 40))
        title, sub = (t.format(**fill) for t in TOPICS[topic])
        texts = [(0, title, "title"), (0, sub, "body")]
        if topic == "presentacion":
            for k, s in enumerate(rng.sample(SLIDES, min(pages - 1, len(SLIDES)))):
                texts.append((k + 1, s, "title"))
            ask = rng.choice(asks)
            what = (f"{pages} diapositivas" if "diapositivas" in ask else f"{ask} de {pages} diapositivas") + \
                f" para la {title[0].lower() + title[1:]}"
            text = f"{opener} {what}, con un tema distinto en cada una."
        else:
            if topic == "librito":
                for k, r in enumerate(rng.sample(SONGS, 3)):
                    texts.append((k + 1, r, "title"))
            what = f"{rng.choice(asks)} de {pages} páginas"
            text = f"{opener} {what} con «{title}» y «{sub}» en la portada."
        tags = ["doc", topic]
        spec = FlowSpec(text=RQ.typo(text, rng, rng.choice([0, 0, 1])), answer=answer, kind="doc", preset=preset,
                        pages=pages, texts=texts, tags=tags)
    elif kind == "merge":
        what, head, rows, preset = rng.choice(SHEETS)
        rows = rng.sample(rows, rng.randint(2, len(rows)))
        sheet = " / ".join(";".join(r) for r in [head] + rows)
        art = {"carta": "una ", "catálogo": "un ", "listado": "un "}.get(what.split()[0], "las ")
        text = rng.choice(SHEET_ASK).format(o=opener, x=art + what, u=UNIT[what], s=sheet)
        spec = FlowSpec(text=text, answer=answer, kind="merge", preset=preset, sheet=sheet, fields=head,
                        name=what[0].upper() + what[1:],
                        texts=[(0, "{{" + head[0] + "}}", "title"), (0, "{{" + head[1] + "}}", "body")],
                        tags=["merge"])
    else:
        asks, product = rng.choice(SIGNS)
        why = rng.choice(SIGN_FOR).format(p=p, a=a)
        day = f"{rng.randint(1, 28)} de {rng.choice(RQ.MONTHS)}"
        also = rng.choice([("", "")] * 2 + [x for x in ALSO if x[1] != product])
        text = f"{opener} {rng.choice(asks)} para {why}, el {day}" + (f", {also[0]}." if also[0] else ".")
        title = why[0].upper() + why[1:]
        spec = FlowSpec(text=text, answer=rng.choice(["Que se lea desde lejos.", answer]), kind="sign",
                        product=product, texts=[(0, title, "title"), (0, day, "body")], campaign=also[1],
                        tags=["sign"] + (["campaign"] if also[1] else []))
    spec.slip = rng.random() < slip_p and spec.kind in ("doc", "merge")
    if spec.slip:
        spec.tags.append("slip")
    return spec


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
    """`Teacher(spec, rng)` es la función de `providers.FakeProvider(fn=…)` para un encargo de Flow."""

    def __init__(self, spec: FlowSpec, rng: random.Random):
        self.s, self.rng = spec, rng
        self.n = 0
        self.ideas = self.listed = self.created = self.merged = self.campaigned = False
        self.size = (0.0, 0.0)
        self.todo = list(spec.texts)            # textos por escribir
        self.ids: dict[str, str] = {}           # texto → id del elemento
        self.bottom: dict[int, float] = {}      # página → dónde acaba el título (lo que devuelve flow.text.add)
        self.boxes: dict[str, dict] = {}        # texto → dónde va
        self.slipped = False                    # ya se equivocó (una vez)
        self.fixing = ""                        # id del elemento que hay que mover
        self.checks = 0
        self.merge_tries = 0
        self.quiet: set[str] = set()            # ids de las llamadas equivocadas a propósito: no se enseñan

    def call(self, tool: str, say: str = "", **args) -> PV.Turn:
        self.n += 1
        return PV.Turn(text=say, stop=PV.TOOLS, calls=[PV.Call(f"t{self.n}", tool, args)])

    def __call__(self, req) -> PV.Turn:
        names = {t.name for t in req.tools}
        res = _results(req)
        last = res[-1] if res else {}
        data = last.get("data") if isinstance(last.get("data"), dict) else {}
        if "brief" in names:
            return self._brief()
        if "propose_ideas" in names:
            return self.call("propose_ideas", "Te propongo estas ideas.", ideas=RQ.ideas(self.rng))
        if "flow__doc__new" in names and not self.created:
            return self._start(data)
        return self._fill(last, data)

    # ------------------------------------------------------------------ pasos 1 y 3
    def _brief(self) -> PV.Turn:
        s = self.s
        facts = [{"key": "what", "label": "Qué", "value": s.text[:90], "source": "said"},
                 {"key": "texts", "label": "Textos", "value": " / ".join(t for _, t, _ in s.texts[:3]),
                  "source": "said"}]
        if s.kind == "doc":
            facts.append({"key": "pages", "label": "Páginas", "value": str(s.pages), "source": "said"})
        if s.kind == "merge":
            facts.append({"key": "data", "label": "Datos", "value": f"una página por fila de la hoja ({s.fields[0]})",
                          "source": "said"})
        if s.kind == "sign":
            facts.append({"key": "size", "label": "Medida", "value": s.product, "source": "said"})
        return self.call("brief", "", facts=facts)

    def _start(self, data: dict) -> PV.Turn:
        s = self.s
        self.created = True
        if s.kind == "sign":
            if not self.listed:
                self.listed = True
                self.created = False
                return self.call("flow__signage__products", "Miro el nombre exacto del producto.")
            return self.call("flow__doc__new", f"Creo el documento a la medida de {s.product}.", product=s.product,
                             name=s.texts[0][1][:60])
        pages = s.pages if s.kind == "doc" else 1
        name = s.texts[0][1][:60] if s.kind == "doc" else s.name
        say = (f"Creo el documento ({s.preset}, {pages} páginas)." if s.kind == "doc" else
               f"Creo la página de partida ({s.preset}): luego la repito con los datos de la hoja.")
        return self.call("flow__doc__new", say, preset=s.preset, pages=pages, name=name.strip(" ,.") or "Documento")

    # ------------------------------------------------------------------ paso 4
    def _box(self, page: int, role: str, k: int) -> dict:
        w, h = self.size
        r = lambda v: round(v, 1)                                          # noqa: E731
        small = min(w, h)
        big = self.s.kind == "sign"
        if role == "title":
            y, size = (0.12 if big else 0.2), small * (0.13 if big else 0.07)
        else:
            y, size = (0.58 if big else 0.62), small * (0.08 if big else 0.035)
            y = max(h * y, self.bottom.get(page, 0.0) + small * 0.05) / h   # debajo de donde acaba el título de verdad
        return {"page": page, "x": r(w * 0.08), "y": r(h * y), "w": r(w * 0.84), "size": r(size)}

    def _fill(self, last: dict, data: dict) -> PV.Turn:
        s = self.s
        doc = data.get("document") if isinstance(data.get("document"), dict) else None
        if doc and doc.get("width") and not self.size[0]:
            self.size = (float(doc["width"]), float(doc["height"]))
        if data.get("new_document"):
            self.merged = True
        el = data.get("element") if isinstance(data.get("element"), dict) else None
        if el and el.get("text") in [t for _, t, _ in s.texts] + [self._wrong_field()]:
            self.ids[el["text"]] = el["id"]
            if el.get("style") == "titulo" and isinstance(el.get("h"), (int, float)):
                self.bottom[int(el.get("page", 0))] = float(el["y"]) + float(el["h"])
        # un error de verdad: se lee y se arregla, nunca se repite la llamada
        if last.get("ok") is False and "campos que la hoja no tiene" in str(last.get("text", "")):
            wrong = self._wrong_field()
            return self.call("flow__el__set_text", "La hoja no tiene ese campo: pongo el nombre que tiene.",
                             id=self.ids[wrong], text="{{" + s.fields[0] + "}}")
        if self.fixing:
            fid, self.fixing = self.fixing, ""
            box = self._box(0, "body", 1)
            return self.call("flow__el__set_box", "Bajo el segundo texto para que no se monte con el título.",
                             id=fid, x=box["x"], y=box["y"], w=box["w"])
        if isinstance(data.get("issues"), list):
            errs = [i for i in data["issues"] if i.get("severity") == "error"]
            over = [i for i in errs if i.get("rule") == "overlap" and i.get("element")]
            if over and self.checks < 3:
                body = next((self.ids[t] for p, t, r in s.texts if r == "body" and t in self.ids), None)
                if body:
                    self.fixing = body
                    self.checks += 1
                    return self._fill({}, {})
            if not errs:
                return self._next_or_finish()
        chk = last.get("check") if isinstance(last.get("check"), dict) else {}
        if chk.get("errors") and self.checks < 3:
            self.checks += 1
            return self.call("flow__doc__check", "La comprobación dice que hay un error: miro cuál.")
        if self.todo:
            page, text, role = self.todo.pop(0)
            if s.kind == "merge" and s.slip and not self.slipped and role == "title":
                self.slipped = True
                text = self._wrong_field()
                return self._quiet(self.call("flow__text__add", "Pongo el campo del nombre en la página.", text=text,
                                             style="titulo", **self._box(page, role, 0)))
            if s.kind == "doc" and s.slip and not self.slipped and page == 0:
                self.slipped = role == "body"
                return self._quiet(self.call("flow__text__add", f"Escribo «{text}».", text=text,
                                             style="titulo" if role == "title" else "cuerpo", page=page))
            return self.call("flow__text__add", f"Escribo «{text}».", text=text,
                             style="titulo" if role == "title" else "cuerpo", **self._box(page, role, 0))
        return self._next_or_finish()

    def _quiet(self, turn: PV.Turn) -> PV.Turn:
        self.quiet.update(c.id for c in turn.calls)
        return turn

    def _wrong_field(self) -> str:
        return "{{" + self.s.fields[0] + " del producto}}" if self.s.fields else ""

    def _next_or_finish(self) -> PV.Turn:
        s = self.s
        if s.kind == "merge" and not self.merged and self.merge_tries < 3:
            self.merge_tries += 1                  # con el campo mal, la primera falla: se lee y se arregla
            return self.call("flow__data__merge", "Creo el documento con una página por fila de la hoja.",
                             data=s.sheet, name=s.name)
        if s.campaign and not self.campaigned:
            self.campaigned = True
            return self.call("flow__signage__campaign", f"Hago la misma pieza en {s.campaign}.", sizes=s.campaign)
        if not self.checks:
            self.checks += 1
            return self.call("flow__doc__check")
        return self._finish()

    def _finish(self) -> PV.Turn:
        s = self.s
        if s.kind == "doc":
            summary = f"Hecho: {s.texts[0][1]}, {s.pages} páginas, con la portada escrita."
        elif s.kind == "merge":
            summary = "Hecho: un documento nuevo con una página por fila de la hoja."
        else:
            summary = f"Hecho: {s.texts[0][1]} a la medida de {s.product}" + (
                f", y la misma pieza en {s.campaign}." if s.campaign else ".")
        return self.call("finish", summary=summary)


def usable(r: dict, spec: FlowSpec) -> bool:
    """Lo que se queda para entrenar: el encargo sale bien, espera tu visto bueno, sin errores ni más de
    `exam.MAX_WARNINGS` avisos (los «info» —páginas vacías del álbum, a la espera de las fotos— no cuentan, como en el
    encargo) y sin más llamadas fallidas que la equivocación a propósito (una, al combinar con un campo mal)."""
    from ai_system import exam as X
    if not (r.get("ok") and r.get("state") == "awaiting_validation" and not r.get("check_errors")):
        return False
    if r.get("check_warn", r.get("check_warnings", 0)) > X.MAX_WARNINGS or r.get("unknown"):
        return False
    return r.get("bad_calls", 0) <= (1 if spec.slip and spec.kind == "merge" else 0)
