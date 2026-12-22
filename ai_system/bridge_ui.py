"""Agentes externos en la ventana (A2): el servicio del puente, el indicador en pantalla y el grupo de Ajustes.

- `AgentService`: enciende y apaga el puente (`bridge.Bridge`), crea la puerta del agente (`agent_gate.AgentGate`) en
  cada conexión y pasa cada petición al hilo de la interfaz (las vistas y la tarjeta de aprobación viven ahí). Lo
  apuntado va a `ia.db` (origen «agent»). Apagado por defecto: QSettings `ai/agents`.
- `install(shell)`: crea el servicio, lo enciende si el interruptor está puesto y añade el indicador a la barra de
  menús (solo visible con algo conectado; clic = Ajustes › IA y modelos).
- `build_group(page, servicio)`: el grupo «Agentes externos» de Ajustes › IA y modelos: interruptor con lo que verá
  el programa conectado, estado, «Cortar ya» (corta y apaga: el secreto se borra y nadie vuelve a entrar hasta que lo
  enciendas), lo último que ha hecho y cómo conectarlo.
"""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ai_system import agent_gate as G
from ai_system import bridge as B
from ai_system import store as S
from ai_system import tools as T

KEY = "ai/agents"
CALL_WAIT_S = 600.0
LIST_WAIT_S = 15.0
WHAT_IT_SEES = ("El programa de IA de este PC que conectes (Claude, ChatGPT…) podrá ver la lista de herramientas de "
                "PhootFlow, el nombre del documento abierto y lo que devuelvan. No verá rutas completas, caras, "
                "Personas, menores ni lo privado de LIBRARY. Cambiar el documento te lo pregunta aquí; borrar, enviar "
                "o compartir no puede. Lo que vea puede llegar a su proveedor.")
HOWTO_DOC = os.path.join("docs", "ai_system", "agentes_externos.md")


def enabled(settings) -> bool:
    return str(settings.value(KEY, False)).lower() in ("true", "1")


class _UiCall(QObject):
    """Ejecuta funciones en el hilo de la interfaz y devuelve el resultado al hilo que espera."""
    go = Signal(object)

    def __init__(self):
        super().__init__()
        self.go.connect(self._run, Qt.QueuedConnection)

    @Slot(object)
    def _run(self, job) -> None:
        fn, box, ev = job
        try:
            box["value"] = fn()
        except Exception as e:                    # noqa: BLE001 — se devuelve como fallo, nunca cae la ventana
            box["error"] = type(e).__name__
        ev.set()

    def call(self, fn, timeout: float, stopping: threading.Event):
        box, ev = {}, threading.Event()
        self.go.emit((fn, box, ev))
        end = time.monotonic() + timeout
        while not ev.wait(0.2):
            if stopping.is_set() or time.monotonic() > end:
                return {"error": "timeout", "text": "PhootFlow no ha contestado a tiempo."}
        if "error" in box:
            return {"error": "internal", "text": f"PhootFlow no pudo hacerlo ({box['error']})."}
        return box["value"]


class AgentService(QObject):
    changed = Signal(dict)                       # {running, connected, client, since}

    def __init__(self, cfg_dir: str, settings, parent_widget=None, ent=None, mode=None, ask=None):
        super().__init__()
        self.cfg_dir = cfg_dir
        self.s = settings
        self.parent_widget = parent_widget
        self.ent = ent or (lambda: None)
        self.mode = mode or self._mode
        self.ask = ask or self._ask
        self.store = None
        self.gate = None
        self.ui = _UiCall()
        self.bridge = None
        self._state_sig = _StateRelay()
        self._state_sig.state.connect(self._on_state, Qt.QueuedConnection)

    # ------------------------------------------------------------------ encender
    @property
    def state(self) -> dict:
        return dict(self.bridge.state) if self.bridge else {"running": False, "connected": False, "client": ""}

    def set_enabled(self, on: bool) -> None:
        self.s.setValue(KEY, bool(on))
        self.start() if on else self.stop()

    def start(self) -> None:
        if self.bridge is not None and self.bridge.running:
            return
        if self.store is None:
            self.store = S.AiStore(self.cfg_dir)
        self.bridge = B.Bridge(self.cfg_dir, self._handle, on_state=self._state_sig.state.emit, audit=self.store.sink)
        self.bridge.start()
        self.changed.emit(self.state)

    def stop(self) -> None:
        """«Cortar ya» y apagar: corta lo conectado y borra el secreto."""
        if self.bridge is not None:
            self.bridge.stop()
        self.gate = None
        self.changed.emit(self.state)

    def shutdown(self) -> None:
        self.stop()
        if self.store is not None:
            self.store.close()
            self.store = None

    def _on_state(self, st: dict) -> None:
        if not st.get("connected"):
            self.gate = None
        self.changed.emit(dict(st))

    # ------------------------------------------------------------------ peticiones (hilo del puente)
    def _handle(self, op: str, d: dict) -> dict:
        stopping = self.bridge.stopping if self.bridge else threading.Event()
        if op == "list":
            return self.ui.call(lambda: {"tools": self._gate().tools()}, LIST_WAIT_S, stopping)
        return self.ui.call(lambda: self._gate().call(d.get("name"), d.get("arguments")), CALL_WAIT_S, stopping)

    def _gate(self) -> G.AgentGate:
        if self.gate is None:
            eng = T.ToolEngine(ent=self.ent(), audit=self.store.sink if self.store else None)
            self.gate = G.AgentGate(eng, mode=self.mode, ask=self.ask, client=self.state.get("client", ""))
        return self.gate

    def _mode(self) -> str:
        import ai_mode as AM
        return AM.get(self.s)

    def _ask(self, view: dict):
        import approval as AP
        import approval_card as AC
        v = AP.from_dict(view)
        who = self.state.get("client") or ""
        v.why = f"Lo pide un agente conectado que dice llamarse {declared(who, 40)}. " + (v.why or "")
        return AC.ask(self.parent_widget, v, allow_change=False)

    # ------------------------------------------------------------------ lo hecho
    def recent(self, limit: int = 20) -> list[dict]:
        st = self.store or S.AiStore(self.cfg_dir)
        try:
            return [c for c in st.calls() if c.get("origin") == "agent"][-limit:][::-1]
        finally:
            if st is not self.store:
                st.close()


class _StateRelay(QObject):
    state = Signal(dict)


# ---------------------------------------------------------------------- indicador
def declared(name: str, n: int = 18) -> str:
    """El nombre que dice ser el programa, entre comillas y recortado: lo pone él y no demuestra quién es."""
    name = (name or "").strip()
    if not name:
        return "sin nombre"
    return "«" + (name if len(name) <= n else name[: n - 1] + "…") + "»"


class Indicator(QPushButton):
    """«● Agente conectado» en la barra de menús, solo con algo conectado; clic = Ajustes › IA y modelos. Va encima
    del hueco entre los menús y lo de la derecha, fuera del layout (`dock`): nunca agranda el ancho mínimo de la
    ventana, y si no cabe no se ve (el aviso sigue en Ajustes)."""
    def __init__(self, service: AgentService):
        super().__init__()
        self.setObjectName("aiAgentPill")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        import theme as TH
        self.setStyleSheet(f"QPushButton#aiAgentPill {{ color: {TH.OK}; font-size: 11.5px; padding: 2px 8px;"
                           f" border: 1px solid {TH.OK}; border-radius: 10px; background: transparent; }}")
        self.clicked.connect(lambda: _open_settings())
        service.changed.connect(self.update_state)
        self.update_state(service.state)

    def dock(self, strip) -> None:
        """Encima de la barra de menús `strip` (`shell_bars.MenuStrip`), sin entrar en su layout."""
        self.strip = strip
        self.setParent(strip)
        strip.installEventFilter(self)
        self._place()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if ev.type() in (QEvent.Resize, QEvent.LayoutRequest, QEvent.Show):
            QTimer.singleShot(0, self._place)
        return False

    def _place(self) -> None:
        strip = getattr(self, "strip", None)
        if strip is None:
            return
        if not self._on:
            self.hide()
            return
        self.adjustSize()
        right = strip.extra.geometry().left() if strip.extra.count() else strip.input.geometry().left()
        left = strip.menubar.geometry().right()
        x = right - self.width() - 10
        if x < left + 10:
            self.hide()
            return
        self.move(x, (strip.height() - self.height()) // 2)
        self.show()
        self.raise_()

    def update_state(self, st: dict) -> None:
        on = bool(st.get("connected"))
        self._on = on
        if getattr(self, "strip", None) is not None:
            self._place()
        else:
            self.setVisible(on)
        who = declared(st.get("client", ""))
        self.setText("● Agente conectado")
        self.setToolTip(f"Hay un programa de IA conectado; dice llamarse {who} (el nombre lo pone él). Lo que "
                        "cambie el documento te lo pregunta aquí. Clic: Ajustes › IA y modelos, para cortarlo o ver "
                        "lo que ha hecho")

    _on = False


def _open_settings() -> None:
    try:
        import settings_link as SL
        SL.open_settings("ai", "agents")
    except Exception:
        pass


def install(shell, cfg_dir: str):
    """El servicio en el Shell (`shell.agents`), encendido solo si el interruptor está puesto, y el indicador."""
    svc = AgentService(cfg_dir, shell.s, parent_widget=shell,
                       ent=lambda: shell._entitlements() if hasattr(shell, "_entitlements") else None)
    shell.agents = svc
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is not None:          # al salir: corta y borra el secreto
        QApplication.instance().aboutToQuit.connect(svc.shutdown)
    if hasattr(shell, "menus"):
        shell.agent_pill = Indicator(svc)
        shell.agent_pill.dock(shell.menus)
    if enabled(shell.s):
        try:
            svc.start()
        except Exception:
            import traceback
            traceback.print_exc()
    return svc


# ---------------------------------------------------------------------- Ajustes
def build_group(page, svc: AgentService | None, settings, aj) -> None:
    """El grupo «Agentes externos» en la página de Ajustes › IA y modelos. `aj` = el módulo `app_settings_ui`
    (sus `Toggle`, `button` y `label`, para que se vea igual que el resto)."""
    g = page.group("Agentes externos")
    tog = aj.Toggle(enabled(settings))
    g.add("Dejar que un programa de IA de este PC use PhootFlow", WHAT_IT_SEES, tog, "new", key="agents")
    status = aj.label("", "ajDesc")
    cut = aj.button("Cortar ya")
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(10)
    h.addWidget(status, 1)
    h.addWidget(cut)
    g.add("Estado", "", box, key="agents_status")
    log = QFrame()
    log.setObjectName("ajTable")
    lv = QVBoxLayout(log)
    lv.setContentsMargins(12, 8, 12, 8)
    lv.setSpacing(2)
    g.add("Lo que ha hecho", "Las últimas llamadas del programa conectado (se guardan 30 días en este equipo).",
          None, key="agents_log")
    g.add_widget(log)
    g.add("Cómo conectarlo", f"Instrucciones para Claude y ChatGPT en {HOWTO_DOC}. PhootFlow no toca su "
          "configuración: lo haces tú.", None, key="agents_howto")

    def refresh(st=None):
        st = st or (svc.state if svc else {})
        if not tog.isChecked():
            status.setText("Apagado: ningún programa puede conectarse.")
        elif st.get("connected"):
            status.setText(f"Agente conectado; dice llamarse {declared(st.get('client', ''), 40)}.")
        elif st.get("running"):
            status.setText("Encendido. No hay ningún programa conectado ahora.")
        else:
            status.setText("No se ha podido encender. Vuelve a intentarlo.")
        cut.setEnabled(bool(st.get("connected")))
        while lv.count():
            w = lv.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        rows = svc.recent(12) if svc else []
        if not rows:
            lv.addWidget(aj.label("Nada todavía.", "ajCellMuted"))
        for c in rows:
            t = time.strftime("%d/%m %H:%M", time.localtime(c.get("created") or 0))
            a = _action(c.get("tool"))
            lv.addWidget(aj.label(f"{t} · {a} · {_CODES.get(c.get('code'), c.get('code'))}", "ajCell"))

    def toggled(on):
        if svc is not None:
            try:
                svc.set_enabled(on)
            except Exception:
                settings.setValue(KEY, False)
        else:
            settings.setValue(KEY, bool(on))
        refresh()

    def cut_now():
        tog.setChecked(False)          # corta, borra el secreto y apaga: volver a conectar pide encenderlo otra vez
        refresh()

    tog.toggled.connect(toggled)
    cut.clicked.connect(cut_now)
    if svc is not None:
        svc.changed.connect(refresh)
    page._agents_refresh = refresh
    QTimer.singleShot(0, refresh)


def _action(aid) -> str:
    from actions import bind as AB, registry as R
    a = R.get(aid or "")
    return f"{AB.ENV_NAMES.get(a.env, a.env)} › {a.name}" if a else str(aid)


_CODES = {T.DONE: "hecho", T.NO_CHANGE: "sin cambios", T.NEEDS_APPROVAL: "te lo preguntó",
          T.REJECTED: "no aprobado", T.CONSULT_ONLY: "solo consulta", T.BLOCKED: "sin licencia",
          T.INVALID: "datos no válidos", T.NOT_AI: "no permitida", T.UNKNOWN: "no existe", T.FAILED: "falló",
          T.NO_DOCUMENT: "sin documento", T.UNAVAILABLE: "no disponible"}
