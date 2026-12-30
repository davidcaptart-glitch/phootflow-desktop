"""Arranque de PhootFlow Visor: `pythonw phootflow_visor.py <archivo>` (en el .exe, `PhootFlow.exe --visor <archivo>`).

No importa nada del programa: solo el paquete `visor`. Otras órdenes, sin ventana: `--registrar` y `--quitar` ponen y quitan
el Visor de «Abrir con» de Windows; `--formatos` abre la pregunta de qué archivos abre."""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # como en app.py: antes de numpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--visor-lector" in argv:
        from visor.worker import main as run
        return run()
    if "--registrar" in argv or "--quitar" in argv:
        from visor import assoc
        return 0 if (assoc.register() if "--registrar" in argv else assoc.unregister()) else 1
    from visor.main import run
    return run(argv)


if __name__ == "__main__":
    sys.exit(main())
