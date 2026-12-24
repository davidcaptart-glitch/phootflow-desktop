"""Pasa el banco fijo de 30 encargos con un proveedor y deja la nota (D-259).

    python tools/banco_ia.py local                  # la IA del equipo: no sale nada, cuesta 0
    python tools/banco_ia.py local --niveles 1 2    # solo los fáciles
    python tools/banco_ia.py local --solo post-cafe
    python tools/banco_ia.py anthropic              # con la clave de Ajustes y el nivel elegido: cuesta dinero
    python tools/banco_ia.py deepseek               # solo pruebas; los encargos con marca van sin marca

La IA del equipo: `PHOOTFLOW_IA_LOCAL` = carpeta con `llama/bin/llama-server.exe` y `modelos/`. El informe (JSON y
Markdown) va a %APPDATA%\\PhootFlow\\ia\\bancos\\. Lo lanza la persona: nunca un proceso automático.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Sin las fuentes de Windows, «offscreen» pinta y mide con una de respaldo: los textos no caben como en PhootFlow y la
# comprobación no ve fuentes que faltan (el banco del 23/12 se pasó así). Las mismas que las pruebas (tests/_qt_env).
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def main(argv):
    pid = argv[1] if len(argv) > 1 else "local"
    levels = [int(x) for x in argv[argv.index("--niveles") + 1:] if x.isdigit()] if "--niveles" in argv else None
    only = argv[argv.index("--solo") + 1:] if "--solo" in argv else None
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PySide6.QtGui import QFontDatabase
    if not QFontDatabase.families():
        print("Qt no ve ninguna fuente: el resultado no se parecería a PhootFlow. Pon QT_QPA_FONTDIR o "
              "QT_QPA_PLATFORM=windows.")
        return 2
    from ai_system import bench as BN
    from ai_system import budget as BU
    from ai_system import entry as EN
    from ai_system import tiers as TI
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    if pid == "local":
        from ai_system import local_api as LA
        if not LA.installed(cfg):
            print("La IA del equipo no está: pon PHOOTFLOW_IA_LOCAL con la carpeta del programa y el modelo.")
            return 1
        work = temporales.carpeta("phootflow_banco_")       # encargos aparte: nada toca los tuyos
        BU.Budget(work).set_limits(1.0, 10.0)
        server = LA.LlamaServer(work, idle=0)
        prov = LA.Local(server, work)
        memory = server.memory_mb
    else:
        work = cfg
        prov = EN.provider_by_id(pid, cfg)
        if prov is None:
            print(f"Falta la clave de {pid} en Ajustes › IA y modelos.")
            return 1
        if not BU.Budget(cfg).configured():
            print("Faltan los topes de gasto en Ajustes › IA y modelos.")
            return 1
        prov.default_model = TI.model_for(pid, TI.get(QSettings("PhootFlow", "PhootFlow")), prov)
        memory = None

    def show(r):
        print(f"{r['id']:<22} nivel {r['level']}  nota {r['score']:>3}  {r.get('wall', 0):>6} s  "
              f"mal {r.get('bad_calls', 0)}  avisos {r.get('check_warnings', 0)}  {'; '.join(r.get('why', []))[:90]}",
              flush=True)
    try:
        rep = BN.run(work, prov, only=only, levels=levels, on_case=show, memory=memory)
    finally:
        if pid == "local":
            server.stop()
    path = BN.save(cfg, rep)
    with open(path[:-5] + ".md", "w", encoding="utf-8") as f:
        f.write(BN.report_md(rep))
    print(f"\nNota {rep['score']} / 100 · terminados {rep['finished']}/{len(rep['cases'])} · {rep['seconds']} s")
    print("Informe:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
