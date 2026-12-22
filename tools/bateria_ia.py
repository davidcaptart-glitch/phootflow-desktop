"""Pasa la batería de encargos de la IA de un módulo con el proveedor y la clave de Ajustes (D-250).

    python tools/bateria_ia.py graphics            # cuesta dinero: unas llamadas al proveedor elegido
    python tools/bateria_ia.py graphics --falso    # sin red, con el proveedor de prueba (no aprueba nada)

Escribe el informe en pantalla y, si pasa, lo apunta en %APPDATA%\\PhootFlow\\ia\\baterias.json con la huella de las
herramientas de ahora. Lo lanza la persona: nunca un proceso automático.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main(argv):
    module = argv[1] if len(argv) > 1 else "graphics"
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication([])
    from ai_system import battery as BT
    from ai_system import budget as BU
    from ai_system import entry as EN
    from ai_system import providers as PV
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    if "--falso" in argv:                       # en una carpeta aparte: nada toca tus ajustes ni tus encargos
        import tempfile
        cfg = tempfile.mkdtemp(prefix="phootflow_bateria_")
        BU.Budget(cfg).set_limits(1.0, 10.0)
        prov, save = PV.FakeProvider([]), False
    else:
        prov, save = EN.provider_for(QSettings("PhootFlow", "PhootFlow"), cfg), True
        if prov is None:
            print("Falta la clave del proveedor en Ajustes › IA y modelos.")
            return 1
        if not BU.Budget(cfg).configured():
            print("Faltan los topes de gasto en Ajustes › IA y modelos.")
            return 1
    rep = BT.run(cfg, module, prov, save=save)
    for c in rep["cases"]:
        print(("BIEN " if c["ok"] else "MAL  ") + c["id"], f"pasos {c['steps']}", f"preguntas {c.get('asked', 0)}",
              c.get("size", ""), BU.money(c.get("spent", 0)),
              "; ".join(c["why"]))
    print("APROBADA" if rep["passed"] else "NO APROBADA", "· gasto", BU.money(rep["spent"]))
    return 0 if rep["passed"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
