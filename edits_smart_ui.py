"""Ventana de Edits: objetos inteligentes y ajustes de capa reutilizables (D3; el motor es `edits_smart`).

`EditsView` solo llama a `link`, `build_page`, `show`, `on_loaded` y `fill_menu`; los diálogos pasan por `_ask_text`,
`_ask_choice` e `_info`, que las pruebas sustituyen.
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

import edits_engine as EE
import edits_smart as ES
import settings_link as SL
from studio import ROLE, Section, _btn
from textos import claro

STATE_TEXT = {"ok": "Objeto inteligente: enlazado al original, al día.",
              "modified": SL.tr("⚠ El original ha cambiado: «Actualizar desde el original» trae la versión nueva."),
              "missing": SL.tr("⚠ No se encuentra el original (movido o borrado): «Volver a enlazar…».")}


def _ask_text(view, title, label, text=""):
    t, ok = QInputDialog.getText(view, title, label, text=text)
    return t.strip() if ok and t.strip() else None


def _ask_choice(view, title, label, items):
    t, ok = QInputDialog.getItem(view, title, label, items, 0, False)
    return items.index(t) if ok and t in items else None


def _info(view, text):
    QMessageBox.information(view, "Edits", text)


# ------------------------------------------------------------------ objetos inteligentes

def link(view, lay: dict, src: str) -> None:
    """La capa de imagen recuerda su original (salvo lo que ya vive en la carpeta de Edits)."""
    inside = os.path.normcase(os.path.abspath(src)).startswith(
        os.path.normcase(os.path.abspath(EE.edits_dir(view.folder))) + os.sep)
    if inside:
        ES.unlink(lay)
        return
    try:
        ES.make_smart(lay, src)
    except OSError:
        ES.unlink(lay)


def build_page(view, box) -> None:
    """Estado del enlace y sus botones en la página de propiedades de la imagen."""
    view.smart_info = view._label("")
    view.smart_update = _btn(SL.tr("Actualizar desde el original"), "primary", "Trae la versión nueva del archivo "
                             "original; la capa conserva su sitio, tamaño, giro, máscara y efectos")
    view.smart_update.clicked.connect(lambda: update_layer(view))
    view.smart_relink = _btn(SL.tr("Volver a enlazar…"), "ghost", "Elige dónde está ahora el original")
    view.smart_relink.clicked.connect(lambda: relink_layer(view))
    view.smart_unlink = _btn(SL.tr("Quitar el enlace"), "ghost", "Deja de vigilar el original: queda como imagen normal")
    view.smart_unlink.clicked.connect(lambda: unlink_layer(view))
    view.smart_vector = _btn(SL.tr("Editar en VECTOR"), "ghost", "Abre el dibujo en VECTOR; al volver, «Actualizar desde "
                             "el original» trae los cambios")
    view.smart_vector.clicked.connect(lambda: edit_in_vector(view))
    view.smart_box = Section(SL.tr("Original enlazado"), open_=False)   # plegado; se abre solo si hay algo que hacer
    for w in (view.smart_info, view.smart_update, view.smart_vector, view.smart_relink, view.smart_unlink):
        view.smart_box.lay.addWidget(w)
    box.addWidget(view.smart_box)


def show(view, lay: dict) -> None:
    st = ES.state(lay) if lay else ""
    view.smart_info.setText(STATE_TEXT.get(st, "Imagen sin enlace: es una copia y no cambia si cambia el archivo."))
    view.smart_update.setVisible(st == "modified")
    view.smart_relink.setVisible(st in ("missing", "modified", "ok"))
    view.smart_unlink.setVisible(bool(st))
    view.smart_vector.setVisible(bool(lay) and (lay.get("vector") or {}).get("kind") == "pfvector" and st != "missing")
    sec = getattr(view, "smart_box", None)
    if sec is not None and st in ("modified", "missing"):
        sec.head.setChecked(True)                       # el original cambió o falta: se ve sin buscarlo


def _shell(view):
    w = view.window()
    return w if hasattr(w, "open_in") and hasattr(w, "switch") else None


def edit_in_vector(view) -> bool:
    import edits_vector as EV
    lay = view._layer()
    ok = bool(lay) and EV.edit_in_vector(_shell(view), lay)
    if not ok:
        view.status.setText(SL.tr("No se puede abrir en VECTOR (fuera de PhootFlow o el dibujo ya no está)."))
    return ok


def add_vector(view, path: str, at=None):
    """Capa con el dibujo de VECTOR o el SVG, enlazada (se actualiza si cambia)."""
    import edits_vector as EV
    if not view.doc or not view.folder:
        return None
    sel = view._layer()
    try:
        lay = EV.make_layer(view.doc, view.folder, path, above=sel["id"] if sel and sel["kind"] not in
                            EE.OVERLAY else None, at=at)
    except (OSError, ValueError) as e:
        view.status.setText(f"No se pudo colocar el dibujo: {claro(e)}")
        return None
    view.layer_id = lay["id"]
    view.set_tool("move")
    view._commit("Colocar el dibujo")
    view.status.setText("Dibujo colocado como imagen enlazada: si cambia, Propiedades › «Actualizar desde el "
                        "original».")
    return lay


def pick_vector(view):
    p, _ = QFileDialog.getOpenFileName(view, "Colocar un dibujo de VECTOR o un SVG", "",
                                       "Dibujos (*.pfvector *.svg)")
    if p:
        return add_vector(view, p)
    return None


def update_layer(view, lay=None) -> bool:
    lay = lay or view._layer()
    if not lay or not ES.update(view.folder, lay):
        return False
    view._commit("Actualizar desde el original")
    return True


def update_all(view) -> int:
    n = sum(ES.update(view.folder, l) for l in ES.changed_layers(view.doc))
    if n:
        view._commit("Actualizar objetos inteligentes")
    view.status.setText(f"{n} objeto(s) inteligente(s) actualizado(s)." if n else
                        "Los objetos inteligentes ya están al día.")
    return n


def relink_layer(view, path: str | None = None) -> None:
    lay = view._layer()
    if not lay or lay.get("kind") != "image":
        return
    if path is None:
        path, _ = QFileDialog.getOpenFileName(view, "Volver a enlazar el original", "",
                                              "Imágenes (" + " ".join("*" + e for e in EE.IMAGE_EXT) + ")")
    if path:
        ES.relink(view.folder, lay, path)
        view._commit("Volver a enlazar")


def unlink_layer(view) -> None:
    lay = view._layer()
    if lay and ES.is_smart(lay):
        ES.unlink(lay)
        view._commit("Quitar el enlace")


def on_loaded(view) -> None:
    n = len(ES.changed_layers(view.doc))
    if n:
        view.status.setText(f"{n} imagen(es) enlazada(s) han cambiado en su original: Capa › «Actualizar objetos "
                            "inteligentes» las trae.")


# ------------------------------------------------------------------ ajustes de capa reutilizables

def fill_menu(view, menu) -> None:
    menu.addSeparator()
    view._act(menu, "Actualizar objetos inteligentes", lambda: update_all(view))
    view._act(menu, "Guardar ajustes de capa…", lambda: save_layers(view))
    view._act(menu, "Aplicar ajustes guardados…", lambda: apply_saved(view))
    view._act(menu, "Aplicar ajustes guardados a las fotos elegidas…", lambda: apply_saved(view, others=True))
    view._act(menu, "Borrar ajustes guardados…", lambda: delete_saved(view))


def _chosen_layers(view) -> list[dict]:
    lay = view._layer()
    if lay and ES.reusable(lay):
        return [lay]
    return [l for l in view.doc["layers"] if ES.reusable(l)]


def save_layers(view) -> dict | None:
    if not view.doc:
        return None
    layers = _chosen_layers(view)
    if not layers:
        view.status.setText("No hay capas que valgan para otra foto (ajustes, piel, luz, retrato, fondo, texto, "
                            "logo…).")
        return None
    lay = view._layer()
    name = _ask_text(view, "Guardar ajustes de capa", "Nombre:", (lay or {}).get("name", "") if len(layers) == 1
                     else "Mis ajustes")
    if not name:
        return None
    preset, dropped = ES.make_preset(name, layers)
    ES.save_preset(view.cfg_dir, preset)
    msg = f"«{preset['name']}» guardado con {len(preset['layers'])} capa(s)."
    if dropped:
        msg += " Sin su máscara trazada a mano (no vale en otra foto): " + ", ".join(dropped) + "."
    view.status.setText(msg)
    return preset


def _pick_preset(view, title):
    ps = ES.presets(view.cfg_dir)
    if not ps:
        _info(view, SL.tr("Aún no hay ajustes guardados: elige capas y «Capa › Guardar ajustes de capa…»."))
        return None
    i = _ask_choice(view, title, "Ajustes:", [f"{p['name']} ({len(p['layers'])} capas)" for p in ps])
    return ps[i] if i is not None else None


def apply_saved(view, others: bool = False) -> int:
    if not view.doc:
        return 0
    p = _pick_preset(view, "Aplicar ajustes guardados")
    if not p:
        return 0
    if not others:
        added = ES.apply_preset(view.doc, p)
        if added:
            view.layer_id = added[-1]["id"]
            view._commit("Aplicar «" + p["name"] + "»")
        return len(added)
    rows = sorted({i.row() for i in view.film.selectedIndexes()})
    paths = [view.items[view.film.item(r).data(ROLE)].path for r in rows]
    paths = [q for q in paths if not view.cur or q != view.cur.path]
    if not paths:
        view.status.setText(SL.tr("Elige en la tira las fotos a las que aplicarlo (Ctrl+clic)."))
        return 0
    n = ES.apply_to_photos(view.folder, paths, p, lambda q: EE.base_settings(view.folder, q, None))
    view.status.setText(f"«{p['name']}» aplicado a {n} foto(s).")
    return n


def delete_saved(view) -> None:
    p = _pick_preset(view, "Borrar ajustes guardados")
    if p:
        ES.delete_preset(view.cfg_dir, p["id"])
        view.status.setText(f"«{p['name']}» borrado.")
