"""Ejemplos de «hacer» de un módulo, pasados enteros por el encargo de verdad (D-550): IMPRESIÓN 3D o VECTOR.

    python tools/ejemplos_hacer.py --modulo print3d|vector [--n 150]

Escribe `hacer-<módulo>-<día>.jsonl` en `%APPDATA%\\PhootFlow\\ia\\kaggle\\proximos\\` (no en `subir\\`), sin nada
parecido al juego apartado ni al examen. Solo procesador, con prioridad baja; nada sale del equipo.
"""
from __future__ import annotations

import json
import os
import sys
import time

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
    import free_export as FE
    FE.set_source(lambda: None)                # el 3MF de prueba se escribe sin mirar la licencia (como en las pruebas)
    from ai_system.train import build as B, daily as D
    mod = _arg(argv, "--modulo", "print3d")
    n = int(_arg(argv, "--n", "150"))
    base = os.path.join(os.environ["APPDATA"], "PhootFlow", "ia", "kaggle")
    out = os.path.join(base, "proximos")
    os.makedirs(out, exist_ok=True)
    held_path = os.path.join(base, "subir", D.APARTADO)
    held = D._read_jsonl(held_path) if os.path.exists(held_path) else []
    share = {"print3d": {"print3d": 1.0}, "vector": {"vector": 1.0}}[mod]
    day = time.strftime("%Y-%m-%d")
    r = B.generate(n, seed=int(day.replace("-", "")) % 1_000_003 + len(mod), avoid=D.asks(held), **share,
                   on_item=lambda i, *_a: print(f" {i}", end="", flush=True))
    D._write_jsonl(os.path.join(out, f"hacer-{mod}-{day}.jsonl"), r["examples"])
    rep = r["report"]
    print("\n" + json.dumps({k: rep[k] for k in ("errands", "examples", "tried", "too_close_to_exam", "rejected", "tags",
                                                  "turns_mean", "near_duplicate_pairs", "approx_tokens_mean",
                                                  "approx_tokens_max", "seconds")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
