"""Acciones de Studio. Las funciones las pone `studio_actions.handlers(view)`; la ventana las enlaza e instala sus
teclas con `studio_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí»).

Las teclas son las que tenía `StudioView` escritas a mano (`via="shortcut"`: las instala `AB.install_shortcuts`).
Intro y Esc del marco de recorte no están: solo valen con el marco a la vista y las enciende y apaga la ventana.
"""
from dataclasses import replace

from actions.registry import Action, register_all

E = "studio"


def _a(aid, name, keys=(), **kw):
    return Action("studio." + aid, E, name, keys=tuple(keys), **kw)


def _dev(aid, name, keys=(), **kw):
    """Cambia los ajustes de la foto y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


UPRIGHT = (("level", "Perspectiva: nivel"), ("vertical", "Perspectiva: verticales"),
           ("full", "Perspectiva: completa"), ("off", "Perspectiva: quitar"))

ACTIONS = [
    # Archivo
    _a("file.export", "Exportar las fotos elegidas…", ("Ctrl+E",), effect="disk", keywords="guardar jpg"),
    _a("file.vectorize", "Versión ilustrada (vector)…", effect="disk", grant="ai.vectorization",
       keywords="ilustracion svg"),
    # Edición
    _dev("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _dev("edit.redo", "Rehacer", ("Ctrl+Y",), undo="none"),
    _a("edit.copy_settings", "Copiar ajustes", ("Ctrl+Shift+C",), effect="none"),
    _dev("edit.paste_settings", "Pegar ajustes", ("Ctrl+Shift+V",), keywords="sincronizar aplicar"),
    _dev("edit.sync_selected", "Sincronizar las elegidas con esta", keywords="copiar ajustes varias"),
    # Foto
    _dev("photo.reset", "Restablecer los ajustes", keywords="borrar empezar"),
    _dev("photo.auto", "Ajuste automático", keywords="auto exposicion"),
    _a("photo.virtual_copy", "Crear copia virtual", ("Ctrl+'",), effect="disk", keywords="duplicar version"),
    _a("photo.snapshot", "Guardar una instantánea…", effect="disk", keywords="estado guardar version"),
    _a("photo.merge_hdr", "Combinar en HDR…", effect="disk", keywords="horquillado exposiciones unir fotos"),
    _a("photo.merge_pano", "Combinar en panorama…", effect="disk", keywords="panoramica unir coser fotos"),
    # Valorar
    _a("rate.pick", "Marcar como elegida", ("P",), effect="document", keywords="bandera"),
    _a("rate.reject", "Marcar como rechazada", ("X",), effect="document", keywords="bandera descartar"),
    _a("rate.unflag", "Quitar la bandera", ("U",), effect="document"),
    *[_a(f"rate.stars_{n}", f"{n} estrellas" if n != 1 else "1 estrella", (str(n),), effect="document",
         palette=n > 0, keywords="valorar") for n in range(6)],
    # Revelado
    _a("develop.crop", "Recortar y enderezar", ("R",), kind="toggle", keywords="marco girar"),
    _dev("develop.bw", "Blanco y negro", ("V",), kind="toggle", keywords="b/n monocromo"),
    _dev("develop.splash", "Color selectivo", ("C",), kind="toggle", keywords="un color b/n"),
    _dev("develop.straighten_auto", "Enderezar automáticamente", keywords="nivel horizonte"),
    *[_dev("geometry." + k, n, keywords="upright vertical arquitectura") for k, n in UPRIGHT],
    # Máscaras
    _a("mask.show", "Ver la zona de la máscara", ("O",), kind="toggle", keywords="superponer magenta"),
    _dev("mask.toggle", "Activar o desactivar la máscara", ("H",), kind="toggle"),
    # Vista
    _a("view.before", "Ver el antes", ("\\",), kind="toggle"),
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.zoom_toggle", "Acercar al 100 % / encajar", ("Z",), keywords="zoom"),
    _a("view.survey", "Encuesta: las elegidas a la vez", ("N",), kind="toggle",
       keywords="comparar varias fotos elegir parecidas"),
    _a("view.softproof", "Prueba de color (ver como saldrá impresa)", kind="toggle",
       keywords="imprimir impresora perfil icc papel cmyk fuera de gama softproof"),
]

# Herramientas de la IA (D-164, primer lote de A1): ajustes de la foto que se deshacen con Ctrl+Z, lo que se ve y
# las marcas (valoración y bandera: sin Ctrl+Z propio, se preguntan). Fuera: deshacer y rehacer (lo hace el motor con
# su punto de control), copiar, pegar y sincronizar ajustes (portapapeles; sincronizar toca varias fotos), exportar,
# copias, instantáneas, HDR y panorama (disco y diálogos), recortar (marco con el ratón), color selectivo
# (cuentagotas) y la prueba de color (sin perfil abre un menú).
AI_TOOLS = (
    "studio.photo.auto", "studio.photo.reset", "studio.develop.bw", "studio.develop.straighten_auto",
    "studio.geometry.level", "studio.geometry.vertical", "studio.geometry.full", "studio.geometry.off",
    "studio.mask.toggle", "studio.mask.show",
    "studio.rate.pick", "studio.rate.reject", "studio.rate.unflag",
    "studio.rate.stars_0", "studio.rate.stars_1", "studio.rate.stars_2", "studio.rate.stars_3",
    "studio.rate.stars_4", "studio.rate.stars_5",
    "studio.view.before", "studio.view.split", "studio.view.zoom_toggle", "studio.view.survey",
)
ACTIONS = [replace(a, ai=True) if a.id in AI_TOOLS else a for a in ACTIONS]

register_all(ACTIONS)
