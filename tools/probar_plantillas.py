"""Recorre las plantillas del catálogo con el GRAPHICS de verdad (sin enseñar la ventana en la pantalla).

    python tools/probar_plantillas.py [texto del id, o varios con comas] [--guardar <carpeta>]

Con cada una: la ficha «Nuevo desde…» (otro título, otro texto y otra foto), crear, ver cada medida, elegir y cambiar un texto en el
lienzo, exportar PNG y PDF de todo y comprobar que se parecen, guardar, volver a abrir y comprobar que está igual."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import graphics_engine as G  # noqa: E402
import graphics_mytemplates as GT  # noqa: E402
import graphics_versions as GV  # noqa: E402

TITLE, LINE, LAST = "Peñíscola, ¿quién sube?", "Sábado 14 · ¡a las 19:30!", "Cambiado en el lienzo"
DIFF = 9.0                                                                                   # lo que pueden separarse de media PNG y PDF (0-255)


def _pdf(path):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    out = [np.asarray(p.render(scale=1).to_pil().convert("RGB")) for p in doc]
    doc.close()
    return out


def _outside(v: dict) -> list:
    """Los textos que se salen de la página."""
    import template_check as TC
    out = []
    for e in v["elements"]:
        if e["type"] == "text" and not e.get("hidden") and e["text"].strip():
            x, y, w, h = TC.ink(e)
            if x < -2 or y < -2 or x + w > v["w"] + 2 or y + h > v["h"] + 2:
                out.append(e["name"])
    return out


def one(view, t: dict, photo: str, folder: str) -> list:
    import graphics_mytemplates_ui as GTU
    import graphics_versions_ui as GVU
    app, bad = QApplication.instance(), []
    dlg = GTU.UseDialog(view, t)
    dlg.setAttribute(Qt.WA_DontShowOnScreen)
    dlg.show()
    app.processEvents()
    dlg.e_title.setText(TITLE)
    if dlg.info:
        dlg.info[0].setText(LINE)
    for i in dlg.photos:
        dlg.photos[i] = photo
    dlg.create()
    d = view.d
    texts = [e["text"] for p in d["pages"] for e in p["elements"] if e["type"] == "text"]
    bad += [f"no está el {n}" for n, x in (("título", TITLE), ("texto", LINE)) if x not in texts]
    if any(e.get("locked") for p in d["pages"] for e in p["elements"]):
        bad.append("hay algo bloqueado")
    font = {e["id"]: e["font"] for p in d["pages"] for e in p["elements"] if e["type"] == "text"}
    for e in (e for p in d["pages"] for e in p["elements"] if e["type"] == "text"):
        if QFontInfo(G.text_font(e)).family() != e["font"]:
            bad.append(f"{e['name']}: sale con {QFontInfo(G.text_font(e)).family()} y no con {e['font']}")
    for x in d.get("versions") or []:                                                        # cada medida, en el lienzo
        GVU.switch(view, x["id"])
        app.processEvents()
        if (view.d["w"], view.d["h"]) != (x["w"], x["h"]):
            bad.append(f"{x['name']}: el lienzo no cambia de medida")
    if d.get("versions"):
        GVU.switch(view, GV.MAIN)
    pick = next(e for e in view.d["elements"] if e["type"] == "text" and e.get("role") == "info")
    view.canvas.scene().clearSelection()
    view.items[pick["id"]].setSelected(True)                                                 # elegirlo enseña sus propiedades: no debe cambiar nada
    app.processEvents()
    view.set_prop(pick, "text", LAST, True)
    view.commit()
    now = {e["id"]: e["font"] for p in view.d["pages"] for e in p["elements"] if e["type"] == "text"}
    if now != font:
        bad.append("elegir un texto le cambia la letra")
    d = GV.stored(view.d) if view.d.get("version_active") else view.d
    cache = G.ImageCache()
    for vid, name in [(GV.MAIN, "principal")] + [(x["id"], x["name"]) for x in d.get("versions") or []]:
        doc = GV.view(d, vid)
        base = os.path.join(folder, f"{t['id']}-{name}".replace(":", "-"))
        for n, pg in enumerate(G.page_views(doc)):
            out = _outside(pg)
            if out:
                bad.append(f"{name}, página {n + 1}: se sale {', '.join(out)}")
        k = 1000 / max(doc["w"], doc["h"])
        G.export_raster(doc, base + ".png", cache, k)
        G.export_pdf(doc, base + ".pdf", cache, bleed_mm=0, marks=False, res=150)
        pngs = [base + ".png"] if os.path.isfile(base + ".png") else [f"{base}-{n + 1}.png" for n in range(len(doc["pages"]))]
        pages = _pdf(base + ".pdf")
        if len(pages) != len(doc["pages"]):
            bad.append(f"{name}: el PDF tiene {len(pages)} páginas")
        for f, b in zip(pngs, pages):
            a = cv2.cvtColor(cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            b = cv2.resize(b, (250, round(250 * a.shape[0] / a.shape[1])), interpolation=cv2.INTER_AREA)
            q = float(np.abs(cv2.resize(a, b.shape[1::-1], interpolation=cv2.INTER_AREA).astype(float) - b).mean())
            if q > DIFF:
                bad.append(f"{name}: el PDF no se parece al PNG ({q:.0f})")
            if a.std() < 3:
                bad.append(f"{name}: sale vacío")
    view.save_now()
    path = view.doc_path()
    was = GV.stored(view.d) if view.d.get("version_active") else view.d
    view.load_design(G.load(path))
    keep = ("elements", "bg")
    if [{k: p[k] for k in keep} for p in view.d["pages"]] != [{k: p[k] for k in keep} for p in was["pages"]] or view.d.get("versions") != was.get("versions"):
        bad.append("al volver a abrirlo no está igual")
    return bad


def main(only="", keep=""):
    import graphics
    import theme
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    QMessageBox.exec = lambda self: print("AVISO:", self.text())
    view = graphics.GraphicsView(tempfile.mkdtemp())
    view.resize(1600, 950)
    view.setAttribute(Qt.WA_DontShowOnScreen)
    view.show()
    view.open_editor()
    folder = keep or tempfile.mkdtemp()
    os.makedirs(folder, exist_ok=True)
    photo = os.path.join(folder, "mi foto.jpg")
    g = np.linspace(40, 220, 900, dtype=np.uint8)
    im = np.dstack([np.tile(g, (1200, 1)), np.full((1200, 900), 120, np.uint8), np.tile(g[::-1], (1200, 1))])
    cv2.imencode(".jpg", im)[1].tofile(photo)
    n, wrong, t0 = 0, 0, time.time()
    for t in GT.catalog():
        if only and not any(x in t["id"] for x in only.split(",")):
            continue
        n += 1
        try:
            bad = one(view, t, photo, folder)
        except Exception as ex:                                                              # una rota no para las demás
            import traceback
            traceback.print_exc()
            bad = [f"se para: {ex}"]
        wrong += bool(bad)
        for b in bad:
            print(f"{t['name']} ({t['id']}): {b}", flush=True)
    print(f"{n} plantillas, {wrong} con avisos, {time.time() - t0:.0f} s")
    view.shutdown()
    return wrong


if __name__ == "__main__":
    a = sys.argv[1:]
    k = a[a.index("--guardar") + 1] if "--guardar" in a else ""
    sys.exit(1 if main(*(x for x in a[:1] if not x.startswith("--")), keep=k) else 0)
