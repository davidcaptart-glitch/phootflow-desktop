"""Revisiones de Colaboración (maqueta APROBADA Colab2, D-256): lista, revisión abierta y visor de un elemento.

Lista con filtros (Abiertas · Cambios pedidos · Aprobadas · Final · Archivadas) y «x de y aprobados». Abierta:
estado, «Hace falta» (basta uno · todos · N de M), Pedir revisión (solo en borrador), Rechazar, «Cerrar como final»
(apagado hasta que esté todo aprobado; bloquea la versión y la marca «Aprobado» en LIBRARY, con confirmación),
Archivar e Informe PDF; participantes con lo que han decidido; lo que el cliente escribió en Drive sobre esta
revisión y aún no has confirmado («¿es una aprobación?» → Confirmar / Solo comentario: nada se aprueba solo); y los
elementos. Clic en un elemento = el visor: la vista de la ronda anterior junto a la actual
(`collab.review_views`; lo de antes de guardarlas dice que no está), decidir a mano
(manda sobre las demás), lo decidido por versión e hilos (responder, resolver, reabrir). Lo que llega de Drive sale
«sin verificar»: Drive no dice quién es de verdad. Motores: `collab.review`, `review_flow`, `inbox`, `review_pdf`."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout,
                               QWidget)

import collab_overview as CO
import collab_ui as CU
import settings_link as SL
import share_ui as SHU
import theme as T
from textos import claro

tr = SL.tr
_lbl, _btn = SHU._lbl, SHU._btn
FILTERS = (("open", tr("Abiertas")), ("changes", tr("Cambios pedidos")), ("approved", tr("Aprobadas")),
           ("final", tr("Final")), ("archived", tr("Archivadas")))
KINDS = {"flow": tr("Revisión de Flow"), "events": tr("Entrega de Events"), "brand": tr("Aplicación de marca"),
         "signage": tr("Rotulación"), "tattoo": tr("Tatuaje"), "history": tr("Propuesta"),
         "graphics": tr("Diseño de Graphics"), "": tr("Revisión")}
COLOR = {"approved": T.OK, "final": T.OK, "changes_requested": T.WARN, "rejected": T.DANGER}

QSS = f"""
QFrame#rvList {{ border-right: 1px solid {T.LINE}; }}
QPushButton#rvRow {{ border: 1px solid transparent; border-radius: 9px; padding: 8px 10px; text-align: left;
    background: transparent; color: {T.TEXT}; }}
QPushButton#rvRow:checked {{ background: {T.SURFACE_3}; border-color: {T.EDGE}; color: {T.lit()}; }}
QPushButton#rvRow:hover {{ color: {T.lit()}; }}
QFrame#rvBox {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#rvWarn {{ background: {T.veil(T.WARN, 26)}; border: 1px solid {T.veil(T.WARN, 90)}; border-radius: 9px; }}
QPushButton#rvItem {{ border: 1px solid {T.LINE}; border-radius: 8px; padding: 7px 10px; text-align: left;
    background: {T.SURFACE_2}; color: {T.TEXT}; }}
QPushButton#rvItem:hover {{ border-color: {T.EDGE_HOVER}; color: {T.lit()}; }}
QLabel#rvImg {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px; color: {T.MUTED}; }}
"""


def _pill(status: str) -> object:
    from collab import review as RV
    lb = _lbl(("🔒 " if status == RV.FINAL else "") + tr(RV.STATES.get(status, status)), "shPill")
    c = COLOR.get(status, T.TEXT_SOFT)
    lb.setStyleSheet(f"color: {c}; background: {CU._alpha(c, 38)}; border-radius: 9px; padding: 2px 9px; "
                     f"font-size: 11px; font-weight: 600;")
    return lb


def _when(t) -> str:
    return time.strftime("%d/%m", time.localtime(t)) if t else "—"


class RowButton(QPushButton):
    """Una fila de la lista: cada línea con puntos suspensivos si no cabe y el texto entero al pasar el ratón. No
    ensancha la lista (ancho `Ignored`)."""
    PAD = 22

    def __init__(self, *lines: str):
        super().__init__()
        self.lines = [x for x in lines if x]
        self.setToolTip("\n".join(self.lines))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._elide()

    def _elide(self) -> None:
        fm = self.fontMetrics()
        w = max(40, self.width() - self.PAD)
        self.setText("\n".join(fm.elidedText(x, Qt.ElideRight, w) for x in self.lines))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._elide()

    def sizeHint(self):
        h = super().sizeHint()
        h.setHeight(self.fontMetrics().lineSpacing() * len(self.lines) + 18)
        return h


class ReviewsPage(QWidget):
    def __init__(self, cfg_dir: str, screen=None, parent=None):
        super().__init__(parent)
        self.setStyleSheet(QSS)
        self.cfg = cfg_dir
        self.screen = screen
        self.filter = "open"
        self.rid = ""
        self.key = ""
        self.last_note = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._list())
        self.right = QStackedWidget()
        self.detail = QWidget()
        self.viewer = QWidget()
        self.right.addWidget(self._scroll(self.detail))
        self.right.addWidget(self._scroll(self.viewer))
        root.addWidget(self.right, 1)

    # -------------------------------------------------------------- utilidades
    def _rv(self):
        from collab import review as RV
        return RV.Reviews.for_cfg(self.cfg)

    @staticmethod
    def _scroll(w: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w.setObjectName("ccBody")
        QVBoxLayout(w).setContentsMargins(26, 18, 26, 18)
        sc.setWidget(w)
        return sc

    def say(self, text: str) -> None:
        self.last_note = text
        if self.screen is not None and hasattr(self.screen, "sub"):
            self.screen.sub.setText(text)

    def _ask(self, title: str, text: str) -> bool:          # se sustituye en pruebas
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    # -------------------------------------------------------------- lista
    def _list(self) -> QWidget:
        f = QFrame()
        f.setObjectName("rvList")
        f.setFixedWidth(320)
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 18, 12, 12)
        v.setSpacing(6)
        v.addWidget(_lbl(tr("Colaboración › Revisiones"), "shMuted"))
        self.count_lb = _lbl(tr("Revisiones"), "shH1")
        v.addWidget(self.count_lb)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        self.chips = {}
        grp = QButtonGroup(self)
        row2 = QHBoxLayout()
        row2.setSpacing(4)
        for n, (key, text) in enumerate(FILTERS):
            b = QPushButton(text)
            b.setObjectName("ibChip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            grp.addButton(b)
            (chips if n < 3 else row2).addWidget(b)
            self.chips[key] = b
        chips.addStretch(1)
        row2.addStretch(1)
        self.chips["open"].setChecked(True)
        v.addLayout(chips)
        v.addLayout(row2)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ccBody")
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 4, 0, 0)
        self.rows.setSpacing(4)
        self.rows.addStretch(1)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        self.row_group = QButtonGroup(self)
        return f

    def _matches(self, status: str) -> bool:
        from collab import review as RV
        return status in {"open": (RV.DRAFT, RV.READY, RV.IN_REVIEW), "changes": (RV.CHANGES,),
                          "approved": (RV.APPROVED,), "final": (RV.FINAL,),
                          "archived": (RV.ARCHIVED, RV.REJECTED)}[self.filter]

    def reviews(self) -> list[dict]:
        if not CO.exists(self.cfg):
            return []
        rv = self._rv()
        try:
            out = []
            for r in rv.all():
                its = rv.items(r["id"])
                r["n_items"] = len(its)
                r["n_ok"] = sum(1 for i in its if i["status"] == "approved")
                out.append(r)
            return out
        finally:
            rv.close()

    def set_filter(self, key: str) -> None:
        self.filter = key
        self.chips[key].setChecked(True)
        self.refresh()

    def focus_on(self, review: str = "", **_kw) -> None:
        if review:
            self.rid, self.key = review, ""
            for r in self.reviews():
                if r["id"] == review and not self._matches(r["status"]):
                    for k, _t in FILTERS:
                        self.filter = k
                        if self._matches(r["status"]):
                            break
                    self.chips[self.filter].setChecked(True)
        self.refresh()

    def refresh(self) -> None:
        allr = self.reviews()
        self.count_lb.setText(tr("Revisiones · {n}").format(n=len(allr)) if allr else tr("Revisiones"))
        while self.rows.count() > 1:
            it = self.rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        shown = [r for r in allr if self._matches(r["status"])]
        for r in shown:
            from collab import review as RV
            b = RowButton(r["title"], f"{KINDS.get(r['origin'], r['origin'])} · {tr(RV.STATES.get(r['status'], ''))}"
                          " · " + (tr("{a} de {n} aprobados").format(a=r["n_ok"], n=r["n_items"])
                                   if r["n_items"] else "—"))
            b.setObjectName("rvRow")
            b.setCheckable(True)
            b.setChecked(r["id"] == self.rid)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=r["id"]: self.open_review(i))
            self.row_group.addButton(b)
            self.rows.insertWidget(self.rows.count() - 1, b)
        if not shown:
            self.rows.insertWidget(0, _lbl(tr("Ninguna revisión aquí.") if allr else
                                           tr("Aún no has pedido ninguna revisión. Se piden desde Flow (revisión de "
                                              "páginas), la entrega de Events, Brand, Signage o Tattoo."),
                                           "shMuted", True))
        if self.screen is not None:
            self.screen._set_n("reviews", sum(1 for r in allr if r["status"] in ("in_review", "changes_requested",
                                                                                   "ready_for_review")))
        if self.rid and any(r["id"] == self.rid for r in allr):
            if self.key:
                self.open_item(self.key)
            else:
                self.open_review(self.rid)
        else:
            self.rid = ""
            self._paint_detail(None)

    # -------------------------------------------------------------- revisión abierta
    def open_review(self, rid: str) -> None:
        self.rid, self.key = rid, ""
        rv = self._rv()
        try:
            r = rv.get(rid)
            if r:
                r["status"] = rv.state(rid)
                r["items_"] = rv.items(rid)
                from collab import inbox as IB
                box = IB.Inbox(rv.st)
                r["pending"] = [p for p in box.items(origin=r["origin"], link_id=r["link_id"])
                                if p["suggestion"] in (IB.SELECT, IB.RETOUCH)] if r["link_id"] else []
                r["comments_by"] = {}
                for c in rv.comments(rid):
                    r["comments_by"][c["author"]] = r["comments_by"].get(c["author"], 0) + 1
        finally:
            rv.close()
        self._paint_detail(r)
        self.right.setCurrentIndex(0)

    def _paint_detail(self, r: dict | None) -> None:
        from collab import review as RV
        v = self.detail.layout()
        CU._clear(v)
        if r is None:
            v.addWidget(_lbl(tr("Elige una revisión de la lista."), "shMuted"))
            v.addStretch(1)
            return
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(_lbl(r["title"], "shH1"))
        col.addWidget(_lbl(f"{KINDS.get(r['origin'], r['origin'])} · "
                           + tr("{n} elementos").format(n=len(r["items_"])) + " · "
                           + tr("creada el {d}").format(d=_when(r["created"])), "shMuted"))
        h.addLayout(col, 1)
        h.addWidget(_pill(r["status"]), 0, Qt.AlignTop)
        v.addLayout(h)
        closed = r["state"] in (RV.FINAL, RV.ARCHIVED)
        m = QHBoxLayout()
        m.addWidget(_lbl(tr("Hace falta"), "shLbl"))
        self.mode = QComboBox()
        self.mode.setObjectName("shField")
        for k, t in RV.MODES.items():
            self.mode.addItem(tr(t), k)
        self.mode.setCurrentIndex(max(0, self.mode.findData(r["mode"])))
        self.quorum = QSpinBox()
        self.quorum.setRange(1, 20)
        self.quorum.setValue(r["quorum"])
        self.quorum.setVisible(r["mode"] == "quorum")
        self.mode.setEnabled(not closed)
        self.quorum.setEnabled(not closed)
        self.mode.currentIndexChanged.connect(lambda *_: self._set_mode())
        self.quorum.valueChanged.connect(lambda *_: self._set_mode())
        m.addWidget(self.mode)
        m.addWidget(self.quorum)
        m.addStretch(1)
        v.addLayout(m)
        acts = QHBoxLayout()
        acts.setSpacing(8)
        self.b_submit = _btn(tr("Pedir revisión"))
        self.b_submit.setEnabled(r["state"] == RV.DRAFT)
        self.b_submit.clicked.connect(self.submit)
        self.b_reject = _btn(tr("Rechazar"))
        self.b_reject.setEnabled(not closed and r["status"] != RV.REJECTED)
        self.b_reject.clicked.connect(self.reject)
        self.b_final = _btn(tr("Cerrar como final"), "shPrimary")
        self.b_final.setEnabled(r["status"] == RV.APPROVED)
        self.b_final.clicked.connect(self.finalize)
        self.b_archive = _btn(tr("Archivar"))
        self.b_archive.setEnabled(r["status"] in (RV.FINAL, RV.REJECTED, RV.APPROVED))
        self.b_archive.clicked.connect(self.archive)
        self.b_pdf = _btn(tr("Informe PDF"))
        self.b_pdf.clicked.connect(lambda: self.export_pdf())
        for b in (self.b_submit, self.b_reject, self.b_final, self.b_archive, self.b_pdf):
            acts.addWidget(b)
        acts.addStretch(1)
        v.addLayout(acts)
        if r["status"] != RV.APPROVED and not closed:
            missing = [it["title"] for it in r["items_"] if it["status"] != RV.APPROVED]
            if missing and r["state"] != RV.DRAFT:
                v.addWidget(_lbl(tr("«Cerrar como final» se activa con todo aprobado (faltan {n}).").format(
                    n=len(missing)), "shMuted", True))
        v.addWidget(_lbl(tr("QUIÉN PARTICIPA"), "shLbl"))
        decided = {}
        for it in r["items_"]:
            for d in it["decisions"]:
                decided.setdefault(d["principal"], []).append(d)
        for p in r["participants"]:
            row = QHBoxLayout()
            row.addWidget(CU._avatar(p["principal"]))
            row.addWidget(_lbl(p["principal"], "ccTitle"))
            row.addWidget(_lbl(tr(RV.ROLES.get(p["role"], p["role"])), "shMuted"))
            ds = decided.get(p["principal"], [])
            ok = sum(1 for d in ds if d["decision"] == "approved")
            ch = sum(1 for d in ds if d["decision"] == "changes")
            parts = []
            if ok:
                parts.append(tr("✓ {n} aprobados").format(n=ok))
            if ch:
                parts.append(tr("pide cambios en {n}").format(n=ch))
            nc = r["comments_by"].get(p["principal"], 0)
            if nc:
                parts.append(tr("{n} comentarios").format(n=nc))
            if not parts:
                parts.append(tr("falta") if p["role"] == "approver" else tr("sin decir nada aún"))
            if any(d["transport"] == "drive" for d in ds):
                parts.append(tr("Drive, sin verificar · confirmado por ti"))
            row.addWidget(_lbl(" · ".join(parts), "shMuted"), 1)
            v.addLayout(row)
        if not r["participants"]:
            v.addWidget(_lbl(tr("Nadie todavía. Sin quien apruebe no se puede pedir la revisión."), "shMuted", True))
        changed = [it for it in r["items_"] if it["round"] > 1 and it["status"] == RV.READY]
        if r["pending"] or changed:
            v.addWidget(_lbl(tr("POR DECIDIR"), "shLbl"))
        for it in changed:
            v.addWidget(self._warn(tr("{t}: este archivo ha cambiado desde que se aprobó: empieza otra ronda.").format(
                t=it["title"])))
        for p in r["pending"]:
            from collab import inbox as IB
            ask = (tr("{w} escribió «{t}» en Drive · ¿es una aprobación?") if p["suggestion"] == IB.SELECT else
                   tr("{w} pide cambios en Drive («{t}») · sin confirmar")).format(w=p["author"] or tr("El cliente"),
                                                                                  t=p["text"][:60])
            box = self._warn(f"{p['title']}: {ask}")
            bh = box.layout()
            ok = _btn(tr("Confirmar"))
            ok.clicked.connect(lambda _=False, i=p["id"]: self.confirm_proposal(i))
            only = _btn(tr("Solo comentario"))
            only.clicked.connect(lambda _=False, i=p["id"]: self.only_comment(i))
            bh.addWidget(ok)
            bh.addWidget(only)
            v.addWidget(box)
        v.addWidget(_lbl(tr("ELEMENTOS"), "shLbl"))
        counts: dict[str, int] = {}
        for it in r["items_"]:
            counts[it["status"]] = counts.get(it["status"], 0) + 1
        v.addWidget(_lbl(" · ".join(f"{n} {tr(RV.STATES.get(s, s)).lower()}" for s, n in counts.items()) or "—",
                         "shMuted"))
        for it in r["items_"]:
            who = ", ".join(it["approved_by"])
            need = it["need"]
            text = f"{it['title']} · {tr(RV.STATES.get(it['status'], it['status']))}"
            if it["status"] == RV.IN_REVIEW or (it["status"] == RV.READY and it["approved_by"]):
                text += f" · {len(it['approved_by'])} " + tr("de") + f" {need}"
            if who:
                text += " · " + who
            if it["round"] > 1:
                text += " · " + tr("versión {n}").format(n=it["round"])
            b = QPushButton(text)
            b.setObjectName("rvItem")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=it["key"]: self.open_item(k))
            v.addWidget(b)
        v.addSpacing(6)
        v.addWidget(_lbl(tr("Lo que llega de Drive no está verificado: Drive no dice quién es de verdad. «Cerrar como "
                            "final» solo con todo aprobado: bloquea la versión y la marca como «Aprobado» en "
                            "LIBRARY."), "shMuted", True))
        v.addStretch(1)
        self.current = r

    def _warn(self, text: str) -> QFrame:
        f = QFrame()
        f.setObjectName("rvWarn")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 7, 10, 7)
        lb = _lbl(text, "", True)
        lb.setStyleSheet(f"color: {T.WARN}; font-size: 12px;")
        h.addWidget(lb, 1)
        return f

    # -------------------------------------------------------------- acciones de la revisión
    def _run(self, fn) -> object:
        rv = self._rv()
        try:
            return fn(rv)
        except Exception as e:  # noqa: BLE001 - se dice, no se cae
            self.say(claro(e))
            return None
        finally:
            rv.close()

    def _again(self) -> None:
        if self.screen is not None:
            self.screen.refresh()
        else:
            self.refresh()

    def _set_mode(self) -> None:
        mode = self.mode.currentData()
        self.quorum.setVisible(mode == "quorum")
        self._run(lambda rv: rv.set_mode(self.rid, mode, self.quorum.value()))
        self._again()

    def submit(self) -> None:
        self._run(lambda rv: rv.submit(self.rid))
        self._again()

    def reject(self) -> None:
        if self._ask(tr("Rechazar"), tr("¿Rechazar la revisión entera? Una versión nueva la reabre.")):
            self._run(lambda rv: rv.reject(self.rid))
            self._again()

    def finalize(self) -> None:
        if not self._ask(tr("Cerrar como final"),
                         tr("Se bloquea la versión aprobada de cada archivo y se marca «Aprobado» en LIBRARY. "
                            "Después no se puede cambiar. ¿Cerrar como final?")):
            return
        reg = cat = None
        try:
            from storage import registry as SR
            reg = SR.Registry.for_cfg(self.cfg)
        except Exception:  # noqa: BLE001 - sin registro, se cierra igual
            reg = None
        try:
            from library import catalog as LC
            cat = LC.Catalog.for_cfg(self.cfg, with_adapters=False)
        except Exception:  # noqa: BLE001
            cat = None
        try:
            out = self._run(lambda rv: rv.finalize(self.rid, registry=reg, catalog=cat))
        finally:
            for x in (reg, cat):
                if x is not None and hasattr(x, "close"):
                    x.close()
        if out:
            self.say(tr("Cerrada como final.") + (" " + "; ".join(out["problems"][:2]) if out["problems"] else ""))
        self._again()

    def archive(self) -> None:
        self._run(lambda rv: rv.archive(self.rid))
        self._again()

    def export_pdf(self, path: str | None = None) -> str:
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, tr("Informe PDF"), os.path.expanduser("~/Revisión.pdf"),
                                                  "PDF (*.pdf)")
        if not path:
            return ""
        from collab import review_pdf as RP
        n = self._run(lambda rv: RP.export_pdf(rv, self.rid, path))
        if n is not None:
            self.say(tr("Informe guardado: {p}").format(p=path))
        return path

    def confirm_proposal(self, iid: str) -> None:
        """«Sí, es una aprobación» (o pide cambios): lo confirmas tú; queda «de Drive, sin verificar»."""
        from collab import inbox as IB
        from collab import review_flow as RF

        def go(rv):
            box = IB.Inbox(rv.st)
            try:
                return RF.confirm_proposal(rv, box, iid)
            except Exception as e:  # noqa: BLE001
                if "aprueba en esta revisión" in str(e) and self._ask(
                        tr("¿Hacerla aprobadora?"), str(e) + "\n\n" + tr("¿Contar su aprobación en esta revisión?")):
                    return RF.confirm_proposal(rv, box, iid, make_approver=True)
                raise
        self._run(go)
        self._again()

    def only_comment(self, iid: str) -> None:
        from collab import inbox as IB
        self._run(lambda rv: IB.Inbox(rv.st).confirm(iid, IB.NOTE))
        self._again()

    # -------------------------------------------------------------- visor
    def open_item(self, key: str) -> None:
        self.key = key
        rv = self._rv()
        try:
            it = next((i for i in rv.items(self.rid) if i["key"] == key), None)
            if it is None:
                self.key = ""
                return
            hist = rv.history(self.rid, key)
            threads = rv.comments(self.rid, key)
            vers = rv.versions(self.rid, key)
            state = rv._req(self.rid)["state"]
            from collab import review_views as RVW
            self.views = {x["version"]: RVW.view_of(rv, self.rid, key, x["version"]) for x in vers}
        finally:
            rv.close()
        self._paint_viewer(it, hist, threads, vers, state)
        self.right.setCurrentIndex(1)

    def _paint_viewer(self, it, hist, threads, vers, state) -> None:
        from collab import review as RV
        v = self.viewer.layout()
        CU._clear(v)
        top = QHBoxLayout()
        back = QPushButton(tr("‹ Volver a la revisión"))
        back.setObjectName("ccLink")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(lambda: self.open_review(self.rid))
        top.addWidget(back)
        top.addStretch(1)
        v.addLayout(top)
        h = QHBoxLayout()
        h.addWidget(_lbl(it["title"], "shH1"), 1)
        h.addWidget(_pill(it["status"]))
        h.addWidget(_lbl(tr("Versión {n}").format(n=it["round"]), "shMuted"))
        v.addLayout(h)
        prev = [x for x in vers if x["version"] != it["version"]]
        imgs = QHBoxLayout()
        imgs.setSpacing(12)
        old_ok = [d for d in hist if prev and d["version"] == prev[-1]["version"] and d["decision"] == "approved"
                  and not d.get("withdrawn_at")]
        if prev:
            old = self.views.get(prev[-1]["version"], "")
            imgs.addLayout(self._img(old, tr("Versión {n}").format(n=max(1, it["round"] - 1)) + (
                " · " + tr("aprobada por {w}").format(w=", ".join(d["principal"] for d in old_ok)) if old_ok else ""),
                tr("De esta versión no se guardó la vista: es de antes de que PhootFlow guardara lo que se "
                   "enseña en cada ronda.")))
        imgs.addLayout(self._img(self.views.get(it["version"]) or it["path"],
                                 tr("Versión {n} · ahora").format(n=it["round"]), ""))
        v.addLayout(imgs)
        if prev and old_ok:
            v.addWidget(self._warn(tr("Este archivo ha cambiado desde que se aprobó: empieza otra ronda. La aprobación "
                                      "de {w} queda en la versión anterior.").format(
                w=", ".join(d["principal"] for d in old_ok))))
        closed = state in (RV.FINAL, RV.ARCHIVED)
        dec = QHBoxLayout()
        self.note = QLineEdit()
        self.note.setObjectName("shField")
        self.note.setPlaceholderText(tr("Nota para «Pedir cambios»…"))
        for d, text in (("approved", tr("Aprobar")), ("changes", tr("Pedir cambios")), ("rejected", tr("Rechazar"))):
            b = _btn(text, "shPrimary" if d == "approved" else "shBtn")
            b.setEnabled(not closed and state != RV.DRAFT)
            b.clicked.connect(lambda _=False, dd=d: self.decide(dd))
            dec.addWidget(b)
        dec.addWidget(self.note, 1)
        v.addLayout(dec)
        v.addWidget(_lbl(tr("Tu decisión a mano manda sobre las demás."), "shMuted"))
        now_d = [d for d in hist if d["version"] == it["version"]]
        old_d = [d for d in hist if d["version"] != it["version"]]
        for title, ds in ((tr("EN ESTA VERSIÓN"), now_d), (tr("EN VERSIONES ANTERIORES"), old_d)):
            if not ds:
                continue
            v.addWidget(_lbl(title, "shLbl"))
            for d in ds:
                src = (tr("Drive, sin verificar · confirmada por ti") if d["transport"] == "drive" else
                       tr("tú, a mano") if d["principal"] == RV.OWNER else tr("a mano"))
                extra = tr(" · retirada") if d.get("withdrawn_at") else ""
                if not d["version"]:
                    extra += tr(" · sin versión: no puede contar")
                row = QHBoxLayout()
                row.addWidget(CU._avatar(d["principal"]))
                row.addWidget(_lbl(f"{d['principal']} · {tr(RV.DECISIONS[d['decision']])}{extra}\n"
                                   f"{src} · {_when(d['at'])}" + (f" · «{d['note']}»" if d["note"] else ""),
                                   "shMuted", True), 1)
                v.addLayout(row)
        open_c = [c for c in threads if c["status"] == "open"]
        done_c = [c for c in threads if c["status"] != "open"]
        v.addWidget(_lbl(tr("COMENTARIOS · ABIERTOS {a} · RESUELTOS {r}").format(a=len(open_c), r=len(done_c)),
                         "shLbl"))
        for c in open_c + done_c:
            v.addWidget(self._thread(c))
        if not threads:
            v.addWidget(_lbl(tr("Sin comentarios en este elemento."), "shMuted"))
        rep = QHBoxLayout()
        self.new_comment = QLineEdit()
        self.new_comment.setObjectName("shField")
        self.new_comment.setPlaceholderText(tr("Escribe un comentario… @ para mencionar"))
        send = _btn(tr("Comentar"))
        send.clicked.connect(lambda: self.add_comment(self.new_comment.text()))
        rep.addWidget(self.new_comment, 1)
        rep.addWidget(send)
        v.addLayout(rep)
        v.addStretch(1)

    def _img(self, path: str, caption: str, missing: str) -> QVBoxLayout:
        col = QVBoxLayout()
        lb = _lbl("", "rvImg")
        lb.setAlignment(Qt.AlignCenter)
        lb.setMinimumSize(260, 200)
        pm = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        if not pm.isNull():
            lb.setPixmap(pm.scaled(420, 300, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            lb.setText(missing or tr("No se encuentra el archivo."))
            lb.setWordWrap(True)
        col.addWidget(lb, 1)
        col.addWidget(_lbl(caption, "shMuted"))
        return col

    def _thread(self, c: dict) -> QFrame:
        f = QFrame()
        f.setObjectName("rvBox")
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(4)
        src = tr("Drive, sin verificar") if c["source"] == "drive" else tr("aquí")
        old = tr(" · de una versión anterior") if c["old"] else ""
        v.addWidget(_lbl(c["body"], "ccTitle", True))
        v.addWidget(_lbl(f"{c['author']} · {src}{old} · {_when(c['created'])}", "shMuted"))
        for x in c["replies"]:
            v.addWidget(_lbl(f"↳ {x['author']}: {x['body']}", "shMuted", True))
        h = QHBoxLayout()
        reply = QLineEdit()
        reply.setObjectName("shField")
        reply.setPlaceholderText(tr("Responder…"))
        h.addWidget(reply, 1)
        b = _btn(tr("Responder"))
        b.clicked.connect(lambda _=False, cid=c["id"], w=reply: self.add_comment(w.text(), cid))
        h.addWidget(b)
        r = _btn(tr("Reabrir") if c["status"] != "open" else tr("Resolver"))
        r.clicked.connect(lambda _=False, cid=c["id"], re_=c["status"] != "open": self.resolve(cid, re_))
        h.addWidget(r)
        v.addLayout(h)
        return f

    def decide(self, decision: str) -> None:
        from collab import review as RV
        note = self.note.text().strip() if hasattr(self, "note") else ""
        self._run(lambda rv: rv.decide(self.rid, self.key, RV.OWNER, decision, note=note))
        self._again()

    def add_comment(self, text: str, parent: str = "") -> None:
        from collab import review as RV
        if not (text or "").strip():
            return
        self._run(lambda rv: rv.comment(self.rid, RV.OWNER, text, key=self.key, parent=parent))
        self._again()

    def resolve(self, cid: str, reopen: bool = False) -> None:
        self._run(lambda rv: rv.resolve(cid, reopen=reopen))
        self._again()
