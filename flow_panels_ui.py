"""Paños de gran formato en la ventana de FLOW (el motor es `production.panel_plan`/`export_panels_pdf`).

- En el perfil del taller (`ProfilesDialog`): `add_profile_rows`, `load_profile`, `store_profile`.
- Al exportar: `export(view, páginas)` = diálogo con los ajustes en vigor (perfil + documento), cuántos paños salen
  y el PDF con un paño por página. Lo que se cambia aquí va al documento (`spec(doc)["panels"]`, con Ctrl+Z).
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QLabel, QMessageBox)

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


def add_profile_rows(dlg) -> None:
    dlg.panel_w = _fields(dlg.form)


def load_profile(dlg, p: dict) -> None:
    _load(dlg.panel_w, dict(PR.PANEL_DEFAULTS, **(p.get(KEY) or {})))


def store_profile(dlg, p: dict) -> None:
    p[KEY] = _read(dlg.panel_w)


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
