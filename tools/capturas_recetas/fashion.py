"""FASHION entero, con la colección inventada «Vela Norte»: una camiseta, una sudadera y un polo, con arte dibujado aquí."""
import os
import tempfile
import time

ENVIRONMENT, MODULE = "Style", "Fashion"
LIMIT = 1100
GL = True

SAIL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="none" stroke="#F2E9D8" stroke-width="8"/>
<path d="M96 34v96H46c22-24 40-56 50-96z" fill="#F2C14E"/><path d="M106 50c26 20 40 46 42 80h-42z" fill="#F2E9D8"/><path d="M40 142h120c-10 18-26 26-44 26H78c-18 0-30-8-38-26z" fill="#E2604A"/></svg>"""


def project(v, tmp: str) -> dict:
    import fashion_collection as FC
    import fashion_design as DZ
    import fashion_doc as FD
    import fashion_garments as FG
    svg = os.path.join(tmp, "Emblema Vela Norte.svg")
    with open(svg, "w", encoding="utf-8") as f:
        f.write(SAIL)
    d = FD.new_project("Vela Norte · verano")
    cat = FG.catalog(v.cfg)
    tee = FD.add_garment(d, cat["tee-classic"], color="#1F3A5F")
    emblem = DZ.add_layer(tee, DZ.new_layer("image", "front", name="Emblema", **DZ.import_asset(v.cfg, svg)))
    title = DZ.add_layer(tee, DZ.new_layer("text", "front", text="VELA NORTE", color="#F2E9D8"))
    back = DZ.add_layer(tee, DZ.new_layer("text", "back", text="TRAVESÍA 24", color="#F2C14E"))
    FD.add_colorway(tee, "Marino")
    tee["material"]["color"] = "#D8D2C4"
    FD.add_colorway(tee, "Arena")
    FD.apply_colorway(tee, tee["colorways"][0]["id"])
    for gid, color in (("hoodie", "#E2604A"), ("polo", "#F2E9D8")):
        if gid in cat:
            g = FD.add_garment(d, cat[gid], color=color)
            FD.add_colorway(g, "Coral" if gid == "hoodie" else "Crudo")
    d["active"] = tee["id"]
    v_ids = {"emblem": emblem["id"], "title": title["id"], "back": back["id"]}
    c = FC.new_collection(d, "Verano en el mar", "Verano", "Camisetas")
    for g in d["garments"]:
        for w in g["colorways"]:
            FC.add_item(d, c["id"], g["id"], w["id"])
    d["_ids"] = v_ids
    return d


def run(c) -> None:
    from actions import bind as AB
    from tools.capturas import pump
    import fashion_design as DZ
    sh = c.start("PF-FSH")
    sh.switch("fashion", quiet=True)
    v = sh.made("fashion")
    keep = os.path.join(os.path.dirname(c.tmp), "phootflow_caidas")       # las caídas ya calculadas valen para la próxima vez
    v.drape_dir, v.thumbs_dir = os.path.join(keep, "caida"), os.path.join(keep, "miniaturas")

    def settle(secs=120):
        """Hasta que la prenda haya caído y no quede ninguna preparándose."""
        end = time.time() + secs
        pump(.6)
        while time.time() < end and (v.doc is None or v.stack.currentWidget() is v.busy or v.loading or v._thumb_queue):
            pump(.1)
        if time.time() >= end:
            print('  OJO: sin acabar', v.loading, v._thumb_queue, v._order)
        pump(.5)
    settle()
    end = time.time() + 20
    while not hasattr(v, "mc") and time.time() < end:
        pump(.1)
    mc = v.mc
    c.save("vacio", "Un proyecto nuevo: escoger la primera prenda", True)
    doc = project(v, c.tmp)
    ids = doc.pop("_ids")
    v.set_doc(doc, new=True)
    settle()
    pieces = v.pieces_of()
    layers = {x["id"]: x for x in DZ.layers(v.cur())}
    DZ.place(layers[ids["emblem"]], "chest", pieces)
    DZ.place(layers[ids["title"]], "front_low", pieces)
    DZ.place(layers[ids["back"]], "back_center", pieces)
    v.commit("Colocar", what="all")
    settle()

    def act(aid):
        return lambda: AB.run("fashion." + aid)

    def pick(key):
        v._select_layer(ids[key])
        pump(.3)
    mc.choose("garment")
    mc.close()
    c.save("principal", "El patrón y la prenda ya vestida, con las tareas abajo", True)
    for key, name, what, main in (("model", "modelo", "Las prendas del proyecto y el catálogo", True), ("fabric", "tela", "El material, el lavado y el forro", False),
                                  ("color", "color", "El color del tejido y las combinaciones", True), ("size", "talla", "La talla y sus medidas", False),
                                  ("drape", "caida", "La postura y las arrugas", False), ("view", "ver", "El lado que se ve, el fondo y la luz", False)):
        mc.open(key)
        pump(.5)
        c.save(name, what, main)
    mc.choose("print")
    pick("emblem")
    for key, name, what, main in (("image", "imagen", "Poner una foto, un logo o un diseño de otro módulo", False), ("text", "texto", "Escribir sobre la pieza", False),
                                  ("tech", "tecnica", "Cómo se estampa cada diseño", False), ("layers", "capas", "Todo lo estampado, con su sitio y su medida", True)):
        if key == "text":
            pick("title")
        mc.open(key)
        pump(.5)
        c.save(name, what, main)
    mc.close()
    mc.press("shapes")
    pump(.3)
    c.save("formas", "Formas, rayas, texturas y ribetes recortados a la pieza")
    c.over("formas_menu", "Escoger la forma", lambda: mc.tb["shape"].click())
    c.over("dorsal", "Nombre y número de la espalda", act("art.jersey"), True)
    c.over("a_otras_prendas", "Llevar el mismo diseño a otras prendas", act("art.to_garments"))
    mc.choose("make")
    mc.open("measures")
    pump(.4)
    c.save("medidas", "Las piezas, las costuras y sus medidas", True)
    mc.open("refs")
    pump(.4)
    c.save("referencias_vacio", "Imágenes de apoyo para mirar mientras diseñas; aquí, sin ninguna")
    mc.close()
    for m, name in (("2d", "solo_patron"), ("3d", "solo_prenda")):
        v.set_view_mode(m)
        settle()
        c.save(name, "Solo el patrón, a escala" if m == "2d" else "Solo la prenda, en 3D")
    v.set_view_mode("split")
    settle()
    mc.press("collections")
    settle()
    pump(3)
    settle()
    c.save("colecciones", "Las prendas juntas, para compararlas y sacar la hoja", True)
    mc.press("collections")
    pump(.5)
    c.over("ficha_tecnica", "La ficha en PDF para el taller", act("file.techpack"), True, wait=1.2)
    c.over("enviar_a_dtf", "Las zonas con diseño, a tamaño real, a un trabajo de DTF", act("file.send_dtf"), True, wait=1.2)
    c.over("guardar_imagen", "La vista en grande o fotos de producto", act("file.save_image"))
    c.over("proyectos", "Abrir, duplicar o recuperar un proyecto", act("file.open"))
    c.over("versiones", "Volver a una versión guardada", act("file.versions"))
    c.over("movil", "Llevar la prenda al móvil y traer los cambios", lambda: mc.press("mobile"))
    for name, what, which in (("menu_principal", "Archivo, Edición, Ver y lo demás", "p"), ("menu_del_proyecto", "Lo que tienes abierto y tus últimos trabajos", "name"),
                              ("vista", "Zoom y varias pantallas", "view")):
        c.pop(name, what, which)
    c.over("mas", "Lo que no está en la barra", lambda: mc.press("more"))
    bad = os.path.join(c.tmp, "chaqueta rota.pffashion")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("no es un proyecto")
    c.over("error_proyecto_danado", "Un proyecto que no se puede abrir", lambda: v.open_path(bad))
