"""Inventario de los caminos de exportación (versión gratuita, D-274). Cada función del programa que escribe algo para
fuera (exportadores, «Guardar como», elegir carpeta, publicar) pasa por `free_export` / `free_export_ui` (o por
`export_visible.note_exports`, que llama a `free_export.finish`), o está aquí con el motivo por el que no hace falta.

Si esta prueba falla con una función nueva: haz que pase por la gratuita (`FEU.ask` antes, `FEU.deny` si es de
imprenta o taller, `FE.finish` o `note_exports` después) o añádela aquí con su motivo. Lo busca
`tests/free_export_scan.py` (`python tests/free_export_scan.py` lista lo que falta)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import free_export_scan as S  # noqa: E402

_FOUND = []


def scan():
    if not _FOUND:
        _FOUND.append(S.scan())
    return _FOUND[0]


def uses_free(key: str) -> bool:
    """¿La función `ruta::nombre` pasa por la gratuita? (también las que no llaman a un exportador directamente)."""
    import ast
    rel, name = key.split("::")
    with open(os.path.join(S.ROOT, rel), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return any(S._covered(fn) for fn in ast.walk(tree)
               if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == name)

OWN = "no exporta: guarda o importa lo propio, elige una carpeta de trabajo o copia dentro de PhootFlow"
ENGINE = "motor: lo aplica quien lo llama o la pieza común"
SPACE = "espacio: cerrado en la versión gratuita (piden el derecho del entorno)"
THREE_D = "módulo 3D (D-281): pide la ruta para una exportación que ya pregunta a la gratuita, o lo propio"
REPORT = "informe de comentarios de una revisión, no la obra"
NOT_EXPORT = "no es una salida de archivos (mensajes del encargo o del servidor de herramientas)"

INVENTORY = {
    "academy/ui/library.py::export": OWN + " (tutorial .pftutorial)",
    "ai_order.py::discard_others": NOT_EXPORT,
    "ai_order.py::repeat": NOT_EXPORT,
    "ai_order.py::send": NOT_EXPORT,
    "ai_order_host.py::_compare_act": NOT_EXPORT,
    "ai_order_ui.py::__init__": NOT_EXPORT,
    "ai_system/local_check.py::speed_test": NOT_EXPORT,
    "ai_system/mcp_server.py::error": NOT_EXPORT,
    "ai_system/mcp_server.py::result": NOT_EXPORT,
    "events_frame.py::press": ENGINE + ": pulsa los botones de siempre (events_layout.export_session y export_drive preguntan; app.py, motor)",
    "app.py::_pick": OWN,
    "app.py::export": ENGINE + ": Events escribe con engine.save_sizes y edits_engine.export_for_events (FE.finish)",
    "app.py::export_people": ENGINE + ": como app.py::export",
    "app.py::open_folder": OWN,
    "app.py::pick": OWN,
    "app.py::run": ENGINE + ": el Worker llama a app.py::export",
    "app.py::selftest": "prueba de humo del programa",
    "celebration/photos_view.py::find_source": OWN + " (dice dónde está ahora la carpeta de las fotos: cambia el enlace y no escribe nada)",
    "cuenta_codigo_ui.py::changed": NOT_EXPORT + " (envía el código del móvil al entrar en la cuenta)",
    "edits_psd_ui.py::_ask_save": ENGINE + ": solo pide la ruta; save_psd pregunta antes (FEU.deny, imprenta) y apunta lo guardado (note_exports)",
    "events_adelanto.py::publish": ENGINE + ": «Adelanto» con enlace; module_share.publish aplica FE.finish",
    "events_adelanto_ui.py::_revealed": ENGINE + ": accept pregunta (FEU.ask) y revela con Worker(\"people\") (engine.save_sizes aplica FE.finish); aquí se copian esos JPG",
    "events_adelanto_ui.py::work": ENGINE + ": como events_adelanto_ui.py::_revealed",
    "events_pick_pages.py::accept": ENGINE + ": «Entrégame» revela con Worker(\"people\"), como app.py::export_people (engine.save_sizes aplica FE.finish), y copia esos JPG",
    "events_pick_pages.py::export_now": ENGINE + ": como events_pick_pages.py::accept",
    "events_pick_pages.py::export_saved": ENGINE + ": como events_pick_pages.py::accept",
    "food/menu.py::write_pdf": SPACE + " (Food Studio: el PDF de la carta)",
    "food/menu_view.py::menu_pdf": SPACE + " (Food Studio: el PDF de la carta)",
    "food/menu_view.py::write_dishes": SPACE + " (Food Studio: la lista de platos en CSV para rellenar)",
    "food/view.py::find_photos": OWN + " (dice dónde está ahora la carpeta de las fotos: cambia el enlace y no escribe nada)",
    "graphics_mytemplates_ui.py::act": OWN + " (plantilla .pftemplate, sin fotos ni datos; la obra hecha con ella se exporta desde GRAPHICS)",
    "graphics_psd.py::shot": OWN + " (abrir un PSD: las capas del diseño nuevo, en <diseños>/psd/)",
    "music/live.py::_late": NOT_EXPORT + " (Music: como start, al probar otra vez si no ha arrancado)",
    "music/live.py::off": NOT_EXPORT + " (Music: manda la tecla al proceso que suena)",
    "music/live.py::on": NOT_EXPORT + " (Music: como off)",
    "music/live.py::quiet": NOT_EXPORT + " (Music: como off)",
    "music/live.py::start": NOT_EXPORT + " (Music: dice qué instrumento toca)",
    "nightlife/view.py::find_session": OWN + " (dice dónde está ahora la carpeta de las fotos: cambia el enlace y no escribe nada)",
    "portrait/view.py::find_session": OWN + " (dice dónde está ahora la carpeta de las fotos: cambia el enlace y no escribe nada)",
    "product/cutout.py::load": OWN + " (lee la foto con lo de Studio y Edits para recortarla; no escribe nada)",
    "signage/view.py::find_photos": OWN + " (dice dónde están ahora las fotos movidas: cambia el enlace en las láminas del proyecto y no saca nada fuera)",
    "signage/view.py::find_references": OWN + " (dice dónde están ahora las fotos del vehículo: cambia el enlace en el proyecto y no saca nada fuera)",
    "usuario_clave_ui.py::_ask_file": OWN + " (el código de recuperación de tu clave)",
    "sports/view.py::find_session": OWN + " (dice dónde está ahora la carpeta de las fotos: cambia el enlace y no escribe nada)",
    "storage_settings_ui.py::_go": OWN + " (dónde dejar una copia recuperada)",
    "storage_settings_ui.py::add_synced": OWN,
    "storage_settings_ui.py::pick_disk": OWN + " (el disco de copias)",
    "storage_settings_ui.py::pick_folder": OWN + " (tu carpeta de trabajo)",
    "event_presets.py::export": OWN + " (un preset tuyo)",
    "event_presets_ui.py::_ask_save": OWN + " (un preset tuyo)",
    "event_presets_ui.py::mine_menu": OWN + " (un preset tuyo)",
    "library_cloud_ui.py::ask_folder": OWN + " (dónde buscar lo que se ha perdido)",
    "brand_core/guidelines.py::export_pdf": SPACE + " (Brand Studio)",
    "brand_core/package.py::_write_logos": SPACE + " (Brand Studio)",
    "brand_core/package.py::_write_manual": SPACE + " (Brand Studio)",
    "brand_core/package.py::_write_templates": SPACE + " (Brand Studio)",
    "brand_studio/mockups_ui.py::_ask_open": SPACE + " (la lámina de presentación)",
    "brand_studio/mockups_ui.py::_ask_save": SPACE + " (la imagen de la maqueta, con su rótulo «Simulación»)",
    "brand_studio/mockups_ui.py::to_render": SPACE + "; además es la escena para RENDER, en la carpeta de las maquetas",
    "brand_studio/view.py::export_brand": SPACE,
    "brand_studio/view.py::export_manual": SPACE,
    "celebration/photos_view.py::import_card": SPACE,
    "celebration/photos_view.py::link_session": SPACE,
    "collab/proposal_render.py::_render": ENGINE + ": proposal_render.render aplica FE.finish",
    "collab/transport/flow_compat.py::publish": ENGINE + ": Flow prepara las imágenes en _render_share (FE.finish)",
    "celebration/delivery.py::publish": SPACE + "; con enlace, además module_share.publish aplica FE.finish",
    "celebration/gallery_view.py::_build": SPACE + " (el botón de la galería)",
    "celebration/gallery_view.py::send": SPACE,
    "celebration/album.py::export_pdf": SPACE + "; además, la página no lo ofrece si `pdf_blocked` (FE.blocked de imprenta)",
    "celebration/album_view.py::_ask_path": SPACE + " (dónde guardar el PDF)",
    "celebration/album_view.py::save_pdf": SPACE + "; no sigue si `pdf_blocked`",
    "celebration/final_view.py::choose": SPACE + " (dónde guardar la entrega)",
    "celebration/final_view.py::share": SPACE + ": llama a final.publish",
    "celebration/final_view.py::up": SPACE + ": llama a final.publish",
    "celebration/final.py::prepare": SPACE + " (entrega final); el PDF del álbum, con `pdf_blocked`",
    "celebration/final.py::publish": SPACE + "; además module_share.publish aplica FE.finish",
    "collab/transport/person_share.py::publish": ENGINE + ": galería por correo; hoy solo la llaman espacios",
    "collab_portal_ui.py::publish": "portal de ENTITY HUB: archivos de LIBRARY, no de un módulo; sube con su perfil "
                                    "de protección (marca y tamaño). Por confirmar con David",
    "collab_portal_ui.py::run": "como collab_portal_ui.py::publish",
    "collab_reviews_ui.py::_paint_detail": REPORT + " (el botón que llama a export_pdf)",
    "collab_reviews_ui.py::export_pdf": REPORT,
    "dtf/cut_ui.py::export_cut": SPACE + " (DTF)",
    "dtf/export_ui.py::choose_folder": SPACE + " (DTF)",
    "dtf/preflight_ui.py::export_report": SPACE + " (DTF)",
    "dtf/prep_ui.py::__init__": SPACE + " (DTF: el botón que llama a export_png)",
    "dtf/prep_ui.py::export_png": SPACE + " (DTF)",
    "dtf/white_ui.py::export_mask": SPACE + " (DTF)",
    "edits.py::convert_to_vector": OWN + " (una capa nueva en Edits)",
    "edits_engine.py::export": ENGINE,
    "engraving/image_page.py::save_png": SPACE,
    "engraving/imageprep.py::export_svg_processed": SPACE,
    "engraving/material_page.py::save_csv": SPACE,
    "engraving/model.py::export_svg": SPACE,
    "engraving/view.py::export_svg": SPACE,
    "illustration/model.py::export_pdf": SPACE + "; además la pregunta la hace illustration/view.py::export",
    "illustration/model.py::export_svg": SPACE + "; además la pregunta la hace illustration/view.py::export",
    "illustration/view.py::_path": SPACE + " (pide la ruta de una exportación que ya ha preguntado)",
    "events_export_visible.py::export": ENGINE + ": export_visible.run llama a note_exports",
    "fashion_collection_ui.py::__init__": ENGINE + ": el botón llama a export_sheet (FEU.ask + _note_export)",
    "fashion_collection_ui.py::_ask_path": ENGINE + ": lo pide export_sheet",
    "fashion_design.py::_write_design_svg": OWN + " (recurso interno de Fashion)",
    "fashion_dtf_ui.py::_send": ENGINE + ": solo desde fashion.send_to_dtf, que lo niega en gratuita",
    "flow.py::scan_session": OWN,
    "flow.py::share_report": REPORT,
    "flow_actions.py::handlers": ENGINE + ": flow_extras.export_epub lo niega en gratuita",
    "flow_render.py::export_raster": ENGINE,
    "flow_story_ui.py::_save": REPORT,
    "forms_sheet_view.py::send_vector": OWN + " (el desplegado como dibujo de VECTOR, que exporta con sus reglas)",
    "forms/out.py::package": OWN + " (el archivo de FORMS; en la gratuita, sin el STEP: lo decide forms_files.publish)",
    "forms_files.py::_after_save": OWN + " (el archivo de FORMS que se guarda en una carpeta)",
    "forms_files.py::save_as": OWN + " (el archivo de FORMS: en la gratuita va sin el STEP para otros programas)",
    "forms_view.py::_save_path": THREE_D,
    "forms_laser_view.py::_dir": THREE_D + " (solo desde save_dxf, que antes pregunta con FEU.deny)",
    "graphics.py::open_session_designer": OWN,
    "graphics_dialogs.py::save_vector": ENGINE + ": solo desde Exportar › «Vectorizado para imprenta», negado en "
                                                 "gratuita",
    "graphics_engine.py::export_raster": ENGINE,
    "nightlife/delivery.py::publish": SPACE + "; con enlace, además module_share.publish aplica FE.finish",
    "nightlife/delivery.py::publish_delivery": SPACE + "; además module_share.publish aplica FE.finish",
    "nightlife/privacy_view.py::_ask_path": SPACE + " (dónde guardar el registro en PDF)",
    "nightlife/share_view.py::_gallery": SPACE + " (el botón de la galería)",
    "nightlife/share_view.py::make": SPACE,
    "nightlife/share_view.py::send": SPACE,
    "portrait/delivery.py::publish_delivery": SPACE + "; además module_share.publish aplica FE.finish",
    "portrait/delivery.py::publish_gallery": SPACE,
    "realestate/handover.py::_material": SPACE + " (ficha, folleto y cartel de la entrega a la inmobiliaria)",
    "realestate/handover.py::share": SPACE + "; además module_share.publish aplica FE.finish",
    "realestate/handover_view.py::choose_dest": SPACE + " (dónde guardar la entrega)",
    "realestate/marketing.py::export_pdf": SPACE,
    "realestate/marketing_view.py::save_pdf": SPACE,
    "realestate/delivery.py::publish_delivery": SPACE + "; además module_share.publish aplica FE.finish",
    "realestate/delivery.py::publish_gallery": SPACE + "; además module_share.publish aplica FE.finish",
    "vector_svg.py::_paint_attr": ENGINE + ": el relleno de motivo dentro del SVG; lo escribe quien exporta (vector.py::export_dialog, export_batch)",
    "workspaces/photo_delivery.py::render": SPACE + " (lo común de los espacios de fotografía)",
    "portrait/delivery_view.py::make_delivery": SPACE,
    "portrait/delivery_view.py::comp_card_pdf": SPACE,
    "sports/faces_ui.py::print_form": SPACE + " (el permiso de caras para firmar, no una foto)",
    "sports/finder_ui.py::_pick": SPACE + " (carpeta donde copiar lo ya exportado en Events)",
    "jewelry/photos_page.py::to_render": OWN + " (la escena, dentro del proyecto, para abrirla en RENDER)",
    "tattoo/model_ui.py::_from_sculpt": OWN + " (la figura de SCULPT, dentro del proyecto)",
    "tattoo/sheet_ui.py::save": SPACE,
    "tattoo/store.py::add_scan": OWN + " (el escaneo, en la carpeta privada del proyecto)",
    "tattoo/try3d.py::save_image": SPACE,
    "graphics_engine.py::export_vectorized": ENGINE,
    "graphics_magic_ui.py::pick_folder": OWN,
    "graphics_vector_link.py::_svg": OWN + " (dibujo de VECTOR enlazado)",
    "library_models3d_ui.py::add_folder": OWN,
    "library_ui.py::add_folder": OWN,
    "live/deliver.py::run": SPACE + " (En directo); además escribe con engine.save_sizes",
    "live/develop.py::develop": SPACE + " (En directo)",
    "live/view.py::_choose_dir": SPACE + " (En directo)",
    "module_share_ui.py::_edits": ENGINE + ": module_share.publish aplica FE.finish",
    "module_share_ui.py::_graphics": ENGINE + ": module_share.publish aplica FE.finish",
    "module_share_ui.py::_studio": ENGINE + ": module_share.publish aplica FE.finish",
    "module_share_ui.py::_vector": ENGINE + ": module_share.publish aplica FE.finish",
    "module_share_ui.py::run": ENGINE + ": module_share.publish aplica FE.finish",
    "nightlife/view.py::import_photos": SPACE,
    "nightlife/view.py::link_session": SPACE,
    "portrait/view.py::import_photos": SPACE,
    "portrait/view.py::link_folder": SPACE,
    "print3d/view.py::_save_path": SPACE,
    "print3d/view.py::open_in_program": SPACE + " (guarda en la carpeta del trabajo y lo abre)",
    "print3d/view.py::save_as": SPACE,
    "packs/render.py::export_all": SPACE + " (packs de SPORTS: «Jornada de partido»)",
    "packs/view.py::_pick_folder": SPACE + " (la carpeta de salida de los packs de SPORTS)",
    "team_series_ui.py::add_many": OWN + " (la carpeta de la sesión de la que se recortan las fotos de grupo)",
    "product/shop_ui.py::__init__": SPACE + " (la lista en CSV de la página «Tienda»)",
    "product/view.py::_change_folder": SPACE,
    "scan/build.py::glb": ENGINE + ": el modelo del escaneo; la ventana exporta por scan_ui.export, que pregunta a la gratuita",
    "scan/session.py::size": ENGINE + ": el modelo guardado en la carpeta del propio escaneo",
    "scan_ui.py::out": ENGINE + ": lleva a `export` (que se niega en gratuita) o abre el modelo en otro módulo",
    "product/view.py::_pick": SPACE,
    "production.py::export_package": ENGINE + ": el paquete de Flow se niega en gratuita (flow._free_blocked)",
    "proposals_ui.py::_run_publish": ENGINE + ": proposal_render.render aplica FE.finish",
    "proposals_ui.py::work": ENGINE + ": proposal_render.render aplica FE.finish",
    "realestate/view.py::link_session": SPACE,
    "render3d/queue.py::_image": ENGINE + ": como _motion; el PSD por capas y el giro se piden ya al tamaño del límite en RenderView.render",
    "render3d/queue.py::_motion": ENGINE + ": la cola de RENDER apunta cada resultado con note_exports (FE.finish)",
    "render_view.py::_save_path": THREE_D,
    "sculpt_view.py::_save_path": THREE_D,
    "shell_panes.py::_ask_folder": ENGINE + ": «Exportar lo que ves» = export_visible.plan/run (fmt_blocked, "
                                            "note_exports)",
    "shell_welcome_host.py::profile": OWN,
    "shortcuts_ui.py::_ask_path": OWN + " (perfil de atajos)",
    "shortcuts_ui.py::export": OWN + " (perfil de atajos)",
    "signage/measure_page.py::print_sheet": SPACE + " (la hoja para medir el vehículo)",
    "signage/review_page.py::make": SPACE + " (los archivos para el taller)",
    "signage/view.py::export_face_png": SPACE,
    "signage/view.py::export_proof": SPACE,
    "signage/view.py::export_template": SPACE,
    "sports/view.py::export_file": SPACE,
    "sports/view.py::import_photos": SPACE,
    "sports/view.py::link_session": SPACE,
    "studio.py::_preset_menu": OWN + " (preset de Studio)",
    "studio.py::illustration_to_vector": OWN + " (dibujo .pfvector que se abre en VECTOR)",
    "studio_engine.py::export_events": ENGINE + ": escribe con engine.save_delivery/save_sizes (FE.finish)",
    "tattoo/thumbs.py::_vector": SPACE + " (miniaturas)",
    "vector.py::_export_folder": ENGINE + ": la carpeta de export_batch (FEU + FE.finish)",
    "vector.py::save_as": OWN + " (.pfvector)",
    "vector.py::save_now": OWN + " (.pfvector)",
    "vector_canvas.py::copy_selection": OWN + " (copiar al portapapeles)",
    "vector_hooks.py::_ask_path": ENGINE + ": lo pide export_eps_dialog, negado en gratuita",
    "vector_technical_dxf_ui.py::_ask_save": ENGINE + ": lo pide save_dialog, negado en gratuita",
    "visor/client.py::call": NOT_EXPORT + " (Visor: mensaje a su proceso de lectura)",
    "free_export.py::_limit_tiff16": ENGINE + " (la propia pieza de la gratuita)",
    "visor/window.py::open_at": NOT_EXPORT + " (Visor: «Abrir en…» pasa la ruta a PhootFlow)",
    "workspace_context_ui.py::export": OWN + " (perfil de trabajo .pfperfil)",
    "video/view.py::export_edit": "la lista de cortes (.otio) y el sonido propio del proyecto, no el vídeo: también en la gratuita (David, 30/12/2026: «Sí, también gratis»)",
    "video/view.py::session_menu": OWN + " (solo elige de qué carpeta traer fotos y vídeos)",
}


class InventoryTest(unittest.TestCase):
    def test_every_export_goes_through_free_or_is_listed(self):
        found = scan()
        missing = sorted(k for k, (_c, cov) in found.items() if not cov and k not in INVENTORY)
        self.assertEqual(missing, [], "Caminos de exportación nuevos sin la versión gratuita (ver el docstring)")

    def test_inventory_is_current(self):
        found = scan()
        stale = sorted(k for k in INVENTORY if k not in found or found[k][1])
        self.assertEqual(stale, [], "Quítalos del inventario: ya no existen o ya pasan por la gratuita")

    def test_the_modules_main_exports_are_covered(self):
        for k in ("studio.py::export_dialog", "edits.py::_export", "edits.py::export_vectorized",
                  "graphics_view_tools.py::export", "vector.py::export_dialog", "vector.py::export_batch",
                  "vector_hooks.py::export_eps_dialog", "vector_pdf_ui.py::export_dialog",
                  "vector_technical_dxf_ui.py::save_dialog", "fashion.py::save_image",
                  "fashion.py::export_techpack", "fashion.py::export_glb", "fashion.py::export_turntable",
                  "fashion.py::_save_product_shots", "fashion.py::send_to_dtf", "flow.py::export_dialog",
                  "flow.py::_render_share", "flow_panels_ui.py::export", "flow_extras.py::export_epub",
                  "engine.py::save_sizes", "edits_engine.py::export_for_events", "export_visible.py::run",
                  "collab/transport/module_share.py::publish", "collab/proposal_render.py::render",
                  "vectorize_ui.py::_common", "forms_files.py::export_dialog", "forms_sheet_view.py::save_dxf",
                  "sculpt_view.py::export_dialog", "signage/produce.py::produce", "engraving/gcode.py::save", "render_view.py::render", "render3d/queue.py::_note",
                  "video/view.py::export", "video/export.py::_once", "motion/view.py::export_as", "music/export.py::wav"):
            self.assertTrue(uses_free(k), k)


if __name__ == "__main__":
    unittest.main()
