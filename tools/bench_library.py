"""Mide LIBRARY con una sesión sintética de N fotos (por defecto 10 000; 1 de cada 5 descartada, el resto con su
JPG de Entrega/Color). Archivos vacíos en una carpeta temporal que se borra al acabar; no toca tu catálogo.

    python tools/bench_library.py [N]
"""
import os, sys, json, time, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from library import catalog as C, modules as M, adapters as A, sessions as LS
N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
tmp = temporales.carpeta("pf_medir_"); cfg = os.path.join(tmp, "cfg"); os.makedirs(cfg)
ses = os.path.join(tmp, "Boda"); out = os.path.join(ses, "Editadas"); work = os.path.join(out, ".phootflow")
os.makedirs(work); os.makedirs(os.path.join(out, "Entrega", "Color"))
rows = {}; rev = {}
for i in range(N):
    n = f"IMG_{i:05d}.ARW"; rows[n] = {"sig": 1, "data": {"when": "2026-06-01T12:00:00"}}
    keep = i % 5 != 0; rev[n] = {"keep": keep, "reviewed": True}
    if keep:
        open(os.path.join(out, "Entrega", "Color", f"IMG_{i:05d}.jpg"), "wb").close()
    open(os.path.join(ses, n), "wb").close()
json.dump(rows, open(os.path.join(work, "analisis.json"), "w")); json.dump(rev, open(os.path.join(work, "revision.json"), "w"))
M.add_session(cfg, ses)
t = time.time(); cat = C.Catalog.for_cfg(cfg); print("open", round(time.time()-t, 2))
t = time.time(); cat.refresh(); print("refresh 1", round(time.time()-t, 2))
t = time.time(); cat.refresh(); print("refresh 2 (caché)", round(time.time()-t, 2))
ref = A.session_ref(ses)
t = time.time(); d = LS.sheet(cat, ref); print("sheet", round(time.time()-t, 2), len(d["edited"]), d["discarded"])
from PySide6.QtWidgets import QApplication
import library_ui as LU
app = QApplication([])
t = time.time(); scr = LU.LibraryScreen(cfg, None, catalog=cat); scr.sync_refresh = True; print("screen", round(time.time()-t, 2))
app.processEvents(); t = time.time(); scr.show_entity(ref); print("show session", round(time.time()-t, 2)); t = time.time(); [scr.board.session.grid.want_visible() for _ in range(1)]; print("visible thumbs", round(time.time()-t, 3), len(scr.board.session.grid.visible_ids()))
t = time.time(); scr.go("explore"); app.processEvents(); print("explore", round(time.time()-t, 2))
t = time.time(); scr.tree.fill(ref); print("tree", round(time.time()-t, 2))
scr.shutdown(); cat.close(); shutil.rmtree(tmp, ignore_errors=True)
