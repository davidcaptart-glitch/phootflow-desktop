"""FLOW · «Convertir en vector…» (fase 3 de docs/vectorizar_ia_arquitectura.md).

Como en Graphics: la foto elegida (con su encuadre en el marco) pasa por el diálogo común de AI CORE
(`vectorize_ui.convert_to_vector`) y el resultado entra como elemento `vector` de Graphics —Flow pinta los mismos
elementos— **encima** de la foto o **en su lugar**, con su caja, giro y opacidad, y `el["vectorized"]` = trabajo,
origen y perfil. La foto original nunca se toca y «Sustituir» se deshace con Ctrl+Z (un paso del historial).

`place_result` es la parte sin ventana (la usan las pruebas); `convert(view)` es la acción de la ventana: la usa
`attach(view)`, que añade el atajo Ctrl+Mayús+T sin tocar `flow.py` (la sesión de diseño pondrá el menú).
"""
from __future__ import annotations

import os

import graphics_engine as G
from textos import claro

ACTIONS = (("insert", "Insertar encima"), ("replace", "Sustituir la imagen"))
SHORTCUT = "Ctrl+Shift+T"


def can_convert(el: dict | None) -> bool:
    return bool(el and el.get("type") == "image" and el.get("path") and not el.get("locked"))


def source_of(el: dict, max_side: int = 2000):
    """La foto como RGB con el encuadre del marco (None si no se puede abrir)."""
    rgb = G.load_rgb(el["path"], max_side, bool(el.get("as_camera")))
    return None if rgb is None else G.crop_for(el, rgb)


def vector_from_job(eng, job_id: str) -> dict:
    """El resultado como dict de vector de Graphics; con partes que ese elemento no guarda, por el adaptador de
    iconos (degradados y máscaras a PNG), como en Graphics."""
    from ai_core.vectorize import engine as VE
    try:
        return eng.import_as(job_id, "graphics_vector", module="flow")
    except VE.VectorizeError:
        import graphics_online as GO
        return GO.svg_to_vector(eng.clean_svg(job_id))


def place_result(page: dict, el: dict, vec: dict, job_id: str, profile: str | None, action: str) -> dict:
    """Pone el vector en la página, encima de `el` o en su lugar. Devuelve el elemento nuevo."""
    v = G.vector_el(vec, el["x"], el["y"], el["w"], el["h"], rot=el.get("rot", 0.0), opacity=el.get("opacity", 1.0))
    v["vectorized"] = {"job": job_id, "source": el["path"], "profile": profile}
    if el.get("asset"):
        v["vectorized"]["asset"] = el["asset"]
    for k in ("group", "wrap"):
        if el.get(k):
            v[k] = el[k]
    v["name"] = f"{el.get('name') or os.path.splitext(os.path.basename(el['path']))[0]} (vector)"
    i = page["elements"].index(el)
    if action == "replace":
        page["elements"][i] = v
    else:
        page["elements"].insert(i + 1, v)
    return v


def convert(view) -> dict | None:
    """Acción de FlowView: la foto elegida → diálogo → vector encima o en su lugar. Devuelve el elemento nuevo."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    if not getattr(view, "doc", None):
        return None
    sel = view.canvas.selected()
    el = sel[0] if len(sel) == 1 else None
    if not can_convert(el):
        QMessageBox.information(view, "Convertir en vector", "Elige una foto (un marco con imagen, sin bloquear).")
        return None
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        rgb = source_of(el)
    finally:
        QApplication.restoreOverrideCursor()
    if rgb is None:
        QMessageBox.warning(view, "Convertir en vector", "No se pudo abrir la foto.")
        return None
    import vectorize_ui as VU
    from ai_core.vectorize import engine as VE
    action, job_id = VU.convert_to_vector(view, rgb, "flow", ACTIONS,
                                          name=os.path.splitext(os.path.basename(el["path"]))[0],
                                          origin={"path": el["path"], "element": el["id"]})
    if not action:
        return None
    eng = VE.get_engine()
    try:
        vec = vector_from_job(eng, job_id)
    except Exception as e:
        QMessageBox.warning(view, "Convertir en vector", f"No se pudo insertar el resultado: {claro(e)}")
        return None
    page = view.doc["pages"][view.page]
    v = place_result(page, el, vec, job_id, (eng.record(job_id) or {}).get("profile"), action)
    view.canvas.sel = {v["id"]}
    view.commit("Convertir en vector")
    view.canvas.update()
    if hasattr(view, "refresh_props"):
        view.refresh_props()
    return v


def attach(view) -> None:
    """Atajo Ctrl+Mayús+T en una ventana de Flow que no lo tenga (una vez). `FlowView` ya lo instala con sus teclas
    (registro: `flow.add.vectorize`)."""
    if getattr(view, "_vectorize_attached", False):
        return
    from PySide6.QtGui import QKeySequence, QShortcut
    sc = QShortcut(QKeySequence(SHORTCUT), view)
    sc.activated.connect(lambda: convert(view))
    view._vectorize_attached = True
