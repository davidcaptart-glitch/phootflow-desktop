"""Entrada del .exe: uno solo, firmado una vez, para PhootFlow y para el Visor. Sin las órdenes del Visor, es `app.py`."""
import sys

VISOR = {"--visor", "--visor-lector", "--registrar", "--quitar", "--formatos"}

if __name__ == "__main__":
    if VISOR & set(sys.argv[1:]):
        from phootflow_visor import main
        sys.exit(main())
    import app
    app.main()
