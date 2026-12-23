"""Pasa la batería de encargos de la IA de un módulo con el proveedor y la clave de Ajustes (D-250).

    python tools/bateria_ia.py graphics            # cuesta dinero: unas llamadas al proveedor elegido
    python tools/bateria_ia.py graphics --falso    # sin red, con el proveedor de prueba (no aprueba nada)
    python tools/bateria_ia.py flow --local        # la IA del equipo (PHOOTFLOW_IA_LOCAL): cuesta 0, no aprueba nada

Escribe el informe en pantalla y, si pasa, lo apunta en %APPDATA%\\PhootFlow\\ia\\baterias.json con la huella de las
herramientas de ahora. Lo lanza la persona: nunca un proceso automático.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Sin las fuentes de Windows, «offscreen» pinta y mide con una de respaldo: los textos no caben como en PhootFlow y la
# comprobación no ve fuentes que faltan (el banco del 23/12 se pasó así). Las mismas que las pruebas (tests/_qt_env).
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def main(argv):
    module = argv[1] if len(argv) > 1 else "graphics"
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication([])
    from PySide6.QtGui import QFontDatabase
    if not QFontDatabase.families():
        print("Qt no ve ninguna fuente: el resultado no se parecería a PhootFlow. Pon QT_QPA_FONTDIR o "
              "QT_QPA_PLATFORM=windows.")
        return 2
    from ai_system import battery as BT
    from ai_system import budget as BU
    from ai_system import entry as EN
    from ai_system import providers as PV
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    server = None
    if "--falso" in argv:                       # en una carpeta aparte: nada toca tus ajustes ni tus encargos
        import tempfile
        cfg = tempfile.mkdtemp(prefix="phootflow_bateria_")
        BU.Budget(cfg).set_limits(1.0, 10.0)
        prov, save = PV.FakeProvider([]), False
    elif "--local" in argv:                     # la IA del equipo, en una carpeta aparte; solo mide, no aprueba
        import tempfile
        from ai_system import local_api as LA
        if not LA.installed(cfg):
            print("La IA del equipo no está: pon PHOOTFLOW_IA_LOCAL con la carpeta del programa y el modelo.")
            return 1
        cfg = tempfile.mkdtemp(prefix="phootflow_bateria_")
        BU.Budget(cfg).set_limits(1.0, 10.0)
        server = LA.LlamaServer(cfg, idle=0)
        prov, save = LA.Local(server, cfg), False
    else:
        prov, save = EN.provider_for(QSettings("PhootFlow", "PhootFlow"), cfg), True
        if prov is None:
            print("Falta la clave del proveedor en Ajustes › IA y modelos.")
            return 1
        if not BU.Budget(cfg).configured():
            print("Faltan los topes de gasto en Ajustes › IA y modelos.")
            return 1
    try:
        rep = BT.run(cfg, module, prov, save=save)
    finally:
        if server is not None:
            server.stop()
    print("Encargos en", cfg)
    for c in rep["cases"]:
        print(("BIEN " if c["ok"] else "MAL  ") + c["id"], f"pasos {c['steps']}", f"preguntas {c.get('asked', 0)}",
              c.get("size", ""), BU.money(c.get("spent", 0)),
              "; ".join(c["why"]))
    print("APROBADA" if rep["passed"] else "NO APROBADA", "· gasto", BU.money(rep["spent"]))
    return 0 if rep["passed"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
