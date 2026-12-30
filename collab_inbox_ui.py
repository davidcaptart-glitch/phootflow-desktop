"""Bandeja de Colaboración (maqueta APROBADA Colab1, D-256): lo que el cliente escribe en Drive, como propuestas.

Por decidir · Confirmadas · Descartadas, y el origen («Enlace: todos ▾»). Cada propuesta con la cita literal, quién
(«cuenta de Google, sin verificar»: Drive no lo verifica) y la sugerencia; el botón principal la confirma, «Otra ▾» =
Elegida, Pide cambios o Solo leída; si dice las dos cosas no hay principal. Varias a la vez («Confirmar las N con
sugerencia», «Descartar»). Confirmadas con «Deshacer» (si la marca se cambió después, se avisa y no se toca).
A la derecha, las selecciones del cliente y las tareas de retoque. Sin Drive: «Conecta Google Drive». Nada se
aplica solo (D-20): todo pasa por un clic. «Comprobar ahora» y el repaso de cada 10 min van en un hilo.

`InboxPage(cfg, screen, drive_factory)`: `drive_factory()` = el Drive (por defecto `drive.Drive(cfg)`); en pruebas,
uno simulado, y `sync = True` hace el repaso sin hilo."""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QMenu, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

import collab_overview as CO
import collab_ui as CU
import settings_link as SL
import share_ui as SHU
import theme as T
from textos import claro

tr = SL.tr
_lbl, _btn = SHU._lbl, SHU._btn
TABS = (("open", tr("Por decidir")), ("confirmed", tr("Confirmadas")), ("dismissed", tr("Descartadas")))
SAY = {"select": tr("Confirmar: elegida"), "retouch": tr("Confirmar: pide cambios"), "note": tr("Confirmar: solo leída")}
SUG = {"select": tr("★ Elegida por el cliente"), "retouch": tr("Pide cambios"), "note": tr("Nota")}
DONE = {"select": tr("Elegida"), "retouch": tr("Pide cambios → tarea «Retocar»"), "note": tr("Solo leída")}

QSS = f"""
QFrame#ibItem {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#ibItem[sel="true"] {{ border-color: {T.ACCENT}; }}
QFrame#ibSide {{ border-left: 1px solid {T.LINE}; }}
QFrame#ibBulk {{ background: {T.SURFACE_3}; border: 1px solid {T.EDGE}; border-radius: 9px; }}
QFrame#ibNote {{ background: {T.veil(T.WARN, 26)}; border: 1px solid {T.veil(T.WARN, 90)}; border-radius: 9px; }}
QLabel#ibQuote {{ color: {T.TEXT_STRONG}; font-size: 13px; }}
QLabel#ibFile {{ color: {T.lit()}; font-size: 12.5px; font-weight: 600; }}
QLabel#ibWarn {{ color: {T.WARN}; font-size: 11.5px; }}
QPushButton#ibChip {{ min-height: 24px; padding: 0 10px; border-radius: 12px; border: 1px solid {T.EDGE};
    background: transparent; color: {T.TEXT_SOFT}; font-size: 11.5px; }}
QPushButton#ibChip:checked {{ border-color: {T.ACCENT}; color: {T.lit()}; background: {T.SURFACE_3}; }}
QPushButton#ibTab {{ border: 0; border-bottom: 2px solid transparent; padding: 6px 4px; color: {T.TEXT_SOFT};
    font-size: 13px; font-weight: 600; background: transparent; }}
QPushButton#ibTab:checked {{ color: {T.lit()}; border-bottom-color: {T.ACCENT}; }}
"""


class _Bridge(QObject):
    done = Signal(object)


class InboxPage(QWidget):
    def __init__(self, cfg_dir: str, screen=None, drive_factory=None, parent=None):
        super().__init__(parent)
        self.setStyleSheet(QSS)
        self.cfg = cfg_dir
        self.screen = screen
        self.drive_factory = drive_factory
        self.tab = "open"
        self.link = ""                                 # "" = todos; si no, «origen:link_id»
        self.picked: set[str] = set()
        self.purpose: dict[str, str] = {}
        self.last_note = ""                            # el último aviso (pruebas)
        self.sync = False
        self.busy = False
        self._bridge = _Bridge()
        self._bridge.done.connect(self._collected)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._center(), 1)
        root.addWidget(self._side())
        self.timer = QTimer(self)
        self.timer.setInterval(10 * 60 * 1000)        # con la pantalla abierta, cada 10 min
        self.timer.timeout.connect(lambda: self.check(force=False))

    # -------------------------------------------------------------- piezas
    def _center(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(26, 18, 22, 18)
        v.setSpacing(10)
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_lbl(tr("Colaboración › Bandeja"), "shMuted"))
        col.addWidget(_lbl(tr("Lo que el cliente escribe en Drive"), "shH1"))
        col.addWidget(_lbl(tr("Como propuestas: nada se aplica solo."), "shMuted"))
        h.addLayout(col, 1)
        self.checked_lb = _lbl("", "shMuted")
        h.addWidget(self.checked_lb, 0, Qt.AlignBottom)
        self.check_btn = _btn(tr("Comprobar ahora"))
        self.check_btn.clicked.connect(lambda: self.check(force=True))
        h.addWidget(self.check_btn, 0, Qt.AlignBottom)
        v.addLayout(h)
        t = QHBoxLayout()
        t.setSpacing(16)
        self.tabs = {}
        grp = QButtonGroup(self)
        for key, text in TABS:
            b = QPushButton(text)
            b.setObjectName("ibTab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_tab(k))
            grp.addButton(b)
            t.addWidget(b)
            self.tabs[key] = b
        self.tabs["open"].setChecked(True)
        t.addStretch(1)
        self.origin = QComboBox()
        self.origin.setObjectName("shField")
        self.origin.setMinimumWidth(220)
        self.origin.currentIndexChanged.connect(self._origin_changed)
        t.addWidget(self.origin)
        v.addLayout(t)
        self.notes_box = QVBoxLayout()
        self.notes_box.setSpacing(6)
        v.addLayout(self.notes_box)
        self.bulk = QFrame()
        self.bulk.setObjectName("ibBulk")
        bh = QHBoxLayout(self.bulk)
        bh.setContentsMargins(12, 6, 8, 6)
        self.bulk_lb = _lbl("", "")
        bh.addWidget(self.bulk_lb, 1)
        self.bulk_ok = _btn("", "shPrimary")
        self.bulk_ok.clicked.connect(self.confirm_picked)
        bh.addWidget(self.bulk_ok)
        b = _btn(tr("Descartar"))
        b.clicked.connect(self.dismiss_picked)
        bh.addWidget(b)
        self.bulk.hide()
        v.addWidget(self.bulk)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ccBody")
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(8)
        self.list.addStretch(1)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        return w

    def _side(self) -> QWidget:
        f = QFrame()
        f.setObjectName("ibSide")
        f.setFixedWidth(300)
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 20, 18, 16)
        v.setSpacing(8)
        v.addWidget(_lbl(tr("SELECCIONES DEL CLIENTE"), "shLbl"))
        self.sel_box = QVBoxLayout()
        self.sel_box.setSpacing(4)
        v.addLayout(self.sel_box)
        v.addSpacing(8)
        self.task_head = _lbl(tr("TAREAS · RETOCAR"), "shLbl")
        v.addWidget(self.task_head)
        self.task_box = QVBoxLayout()
        self.task_box.setSpacing(6)
        v.addLayout(self.task_box)
        v.addStretch(1)
        from collab import inbox as IB
        for t in IB.DRIVE_LIMITS:
            v.addWidget(_lbl(t, "shMuted", True))
        return f

    # -------------------------------------------------------------- datos
    def _box(self):
        from collab import inbox as IB
        return IB.Inbox.for_cfg(self.cfg)

    def focus_on(self, origin: str = "", link_id: str = "", **_kw) -> None:
        self.tab = "open"
        self.tabs["open"].setChecked(True)
        self.link = f"{origin}:{link_id}" if origin else ""
        self.refresh()

    def set_tab(self, key: str) -> None:
        self.tab = key
        self.picked.clear()
        self.tabs[key].setChecked(True)
        self.refresh()

    def _origin_changed(self, _i: int) -> None:
        data = self.origin.currentData()
        if data is not None and data != self.link:
            self.link = data
            self.refresh()

    def items(self) -> list[dict]:
        if not CO.exists(self.cfg):
            return []
        from collab import inbox as IB
        states = {"open": IB.OPEN, "confirmed": (IB.CONFIRMED,), "dismissed": (IB.DISMISSED,)}[self.tab]
        box = self._box()
        try:
            out = box.items(states)
            for it in out:
                it["changed"] = box.changed_since(it)
        finally:
            box.close()
        if self.link:
            o, _, lid = self.link.partition(":")
            out = [i for i in out if i["origin"] == o and i["link_id"] == lid]
        return sorted(out, key=lambda i: -(i["decided_at"] or i["received"]) if self.tab != "open"
                      else -i["received"])

    def refresh(self) -> None:
        has = CO.exists(self.cfg)
        counts, titles, links = {}, {}, []
        if has:
            from collab.transport import drive as LD
            box = self._box()
            try:
                counts = box.counts()
                ln = LD.Links(box.st)
                links = ln.all(active_only=True)
                for r in box.st.q("select distinct origin, link_id from inbox_item"):
                    rec = ln.find(r["origin"], r["link_id"])
                    titles[f"{r['origin']}:{r['link_id']}"] = (rec or {}).get("title") or r["link_id"]
                sels = box.selections()
                tasks = box.tasks()
                for t in tasks:
                    t["changed"] = box.changed_since(t)
            finally:
                box.close()
        else:
            sels, tasks = [], []
        for key, text in TABS:
            n = counts.get("pending", 0) if key == "open" else counts.get(key, 0)
            self.tabs[key].setText(f"{text}  {n}")
        self.origin.blockSignals(True)
        self.origin.clear()
        self.origin.addItem(tr("Enlace: todos"), "")
        for k, t in sorted(titles.items(), key=lambda kv: kv[1].lower()):
            self.origin.addItem(t, k)
        i = self.origin.findData(self.link)
        self.origin.setCurrentIndex(max(0, i))
        self.origin.blockSignals(False)
        self._notes(has, links)
        self._fill()
        self._side_fill(sels, tasks, titles)
        if self.screen is not None:
            self.screen._set_n("inbox", counts.get("pending", 0))

    def _notes(self, has: bool, links: list[dict]) -> None:
        CU._clear(self.notes_box)
        from collab.transport import drive_inbox as DI
        for ln in links:
            if ln["origin"] == "events" and ln.get("folder_id") and not DI.can_comment(ln):
                self.notes_box.addWidget(self._note(f"«{ln['title']}»: " + DI.VIEW_ONLY_NOTE))
        drive = self._drive()
        connected = drive is not None and (not hasattr(drive, "connected") or drive.connected())
        self.check_btn.setEnabled(connected and not self.busy)
        if not connected:
            row = self._note(DI.NO_DRIVE_NOTE)
            b = _btn(tr("Conectar Google Drive"))
            b.clicked.connect(lambda: SL.open_settings("storage", "drive"))
            row.layout().addWidget(b)
            self.notes_box.addWidget(row)
        last = DI.last_collect(self.cfg) if has else None
        self.checked_lb.setText(tr("Comprobado {a}").format(a=CO.ago(last)) if last else
                                tr("Aún no se ha comprobado"))

    def _note(self, text: str) -> QFrame:
        f = QFrame()
        f.setObjectName("ibNote")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 7, 10, 7)
        lb = _lbl(text, "", True)
        lb.setStyleSheet(f"color: {T.WARN}; font-size: 12px;")
        h.addWidget(lb, 1)
        return f

    def _fill(self) -> None:
        while self.list.count() > 1:
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        rows = self.items()
        self.picked &= {r["id"] for r in rows}
        for r in rows:
            self.list.insertWidget(self.list.count() - 1, self._item(r))
        if not rows:
            self.list.insertWidget(0, self._empty())
        self._bulk()

    def _empty(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 30, 0, 0)
        text = {"open": tr("No hay nada del cliente por decidir"), "confirmed": tr("Aún no has confirmado nada"),
                "dismissed": tr("No has descartado nada")}[self.tab]
        lb = _lbl(text, "shTitle")
        lb.setAlignment(Qt.AlignCenter)
        v.addWidget(lb)
        from collab.transport import drive_inbox as DI
        last = DI.last_collect(self.cfg) if CO.exists(self.cfg) else None
        if self.tab == "open":
            sub = _lbl(tr("Última comprobación: {a}").format(a=CO.ago(last)) if last else
                       tr("Todavía no se ha comprobado Drive."), "shMuted")
            sub.setAlignment(Qt.AlignCenter)
            v.addWidget(sub)
        self.empty_text = text
        return w

    def _item(self, r: dict) -> QFrame:
        from collab import inbox as IB
        f = QFrame()
        f.setObjectName("ibItem")
        f.setProperty("sel", r["id"] in self.picked)
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        h = QHBoxLayout()
        if self.tab == "open":
            cb = QCheckBox()
            cb.setChecked(r["id"] in self.picked)
            cb.toggled.connect(lambda on, i=r["id"]: self.pick(i, on))
            h.addWidget(cb)
        name = os.path.splitext(os.path.basename(r["path"] or r["title"]))[0] or r["title"]
        h.addWidget(_lbl(name, "ibFile"))
        h.addWidget(_lbl(self._link_title(r), "shMuted"), 1)
        v.addLayout(h)
        q = QHBoxLayout()
        q.setSpacing(10)
        q.addWidget(CU._avatar(r["author"] or "?"), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_lbl(f"«{r['text']}»", "ibQuote", True))
        col.addWidget(_lbl(tr("{w} · cuenta de Google, sin verificar · {a}").format(
            w=r["author"] or tr("el cliente"), a=CO.ago(r["received"])), "shMuted"))
        q.addLayout(col, 1)
        v.addLayout(q)
        if self.tab == "open":
            mixed = r.get("hint") == IB.MIXED
            v.addWidget(_lbl(IB.MIXED if mixed else tr("Sugerencia: {s}").format(s=SUG[r["suggestion"]]),
                             "ibWarn" if mixed else "shMuted"))
            if r.get("changed"):
                v.addWidget(_lbl(tr("Ya hay otra versión de esta foto"), "ibWarn"))
            if r["suggestion"] == IB.SELECT and not mixed:
                ph = QHBoxLayout()
                ph.setSpacing(6)
                ph.addWidget(_lbl(tr("Para"), "shMuted"))
                grp = QButtonGroup(f)
                cur = self.purpose.get(r["id"], "favorites")
                for k, t in IB.PURPOSES.items():
                    c = QPushButton(tr(t))
                    c.setObjectName("ibChip")
                    c.setCheckable(True)
                    c.setChecked(k == cur)
                    c.clicked.connect(lambda _=False, i=r["id"], kk=k: self.purpose.__setitem__(i, kk))
                    grp.addButton(c)
                    ph.addWidget(c)
                ph.addStretch(1)
                v.addLayout(ph)
            b = QHBoxLayout()
            b.setSpacing(8)
            if mixed:
                for act in ("select", "retouch", "note"):
                    x = _btn({"select": tr("Elegida"), "retouch": tr("Pide cambios"), "note": tr("Solo leída")}[act])
                    x.clicked.connect(lambda _=False, i=r["id"], a=act: self.confirm(i, a))
                    b.addWidget(x)
            else:
                p = _btn(SAY[r["suggestion"]], "shPrimary")
                p.clicked.connect(lambda _=False, i=r["id"]: self.confirm(i))
                b.addWidget(p)
                other = _btn(tr("Otra ▾"))
                m = QMenu(other)
                for act in ("select", "retouch", "note"):
                    if act != r["suggestion"]:
                        m.addAction({"select": tr("Elegida"), "retouch": tr("Pide cambios"),
                                     "note": tr("Solo leída")}[act],
                                    lambda i=r["id"], a=act: self.confirm(i, a))
                other.setMenu(m)
                b.addWidget(other)
            d = _btn(tr("Descartar"))
            d.clicked.connect(lambda _=False, i=r["id"]: self.dismiss(i))
            b.addWidget(d)
            b.addStretch(1)
            v.addLayout(b)
        else:
            what = DONE.get(r["action"], "") if self.tab == "confirmed" else tr("Descartada")
            purpose = ""
            if r["action"] == IB.SELECT and (r.get("effect") or {}).get("selection"):
                purpose = self._purpose_of(r["effect"]["selection"])
            v.addWidget(_lbl(what + (f" · {purpose}" if purpose else "") + " · " +
                             tr("decidida por ti {a}").format(a=CO.ago(r["decided_at"] or 0)), "shMuted"))
            b = QHBoxLayout()
            u = _btn(tr("Deshacer") if self.tab == "confirmed" else tr("Volver a la bandeja"))
            u.clicked.connect(lambda _=False, i=r["id"]: self.undo(i))
            b.addWidget(u)
            b.addStretch(1)
            v.addLayout(b)
        return f

    def _link_title(self, r: dict) -> str:
        from collab.transport import drive as LD
        box = self._box()
        try:
            rec = LD.Links(box.st).find(r["origin"], r["link_id"])
        finally:
            box.close()
        kind = {"flow": tr("Galería de Flow"), "events": tr("Entrega de Events")}.get(r["origin"], r["origin"])
        return f"{kind} · «{(rec or {}).get('title') or r['title']}»"

    def _purpose_of(self, sid: str) -> str:
        from collab import inbox as IB
        box = self._box()
        try:
            s = box.st.one("select purpose from selection where id = ?", (sid,))
        finally:
            box.close()
        return tr(IB.PURPOSES.get((s or {}).get("purpose", ""), ""))

    def _side_fill(self, sels: list[dict], tasks: list[dict], titles: dict | None = None) -> None:
        from collab import inbox as IB
        CU._clear(self.sel_box)
        CU._clear(self.task_box)
        groups: dict[str, list] = {}
        for s in sels:
            if s["count"]:
                key = (titles or {}).get(f"{s['origin']}:{s['link_id']}") or s["title"] or s["link_id"]
                groups.setdefault(key, []).append(s)
        for title, ss in groups.items():
            self.sel_box.addWidget(_lbl(title, "ibFile"))
            for s in ss:
                self.sel_box.addWidget(_lbl(f"{tr(IB.PURPOSES.get(s['purpose'], s['purpose']))} · "
                                            + (tr("1 foto") if s["count"] == 1 else
                                               tr("{n} fotos").format(n=s["count"])), "shMuted"))
        if not groups:
            self.sel_box.addWidget(_lbl(tr("Ninguna todavía."), "shMuted"))
        else:
            lk = QPushButton(tr("Ver en LIBRARY · Seleccionadas por el cliente ›"))
            lk.setObjectName("ccLink")
            lk.setCursor(Qt.PointingHandCursor)
            lk.clicked.connect(self._library)
            self.sel_box.addWidget(lk)
        self.task_head.setText(tr("TAREAS · RETOCAR · {n}").format(n=len(tasks)) if tasks else tr("TAREAS · RETOCAR"))
        for t in tasks:
            fr = QFrame()
            fr.setObjectName("ibItem")
            tv = QVBoxLayout(fr)
            tv.setContentsMargins(10, 8, 10, 8)
            tv.setSpacing(3)
            tv.addWidget(_lbl(os.path.splitext(os.path.basename(t["path"]))[0] or t["title"], "ibFile"))
            tv.addWidget(_lbl(f"«{t['text']}»", "shMuted", True))
            if t.get("changed"):
                tv.addWidget(_lbl(tr("Ya hay otra versión de esta foto"), "ibWarn"))
            bh = QHBoxLayout()
            for st, text in (("done", tr("Hecha")), ("cancelled", tr("Cancelar"))):
                b = _btn(text)
                b.clicked.connect(lambda _=False, i=t["id"], s=st: self.finish_task(i, s))
                bh.addWidget(b)
            bh.addStretch(1)
            tv.addLayout(bh)
            self.task_box.addWidget(fr)
        if not tasks:
            self.task_box.addWidget(_lbl(tr("Sin tareas."), "shMuted"))

    def _library(self) -> None:
        sh = getattr(self.screen, "shell", None)
        if sh is not None:
            try:
                import shell_wiring as SW
                SW.show_library(sh)
            except Exception:  # noqa: BLE001
                pass

    # -------------------------------------------------------------- decidir
    def pick(self, iid: str, on: bool) -> None:
        (self.picked.add if on else self.picked.discard)(iid)
        self._bulk()

    def _bulk(self) -> None:
        if self.tab != "open" or not self.picked:
            self.bulk.hide()
            return
        rows = {r["id"]: r for r in self.items()}
        from collab import inbox as IB
        sure = [i for i in self.picked if i in rows and rows[i].get("hint") != IB.MIXED]
        rest = len(self.picked) - len(sure)
        self.bulk_lb.setText(tr("{n} elegidas").format(n=len(self.picked)) +
                             (tr(" · {r} sin sugerencia, decídela tú").format(r=rest) if rest else ""))
        self.bulk_ok.setText(tr("Confirmar las {n} con sugerencia").format(n=len(sure)))
        self.bulk_ok.setEnabled(bool(sure))
        self.bulk.show()

    def _do(self, fn, *a) -> dict | None:
        box = self._box()
        try:
            return fn(box, *a)
        except Exception as e:  # noqa: BLE001 - se dice, nada a medias
            self.say(claro(e))
            return None
        finally:
            box.close()

    def confirm(self, iid: str, action: str | None = None) -> None:
        self._do(lambda b: b.confirm(iid, action, self.purpose.get(iid, "favorites")))
        self.picked.discard(iid)
        self._changed()

    def dismiss(self, iid: str) -> None:
        self._do(lambda b: b.dismiss(iid))
        self.picked.discard(iid)
        self._changed()

    def undo(self, iid: str) -> None:
        out = self._do(lambda b: b.undo(iid))
        if out and out.get("warning"):
            self.say(out["warning"])
        self._changed()

    def confirm_picked(self) -> None:
        from collab import inbox as IB
        rows = {r["id"]: r for r in self.items()}
        for iid in sorted(self.picked):
            if iid in rows and rows[iid].get("hint") != IB.MIXED:
                self._do(lambda b, i=iid: b.confirm(i, None, self.purpose.get(i, "favorites")))
                self.picked.discard(iid)
        self._changed()

    def dismiss_picked(self) -> None:
        for iid in sorted(self.picked):
            self._do(lambda b, i=iid: b.dismiss(i))
        self.picked.clear()
        self._changed()

    def finish_task(self, tid: str, state: str) -> None:
        self._do(lambda b: b.finish_task(tid, state))
        self._changed()

    def say(self, text: str) -> None:
        self.last_note = text
        if self.screen is not None and hasattr(self.screen, "sub"):
            self.screen.sub.setText(text)
        self.checked_lb.setText(text)

    def _changed(self) -> None:
        if self.screen is not None:
            self.screen.refresh()
        else:
            self.refresh()

    # -------------------------------------------------------------- Drive
    def _drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        try:
            import drive as D
            return D.Drive(self.cfg)
        except Exception:  # noqa: BLE001 - sin Drive configurado
            return None

    def check(self, force: bool = True) -> None:
        """«Comprobar ahora» (o el repaso cada 10 min): en un hilo; lo que llega son propuestas."""
        if self.busy:
            return
        drive = self._drive()
        from collab.transport import drive_inbox as DI
        if drive is None:
            self.say(DI.NO_DRIVE_NOTE)
            return
        self.busy = True
        self.check_btn.setEnabled(False)
        self.checked_lb.setText(tr("Comprobando…"))

        def run():
            try:
                out = DI.collect_if_due(drive, self.cfg, force=force)
            except Exception as e:  # noqa: BLE001
                out = {"errors": [str(e)]}
            self._bridge.done.emit(out)
        if self.sync:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def _collected(self, out: dict) -> None:
        self.busy = False
        if out.get("skipped") == "no_drive":
            self.say(out.get("note", ""))
        elif out.get("errors"):
            self.say(tr("No se ha podido comprobar todo: {e}").format(e="; ".join(out["errors"][:2])))
        self._changed()

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()
        if not self.sync and CO.exists(self.cfg):
            self.check(force=False)                    # como mucho uno cada 10 min

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()


_ = time
