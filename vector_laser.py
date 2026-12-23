"""El aviso de VECTOR cuando una pieza para láser ha cambiado en FORMS (D-300, pantalla 8): qué ha cambiado, «Actualizar» o «Dejarla así».

Al abrir el dibujo o volver a él se mira si la pieza guardada es otra (`forms.laser_link.changed`, sin motor). Entonces se calcula en otro hilo lo
nuevo, para decir qué cambia; el dibujo no se toca hasta que se pide, en un paso de Ctrl+Z.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

import settings_link as SL
import theme as T

tr = SL.tr


class _Work(QObject):
    done = Signal(object, object, int)


class ChangeNote(QFrame):
    def __init__(self, view):
        super().__init__(view.canvas)
        self.v = view
        self.got = self.rows = None
        self.error, self.n, self.mine = "", 0, None
        self.cancel = threading.Event()
        self.bg = _Work(self)
        self.bg.done.connect(self._ready)
        self.setObjectName("vxLaser")
        self.setStyleSheet(f"QFrame#vxLaser {{ background: {T.CHROME}; border: 1px solid {T.WARN}; border-radius: 9px; }}"
                           f"QFrame#vxLaser QLabel {{ color: {T.TEXT_STRONG}; font-size: 12.5px; background: transparent; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 7, 8, 7)
        lay.setSpacing(3)
        h = QHBoxLayout()
        self.text, self.what = QLabel(), QLabel()
        for x in (self.text, self.what):
            x.setTextFormat(Qt.PlainText)
        self.what.setStyleSheet(f"color: {T.MUTED};")
        self.b_new, self.b_keep = QPushButton(tr("Actualizar")), QPushButton(tr("Dejarla así"))
        self.b_new.setObjectName("primary")
        self.b_new.clicked.connect(self.update_all)
        self.b_keep.clicked.connect(self.leave)
        h.addWidget(self.text, 1)
        for b in (self.b_new, self.b_keep):
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        lay.addLayout(h)
        lay.addWidget(self.what)
        self.hide()
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self.look)
        view.canvas.installEventFilter(self)
        view.name_edit.textChanged.connect(lambda _t: self._soon.start())

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self.v, "VECTOR", text) == QMessageBox.Yes

    def _engine(self):
        from forms.engine import Engine
        return Engine()

    # ------------------------------------------------------------------ mirar
    def look(self) -> None:
        if not (self.v.doc or {}).get("laser"):
            self.got = None
            self.hide()
            return
        from forms import laser_link as LL
        got = LL.changed(self.v.doc, self.v.cfg_dir)
        same = got and self.got and [p["key"] for p in got["pieces"]] == [p["key"] for p in self.got["pieces"]] and got["now"] == self.got["now"] and self.mine is self.v.doc
        self.got = got
        if got is None:
            self.hide()
            return
        if not same:
            self.mine, self.rows, self.error = self.v.doc, None, ""
            self._start()
        self.sync()

    def _start(self) -> None:
        self.cancel.set()
        self.cancel = stop = threading.Event()
        self.n += 1
        n, form, folder, cfg = self.n, self.got["doc"], self.got["folder"], self.v.cfg_dir

        def go():
            from forms import laser_link as LL
            rows = err = eng = None
            try:
                eng = self._engine()
                if not eng.python:
                    raise ValueError(tr("Falta el motor de FORMS: ábrelo e instálalo para actualizarla"))
                rows = LL.rows(eng, form, folder, cfg, stop)
            except Exception as e:  # noqa: BLE001 - se dice en la nota
                err = str(e)
            finally:
                if eng is not None:
                    eng.close()
            try:
                self.bg.done.emit(rows, err, n)
            except RuntimeError:                                 # la ventana ya se ha cerrado
                pass
        threading.Thread(target=go, daemon=True, name="laser-vector").start()

    def _ready(self, rows, err, n: int) -> None:
        if n == self.n and self.got:
            self.rows, self.error = rows, err or ""
            self.sync()

    def sync(self) -> None:
        from forms import laser_link as LL
        ps = self.got["pieces"]
        who = f"«{ps[0]['name']}» {tr('ha cambiado en FORMS.')}" if len(ps) == 1 else f"{len(ps)} {tr('piezas han cambiado en FORMS.')}"
        self.text.setText(who + " " + tr("Aquí sigue como la trajiste." if len(ps) == 1 else "Aquí siguen como las trajiste."))
        self.b_new.setText(tr("Actualizar la pieza" if len(ps) == 1 else "Actualizarlas"))
        self.b_keep.setText(tr("Dejarla así" if len(ps) == 1 else "Dejarlas así"))
        say = self.error or tr("Mirando qué ha cambiado…")
        if self.rows is not None:
            out = []
            for p in ps[:3]:
                r = next((r for r in self.rows if p["key"] in r["same"]), None)
                if r is None or r["kind"] == "no" or not r["sketch"]:
                    out.append(f"{p['name']}: {tr('ahora no se puede sacar.')} {r['why'] if r else ''}")
                else:
                    out.append((p["name"] + " · " if len(ps) > 1 else "") + "; ".join(f"{tr(a)}: {b} → {c}" for a, b, c in LL.differs(p, r)))
            say = "\n".join(out)
        self.what.setText(say)
        self.b_new.setEnabled(self.rows is not None)
        self.show()
        self.place()

    def place(self) -> None:
        if self.isHidden():
            return
        c = self.v.canvas
        self.what.setWordWrap(True)
        self.setFixedWidth(max(300, min(760, c.width() - 120)))
        self.adjustSize()
        back = getattr(self.v, "vx_back", None)
        self.move(max(96, (c.width() - self.width()) // 2), 46 + (back.height() + 8 if back is not None and not back.isHidden() else 0))
        self.raise_()

    # ------------------------------------------------------------------ decidir
    def update_all(self) -> bool:
        from forms import laser_link as LL
        doc, ps = self.v.doc, self.got["pieces"] if self.got else []
        if self.rows is None or not ps:
            return False
        mine = [p for p in ps if LL.touched(doc, p)]
        if mine and not self._ask(tr("Has retocado aquí el contorno de") + " " + ", ".join(f"«{p['name']}»" for p in mine) + ". "
                                  + tr("Al actualizar se pierde ese cambio (Ctrl+Z lo devuelve). ¿Actualizar?")):
            return False
        self.v.canvas.set_selection([])
        tx = self.v.history.begin(tr("Actualizar piezas para láser"))
        try:
            bad = [p["name"] for p in ps if not LL.update(tx, doc, p, self.rows, self.got["now"])]
        except Exception:
            tx.cancel()
            raise
        tx.commit()
        self._after()
        self.v.st_msg.setText(tr("No se ha podido actualizar:") + " " + ", ".join(bad) if bad else tr("Actualizado con lo que hay en FORMS"))
        return not bad

    def leave(self) -> None:
        from forms import laser_link as LL
        tx = self.v.history.begin(tr("Dejar las piezas como están"))
        LL.leave(tx, self.v.doc, self.got["pieces"], self.got["now"])
        tx.commit()
        self._after()

    def _after(self) -> None:
        self.got = self.rows = None
        self.hide()
        self.v.canvas.update()

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.Show:
            self._soon.start()
        elif e.type() == QEvent.Resize:
            self.place()
        return False


def install(view) -> None:
    view.vx_laser = ChangeNote(view)
