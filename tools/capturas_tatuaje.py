"""Las pantallas de «Probar en 3D» sobre el cuerpo, para `tools/capturas_espacios.py`: un hombre adulto de 178 cm, siempre con su ropa interior
y con la vista en el brazo (D-336: el cuerpo sin ella no se genera ni se guarda)."""
from __future__ import annotations


def _still(v) -> None:
    from tools.capturas_ejemplos import _tattoo_3d
    _tattoo_3d(v)


def _arm(v):
    """El tatuaje en el antebrazo izquierdo, a 52 mm. La segunda vez, el mismo cuerpo."""
    from tattoo import body as TB
    t = v.try3d
    m = next((x for x in v.doc["bodymaps"] if isinstance(x.get("body"), dict)), None)
    new = m is None
    if new:
        m = TB.add(v.doc, {"sex": "male", "height_mm": 1780})
        v._changed("Ejemplo")
    if t.map() is not m:
        t.open_map(m["id"])
    _still(v)
    assert TB.dressed(m)
    if new:
        b = t.canvas.stage.body
        at = b.hit((b.joint("lowerarm01.L") + b.joint("wrist.L")) / 2, (0, 0, 1))
        t.carry(v.doc["designs"][0]["id"])
        t._moved({"anchor": at}, False)
        t._moved({"w_mm": 52}, True)
        _still(v)
    t._panel("")
    t.set_pose({})
    t.set_mode("3d")
    _still(v)
    t.canvas.look_at_tattoo(2.4)
    return t


def body(v) -> None:
    _arm(v)


def bend(v) -> None:
    t = _arm(v)
    t._panel("body")
    t.set_pose({"arm_forward.L": 20.0, "elbow.L": 55.0})
    _still(v)
    t.canvas.look_at_tattoo(3)


def quick(v) -> None:
    t = _arm(v)
    t._panel("body")
    next(b for b, x in t.b_quick if "Brazo doblado" == b.accessibleName()).click()
    _still(v)
    t.canvas.look_at_tattoo(3)


def both(v) -> None:
    from tools.capturas_espacios import pump
    t = _arm(v)
    t.edit_design()
    pump(1.5)
    _still(v)


def drawing(v) -> None:
    from tools.capturas_espacios import pump
    both(v)
    v.try3d.set_mode("2d")
    pump(.6)


both.still = drawing.still = True                    # las herramientas de Vector se pulsan en lo suyo

MORE = {("tattoo", "body_mapping"): (
    ("En el brazo, 3D", "Mover, cambiar de tamaño y girar el tatuaje sobre la piel", body),
    ("Codo a medio doblar", "Agarrar los puntos del brazo: el tatuaje va con la piel", bend),
    ("Posturas rápidas", "Una postura con un toque, y cuánto se estira la piel", quick),
    ("2D + 3D", "Retocar el dibujo y verlo en la piel a la vez", both),
    ("Dibujo", "Solo el dibujo, con las herramientas de Vector", drawing))}


# ------------------------------------------------------------------ el historial del cliente (D-533): persona, permiso y foto inventados
CLIENT, WHO = "Marta Ruiz (ejemplo)", "Marta Ruiz"


def _wait(e) -> None:
    import time

    from tools.capturas_espacios import pump
    end = time.time() + 60
    pump(.2)
    while time.time() < end and not e.idle():
        pump(.05)
    pump(.3)


def _photo(path: str) -> str:
    """Una «foto» dibujada: piel lisa con unas olas. Ninguna persona."""
    import numpy as np
    from PIL import Image, ImageFilter
    yy, xx = np.mgrid[0:900, 0:1200]
    im = np.zeros((900, 1200, 3), float) + (206, 162, 134)
    im *= (1.06 - 0.16 * xx / 1200)[..., None]
    for i in range(4):
        im[(np.abs(yy - (330 + 75 * i + 26 * np.sin(xx / 48))) < 8) & (xx > 260) & (xx < 940)] = (52, 48, 56)
    Image.fromarray(im.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6)).save(path, quality=92)
    return path


def _client(v) -> str:
    """Su ficha: uno propuesto en el antebrazo, uno hecho en el gemelo y las olas que ya tenía en el otro brazo."""
    from library.catalog import Catalog
    from tattoo import clients as CL
    from tattoo import placement as PL
    got = CL.listing(v.cfg)
    if got:
        return got[0]["id"]
    cat = Catalog.for_cfg(v.cfg, with_adapters=False)
    ref = cat.create_entity("client", CLIENT)["ref"]
    cat.close()
    cid = CL.create(v.cfg, ref, CL.permission(WHO, adult=True, agrees=True))
    v.show_section("body_mapping")
    for d, z in zip(v.doc["designs"], ("forearm", "calf")):
        d["zone"] = z
    t = _arm(v)
    v.doc["bodymaps"][:] = [t.map()]                     # el cilindro de práctica no pinta nada aquí
    b = t.canvas.stage.body
    leg = PL.place(v.doc, t.map(), v.doc["designs"][1]["id"], b.hit((b.joint("lowerleg01.R") + b.joint("foot.R")) / 2, (0, 0, 1)), 55)["id"]
    arm = b.hit((b.joint("upperarm01.L") * .4 + b.joint("lowerarm01.L") * .6), (.6, 0, 1))
    v._changed("Ejemplo")
    t.refresh()
    t._panel("fit")
    _wait(t.engine)
    t.fit.put("arm", 318, "tape")
    t.fit.put("calf", 372, "tape")
    t.for_client = cid
    t.save_client()
    t._panel("")
    v.save_now()
    CL.done(v.cfg, cid, next(x["id"] for x in CL.load(v.cfg, cid)["tattoos"] if x["source"]["placement"] == leg),
            CL.png(v.doc, PL.get(t.map(), leg)), "2026-11-14", zone="calf", side="R", place={k: PL.get(t.map(), leg)[k] for k in ("anchor", "size_mm", "rot", "opacity")})
    import numpy as np
    from tattoo.had_ui import cut, read_photo
    p = cut(read_photo(_photo(v.cfg + "/olas.jpg")), np.array([[220, 250], [980, 250], [980, 640], [220, 640]], float))
    size = [90.0, round(90 * p.shape[0] / p.shape[1], 1)]
    CL.had(v.cfg, cid, CL._png(p), "Olas", "photo", size_mm=size, zone="arm", side="L", date="2018", place={"anchor": arm, "size_mm": size, "rot": 90.0, "opacity": 1.0})
    return cid


def sheet(v) -> None:
    cid = _client(v)
    v.frame.go("client")
    c = v.client
    c.open(cid)
    _wait(c.skin.engine)
    c.select(c.tattoos[0]["id"])
    _wait(c.skin.engine)


def behind(v) -> None:
    sheet(v)
    c = v.client
    c.select(next(t["id"] for t in c.tattoos if t["state"] == "had"))
    _wait(c.skin.engine)


def had(v) -> None:
    import numpy as np
    sheet(v)
    c = v.client
    c.add_had()
    h = c.had
    h.load_photo(v.cfg + "/olas.jpg")
    h._cut(np.array([[600 + 400 * np.cos(a), 445 + 215 * np.sin(a)] for a in np.linspace(0, 6.28, 60)]))
    h.lasso.loop = [(600 + 400 * np.cos(a), 445 + 215 * np.sin(a)) for a in np.linspace(0, 6.28, 60)]
    _wait(h.skin.engine)
    b = h.skin.canvas.stage.body
    h._moved({"anchor": b.hit((b.joint("lowerleg01.L") + b.joint("foot.L")) / 2, (0, 0, 1))}, False)
    h._dropped()
    h.name.setText("Olas")
    h.wide.setText("90")
    h._resize()
    h.zone.setCurrentIndex(h.zone.findText("Pantorrilla izquierda"))
    h.date.setText("2018")
    _wait(h.skin.engine)


def fit(v) -> None:
    _client(v)
    if v.client.currentIndex() == 2:
        v.client.had.cancel()
    v.show_section("body_mapping")
    t = v.try3d
    t._panel("fit")
    _wait(t.engine)
    t.fit.put("waist", t.fit.now["waist"] + 45, "eye")
    t.canvas.see_all()
    _wait(t.engine)


def asks(v) -> None:
    """Quién es y su permiso; y lo que se borra, antes de borrarlo. Los dos se cancelan."""
    from tattoo import client_ui as CU
    sheet(v)
    c = v.client
    d = type("ConPermiso", (CU.PickDialog,), {})(v.cfg, c)
    d.find.setText("Leo Santos (ejemplo)")
    d.b_new.click()
    d.who.setText("Leo Santos")
    d.adult.setChecked(True)
    d.exec()
    c.erase(False)


sheet.still = behind.still = had.still = fit.still = asks.still = True

MORE[("tattoo", "client")] = (
    ("La ficha del cliente", "Lo propuesto, lo hecho y lo que ya tenía, sobre su cuerpo; y dar uno por hecho", sheet),
    ("Uno que ya tenía", "Uno que ya tenía: corregirlo o quitarlo", behind),
    ("Añadir los que ya tiene", "De una foto: se rodea el tatuaje y se pone en su sitio", had),
    ("Ajustar el cuerpo", "Lo que mide la cinta, o tirando de la silueta", fit),
    ("Ficha, tras cancelar", "Cancelar no borra nada", asks))
