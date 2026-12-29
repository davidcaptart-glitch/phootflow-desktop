"""Práctica de noche en el PC (29-12-2026): el propio modelo intenta encargos inventados y PhootFlow puntúa.

Por cada petición inventada de Graphics (`requests.make`, con los mismos filtros que `build.generate`: nada del
examen ni parecido, `exam.too_close`, nada del juego apartado ni de días anteriores, nada repetido):
1. el modelo del PC lo intenta hasta `attempts` veces por el encargo de verdad (`battery.run_case`: el bucle del
   modelo pequeño, el motor de Graphics y la comprobación);
2. el primer intento **utilizable** (`exam.usable`) y **sin llamadas mal hechas** se guarda tal cual: sus turnos, en
   el formato que se aprende en Kaggle, con `source = "propio"`;
3. si ningún intento sale, lo arregla nuestro código: el recorrido del profesor (`teacher.Teacher`, código de
   PhootFlow) sobre la misma petición, con `source = "profesor"`, solo si sale utilizable.

Nunca entran respuestas de otra IA (D-178): solo las del propio modelo que salen bien y las de nuestro profesor. Nada
con rutas del equipo. Lo que sale del modelo afinado en Kaggle sigue siendo de uso personal, no comercial (D-362).
"""
from __future__ import annotations

import collections
import json
import random
import re
import time

import temporales as T
from ai_system import exam as X
from ai_system.train import build as B
from ai_system.train import requests as RQ
from ai_system.train import teacher as TC

ATTEMPTS = 3            # intentos del modelo por encargo
SECONDS_PER_TRY = 62    # lo que tardó de media un encargo del examen de Graphics con el 4B (25-12-2026: 2 845 s / 46)


def per_night(hours: float, attempts: int = ATTEMPTS, success: float = 0.15,
              seconds: float = SECONDS_PER_TRY) -> int:
    """Cuántos encargos caben en `hours` horas, si cada intento tarda `seconds` y sale bien con probabilidad
    `success` (se para en el primero que sale). El profesor tarda segundos: no cuenta."""
    tries = sum((1 - success) ** k for k in range(attempts))        # intentos esperados por encargo
    return int(hours * 3600 / (tries * seconds))


class _Recorder:
    """Envuelve el proveedor del PC: lo que pidió cada turno y lo que contestó, para guardarlo si sale bien."""

    def __init__(self, provider):
        self.provider = provider
        self.pairs: list = []
        self._send = provider.send

        def send(req, cancel=None):
            t = self._send(req, cancel)
            self.pairs.append((req, t))
            return t
        provider.send = send

    def start(self):
        self.pairs = []

    def close(self):
        self.provider.send = self._send


def _clean(recs: list, work: str) -> bool:
    raw = json.dumps(recs, ensure_ascii=False)
    return work not in raw and not re.search(r"[A-Za-z]:\\\\|/Users/|AppData", raw)


def practice(n: int, provider, seed: int = 1229, attempts: int = ATTEMPTS, avoid=(), hours: float = 0.0,
             focus: dict | None = None, on_item=None, work: str = "") -> dict:
    """Hasta `n` encargos (o hasta `hours` horas). `provider` = el del PC (`local_api.Local`), ya listo."""
    from ai_system import battery as BT
    from ai_system import budget as BU
    from ai_system import providers as PV
    rng = random.Random(seed)
    fmt = B._Format()
    avoid_tri = [X.trigrams(a) for a in avoid]
    avoid_keys = {B._key(a) for a in avoid}
    own = not work
    work = work or T.carpeta("phootflow-practica-")
    BU.Budget(work).set_limits(1000.0, 10000.0)
    rec = _Recorder(provider)
    out, seen = [], set()
    stats = collections.Counter()
    tries_used = collections.Counter()
    t0, tries = time.time(), 0
    try:
        while len({r["errand"] for r in out}) < n and tries < n * 4:
            if hours and time.time() - t0 > hours * 3600:
                stats["parada por la hora"] += 1
                break
            tries += 1
            spec = RQ.make(rng, focus)
            k = B._key(spec.text)
            if k in avoid_keys or any(X._jac(X.trigrams(spec.text), a) > B.AVOID_MAX for a in avoid_tri):
                stats["descartada: como una apartada"] += 1
                continue
            if k in seen or X.too_close(spec.text):
                stats["descartada: repetida o parecida al examen"] += 1
                continue
            seen.add(k)
            case = spec.case(tries)
            got, source, used = None, "", 0
            for a in range(attempts):
                used = a + 1
                rec.start()
                try:
                    r = BT.run_case(work, case, provider, module="graphics")
                except Exception as e:  # noqa: BLE001
                    stats[f"intento caído: {type(e).__name__}"] += 1
                    continue
                if X.usable(r) and not r.get("bad_calls") and not r.get("unknown"):
                    recs = [fmt.record(q, t) for q, t in rec.pairs]
                    if _clean(recs, work):
                        got, source = recs, "propio"
                        break
            if got is None:                                   # lo arregla nuestro código
                pairs = []
                teacher = TC.Teacher(spec, random.Random(rng.random()))

                def fn(req, teacher=teacher, pairs=pairs):
                    t = teacher(req)
                    pairs.append((req, t))
                    return t
                prof = PV.FakeProvider(fn=fn)
                prof.small = True
                prof.id, prof.default_model = "local", "maestro"
                prof.models = {"maestro": PV.Price(0.0, 0.0, 0.0, 0.0, "en tu equipo")}
                try:
                    r = BT.run_case(work, case, prof, module="graphics")
                    if X.usable(r) and not r.get("bad_calls") and not r.get("unknown"):
                        recs = [fmt.record(q, t) for q, t in pairs]
                        if _clean(recs, work):
                            got, source = recs, "profesor"
                except Exception as e:  # noqa: BLE001
                    stats[f"profesor caído: {type(e).__name__}"] += 1
            if got is None:
                stats["sin ejemplo"] += 1
                continue
            eid = len({x["errand"] for x in out}) + 1
            for i, x in enumerate(got):
                x.update(errand=eid, step=i, of=len(got), tags=spec.tags, source=source, attempts=used)
                out.append(x)
            stats["de " + source] += 1
            tries_used[used if source == "propio" else "ninguno"] += 1
            if on_item:
                on_item(eid, spec, source, used)
    finally:
        rec.close()
        if own:
            T.quitar(work)
    secs = time.time() - t0
    firsts = [r for r in out if r["step"] == 0]
    return {"examples": out, "report": {
        "errands": len(firsts), "examples": len(out), "tried": tries, "seconds": round(secs, 1),
        "own": stats["de propio"], "teacher": stats["de profesor"],
        "own_share": round(stats["de propio"] / max(1, len(firsts)), 3),
        "first_success_at": {str(k): v for k, v in sorted(tries_used.items(), key=str)},
        "seconds_per_errand": round(secs / max(1, len(firsts)), 1), "notes": dict(stats)}}


def report_md(rep: dict) -> str:
    return "\n".join([
        f"# Práctica de noche · {rep['errands']} encargos, {rep['examples']} turnos", "",
        f"- Salieron bien del propio modelo: {rep['own']} ({rep['own_share']:.0%}); arreglados por el profesor: "
        f"{rep['teacher']}.",
        f"- Primer intento bueno: {rep['first_success_at']}.",
        f"- {rep['seconds']:.0f} s en total, {rep['seconds_per_errand']} s por encargo.", "",
        "## Notas", ""] + [f"- {k}: {v}" for k, v in rep["notes"].items()]) + "\n"
