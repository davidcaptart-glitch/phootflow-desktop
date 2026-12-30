"""El «profesor» (D-362): la respuesta correcta a cada paso de un encargo de Graphics, escrita por nuestro código.

Sigue los mismos pasos que el bucle le da a un modelo pequeño (`ai_system/small.py`): la ficha (y, si no se sabe
para qué es, una pregunta), 2 o 3 ideas, mirar las plantillas y crear el diseño con la medida exacta, rellenar,
ocultar lo que sobra de la plantilla, comprobar y terminar. Decide **leyendo lo que devuelven las herramientas de
verdad** (las plantillas que hay, sus huecos, los avisos), así que cada ejemplo es una conversación real con el motor.

`Teacher(spec, rng)` es la función de `providers.FakeProvider(fn=…)`. Nunca inventa herramientas ni parámetros: usa
las que el paso ofrece (`req.tools`). Si algo no sale como espera, termina igualmente y la validación de `build`
descarta el ejemplo.
"""
from __future__ import annotations

import json
import random

from ai_system import providers as PV
from ai_system.train import requests as RQ

PEEKS = 3
FALLBACK_FONT = "Segoe UI"          # está en todo Windows


def _results(req) -> list[dict]:
    out = []
    if not req.messages:
        return out
    for p in req.messages[-1].parts:
        if isinstance(p, PV.Result):
            try:
                out.append(json.loads(p.text))
            except (ValueError, TypeError):
                out.append({})
    return out


def _texts_of(req) -> str:
    return " ".join(p.text for p in (req.messages[-1].parts if req.messages else ()) if isinstance(p, PV.Text))


class Teacher:
    def __init__(self, spec: RQ.Spec, rng: random.Random):
        self.spec = spec
        self.rng = rng
        self.n = 0
        self.briefed = self.asked = self.ideas = False
        self.listed = None                      # plantillas que hay
        self.candidates: list[str] = []
        self.peeked = 0
        self.slots = None                       # huecos de la plantilla elegida
        self.template = ""
        self.created = self.filled = False
        self.hidden: set[str] = set()
        self.fixed: set = set()
        self._refused_missing: list = []
        self._seen_missing = None
        self.checks = 0
        self.size = spec.size if not spec.vague else ""
        self.page = (0.0, 0.0)

    # ------------------------------------------------------------------ turnos
    def call(self, tool: str, say: str = "", **args) -> PV.Turn:
        self.n += 1
        return PV.Turn(text=say, stop=PV.TOOLS, calls=[PV.Call(f"t{self.n}", tool, args)])

    def __call__(self, req) -> PV.Turn:
        names = {t.name for t in req.tools}
        res = _results(req)
        last = res[-1] if res else {}
        if last.get("missing_data") and last["missing_data"] != self._seen_missing:
            self._seen_missing = last["missing_data"]
            self._refused_missing = list(last["missing_data"])
        data = last.get("data") if isinstance(last.get("data"), dict) else {}
        if "brief" in names:
            return self._brief(req)
        if "propose_ideas" in names:
            self.ideas = True
            return self.call("propose_ideas", "Te propongo estas ideas.", ideas=RQ.ideas(self.rng))
        if "graphics__doc__new" in names:
            return self._start(data)
        return self._fill(data, names)

    # ------------------------------------------------------------------ paso 1: la ficha
    def _brief(self, req) -> PV.Turn:
        s = self.spec

        if s.vague and self.asked and not self.size:
            self.size = s.size                   # la respuesta de la persona dice para qué es
        heard = s.texts if not ("respuesta" in s.tags and not self.asked) else [s.texts[0], s.lines[0]]
        facts = [{"key": "what", "label": "Qué", "value": s.texts[0], "source": "said"},
                 {"key": "texts", "label": "Textos", "value": " / ".join(heard), "source": "said"}]
        if self.size:
            facts.append({"key": "size", "label": "Medida", "value": self.size,
                          "source": "guess" if s.vague else "said"})
        if s.cannot:
            facts.append({"key": "deliver", "label": "Lo que no hago", "value": s.cannot, "source": "said"})
        if s.ask == "date" and not self.asked:                 # sin fecha no sirve: se pregunta, nada más
            self.asked = True
            facts[1]["value"] = s.texts[0]
            facts.append({"key": "date", "label": "Fecha", "value": "", "source": "missing"})
            q = {"id": "date", "text": RQ.ASK_DATE, "options": []}
            return self.call("brief", "", facts=facts, questions=[q])
        if s.vague and not self.asked:
            self.asked = True
            facts.append({"key": "where", "label": "Dónde se verá", "value": "", "source": "missing"})
            q = {"id": "where", "text": "¿Dónde lo vas a usar?",
                 "options": [{"value": a, "label": a.rstrip(".")} for a, _ in RQ.VAGUE_USE[:4]],
                 "value": RQ.VAGUE_USE[0][0]}
            return self.call("brief", "", facts=facts, questions=[q])
        self.briefed = True

        return self.call("brief", "", facts=facts)

    # ------------------------------------------------------------------ paso 3: plantilla y medida
    def _start(self, data: dict) -> PV.Turn:
        size = self.size or self.spec.size
        import graphics_ai_templates as AT
        if AT.on():
            return self._start_by_size(data, size)
        if self.listed is None:
            self.listed = []
            return self.call("graphics__templates__list")
        if not self.listed and data.get("templates"):
            self.listed = data["templates"]
            same = [t["name"] for t in self.listed if t.get("size") == size]
            others = [t["name"] for t in self.listed if t.get("size") != size]
            self.rng.shuffle(same)
            self.rng.shuffle(others)
            self.candidates = (same or others)[:PEEKS]      # otra medida, solo si no hay de la suya
        if "texts" in data and "photos" in data and self.peeked:
            ok = not data.get("photos") and any(t.get("role") == "title" for t in data.get("texts", []))
            if ok:
                self.template, self.slots = data.get("template", self.candidates[self.peeked - 1]), data
                return self._new(size)
        if self.peeked < len(self.candidates):
            self.peeked += 1
            return self.call("graphics__templates__slots", template=self.candidates[self.peeked - 1])
        return self._new(size)

    def _start_by_size(self, data: dict, size: str) -> PV.Turn:
        """La regla que se ve (interruptor de graphics_ai_templates, 29-12-2026): las plantillas de la medida con el
        título del encargo como `query`, y la primera sin marcos de foto; si no hay ninguna, de cero."""
        if self.listed is None:
            self.listed = []
            return self.call("graphics__templates__list", size=size, query=self.spec.texts[0])
        if not self.candidates and isinstance(data.get("templates"), list):
            first = next((t["name"] for t in data["templates"] if t.get("photos") == 0), "")
            if not first:
                return self._new(size)
            self.candidates, self.peeked = [first], 1
            return self.call("graphics__templates__slots", template=first)
        if self.peeked and "texts" in data:
            self.template, self.slots = data.get("template", self.candidates[0]), data
        return self._new(size)

    def _new(self, size: str) -> PV.Turn:
        self.created = True
        args = {"size": size, "name": self.spec.texts[0][:60]}
        if self.template:
            args["template"] = self.template
            why = f"Parto de la plantilla «{self.template}» a {size}."
        else:
            args["background"] = self.rng.choice(["#FFFFFF", "#F4EFE6", "#16202E", "#FBE9D7"])
            why = f"Ninguna plantilla encaja sin fotos: empiezo de cero a {size}."
        return self.call("graphics__doc__new", why, **args)

    # ------------------------------------------------------------------ paso 4: rellenar, comprobar y terminar
    def _fill(self, data: dict, names: set) -> PV.Turn:
        s = self.spec
        doc = data.get("document") if isinstance(data, dict) else None
        if isinstance(doc, dict) and doc.get("width"):
            self.page = (float(doc["width"]), float(doc["height"]))
        if "graphics__page__write" in names and not getattr(self, "_old_fill", False):
            t = self._write(data)
            if t is not None:
                return t
        elif not self.filled and "graphics__page__write" not in names:
            self._old_fill = True
        if not self.filled:
            self.filled = True
            if self.template and self.slots:
                texts = self.slots.get("texts", [])
                out, used_title, used_body = [], False, False
                for t in texts:
                    if t.get("role") == "title" and not used_title:
                        out.append(s.texts[0])
                        used_title = True
                    elif t.get("role") != "title" and not used_body and len(s.texts) > 1:
                        out.append(s.texts[1])
                        used_body = True
                    else:
                        out.append("-")
                self._missing_body = len(s.texts) > 1 and not used_body
                return self.call("graphics__page__fill", texts=" | ".join(out))
            self._missing_body = False
            return self.call("graphics__el__add_text", **self._box(s.texts[0], "title"))
        if not self.template and len(s.texts) > 1 and "body_added" not in self.hidden:
            self.hidden.add("body_added")
            return self.call("graphics__el__add_text", **self._box(s.texts[1], "body"))
        if getattr(self, "_missing_body", False):
            self._missing_body = False
            return self.call("graphics__el__add_text", **self._box(s.texts[1], "body", low=True))
        if self._refused_missing and "graphics__el__add_text" in names:
            words, self._refused_missing = self._refused_missing, []
            return self.call("graphics__el__add_text", "Pongo lo que faltaba.",
                             **self._box(" · ".join(words), "body", low=True))
        issues = data.get("issues") if isinstance(data, dict) else None
        if issues is not None:
            for i in issues:                     # el arreglo que trae el aviso, tal cual (29-12-2026)
                fx = i.get("fix") or {}
                tool = str(fx.get("tool", "")).replace(".", "__")
                key = (tool, json.dumps(fx.get("params") or {}, sort_keys=True))
                if tool in names and key not in self.fixed and i.get("severity") in ("error", "warn") \
                        and not (tool == "graphics__page__add" and self.spec.pages):
                    self.fixed.add(key)
                    if tool == "graphics__el__hide":
                        self.hidden.add((fx.get("params") or {}).get("id"))
                    return self.call(tool, "Lo arreglo como dice el aviso.", **(fx.get("params") or {}))
            for i in issues:
                el = i.get("element")
                if not el or el in self.hidden:
                    continue
                if i.get("rule") in ("template_text", "repeated_text"):
                    self.hidden.add(el)
                    return self.call("graphics__el__hide", "Oculto un texto de ejemplo que sobra.", id=el)
                if i.get("rule") == "font_missing":
                    self.hidden.add(el)
                    return self.call("graphics__el__set_font", "Esa fuente no está en el equipo: pongo una que sí.",
                                     id=el, font=FALLBACK_FONT)
            if not any(i.get("severity") == "error" for i in issues):
                return self._finish()
        if self.checks < 4:
            self.checks += 1
            return self.call("graphics__doc__check")
        return self._finish()

    def _write(self, data: dict):
        """Paso grande (graphics.page.write): el título y una línea por dato; con varias páginas, page.add y otro
        page.write en cada una. None cuando ya está todo escrito."""
        s = self.spec
        pages = s.pages or [[s.texts[0]] + list(s.lines)]
        k = getattr(self, "_wrote", 0)
        if k >= len(pages):
            self.filled = True
            self.hidden.add("body_added")           # el camino de antes no vuelve a escribir los datos
            self._missing_body = False
            return None
        if k > 0 and getattr(self, "_added", 0) < k:
            self._added = k
            return self.call("graphics__page__add", f"Añado la página {k + 1}.")
        self._wrote = k + 1
        title, lines = pages[k][0], pages[k][1:]
        say = "Escribo el título y los datos tal cual." if k == 0 else f"Escribo la página {k + 1}."
        return self.call("graphics__page__write", say, title=title, lines="\n".join(lines))

    def _box(self, text: str, role: str, low: bool = False) -> dict:
        """Título arriba y datos debajo, sin montarse: cada uno en su franja, con margen y alto máximo."""
        w, h = self.page
        if not w or not h:
            return {"text": text, "role": role}
        top, tall = {"title": (0.18, 0.34), "body": (0.60, 0.16)}[role]
        if low:
            top, tall = 0.80, 0.10
        r = lambda v: round(v, 1)                                          # noqa: E731
        return {"text": text, "role": role, "x": r(w * 0.08), "y": r(h * top), "w": r(w * 0.84),
                "max_h": r(h * tall)}

    def _finish(self) -> PV.Turn:
        s = self.spec
        summary = f"Hecho: {s.texts[0]}, a {self.size or s.size}, con los datos debajo."
        if s.cannot:
            summary += " " + s.cannot
        return self.call("finish", summary=summary)
