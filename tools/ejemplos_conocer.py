"""Ejemplos de «conocer» el ecosistema (D-550): dónde se hace cada cosa, qué espacio hay, con qué se sigue, qué
llegará y qué no hace PhootFlow, con y sin licencia (`ai_system/train/know_teacher.py`).

    python tools/ejemplos_conocer.py [--n 500]

Escribe en `%APPDATA%\\PhootFlow\\ia\\kaggle\\proximos\\` (no en `subir\\`): `conocer-entrenar-<día>.jsonl` y
`conocer-apartado.jsonl`, el examen (preguntas que nunca salen al entrenar; se hace una vez y no se pisa). Sin fotos ni
datos de nadie: todo sale de las fichas, del catálogo y de lo escrito a mano en el profesor. Nada sale del equipo.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rehacer_ejemplos_ia import _arg, _low_priority  # noqa: E402


def _spread(examples: list) -> dict:
    c = collections.Counter()
    for e in examples:
        if e["step"] != 1:
            continue
        for m in e["messages"]:
            if m["role"] == "tool":
                d = json.loads(m["content"])
                c[d.get("target") or d.get("kind")] += 1
    return dict(c.most_common())


def _check(examples: list) -> int:
    from ai_system.train import know_teacher as K
    bad = 0
    for e in examples:
        if e["step"] == 1:
            res = [json.loads(m["content"]) for m in e["messages"] if m["role"] == "tool"]
            bad += bool(K.grade(e["messages"][-1]["content"], res))
    return bad


def main(argv) -> int:
    _low_priority()
    from ai_system.train import daily as D, know_teacher as K
    day = time.strftime("%Y-%m-%d")
    out = os.path.join(os.environ["APPDATA"], "PhootFlow", "ia", "kaggle", "proximos")
    os.makedirs(out, exist_ok=True)
    n = int(_arg(argv, "--n", "500"))
    path = os.path.join(out, "conocer-apartado.jsonl")
    if not os.path.exists(path):
        ap = K.generate(200, seed=550_001, apartado=True)
        D._write_jsonl(path, ap["examples"])
        print("Apartado:", ap["report"], "· se contradice:", _check(ap["examples"]))
        print("  reparto:", _spread(ap["examples"]))
    tr = K.generate(n, seed=int(day.replace("-", "")) % 1_000_003)
    D._write_jsonl(os.path.join(out, f"conocer-entrenar-{day}.jsonl"), tr["examples"])
    print("Entrenar:", tr["report"], "· se contradice:", _check(tr["examples"]))
    print("  reparto:", _spread(tr["examples"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
