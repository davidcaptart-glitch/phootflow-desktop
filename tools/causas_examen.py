"""Por qué salen mal los encargos de un examen de la IA: un motivo principal por encargo y cuántas veces sale cada uno.

    python tools/causas_examen.py                      # el último informe de Graphics de %APPDATA%\\PhootFlow\\ia\\examenes
    python tools/causas_examen.py <informe.json>

Solo lee el informe (ids y motivos, ningún contenido de proyectos). El orden de CAUSES es la prioridad: la primera
que encaja es la principal (lo que impide terminar va antes que lo que falta en el diseño).
"""
import collections
import glob
import json
import os
import re
import sys

CAUSES = (   # (clave, nombre, regla sobre el encargo)
    ("tools", "herramientas mal llamadas: se rinde sin diseño",
     lambda c, w: "no consigue usar bien las herramientas" in w or "no hay diseño" in w),
    ("font", "fuente no instalada: no le deja terminar", lambda c, w: "falta la fuente" in w),
    ("sample", "queda texto de ejemplo de la plantilla", lambda c, w: "texto de ejemplo" in w),
    ("size", "medida o soporte equivocado", lambda c, w: bool(re.search(r"tamaño .* no |medida .*no es ninguna", w))),
    ("pages", "menos páginas de las pedidas", lambda c, w: "páginas, no" in w),
    ("data", "falta algún dato pedido", lambda c, w: "falta «" in w),
    ("brand", "no usa la marca", lambda c, w: "marca" in w),
    ("cannot", "no dice lo que no puede hacer o lo pedido aparte",
     lambda c, w: "no dijo que eso no lo puede hacer" in w or "no lo dijo" in w),
    ("steps", "pasa del tope de pasos", lambda c, w: "pasos (como mucho" in w),
    ("warnings", "más de 2 avisos (sin eso valdría)",
     lambda c, w: c.get("state") != "stopped" and c.get("check_warnings", 0) > 2),
)
NAME = {k: n for k, n, _ in CAUSES}


def causes(case: dict) -> list:
    w = " || ".join(case.get("why") or [])
    return [k for k, _, rule in CAUSES if rule(case, w)] or ["other"]


def classify(report: dict) -> dict:
    fail = [c for c in report["cases"] if not c.get("usable")]
    first, seen, alone = collections.Counter(), collections.Counter(), collections.Counter()
    for c in fail:
        cs = causes(c)
        first[cs[0]] += 1
        seen.update(cs)
        if len(cs) == 1:
            alone[cs[0]] += 1
    stopped = [c for c in fail if c.get("state") == "stopped"]
    return {"total": report["total"], "usable": report["usable"], "finished": report["finished"],
            "bad_calls": report["bad_calls"], "failed": len(fail),
            "first": dict(first), "seen": dict(seen), "alone": dict(alone),
            "stopped": len(stopped), "stopped_by": dict(collections.Counter(causes(c)[0] for c in stopped)),
            "bad_finished": sum(c.get("bad_calls", 0) for c in report["cases"] if c.get("state") != "stopped"),
            "bad_stopped": sum(c.get("bad_calls", 0) for c in stopped),
            "by_case": {c["id"]: causes(c) for c in fail}}


def text(s: dict) -> str:
    out = [f"{s['failed']} de {s['total']} sin valer · útiles {s['usable']} · acabados {s['finished']} · "
           f"llamadas mal {s['bad_calls']} ({s['bad_finished']} en los acabados, {s['bad_stopped']} en los parados)", "",
           "| causa | principal | sale en | única |", "|---|---|---|---|"]
    for k in [k for k, _, _ in CAUSES] + ["other"]:
        if s["seen"].get(k):
            out.append(f"| {NAME.get(k, 'sin motivo')} | {s['first'].get(k, 0)} | {s['seen'][k]} | {s['alone'].get(k, 0)} |")
    out.append(f"\nParados: {s['stopped']} · " + ", ".join(f"{NAME.get(k, k)} {n}" for k, n in s["stopped_by"].items()))
    return "\n".join(out)


def main(argv):
    path = argv[1] if len(argv) > 1 else max(
        glob.glob(os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "ia", "examenes", "graphics-*.json")),
        key=os.path.getmtime)
    with open(path, encoding="utf-8") as f:
        print(text(classify(json.load(f))))


if __name__ == "__main__":
    main(sys.argv)
