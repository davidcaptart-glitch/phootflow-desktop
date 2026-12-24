"""Mide LIBRARY · dónde está cada archivo (lámina LibraryNube) en la ventana real del Shell, aislada, a 1366 px, con
una sesión sintética de N fotos (10 000 por defecto) en modo híbrido con el Drive simulado: parte subidas, parte
liberadas (solo en la nube), una en conflicto, unas que faltan. Mide el parón más largo de la ventana (el mayor hueco
entre dos vueltas de un temporizador de 10 ms) en cada paso; el objetivo es no pasar de 0,3 s.

    python tools/medir_library_nube.py [N] [--capturas carpeta]
    python tools/medir_library_nube.py [N] --sin-nube     # lo mismo sin almacenamiento: lo que es de LIBRARY
    python tools/medir_library_nube.py [N] --perfil       # cuánto tarda en la ventana cada respuesta del hilo

Archivos pequeños en una carpeta temporal que se borra al acabar; nada sale a la red ni toca tus datos.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402
aislar.activate()
import temporales  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
N = int(ARGS[0]) if ARGS else 10000
SHOTS = sys.argv[sys.argv.index("--capturas") + 1] if "--capturas" in sys.argv else ""
LIMIT = 0.3
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def main() -> int:
    import app as A
    from PySide6.QtCore import QElapsedTimer, QTimer
    from PySide6.QtWidgets import QApplication
    import theme as T
    from library import modules as M
    from storage import config as SC
    from storage import registry as RG
    from storage import status as ST
    from storage import sync as SY
    from storage.providers.base import Account
    from storage.providers.gdrive import GoogleDriveProvider
    from tests.test_storage_gdrive import FakeDrive

    cfg = A.CFG_DIR
    tmp = temporales.carpeta("pf_nube_")
    ses = os.path.join(tmp, "Boda Marta y Javier")
    out = os.path.join(ses, "Editadas")
    work = os.path.join(out, ".phootflow")
    deliv = os.path.join(out, "Entrega", "Color")
    os.makedirs(work)
    os.makedirs(deliv)
    rows, rev, files = {}, {}, []
    for i in range(N):
        n = f"DSC{i:05d}"
        rows[n + ".ARW"] = {"sig": 1, "data": {"when": "2026-09-14T12:00:00"}}
        rev[n + ".ARW"] = {"keep": True, "reviewed": True}
        p = os.path.join(deliv, n + ".jpg")
        with open(p, "wb") as f:
            f.write(n.encode())
        files.append(p)
        with open(os.path.join(ses, n + ".ARW"), "wb") as f:
            f.write(b"raw" + n.encode())
    json.dump(rows, open(os.path.join(work, "analisis.json"), "w"))
    json.dump(rev, open(os.path.join(work, "revision.json"), "w"))
    M.add_session(cfg, ses)
    # ---- almacenamiento híbrido con el Drive simulado
    conf = SC.default_config()
    conf["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Mi Drive", "root": ""})
    SC.add_rule(conf, "global", category="*", account="drive", mode="share" if "--sin-nube" in sys.argv else "hybrid")
    SC.save(cfg, conf)
    fake = FakeDrive()
    reg = RG.Registry(os.path.join(cfg, "almacenamiento", "registro.db"))
    q = SY.SyncQueue(cfg, reg, providers=lambda a: GoogleDriveProvider(Account(a, "gdrive", root="root"), drive=fake),
                     trash=lambda ps: [os.remove(p) for p in ps], machine="ESTUDIO")
    st = ST.Storage(cfg, queue=q)
    ST.Storage._shared[os.path.normcase(os.path.abspath(cfg))] = st
    t = time.time()
    up = files[: N * 4 // 10]
    st.request("upload", up, base=ses)
    q.run_all()
    st.request("free_local", up[: N // 10])
    q.run_all()
    os.remove(files[-1])
    os.remove(files[-2])
    print(f"preparar almacenamiento: {N} archivos, {len(up)} subidos, {N // 10} liberados  "
          f"{time.time() - t:.1f} s")
    # ---- la ventana real
    qa = QApplication.instance() or QApplication([])
    qa.setStyleSheet(T.QSS)
    A.Shell.remember_start = False
    sh = A.Shell()
    sh.resize(1366, 768)
    sh.show()
    gaps = {"max": 0.0}
    clock = QElapsedTimer()
    clock.start()
    last = [clock.elapsed()]

    def tick():
        now = clock.elapsed()
        gaps["max"] = max(gaps["max"], (now - last[0]) / 1000.0)
        last[0] = now
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(tick)
    timer.start()
    results = []

    def settle(secs=1.0, until=None):
        end = time.time() + secs
        while time.time() < end:
            qa.processEvents()
            if until and until():
                break
            time.sleep(0.005)

    def step(name, fn, secs=1.5, until=None):
        settle(0.3)
        gaps["max"] = 0.0
        last[0] = clock.elapsed()
        t0 = time.time()
        prof = None
        if "--perfil-paso" in sys.argv and name.startswith(sys.argv[sys.argv.index("--perfil-paso") + 1]):
            import cProfile
            prof = cProfile.Profile()
            prof.enable()
        fn()
        settle(secs, until)
        if prof is not None:
            import pstats
            prof.disable()
            pstats.Stats(prof).sort_stats("tottime").print_stats(12)
        results.append((name, gaps["max"], time.time() - t0))
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            sh.grab().save(os.path.join(SHOTS, f"{len(results):02d}.png"))

    import shell_wiring as SW
    settle(1.5)
    step("abrir Library", lambda: SW.show_library(sh), 4,
         until=lambda: getattr(sh, "library_screen", None) is not None and not sh.library_screen._refresher)
    scr = sh.library_screen
    settle(30, until=lambda: scr._refresher is None or not scr._refresher.isRunning())
    cloud = scr.cloud
    if "--perfil" in sys.argv:                 # cuánto tarda en la ventana cada respuesta del hilo
        orig = cloud._done

        def timed(tag, res, _o=orig):
            t0 = time.perf_counter()
            _o(tag, res)
            dt = time.perf_counter() - t0
            if dt > 0.05:
                print(f"  ventana: «{tag}» {dt:.2f} s")
        cloud.worker.done.disconnect()
        cloud.worker.done.connect(timed)
        ro = scr.refresh_results

        def rr(_o=ro):
            import cProfile
            import pstats
            pr = cProfile.Profile()
            t0 = time.perf_counter()
            pr.enable()
            _o()
            pr.disable()
            print(f"  refresh_results {time.perf_counter() - t0:.2f} s")
            pstats.Stats(pr).sort_stats("cumulative").print_stats(14)
        scr.refresh_results = rr
    off = "--sin-nube" in sys.argv
    step("Explorar (2000 fichas y su estado)", lambda: scr.go("explore"), 8,
         until=lambda: off or (cloud.on and len(cloud.statuses) >= min(N, 2000)))
    for key in ("cloud", "here", "missing", "all"):
        step(f"filtro «{key}»", lambda k=key: cloud.set_filter(k), 0.6)
    sb = scr.results.verticalScrollBar()
    step("desplazarse por la rejilla", lambda: [sb.setValue(sb.maximum() * k // 10) or qa.processEvents()
                                               for k in range(11)], 2)
    aid = next(iter(cloud.statuses or cloud.paths))
    step("elegir una ficha", lambda: scr.pick_asset(aid), 1)
    if not off:
        step("Liberar espacio…", cloud.open_free, 1)
        step("volver", cloud.back, 3)
    worst = max(r[1] for r in results)
    print(f"\n{'paso':<44}{'parón':>10}{'total':>10}")
    for name, gap, total in results:
        print(f"{name:<44}{gap:>9.2f}s{total:>9.1f}s{'   <- más de 0,3 s' if gap > LIMIT else ''}")
    print(f"\nEl parón más largo: {worst:.2f} s ({'bien' if worst <= LIMIT else 'MAL'})")
    timer.stop()
    sh.close()
    settle(0.5)
    return 0 if worst <= LIMIT else 1


if __name__ == "__main__":
    sys.exit(main())
