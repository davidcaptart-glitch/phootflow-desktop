"""La bienvenida en el Shell: la pone en la zona de trabajo (como Library), la rellena y resuelve lo que se elige
por las puertas de siempre (`Shell.switch`, `open_folder`, `open_folder_in`, `open_in`, `open_academy`).

app.py llama a `install(shell)` tras el arranque: si toca (⚙ › Pantalla al abrir PhootFlow = «Bienvenida», que es
lo que hay sin elegir nada), la enseña. La P del carril vuelve a ella."""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

import shell_welcome as W



def _cfg(shell) -> str:
    import library_ui as LU
    return LU._cfg_dir(shell)


class _MarkClick(QObject):
    """Clic en la P del carril → bienvenida."""

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell

    def eventFilter(self, obj, e):
        if e.type() == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
            show(self.shell)
            return True
        return False


def install(shell) -> None:
    try:
        import ai_order_host as AOH
        AOH.register_engine(shell)          # antes de enseñar la bienvenida, que pregunta si se ofrece la IA
    except Exception:
        traceback.print_exc()               # sin motor, la bienvenida de siempre
    rail = getattr(shell, "rail", None)
    if rail is not None and hasattr(rail, "mark"):
        shell._welcome_mark = _MarkClick(shell)
        rail.mark.installEventFilter(shell._welcome_mark)
        rail.mark.setCursor(Qt.PointingHandCursor)
        rail.mark.setToolTip("Bienvenida: ¿qué quieres hacer?")
    if getattr(shell, "remember_start", True):
        if isinstance(shell, QObject):
            shell._entry_close = _CloseWatch(shell)
            shell.installEventFilter(shell._entry_close)
        _resume_downloads(shell)
    if getattr(shell, "remember_start", True) and show_first_run(shell):
        return
    if getattr(shell, "remember_start", True):
        import env_choice as EC                 # «¿En qué vas a trabajar?», la primera vez con el marco nuevo
        home_ = W.wants_welcome(_start_setting(shell))
        if not EC.ask(shell, lambda: show(shell) if home_ else EC.start(shell)) and home_:
            show(shell)


def show_first_run(shell, force: bool = False) -> bool:
    """La entrada de siete pasos (`entrada_ui`) si toca, o con `force` (Ajustes › «Repasar la entrada…»). Si no,
    lo que quede de la de tres pasos (solo el permiso de INSIGHTS, cuando cambia su texto). Al acabar, la bienvenida."""
    import entrada as EN
    kind = "review" if force else EN.at_open(shell.s, _cfg(shell))
    if kind:
        return show_entry(shell, kind)
    import first_run as FR
    steps = FR.steps(shell.s, _cfg(shell))
    if not steps:
        return False
    import first_run_ui as FU
    _drop_first_run(shell)
    scr = FU.FirstRunScreen(shell.s, _cfg(shell), steps)
    shell.first_run = scr
    shell.stack.addWidget(scr)
    scr.finished.connect(lambda: _first_run_done(shell))
    shell.stack.setCurrentWidget(scr)
    if hasattr(shell, "tabs"):
        shell.tabs.show_screen("welcome", "Bienvenida", _mark(18))
    return True


def show_entry(shell, kind: str = "new", step: str = "") -> bool:
    import entrada_ui as EU
    _drop_first_run(shell)
    scr = EU.EntryScreen(shell.s, _cfg(shell), shell, kind, lambda style: _preview(shell, style))
    shell.first_run = scr
    shell.stack.addWidget(scr)
    scr.finished.connect(lambda: _first_run_done(shell))
    scr.later.connect(lambda: _first_run_done(shell))
    if step:
        scr.go(step)
    shell.stack.setCurrentWidget(scr)
    if hasattr(shell, "tabs"):
        shell.tabs.show_screen("welcome", "Bienvenida", _mark(18))
    return True


def _drop_first_run(shell) -> None:
    old = getattr(shell, "first_run", None)
    if old is not None:
        shell.stack.removeWidget(old)
        old.deleteLater()
        shell.first_run = None


def _first_run_done(shell) -> None:
    try:
        import ai_mode as AM
        import ai_mode_ui as AMU
        AMU.set_mode(shell, AM.get(shell.s))
    except Exception:
        pass
    import env_choice as EC
    if not EC.ask(shell, lambda: show(shell)):
        show(shell)
    _drop_first_run(shell)


def _preview(shell, style: str):
    """La bienvenida de verdad con ese estilo, pintada fuera de la pantalla (paso 2 de la entrada)."""
    import shell_welcome_ui as SWU
    from PySide6.QtWidgets import QApplication
    w = SWU.WelcomeScreen()
    try:
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        w.set_data(shell._entitlements(), _name(shell), _recents(shell), _profiles(shell), _tutorials(shell),
                   _spaces(), style, False, None)
        w.resize(1280, 800)
        w.show()
        QApplication.processEvents()
        return w.grab()
    finally:
        w.hide()
        w.deleteLater()


class _CloseWatch(QObject):
    """Al cerrar con el paso 1 sin decidir: «Falta decir dónde trabajas». Cerrar siempre cierra; si se apaga Windows
    o hay algo exportándose (ese aviso va antes), no sale."""

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell

    def eventFilter(self, obj, e):
        if obj is not self.shell or e.type() != QEvent.Close:
            return False
        try:
            from PySide6.QtGui import QGuiApplication
            import entrada as EN
            if QGuiApplication.isSavingSession() or getattr(getattr(self.shell, "events", None), "worker", None):
                return False
            if not EN.warn_at_close(_cfg(self.shell)):
                return False
        except Exception:
            return False
        if ask_at_close(self.shell) == "ready":
            e.ignore()
            show_entry(self.shell, "new", "where")
            return True
        return False


def ask_at_close(shell) -> str:
    """«close» o «ready» (la pregunta, aparte para poder probarla)."""
    box = QMessageBox(shell)
    box.setWindowTitle("Falta decir dónde trabajas")
    box.setText("Falta decir dónde trabajas")
    box.setInformativeText("Hasta entonces, todo se queda solo en este equipo. Es un minuto.")
    box.addButton("Cerrar igualmente", QMessageBox.RejectRole)
    ready = box.addButton("Dejarlo listo", QMessageBox.AcceptRole)
    box.setDefaultButton(ready)
    box.exec()
    return "ready" if box.clickedButton() is ready else "close"


def _resume_downloads(shell) -> None:
    """Lo que la entrada dejó bajando sigue al volver a abrir."""
    try:
        import entrada_descargas as ED
        ED.shared(_cfg(shell)).resume()
    except Exception:
        traceback.print_exc()


def _start_setting(shell):
    s = shell.s
    return s.value("start_env") if s.contains("start_env") else None


# ------------------------------------------------------------------ datos
def _orders(shell) -> list:
    """Encargos a la IA sin cerrar («Por validar»): los primeros."""
    try:
        import ai_order_host as AOH
        return AOH.ctl(shell).recents() if AOH.offered(shell) is not None else []
    except Exception:
        return []


def _recents(shell) -> list:
    """Los encargos y «Últimos trabajos», leídos ahora mismo (disco)."""
    import recent_works as RW
    try:
        folder = shell.events.src.text().strip() or getattr(shell, "folder", "")
    except Exception:
        folder = getattr(shell, "folder", "") or ""
    return _orders(shell) + RW.collect(_cfg(shell), folder)


def feed(shell, read: bool = True) -> None:
    """Los trabajos del inicio: los que ya se saben, al momento; los de ahora llegan de su hilo (`recent_works_ui`)."""
    scr, c = getattr(shell, "welcome", None), getattr(shell, "recent_works", None)
    if scr is None:
        return
    scr.works = c
    scr.set_recents(_orders(shell) + (c.all if c is not None else []), c is not None and not c.read)
    if c is not None and read:
        c.refresh()


def _profiles(shell) -> list[dict]:
    try:
        from workspace_context import profiles as WP
        allp = WP.Store(_cfg(shell)).all()
    except Exception:
        return []
    return sorted(allp, key=lambda p: p.get("origin") == "incluido")   # los tuyos primero


def _tutorials(shell) -> list[dict]:
    try:
        from academy.store import Store
        st = Store(_cfg(shell))
        seen, out = set(), []
        for t in st.later() + st.favorites() + st.tutorials():
            if t["id"] not in seen and st.learning().get(t["id"], {}).get("progress", 0) < 1:
                seen.add(t["id"])
                out.append(t)
            if len(out) >= 4:
                break
        return out
    except Exception:
        return []


def _spaces() -> list:
    try:
        import workspaces.registry as R
        return list(R.all_workspaces())
    except Exception:
        return []


def _name(shell) -> str:
    return str(shell.s.value("user_name", "") or "").strip()


def screen(shell):
    scr = getattr(shell, "welcome", None)
    if scr is None:
        import shell_welcome_ui as WU
        scr = WU.WelcomeScreen()
        scr.act.connect(lambda k, d: act(shell, k, d))
        c = getattr(shell, "recent_works", None)
        if c is not None:
            c.changed.connect(lambda: feed(shell, False) if shell.stack.currentWidget() is scr else None)
            c.pictured.connect(scr.pictured)
            c.noted.connect(lambda: scr.pictured(""))
        shell.welcome = scr
        shell.stack.addWidget(scr)
    return scr


def manual(shell) -> bool:
    """La fila «Tus atajos» solo sale en modo Manual (D-442); en los demás, con «Atajos ▴» o Ctrl+K."""
    try:
        import ai_mode as AM
        return AM.get(shell.s) == "manual"
    except Exception:
        return True


def ai_home(shell) -> bool:
    """En el modo IA el inicio es siempre el de pedírselo; el estilo elegido vuelve al salir de ese modo."""
    try:
        import ai_mode as AM
        return AM.get(shell.s) == AM.AUTONOMOUS
    except Exception:
        return False


def focus_order(shell) -> None:
    """El cursor, en el campo de pedir (si la bienvenida está a la vista)."""
    scr = getattr(shell, "welcome", None)
    if scr is not None and shell.stack.currentWidget() is scr and scr.style == "search":
        scr.search.setFocus()


def refresh(shell, order: bool = False) -> None:
    scr = screen(shell)
    scr.fixed = ai_home(shell)
    scr.shortcuts = getattr(shell, "shortcuts", None) if manual(shell) else None
    c = scr.works = getattr(shell, "recent_works", None)
    scr.reading = c is not None and not c.read
    scr.set_data(shell._entitlements(), _name(shell), _orders(shell) + (c.all if c is not None else []), _profiles(shell), _tutorials(shell),
                 _spaces(), W.ORDER if scr.fixed or order else W.style_of(shell.s.value(W.STYLE_KEY, W.DEFAULT_STYLE)), not W.wants_welcome(_start_setting(shell)),
                 _ai(shell))
    if c is not None:
        c.refresh()


def _ai(shell):
    """(servicio, mascota, carpeta de datos) si se ofrece encargar a la IA; None = la bienvenida de siempre."""
    try:
        import ai_order_host as AOH
        s = AOH.offered(shell)
        return (s, AOH.mascot(shell), _cfg(shell)) if s is not None else None
    except Exception:
        return None


def show(shell, order: bool = False) -> None:
    """La bienvenida en la zona de trabajo, con su pestaña; ningún módulo marcado. Con un encargo a la IA a medias, su
    ventana («Otro encargo» vuelve a la bienvenida). `order` = la de escribir un encargo, sin cambiar la de siempre."""
    orders = getattr(shell, "ai_orders", None)
    if orders is not None and orders.has_current() and _ai(shell) is not None:
        orders.show()
        return
    if orders is not None and orders.view is not None:      # guardado o deshecho: ya no ocupa la bienvenida
        orders.leave()
    refresh(shell, order)
    shell.stack.setCurrentWidget(shell.welcome)
    if shell.welcome.diary is not None:
        shell.welcome.diary.focus()                        # las flechas, sin tener que pulsar antes en la lista
    mark_active(shell, "Bienvenida")


def home(shell) -> None:
    """«Inicio» (D-462: barra de abajo, «Atajos ▴» y Ctrl+K): la pantalla de inicio de cada uno, sin cerrar nada. En
    la entrada de la primera vez no hace nada: ya está en el inicio."""
    first = getattr(shell, "first_run", None)
    if first is None or shell.stack.currentWidget() is not first:
        show(shell)


def mark_active(shell, title: str) -> None:
    if hasattr(shell, "env_group"):
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
    if hasattr(shell, "tabs"):
        shell.tabs.show_screen("welcome", title, _mark(18))


def _mark(size: int):
    from PySide6.QtGui import QPixmap
    try:
        import marca_app as MA
        pm = QPixmap(MA.mark())
        if not pm.isNull():
            pm = pm.scaled(size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(2.0)
            return pm
    except Exception:
        pass
    return None


def is_shown(shell) -> bool:
    scr = getattr(shell, "welcome", None)
    orders = getattr(shell, "ai_orders", None)
    pick = getattr(shell, "env_choice", None)       # «¿En qué vas a trabajar?», delante de Inicio
    return any(w is not None and shell.stack.currentWidget() is w for w in (scr, pick)) or (orders is not None and orders.shown())


# ------------------------------------------------------------------ elecciones
def act(shell, kind: str, data) -> None:
    if kind == "style":
        shell.s.setValue(W.STYLE_KEY, W.style_of(data))
    elif kind == "never":
        shell.s.setValue("start_env", "" if data else W.WELCOME)
    elif kind == "intent":
        intent(shell, data)
    elif kind == "space":
        shell.switch(data if str(data).startswith("ws:") else "ws:" + str(data))
    elif kind == "order":           # encargo a la IA: (texto, fotos, con_fotos, nivel)
        import ai_order_host as AOH
        if AOH.ctl(shell).start(*data):
            shell.welcome.forget_order()
    elif kind == "recent":
        open_recent(shell, data)
    elif kind == "profile":
        profile(shell, data)
    elif kind == "tutorial":
        win = shell.open_academy()
        if win is not None and hasattr(win, "open_tutorial"):
            win.open_tutorial(data)
    elif kind == "folder":
        shell.open_folder()
    elif kind == "file":
        open_file(shell)
    elif kind == "drop":
        open_path(shell, data)
    elif kind == "spaces":
        import shell_wiring as SW
        SW.show_spaces(shell)
    elif kind == "library":
        import shell_wiring as SW
        SW.open_library(shell)
    elif kind == "modules":
        import shell_wiring as SW
        SW.show_modules(shell, None, data if isinstance(data, str) else None)


def intent(shell, iid: str) -> bool:
    it = W.INTENT.get(iid)
    if it is None:
        return False
    if it.action == "soon":
        QMessageBox.information(shell, "Preparar para producción",
                                "AI TO PRODUCTION llegará pronto: revisará un archivo y lo dejará listo para DTF, "
                                "imprenta, corte o láser.\n\nMientras tanto, la revisión para imprenta está en Flow (imprenta) y en "
                                "DTF Production.")
        return False
    if it.action == "folder":
        if not shell._can_enter(it.open):
            return False
        shell.open_folder()
        return True
    if not shell.switch(it.open):        # la puerta dice por qué si la licencia no lo da
        return False
    if it.action == "social":
        g = getattr(shell, "graphics", None)
        if g is not None and hasattr(g, "open_create_dialog"):
            g.open_create_dialog("Redes sociales")
    elif it.id == "design":
        g = getattr(shell, "graphics", None)
        if g is not None and hasattr(g, "open_home"):
            g.open_home()
    return True


def open_recent(shell, r) -> bool:
    if r.kind == "order":
        import ai_order_host as AOH
        return AOH.ctl(shell).resume(r.ref)
    if r.target and getattr(shell, "recent_works", None) is not None:
        return shell.recent_works.open(r)
    if r.path and not os.path.exists(r.path):
        return _missing(shell, r.path)
    if r.kind == "session" or os.path.isdir(r.path):
        shell.open_folder(r.path)
        return True
    return bool(shell.open_in(None, r.path))


def _missing(shell, path: str) -> bool:
    """Un reciente o algo soltado que ya no está: se dice (antes no pasaba nada)."""
    from PySide6.QtWidgets import QWidget
    QMessageBox.information(shell if isinstance(shell, QWidget) else None, "Abrir", f"No se encuentra «{os.path.basename(path.rstrip(chr(92) + '/')) or path}»"
                                            f": se ha movido o borrado.\n\n{path}")
    return False


def open_path(shell, path: str) -> bool:
    if not os.path.exists(path):
        return _missing(shell, path)
    if os.path.isdir(path):
        shell.open_folder(path)
        return True
    return bool(shell.open_in(None, path))


def open_file(shell) -> bool:
    path, _ = QFileDialog.getOpenFileName(shell, "Abrir un archivo", "",
                                          "Archivos de PhootFlow e imágenes (*.pfvector *.pfflow *.pffashion "
                                          "*.pftattoo *.phootflow *.json *.svg *.dxf *.dwg *.jpg *.jpeg *.png *.tif *.tiff "
                                          "*.webp *.arw *.nef *.cr2 *.cr3 *.dng *.raf *.orf *.rw2);;Todos (*.*)")
    return bool(path) and open_path(shell, path)


def profile(shell, pid: str) -> bool:
    """Un perfil de trabajo: elige la carpeta y se abre con él (su destino, sus ajustes de Events)."""
    from workspace_context import profiles as WP
    from workspace_context import targets as TG
    p = WP.Store(_cfg(shell)).get(pid)
    if p is None:
        return False
    disc = TG.discover(shell._entitlements())
    ok, why = WP.access(p, disc)
    t = WP.effective_target(p, disc)
    if not ok or t is None:
        QMessageBox.information(shell, p.get("name", "Perfil"), why or "No está en tu licencia.")
        return False
    d = QFileDialog.getExistingDirectory(shell, f"Carpeta para «{p['name']}»", getattr(shell, "folder", ""))
    if not d:
        return False
    import session_presets as SP
    pre = (p.get("events") or {}).get("preset") or SP.KEEP
    shell.open_folder_in(os.path.normpath(d), t.open, pre, t.session_type, p)
    return True
