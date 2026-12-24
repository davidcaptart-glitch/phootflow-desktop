"""El ciclo diario del modelo propio en Kaggle (D-362), del lado del PC. No toca PhootFlow ni llama a ninguna IA.

    python tools/ciclo_ia.py preparar                         # ejemplos nuevos de hoy en ...\\ia\\kaggle\\subir\\
    python tools/ciclo_ia.py preparar --desde informe.json    # reforzando lo que falló (informe del cuaderno o
                                                              # del examen de tools/examen_ia.py)
    python tools/ciclo_ia.py apuntar informe.json [--examen examen.json]   # el día en el registro
    python tools/ciclo_ia.py estado                           # la tabla de días y si conviene cambiar algo

Todo va a %APPDATA%\\PhootFlow\\ia\\kaggle\\. Lo de `subir\\` es lo que se sube a Kaggle como versión nueva del dataset
privado `phootflow-ejemplos` (apartado.jsonl no cambia nunca).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv) -> int:
    from ai_system.train import daily as D
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    cmd = argv[1] if len(argv) > 1 else "estado"
    if cmd == "preparar":
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        focus = {}
        if "--desde" in argv:
            rep = _load(argv[argv.index("--desde") + 1])
            focus = D.focus_from_kaggle(rep) if "apartado" in rep else D.focus_from_exam(rep)
            print("Refuerzo:", focus or "nada que reforzar")
        n = int(argv[argv.index("--n") + 1]) if "--n" in argv else D.PER_DAY
        day = argv[argv.index("--dia") + 1] if "--dia" in argv else ""
        info = D.prepare(cfg, day, n=n, focus=focus)
        print(f"Hoy ({info['day']}): {info['new']} encargos nuevos, {info['turns']} turnos.")
        print(f"Sube a Kaggle (versión nueva del dataset privado phootflow-ejemplos) {info['zip']} "
              f"({info['zip_mb']} MB; Kaggle lo descomprime: {', '.join(info['files'])}, {info['mb']} MB).")
        return 0
    if cmd == "apuntar":
        rep = _load(argv[2])
        exam = _load(argv[argv.index("--examen") + 1]) if "--examen" in argv else None
        row = D.record(cfg, rep, exam)
        print("Apuntado:", row)
        print("Para mañana: python tools/ciclo_ia.py preparar --desde", argv[2])
        tip = D.advice(D.log(cfg))
        if tip:
            print("\n" + tip)
        return 0
    if cmd == "estado":
        print(D.table_md(D.log(cfg)))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
