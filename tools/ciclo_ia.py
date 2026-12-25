"""El ciclo diario del modelo propio en Kaggle (D-362), del lado del PC. No toca PhootFlow ni llama a ninguna IA.

    python tools/ciclo_ia.py preparar                         # ejemplos nuevos de hoy en ...\\ia\\kaggle\\subir\\
    python tools/ciclo_ia.py preparar --desde informe.json    # reforzando lo que falló (informe del cuaderno o
                                                              # del examen de tools/examen_ia.py)
    python tools/ciclo_ia.py preparar --flow 0.3 --vector 0.2 # parte de FLOW y de VECTOR (por defecto 0,3 y 0,2)
    python tools/ciclo_ia.py apuntar informe.json [--examen examen.json]   # el día en el registro
    python tools/ciclo_ia.py estado                           # la tabla de días y si conviene cambiar algo

Todo va a %APPDATA%\\PhootFlow\\ia\\kaggle\\. Lo de `subir\\` es lo que se sube a Kaggle como versión nueva del dataset
privado `phootflow-ejemplos` (apartado.jsonl no cambia nunca).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# En Windows, la plataforma de la aplicación (sin abrir ninguna ventana): offscreen ve «Arial Black» o «Bahnschrift
# Light» como estilos de otra fuente y medía esos textos hasta un 27 % distintos (13 de 181 en las plantillas, 25-12-2026).
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Lo que admite cada orden: nombre → cuántos valores lleva detrás. Lo demás se rechaza antes de tocar nada (un
# «--help» que no se conocía regeneró una vez los ejemplos del día con el tamaño por defecto).
OPTIONS = {"preparar": {"--desde": 1, "--n": 1, "--dia": 1, "--flow": 1, "--vector": 1}, "apuntar": {"--examen": 1}, "estado": {}}
POSITIONAL = {"preparar": 0, "apuntar": 1, "estado": 0}


def check_args(argv) -> str:
    """'' si la orden y sus opciones se entienden; si no, qué falla (y no se hace nada)."""
    cmd = argv[1] if len(argv) > 1 else "estado"
    if cmd not in OPTIONS:
        return f"No conozco la orden «{cmd}»."
    rest, pos = argv[2:], 0
    i = 0
    while i < len(rest):
        a = rest[i]
        if a.startswith("-"):
            if a not in OPTIONS[cmd]:
                return f"«{cmd}» no admite «{a}»."
            if i + OPTIONS[cmd][a] >= len(rest) or rest[i + 1].startswith("--"):
                return f"Falta el valor de «{a}»."
            i += 1 + OPTIONS[cmd][a]
            continue
        pos += 1
        i += 1
    if pos != POSITIONAL[cmd]:
        return f"«{cmd}» lleva {POSITIONAL[cmd]} nombre(s) de archivo y le has dado {pos}."
    if cmd == "preparar" and "--n" in rest and not rest[rest.index("--n") + 1].isdigit():
        return "«--n» tiene que ser un número."
    shares = 0.0
    for opt in ("--flow", "--vector"):
        if cmd == "preparar" and opt in rest:
            try:
                v = float(rest[rest.index(opt) + 1])
                if not 0 <= v <= 1:
                    raise ValueError
                shares += v
            except ValueError:
                return f"«{opt}» es la parte de encargos de ese módulo, de 0 a 1 (p. ej. 0.3)."
    if shares > 1:
        return "«--flow» y «--vector» juntos no pueden pasar de 1."
    return ""


def main(argv) -> int:
    wrong = check_args(argv)
    if wrong:
        print(wrong + "\n" + (__doc__ or ""))
        return 2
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
        flow = float(argv[argv.index("--flow") + 1]) if "--flow" in argv else D.FLOW_SHARE
        vector = float(argv[argv.index("--vector") + 1]) if "--vector" in argv else D.VECTOR_SHARE
        info = D.prepare(cfg, day, n=n, focus=focus, flow=flow, vector=vector)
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
