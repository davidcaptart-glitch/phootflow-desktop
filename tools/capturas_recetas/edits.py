"""EDITS entero, con retratos dibujados (nadie real)."""
import os

ENVIRONMENT, MODULE, LIMIT = "Graphic Design", "Edits", 1200


def ready(v, pump, secs: float = 40) -> None:
    """Hasta que se ve la foto con lo último que se ha pedido."""
    import time
    end = time.time() + secs
    pump(.1)
    while time.time() < end and v.cur is not None and (v.base is None or v._shown < v._req):
        pump(.05)
    pump(.35)


def run(c) -> None:
    import edits_adjust as EA
    import edits_engine as EE
    import edits_layout as EDL
    from tools import escenas_dibujadas as D
    from tools.capturas import pump
    from tools.capturas_recetas import torneo
    sh = c.start("PF-CRV")
    sh.switch("edits", quiet=True)
    v = sh.made("edits")
    pump(.8)
    mc = v.mc
    torneo.last_works(sh, "edits")
    pump(.4)
    c.save("vacio", "Empezar: abrir una carpeta de fotos", True)
    folder = os.path.join(c.tmp, "Retratos de estudio")
    D.camera(folder, "portrait", 8)
    pics = [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.lower().endswith(".jpg")]
    v.open_folder(folder)
    v.film.setCurrentRow(0)
    ready(v, pump)
    mc.press("photos")
    pump(.5)
    c.save("elegir_foto", "La tira de fotos de la sesión", True)
    mc.press("photos")

    def tool(group, t):
        EDL.select_group(v, group)
        v.set_tool(t)
        v.ed_toast.hide()
        v.ed_hints.hide()
        mc.open("layers")
        mc.sec = "tool"
        ready(v, pump)

    def layer(kind, group="montage", **kw):
        EDL.select_group(v, group)
        lay = v.add_adjust(kind.split()[1], params=kw.get("p")) if kind.startswith("adjust ") else None
        if lay is None and not kind.startswith("adjust "):
            lay = EE.add_layer(v.doc, kind, **kw)
            v.layer_id = lay["id"]
            v._commit("Nueva capa")
        v.ed_toast.hide()
        mc.open("layers")
        mc.sec = "props"
        ready(v, pump)

    def back():
        v._prop_timer.stop()
        v._history_jump(0)
        ready(v, pump)
    # ---- retoque
    tool("retouch", "heal")
    c.save("corrector", "Quitar granos, manchas y pelos con el pincel corrector", True)
    tool("retouch", "clone")
    c.save("clonar", "Copiar una zona de la foto sobre otra")
    v.portrait_one_click()
    v.ed_toast.hide()
    mc.sec = "props"
    ready(v, pump)
    c.save("retoque_en_un_clic", "Piel, ojos, dientes y ojeras con sus reguladores", True)
    back()
    # ---- pintar y seleccionar
    tool("paint", "brush")
    c.save("pincel", "Pintar con la biblioteca de pinceles", True)
    tool("select", "marquee")
    v.set_selection({"shapes": [{"type": "rect", "box": [.3, .12, .72, .62], "op": "add"}], "feather": 0.0})
    ready(v, pump)
    c.save("seleccion", "Elegir una zona y qué hacer con ella", True)
    v.deselect()
    # ---- capas
    layer("adjust curves", p={"curves": {"rgb": [[0, 0], [.27, .2], [.72, .82], [1, 1]], "r": [[0, 0], [1, 1]], "g": [[0, 0], [1, 1]], "b": [[0, 0], [1, 1]]}})
    c.save("curvas", "Capa de ajuste: curvas", True)
    back()
    layer("adjust channel_mixer", p={"r": [92.0, 14.0, 0.0, 0.0], "b": [0.0, 8.0, 84.0, 4.0]})
    c.save("mezclador_de_canales", "Capa de ajuste: mezclador de canales")
    colors = EA.defaults("selective_color")["colors"]
    colors["reds"] = [-20.0, 6.0, 14.0, 0.0]
    back()
    layer("adjust selective_color", p={"colors": colors})
    c.save("correccion_selectiva", "Capa de ajuste: corrección selectiva")
    back()
    layer("text", "text", text="Estudio Ribera", size=5, color="#ffffff", x=.5, y=.76, anchor="mm")
    c.save("texto", "Escribir sobre la foto y su letra", True)
    back()
    EDL.select_group(v, "montage")
    v.add_image(pics[2], (.25, .6)).update(width=38.0, angle=-6.0, fx={"shadow": dict(EE.FX_DEFAULTS["shadow"], on=True)})
    v._commit("Girar la imagen")
    v.ed_toast.hide()
    mc.sec = "props"
    ready(v, pump)
    c.save("fotomontaje", "Otra foto encima, con su fondo, borde y transparencia", True)
    back()
    for kind, name, what in (("background", "fondo", "Desenfocar o cambiar el fondo"), ("rays", "rayos_de_luz", "Rayos de luz"), ("particles", "particulas", "Nieve, confeti, bokeh y polvo"),
                             ("artistic", "filtro_artistico", "Acuarela, óleo, cómic y lápiz"), ("atmosphere", "atmosfera", "Láser, neón, humo y focos"),
                             ("motion", "movimiento", "Zoom, arrastre y estelas de luz")):
        layer(kind, "effects", **({"detect": "object", "blur": 70} if kind == "background" else {}))
        c.save(name, what, kind == "background")
        back()
    v.portrait_one_click()
    v.ed_toast.hide()
    ready(v, pump)
    v.set_compare("v")
    pump(.4)
    c.save("antes_y_despues", "La foto antes y después, con una cortina", True)
    v.set_compare("off")
    # ---- páginas del panel
    mc.open("export")
    pump(.4)
    c.save("exportar", "Formato, tamaño y calidad", True)
    mc.open("refs")
    pump(.4)
    c.save("referencias", "Imágenes de apoyo; aquí, sin ninguna")
    mc.open("layers")
    # ---- menús y ventanas
    c.over("mas", "Lo demás de Edits", lambda: mc.press("more"))
    for t in ("Capa", "Imagen", "Filtro", "Selección", "Texto"):
        if v.ed_menus.get(t) is not None:
            c.over("menu_" + t.lower().replace("ó", "o"), "Menú " + t, lambda t=t: v.ed_menus[t].exec(v.mapToGlobal(v.rect().center() / 2)))
    c.over("lienzo_nuevo", "Un lienzo en blanco con su medida", v.new_canvas, True)
    c.over("doble_exposicion", "Unir dos fotos en una", v.double_exposure)
    c.over("convertir_en_vector", "La foto como ilustración de líneas y color", v.convert_to_vector, wait=4)
    c.over("vectorizar_para_imprenta", "Trazados para imprimir o cortar", v.export_vectorized, wait=2)
    for name, what, which in (("menu_principal", "Archivo, Ver, Espacios y Ayuda", "p"), ("menu_de_la_sesion", "Lo que tienes abierto y los últimos trabajos", "name"),
                              ("vista", "Zoom, una o varias pantallas", "view")):
        c.pop(name, what, which)
    # ---- errores y desde EVENTS
    bad = os.path.join(c.tmp, "Foto dañada")
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, "DSC01099.jpg"), "wb") as f:
        f.write(b"esto no es una foto")
    v.open_folder(bad)
    v.film.setCurrentRow(0)
    pump(2)
    c.save("error_foto_danada", "Una foto que no se puede leer")
    v.open_folder(folder)
    pump(.5)
    v.film.setCurrentRow(0)
    v.edit_for_events(v.items[1].path, {}, lambda *a: None, lambda *a: None)
    ready(v, pump)
    c.save("desde_events", "Una foto que llega de Events, para volver con ella")
