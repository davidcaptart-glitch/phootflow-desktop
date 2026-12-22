"""ACADEMY F1 · analizador asistido sin IA (docs/academy_arquitectura.md §4.10), sin Qt.

Entra el texto que pega el usuario (descripción, notas, una transcripción que él tenga) y la URL del tutorial; sale
un **borrador** de receta. Nada se descarga (la URL solo se limpia con `sources.canonical`, sin red) y nada se
ejecuta: el texto es un dato.

Proveedores detrás de `AnalyzerProvider` (`id`, `name`, `local`, `available()`, `analyze(texto, url)`), como los de
vectorizar; hoy solo `Assisted` («Asistido sin IA», local y sin dependencias). Un modelo local o en la nube irá detrás
del mismo protocolo (fase F2, por decidir).

Cómo trabaja `Assisted`:
- parte el texto en frases o pasos (líneas numeradas, viñetas, frases);
- por frase busca acciones del **registro** (vocabulario cerrado: solo ids que existen) por su nombre y sus palabras
  clave, prefiriendo el módulo del que habla el texto («en Lightroom» → Studio, «Illustrator» → Vector…);
  el nombre literal = `identificado` (con la cita), parecido = `inferido` (con el motivo), nada = `desconocido`
  (paso manual con el texto);
- recoge números con unidad (`+0,7 EV`, `30 %`, `f/1.8`, `5600 K`, `1/250 s`, `ISO 800`, `35 mm`, `300 ppp`,
  `15°`, `12 px`) como valores citados del paso. Ninguna acción declara aún parámetros, así que van en el texto y
  en `analysis["values"]`, nunca en `params`.

El borrador: `origin = "importada"`, `reviewed = False`, `needs_review = True` siempre; pasos con acción =
`assisted` y `confirm`; cada paso con `analysis = {status, confidence, quote, reason, values}`; `source` = la URL
limpia. Se valida con `academy.recipe.validate`: lo que no pasara vuelve a ser manual.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from academy import recipe as RC

IDENTIFIED, INFERRED, UNKNOWN = "identificado", "inferido", "desconocido"
STATUSES = (IDENTIFIED, INFERRED, UNKNOWN)
MIN_SCORE = 0.5            # parte de las palabras de una acción que tiene que tener la frase para proponerla
MAX_STEPS = 40
MAX_TEXT = 60_000          # lo que se lee del texto pegado

# programas que se nombran en los tutoriales → módulo de PhootFlow
PROGRAMS = {
    "lightroom": "studio", "camera raw": "studio", "capture one": "studio", "revelado": "studio",
    "photoshop": "edits", "affinity photo": "edits", "gimp": "edits",
    "illustrator": "vector", "affinity designer": "vector", "inkscape": "vector",
    "canva": "graphics", "indesign": "flow", "affinity publisher": "flow", "maqueta": "flow",
    "clo3d": "fashion", "marvelous": "fashion",
}
MODULES = {"events": "events", "studio": "studio", "edits": "edits", "graphics": "graphics", "vector": "vector",
           "flow": "flow", "fashion": "fashion"}
# palabras que no distinguen una acción de otra
STOP = set("""a al algo ante con contra de del desde el en entre es esta este esto la las lo los mas o para por que
se si sin sobre su sus tu tus un una uno unos unas y ya the to of and in on with for your you this that it is
capa capas foto fotos imagen documento elegido elegida elegidos lo nuevo nueva modulo arte""".split())

_UNITS = [
    ("ev", r"[+\-−]?\d+(?:[.,]\d+)?\s*(?:ev|pasos?)\b"),
    ("%", r"[+\-−]?\d+(?:[.,]\d+)?\s*%"),
    ("f", r"\bf\s*/\s*\d+(?:[.,]\d+)?"),
    ("k", r"\b\d{4,5}\s*k\b"),
    ("s", r"\b1\s*/\s*\d+\s*(?:s|seg(?:undos?)?)?\b"),
    ("iso", r"\biso\s*\d{2,6}\b"),
    ("mm", r"\b\d+(?:[.,]\d+)?\s*mm\b"),
    ("ppp", r"\b\d{2,4}\s*(?:ppp|dpi|ppi)\b"),
    ("°", r"[+\-−]?\d+(?:[.,]\d+)?\s*(?:°|º|grados?)"),
    ("px", r"\b\d+(?:[.,]\d+)?\s*px\b"),
]
_UNIT_RE = [(u, re.compile(p, re.I)) for u, p in _UNITS]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


STEM = 5                   # letras con las que se comparan las palabras: «agrupa», «agrupar», «agrupado» = «agrup»


def _stem(w: str) -> str:
    """Raíz pobre del español (y del inglés) para comparar: las primeras `STEM` letras (sin el plural si es corta)."""
    if len(w) > STEM:
        return w[:STEM]
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def words(s: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", norm(s)) if w not in STOP and len(w) > 1]


def values_in(text: str) -> list[dict]:
    """[{value, unit, quote}] de los números con unidad del texto, en orden y sin solaparse."""
    hits = []
    for unit, rx in _UNIT_RE:
        for m in rx.finditer(text):
            hits.append((m.start(), m.end(), unit, m.group(0).strip()))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    out, end = [], -1
    for s, e, unit, q in hits:
        if s < end:
            continue
        end = e
        num = re.findall(r"\d+(?:[.,]\d+)?", q)
        try:
            v = float(num[-1].replace(",", ".")) if num else None
            if unit == "s" and len(num) == 2:
                v = float(num[0]) / float(num[1])
            if v is not None and re.match(r"^\s*[\-−]", q):
                v = -v
        except (ValueError, ZeroDivisionError):
            v = None
        out.append({"value": v, "unit": unit, "quote": q})
    return out


def split_steps(text: str) -> list[str]:
    """Pasos del texto: líneas numeradas o con viñeta; si no hay, frases."""
    text = (text or "")[:MAX_TEXT].replace("\r", "")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    marked = [ln for ln in lines if re.match(r"^(\d+[.)\-:]|[-*•·–]|paso\s+\d+)", ln, re.I)]
    if len(marked) >= 2:
        out = [re.sub(r"^(\d+[.)\-:]|[-*•·–]|paso\s+\d+[:.]?)\s*", "", ln, flags=re.I) for ln in marked]
    else:
        out = [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n", text) if s.strip()]
    return [s for s in out if len(words(s)) >= 1][:MAX_STEPS]


def modules_named(text: str) -> list[str]:
    t = norm(text)
    found = []
    for k, env in list(PROGRAMS.items()) + list(MODULES.items()):
        if re.search(r"\b" + re.escape(k) + r"\b", t) and env not in found:
            found.append(env)
    return found


# ------------------------------------------------------------------ proveedores
@dataclass
class Draft:
    recipe: dict
    rows: list = field(default_factory=list)       # [{step, status, confidence, quote, reason, action, values}]
    problems: list = field(default_factory=list)
    provider: str = ""

    def counts(self) -> dict:
        out = {s: 0 for s in STATUSES}
        for r in self.rows:
            out[r["status"]] += 1
        return out


class AnalyzerProvider:
    id = ""
    name = ""
    local = True

    def available(self) -> bool:
        return True

    def analyze(self, text: str, url: str = "", title: str = "") -> Draft:  # pragma: no cover
        raise NotImplementedError


class Assisted(AnalyzerProvider):
    id = "assisted"
    name = "Asistido sin IA"
    local = True

    def __init__(self, actions=None):
        if actions is None:
            from actions import registry as R
            R.load_builtin()
            actions = [a for a in R.actions() if a.kind != "gesture"]
        self.actions = list(actions)
        self.index = []
        for a in self.actions:
            name = re.sub(r"^[^:]+:\s*", "", a.name).rstrip("…. ")     # «Arte: añadir forma» → «añadir forma»
            nw = words(name)
            kw = set(words(a.keywords))
            if nw:
                self.index.append((a, norm(name), nw, kw))

    def match(self, sentence: str, prefer=()) -> tuple | None:
        """(acción, estado, confianza, motivo) de la frase, o None."""
        t = norm(sentence)
        sw = set(words(sentence))
        best = None
        for a, phrase, nw, kw in self.index:
            if len(phrase) >= 4 and re.search(r"\b" + re.escape(phrase) + r"\b", t):
                score, status = 1.0 + len(nw) * 0.01, IDENTIFIED
                reason = f"nombra «{phrase}»"
            else:
                hit = [w for w in nw if w in sw]
                extra = [w for w in kw if w in sw and w not in hit]
                if not hit:
                    continue
                score = len(hit) / len(nw) + 0.1 * min(len(extra), 3)
                # una sola palabra vale si es la primera del nombre (el verbo: «Recorta» → «Recortar y enderezar»)
                if score < MIN_SCORE or len(hit) + len(extra) < 2 and len(nw) > 1 and nw[0] not in hit:
                    continue
                status = INFERRED
                reason = "palabras: " + ", ".join(hit + extra)
            if a.env in prefer:
                score += 0.3
            if best is None or score > best[0]:
                best = (score, a, status, reason)
        if best is None:
            return None
        score, a, status, reason = best
        conf = 0.9 if status == IDENTIFIED else round(min(0.75, 0.25 + 0.4 * score), 2)
        return a, status, conf, reason

    def analyze(self, text: str, url: str = "", title: str = "") -> Draft:
        from academy import sources as SRC
        clean_url = SRC.canonical(url) if url.strip().lower().startswith(("http://", "https://")) else ""
        prefer = modules_named(text + " " + title)
        steps, rows = [], []
        for sentence in split_steps(text):
            vals = values_in(sentence)
            m = self.match(sentence, prefer)
            info = {"quote": sentence[:300], "values": vals}
            if m is None:
                st = RC.new_step(RC.MANUAL, text_md=sentence)
                info.update(status=UNKNOWN, confidence=0.0, reason="no se reconoce ninguna herramienta")
                act = None
            else:
                a, status, conf, reason = m
                st = RC.new_step(RC.ASSISTED, env=a.env, action=a.id, text_md=sentence, confirm=True)
                info.update(status=status, confidence=conf, reason=reason)
                act = a.id
            if vals:
                info["reason"] += "; valores: " + ", ".join(v["quote"] for v in vals)
            st["analysis"] = info
            steps.append(st)
            rows.append(dict(info, step=len(steps), action=act))
        name = (title or "").strip() or _title_from(text) or "Receta de un tutorial"
        r = RC.new_recipe(name, origin="importada", reviewed=False, needs_review=True, steps=steps,
                          description="Borrador sacado de un tutorial: revísalo antes de usarlo.",
                          source={"url": clean_url, "provider": self.id} if clean_url else {"provider": self.id})
        r["envs"] = RC.envs_of(r)
        problems = _repair(r)
        for row, s in zip(rows, r["steps"]):
            if s["action"] is None and row["action"] is not None:
                row.update(status=UNKNOWN, action=None, confidence=0.0)
        return Draft(r, rows, problems, self.id)


def _title_from(text: str) -> str:
    first = next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")
    first = re.sub(r"^(\d+[.)\-:]|[-*•·–])\s*", "", first)
    return first if 3 <= len(first) <= 80 and not first.endswith((".", ":")) else ""


def _repair(r: dict) -> list[str]:
    """Valida con `academy.recipe`; un paso con acción que no pasa vuelve a ser manual con su texto."""
    probs = RC.validate(r)
    bad = {int(m.group(1)) for p in probs for m in [re.match(r"paso (\d+): ", p)] if m}
    for i in bad:
        s = r["steps"][i - 1]
        if s["action"]:
            s.update(kind=RC.MANUAL, action=None, env="", params={}, confirm=False)
            s["analysis"] = dict(s.get("analysis") or {}, status=UNKNOWN, confidence=0.0,
                                 reason="la herramienta no pasó la validación")
    r["envs"] = RC.envs_of(r)
    return RC.validate(r)


PROVIDERS: dict[str, type] = {Assisted.id: Assisted}


def providers() -> list[AnalyzerProvider]:
    return [cls() for cls in PROVIDERS.values()]


def analyze(text: str, url: str = "", title: str = "", provider: str = Assisted.id) -> Draft:
    """El borrador con el proveedor pedido (hoy, solo el asistido sin IA)."""
    cls = PROVIDERS.get(provider)
    if cls is None:
        raise ValueError(f"Proveedor desconocido: {provider}")
    p = cls()
    if not p.available():
        raise ValueError(f"«{p.name}» no está disponible en este equipo.")
    return p.analyze(text, url, title)
