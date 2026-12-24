"""Lleva las posturas de ILLUSTRATION STUDIO al esqueleto común y las guarda ya calculadas (`assets/illustration/posturas_3d.json`).

    python tools/crear_posturas_ilustracion.py      # necesita el cuerpo común en el equipo; se repite si cambian las posturas o `body.fit`
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from illustration import anatomy as AN  # noqa: E402
from illustration import body as BO  # noqa: E402


def build() -> dict:
    out = {}
    for p in AN.poses():
        for q in (p, AN.mirror(p)):
            out[BO.key_of(q)] = BO._fit(BO.key_of(q), None)
    return out


if __name__ == "__main__":
    path = os.path.join(AN.ASSETS, "posturas_3d.json")
    data = {"_nota": "Se genera con tools/crear_posturas_ilustracion.py: no se edita a mano.", "posturas": build()}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(len(data["posturas"]), "posturas en", path)
