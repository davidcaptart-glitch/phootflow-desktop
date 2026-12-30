"""Entrada del .exe: uno solo, firmado una vez, para PhootFlow y para el Visor. Sin las órdenes del Visor, es `app.py`."""
import sys

VISOR = {"--visor", "--visor-lector", "--registrar", "--quitar", "--formatos"}

if __name__ == "__main__":
    if VISOR & set(sys.argv[1:]):
        from phootflow_visor import main
        sys.exit(main())
    if "--video-sacar" in sys.argv:        # el proceso que saca un vídeo (video/export.py): sin ventana
        from video.export_child import main
        sys.exit(main(sys.argv[sys.argv.index("--video-sacar") + 1]))
    if "--music-tocar" in sys.argv:        # el proceso que suena al tocar en Compose (music/live.py): sin ventana
        from music.live_child import main
        sys.exit(main())
    if "--broadcast-mesa" in sys.argv:     # la mesa de Broadcast (broadcast/link.py): cámaras y micrófonos, sin ventana
        from broadcast.desk_child import main
        sys.exit(main(sys.argv[sys.argv.index("--broadcast-mesa") + 1]))
    import app
    app.main()
