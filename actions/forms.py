"""Acciones de FORMS (hoja «Botones 3D» del lienzo). Las funciones las pone `forms_actions.attach(view)`; las comunes de los
módulos 3D salen de `actions.nav3d` (solo las que FORMS ya hace: mover, girar y escalar la pieza entera, aún no)."""
from actions import nav3d
from actions.registry import Action, register_all

E = "forms"
COMMON = (*nav3d.SOLID_IDS, "nav.orbit", "nav.pan", "nav.zoom", "nav.fit", "views.persp", "views.top", "views.front", "views.side", "views.grid4",
          "edit.select", "view.grid", "view.magnet")


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia la pieza y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


# herramienta de la ventana → (acción, nombre, teclas, palabras)
TOOLS = {
    "line": ("draw.line", "Dibujar: línea", ("L",), "contorno trazo croquis"),
    "rect": ("draw.rect", "Dibujar: rectángulo", ("R",), "cuadrado croquis"),
    "circle": ("draw.circle", "Dibujar: círculo", ("C",), "redondo diámetro radio croquis"),
    "arc": ("draw.arc", "Dibujar: arco", ("A",), "curva croquis"),
    "polygon": ("draw.polygon", "Dibujar: polígono", ("Y",), "hexagono lados croquis"),
    "stretch": ("surface.stretch", "Estirar una superficie", (), "superficies organica libre botella curva malla suave deformar tirar moldear"),
    "fr_solid": ("surface.solid", "Superficie maciza", (), "superficies rellenar cerrar tapar solido"),
    "fr_wall": ("surface.wall", "Dar grosor a una superficie", (), "superficies pared espesor cascara hueco"),
    "helper": ("draw.helper", "Plano, eje o punto auxiliar", (), "apoyo referencia construccion datum plano de trabajo"),
    "push": ("volume.push", "Empujar o tirar", ("P",), "extruir volumen altura sketchup"),
    "sweep": ("volume.sweep", "Barrido", ("Shift+P",), "sigueme recorrido camino asa gancho moldura tubo barrer"),
    "loft": ("volume.loft", "Transición entre formas", (), "solevar loft perfil perfiles jarron tolva embudo pasar"),
    "revolve": ("volume.revolve", "Revolución", ("Shift+R",), "torno girar eje"),
    "gear": ("volume.gear", "Engranajes", (), "rueda dentada dientes pareja engrana modulo cremallera sinfin corona conico distancia entre ejes"),
    "split": ("combine.split", "Partir en dos piezas", (), "cortar dividir trocear encaje pasadores clavijas cola de milano imprimir"),
    "fit": ("combine.fit", "Ajuste para imprimir", (), "holgura encaje tolerancia plaquita prueba separar entra suelto justo impresora"),
    "move": ("edit.move", "Mover un cuerpo", ("M",), "desplazar flechas distancia sitio colocar"),
    "rotate": ("edit.rotate", "Girar un cuerpo", ("Q",), "rotar grados eje vuelta"),
    "union": ("combine.union", "Unir cuerpos", ("Ctrl+Shift+U",), "sumar fusionar booleana solido"),
    "subtract": ("combine.subtract", "Restar cuerpos", ("Ctrl+Shift+R",), "cortar quitar booleana solido"),
    "intersect": ("combine.intersect", "Intersecar cuerpos", ("Ctrl+Shift+N",), "comun booleana solido"),
    "fillet": ("finish.fillet", "Redondeo", ("Shift+F",), "arista suave radio"),
    "chamfer": ("finish.chamfer", "Chaflán", ("Shift+C",), "bisel arista 45"),
    "shell": ("finish.shell", "Vaciado", (), "hueco pared caja carcasa"),
    "hole": ("finish.hole", "Agujero", (), "taladro broca tornillo rosca"),
    "skim": ("finish.skim", "Refrentar", (), "cara lisa plano fresar"),
    "thread": ("finish.thread", "Rosca por fuera", (), "tornillo varilla tapa bote tarro frasco enroscar exterior macho tapon"),
    "slot": ("finish.slot", "Ranura", (), "canal colisa"),
    "linear": ("repeat.linear", "Patrón lineal", (), "copias fila rejilla repetir"),
    "circular": ("repeat.circular", "Patrón circular", (), "copias alrededor repetir"),
    "mirror": ("repeat.mirror", "Simetría", (), "espejo reflejar"),
    "gem_one": ("gems.one", "Engastar una gema", (), "joyeria piedra diamante asiento garras chaton"),
    "gem_many": ("gems.many", "Engastar varias gemas", (), "joyeria hilera pave granos piedras"),
    "gem_size": ("gems.size", "Gemas: cambiar tamaño", (), "joyeria piedra ancho"),
    "gem_off": ("gems.remove", "Gemas: quitar", (), "joyeria piedra borrar"),
    "jadd": ("jewel.add", "Joya: añadir una forma u otro diseño", (), "joyeria anillo bola gota estrella corazon copiar sculpt pegar"),
    "jstone": ("jewel.stone", "Joya: engastar piedras", (), "joyeria anillo diamante pave halo fila carril garras bisel"),
    "text3d": ("finish.relief", "Grabar y relieve", ("Shift+X",), "texto letras 3d logo dibujo hundido marcar rotular"),
    "flange": ("sheet.flange", "Chapa: pestaña", (), "ala solapa doblar pliegue reborde"),
    "bend": ("sheet.bend", "Chapa: doblar por una línea", (), "plegar pliegue angulo caja plegado"),
    "fold": ("sheet.fold", "Chapa doblada desde un perfil", (), "plegar canto perfil escuadra u z omega bandeja soporte"),
    "unfold": ("sheet.unfold", "Chapa: desplegar", (), "desarrollo abrir plegado plano factor k corte laser"),
    "mass": ("check.mass", "Peso y centro de gravedad", (), "kilos pesar masa gravedad equilibrio volumen superficie"),
    "section": ("view.section", "Vista en sección", (), "corte cortar abrir por dentro interior plano mitad"),
    "laser": ("check.laser", "Piezas para láser", (), "cortar chapa plancha dxf bruto contorno oxicorte plasma"),
    "dim": ("measure.tape", "Medir", ("D", "T"), "distancia cinta metrica mm cota"),
}
# lo del croquis abierto en su sitio: función de la ventana → (acción, nombre, teclas, palabras)
SKETCH = {
    "begin_sketch": ("sketch.new", "Croquis: elegir una cara o un plano y dibujar", (), "dibujar boceto cara plano suelo frente nuevo"),
    "sketch_front": ("sketch.front", "Croquis: de frente", (), "plano 2d recto enderezar vista"),
    "edit_sketch": ("sketch.open", "Croquis: abrirlo en su sitio", (), "editar cambiar dibujo medidas"),
    "finish_sketch": ("sketch.finish", "Croquis: salir", (), "terminar cerrar listo volver"),
    "cancel_sketch": ("sketch.cancel", "Croquis: cancelar los cambios", (), "descartar dejar"),
    "copy_sketch": ("sketch.copy", "Croquis: copiar", ("Ctrl+C",), "duplicar repetir otra cara"),
    "paste_sketch": ("sketch.paste", "Croquis: pegarlo en otra cara o plano", ("Ctrl+V",), "duplicar copia enlazada"),
    "move_sketch": ("sketch.move", "Croquis: cambiarlo de cara o de sitio…", (), "mover girar plano apoyar llevar"),
    "release_sketch": ("sketch.release", "Croquis: soltar el enlace", (), "enlazado independiente separar copia"),
    "trim": ("sketch.trim", "Croquis: recortar una línea", ("Shift+T",), "quitar trozo sobra"),
    "round": ("sketch.round", "Croquis: redondear una esquina", (), "empalme radio"),
    "sketch_dim": ("sketch.dim", "Croquis: cota a lo elegido", (), "medida acotar"),
}
RULES = (("horizontal", "horizontal"), ("vertical", "vertical"), ("parallel", "paralela"), ("perpendicular", "perpendicular"), ("tangent", "tangente"), ("equal", "igual"),
         ("midpoint", "punto medio"), ("concentric", "concéntrica"), ("symmetric", "simétrica"), ("fixed", "fija"), ("coincident", "coincidente"), ("point_on", "sobre la línea"))
# herramienta de un ensamblaje → lo mismo (mover, girar y elegir son las de la pieza)
ASSEMBLY = {
    "add": ("asm.add", "Ensamblaje: añadir una pieza…", (), "traer step iges montaje"),
    "copy": ("asm.copy", "Ensamblaje: otra copia de la pieza elegida", (), "repetir duplicar"),
    "fixed": ("asm.fixed", "Unir piezas: fija", (), "pegar soldar rigida"),
    "faces": ("asm.faces", "Unir piezas: cara con cara", (), "tocar apoyar distancia plano"),
    "axes": ("asm.axes", "Unir piezas: eje con eje", (), "tornillo agujero concentrico alinear"),
    "angle": ("asm.angle", "Unir piezas: ángulo", (), "grados inclinar bisagra"),
    "gear": ("asm.gear", "Unir piezas: engrane", (), "engranaje rueda dientada dientes girar juntas transmision"),
    "gears": ("asm.gears", "Ensamblaje: engranajes, cada rueda una pieza", (), "pareja modulo cremallera sinfin corona conico reduccion dientes"),
    "clash": ("asm.clash", "Ensamblaje: choques", (), "interferencias colision solape"),
    "mass": ("asm.mass", "Ensamblaje: peso y centro de gravedad", (), "kilos pesar masa gravedad equilibrio"),
    "section": ("asm.section", "Ensamblaje: vista en sección", (), "corte cortar abrir por dentro interior plano mitad"),
    "see": ("asm.see", "Ensamblaje: piezas transparentes", (), "transparencia opaca cristal ver detras ocultar"),
    "laser": ("asm.laser", "Ensamblaje: piezas para láser", (), "cortar chapa plancha dxf bruto contorno"),
    "list": ("asm.list", "Ensamblaje: lista de materiales", (), "despiece piezas cantidades"),
}
# herramienta de una pieza soldada → lo mismo
WELD = {
    "wl_line": ("weld.line", "Soldada: línea en 3D", (), "esqueleto bastidor estructura alambre"),
    "wl_rect": ("weld.rect", "Soldada: rectángulo de líneas", (), "marco bastidor cuadro"),
    "wl_member": ("weld.member", "Soldada: perfil", (), "tubo angulo viga pletina biblioteca"),
    "wl_gusset": ("weld.gusset", "Soldada: cartela", (), "refuerzo esquina triangulo escuadra"),
    "wl_end": ("weld.end", "Soldada: tapa, pie o placa", (), "taladros anclaje punta"),
    "wl_corner": ("weld.corner", "Soldada: esquina", (), "inglete tope adaptado copiado encuentro"),
    "wl_bead": ("weld.bead", "Soldada: cordón", (), "soldadura soldar grosor simbolo"),
    "wl_list": ("weld.list", "Soldada: lista de corte y barras", (), "despiece sierra reparto peso"),
}
STYLES = (("tech", "técnico"), ("shaded", "sombreado"), ("wire", "alambre"), ("xray", "rayos X"))

ACTIONS = [
    # Archivo
    _a("file.new", "Pieza nueva", ("Ctrl+N",), effect="disk", keywords="crear proyecto"),
    _a("file.open", "Abrir una pieza o un ensamblaje…", kind="panel", keywords="proyectos montaje conjunto"),
    _a("file.new_weld", "Nueva pieza soldada", effect="disk", keywords="soldadura tubos perfiles bastidor estructura crear"),
    _a("file.new_assembly", "Nuevo ensamblaje", effect="disk", keywords="montaje conjunto piezas crear"),
    _a("file.new_assembly_with", "Nuevo ensamblaje con esta pieza", effect="disk", keywords="montaje conjunto juntar"),
    _a("file.back_to_piece", "Cerrar el ensamblaje y volver a la pieza", keywords="montaje salir"),
    _a("file.rename", "Cambiar el nombre de la pieza…", kind="panel", keywords="renombrar"),
    _a("file.save_version", "Guardar, con una versión", ("Ctrl+S",), effect="disk", keywords="guardar pieza ensamblaje archivo"),
    _a("file.save_as", "Guardar en una carpeta…", ("Ctrl+Shift+S",), effect="disk", keywords="guardar como archivo pfpart pfweld pfasm llevar otro pc copia"),
    _doc("file.import", "Importar de otro programa…", ("Ctrl+I",), keywords="cad solido archivo traer step iges solidworks parasolid sldprt x_t"),
    _doc("piece.recognize", "Reconocer las operaciones de una pieza traída", keywords="redondeos chaflanes agujeros taladros solidworks step importada editar features"),
    _doc("piece.unrecognize", "Quitar las operaciones reconocidas", keywords="volver como se trajo original forma"),
    _doc("file.vector", "Traer un dibujo de VECTOR o un SVG…", keywords="croquis plano enlazar"),
    _a("file.to_render", "Llevar a RENDER, con sus materiales", effect="disk", keywords="imagen realista luz foto"),
    _a("file.to_print", "Llevar a IMPRESIÓN 3D", effect="disk", keywords="imprimir impresora resina filamento laminar"),
    _a("file.to_sculpt", "Pasar una copia a SCULPT", effect="disk", keywords="esculpir figura organico"),
    _a("file.export", "Guardar para otros programas: STEP, IGES, STL, 3MF, OBJ o GLB…", ("Ctrl+E",), effect="disk", keywords="exportar imprimir 3d fabricar cad solidworks"),
    _a("sheet.to_vector", "Chapa: llevar el desplegado a VECTOR", effect="disk", keywords="plano corte laser pliegues"),
    _a("sheet.save_dxf", "Chapa: guardar el desplegado en DXF…", effect="disk", keywords="corte laser taller plegado"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.delete", "Borrar la operación elegida", ("E", "Delete"), keywords="quitar eliminar"),
    _a("piece.color", "Color: pintar la pieza, un grupo, una operación o una cara", ("B",), kind="tool", keywords="pintar colores caras"),
    _doc("piece.group", "Agrupar las operaciones elegidas…", keywords="grupo carpeta juntar ordenar arbol"),
    _doc("piece.material", "Material…", kind="panel", keywords="acero aluminio madera plastico densidad peso de que esta hecha"),
    _doc("piece.sizes", "Tamaños de la pieza…", kind="panel", keywords="tallas variantes tabla configuraciones medidas version grande pequeño"),
    _a("view.helpers", "Ver u ocultar los auxiliares", keywords="planos ejes puntos referencia construccion"),
    _a("view.materials", "Ver materiales", keywords="aspecto textura color madera metal"),
    _a("asm.edit", "Ensamblaje: editar aquí la pieza elegida", undo="none", keywords="dentro contexto sitio cambiar"),
    _a("asm.project", "Ensamblaje: proyectar una arista de otra pieza", kind="tool", keywords="copiar apoyar referencia contexto"),
    _a("asm.finish", "Ensamblaje: terminar de editar la pieza", effect="disk", keywords="acabar poner listo"),
    _a("asm.cancel_edit", "Ensamblaje: dejar de editar la pieza, sin cambios", keywords="descartar volver"),
    _a("window.help", "Atajos de FORMS", ("?",), kind="panel", keywords="ayuda teclas"),
] + [_a(aid, name, keys, kind="tool", keywords=words) for aid, name, keys, words in (*TOOLS.values(), *ASSEMBLY.values(), *WELD.values(), *SKETCH.values())] \
  + [_a("sketch.rule_" + k, f"Croquis: restricción {n}", keywords="sujetar atar condicion") for k, n in RULES] \
  + [_a("view.style_" + k, f"Vista: {n}", keywords="aspecto estilo") for k, n in STYLES]

register_all(ACTIONS + [a for a in nav3d.actions(E) if a.id.removeprefix(E + ".") in COMMON])
