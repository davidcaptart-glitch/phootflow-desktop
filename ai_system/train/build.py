"""Genera y valida los ejemplos de entrenamiento de Graphics (D-362).

Cada petición inventada (`requests.make`) se pasa **entera por el encargo de verdad** (`battery.run_case`, el bucle
paso a paso de un modelo pequeño, el motor de Graphics y la comprobación), en una carpeta temporal aislada, con el
«profesor» (`teacher.Teacher`) como proveedor. Solo se queda si el examen lo llamaría utilizable
(`exam.usable`), sin llamadas mal hechas ni herramientas inventadas.

Lo que se guarda es lo que vería el modelo del PC: por cada turno, la conversación tal como la manda
`local_api.Local` a llama.cpp (formato de OpenAI: `system`, `user`, `assistant` con `tool_calls`, `tool`), las
herramientas de ese paso y la respuesta correcta al final. Sin imágenes. Un JSON por línea.

Se descarta:
- lo que se parece a una petición del examen (`exam.too_close`);
- lo repetido (mismo texto sin tildes ni mayúsculas);
- lo que no sale utilizable;
- cualquier ejemplo en el que aparezca una ruta del equipo.
"""
from __future__ import annotations

import collections
import json
import os
import random
import re
import tempfile
import time

import temporales as T
from ai_system import exam as X
from ai_system.train import requests as RQ
from ai_system.train import flow_teacher as FT
from ai_system.train import print3d_teacher as P3
from ai_system.train import teacher as TC
from ai_system.train import vector_teacher as VT


class _Format:
    """El formato de `local_api.Local` sin servidor y sin imágenes."""

    def __init__(self):
        from ai_system import local_api as LA

        class NoVision(LA.Local):
            vision = False

        self.local = NoVision(server=LA.LlamaServer(tempfile.gettempdir()))

    def record(self, req, turn) -> dict:
        msgs = self.local.messages(req)
        calls = [{"id": c.id, "type": "function",
                  "function": {"name": c.name, "arguments": json.dumps(c.args, ensure_ascii=False)}}
                 for c in turn.calls]
        msgs.append({"role": "assistant", "content": turn.text or "", **({"tool_calls": calls} if calls else {})})
        tools = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                   "parameters": t.schema}} for t in req.tools]
        return {"messages": msgs, "tools": tools}


def _frozen(req):
    """La petición tal como era en ese turno. Sin pasos (`small`), el encargo pasa su propia lista de mensajes y la sigue
    llenando: guardada tal cual, cada ejemplo llevaría la conversación entera, también lo que aún no había pasado."""
    import dataclasses
    from ai_system import providers as PV
    return dataclasses.replace(req, messages=[PV.Msg(m.role, list(m.parts)) for m in req.messages])


def _key(text: str) -> str:
    return re.sub(r"\W+", " ", X._fold(text)).strip()


AVOID_MAX = 0.7      # parecido de trigramas con una petición del juego apartado por encima del cual se descarta


def generate(n: int, seed: int = 362, on_item=None, work: str = "", focus: dict | None = None,
             avoid=(), flow: float = 0.0, flow_focus: dict | None = None, vector: float = 0.0,
             vector_focus: dict | None = None, print3d: float = 0.0, print3d_focus: dict | None = None) -> dict:
    """Hasta `n` encargos válidos. Devuelve {"examples": [registros], "report": {...}}.

    `flow` = parte de los encargos que son de FLOW (`flow_teacher`, con sus pasos y sus equivocaciones a propósito;
    `flow_focus` refuerza doc, merge, sign o slip); `vector` = parte de VECTOR (`vector_teacher`: logo, sello,
    icono, tatuaje de línea y dibujo para estampar); `print3d` = parte de IMPRESIÓN 3D (`print3d_teacher`). Las llamadas equivocadas a propósito van con `pf_quiet` en su
    mensaje: el cuaderno no las enseña, solo cómo se sale de ellas.

    `focus` refuerza tipos de petición (`requests.make`). `avoid` = peticiones que no pueden salir ni parecidas (las
    del juego apartado, para que lo que se aprende no se mida con lo mismo)."""
    avoid_tri = [X.trigrams(a) for a in avoid]
    avoid_keys = {_key(a) for a in avoid}
    from ai_system import battery as BT
    from ai_system import budget as BU
    from ai_system import providers as PV
    rng = random.Random(seed)
    fmt = _Format()
    own = not work
    work = work or T.carpeta("phootflow-ejemplos-")
    BU.Budget(work).set_limits(1000.0, 10000.0)
    seen: set[str] = set()
    out, rejected, close = [], collections.Counter(), 0
    stats = collections.Counter()
    turns_per = []
    tries = 0
    t0 = time.time()
    try:
        while len({r["errand"] for r in out}) < n and tries < n * 4:
            tries += 1
            pick = rng.random()
            module = "flow" if pick < flow else ("vector" if pick < flow + vector else
                                                 ("ws:print3d" if pick < flow + vector + print3d else "graphics"))
            maker = {"flow": lambda: FT.make(rng, flow_focus), "vector": lambda: VT.make(rng, vector_focus),
                     "ws:print3d": lambda: P3.make(rng, print3d_focus), "graphics": lambda: RQ.make(rng, focus)}[module]
            spec = maker()
            k = _key(spec.text)
            if k in avoid_keys or any(X._jac(X.trigrams(spec.text), a) > AVOID_MAX for a in avoid_tri):
                rejected["como una apartada"] += 1
                continue
            if k in seen:
                rejected["repetida"] += 1
                continue
            seen.add(k)
            if X.too_close(spec.text):
                close += 1
                continue
            teacher = {"flow": FT, "vector": VT, "ws:print3d": P3, "graphics": TC}[module].Teacher(spec, random.Random(rng.random()))
            pairs = []

            def fn(req, teacher=teacher, pairs=pairs):
                t = teacher(req)
                pairs.append((_frozen(req), t))
                return t
            prov = PV.FakeProvider(fn=fn)
            prov.small = True
            prov.id, prov.default_model = "local", "maestro"
            prov.models = {"maestro": PV.Price(0.0, 0.0, 0.0, 0.0, "en tu equipo")}
            case = spec.case(tries)
            try:
                r = BT.run_case(work, case, prov, module=module)
            except Exception as e:  # noqa: BLE001
                rejected[f"se cayó: {type(e).__name__}"] += 1
                continue
            good = ({"flow": FT, "vector": VT, "ws:print3d": P3}[module].usable(r, spec) if module != "graphics" else
                    (X.usable(r) and not r.get("bad_calls") and not r.get("unknown")))
            if not good:
                rejected["; ".join(r.get("why") or ["no utilizable"])[:160]] += 1
                continue
            recs = [fmt.record(q, t) for q, t in pairs]
            quiet = getattr(teacher, "quiet", set())
            for rec in recs:
                for m in rec["messages"]:
                    if m.get("role") == "assistant" and any(c.get("id") in quiet for c in m.get("tool_calls") or ()):
                        m["pf_quiet"] = True
            raw = json.dumps(recs, ensure_ascii=False)
            if work in raw or re.search(r"[A-Za-z]:\\\\|/Users/|AppData", raw):
                rejected["lleva una ruta"] += 1
                continue
            eid = len({x["errand"] for x in out}) + 1
            for i, rec in enumerate(recs):
                rec.update(errand=eid, step=i, of=len(recs), tags=spec.tags)
                out.append(rec)
            turns_per.append(len(recs))
            stats["módulo " + module] += 1
            for tg in spec.tags:
                stats[tg] += 1
            if on_item:
                on_item(eid, spec, r)
    finally:
        if own:
            T.quitar(work)
    rep = _report(out, stats, rejected, close, tries, turns_per, time.time() - t0)
    rep["focus"] = dict(focus or {})
    return {"examples": out, "report": rep}


def _ask(rec: dict) -> str:
    """Lo que pidió la persona en un ejemplo, sin la cabecera fija del encargo ni las notas de PhootFlow."""
    m = next(m for m in rec["messages"] if m["role"] == "user")
    c = m["content"] if isinstance(m["content"], str) else " ".join(p.get("text", "") for p in m["content"])
    return c.split("\n", 1)[-1].split("\n\nNota de PhootFlow")[0]


def _report(out, stats, rejected, close, tries, turns_per, secs) -> dict:
    firsts = [r for r in out if r["step"] == 0]
    asks = [_ask(r) for r in firsts]
    tri = [X.trigrams(a) for a in asks]
    near = 0
    for i in range(len(tri)):
        for j in range(i + 1, len(tri)):
            if X._jac(tri[i], tri[j]) > 0.6:
                near += 1
    words = collections.Counter(w for a in asks for w in X.words(a))
    chars = [len(json.dumps(r, ensure_ascii=False)) for r in out]
    return {"errands": len(firsts), "examples": len(out), "tried": tries, "too_close_to_exam": close,
            "rejected": dict(rejected.most_common()), "tags": dict(stats.most_common()),
            "turns_mean": round(sum(turns_per) / max(1, len(turns_per)), 1),
            "near_duplicate_pairs": near, "distinct_words": len(words),
            "approx_tokens_mean": round(sum(chars) / max(1, len(chars)) / 3.5),
            "approx_tokens_max": round(max(chars or [0]) / 3.5), "seconds": round(secs, 1)}


def report_md(rep: dict) -> str:
    L = [f"# Ejemplos de Graphics, Flow y Vector · {rep['errands']} encargos, {rep['examples']} turnos", "",
         f"- Probadas {rep['tried']}; descartadas por parecerse al examen: {rep['too_close_to_exam']}.",
         f"- Turnos por encargo: {rep['turns_mean']} de media. Tokens por turno (aprox.): "
         f"{rep['approx_tokens_mean']} de media, {rep['approx_tokens_max']} como mucho.",
         f"- Palabras distintas en las peticiones: {rep['distinct_words']}; parejas casi iguales: "
         f"{rep['near_duplicate_pairs']}.", f"- Tiempo: {rep['seconds']} s.", "", "## Variedad", ""]
    L += [f"- {k}: {v}" for k, v in rep["tags"].items()]
    L += ["", "## Descartadas", ""] + ([f"- {k}: {v}" for k, v in rep["rejected"].items()] or ["- ninguna"])
    return "\n".join(L) + "\n"


def save(result: dict, folder: str) -> str:
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "ejemplos.jsonl")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for rec in result["examples"]:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with open(os.path.join(folder, "informe.json"), "w", encoding="utf-8") as f:
        json.dump(result["report"], f, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "informe.md"), "w", encoding="utf-8") as f:
        f.write(report_md(result["report"]))
    return p
