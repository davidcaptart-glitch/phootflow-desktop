"""Paños de gran formato y acabados de rotulación en la ventana de FLOW (el motor está en `production`).

- En el perfil del taller (`ProfilesDialog`): `add_profile_rows`, `load_profile`, `store_profile` (paños, valores
  de partida de dobladillo y ojales, y el nombre de tinta plana de cada capa técnica, p. ej. «CutContour»).
- Acabados en la página: `add_hem`, `add_eyelets`, `add_die`, `toggle_mirror` (botones de Capas técnicas).
- `set_view_distance`: a cuántos metros se mira la pieza (`spec(doc)["view_m"]`, lo usa el preflight).
- Campaña en varias medidas (`flow_campaign`): `add_campaign_block` (bloque en Elementos), `make_sizes` (un
  documento por medida) y `refresh_campaign` (avisa si el origen cambió; nunca rehace nada).
- Al exportar: `export(view, páginas)` = diálogo con los ajustes en vigor (perfil + documento), cuántos paños salen
  y el PDF con un paño por página. Lo que se cambia aquí va al documento (`spec(doc)["panels"]`, con Ctrl+Z).
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox)

import production as PR

KEY = "panels"
NAME = "Paños de gran formato (PDF, un paño por página)…"
PRINT = (("both", "Con imagen en los dos paños"), ("one", "Con imagen solo en el de encima"))
DIRS = (("auto", "Los menos paños"), ("v", "Tiras verticales"), ("h", "Tiras horizontales"))


def _spin(maxv=100000.0, dec=1):
    s = QDoubleSpinBox()
    s.setRange(0, maxv)
    s.setDecimals(dec)
    s.setSuffix(" mm")
    return s


def _combo(items):
    c = QComboBox()
    for k, n in items:
        c.addItem(n, k)
    return c


def _fields(form: QFormLayout, title: str = "Paños") -> dict:
    w = {"roll_mm": _spin(), "overlap_mm": _spin(), "excess_mm": _spin(),
         "overlap_print": _combo(PRINT), "direction": _combo(DIRS)}
    w["roll_mm"].setSpecialValueText("Sin decir (no se parte)")
    form.addRow(f"{title}: ancho útil del rollo", w["roll_mm"])
    form.addRow(f"{title}: solape", w["overlap_mm"])
    form.addRow(f"{title}: el solape se imprime", w["overlap_print"])
    form.addRow(f"{title}: material de más por lado", w["excess_mm"])
    form.addRow(f"{title}: cómo partir", w["direction"])
    return w


def _load(w: dict, st: dict) -> None:
    for k in ("roll_mm", "overlap_mm", "excess_mm"):
        w[k].setValue(float(st.get(k) or 0))
    for k in ("overlap_print", "direction"):
        w[k].setCurrentIndex(max(0, w[k].findData(st.get(k) or PR.PANEL_DEFAULTS[k])))


def _read(w: dict) -> dict:
    return {"roll_mm": w["roll_mm"].value() or None, "overlap_mm": w["overlap_mm"].value() or None,
            "excess_mm": w["excess_mm"].value(), "overlap_print": w["overlap_print"].currentData(),
            "direction": w["direction"].currentData()}


SIGN_ROWS = (("hem_mm", "Dobladillo (valor de partida)"), ("eyelet_d_mm", "Ojal: diámetro"),
             ("eyelet_inset_mm", "Ojal: distancia al borde"), ("eyelet_every_mm", "Ojal: separación máxima"))


def add_profile_rows(dlg) -> None:
    dlg.panel_w = _fields(dlg.form)
    dlg.sign_w = {}
    for k, lab in SIGN_ROWS:
        dlg.sign_w[k] = _spin()
        dlg.form.addRow(lab, dlg.sign_w[k])
    dlg.spot_w = {}
    for k, (name, _c, _d, default) in PR.TECH.items():
        if k == "cut":          # el corte ya tiene su fila («Nombre de la tinta de corte»)
            continue
        e = QLineEdit()
        e.setPlaceholderText(default)
        dlg.spot_w[k] = e
        dlg.form.addRow(f"Tinta plana: {name.lower()}", e)


def load_profile(dlg, p: dict) -> None:
    _load(dlg.panel_w, dict(PR.PANEL_DEFAULTS, **(p.get(KEY) or {})))
    st = PR.signage_settings(p)
    for k, w in dlg.sign_w.items():
        w.setValue(st[k])
    for k, e in dlg.spot_w.items():
        e.setText((p.get("spots") or {}).get(k, ""))


def store_profile(dlg, p: dict) -> None:
    p[KEY] = _read(dlg.panel_w)
    p["signage"] = {k: w.value() for k, w in dlg.sign_w.items()}
    p["spots"] = {k: e.text().strip() for k, e in dlg.spot_w.items() if e.text().strip()}


# ------------------------------------------------------------------ acabados en la página

SIDES = (("t", "Arriba"), ("b", "Abajo"), ("l", "Izquierda"), ("r", "Derecha"))


def _finish_dialog(view, title: str, rows: list, note: str, accept=None):
    dlg = QDialog(view)
    dlg.setWindowTitle(title)
    f = QFormLayout(dlg)
    vals = {}
    for k, lab, v in rows:
        vals[k] = _spin()
        vals[k].setValue(v)
        f.addRow(lab, vals[k])
    h = QHBoxLayout()
    sides = {}
    for k, lab in SIDES:
        sides[k] = QCheckBox(lab)
        sides[k].setChecked(True)
        h.addWidget(sides[k])
    f.addRow("Lados", h)
    lbl = QLabel(note)
    lbl.setWordWrap(True)
    lbl.setObjectName("muted")
    f.addRow(lbl)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    view._finish_dlg = dlg
    if not (accept(dlg) if accept else dlg.exec() == QDialog.Accepted):
        return None
    return {k: w.value() for k, w in vals.items()}, "".join(k for k, c in sides.items() if c.isChecked())


def add_hem(view, accept=None):
    st = PR.signage_settings(view._profile())
    r = _finish_dialog(view, "Dobladillo", [("hem", "Doblez (mm reales)", st["hem_mm"])],
                       "Valor de partida del perfil de tu taller: el que manda es el suyo. La revisión para imprenta avisa de lo "
                       "que caiga en el doblez.", accept)
    if not r or not r[1]:
        return []
    els = PR.add_hem(view.doc, view.page, r[0]["hem"], r[1])
    view.commit("Añadir dobladillo")
    view.refresh_props()
    return els


def add_eyelets(view, accept=None):
    st = PR.signage_settings(view._profile())
    r = _finish_dialog(view, "Ojales", [("d", "Diámetro (mm)", st["eyelet_d_mm"]),
                                        ("inset", "Distancia al borde (mm)", st["eyelet_inset_mm"]),
                                        ("every", "Separación máxima (mm)", st["eyelet_every_mm"])],
                       "Uno en cada esquina y repartidos por igual. Valores de partida del perfil de tu taller.",
                       accept)
    if not r or not r[1]:
        return []
    v = r[0]
    els = PR.add_eyelets(view.doc, view.page, v["d"], v["inset"], v["every"], r[1])
    view.commit("Añadir ojales")
    view.refresh_props()
    return els


def add_die(view):
    view.add_tech("die", "rect", True)


def toggle_mirror(view) -> bool:
    sp = PR.spec(view.doc)
    sp["mirror"] = not sp.get("mirror")
    if not sp["mirror"]:
        sp.pop("mirror")
    view.commit("Espejo (vinilo por dentro)" if sp.get("mirror") else "Quitar el espejo")
    view.refresh_props()
    return bool(sp.get("mirror"))


def ask(view, profile: dict, accept=None, page: int = 0) -> dict | None:
    """Los ajustes para esta exportación (los del perfil y del documento); None = cancelado."""
    dlg = QDialog(view)
    dlg.setWindowTitle("Paños de gran formato")
    f = QFormLayout(dlg)
    w = _fields(f, "Paños")
    _load(w, PR.panel_settings(profile, view.doc))
    info = QLabel("")
    info.setWordWrap(True)
    info.setObjectName("muted")
    f.addRow(info)
    sc = float(PR.spec(view.doc).get("scale", 1) or 1)
    tw, th = PR.trim_mm(view.doc, page, real=False)
    bleed = PR.px_to_mm(view.doc, view.doc["layout"].get("bleed", 0.0))

    def refresh(*_):
        plan = PR.panel_plan(tw * sc, th * sc, _read(w), bleed * sc)
        info.setText((" ".join(plan["notes"]) if plan["ok"] else plan["reason"]) +
                     "\nLas medidas del rollo, el solape y el material de más los decide tu taller.")
    for x in w.values():
        (x.valueChanged if isinstance(x, QDoubleSpinBox) else x.currentIndexChanged).connect(refresh)
    refresh()
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    view._panels_dlg = dlg
    if not (accept(dlg) if accept else dlg.exec() == QDialog.Accepted):
        return None
    st = _read(w)
    if st != {k: PR.panel_settings(profile, view.doc).get(k) for k in st}:
        PR.spec(view.doc)[KEY] = st
        view.commit("Paños de gran formato")
    return st


def export(view, idx: list[int], profile: dict, path: str | None = None, accept=None) -> list[dict]:
    """PDF de paños de cada página de `idx` (con varias, «-p<n>»). Devuelve los informes."""
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(view, "flow", FE.PRINT, "Los paños de gran formato"):     # versión gratuita (D-274): taller, no
        return []
    st = ask(view, profile, accept, idx[0] if idx else 0)
    if st is None:
        return []
    if path is None:
        base = view.doc.get("name") or "documento"
        path, _ = QFileDialog.getSaveFileName(view, "Paños de gran formato",
                                              os.path.join(os.path.expanduser("~"), f"{base}-paños.pdf"), "*.pdf")
        if not path:
            return []
    reps, msgs, outs = [], [], []
    for i in idx:
        p = path if len(idx) == 1 else f"{os.path.splitext(path)[0]}-p{i + 1}.pdf"
        r = PR.export_panels_pdf(view.doc, i, p, view.cache, profile, st)
        reps.append(r)
        if r.get("ok") or r.get("pages"):
            outs.append(p)
            msgs.append(f"Pág. {i + 1}: {' '.join(r['plan']['notes'])} → {os.path.basename(p)}"
                        + (f"\n⚠ {r['cmyk_note']}" if r.get("cmyk_note") else ""))
        else:
            msgs.append(f"Pág. {i + 1}: {'; '.join(r.get('errors', []))}")
    try:
        import flow_extras as FX
        FX.note_exports(view, outs)
    except Exception:   # noqa: BLE001 — contar en LIBRARY nunca para la exportación
        pass
    if accept is None:
        QMessageBox.information(view, "Flow", "\n".join(msgs))
    return reps


def set_view_distance(view, value: float | None = None) -> float | None:
    """Pide (o pone, con `value`) la distancia de lectura en metros; 0 = sin decir."""
    if value is None:
        from PySide6.QtWidgets import QInputDialog
        cur = PR.view_distance_m(view.doc) or 0.0
        value, ok = QInputDialog.getDouble(view, "Distancia de lectura",
                                           "¿A cuántos metros se mira? (0 = sin decir)\nLa revisión para imprenta avisa de las "
                                           "fotos y los textos que no aguantan esa distancia.", cur, 0, 1000, 1)
        if not ok:
            return None
    sp = PR.spec(view.doc)
    if value:
        sp["view_m"] = float(value)
    else:
        sp.pop("view_m", None)
    view.commit("Distancia de lectura")
    view.refresh_props()
    return value


# ------------------------------------------------------------------ campaña en varias medidas

def add_campaign_block(view, layout) -> None:
    from PySide6.QtWidgets import QPushButton
    t = QLabel("CAMPAÑA EN VARIAS MEDIDAS")
    t.setObjectName("blockTitle")
    layout.addWidget(t)
    view.campaign_lbl = QLabel("Haz este cartel en otras medidas: cada una es un documento propio.")
    view.campaign_lbl.setWordWrap(True)
    view.campaign_lbl.setObjectName("muted")
    layout.addWidget(view.campaign_lbl)
    h = QHBoxLayout()
    b = QPushButton("Otras medidas…")
    b.setObjectName("small")
    b.clicked.connect(lambda: make_sizes(view))
    h.addWidget(b)
    view.campaign_open = QPushButton("Abrir el original")
    view.campaign_open.setObjectName("small")
    view.campaign_open.clicked.connect(lambda: _open_source(view))
    h.addWidget(view.campaign_open)
    layout.addLayout(h)


def refresh_campaign(view) -> dict:
    import flow_campaign as FC
    if not getattr(view, "campaign_lbl", None) or not view.doc:
        return {"kind": "none"}
    st = FC.state(view.doc)
    sizes = PR.spec(view.doc).get("campaign_sizes", [])
    if st["kind"] != "none":
        text = FC.message(st)
    elif sizes:
        text = f"{len(sizes)} medida(s) de esta campaña: " + ", ".join(r.get("product", "") for r in sizes)
    else:
        text = "Haz este cartel en otras medidas: cada una es un documento propio."
    view.campaign_lbl.setText(text)
    view.campaign_open.setVisible(st["kind"] in ("current", "outdated"))
    return st


def _open_source(view):
    import flow_campaign as FC
    st = FC.state(view.doc)
    if st.get("source_path"):
        view.open_path(st["source_path"])


def make_sizes(view, products: list[tuple] | None = None) -> list[str]:
    """Crea un documento por medida (`products` = [(nombre, w_mm, h_mm)…] o se eligen en un diálogo). El documento
    abierto se guarda antes para que el origen quede como se ve. Devuelve las rutas."""
    import flow_campaign as FC
    import flow_store as FS
    if not view.doc:
        return []
    if products is None:
        products = _choose_sizes(view)
        if not products:
            return []
    view.save_now()
    src_path = view.path
    paths = []
    for name, w, h in products:
        d = FC.make_size(view.doc, name, w, h, src_path)
        p = FS.doc_path(view.cfg_dir, d["id"])
        FS.save(view.cfg_dir, d, p)
        FC.note_size(view.doc, d, p)
        paths.append(p)
    view.commit("Medidas de la campaña")
    view.save_now()
    refresh_campaign(view)
    try:
        view.refresh_home()
    except Exception:   # noqa: BLE001 — la lista de recientes se rehace al volver al inicio
        pass
    return paths


def _choose_sizes(view) -> list[tuple]:
    from PySide6.QtWidgets import QListWidget, QListWidgetItem
    from PySide6.QtCore import Qt
    dlg = QDialog(view)
    dlg.setWindowTitle("Otras medidas de la campaña")
    f = QFormLayout(dlg)
    lst = QListWidget()
    for grp in PR.SIGN_GROUPS:
        for r in PR.sign_products(grp):
            it = QListWidgetItem(f"{r['name']}  ·  {grp}" + ("  (orientativa)" if r["orientative"] else ""))
            it.setData(Qt.UserRole, r["name"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            lst.addItem(it)
    f.addRow(lst)
    lbl = QLabel("Cada medida se recoloca como «Cambiar tamaño» de Graphics y queda como un documento propio: "
                 "revísala. Si cambias este cartel, cada medida avisa; no se rehace sola.")
    lbl.setWordWrap(True)
    lbl.setObjectName("muted")
    f.addRow(lbl)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    if dlg.exec() != QDialog.Accepted:
        return []
    out = []
    for n in range(lst.count()):
        it = lst.item(n)
        if it.checkState() == Qt.Checked:
            out.append((it.data(Qt.UserRole), None, None))
    return out
