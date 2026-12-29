"""Trabajos de ejemplo de los espacios para `tools/capturas_espacios.py`. Todo inventado y dibujado aquí: ni fotos, ni clientes, ni marcas de verdad."""
import json
import math
import os
from contextlib import contextmanager

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QAbstractButton

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def font(px: int, name: str = "Oxanium.ttf", weight: int = 700):
    for d, _s, fs in os.walk(os.path.join(ROOT, "assets")):
        if name in fs:
            f = ImageFont.truetype(os.path.join(d, name), px)
            try:
                f.set_variation_by_axes([weight])
            except (OSError, ValueError):
                pass
            return f
    return ImageFont.load_default(px)


@contextmanager
def answers(text: str):
    """Responde a los «¿cómo se llama?» mientras se hace el ejemplo."""
    from PySide6.QtWidgets import QInputDialog
    old = QInputDialog.getText
    QInputDialog.getText = staticmethod(lambda *a, **k: (text, True))
    try:
        yield
    finally:
        QInputDialog.getText = old


def title(v, key: str) -> str:
    return v.frame.nav.item(v.frame.keys().index(key)).text().strip() or {"body_mapping": "Probar en 3D"}.get(key, key)


def ridge(d, box, color, seed=0, peaks=5) -> None:
    x0, y0, x1, y1 = box
    pts = [(x0, y1)]
    for i in range(peaks * 2 + 1):
        t = i / (peaks * 2)
        h = (.35 + .6 * abs(math.sin(seed + i * 1.7))) if i % 2 else .15 + .2 * abs(math.cos(seed + i))
        pts.append((x0 + t * (x1 - x0), y1 - h * (y1 - y0)))
    d.polygon(pts + [(x1, y1)], fill=color)


def crest(path: str, text: str, sub: str, ink: str, sun: str, back=None, size=(1800, 1800)) -> str:
    """Emblema redondo de montaña."""
    im = Image.new("RGBA", size, back or (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = size
    c, r = w // 2, int(w * .42)
    box = (c - r, c - r, c + r, c + r)
    disc = Image.new("RGBA", size, (0, 0, 0, 0))
    e = ImageDraw.Draw(disc)
    e.ellipse(box, fill=ink)
    e.ellipse((c - r * .34, c - r * .62, c + r * .34, c + r * .06), fill=sun)
    ridge(e, (c - r, c - r * .25, c + r, c + r * .4), "#F4F1EA", 1.1, 4)
    ridge(e, (c - r, c + r * .02, c + r, c + r * .42), sun, 2.4, 6)
    e.rectangle((c - r, c + r * .4, c + r, c + r), fill=ink)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    im.paste(disc, (0, 0), mask)
    d.ellipse(box, outline=sun, width=w // 60)
    f = font(int(w * .083))
    d.text((c, c + r * .58), text, font=f, fill="#F4F1EA", anchor="mm")
    d.text((c, c + r * .79), sub, font=font(int(w * .045), "RedHatText.ttf", 600), fill=sun, anchor="mm")
    im.save(path, dpi=(300, 300))
    return path


def word(path: str, text: str, sub: str, color: str, size=(2400, 900)) -> str:
    """Rótulo de pecho o de espalda."""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = size
    px = int(h * .5)
    while d.textlength(text, font=font(px)) > w * .94:
        px -= 10
    d.text((w / 2, h * .4), text, font=font(px), fill=color, anchor="mm")
    d.rounded_rectangle((w * .08, h * .72, w * .92, h * .9), h * .09, fill=color)
    d.text((w / 2, h * .81), sub, font=font(int(h * .11), "RedHatText.ttf", 700), fill="#FFFFFF" if color != "#FFFFFF" else "#1B2A41", anchor="mm")
    im.save(path, dpi=(300, 300))
    return path


# ------------------------------------------------------------------ DTF
def dtf(_sh, v, _cfg, tmp) -> None:
    art = os.path.join(tmp, "Artes")
    os.makedirs(art)
    v.sync_render = True
    with answers("Camisetas Travesía Sierra Brava"):
        v.new_job()
    files = [crest(os.path.join(art, "Emblema espalda.png"), "SIERRA BRAVA", "TRAVESÍA 2027", "#1B2A41", "#F2A541"),
             word(os.path.join(art, "Rótulo pecho.png"), "SIERRA BRAVA", "42 KM · 2 300 M DE SUBIDA", "#F2A541"),
             crest(os.path.join(art, "Voluntariado con fondo.png"), "EQUIPO", "VOLUNTARIADO", "#7A2E2E", "#F4C95D", "#FFFFFF", (1200, 1200)),
             word(os.path.join(art, "Manga.png"), "FUENTE CLARA", "CAFÉ DE MONTAÑA", "#2F6F62", (1400, 600))]
    v.add_paths(files)
    for d, (mm, qty) in zip(v.doc["designs"], (([260, 260], 6), ([220, 82.5], 6), ([90, 90], 8), ([80, 34.3], 12))):
        d["size_mm"], d["qty"] = mm, qty
    v.doc["client"].update(name="Club de Montaña Sierra Brava", ref="P-0142")
    v.doc.update(material="Film mate de 60 cm, polvo fino", due="14 de marzo", notes="Camiseta azul marino. Emblema en la espalda, a 8 cm del cuello.")
    v.doc["white"].update(garment="#1B2A41", choke_mm=.2)
    v._changed("Pedido")
    v._refresh_all()
    v.frame.go("prep")
    v.prep._pick(v.doc["designs"][2]["id"])
    v.prep.add_step("remove_bg")
    v.prep.add_step("trim")
    v.frame.go("cut")
    v.cut._pick(v.doc["designs"][0]["id"])
    v.cut._set(on=True)
    v.frame.go("gang_sheet")
    v.sheets.auto(False)
    v.save_now()


def _dtf_design(i):
    def fn(v):
        v.d_list.setCurrentRow(i)
    return fn


def _dtf_cut(v) -> None:
    v.cut._pick(v.doc["designs"][0]["id"])


# ------------------------------------------------------------------ marca
def faro(path: str, ink: str, light: str, text: bool = True, back: str | None = None) -> str:
    """Logotipo de «Café Faro»: un faro que es también una cafetera."""
    im = Image.new("RGBA", (2400, 1000) if text else (1000, 1000), back or (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(330, 880), (400, 330), (600, 330), (670, 880)], fill=ink)
    d.polygon([(365, 610), (381, 480), (619, 480), (635, 610)], fill=light)
    d.rounded_rectangle((375, 220, 625, 330), 26, fill=light)
    d.pieslice((375, 100, 625, 340), 180, 360, fill=ink)
    d.arc((600, 540, 860, 800), -80, 95, fill=ink, width=46)
    d.polygon([(340, 235), (130, 160), (130, 330)], fill=light)
    if text:
        d.text((980, 400), "Café Faro", font=font(290), fill=ink, anchor="lm")
        d.text((990, 650), "TOSTADORES DESDE EL PUERTO", font=font(84, "RedHatText.ttf", 600), fill=light, anchor="lm")
    im.save(path)
    return path


def brand(_sh, v, _cfg, tmp) -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QColorDialog, QFileDialog
    art = os.path.join(tmp, "Logotipos")
    os.makedirs(art)
    with answers("Café Faro"):
        v.new_brand()
    files = [faro(os.path.join(art, "Café Faro.png"), "#1F4D3A", "#D9623B"), faro(os.path.join(art, "Café Faro negativo.png"), "#F4EFE6", "#E9A15B"),
             faro(os.path.join(art, "Símbolo.png"), "#1F4D3A", "#D9623B", False)]
    old, get = QFileDialog.getOpenFileNames, QColorDialog.getColor
    QFileDialog.getOpenFileNames = staticmethod(lambda *_a, **_k: (files, ""))
    v.add_logo_files()
    for lg, (variant, bg) in zip(v.b["logos"], (("principal", "light"), ("negativo", "dark"), ("simbolo", "light"))):
        lg.update(variant=variant, background=bg)
    names = (("#1F4D3A", "Verde puerto"), ("#D9623B", "Teja"), ("#F4EFE6", "Espuma"), ("#2B2A28", "Tueste oscuro"), ("#E9A15B", "Caramelo"))
    for hex_, _n in names:
        QColorDialog.getColor = staticmethod(lambda *_a, h=hex_, **_k: QColor(h))
        v.add_color()
    for c, (_h, n) in zip(v.b["colors"], names):
        c["name"] = n
    pics = [crest(os.path.join(art, "Etiqueta tueste suave.png"), "SUAVE", "250 G", "#2F6F62", "#E9A15B", size=(900, 900)),
            crest(os.path.join(art, "Etiqueta tueste intenso.png"), "INTENSO", "250 G", "#2B2A28", "#D9623B", size=(900, 900))]
    QFileDialog.getOpenFileNames = staticmethod(lambda *_a, **_k: (pics, ""))
    v.add_assets()
    QFileDialog.getOpenFileNames, QColorDialog.getColor = old, get
    v.add_family()
    v.add_family()
    for f, name in zip(v.b["typography"]["families"], ("Oxanium", "Red Hat Text")):
        f.update(family=name, license="libre")
    for lv in v.b["typography"]["hierarchy"][2:]:
        lv["family"] = "Red Hat Text"
    ident = v.b["identity"]
    ident.update(tagline="El primer café del puerto", mission="Que el barrio desayune bien, sin prisa.", story="Abrimos en 1987 junto al muelle, con un tostador y seis mesas.")
    ident.setdefault("contact", {}).update(web="cafefaro.example", email="hola@cafefaro.example", phone="600 000 000", address="Muelle Viejo, 3")
    v._changed("Ejemplo", refresh=True)
    v.save_now()
    v._reload()
    v.create_manual()
    for k in ("business_card", "poster", "social_square"):
        v.create_app(k)
    v.build_package()
    v.save_now()


# ------------------------------------------------------------------ rotulación
def signage(_sh, v, cfg, tmp) -> None:
    from tests import signage_norte as N
    doc = N.project(cfg)
    v.open_project(doc["id"])
    v.doc["client"].update(name="Norte Climatización", ref="R-0078")
    v._changed("Ejemplo")
    v.save_now()
    v._refresh_all()


def _sub(key):
    return lambda v: v.show_section(key)


def _sign_3d(v) -> None:
    import time

    from PySide6.QtWidgets import QApplication, QPushButton
    v.show_section("look3d")
    end = time.time() + 60
    while time.time() < end and not any(b.isVisible() and b.isEnabled() and "Guardar imagen" in b.text() for b in v.findChildren(QPushButton)):
        QApplication.processEvents()
        time.sleep(.02)


def _sign_face(v) -> None:
    v.pick_face("left")
    v.open_face("left")


# ------------------------------------------------------------------ grabado
def svg(path: str, w: float, h: float, body: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{body}</svg>')
    return path


def star(cx, cy, r, n=8, k=.42) -> str:
    pts = []
    for i in range(n * 2):
        a, q = math.pi * i / n - math.pi / 2, r if i % 2 == 0 else r * k
        pts.append(f"{cx + q * math.cos(a):.2f} {cy + q * math.sin(a):.2f}")
    return "M" + "L".join(pts) + "Z"


def engraving(_sh, v, cfg, tmp) -> None:
    from PySide6.QtWidgets import QFileDialog
    from engraving import products as PR
    v.t_combo.setCurrentIndex(max(0, v.t_combo.findData("placa_puerta")))
    with answers("Placa Taller Mirlo"):
        v.new_project()
    w, h = PR.flat_size_mm(v.doc["product"])[:2]
    a = min(w, h) * .3
    art = svg(os.path.join(tmp, "Placa Taller Mirlo.svg"), w, h,
              f'<path d="{star(h * .5, h * .5, a)}" fill="#1B1B1B"/><circle cx="{h * .5}" cy="{h * .5}" r="{a * 1.2}" fill="none" stroke="#D0312D" stroke-width=".4"/>'
              f'<text x="{h * .98}" y="{h * .53}" font-family="Georgia" font-size="{h * .2}" font-weight="700" fill="#1B1B1B">Taller Mirlo</text>'
              f'<text x="{h}" y="{h * .74}" font-family="Georgia" font-size="{h * .1}" fill="#1B1B1B">Encuadernación y papel</text>')
    im = Image.new("L", (600, 400), 235)
    d = ImageDraw.Draw(im)
    for y in range(400):
        d.line((0, y, 600, y), fill=235 - y // 4)
    ridge(d, (0, 120, 600, 400), 120, 1.1)
    ridge(d, (0, 230, 600, 400), 50, 2.4)
    pic = os.path.join(tmp, "Paisaje dibujado.png")
    im.save(pic, dpi=(600, 600))
    old = QFileDialog.getOpenFileName
    try:
        for p in (art, pic):
            QFileDialog.getOpenFileName = staticmethod(lambda *_a, q=p, **_k: (q, ""))
            v.import_file()
    finally:
        QFileDialog.getOpenFileName = old
    v.frame.go("material")
    with answers("Nogal de 5 mm"):
        v.material_page.new_material()
    from engraving import imageprep as IP
    from engraving import machine as MC
    from engraving import materials as MT
    from engraving import model as EM
    from tests.test_engraving_laser_page import LASER
    mat = v.material_page.mat
    if mat is not None:                                  # valores inventados, para que la vista previa enseñe algo
        mat.update(thickness_mm=5.0, color="Nogal claro", machine="Láser del taller")
        for kind, p, s, gap in (("line", 35, 1800, None), ("fill", 55, 2400, .1), ("image", 40, 3000, None), ("cut", 100, 180, None)):
            MT.set_recipe(mat, kind, {"power": p, "speed": s, "passes": 3 if kind == "cut" else 1, "interval_mm": gap, "source": "manual"})
        v.material_page._save()
        v.material_page.refresh(select=mat["id"])
        v.material_page.use_in_job()
    vd = EM.load_design(v.doc)
    pics = {n["id"] for n in IP.image_nodes(vd)}

    def place(nodes):
        for n in nodes:
            if n["id"] in pics:
                m = list(n.get("transform") or [1, 0, 0, 1, 0, 0])
                m[4] += w * .33 * PR.MM_PX
                n["transform"] = m
            place(n.get("children") or [])
    place(vd["root"]["children"] if "root" in vd else vd["children"])
    import vector_model as VM
    VM.save(vd, EM.design_path(v.doc))
    v._accept_change()
    v.doc["machine"] = MC.Library(cfg).save(dict(LASER))
    v._changed("Ejemplo")
    v.save_now()


# ------------------------------------------------------------------ tatuaje: dibujos y un cilindro de práctica, ningún cuerpo
def tattoo(_sh, v, cfg, tmp) -> None:
    from PySide6.QtWidgets import QFileDialog
    import tattoo_shapes as T3
    import tattoo.model as TM
    import tattoo.placement as PL
    from render3d import scene as SC
    from render3d import scene_glb as SG
    with answers("Brújula y laurel"):
        v.new_project()
    ink = 'fill="none" stroke="#111111" stroke-width=".7" stroke-linecap="round"'
    leaf = "".join(f'<path {ink} d="M30 {80 - i * 8}q{s * 12} -3 {s * 15} -12q{-s * 12} 1 {-s * 15} 12"/>' for i in range(8) for s in (1, -1))
    files = [svg(os.path.join(tmp, "Brújula.svg"), 60, 60, f'<circle cx="30" cy="30" r="26" {ink}/><circle cx="30" cy="30" r="22" {ink}/>'
                 f'<path d="{star(30, 30, 24, 4, .22)}" fill="#111111"/><path d="{star(30, 30, 14, 8, .5)}" {ink}/>'),
             svg(os.path.join(tmp, "Laurel.svg"), 60, 90, f'<path {ink} d="M30 86V12"/>{leaf}'),
             svg(os.path.join(tmp, "Olas.svg"), 80, 40, "".join(f'<path {ink} d="M4 {8 + i * 8}q9 -9 18 0t18 0t18 0t18 0"/>' for i in range(4)))]
    old = QFileDialog.getOpenFileNames
    QFileDialog.getOpenFileNames = staticmethod(lambda *_a, **_k: (files, ""))
    try:
        v.add_files()
    finally:
        QFileDialog.getOpenFileNames = old
    v._set_client("alias", "Cliente 12")
    glb = os.path.join(tmp, "Cilindro de práctica.glb")
    pos, tri = T3.cylinder()
    sc = SC.new_scene()
    SC.add_object(sc, [SC.prim(pos, tri, mat=SC.add_material(sc, SC.material(name="Piel de práctica")))], "Cilindro")
    SG.export(glb, sc)
    PL.add_map(v.doc, glb, "object", False)
    v._changed("Ejemplo")
    v.d_list.setCurrentRow(0)
    v.try3d.mode = "3d"
    v.try_in_3d()
    _tattoo_3d(v)
    if v.try3d.canvas.carry:
        v.try3d._moved({"anchor": v.try3d.canvas.stage.hit((0, 0, 500), (0, 0, -1))}, False)
        v.try3d._release("Colocar un tatuaje")
        _tattoo_3d(v)
    v.save_now()


def _tattoo_3d(v) -> None:
    import time

    from PySide6.QtWidgets import QApplication
    t, end = v.try3d, time.time() + 40
    while time.time() < end:
        QApplication.processEvents()
        r = t.last
        if r is not None and r["gen"] == t.gen and not r["quick"] and t.engine.idle() and not t.settle:
            return
        time.sleep(.01)


# ------------------------------------------------------------------ joyería
def jewelry(_sh, v, _cfg, _tmp) -> None:
    with open(os.path.join(ROOT, "assets", "jewelry", "modelos.json"), encoding="utf-8") as f:
        every = {m["id"]: m for m in json.load(f)["models"]}
    for k, name in (("wedcomfort", "Alianza Lluvia"), ("halo", "Halo Marea"), ("sol6", "Solitario Alba")):
        v.new_project(every[k]["ring"])
        v.doc["name"] = name
        v.commit("Nombre")
        v.save_now()


def _ring_sheets(v) -> None:
    import time

    from PySide6.QtWidgets import QApplication, QLabel
    _ring_ready(v)
    end = time.time() + 90
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(.02)
        pics = [b for b in v.photos.findChildren(QAbstractButton) if type(b).__name__ == "Shot" and b.isVisible()]
        words = [x for x in v.deliver.findChildren(QLabel) if x.isVisible() and x.text().startswith("Preparando")]
        if (not pics or all(b.pix is not None for b in pics)) and not words:
            return


def _ring_ready(v) -> None:
    import time

    from PySide6.QtWidgets import QApplication
    end = time.time() + 60
    while time.time() < end and (v.busy() or not v.solid_ok()):
        QApplication.processEvents()
        time.sleep(.02)


def _sign_send(v) -> None:
    _sign_offer(v)
    v.offer.prepare()


def _sign_offer(v) -> None:
    import time

    from PySide6.QtWidgets import QApplication
    v.show_section("client")
    end = time.time() + 40
    while time.time() < end and any(c.pic.pix.isNull() for c in v.offer.cards.values()):
        QApplication.processEvents()
        time.sleep(.02)


def illustration(_sh, v, _cfg, _tmp) -> None:
    """Un personaje de cómic, ya con su postura, su cara y algo pintado encima."""
    v.style_chips["comic"].click()
    v.choose("exploradora")
    v.start()
    v.name.setText("Vera, la exploradora")
    v.name.editingFinished.emit()
    v._face({"mood": "alegre" if "alegre" in v.moods else next(k for k in v.moods if k != "normal"), "amount": .8}, "Cambiar el gesto")
    v.frame.go("paint")
    _ink(v)
    v.save_now()
    v.frame.go("panel")


def _ink(v) -> None:
    """Trazos de verdad, a mano: hierba a los pies y unos pájaros."""
    from draw.input import Sample
    c = v.paint.view.canvas
    b = v.paint.view.doc["artboards"][0]
    x0, y0, w, h = b["x"], b["y"], b["w"], b["h"]

    def line(brush, color, size, pts):
        v.paint.use(brush)
        v.paint.set_color(color)
        c.raster.set_size(size)
        for i in range(41):
            k = i / 40 * (len(pts) - 1)
            a, f = min(int(k), len(pts) - 2), k - min(int(k), len(pts) - 2)
            x, y = (x0 + w * (pts[a][0] * (1 - f) + pts[a + 1][0] * f), y0 + h * (pts[a][1] * (1 - f) + pts[a + 1][1] * f))
            (c.raster.press if i == 0 else c.raster.move)(x, y, Sample(x, y, .25 + .7 * math.sin(math.pi * i / 40), t=i * .01))
        c.raster.release()
    for i in range(26):
        x = .08 + .84 * i / 25 + .012 * math.sin(i * 5)
        up = .025 + .03 * abs(math.sin(i * 2.3))
        line("pf.ink", "#1F6B3A" if i % 3 else "#2F9B52", 16, [(x, .945), (x + .006 * math.sin(i), .945 - up * .6), (x + .02 * math.sin(i * 1.7), .945 - up)])
    for x, y, k in ((.16, .16, 1), (.24, .12, .7), (.83, .2, .9)):
        line("pf.ink", "#20243A", 9, [(x - .035 * k, y - .012 * k), (x - .015 * k, y - .02 * k), (x, y), (x + .015 * k, y - .02 * k), (x + .035 * k, y - .012 * k)])


MAKE = {"illustration": illustration, "dtf": dtf, "brand": brand, "signage": signage, "engraving": engraving, "tattoo": tattoo, "jewelry": jewelry}

def _body(step: str):
    """El modelo 3D, con el cuerpo ya puesto y sus tarjetas pintadas."""
    def go(v):
        import time

        from PySide6.QtWidgets import QApplication
        m = v.p_model
        m.go(step)
        end, calm = time.time() + 90, 0
        while m.painter is not None and m.painter.ok and time.time() < end and calm < 60:
            QApplication.processEvents()
            time.sleep(.02)
            busy = not m.ready or m._queue or m._asked or m._want or m.rough.isActive() or m.fine.isActive()
            calm = 0 if busy else calm + 1
    return go


def _with_tools(v) -> None:
    v.paint.view.canvas.set_rotation(0)
    v.paint.view.canvas.fit_artboard(0)
    v.paint.b_more.click()



def _painted(v) -> None:
    """Espera a que las maquetas estén pintadas."""
    import time

    from PySide6.QtWidgets import QApplication
    end = time.time() + 60
    while time.time() < end and v.mockups._queue and v.mockups.render.ok():
        QApplication.processEvents()
        time.sleep(.02)


def _brand_color(v, hex_: str) -> None:
    v.b["colors"][0]["hex"] = hex_
    v._changed("Color", refresh=True)
    v.save_now()
    v.mockups.set_brand(v.b)


def _brand_compare(v) -> None:
    _brand_color(v, "#23395B")
    v.mockups.open_compare()


def _brand_check(v) -> None:
    _brand_color(v, "#1F4D3A")
    v.run_check()


MORE = {("illustration", "model"): (("Modelo 3D, la luz", "Elegir de dónde viene la luz", _body("light")), ("Modelo 3D, el calco", "El modelo debajo del dibujo", _body("trace"))),
        ("illustration", "paint"): (("Pintar, con las herramientas", "Las herramientas de Vector sobre el mismo dibujo", _with_tools),),
        ("signage", "vehicle"): (("Vehículo, medir", "Poner las medidas reales del vehículo", _sub("measure")),),
        ("signage", "design"): (("Diseño, una cara en Graphics", "Editar un lado del vehículo con las herramientas de Graphics", _sign_face),),
        ("signage", "look3d"): (("Vista 3D, mover", "Ajustar el dibujo sobre el vehículo", _sub("move3d")), ("Vista 3D, enseñar", "Las propuestas para el cliente", _sign_offer), ("Vista 3D, proponer al cliente", "A quién se le manda y qué verá", _sign_send)),
        ("jewelry", "deliver"): (("Varias tallas a la vez", "La misma joya en varias tallas y qué cambia", lambda v: v.show_sizes(56.0)),
                                 ("Mi taller", "Lo que dice quien funde: encogido, límites y precios", lambda v: v.open_shop())),
        ("signage", "production"): (("Producción, revisión y archivos", "Lo que falta antes de guardar para el taller", _sub("review")),),
        ("brand", "mockups"): (("Mockups, una pieza", "Cambiar el objeto, el logotipo y los colores", lambda v: (v.mockups.open_piece(v.mockups.items[1]["id"]), _painted(v))),
                               ("Mockups, la lámina", "Varias piezas juntas para enseñarlas", lambda v: (v.mockups.setCurrentIndex(0), v.mockups.open_sheet())),
                               ("Mockups, comparar", "Las maquetas de antes y las de ahora", _brand_compare))}
MORE.update(TATTOO)
PAGE = {("illustration", "model"): _body("pose"), ("signage", "look3d"): _sign_3d, ("signage", "production"): _sub("production"), ("signage", "vehicle"): lambda v: v.show_section("vehicle"),
        ("tattoo", "body_mapping"): _tattoo_3d, **{("jewelry", k): _ring_ready for k in ("design", "stones", "check", "cost")}, ("jewelry", "photos"): _ring_sheets, ("jewelry", "deliver"): _ring_sheets,
        ("brand", "mockups"): _painted, ("brand", "consistency"): _brand_check, ("dtf", "designs"): _dtf_design(0), ("dtf", "prep"): _dtf_design(2), ("dtf", "white"): _dtf_design(0), ("dtf", "cut"): _dtf_cut,
        ("dtf", "preflight"): lambda v: v.preflight.run()}
WHAT = {("illustration", "panel"): "Elegir con qué personaje se empieza", ("illustration", "measures"): "Cambiar las proporciones tirando de los puntos",
        ("illustration", "poses"): "Poner una postura o mover el muñeco", ("illustration", "face"): "La cara, lo que siente y las manos",
        ("illustration", "colors"): "Los colores, con su sombra", ("illustration", "model"): "Un modelo 3D vestido, para calcar encima",
        ("illustration", "paint"): "Pintar encima con pinceles de verdad", ("illustration", "sheet"): "La hoja del personaje y guardarla",
        ("engraving", "panel"): "Los trabajos de grabado", ("engraving", "piece"): "Qué pieza se graba y sus medidas", ("engraving", "design"): "El dibujo sobre la pieza",
        ("engraving", "image"): "Preparar una foto para grabarla", ("engraving", "material"): "Los materiales del taller y sus pruebas",
        ("engraving", "operations"): "Qué hace el láser con cada color", ("engraving", "preview"): "Cómo quedará y por dónde pasa el láser",
        ("engraving", "laser"): "La máquina y el archivo que se le lleva", ("engraving", "export"): "Guardar el dibujo a su tamaño",
        ("tattoo", "panel"): "Los proyectos de tatuaje", ("tattoo", "designs"): "Los dibujos, a su tamaño real", ("tattoo", "body_mapping"): "Probar el dibujo sobre una forma",
        ("tattoo", "styles"): "Los estilos y sus grosores",
        ("jewelry", "panel"): "Las joyas y los modelos para empezar", ("jewelry", "design"): "El anillo y sus medidas", ("jewelry", "stones"): "Las piedras",
        ("jewelry", "check"): "Lo que no se podría fabricar", ("jewelry", "cost"): "Peso y coste", ("jewelry", "photos"): "Fotos de la joya", ("jewelry", "deliver"): "Los archivos para el taller",
        ("signage", "panel"): "Los proyectos de rotulación", ("signage", "project"): "Cliente, propuestas y fotos", ("signage", "vehicle"): "Elegir el vehículo",
        ("signage", "design"): "Una lámina por cada cara", ("signage", "look3d"): "El rótulo sobre el vehículo", ("signage", "production"): "Cómo se parte en paños",
        ("brand", "panel"): "Cómo está la marca, de un vistazo", ("brand", "identity"): "Quién es la marca y qué dice", ("brand", "logos"): "Los logotipos y sus variantes",
        ("brand", "colors"): "La paleta, con pantalla e imprenta", ("brand", "type"): "Las letras y su jerarquía", ("brand", "assets"): "Etiquetas, fotos e iconos de la marca",
        ("brand", "guidelines"): "El manual, hecho en Flow", ("brand", "applications"): "Tarjetas, carteles y redes, hechos en Graphics",
        ("brand", "mockups"): "La marca puesta sobre objetos", ("brand", "consistency"): "Buscar lo que se sale de la marca", ("brand", "portal"): "El paquete para dar a otros",
        ("dtf", "panel"): "Ver los pedidos y abrir uno", ("dtf", "job"): "Datos del pedido y del taller", ("dtf", "designs"): "Los dibujos, a su tamaño de impresión",
        ("dtf", "prep"): "Quitar el fondo y arreglar los bordes sin tocar el original", ("dtf", "white"): "Dónde va la tinta blanca",
        ("dtf", "gang_sheet"): "Colocar las copias en el film", ("dtf", "cut"): "La línea que sigue la cuchilla",
        ("dtf", "preflight"): "Revisar antes de imprimir", ("dtf", "export"): "Sacar los archivos para el taller"}
