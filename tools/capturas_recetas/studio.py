"""STUDIO entero, con una boda dibujada (nadie real)."""
import os

ENVIRONMENT, MODULE, LIMIT = "Photography", "Studio", 900


def ready(v, pump, secs: float = 25) -> None:
    """Hasta que la foto elegida se ve revelada con lo último."""
    import time
    end = time.time() + secs
    while time.time() < end and not (v.cur is not None and v.cur.path in v._proxy and getattr(v, "_shown_n", -1) >= v._req):
        pump(.05)
    pump(.3)


def run(c) -> None:
    import studio_merge as SM
    from tools import escenas_dibujadas as D
    from tools.capturas import pump
    from tools.capturas_recetas import torneo
    sh = c.start("PF-PHO")
    sh.switch("studio", quiet=True)
    v = sh.studio
    pump(.8)
    mc = v.mc
    torneo.last_works(sh, "studio")
    pump(.4)
    c.save("vacio", "Empezar: abrir una carpeta de fotos", True)
    folder = os.path.join(c.tmp, "Boda en la finca")
    D.camera(folder, "wedding", 14)
    sh.events.src.setText(folder)
    v.open_folder(folder)
    v.film.setCurrentRow(2)
    ready(v, pump)
    for i, (stars, flag) in enumerate(((3, 1), (4, 1), (5, 1), (2, 0), (0, -1))):
        v.film.setCurrentRow(i)
        ready(v, pump)
        v._set("exposure", 0)                             # la automática oscurece mucho un JPEG claro; aquí, tal cual
        v.set_rating(stars)
        v.set_flag(flag)
    v.film.setCurrentRow(2)
    ready(v, pump)
    for k, x in (("exposure", .25), ("contrast", 12), ("highlights", -30), ("shadows", 22)):
        v._set(k, x)
    v._load_controls()
    ready(v, pump)
    # ---- revelar
    mc.choose("develop")
    for key, what, main in (("light", "Exposición, contraste, presencia y curva", True), ("color", "LUT, blanco y negro, color y gradación", False), ("effects", "Viñeta, grano, flash y desenfoque", False),
                            ("detail", "Nitidez, ruido, lente y geometría", False), ("presets", "Aspectos de fábrica y los tuyos", True)):
        mc.open(key)
        ready(v, pump)
        c.save(key, what, main)
    # ---- retocar
    mc.choose("retouch")
    pump(.3)
    mc.press("crop")
    ready(v, pump)
    c.save("recortar", "Recortar, enderezar y corregir la perspectiva", True)
    v._crop_key(False)
    pump(.3)
    mc.open("masks")
    v.add_mask("linear")
    ready(v, pump)
    c.save("mascaras", "Ajustar solo una zona de la foto", True)
    v.undo()
    ready(v, pump)
    mc.press("brush")
    ready(v, pump)
    c.save("pincel", "Pintar la zona que se ajusta")
    mc.press("brush")
    ready(v, pump)
    mc.open("ai")
    pump(.4)
    c.save("ia", "Mejorar una foto y versión ilustrada")
    # ---- mirar
    mc.choose("develop")
    mc.open("light")
    v.set_compare("v")
    ready(v, pump)
    c.save("antes_y_despues", "La foto antes y después, con una cortina", True)
    v.set_compare("off")
    mc.press("photos")
    pump(.5)
    c.save("fotos_de_la_carpeta", "La tira de fotos con sus estrellas y filtros")
    for i in (1, 2, 4, 5):
        v.film.item(i).setSelected(True)
    v.set_survey(True)
    pump(3)
    c.save("encuesta", "Varias fotos a la vez para quedarse con la mejor", True)
    v.set_survey(False)
    pump(.3)
    from PySide6.QtCore import QPoint
    c.over("menu_de_la_tira", "Copias, HDR, panorama y encuesta", lambda: v._film_menu(v.film.visualItemRect(v.film.item(2)).center()))
    c.over("combinar_hdr", "Unir varias exposiciones en una foto", lambda: SM.ask_options(v, "hdr", 4))
    c.over("combinar_panorama", "Unir varias fotos en una panorámica", lambda: SM.ask_options(v, "pano", 4))
    v.film.setCurrentRow(2)
    ready(v, pump)
    c.over("anadir_mascara", "Qué zona ajustar: a mano o reconocida sola", lambda: v._type_menu(v, lambda k: None).exec(v.mapToGlobal(QPoint(1300, 200))))
    c.over("prueba_de_color", "Cómo se verá impresa y espacio de trabajo", v._proof_menu)
    c.over("mas", "Lo demás de Studio", lambda: mc.press("more"))
    c.over("exportar", "Exportar las fotos reveladas", v.export_dialog, True)
    c.over("version_ilustrada", "Convertir la foto en un dibujo de líneas y color", v.convert_to_vector, wait=4)
    for name, what, which in (("menu_principal", "Archivo, Ver, Espacios y Ayuda", "p"), ("menu_de_la_sesion", "Lo que tienes abierto y los últimos trabajos", "name"),
                              ("vista", "Zoom, una o varias pantallas", "view")):
        c.pop(name, what, which)
    mc.open("refs")
    pump(.5)
    c.save("referencias", "Imágenes de apoyo; aquí, sin ninguna")
    mc.open("light")
    # ---- desde EVENTS y errores
    v.edit_for_events(v.items[1].path, {}, lambda *a: None, lambda *a: None)
    ready(v, pump)
    c.save("desde_events", "Una foto que llega de Events, para volver con ella")
    bad = os.path.join(c.tmp, "Foto dañada")
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, "DSC01099.jpg"), "wb") as f:
        f.write(b"esto no es una foto")
    v.open_folder(bad)
    pump(2)
    c.save("error_foto_danada", "Una foto que no se puede leer")
