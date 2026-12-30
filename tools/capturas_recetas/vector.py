"""VECTOR entero, con un cartel de una travesía a vela y una pletina, dibujados aquí."""
import math
import os

ENVIRONMENT, MODULE = "Graphic Design", "Vector"
LIMIT = 600


def poster() -> dict:
    import vector_model as VM
    import vector_paint as VP
    d = VM.new_document(1080, 1350, "Travesía de los lagos")
    st = VM.style
    lay = VM.layers(d)[0]
    lay["name"] = "Paisaje"

    def curve(ps, close=None, **kw):
        """Una curva suave por esos puntos; con `close`, cerrada por abajo a esa altura."""
        ns = []
        for i, (x, y) in enumerate(ps):
            a, b = ps[max(0, i - 1)], ps[min(len(ps) - 1, i + 1)]
            tx, ty = (b[0] - a[0]) / 6, (b[1] - a[1]) / 6
            ns.append({"p": [x, y], "i": [x - tx, y - ty] if i else [x, y], "o": [x + tx, y + ty] if i < len(ps) - 1 else [x, y]})
        if close is not None:
            ns += [VM.corner(ps[-1][0], close), VM.corner(ps[0][0], close)]
        return [{"closed": close is not None, "nodes": ns}]

    def flat(color, name, subs, **kw):
        return VM.path(subs, st(fill=color, stroke=None, stroke_w=0, **kw), name)
    sky = VM.rect(0, 0, 1080, 900, 0, st(fill=VP.linear([(0, "#F6B65B"), (.55, "#F28D6A"), (1, "#F9D9A8")], .5, 0, .5, 1), stroke=None, stroke_w=0), "Cielo")
    sun = VM.ellipse(720, 520, 130, 130, st(fill="#FFF3D1", stroke=None, stroke_w=0), "Sol")
    far = flat("#8C6B8F", "Sierra", [{"closed": True, "nodes": [VM.corner(*p) for p in ((0, 700), (170, 520), (290, 610), (450, 430), (610, 620), (760, 540), (930, 640), (1080, 560),
                                                                                       (1080, 820), (0, 820))]}])
    hill = flat("#3F5B6B", "Colinas", curve([(0, 690), (190, 640), (380, 720), (600, 690), (820, 740), (1080, 670)], 830))
    lake = VM.rect(0, 800, 1080, 550, 0, st(fill=VP.linear([(0, "#2C6E7F"), (1, "#123A4A")], .5, 0, .5, 1), stroke=None, stroke_w=0), "Lago")
    waves = [VM.path(curve([(x, y + 8 * math.sin(k * 1.4 + i)) for i, x in enumerate(range(x0, x1, 60))]),
                     st(fill=None, stroke="#8FC7CC", stroke_w=5, cap="round"), f"Ola {k + 1}") for k, (x0, x1, y) in enumerate(((90, 400, 900), (640, 1000, 940), (180, 520, 1090)))]
    hull = flat("#C2443C", "Casco", [{"closed": True, "nodes": [{"p": [330, 900], "i": [330, 900], "o": [350, 985]}, {"p": [430, 985], "i": [380, 985], "o": [560, 985]},
                                                                {"p": [690, 900], "i": [650, 985], "o": [690, 900]}]}])
    sail = flat("#FFF8EA", "Vela mayor", [{"closed": True, "nodes": [{"p": [505, 560], "i": [505, 560], "o": [640, 660]}, {"p": [660, 870], "i": [680, 760], "o": [660, 870]},
                                                                    VM.corner(505, 870)]}])
    jib = flat("#F2C14E", "Foque", [{"closed": True, "nodes": [{"p": [485, 600], "i": [485, 600], "o": [440, 720]}, {"p": [350, 870], "i": [400, 800], "o": [350, 870]}, VM.corner(485, 870)]}])
    mast = VM.line(495, 545, 495, 900, st(fill=None, stroke="#2B2230", stroke_w=9), "Mástil")
    boat = VM.group([mast, sail, jib, hull], "Velero")
    lay["children"] += [sky, sun, far, hill, lake, *waves, boat]
    words = VM.group([], "Textos", True)
    arc = VM.path([{"closed": False, "nodes": [{"p": [150, 330], "i": [150, 330], "o": [390, 190]}, {"p": [930, 330], "i": [690, 190], "o": [930, 330]}]}],
                  st(fill=None, stroke=None, stroke_w=0), "Curva del título")
    words["children"] += [arc, VM.text("Travesía de los lagos", 540, 300, st(fill="#2B2230", stroke=None, stroke_w=0), size=78, weight=700, align="center"),
                          VM.text("14 y 15 de junio", 540, 1200, st(fill="#FFF3D1", stroke=None, stroke_w=0), size=64, weight=700, align="center"),
                          VM.text("Salida a las nueve desde el embarcadero", 540, 1260, st(fill="#BFE0E0", stroke=None, stroke_w=0), size=32, align="center")]
    d["root"]["children"].append(words)
    return VM.normalize(d) or d


def technical(v, gap: float = 0.0) -> None:
    import vector_model as VM
    mm = 96 / 25.4
    v.set_document(VM.new_document(160 * mm, 120 * mm, "Pletina"), os.path.join(v.dir, "Pletina.pfvector"))
    plate(v, gap)


def plate(v, gap: float = 0.0) -> None:
    """Una pletina de 120 × 60 mm con tres agujeros; con `gap`, sin cerrar."""
    import vector_technical as VT
    import vector_technical_draw as TD
    import vector_technical_ui as TU
    lid = TU.new_layer(v)
    lay = VT.VM.find(v.doc, lid)[0]
    ps = [(20, 30), (140, 30), (140, 90), (20, 90)]
    ents = [{"type": "line", "a": list(a), "b": list(b)} for a, b in zip(ps, [*ps[1:], (20, 30 + gap)])]
    ents += [{"type": "circle", "c": [x, 60], "r": r} for x, r in ((40, 5), (80, 14), (120, 5))]
    v.canvas.do("Pletina", lambda tx: TD.add_entities(tx, v.doc, lay, ents))


def run(c) -> None:
    from actions import bind as AB
    from tools.capturas import pump
    import vector_model as VM
    sh = c.start("PF-CRV")
    sh.switch("vector", quiet=True)
    pump(.8)
    v = sh.made("vector")
    mc, cv = v.mc, v.canvas
    v.new_document(ask=False)
    pump(.4)
    c.save("vacio", "Un dibujo nuevo, con su mesa en blanco", True)

    def put():
        v.set_document(poster(), os.path.join(v.dir, "Travesía de los lagos.pfvector"))
        pump(.3)
        ids.clear()
        ids.update({n["name"]: n["id"] for n, _p, _d in VM.walk(v.doc["root"])})
        cv.set_selection([ids["Travesía de los lagos"], ids["Curva del título"]])
        AB.run("vector.text.on_path")
        cv.set_selection([])
        cv.fit_artboard()
        v.vx_toast_t.stop()                                       # «Guardado», que se quita solo a los pocos segundos
        v.vx_toast.hide()
        pump(.3)

    def pick(*names):
        cv.set_selection([ids[n] for n in names])
        pump(.2)

    def act(aid):
        return lambda: AB.run("vector." + aid)
    ids: dict = {}
    put()
    v.save()
    mc.close()
    c.save("principal", "El dibujo abierto, con las tareas abajo", True)
    mc.press("draw")
    c.save("dibujar", "Pluma, lápiz, pincel, pintura y borrador", True)
    cv.set_tool("brush")
    mc.open("brushes")
    c.save("pinceles", "Escoger un pincel o hacer uno propio", True)
    mc.press("shapes")
    mc.close()
    c.save("formas", "Rectángulo, elipse, polígono, línea, generador, mesa y perspectiva")
    pick("Vela mayor")
    mc.press("nodes")
    c.save("nodos", "Mover los puntos de una forma y retocar su contorno")
    mc.press("text")
    c.save("texto", "Escribir en línea o siguiendo una curva")
    cv.set_tool("select")
    pick("Cielo")
    mc.press("color")
    mc.open("color")
    pump(.4)
    c.save("color", "Relleno, trazo, degradado, muestras y efectos de lo elegido", True)
    pick("Sol", "Colinas")
    mc.press("combine")
    mc.close()
    c.save("combinar", "Unir, restar, símbolos, deformar, entrelazar, patrones y simetría")
    cv.set_tool("select")
    pick("Velero")
    for key, name, what, main in (("layers", "capas", "Las capas del dibujo y lo que está elegido", True), ("transform", "transformar", "Medida, posición y giro exactos", False),
                                  ("history", "historial_del_dibujo", "Volver a cualquier paso", False), ("nav", "navegador", "Moverse por un dibujo grande", False),
                                  ("export", "exportar_por_lotes", "Todas las mesas en varios tamaños de una vez", False),
                                  ("brand", "marca_vacia", "Los colores, las letras y el logotipo de una marca; aquí, sin marca", False),
                                  ("refs", "referencias_vacio", "Imágenes de apoyo para mirar mientras dibujas; aquí, sin ninguna", False)):
        mc.open(key)
        pump(.5)
        c.save(name, what, main)
    mc.open("symbols")
    c.save("simbolos_vacio", "Dibujos que se repiten y cambian a la vez; aquí, todavía ninguno")
    act("object.symbol_create")()
    pump(.4)
    c.save("simbolos", "El velero como símbolo: al cambiar uno, cambian todos")
    put()
    pick("Travesía de los lagos")
    mc.open("layers")
    c.save("texto_elegido", "Letra, tamaño y colocación de un texto en curva")
    mc.close()
    pick("Velero")
    act("warp.flag")()
    pump(.5)
    c.save("deformar", "Una forma deformada como una bandera, que sigue siendo editable")
    c.over("deformar_opciones", "Cuánto se deforma y en qué dirección", act("warp.options"))
    put()
    pick("Ola 1", "Ola 2")
    c.over("simetria", "Repetir en espejo o en círculo", lambda: mc._pick("combine", ("menu", "symmetry"), mc.bt["combine"]))
    pick("Velero")
    for name, what, which in (("menu_principal", "Archivo, Edición, Ver y lo demás", "p"), ("menu_del_dibujo", "Lo que tienes abierto y tus últimos trabajos", "name"),
                              ("vista", "Zoom, reglas, guías y varias pantallas", "view")):
        c.pop(name, what, which)
    c.over("mas", "Lo que no está en la barra", lambda: mc.press("more"))
    # ------------------------------------------------ la parte técnica
    technical(v)
    mc.choose("tech")
    cv.fit_artboard()
    mc.press("tdraw")
    mc.close()
    c.save("tecnico_dibujar", "Una pletina con medidas exactas, en milímetros", True)
    mc.press("tretouch")
    c.save("tecnico_retocar", "Recortar, alargar, redondear esquinas y partir")
    mc.open("contours")
    pump(.6)
    c.save("contornos_listos", "Los contornos cerrados, con su medida y su superficie", True)
    mc.open("dxf")
    pump(.6)
    c.save("guardar_dxf", "Lo que irá en el DXF y cómo")
    technical(v, 2.0)
    mc.open("contours")
    cv.fit_artboard()
    pump(.6)
    c.save("contorno_abierto", "Avisa de que un contorno no cierra, dónde y cuánto falta")
    # ------------------------------------------------ ventanas
    put()
    mc.close()
    pick("Vela mayor")
    c.over("desplazar_trazado", "Un contorno alrededor de la forma, a la distancia que digas", act("object.offset_path"))
    cv.set_selection([])
    c.over("exportar", "Elegir formato y tamaño", act("file.export"), True)
    c.over("exportar_pdf", "PDF para imprenta, con sangrado y marcas", act("file.export_pdf"), True, wait=1.2)
    photo = os.path.join(c.tmp, "cielo.jpg")
    from tools.recorrido_graphics import photo as draw
    draw(photo)
    import vectorize_ui as VZ
    c.over("convertir_en_vector", "Pasar una imagen a trazados editables", lambda: VZ.convert_to_vector(v, photo, "vector", [("insert", "Insertar")]), True, wait=5)
    c.over("comprobar_marca_sin_marca", "Dice qué falta para comprobar la marca", act("file.brand_check"))
    bad = os.path.join(c.tmp, "cartel roto.pdf")
    with open(bad, "wb") as f:
        f.write(b"no es un PDF")
    c.over("error_pdf_danado", "Un PDF que no se puede abrir", lambda: v.open_path(bad))
    # ------------------------------------------------ Letra (D-540)
    v.new_document(ask=False)
    mc.choose("font")
    pump(.6)
    c.save("letra_empezar", "Hacer una letra: de qué partir", True)
    mc.press("ffrom")
    mc.font.mixer.start_from("palo")
    pump(1.5)
    c.save("letra_partir_de", "Partir de una fuente o mezclar varias")
    mc.font.pages["ffrom"].use()
    mc.press("fpoints")
    pump(.8)
    c.save("letra_mover_puntos", "Mover los puntos de una letra, con sus líneas de altura", True)
    mc.press("ftry")
    pump(.8)
    c.save("letra_probarla", "Escribir con ella para ver cómo queda")
    mc.press("fsave")
    pump(.6)
    c.save("letra_guardar", "Ponerle nombre y guardarla en «Mías»")
