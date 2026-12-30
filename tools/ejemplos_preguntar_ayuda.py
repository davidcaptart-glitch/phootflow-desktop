"""Ejemplos de preguntar antes de empezar y de la ayuda de la mascota (§11 de docs/ia_modelo_pequeno.md).

    python tools/ejemplos_preguntar_ayuda.py [--n 120] [--ayuda 600] [--ayuda-apartado 80]

Escribe en `%APPDATA%\\PhootFlow\\ia\\kaggle\\proximos\\` (no en `subir\\`: si van juntos o en otro aprendizaje se decide
aparte): `entrenar-preguntar-<día>.jsonl` (Graphics: falta la fecha y hay que preguntarla, o se dice dónde se usará y
no hay que preguntar; nunca como el apartado ni como el examen), `ayuda-entrenar-<día>.jsonl` y `ayuda-apartado.jsonl`
(la mascota; el apartado se hace una vez y no se pisa). Solo procesador, con prioridad baja; nada sale del equipo.
"""
from __future__ import annotations

import os
import sys
import time

os.environ["PHOOTFLOW_IA_PLANTILLAS"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)

from rehacer_ejemplos_ia import _arg, _low_priority  # noqa: E402


def main(argv) -> int:
    _low_priority()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    import actions as A
    A.load_builtin()
    import graphics_ai_templates as AT
    AT.set_on(True)
    from ai_system.train import build as B, daily as D, help_teacher as H
    day = time.strftime("%Y-%m-%d")
    base = os.path.join(os.environ["APPDATA"], "PhootFlow", "ia", "kaggle")
    out = os.path.join(base, "proximos")
    os.makedirs(out, exist_ok=True)
    n, nh, na = int(_arg(argv, "--n", "120")), int(_arg(argv, "--ayuda", "600")), int(_arg(argv, "--ayuda-apartado", "80"))
    held = D._read_jsonl(os.path.join(base, "subir", D.APARTADO))
    res = B.generate(n, seed=30_12 + n, avoid=D.asks(held), focus={"falta-dato": 5, "sin-preguntar": 5, "vaga": 3},
                     on_item=lambda i, *_a: print(f" {i}", end="", flush=True))
    D._write_jsonl(os.path.join(out, f"entrenar-preguntar-{day}.jsonl"), res["examples"])
    print("\nPreguntar:", {k: res["report"]["tags"].get(k, 0) for k in ("falta-dato", "sin-preguntar", "vaga", "respuesta")},
          "rechazados", res["report"]["rejected"])
    store = H._store()
    path = os.path.join(out, "ayuda-apartado.jsonl")
    if not os.path.exists(path):
        ap = H.generate(na, seed=538_001, apartado=True, store=store)
        D._write_jsonl(path, ap["examples"])
        print("Ayuda, apartado:", ap["report"])
    tr = H.generate(nh, seed=int(day.replace("-", "")) % 1_000_003, store=store)
    D._write_jsonl(os.path.join(out, f"ayuda-entrenar-{day}.jsonl"), tr["examples"])
    print("Ayuda:", tr["report"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
