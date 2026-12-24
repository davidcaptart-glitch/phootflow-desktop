"""Genera los ejemplos de entrenamiento de Graphics para afinar un modelo en Kaggle (D-362).

    python tools/ejemplos_ia.py                 # 300 encargos (unos minutos)
    python tools/ejemplos_ia.py --n 600 --semilla 7

Todo inventado por el código (ai_system/train): sin fotos, sin clientes, sin LIBRARY y sin llamar a ninguna IA. Cada
ejemplo se pasa por el encargo de verdad en una carpeta temporal y solo se queda si sale utilizable. No se parece a
ninguna petición del examen (ai_system/exam.py). Sale a %APPDATA%\\PhootFlow\\ia\\ejemplos\\<fecha>\\: ejemplos.jsonl
(lo que se sube a Kaggle) e informe.md (variedad, repetidos y descartes). No toca nada de PhootFlow.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")      # medir los textos como PhootFlow
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def main(argv) -> int:
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 300
    seed = int(argv[argv.index("--semilla") + 1]) if "--semilla" in argv else 362
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from ai_system.train import build as B
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    out = os.path.join(cfg, "ia", "ejemplos", time.strftime("%Y-%m-%d-%H%M"))
    print(f"Generando {n} encargos de Graphics (semilla {seed})…", flush=True)

    def show(i, spec, r):
        if i % 25 == 0:
            print(f"  {i}/{n}", flush=True)
    res = B.generate(n, seed=seed, on_item=show)
    path = B.save(res, out)
    print(B.report_md(res["report"]))
    print("Para Kaggle:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
