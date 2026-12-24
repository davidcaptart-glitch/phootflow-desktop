"""Fichas de módulo y elegir módulo para una petición (sin Qt).

**Una sola fuente** para personas y para la IA: `assets/modulos/<id>.json` (una ficha por módulo: frase sin jerga,
para qué sirve, cuándo usarlo y cuándo no —con el que toca entonces—, ejemplos de «quiero…», qué entra y qué sale,
con qué sigue, «si vienes de…» y las palabras con su peso) y `assets/modulos/elegir.json` (los que se confunden, la
pregunta cuando no hay pistas y lo que PhootFlow no hace). Los siete entornos, RENDER, FORMS y SCULPT, y LIBRARY como lugar común;
lo que esté «próximamente» nunca se ofrece como disponible. La licencia va aparte: la decide siempre
`workspaces.gate` con los derechos que se pasen, nunca la ficha.

`route(petición, contexto, derechos)` → `Route`: un módulo o un plan de pasos en orden, la confianza, el motivo y las
alternativas. Primero sin IA (reglas sobre las fichas); con un modelo (`model=`), el mismo contrato: recibe
`model_request` (las fichas, los que se confunden y el esquema de la respuesta) y su respuesta pasa por `from_model`,
que la vuelve a comprobar (módulos que existen, licencia, «próximamente»). Si duda, **una sola pregunta corta** con
sus opciones (`kind == "ask"`), nunca adivina. Elegir módulo **nunca ejecuta nada**: eso sigue en las aprobaciones.

Contexto (`ctx`, todo opcional): `module` = lo que está abierto (desempata y resuelve lo vago: «quita el fondo»).
La batería de peticiones con su respuesta esperada está en `tests/data/elegir_modulo.json`; se mide con
`python tools/medir_elegir_modulo.py`."""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import threading
import unicodedata
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "assets", "modulos")
SCHEMA = 1
KINDS = ("module", "plan", "ask", "soon", "locked", "out", "none", "workspace")

T_MIN = 2.0          # menos que esto (sin contexto) = no sé lo bastante
CLOSE = 0.75         # el segundo a ≥ 75 % del primero = duda
NAME_BONUS = 6.0     # nombrar el módulo («en Vector») manda
STEP_MIN = 2.0       # cada paso de un plan necesita al menos esto en su trozo
MAX_STEPS = 5


# ------------------------------------------------------------------ fichas
def fold(text: str) -> str:
    """Minúsculas, sin tildes ni signos: «¿Dónde está?» → «donde esta»."""
    t = re.sub(r"(\d)\s*[×x*]\s*(\d)", r"\1x\2", str(text or ""))       # «3 × 1» = «3x1» (una medida)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


_CACHE: dict = {}
_LOCAL = threading.local()   # .said = palabra plegada → como la escribió la persona (petición en curso, por hilo)


def said_words(text: str) -> dict:
    """{«invitaciones»: «invitaciones», «comunion»: «comunión»}: cada palabra de la petición tal como se escribió,
    por su forma plegada. Las que al plegarse dan más de una palabra se dejan fuera."""
    out = {}
    for w in re.findall(r"[^\W_]+", str(text or "")):
        f = fold(w)
        if f and " " not in f:
            out.setdefault(f, w.lower())
    return out


def _load() -> tuple[dict, dict]:
    if "cards" not in _CACHE:
        cards = {}
        for p in sorted(glob.glob(os.path.join(DIR, "*.json"))):
            if os.path.basename(p) == "elegir.json":
                continue
            with open(p, encoding="utf-8") as f:
                c = json.load(f)
            cards[c["id"]] = c
        with open(os.path.join(DIR, "elegir.json"), encoding="utf-8") as f:
            rules = json.load(f)
        _CACHE["cards"] = dict(sorted(cards.items(), key=lambda kv: kv[1].get("order", 999)))
        _CACHE["rules"] = rules
        _CACHE["sig"] = {m: [(fold(p).split(), float(w), p) for p, w in c.get("signals", [])]
                         for m, c in cards.items()}
        _CACHE["refs"] = set(rules.get("program_words", []))
        _CACHE["pipeline"] = {m: i for i, m in enumerate(rules.get("pipeline", []))}
        _CACHE["out"] = [(o, [(fold(p).split(), float(w)) for p, w in o["words"]]) for o in rules["out_of_scope"]]
    return _CACHE["cards"], _CACHE["rules"]


def cards() -> dict:
    """Todas las fichas, en el orden de presentación (`order`)."""
    return _load()[0]


def spaces() -> dict:
    """Las fichas de los espacios («ws:<id>», `assets/modulos/espacios`): solo ayuda para personas. No puntúan ni se
    mandan al modelo; a qué espacio va una petición lo dice `elegir.json["workspaces"]`."""
    if "spaces" not in _CACHE:
        out = []
        for p in glob.glob(os.path.join(DIR, "espacios", "*.json")):
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
        _CACHE["spaces"] = {c["id"]: c for c in sorted(out, key=lambda c: c.get("order", 999))}
    return _CACHE["spaces"]


def card(module: str) -> dict | None:
    """La ficha de un módulo o de un espacio («ws:celebration»)."""
    return spaces().get(module) if str(module).startswith("ws:") else cards().get(module)


def confusions() -> list[dict]:
    return _load()[1]["confusions"]


def confusion(a: str, b: str) -> dict | None:
    for c in confusions():
        if set(c["pair"]) == {a, b}:
            return c
    return None


def comparison() -> dict:
    """La diferencia entre los módulos que más se confunden (Studio, Edits, Vector, Graphics), como dato común
    para la ayuda, la bienvenida y el diseño: {"line": una frase, "columns": {clave: título}, "rows": [{module,
    name, works_with, for, like}]}. Sale de `elegir.json["comparison"]` y del `compare` de cada ficha."""
    cmp = _load()[1].get("comparison", {})
    rows = []
    for m in cmp.get("modules", []):
        c = card(m) or {}
        rows.append({"module": m, "name": c.get("name", m), **c.get("compare", {})})
    return {"line": cmp.get("line", ""), "columns": dict(cmp.get("columns", {})), "rows": rows}


def problems() -> list[str]:
    """Lo que no cuadra en las fichas (lo usan las pruebas)."""
    out = []
    import derechos as D
    cs = cards()
    for env in D.APP_ENVIRONMENTS:
        if env not in cs:
            out.append(f"Falta la ficha de {env}.")
    need = ("tagline", "purpose", "use_when", "not_when", "examples", "inputs", "outputs", "coming_from", "signals")
    for m, c in cs.items():
        for k in need:
            if not c.get(k) and not (k == "not_when" and c.get("kind") == "place"):
                out.append(f"{m}: falta «{k}».")
        if c.get("state") not in ("available", "soon"):
            out.append(f"{m}: estado «{c.get('state')}» desconocido.")
        if c.get("state") == "available" and m != "library" and m not in D.APP_ENVIRONMENTS:
            out.append(f"{m}: disponible pero no es un entorno de PhootFlow.")
        if c.get("state") == "soon" and not c.get("meanwhile"):
            out.append(f"{m}: próximamente sin «meanwhile».")
        if not 3 <= len(c.get("examples", [])) <= 6:
            out.append(f"{m}: {len(c.get('examples', []))} ejemplos (3-6).")
        for ref in [x["use"] for x in c.get("not_when", [])] + [x["module"] for x in c.get("next", [])] + \
                [x["module"] for x in c.get("meanwhile", [])]:
            if ref not in cs:
                out.append(f"{m}: nombra «{ref}», que no existe.")
    for m, c in spaces().items():
        for k in need:
            if k != "signals" and not c.get(k):
                out.append(f"{m}: falta «{k}».")
        for ref in [x["use"] for x in c.get("not_when", [])] + [x["module"] for x in c.get("next", [])]:
            if card(ref) is None:
                out.append(f"{m}: nombra «{ref}», que no existe.")
    cmp = comparison()
    for row in cmp["rows"]:
        for k in cmp["columns"]:
            if not row.get(k):
                out.append(f"Comparación: a {row['module']} le falta «{k}».")
    for conf in confusions():
        for x in conf["pair"]:
            if x not in cs:
                out.append(f"Confusión {conf['id']}: «{x}» no existe.")
    return out


# ------------------------------------------------------------------ licencia
def access(module: str, ent=None) -> tuple[str, str]:
    """(«ok» | «lock» | «soon», motivo). LIBRARY es de todos; lo «próximamente» no se abre con ninguna licencia;
    sin derechos (None) todo lo que existe se da por abierto."""
    c = card(module)
    if c is None:
        return "lock", f"No existe el módulo «{module}»."
    if c.get("kind") == "space":
        return ws_access(module, ent)
    if c.get("state") == "soon":
        return "soon", f"{c['name']} todavía no está: llegará más adelante."
    if module == "forms" and getattr(sys, "frozen", False):          # su motor aún no va en el .exe (forms.engine)
        return "soon", "Forms aún no funciona en la versión .exe de PhootFlow: llegará más adelante."
    if c.get("kind") == "place" or ent is None:
        return "ok", ""
    try:
        import workspaces.gate as WG
        acc = WG.env_access(module, ent)
    except Exception:
        return "ok", ""
    return ("ok", "") if acc.ok else ("lock", acc.message or f"{c['name']} no está en tu licencia.")


# ------------------------------------------------------------------ resultado
@dataclass
class Step:
    module: str
    why: str = ""
    state: str = "ok"            # ok / lock / soon
    message: str = ""


@dataclass
class Option:
    module: str
    label: str
    state: str = "ok"


@dataclass
class Route:
    kind: str                    # module / plan / ask / soon / locked / out / none
    module: str = ""             # el elegido (o el primer paso del plan)
    steps: list = field(default_factory=list)          # [Step] del plan; uno solo si es un módulo
    confidence: float = 0.0
    reason: str = ""
    alternatives: list = field(default_factory=list)   # [Step] con por qué
    question: str = ""
    options: list = field(default_factory=list)        # [Option] si kind == "ask"
    message: str = ""            # out / soon / locked: qué decirle a la persona
    source: str = "reglas"       # reglas / modelo
    scores: dict = field(default_factory=dict)

    def modules(self) -> list[str]:
        return [s.module for s in self.steps] if self.steps else ([self.module] if self.module else [])

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["steps"] = [s.__dict__ for s in self.steps]
        d["alternatives"] = [s.__dict__ for s in self.alternatives]
        d["options"] = [o.__dict__ for o in self.options]
        return d


# ------------------------------------------------------------------ puntuar
def _lev(a: str, b: str, cap: int) -> int:
    """Distancia de edición con letras cambiadas de sitio (Damerau restringida); corta al pasar de `cap`."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
        if min(d[i]) > cap:
            return cap + 1
    return d[-1][-1]


def phon(w: str) -> str:
    """Cómo suena una palabra en español, para perdonar las faltas de oído: «imbitasion» = «invitacion»,
    «maketar» = «maquetar», «orizonte» = «horizonte», «albun» = «album»."""
    w = w.replace("ch", "\x00").replace("qu", "k").replace("ll", "y").replace("v", "b").replace("z", "s")
    w = re.sub(r"c(?=[ei])", "s", w)
    w = re.sub(r"g(?=[ei])", "j", w)
    w = w.replace("c", "k").replace("h", "").replace("\x00", "ch")
    w = re.sub(r"m(?=[bp])", "n", w)
    return re.sub(r"m$", "n", w)


def _tok_ok(sig: str, tok: str) -> bool:
    """Una palabra de la ficha y una de la petición: iguales, en plural, igual de sonido o con una falta (dos si
    es muy larga), siempre con la misma primera letra."""
    if sig == tok or tok in (sig + "s", sig + "es"):          # la petición en plural vale; al revés, no
        return True
    if not sig.isalpha() or not tok.isalpha() or len(tok) < 4:
        return False
    ps, pt = phon(sig), phon(tok)
    if ps == pt or pt in (ps + "s", ps + "es"):
        return True
    if len(sig) < 7 or len(tok) < 6 or ps[:1] != pt[:1]:     # «prensa» no es «prenda»
        return False
    if len(ps) == len(pt) and ps[:-1] == pt[:-1] and ps[-1] in "aeiou" and pt[-1] in "aeiou":
        return False                 # la última vocal cambia la palabra: «mándalo» no es «mandala», «modela» no es «modelo»
    cap = 2 if len(sig) >= 10 else 1
    return _lev(ps, pt, cap) <= cap


def _find(phrase: list[str], toks: list[str]) -> int:
    """Posición donde está la frase (palabras seguidas), o -1."""
    n = len(phrase)
    for i in range(len(toks) - n + 1):
        if all(_tok_ok(phrase[k], toks[i + k]) for k in range(n)):
            return i
    return -1


def _score(toks: list[str], tasks_only: bool = False) -> tuple[dict, dict]:
    """{módulo: puntos} y {módulo: [frases encontradas]} para estas palabras. `tasks_only`: sin los nombres de otros
    programas («lightroom», «canva»…), que dicen de dónde vienes, no qué hay que hacer (para los pasos de un plan)."""
    _load()
    refs = _CACHE["refs"] if tasks_only else ()
    scores, hits = {}, {}
    for m, sigs in _CACHE["sig"].items():
        s, h, spans = 0.0, [], []
        for ph, w, raw in sorted(sigs, key=lambda x: (-x[1], -len(x[0]))):   # lo que más pesa primero
            i = _find(ph, toks) if ph and raw not in refs else -1
            if i < 0:
                continue
            if w < 0:                            # resta («poner el logo» no es diseñar un logo)
                s += w
                continue
            if any(i < b and a < i + len(ph) for a, b in spans):           # ya contado (se solapa)
                continue
            spans.append((i, i + len(ph)))
            s += w
            said = getattr(_LOCAL, "said", None)
            h.append(" ".join(said.get(t, t) for t in toks[i:i + len(ph)]) if said else raw)
        if s > 0:
            scores[m], hits[m] = s, h
    # «800 fotos» = una sesión; «2 fotos» = trabajo a mano
    text = " ".join(toks)
    for n in re.findall(r"\b(\d{1,5}) (?:fotos|fotografias|imagenes|retratos)\b", text):
        k = int(n)
        if k >= 30:
            scores["events"] = scores.get("events", 0) + 3
            hits.setdefault("events", []).append(f"{k} fotos")
        elif k <= 5:
            scores["studio"] = scores.get("studio", 0) + 1
            hits.setdefault("studio", []).append(f"{k} fotos")
    # «una lona de 3x1», «85x200 cm» = algo a su medida real: se fabrica
    for d in re.findall(r"\b\d+(?:[.,]\d+)?x\d+(?:[.,]\d+)?\b", text)[:1]:
        scores["flow"] = scores.get("flow", 0) + 2
        hits.setdefault("flow", []).append(d)
    return scores, hits


def _names(toks: list[str]) -> list[str]:
    """Módulos nombrados por su nombre, en el orden en que salen."""
    alias = {fold(c["name"]): m for m, c in cards().items()}
    alias["biblioteca"] = "library"
    out = []
    for t in toks:
        m = alias.get(t)
        if m and m not in out:
            out.append(m)
    return out


_SPLIT = re.compile(r"\b(?:y luego|y despues|y tambien|y por ultimo|a partir de|a continuacion|luego|despues|primero|"
                    r"ademas|tambien|entonces|y|por ultimo|al final)\b")


def _clauses(raw: str) -> list[list[str]]:
    parts = []
    for chunk in re.split(r"[,;.:\n]|\s-\s", raw):
        for piece in _SPLIT.split(fold(chunk)):
            t = piece.split()
            if t:
                parts.append(t)
    return parts


def _out(toks: list[str]) -> tuple[dict | None, float]:
    best, bs = None, 0.0
    _load()
    for o, words in _CACHE["out"]:
        s = sum(w for ph, w in words if _find(ph, toks) >= 0)
        if s > bs:
            best, bs = o, s
    return best, bs


def workspace_entry(target: str) -> dict:
    """La entrada de `elegir.json["workspaces"]` de un espacio («ws:signage»): nombre, por qué, el módulo de al lado
    (`instead`) y, para el encargo a la IA, si puede hacerlo ahí (`ai`) y lo que no llega a hacer sola (`ai_limits`)."""
    for w in _load()[1].get("workspaces", []):
        if w.get("target") == target:
            return w
    return {}


def out_of_scope(text: str, short: bool = False) -> str:
    """Lo que PhootFlow no hace y se pide junto a otra cosa («un flyer y mándalo por correo»): su frase, o "".
    `route` solo lo dice si es lo único que se pide; quien hace la otra parte (el encargo a la IA) lo avisa con esto.
    `short` = la frase corta del aviso antes de encargar («PhootFlow no envía correos: eso lo haces tú.»; `short_if`
    elige otra por una palabra del texto)."""
    toks = fold(text or "").split()
    o, sc = _out(toks)
    if o is None or sc < 2:
        return ""
    if not short:
        return o["message"]
    for word, msg in o.get("short_if") or []:
        if _find(fold(word).split(), toks) >= 0:
            return msg
    return o.get("short") or o["message"]


def _ws(toks: list[str]) -> tuple[dict | None, float]:
    """El espacio de trabajo que encaja mejor (`elegir.json["workspaces"]`): cosas que no son de un módulo
    sino de un espacio especializado («rotular la furgoneta» → SIGNAGE STUDIO)."""
    best, bs = None, 0.0
    for w in _load()[1].get("workspaces", []):
        sc = sum(float(x) for ph, x in w["words"] if _find(fold(ph).split(), toks) >= 0)
        if sc > bs:
            best, bs = w, sc
    return best, bs


def ws_access(target: str, ent=None) -> tuple[str, str]:
    """(«ok» | «lock», motivo) de un espacio («ws:signage») con esta licencia; sin derechos (None), abierto."""
    if ent is None:
        return "ok", ""
    try:
        import workspaces.gate as WG
        acc = WG.target_access(target, ent)
    except Exception:
        return "lock", "Ese espacio no se puede abrir ahora."
    return ("ok", "") if acc.ok else ("lock", acc.message or "Ese espacio no está en tu licencia.")


def space_name(target: str) -> str:
    """«ws:celebration» → el nombre del espacio en `elegir.json`."""
    return next((w["name"] for w in _load()[1].get("workspaces", []) if w["target"] == target), target)


def _why(module: str, hits: dict) -> str:
    c = card(module) or {}
    h = hits.get(module, [])
    said = ", ".join(f"«{x}»" for x in h[:2])
    return (f"Por {said}: " if said else "") + c.get("tagline", "")


# ------------------------------------------------------------------ elegir (reglas)
def route(text: str, ctx: dict | None = None, ent=None, model=None) -> Route:
    """El módulo (o el plan) para lo que se pide. Con `model` (función que recibe `model_request` y devuelve el
    dict de la respuesta) se pregunta antes al modelo; si falla o responde algo que no vale, siguen las reglas."""
    if model is not None:
        try:
            r = from_model(model(model_request(text, ctx, ent)), text, ctx, ent)
            if r is not None:
                return r
        except Exception:
            pass
    return _finish(_rules(text, ctx or {}), ent)


def _rules(text: str, ctx: dict) -> Route:
    _LOCAL.said = said_words(text)   # los motivos citan lo escrito («invitaciones»), no la señal («invitacion»)
    try:
        return _rules_said(text, ctx)
    finally:
        _LOCAL.said = None


def _rules_said(text: str, ctx: dict) -> Route:
    cs, rules = _load()
    toks = fold(text).split()
    if not toks:
        return Route("none", reason="No has escrito nada.")
    here = ctx.get("module") if ctx.get("module") in cs else ""
    scores, hits = _score(toks)
    names = [m for m in _names(toks)]
    for m in names:
        scores[m] = scores.get(m, 0) + NAME_BONUS
        hits.setdefault(m, []).insert(0, cs[m]["name"])
    out, out_s = _out(toks)
    best_s = max(scores.values(), default=0.0)
    ws, ws_s = _ws(toks)
    if out is not None and out_s >= 3 and out_s >= ws_s and out_s >= best_s and not names:
        r = Route("out", reason=out["message"], message=out["message"], confidence=0.8, scores=scores)
        inst = out.get("instead")
        if inst:
            r.alternatives = [Step(inst["module"], inst["why"])]
        return r

    if ws is not None and ws_s >= 3 and ws_s >= best_s and not names:
        r = Route("workspace", ws["target"], [Step(ws["target"], ws["why"])], 0.8, ws["why"], scores=scores)
        r.message = ws["name"]
        inst = ws.get("instead")
        if inst:
            r.alternatives = [Step(inst["module"], inst["why"])]
        return r

    # ¿varios trabajos encadenados? («edita la boda y luego haz el álbum»)
    plan = _plan(text, toks, names, scores)
    if plan is not None:
        plan.scores = scores
        return plan

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], cs[kv[0]].get("order", 99)))
    if not ranked or ranked[0][1] < T_MIN:
        return _vague(toks, ranked, here, hits, scores, rules)
    (b, s1) = ranked[0]
    c, s2 = ranked[1] if len(ranked) > 1 else ("", 0.0)
    if c and s2 >= CLOSE * s1 and not names:
        task, _ = _score(toks, tasks_only=True)      # «xmp para Lightroom»: el programa no es la tarea
        if task.get(b, 0) > 0 and task.get(c, 0) == 0:
            ranked = [(b, s1)] + [x for x in ranked[1:] if x[0] != c]
            c, s2 = ranked[1] if len(ranked) > 1 else ("", 0.0)
        elif task.get(c, 0) > 0 and task.get(b, 0) == 0:
            b, s1, c, s2 = c, s2, b, 0.0
    if c and s2 >= CLOSE * s1 and not (names and b in names and c not in names):
        pair = confusion(b, c)
        if here in (b, c):
            other = c if here == b else b
            return Route("module", here, [Step(here, _why(here, hits))], 0.55,
                         f"Encajan {cs[b]['name']} y {cs[c]['name']}; sigues en {cs[here]['name']}, que lo tienes "
                         f"abierto.", [Step(other, _why(other, hits))], scores=scores)
        if pair is not None:
            return _ask(pair, scores)
        conf = round(min(0.6, s1 / (s1 + s2)), 2)
        return Route("module", b, [Step(b, _why(b, hits))], conf, _why(b, hits),
                     [Step(c, _why(c, hits))], scores=scores)
    conf = round(min(0.95, (s1 / (s1 + s2 + 0.5)) * min(1.0, s1 / 4 + 0.25)), 2)
    alts = [Step(m, _why(m, hits)) for m, s in ranked[1:3] if s >= 1.0]
    return Route("module", b, [Step(b, _why(b, hits))], conf, _why(b, hits), alts, scores=scores)


def _plan(text: str, toks: list[str], names: list[str], scores: dict) -> Route | None:
    cs = cards()
    if len(names) >= 2:                      # «pásala de Studio a Edits»
        steps = [Step(m, cs[m]["tagline"]) for m in names[:MAX_STEPS] if cs[m].get("kind") != "place"]
        if len(steps) >= 2:
            return Route("plan", steps[0].module, steps, 0.9,
                         "Has nombrado " + " y ".join(cs[s.module]["name"] for s in steps) + ".")
    winners: list[tuple[str, float, list]] = []
    seq = any(w in " ".join(toks) for w in _load()[1]["sequence_words"])
    if len(names) == 1 and not seq:          # «en Vector, un cartel»: manda lo nombrado
        return None
    for cl in _clauses(text):
        sc, hi = _score(cl, tasks_only=True)
        for m in _names(cl):
            sc[m] = sc.get(m, 0) + NAME_BONUS
        if not sc:
            continue
        rk = sorted(sc.items(), key=lambda kv: -kv[1])
        m, s = rk[0]
        s2 = rk[1][1] if len(rk) > 1 else 0.0
        if s >= STEP_MIN and s >= 1.25 * s2 and cs[m].get("kind") != "place":
            if all(w[0] != m for w in winners):
                winners.append((m, s, hi.get(m, [])))
    if len(winners) < 2:
        return None
    if not seq:                              # sin «primero/luego»: en el orden de trabajo de siempre
        pipe = _CACHE["pipeline"]
        winners.sort(key=lambda w: pipe.get(w[0], 99))
    steps = []
    for m, s, h in winners[:MAX_STEPS]:
        said = ", ".join(f"«{x}»" for x in h[:2])
        steps.append(Step(m, (f"Por {said}: " if said else "") + cs[m]["tagline"]))
    conf = round(min(0.85, 0.45 + 0.1 * min(s for _, s, _ in winners)), 2)
    names_txt = " → ".join(cs[s.module]["name"] for s in steps)
    return Route("plan", steps[0].module, steps, conf, f"Son varios trabajos seguidos: {names_txt}.")


def _ask(pair: dict, scores: dict) -> Route:
    opts = [Option(m, pair["options"][m]) for m in pair["pair"]]
    return Route("ask", question=pair["question"], options=opts, confidence=0.4, reason=pair["rule"],
                 scores=scores)


def _vague(toks, ranked, here, hits, scores, rules) -> Route:
    cs = cards()
    if here and cs[here].get("kind") != "place":
        return Route("module", here, [Step(here, cs[here]["tagline"])], 0.45,
                     f"No dice dónde; lo haces en {cs[here]['name']}, que es lo que tienes abierto.",
                     [Step(m, _why(m, hits)) for m, _ in ranked[:2] if m != here], scores=scores)
    photo = set(rules["photo_words"])
    if ranked and ranked[0][1] >= 1.0 and (len(ranked) == 1 or ranked[1][1] < CLOSE * ranked[0][1]):
        b = ranked[0][0]                     # poca señal pero clara: lo que quiere hacer manda sobre «foto»
        return Route("module", b, [Step(b, _why(b, hits))], 0.35, _why(b, hits),
                     [Step(m, _why(m, hits)) for m, _ in ranked[1:2]], scores=scores)
    if any(t in photo for t in toks):
        many = set(rules["many_words"]) - {"fotos"}
        plural = any(t in many for t in toks) or "fotos" in toks or "imagenes" in toks or "fotografias" in toks
        return _ask(confusion("events", "studio") if plural else confusion("studio", "edits"), scores)
    if len(ranked) >= 2 and confusion(ranked[0][0], ranked[1][0]):
        return _ask(confusion(ranked[0][0], ranked[1][0]), scores)
    g = rules["generic_question"]
    return Route("ask", question=g["question"], options=[Option(m, lab) for m, lab in g["options"].items()],
                 confidence=0.0, reason="No sé todavía con qué vas a trabajar.", scores=scores)


# ------------------------------------------------------------------ licencia y «próximamente»
def _finish(r: Route, ent) -> Route:
    """Pone a cada módulo su estado con esta licencia y, si lo elegido no se puede abrir, lo dice y da alternativa.
    No cambia nada más: el motivo y la confianza son los de la elección."""
    cs = cards()
    if r.kind == "workspace":                # un espacio: abre si la licencia lo da; si no, lo dice y da otra
        st, msg = ws_access(r.module, ent)
        r.steps[0].state, r.steps[0].message = st, msg
        for a in r.alternatives:
            a.state, a.message = access(a.module, ent)
        r.alternatives = [a for a in r.alternatives if a.state == "ok"]
        if st != "ok":
            r.message = msg
        return r
    for s in r.steps + r.alternatives:
        s.state, s.message = access(s.module, ent)
    for o in r.options:
        o.state, _ = access(o.module, ent)
    if r.kind == "out":
        r.alternatives = [a for a in r.alternatives if a.state == "ok"]
        return r
    if r.kind != "module":
        if r.kind == "plan":
            bad = [s for s in r.steps if s.state != "ok"]
            if bad:
                r.message = " ".join(s.message for s in bad)
        return r
    st, msg = access(r.module, ent)
    if st == "ok":
        return r
    c = cs[r.module]
    if st == "soon":
        r.kind = "soon"
        alts = [Step(x["module"], x["why"]) for x in c.get("meanwhile", [])]
    else:                                    # solo lo que también encajaba con lo pedido; nunca un relleno
        r.kind = "locked"
        alts = []
    seen = {r.module}
    keep = []
    for a in r.alternatives + alts:
        if a.module in seen:
            continue
        seen.add(a.module)
        a.state, a.message = access(a.module, ent)
        if a.state == "ok":
            keep.append(a)
    r.alternatives = keep
    r.message = msg + (f" Mientras tanto: {cs[keep[0].module]['name']}." if keep else "")
    return r


# ------------------------------------------------------------------ mismo contrato con un modelo
ANSWER_SCHEMA = {
    "type": "object",
    "required": ["kind"],
    "properties": {
        "kind": {"enum": ["module", "plan", "ask", "out"]},
        "steps": {"type": "array", "maxItems": MAX_STEPS,
                  "items": {"type": "object", "required": ["module"],
                            "properties": {"module": {"type": "string"}, "why": {"type": "string"}}}},
        "question": {"type": "string"},
        "options": {"type": "array", "minItems": 2, "maxItems": 6,
                    "items": {"type": "object", "required": ["module", "label"],
                              "properties": {"module": {"type": "string"}, "label": {"type": "string"}}}},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "reason": {"type": "string"},
        "message": {"type": "string"},
    },
}

_SYSTEM = ("Eres el asistente de PhootFlow. Tu único trabajo aquí es decir en qué módulo se hace lo que pide la "
           "persona, usando solo las fichas que recibes. No ejecutas nada. Si son varios trabajos seguidos, da los "
           "pasos en orden. Si dudas entre dos, haz UNA pregunta corta con sus opciones; nunca adivines. Si "
           "PhootFlow no lo hace, kind «out» y dilo. Los módulos «soon» todavía no existen: no los ofrezcas como "
           "disponibles. Responde solo con JSON que cumpla el esquema.")


def compact(c: dict) -> dict:
    """Lo que el modelo necesita de una ficha (sin las palabras con peso, que son de las reglas)."""
    keys = ("id", "name", "kind", "state", "tagline", "purpose", "use_when", "not_when", "examples", "inputs",
            "outputs", "next", "meanwhile")
    return {k: c[k] for k in keys if k in c}


def model_request(text: str, ctx: dict | None = None, ent=None) -> dict:
    """Lo que se le manda al modelo: instrucciones, fichas, los que se confunden y el esquema. La licencia no va:
    la vuelve a poner `from_model`. Nada de rutas, nombres de archivo ni datos del cliente."""
    _, rules = _load()
    ctx = ctx or {}
    return {"system": _SYSTEM,
            "user": str(text or "")[:2000],
            "context": {"module": ctx.get("module", "")},
            "cards": [compact(c) for c in cards().values()],
            "confusions": [{k: c[k] for k in ("pair", "rule", "question", "options")} for c in rules["confusions"]],
            "out_of_scope": [o["message"] for o in rules["out_of_scope"]],
            "schema": ANSWER_SCHEMA}


def from_model(ans, text: str = "", ctx: dict | None = None, ent=None) -> Route | None:
    """La respuesta del modelo → `Route`, comprobada: solo módulos que existen, como mucho `MAX_STEPS` pasos, una
    pregunta con 2-6 opciones; licencia y «próximamente» se vuelven a poner aquí. None si no vale."""
    if isinstance(ans, str):
        try:
            ans = json.loads(ans)
        except ValueError:
            return None
    if not isinstance(ans, dict) or ans.get("kind") not in ("module", "plan", "ask", "out"):
        return None
    cs = cards()
    conf = ans.get("confidence", 0.5)
    conf = max(0.0, min(1.0, float(conf))) if isinstance(conf, (int, float)) else 0.5
    reason = str(ans.get("reason", ""))[:300]
    kind = ans["kind"]
    if kind == "out":
        return Route("out", reason=reason, message=str(ans.get("message") or reason)[:300], confidence=conf,
                     source="modelo")
    if kind == "ask":
        opts = [o for o in ans.get("options") or [] if isinstance(o, dict) and o.get("module") in cs]
        if not 2 <= len(opts) <= 6 or not str(ans.get("question", "")).strip():
            return None
        r = Route("ask", question=str(ans["question"])[:200], confidence=conf, reason=reason, source="modelo",
                  options=[Option(o["module"], str(o.get("label") or cs[o["module"]]["name"])[:60]) for o in opts])
        return _finish(r, ent)
    steps = []
    for s in ans.get("steps") or []:
        if isinstance(s, dict) and s.get("module") in cs and all(x.module != s["module"] for x in steps):
            steps.append(Step(s["module"], str(s.get("why", ""))[:300]))
    if not steps or len(steps) > MAX_STEPS:
        return None
    if kind == "module" or len(steps) == 1:
        r = Route("module", steps[0].module, steps[:1], conf, reason, source="modelo")
    else:
        r = Route("plan", steps[0].module, steps, conf, reason, source="modelo")
    return _finish(r, ent)


# ------------------------------------------------------------------ texto para personas
def summary(c: dict) -> str:
    """La ficha en texto llano (ayuda, Academy, «¿qué es esto?»)."""
    lines = [f"{c['name']} — {c['tagline']}", "", c["purpose"], "", "Úsalo cuando:"]
    lines += [f"  · {x}" for x in c.get("use_when", [])]
    if c.get("not_when"):
        lines.append("Mejor otro módulo si:")
        lines += [f"  · {x['when']} → {cards()[x['use']]['name']}" for x in c["not_when"]]
    lines.append("Por ejemplo:")
    lines += [f"  · «{x}»" for x in c.get("examples", [])]
    return "\n".join(lines)


def describe(r: Route) -> str:
    """Una línea para enseñar el resultado («Studio · Por «revelar»: …»)."""
    cs = cards()
    if r.kind == "ask":
        return r.question + " " + " / ".join(o.label for o in r.options)
    if r.kind == "plan":
        return " → ".join(cs[s.module]["name"] for s in r.steps) + f" · {r.reason}"
    if r.kind in ("out", "none"):
        return r.message or r.reason
    if r.kind == "workspace":
        return f"{r.module} · {r.message or r.reason}"
    name = cs[r.module]["name"] if r.module in cs else r.module
    return f"{name} · {r.message or r.reason}"
