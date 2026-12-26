"""El encargo a la IA dentro del Shell (D-253): lo abre en el sitio de la bienvenida, avisa en la fila de pestañas y vuelve
solo al terminar si no se está haciendo nada. Lo crea `ctl(shell)` la primera vez que hace falta; sin servicio
(`ai_order.service()`) o en Manual no existe y la bienvenida es la de siempre.

Reglas al cambiar un encargo que no se está viendo (lámina IAChat5):
- termina y la persona no hace nada (`idle`): vuelve a su ventana; si está a mitad de algo, solo el aviso;
- espera una respuesta o se ha parado con un problema: siempre solo el aviso;
- PhootFlow minimizado o detrás de otro programa: el aviso; nunca se pone delante."""
from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QTextEdit,
                               QVBoxLayout, QWidget)

import ai_order as O
import settings_link as SL
from textos import claro

tr = SL.tr
IDLE_S = 20.0                   # sin tocar ratón, teclado ni lápiz este rato = no está haciendo nada
KEY_WIN = "ai/order_window"     # dónde quedó la ventana del trabajo


def offered(shell):
    """El servicio si toca ofrecer la IA aquí; None = la bienvenida de siempre."""
    s = O.service()
    if s is None:
        return None
    import ai_mode as AM
    try:
        return s if AM.get(shell.s) != AM.MANUAL else None
    except Exception:
        return None


def register_engine(shell) -> None:
    """Da de alta el motor (sin red). Con la prueba apagada `ready()` es False y nada cambia de lo que se ve."""
    from ai_system import order_service as AOS
    AOS.install_for_shell(shell)


def cfg_of(shell) -> str:
    import library_ui as LU
    return LU._cfg_dir(shell)


def takes_files(s) -> bool:
    """¿El motor admite adjuntos leídos (D-254)? Si no, recibe rutas y a mitad no se añade nada."""
    return bool(getattr(s, "attachments", False))


def ctl(shell):
    c = getattr(shell, "ai_orders", None)
    if c is None:
        c = shell.ai_orders = Ctl(shell)
    return c


def mascot(shell):
    import library_ui as LU
    import mascots as MS
    try:
        return MS.get(LU._cfg_dir(shell), MS.chosen(shell.s))
    except Exception:
        return None


def seconds_idle() -> float:
    """Segundos sin tocar el equipo; 0 si no se puede saber (y entonces solo se avisa)."""
    if sys.platform != "win32":
        return 0.0
    import ctypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    i = Info(ctypes.sizeof(Info), 0)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - i.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


def _working(shell) -> bool:
    """¿Hay una exportación o un proceso en marcha? No se le quita de delante."""
    for name in ("events", "studio", "edits", "flow"):
        for a in ("worker", "exporter", "export_thread"):
            made = getattr(shell, "made", None)  # solo pregunta: una vista que no existe no exporta nada
            w = getattr(made(name) if callable(made) else getattr(shell, name, None), a, None)
            try:
                if w is not None and w.isRunning():
                    return True
            except Exception:
                pass
    return False


def idle(shell) -> bool:
    """¿No está haciendo nada en PhootFlow? Ante la duda, no: solo se avisa."""
    if QGuiApplication.applicationState() != Qt.ApplicationActive or shell.isMinimized() or not shell.isActiveWindow():
        return False                                    # en otro programa, u otra ventana de PhootFlow
    if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
        return False
    if QGuiApplication.mouseButtons() != Qt.NoButton:
        return False
    f = QApplication.focusWidget()
    if isinstance(f, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
        return False
    return not _working(shell) and seconds_idle() >= IDLE_S


class WorkWindow(QWidget):
    """El trabajo suelto, para otra pantalla. Cerrarla o desconectar el monitor lo devuelve a su lado."""
    back = Signal()

    def __init__(self, work, title: str, icon=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        import ai_order_ui as OU
        import shell_detach as SD
        self.setObjectName("floatWin")
        self.setAttribute(Qt.WA_QuitOnClose, False)     # al cerrar PhootFlow no lo deja vivo
        self.setStyleSheet(SD.QSS + OU.QSS)
        self.setWindowTitle("PhootFlow · " + tr("Trabajo en directo") + " · " + title)
        if icon is not None:
            self.setWindowIcon(icon)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.bar = SD._Bar(self)
        self.bar.icon.hide()
        self.bar.name.setText(tr("Trabajo en directo"))
        self.bar.doc.setText("· " + title)
        for w in self.bar.findChildren(QWidget, "floatHint"):
            w.hide()
        v.addWidget(self.bar)
        self.work = work
        v.addWidget(work, 1)
        work.show()
        from PySide6.QtWidgets import QSizeGrip
        self.grip = QSizeGrip(self)
        self.grip.resize(14, 14)

    def resizeEvent(self, e):
        self.grip.move(self.width() - 14, self.height() - 14)
        self.grip.raise_()

    def closeEvent(self, e):
        self.back.emit()
        super().closeEvent(e)


class Ctl(QObject):
    """Los encargos de esta ventana: el que se ve, los que siguen por detrás y sus avisos."""
    _state = Signal(str, object)            # llega de cualquier hilo

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.orders: dict = {}
        self.phase: dict = {}
        self.fns: dict = {}
        self.current = ""
        self.view = None
        self.win: WorkWindow | None = None
        self.pill = None
        self.pill_for = ""
        self.keeping = ""                   # el elegido de una comparación, hasta que esté guardado
        self.hand = None                    # (encargo, pieza, ya abierta) mientras se retoca a mano
        self._state.connect(self._changed)
        shell.stack.currentChanged.connect(lambda _i: self._screen())
        app = QGuiApplication.instance()
        if app is not None:
            app.screenRemoved.connect(lambda _s: self.dock())

    # -------------------------------------------------------- encargos
    def follow(self, order) -> None:
        oid = order.state.id
        if oid in self.orders:
            return
        self.orders[oid] = order
        self.phase[oid] = order.state.phase
        fn = self.fns[oid] = lambda st, i=oid: self._state.emit(i, st)
        order.listen(fn)

    def sync(self) -> list:
        """Los encargos abiertos (también los de otro día), escuchándolos."""
        out = O.open_orders()
        for o in out:
            self.follow(o)
        return out

    def recents(self) -> list:
        """Para «Continuar»: lo que espera a la persona, delante; no caduca."""
        import shell_welcome as W
        seen, os_ = set(), []
        for o in self.sync():                           # los que se comparan, una sola vez
            if O.group(o.state) not in seen:
                seen.add(O.group(o.state))
                os_.append(o)
        rs = [W.Recent(o.state.title or tr("Encargo"), tr(O.status_text(o.state)), "ai", o.state.when, "", o.state.id, "order")
              for o in os_]
        return sorted(rs, key=lambda r: r.sub == O.status_text(O.OrderState("", phase=O.WORKING)))

    def start(self, text: str, files=(), photos: bool = True, level: str = "") -> bool:
        s = offered(self.shell)
        if s is None or not text.strip():
            return False
        try:
            order = s.start(text.strip(), list(files), bool(photos), **({"tier": level} if level else {}))
        except Exception as e:
            import traceback
            traceback.print_exc()
            QMessageBox.warning(self.shell, tr("Encargo"), tr("No se ha podido empezar el encargo.") + f"\n\n{claro(e)}")
            return False
        self.follow(order)
        self.open(order.state.id)
        return True

    def open(self, oid: str) -> bool:
        order = self.orders.get(oid)
        if order is None:
            self.sync()
            order = self.orders.get(oid)
        if order is None:
            return False
        if self.view is None or self.current != oid:
            self.leave()
            import ai_order_ui as OU
            m = mascot(self.shell)
            self.view = OU.OrderView(order, m, m.name if m else "Pula", self.shell.s, cfg=cfg_of(self.shell),
                                     attach=takes_files(O.service()), service=O.service())
            self.view.repeat.connect(self.repeat)
            self.view.compare_act.connect(self._compare_act)
            self.view.retouch.connect(self.retouch)
            self.view.detach.connect(self.detach)
            self.view.another.connect(self.another)
            self.view.history.connect(self.menu)
            self.view.moded.connect(self._moded)
            self.shell.stack.addWidget(self.view)
            self.current = oid
        self.show()
        return True

    def resume(self, oid: str) -> bool:
        """Volver a un encargo desde fuera: si se está comparando, a la comparación."""
        ok = self.open(oid)
        if ok and not self.view.comparing:
            self.view.show_compare(True)                # con uno solo, no hace nada
        return ok

    def repeat(self, level: str) -> None:
        """El mismo encargo con otro nivel, en un diseño nuevo; el que ya hay no se toca."""
        s, first, view = O.service(), self.orders.get(self.current), self.view
        if s is None or first is None:
            return
        try:
            order = s.compare(first, level)
        except Exception as e:
            if not isinstance(e, ValueError):
                import traceback
                traceback.print_exc()
            view.conv.repeat_failed(level, str(e) or tr("No se ha podido empezar."))
            return
        self.follow(order)
        self.compare()

    def compare(self) -> None:
        """La comparación, en el sitio de los dos lados (si hay más de uno)."""
        if self.view is not None:
            self.dock()                                 # el trabajo suelto vuelve: aquí se ven todos
            self.view.show_compare(True)

    def _siblings(self, oid: str) -> list:
        g = O.group(self.orders[oid].state)
        return [i for i, o in self.orders.items() if O.group(o.state) == g]

    def _compare_act(self, oid: str, what: str, data) -> None:
        s = O.service()
        for r in self.view.rows():                      # uno de otro día puede no estar aún
            self.follow(r["order"])
        order = self.orders.get(oid)
        if order is None or s is None:
            return
        if what == "keep":
            for i in self._siblings(oid):               # primero dejan de gastar; se apartan cuando este ya esté guardado
                if i != oid and self.orders[i].state.phase == O.WORKING:
                    self.orders[i].send("stop")
            self.keeping = oid
            order.send("keep")
            self._kept(oid, order.state)
        elif what in ("big", "open"):
            self.open(oid)
            self.view.show_compare(False)
            if what == "big":
                self.view.set_mode("max")
        elif what == "hand":
            self.open(oid)
            self.view.show_compare(False)
            self.retouch(data.get("piece", ""))
        else:
            order.send(what, **{k: v for k, v in (data or {}).items() if k != "piece"})

    def _kept(self, oid: str, st) -> None:
        """El elegido ya está guardado: solo entonces se apartan los demás. Si no se ha podido guardar, siguen todos."""
        if self.keeping != oid or st.phase == O.WORKING:
            return
        if st.phase != O.KEPT:
            if st.phase == O.PROBLEM:
                self.keeping = ""
            return
        self.keeping = ""
        s = O.service()
        try:
            s.discard_others(self.orders[oid])
        except Exception:
            import traceback
            traceback.print_exc()
            QMessageBox.warning(self.shell, tr("Encargo"), tr("Este está guardado, pero no se han podido apartar los otros."))
        if self.shown():
            self.open(oid)
            self.view.show_compare(False)

    def has_current(self) -> bool:
        o = self.orders.get(self.current)
        if self.view is None or o is None:
            return False
        return o.state.phase in O.OPEN or (self.hand is not None and self.hand[0] == self.current)

    def shown(self) -> bool:
        return self.view is not None and self.shell.stack.currentWidget() is self.view

    def show(self) -> None:
        import shell_welcome_host as SWH
        if self.hand is not None and self.hand[0] == self.current and self.hand[2]:   # vuelve de retocar a mano
            o, p, _ = self.hand
            self.hand = None
            self.orders[o].send("edited", piece=p)
        self.shell.stack.setCurrentWidget(self.view)
        SWH.mark_active(self.shell, tr("Bienvenida") + " · " + self.orders[self.current].state.title)
        if self.pill_for == self.current:
            self.close_pill()
        self._screen()

    def another(self) -> None:
        """«Otro encargo»: la bienvenida para escribirlo; este sigue por detrás y en «Continuar»."""
        import shell_welcome_host as SWH
        self.leave()
        SWH.show(self.shell, order=True)

    def leave(self) -> None:
        """Quita la ventana del encargo que se ve (el encargo sigue por detrás)."""
        self.dock()
        v, self.view, self.current = self.view, None, ""
        if v is not None:
            self.shell.stack.removeWidget(v)
            v.hide()
            v.deleteLater()

    def menu(self, anchor) -> QMenu:
        m = QMenu(self.shell)
        rows = self.sync()
        for o in rows:
            a = m.addAction(f"{o.state.title or tr('Encargo')}  ·  {tr(O.status_text(o.state))}",
                            lambda i=o.state.id: self.open(i))
            a.setCheckable(True)
            a.setChecked(o.state.id == self.current)
        if not rows:
            m.addAction(tr("No hay encargos abiertos")).setEnabled(False)
        m.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        return m

    # -------------------------------------------------------- cambios
    def _changed(self, oid: str, st) -> None:
        if oid not in self.orders:
            return
        cur = self.orders[oid].state                    # pueden llegar varios seguidos: vale el último
        st = cur if cur.rev >= st.rev else st
        old, self.phase[oid] = self.phase.get(oid), st.phase
        if self.view is not None and oid == self.current:
            self.view.set_state(st)
        together = self.view is not None and oid != self.current and self.current in self.orders and \
            O.group(st) == O.group(self.orders[self.current].state)
        if together:
            self.view.refresh_compare()
        self._hand_ready(oid, st)
        self._kept(oid, st)
        if st.phase == old:
            return
        if self.pill_for == oid:
            self.close_pill()
        if st.phase not in (O.DONE,) + O.WAITING:
            return
        if (oid == self.current or (together and self.view.comparing)) and self.shown() and not self.shell.isMinimized():
            return
        if offered(self.shell) is None:
            return
        if st.phase == O.DONE and idle(self.shell):
            self.resume(oid)
        else:
            self.notify(oid, st)

    def notify(self, oid: str, st) -> None:
        import ai_order_ui as OU
        self.close_pill()
        if not hasattr(self.shell, "tabs"):
            return
        text, act = ((tr("La IA ha terminado"), tr("Ver el trabajo")) if st.phase == O.DONE else
                     (tr("La IA se ha parado"), tr("Ver por qué")) if st.phase == O.PROBLEM else
                     (tr("La IA te hace una pregunta"), tr("Contestar")))
        p = OU.NoticePill(text, act, st.phase != O.DONE)
        p.setToolTip(f"{text} · {st.title}")
        p.go.connect(lambda: self.resume(oid))
        p.closed.connect(self.close_pill)
        self.pill, self.pill_for = p, oid
        self.shell.tabs.set_notice(p)

    def close_pill(self) -> None:
        if self.pill is not None:
            self.shell.tabs.set_notice(None)
        self.pill, self.pill_for = None, ""

    def _screen(self) -> None:
        """La mascota flotante no tapa ninguno de los dos lados: aquí ya está en la conversación."""
        try:
            import assistant_ui as AU
            AU.refresh(self.shell)
        except Exception:
            pass

    # -------------------------------------------------------- retocar a mano
    def retouch(self, piece: str) -> None:
        self.hand = (self.current, piece, False)
        self.orders[self.current].send("editing", piece=piece)
        self._hand_ready(self.current, self.orders[self.current].state)

    def _hand_ready(self, oid: str, st) -> None:
        if self.hand is None or self.hand[0] != oid or self.hand[2]:
            return
        p = st.piece(self.hand[1])
        if p is None or not p.open_ready or not p.path:
            return
        self.hand = (oid, p.id, True)
        if not self.shell.open_in(p.env, p.path):       # la puerta de siempre ya dice por qué
            self.hand = None
            self.orders[oid].send("edited", piece=p.id)

    # -------------------------------------------------------- en otra pantalla
    def detach(self) -> None:
        if self.view is None or self.win is not None:
            return
        self.view.work.setParent(None)
        self.win = WorkWindow(self.view.work, self.orders[self.current].state.title, self.shell.windowIcon())
        self.win.back.connect(self.dock)
        self.view.set_mode("out")
        self._place(self.win)
        self.win.show()

    def _place(self, w) -> None:
        here = self.shell.screen()
        others = [s for s in QGuiApplication.screens() if s is not here]
        saved = self.shell.s.value(KEY_WIN)
        from PySide6.QtCore import QRect
        if isinstance(saved, QRect) and any(s.availableGeometry().contains(saved.center()) for s in others):
            w.setGeometry(saved)
            return
        a = (others[0] if others else here).availableGeometry()
        w.resize(min(1100, a.width() - 80), min(820, a.height() - 80))
        w.move(a.center().x() - w.width() // 2, a.center().y() - w.height() // 2)

    def dock(self) -> None:
        """El trabajo vuelve a su lado."""
        w, self.win = self.win, None
        if w is None:
            return
        self.shell.s.setValue(KEY_WIN, w.geometry())
        if self.view is not None:
            self.view.split.addWidget(w.work)
            self.view.split.setStretchFactor(1, 1)
            self.view.set_mode("both")
        w.back.disconnect()
        w.close()
        w.deleteLater()

    def _moded(self, mode: str) -> None:
        if mode != "out" and self.win is not None:      # «Traer el trabajo de la otra pantalla»
            self.dock()
