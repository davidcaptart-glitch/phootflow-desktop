"""Fase 2 del estilo común en el Shell: menús arriba con Ratón / Lápiz / Táctil, selector de espacio (aprobado
«B · Selector arriba»), pantalla de espacios («C», desde «Ver todos los espacios…») y pestañas de la sesión con el
recorrido. Aparte de app.py para tocarlo lo mínimo: el Shell llama a `install`, `on_switch` y `on_folder`.

Las acciones siguen siendo las del Shell (`switch`, `open_folder`, `open_academy`, `export_current`…): aquí solo
se colocan."""
from __future__ import annotations

import json
import os

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QLabel, QMenu

import shell_bars as SB
import shell_spaces as SS

ENV_ORDER = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt")
ACTIONS_3D = {"render": "render_actions", "forms": "forms_actions", "sculpt": "sculpt_actions"}     # quién llena sus menús


def _pins(shell) -> list[str]:
    try:
        v = json.loads(shell.s.value("ws_pins", "[]") or "[]")
        return [p for p in v if isinstance(p, str)]
    except (TypeError, ValueError):
        return []


def _set_pins(shell, pins: list[str]) -> None:
    shell.s.setValue("ws_pins", json.dumps(pins))


def current_space(shell) -> str:
    env = getattr(shell, "env", "") or ""
    return env[3:] if env.startswith("ws:") else ""


def choose_space(shell, wid: str) -> bool:
    return shell.switch(wid if wid.startswith("ws:") else "ws:" + wid)


def leave_space(shell) -> bool:
    """«Sin espacio»: vuelve al módulo sobre el que trabaja el espacio (o al último módulo)."""
    ws = current_space(shell)
    base = ""
    if ws:
        import workspaces.registry as R
        w = R.get("ws:" + ws)
        base = w.requires[0] if w is not None and w.requires else ""
    ok = shell.switch(base or shell.s.value("last_module", "") or "events")
    if ok and getattr(getattr(shell, "frame_c", None), "on", False):
        shell.frame_c.forget_space()                      # el marco nuevo: vuelve el entorno que había
    return ok


def show_spaces(shell) -> None:
    shell.spaces.show_for(shell._entitlements(), _pins(shell), current_space(shell))
    shell.stack.setCurrentWidget(shell.spaces)
    shell.tabs.show_module("")   # ninguna pestaña activa
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
        _settings_off(shell)


def fill_space_menu(shell, menu) -> None:
    SS.fill_menu(menu, shell._entitlements(), _pins(shell), current_space(shell),
                 lambda wid: choose_space(shell, wid), lambda: leave_space(shell), lambda: show_spaces(shell))
    if getattr(shell, "shortcuts", None) is not None and menu.actions():
        import icons as I
        first = menu.actions()[0]
        a = QAction(I.icon("star", 16), "Guardar esta pantalla como atajo…", menu)
        a.triggered.connect(lambda: shell.shortcuts.new())
        menu.insertAction(first, a)
        menu.insertSeparator(first)


def set_input_mode(shell, mode: str) -> None:
    """Lo elegido en la barra: «auto» (lo detectado manda) o un modo fijo."""
    shell.s.setValue("input_mode", mode)
    auto = getattr(shell, "input_auto", None)
    if auto is not None:
        auto.enabled = mode == SB.AUTO
    _apply_input(shell, auto.active if mode == SB.AUTO and auto is not None else
                 ("mouse" if mode == SB.AUTO else mode))


def _apply_input(shell, eff: str) -> None:
    """Pone el modo efectivo (mouse/pen/touch): hoja de estilo, Events y lo marcado en la barra."""
    SB.apply_input_mode(eff, shell._base_qss)
    if hasattr(shell, "events"):
        import events_layout as EVL
        EVL.set_input_mode(shell.events, eff)
    if hasattr(shell, "menus"):
        shell.menus.input.set_active(eff)
    if getattr(shell, "history_host", None) is not None:
        shell.history_host.bar.set_input(eff)


def _detected(shell, eff: str) -> None:
    if (shell.s.value("input_mode", SB.AUTO) or SB.AUTO) == SB.AUTO:
        _apply_input(shell, eff)


def _view(shell):
    return shell.stack.currentWidget()


def _call(shell, name: str):
    """Llama a `name` en la vista que se ve (deshacer, rehacer…) si la tiene."""
    def run():
        fn = getattr(_view(shell), name, None)
        if callable(fn):
            fn()
    return run


def _events_photo(shell, fn):
    """Acción de Foto sobre la foto elegida en Events (si no se está en Events, va a Events)."""
    def run():
        if shell.env != "events" and not shell.switch("events"):
            return
        fn(shell.events)
    return run


def _fill_photo_extras(shell, menu) -> None:
    """Lo de cada foto que la maqueta de Events no pone a la vista: exposición, look, B/N, LUT, antes/después y
    qué fotos se ven. Se rehace al abrir el menú (con los valores de la foto elegida)."""
    for a in list(menu.actions()):
        if a.property("pf_extra"):
            menu.removeAction(a)
            a.deleteLater()
    env = getattr(shell, "env", "events")
    for a in menu.actions():
        if a.property("pf_events"):
            a.setVisible(env == "events")
    if env == "studio" and hasattr(getattr(shell, "studio", None), "st_panel"):
        import studio_layout as SL
        for a in SL.fill_photo_menu(shell.studio, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env == "edits" and hasattr(getattr(shell, "edits", None), "ed_right"):
        import edits_layout as EDL
        for a in EDL.fill_photo_menu(shell.edits, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env == "vector" and hasattr(getattr(shell, "vector", None), "vx_card"):
        import vector_layout as VXL
        for a in VXL.fill_photo_menu(shell.vector, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env == "graphics" and hasattr(getattr(shell, "graphics", None), "gl_left"):
        import graphics_layout as GRL
        for a in GRL.fill_photo_menu(shell.graphics, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env == "flow" and hasattr(getattr(shell, "flow", None), "fl_right"):
        import flow_layout as FLL
        for a in FLL.fill_photo_menu(shell.flow, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env == "fashion" and getattr(getattr(shell, "fashion", None), "fa_ctx", None) is not None:
        import fashion_layout as FAL
        for a in FAL.fill_photo_menu(shell.fashion, menu, shell):
            a.setProperty("pf_extra", True)
        return
    if env in ACTIONS_3D:
        import importlib
        for a in importlib.import_module(ACTIONS_3D[env]).fill_photo_menu(getattr(shell, env), menu, shell):
            a.setProperty("pf_extra", True)
        return
    m = getattr(shell, "events", None)
    if m is None or not hasattr(m, "p_bw") or env != "events":
        return

    def add(act):
        act.setProperty("pf_extra", True)
        return act

    def combo_menu(title, combo):
        sub = QMenu(title, menu)
        for i in range(combo.count()):
            a = sub.addAction(combo.itemText(i), lambda i=i: _events_photo(shell, lambda mm: combo.setCurrentIndex(i))())
            a.setCheckable(True)
            a.setChecked(i == combo.currentIndex())
        sub.setEnabled(m.cur is not None)
        add(menu.addMenu(sub))

    def step(spin, d):
        return lambda: _events_photo(shell, lambda mm: spin.setValue(spin.value() + d))()

    ev = QMenu("Exposición de esta foto", menu)
    ev.addAction("+0,1 EV", step(m.p_ev, 0.1))
    ev.addAction("−0,1 EV", step(m.p_ev, -0.1))
    ev.addAction("+0,5 EV", step(m.p_ev, 0.5))
    ev.addAction("−0,5 EV", step(m.p_ev, -0.5))
    ev.setEnabled(m.cur is not None)
    add(menu.addMenu(ev))
    combo_menu("Look de esta foto", m.p_look)
    combo_menu("Blanco y negro de esta foto", m.p_bw)
    lut = QMenu("Intensidad del LUT en esta foto", menu)
    for v in (0, 25, 50, 75, 100):
        a = lut.addAction(f"{v} %", lambda v=v: _events_photo(shell, lambda mm: m.p_lut.setValue(v))())
        a.setCheckable(True)
        a.setChecked(m.p_lut.value() == v)
    lut.setEnabled(m.cur is not None and m.p_lut.isEnabled())
    add(menu.addMenu(lut))
    add(menu.addSeparator())
    cmp_ = add(menu.addAction("Antes / después  (Y)", _events_photo(
        shell, lambda mm: mm.set_compare("off" if mm.preview.cmp.active else "split"))))
    cmp_.setCheckable(True)
    cmp_.setChecked(bool(m.preview.cmp.active))
    fav = add(menu.addAction("Favorita ★  (F)", _events_photo(shell, lambda mm: mm.cur and mm.set_fav(not mm.cur.fav))))
    fav.setEnabled(m.cur is not None)
    add(menu.addSeparator())
    show = QMenu("Mostrar", menu)
    for key, b in m.seg_btn.items():
        a = show.addAction(b.text(), lambda k=key: _events_photo(shell, lambda mm: (mm.seg_btn[k].setChecked(True),
                                                                                       mm.set_filter(k)))())
        a.setCheckable(True)
        a.setChecked(b.isChecked())
    add(menu.addMenu(show))


def _fill_window_extras(shell, menu) -> None:
    """Ventana: los paneles que cada módulo deja guardados fuera de la vista (Studio: presets e historial, tira)."""
    for a in list(menu.actions()):
        if a.property("pf_extra"):
            menu.removeAction(a)
            a.deleteLater()
    if getattr(shell, "detach", None) is not None:   # Pantallas: ventanas sueltas (shell_detach)
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        shell.detach.fill_menu(menu, tag=True)
    if getattr(shell, "env", "") == "studio" and hasattr(getattr(shell, "studio", None), "st_panel"):
        import studio_layout as SL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in SL.fill_window_menu(shell.studio, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") == "edits" and hasattr(getattr(shell, "edits", None), "ed_right"):
        import edits_layout as EDL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in EDL.fill_window_menu(shell.edits, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") == "vector" and hasattr(getattr(shell, "vector", None), "vx_card"):
        import vector_layout as VXL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in VXL.fill_window_menu(shell.vector, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") == "graphics" and hasattr(getattr(shell, "graphics", None), "gl_left"):
        import graphics_layout as GRL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in GRL.fill_window_menu(shell.graphics, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") == "flow" and hasattr(getattr(shell, "flow", None), "fl_right"):
        import flow_layout as FLL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in FLL.fill_window_menu(shell.flow, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") == "fashion" and getattr(getattr(shell, "fashion", None), "fa_ctx", None) is not None:
        import fashion_layout as FAL
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in FAL.fill_window_menu(shell.fashion, menu):
            a.setProperty("pf_extra", True)
    if getattr(shell, "env", "") in ACTIONS_3D:
        import importlib
        sep = menu.addSeparator()
        sep.setProperty("pf_extra", True)
        for a in importlib.import_module(ACTIONS_3D[shell.env]).fill_window_menu(getattr(shell, shell.env), menu):
            a.setProperty("pf_extra", True)


def show_library(shell, ref=None) -> bool:
    """Library como pantalla del Shell (propuesta C aprobada): sustituye la zona de trabajo, con su pestaña
    «Library · <entidad>» y el botón del carril marcado. Se crea la primera vez; False si no se puede."""
    scr = library_screen(shell)
    if scr is None:
        return False
    shell.stack.setCurrentWidget(scr)
    if ref is not None:
        scr.show_entity(ref)
    if hasattr(shell, "env_group"):   # ningún módulo marcado mientras se ve Library
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(True)
        _settings_off(shell)
    _library_tab(shell, getattr(scr, "pf_tab_title", "") or "Library")
    return True


def library_screen(shell):
    """La única pantalla de Library del Shell (`shell.library_screen`), creada la primera vez; None si no se puede.
    Vive en `shell.stack` o en un panel de la vista Dividida/Cuatro (`shell_panes`), nunca en dos sitios."""
    scr = getattr(shell, "library_screen", None)
    if scr is None:
        try:
            import library_ui as LU
            scr = LU.LibraryScreen(LU._cfg_dir(shell), shell)
        except Exception:
            return None
        shell.library_screen = scr
        shell.stack.addWidget(scr)
        scr.titleChanged.connect(lambda t: _library_tab(shell, t))
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(scr.shutdown)   # para el hilo de miniaturas y cierra el catálogo
    return scr


def _library_tab(shell, title: str) -> None:
    scr = getattr(shell, "library_screen", None)
    if scr is not None:
        scr.pf_tab_title = title
    panes = getattr(shell, "panes", None)
    if panes is not None and scr is not None and panes.host.holds(scr):
        panes.host.refresh()                        # en un panel: su cabecera dice la entidad
    shown = scr is not None and (shell.stack.currentWidget() is scr or
                                 (panes is not None and panes.host.holds(scr) and
                                  panes.host.active_env() == "library"))
    if not shown or not hasattr(shell, "tabs"):
        return
    import icons as I
    shell.tabs.show_screen("library", title or "Library", I.icon("library", 18).pixmap(18, 18))


# ------------------------------------------------------------------ Ajustes (propuesta B: pantalla en el Shell)
def show_settings(shell, section: str | None = None, key: str | None = None) -> bool:
    """Ajustes de PhootFlow como pantalla del Shell: sustituye la zona de trabajo, con su pestaña «Ajustes · <sección>»
    y el botón del carril marcado. Con `key`, va a la sección de ese ajuste y lo resalta (`settings_link`). Se crea la
    primera vez; False si no se puede."""
    scr = getattr(shell, "settings_screen", None)
    if scr is None:
        try:
            import app_settings_ui as ASU
            import library_ui as LU
            scr = ASU.SettingsScreen(LU._cfg_dir(shell), shell)
        except Exception:
            import traceback
            traceback.print_exc()
            return False
        shell.settings_screen = scr
        shell.stack.addWidget(scr)
        scr.titleChanged.connect(lambda t: _settings_tab(shell, t))
    shell.stack.setCurrentWidget(scr)
    if section:
        scr.show_section(section)
    elif scr.current:
        scr.show_section(scr.current)    # vuelve a leer lo que pudo cambiar fuera (Drive, licencia, modelos…)
    if hasattr(shell, "env_group"):   # ningún módulo marcado mientras se ven los Ajustes
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
        if hasattr(shell.rail, "set_settings_active"):
            shell.rail.set_settings_active(True)
    if key:
        scr.highlight(key)
    _settings_tab(shell, scr.title())
    return True


def _settings_tab(shell, title: str) -> None:
    scr = getattr(shell, "settings_screen", None)
    if scr is None or shell.stack.currentWidget() is not scr or not hasattr(shell, "tabs"):
        return
    import app_settings_ui as ASU
    shell.tabs.show_screen("settings", title or "Ajustes", ASU.svg_pixmap("gear", 16, "#FF6BB0"))


# ------------------------------------------------------------------ Enlaces compartidos (Compartir: pantalla B)
def show_links(shell) -> bool:
    """«Enlaces compartidos»: todo lo compartido desde PhootFlow, como pantalla del Shell (pestaña propia, ningún
    módulo marcado). La abren el aviso de caducidad, Ctrl+K, la ventana de compartir y la ficha de sesión de
    Library. False si no se puede crear."""
    scr = getattr(shell, "links_screen", None)
    if scr is None:
        try:
            import library_ui as LU
            import share_ui as SHU
            scr = SHU.LinksScreen(LU._cfg_dir(shell), shell)
        except Exception:
            import traceback
            traceback.print_exc()
            return False
        shell.links_screen = scr
        shell.stack.addWidget(scr)
    else:
        scr.refresh()
    shell.stack.setCurrentWidget(scr)
    if hasattr(shell, "env_group"):
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
        _settings_off(shell)
    if hasattr(shell, "tabs"):
        import share_ui as SHU
        shell.tabs.show_screen("links", scr.title(), SHU.icon("link", 16, "#FF6BB0"))
    return True


# ------------------------------------------------------------------ «¿Qué hace cada módulo?» (aprobada: A + encendido)
def show_modules(shell, module: str | None = None, page: str | None = None) -> bool:
    """«¿Qué hace cada módulo?» como pantalla del Shell (pestaña propia, ningún módulo marcado). `module` = su ficha;
    `page` = «all», «diff» o «which». La abren la bienvenida, Ayuda y Ctrl+K. False si no se puede crear."""
    scr = getattr(shell, "modules_screen", None)
    if scr is None:
        try:
            import modules_help_ui as MHU
            scr = MHU.ModulesScreen(lambda m: _open_module(shell, m), lambda tid: _open_tutorial(shell, tid),
                                    lambda: shell._entitlements() if hasattr(shell, "_entitlements") else None)
        except Exception:
            import traceback
            traceback.print_exc()
            return False
        shell.modules_screen = scr
        shell.stack.addWidget(scr)
        scr.titleChanged.connect(lambda t: _modules_tab(shell, t))
    else:
        scr.refresh()
    shell.stack.setCurrentWidget(scr)
    if module:
        scr.show_card(module)
    elif page:
        scr.show_page(page)
    if hasattr(shell, "env_group"):
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
        _settings_off(shell)
    _modules_tab(shell, scr.tab_title())
    return True


def _modules_tab(shell, title: str) -> None:
    scr = getattr(shell, "modules_screen", None)
    if scr is None or shell.stack.currentWidget() is not scr or not hasattr(shell, "tabs"):
        return
    import icons as I
    import theme as T
    shell.tabs.show_screen("modules", title, I.pixmap("info", 16, T.ACCENT_HOVER))


def _open_module(shell, module: str) -> bool:
    """«Abrir» de una ficha: por la puerta de siempre (`Shell.switch`, que dice lo que la licencia no da)."""
    if module == "library":
        open_library(shell)
        return True
    return bool(shell.switch(module))


def _open_tutorial(shell, tid: str) -> None:
    win = shell.open_academy() if hasattr(shell, "open_academy") else None
    if win is not None and hasattr(win, "open_tutorial"):
        win.open_tutorial(tid)


def _settings_off(shell) -> None:
    if hasattr(shell, "rail") and hasattr(shell.rail, "set_settings_active"):
        shell.rail.set_settings_active(False)


def _install_settings(shell) -> None:
    """Botón Ajustes del carril, Ctrl+, y lo que se muda del ⚙ de Events (sus tarjetas se quitan de la hoja)."""
    import app_settings_ui as ASU
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence, QShortcut
    rail = getattr(shell, "rail", None)
    if rail is not None and hasattr(rail, "settings"):
        rail.set_settings_icons(ASU.gear_icon(20, ASU.T.ICON), ASU.gear_icon(20, ASU.PINK_SOFT))
        rail.settings.connect(lambda: show_settings(shell))
    sc = QShortcut(QKeySequence("Ctrl+,"), shell)
    sc.setContext(Qt.ApplicationShortcut)
    sc.activated.connect(lambda: show_settings(shell))
    shell._settings_shortcut = sc
    # «Llevar a Ajustes» desde cualquier módulo, Ctrl+K y Academy
    import settings_link as SL
    import weakref
    ref = weakref.ref(shell)
    SL.set_opener(lambda sec, key: bool(ref()) and show_settings(ref(), sec, key))
    SL.set_links_opener(lambda: bool(ref()) and show_links(ref()))
    SL.set_space_opener(lambda ws: bool(ref()) and ref().switch("ws:" + ws))
    import modules_help as MH
    MH.set_opener(lambda m, page: bool(ref()) and show_modules(ref(), m, page))
    try:
        from actions import bind as AB, registry as R, settings as RS
        R.load_builtin()
        h = {"shell.settings.open": lambda: SL.open_settings(), "shell.links.open": lambda: SL.open_links(),
             "shell.modules.open": lambda: show_modules(shell)}
        h.update({"shell.settings." + k: (lambda k=k: SL.open_settings(k)) for k, _t, _w in RS.SECTIONS})
        AB.bind(R.SHELL, h)
    except Exception:
        import traceback
        traceback.print_exc()
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, lambda: (_strip_events(shell), _add_notice_bar(shell), _install_panes(shell)))
    QTimer.singleShot(4000, lambda: _check_notices(shell))


def _install_panes(shell) -> None:
    """Vistas Una / Dividida / Cuatro y «Exportar lo que ves» (shell_panes), con la zona de trabajo ya creada."""
    if getattr(shell, "panes", None) is not None or not hasattr(shell, "stack"):
        return
    try:
        import shell_panes as SP
        SP.install(shell)
        import shell_detach as SD   # ventanas sueltas (aprobada «Varias pantallas · A»)
        SD.install(shell)
    except Exception:
        import traceback
        traceback.print_exc()


def _add_notice_bar(shell) -> None:
    """Barra de avisos que piden actuar (historial lleno, enlaces que caducan, licencia) encima de la zona de trabajo."""
    if getattr(shell, "notice_bar", None) is not None or not hasattr(shell, "stack"):
        return
    try:
        import settings_link as SL
        zone = shell.stack                       # la zona de trabajo, o la caja con el panel de Colaboración
        if zone.parentWidget() is not None and zone.parentWidget().objectName() == "cbDock":
            zone = zone.parentWidget()
        lay = zone.parentWidget().layout()
        bar = SL.NoticeBar(shell.s)
        lay.insertWidget(lay.indexOf(zone), bar)
        shell.notice_bar = bar
        SL.set_notice_sink(bar.push)
    except Exception:
        shell.notice_bar = None


def _check_notices(shell) -> None:
    bar = getattr(shell, "notice_bar", None)
    if bar is None:
        return
    try:
        import library_ui as LU
        import settings_link as SL
        bar.show_notices(SL.notices(LU._cfg_dir(shell)))
    except Exception:
        pass


def _strip_events(shell) -> None:
    if getattr(shell, "events", None) is not None:
        import app_settings_events as ASE
        ASE.strip_sheet(shell.events, lambda sec, key=None: show_settings(shell, sec, key))


def _tab_activated(shell, key: str) -> None:
    fn = (getattr(shell, "tab_handlers", None) or {}).get(key)   # pestañas que pone un módulo (Fashion › Colecciones)
    if fn is not None:
        fn()
    elif key == "library":
        open_library(shell)
    elif key == "settings":
        show_settings(shell)
    elif key == "links":
        show_links(shell)
    elif key == "modules":
        show_modules(shell)
    elif key == "welcome":   # la bienvenida (shell_welcome_host)
        import shell_welcome_host as SWH
        SWH.show(shell)
    else:
        shell.switch(key)


def open_library(shell) -> None:
    """Botón Library del carril: la pantalla de Library en el Shell. Si alguien registró `shell.library_opener`
    (una función que recibe el Shell), manda ella; si la pantalla no se puede crear, la ventana de `library_ui`;
    y si no hay Library, lo dice en vez de no hacer nada."""
    fn = getattr(shell, "library_opener", None)
    if fn is None and show_library(shell):
        return
    if fn is None:
        try:
            import library_ui
            fn = getattr(library_ui, "open_library", None)
        except ImportError:
            fn = None
    if fn is not None:
        fn(shell)
        return
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.information(shell, "Library", "No se ha podido abrir Library. Tus archivos siguen en su sitio: "
                            "cierra PhootFlow, vuelve a abrirlo y prueba otra vez.")


def _menus(shell, mb) -> None:
    """Archivo · Editar · Sesión · Foto · Ver · Espacios · Ventana · Ayuda, como en las maquetas aprobadas."""
    f = mb.addMenu("Archivo")
    f.addAction("Abrir carpeta…  (Ctrl+O)", shell.open_folder)  # la tecla ya es un QShortcut del Shell
    f.addAction("Guardar el trabajo", lambda: shell.events.save_now())
    f.addSeparator()
    f.addAction("Exportar lo que ves…", lambda: shell.panes.export() if getattr(shell, "panes", None)
                else shell.export_current())
    f.addAction("Compartir…", lambda: __import__("module_share_ui").share_current(shell))   # C6, D-256
    f.addSeparator()
    f.addAction("Salir", shell.close)
    e = mb.addMenu("Editar")
    e.addAction("Deshacer", _call(shell, "undo"))
    e.addAction("Rehacer", _call(shell, "redo"))
    e.addSeparator()
    e.addAction("Buscar una acción…  (Ctrl+K)", shell.command_palette)
    e.addSeparator()
    e.addAction("Ajustes de PhootFlow…  (Ctrl+,)", lambda: show_settings(shell))
    shell._session_menu = mb.addMenu("Sesión")   # pasos de Events y, detrás, lo del antiguo ⚙ (place_header)
    se = shell._session_menu
    se.addAction("Analizar la sesión", _events_photo(shell, lambda m: m.b_an.click()))
    se.addAction("Revisar las fotos…", _events_photo(shell, lambda m: m.b_rev.click()))
    se.addAction("Entrégame 120…", _events_photo(shell, lambda m: __import__("events_pick_ui").open_pick(m)))
    se.addAction("Adelanto…", _events_photo(shell, lambda m: __import__("events_layout").open_adelanto(m)))
    se.addAction("Exportar la sesión  (Ctrl+E)", _events_photo(shell, lambda m: m.b_ex.click()))
    se.addAction("Procesar todo sin parar", _events_photo(shell, lambda m: m.b_auto.click()))
    se.addAction("Ver el progreso", _events_photo(shell, lambda m: m.show_progress()))
    se.addAction("Cancelar lo que está haciendo", _events_photo(shell, lambda m: m.do_cancel()))
    se.addSeparator()
    se.addAction("¿Cómo editar esta sesión?  (Ctrl+Mayús+E)", _events_photo(shell, lambda m: m.open_setup()))
    se.addAction("Abrir la carpeta de salida", _events_photo(shell, lambda m: m.b_open.click()))
    se.addSeparator()
    ph = mb.addMenu("Foto")
    ph.addAction("Conservar", _events_photo(shell, lambda m: m.set_keep(True)))
    ph.addAction("Descartar", _events_photo(shell, lambda m: m.set_keep(False)))
    ph.addSeparator()
    ph.addAction("Revisar las fotos…", _events_photo(shell, lambda m: m.open_review()))
    ph.addAction("Retocar en Studio", _events_photo(shell, lambda m: m.cur and m.request_studio.emit(m.cur)))
    ph.addAction("Retocar en Edits", _events_photo(shell, lambda m: m.cur and m.request_edits.emit(m.cur)))
    ph.addSeparator()
    for a in ph.actions():
        a.setProperty("pf_events", True)   # lo de Events: en otro módulo el menú Foto es el suyo
    ph.aboutToShow.connect(lambda: _fill_photo_extras(shell, ph))
    v = mb.addMenu("Ver")
    for env in ENV_ORDER:
        v.addAction(QIcon(SB.BI.pixmap(env, 16)), SB.NAMES[env], lambda e=env: shell.switch(e))
    sp = mb.addMenu("Espacios")
    sp.aboutToShow.connect(lambda: fill_space_menu(shell, sp))
    w = mb.addMenu("Ventana")
    w.aboutToShow.connect(lambda: _fill_window_extras(shell, w))
    full = w.addAction("Pantalla completa")
    full.setCheckable(True)
    full.toggled.connect(lambda on: shell.showFullScreen() if on else shell.showNormal())
    w.addSeparator()
    for key, text in (("one", "Vista: Una"), ("split", "Vista: Dividida"), ("four", "Vista: Cuatro")):
        w.addAction(text, lambda k=key: shell.panes.set_mode(k) if getattr(shell, "panes", None) else None)
    h = mb.addMenu("Ayuda")
    h.addAction("¿Qué hace cada módulo?", lambda: show_modules(shell))
    h.addAction("PhootFlow Academy", shell.open_academy)
    shell._help_menu = h


COMING_TIPS: dict[str, str] = {}      # módulo de brand_icons.COMING → su frase


def _coming_modules(shell) -> None:
    """Lo que aún no está (`brand_icons.COMING`), en el carril, en gris y «Próximamente»: el clic enseña su tarjeta y no entra. No es un
    módulo disponible (ni el grupo de botones, ni Ctrl+Tab, ni la pantalla al abrir)."""
    rail = getattr(shell, "rail", None)
    if rail is None or not hasattr(rail, "add_coming") or getattr(rail, "coming_buttons", None):
        return
    import brand_icons as BI
    import settings_link as SL
    import shell_rail as SR
    for key in BI.COMING:
        rail.add_coming(key, key.title(), SL.tr(COMING_TIPS.get(key, "")))

    def show(key: str) -> None:
        shell._coming_card = SR.ComingCard(key, shell)
        shell._coming_card.show_by(rail.coming_buttons[key])
    rail.coming.connect(show)
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, lambda: _rail_help(shell))


def _rail_help(shell) -> None:
    """Ayuda del carril al pasar el ratón o con el teclado (shell_rail_help); «Qué hace ›» y F1 = su ficha."""
    rail = getattr(shell, "rail", None)
    if rail is None:
        return
    try:
        import shell_rail_help as RH
        RH.install(rail, lambda m: show_modules(shell, m),
                   lambda: shell._entitlements() if hasattr(shell, "_entitlements") else None)
    except Exception:
        import traceback
        traceback.print_exc()


def install(shell, v) -> None:
    """Pone la fila de menús y las pestañas encima del contenido (`v` = la columna del Shell)."""
    import qt_gc                              # la basura de Python, solo en el hilo de la ventana (0xC0000005)
    qt_gc.install()
    shell._base_qss = QApplication.instance().styleSheet() if QApplication.instance() else ""
    mode = shell.s.value("input_mode", SB.AUTO) or SB.AUTO
    shell.menus = SB.MenuStrip(mode)
    _menus(shell, shell.menus.menubar)
    shell.menus.input.changed.connect(lambda m: set_input_mode(shell, m))
    import input_auto as IA   # «A»: ratón, lápiz o dedo según lo que se use (filtro de toda la aplicación)
    shell.input_auto = IA.AutoInput("mouse", shell)
    shell.input_auto.enabled = mode == SB.AUTO
    shell.input_auto.detected.connect(lambda m: _detected(shell, m))
    if QApplication.instance() is not None:
        QApplication.instance().installEventFilter(shell.input_auto)
    _coming_modules(shell)
    shell.tabs = SB.SessionTabs()
    shell.tabs.session_clicked.connect(shell.open_folder)
    shell.tabs.activated.connect(lambda k: _tab_activated(shell, k))
    v.insertWidget(0, shell.menus)
    v.insertWidget(1, shell.tabs)
    try:   # acciones library.* en Ctrl+K desde el arranque, sin abrir antes Library
        import library_actions as LA
        LA.attach(shell)
    except Exception:
        pass
    try:   # fotos de un escaneo privado que un corte de luz dejara sin cifrar en la carpeta temporal
        from scan import store as SCS
        SCS.sweep()
    except Exception:
        pass
    try:   # shell.open_in.*, shell.send.* y shell.back (enlace entre módulos) en Ctrl+K y para Academy
        import shell_open_actions as SOA
        SOA.attach(shell)
    except Exception:
        pass
    try:   # Ajustes de PhootFlow (propuesta B): carril, Ctrl+, y lo que se muda del ⚙ de Events
        _install_settings(shell)
    except Exception:
        import traceback
        traceback.print_exc()
    try:   # HISTORIAL por acciones: un Tracker por entorno escucha las acciones (history/, CO-29…CO-36)
        import history_shell as HSH
        import library_ui as LU
        HSH.start(LU._cfg_dir(shell))
        import history_ui as HU    # tira «Historial ▴» (maqueta C) en la barra de abajo de la columna
        HU.install(shell, v, LU._cfg_dir(shell))
    except Exception:
        import traceback
        traceback.print_exc()
    try:   # COLLABORATION: quita en un hilo los enlaces de Drive caducados (nunca bloquea ni lanza); y cada hora, para que
        # un enlace que caduca con PhootFlow abierto días, o un «pendiente de quitar», no siga abriéndose hasta reiniciar
        from PySide6.QtCore import QTimer
        _expiry = __import__("collab.transport.drive", fromlist=["x"]).enforce_in_background
        _expiry()
        shell._expiry_timer = QTimer(shell)
        shell._expiry_timer.setInterval(EXPIRY_EVERY_MS)
        shell._expiry_timer.timeout.connect(lambda: _expiry())
        shell._expiry_timer.start()
    except Exception:
        pass
    try:   # carpetas temporales que dejó un PhootFlow que se cayó hace más de un día: solo las suyas (`temporales`)
        import temporales
        temporales.limpiar_aparte()
    except Exception:
        pass
    try:   # una foto que pasa a «no» y sigue en enlaces abiertos: se avisa con «Quitarla de los enlaces» (nunca sola)
        import exposure_ui as EXU
        import library_ui as LU
        EXU.install(shell, LU._cfg_dir(shell))
    except Exception:
        pass
    try:   # las letras de las plantillas, para todos los módulos y sin frenar el arranque
        import graphics_fonts
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, graphics_fonts.load)
        QTimer.singleShot(2500, graphics_fonts.mine)
    except Exception:
        pass
    try:   # STORAGE (modo híbrido): retoma en un hilo lo que quedó en la cola; sin modo híbrido no hace nada
        _start_storage(shell)
    except Exception:
        pass


EXPIRY_EVERY_MS = 60 * 60 * 1000        # caducidad y «pendiente de quitar» de los enlaces, con el programa abierto


def _start_storage(shell) -> None:
    """La cola de subida del modo híbrido (`storage.hooks`): hasta importarla va en un hilo, para no frenar el
    arranque; al cerrar se para solo si se llegó a cargar. Nunca lanza."""
    import sys
    import threading
    import library_ui as LU
    cfg = LU._cfg_dir(shell)

    def run():
        try:
            import storage.hooks as SH
            SH.start_in_background(cfg)
        except Exception:
            pass

    def stop():
        sh = sys.modules.get("storage.hooks")
        if sh is not None:
            sh.stop()
    threading.Thread(target=run, name="phootflow-storage-start", daemon=True).start()
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(stop)


def place_header(shell, head, b_cmd, b_menu) -> None:
    """La cabecera antigua se retira, como en las maquetas: el selector de espacio va arriba a la derecha y lo que
    había en ⚙ pasa a los menús (licencia, actualizaciones y versión a Ayuda; el resto a Sesión). La lupa es
    Editar › Buscar una acción (Ctrl+K)."""
    try:   # Manual · Híbrido · IA, a la izquierda de Espacio (aprobado por David: en la barra de menús)
        import ai_mode_ui as AMU
        AMU.install(shell)
    except Exception:
        import traceback
        traceback.print_exc()
    try:   # agentes externos (A2, D-225): apagado salvo en Ajustes › IA y modelos; la píldora solo con algo conectado
        import library_ui as LU
        from ai_system import bridge_ui as BU
        BU.install(shell, LU._cfg_dir(shell))
    except Exception:
        import traceback
        traceback.print_exc()
    try:   # la tablet como pantalla y lápiz (D-416): apagada hasta elegir cable o wifi
        import tablet_ui
        tablet_ui.install(shell)
    except Exception:
        import traceback
        traceback.print_exc()
    lbl = QLabel("Espacio")
    lbl.setStyleSheet("color: #8A90A2; font-size: 11.5px;")
    shell.menus.add_right(lbl)
    shell.menus.add_right(shell.ws_btn)
    shell.ws_label = lbl
    try:   # el usuario a la vista (D-448): el último de la fila, con su licencia, su nube y sus copias
        import library_ui as LU
        import usuario_ui
        usuario_ui.install(shell, LU._cfg_dir(shell))
    except Exception:
        import traceback
        traceback.print_exc()
    help_words = ("Licencia", "Buscar actualizaciones", "PhootFlow ")
    for act in b_menu.menu().actions():
        if act.isSeparator():
            shell._session_menu.addSeparator()
        elif any(act.text().startswith(wd) for wd in help_words):
            shell._help_menu.addAction(act)
        else:
            shell._session_menu.addAction(act)
    b_cmd.hide()
    b_menu.hide()
    head.hide()


def add_spaces_screen(shell) -> None:
    shell.stack.setProperty(SB.STACK, True)
    shell.stack.currentChanged.connect(lambda _i: SB.spread(shell))       # en Lápiz y Táctil, el módulo al que se llega toma su tamaño
    if shell.menus.input.mode in ("pen", "touch"):                        # fijo desde la última vez; en automático se empieza con ratón
        _apply_input(shell, shell.menus.input.mode)
    shell.spaces = SS.SpacesScreen()
    shell.spaces.chosen.connect(lambda wid: choose_space(shell, wid))
    shell.spaces.pins_changed.connect(lambda p: _set_pins(shell, p))
    shell.stack.addWidget(shell.spaces)
    for env in ("forms", "sculpt"):       # la pestaña coge el nombre al abrir el documento, no solo al entrar
        view = made(shell, env)
        if view is not None:
            view_built(shell, env, view)
    try:   # el marco nuevo, dirección C (D-493): apagado de fábrica (shell_frame.KEY); aquí ya existe la zona de trabajo
        import shell_frame as SFR
        SFR.install(shell)
    except Exception:
        import traceback
        traceback.print_exc()


def made(shell, env: str):
    """La vista del módulo si ya existe; nunca la crea (las de algunos módulos se crean al entrar)."""
    fn = getattr(shell, "made", None)
    return fn(env) if callable(fn) else getattr(shell, env, None)


def view_built(shell, env: str, view) -> None:
    """Una vista recién creada (al arrancar o al entrar la primera vez en su módulo): lo que necesita del Shell."""
    if env in ("forms", "sculpt") and hasattr(view, "docChanged"):
        view.docChanged.connect(lambda env=env: shell.tabs.set_title(env, _doc_title(shell, env)))
    if env in ("video", "motion", "music", "podcast", "broadcast"):
        view.renamed.connect(lambda: shell.tabs.set_title(env, _doc_title(shell, env)))
    if getattr(view, "refs", None) is not None:      # el panel de Referencias, al tablero de esta sesión
        try:
            import references_hook as RH
            RH.sync(view, getattr(view, "refs_folder", None))
        except Exception:
            pass


def on_switch(shell, env: str, ws) -> None:
    """Tras entrar: pestaña del módulo (o ninguna en un espacio) y el selector con el espacio."""
    import shell_fit   # el ancho mínimo de la zona de trabajo = el del módulo que se ve
    shell_fit.watch(shell)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
        _settings_off(shell)
    if ws is None:
        shell.tabs.show_module(env, _doc_title(shell, env))
        shell.s.setValue("last_module", env)
        shell.ws_btn.setText("  Ninguno")
        shell.ws_btn.setIcon(QIcon())
    else:
        shell.tabs.show_module("")
        shell.ws_btn.setText("  " + SS.nice_name(ws))
        shell.ws_btn.setIcon(QIcon(SS.badge(ws, 18)))
    if getattr(shell, "history_host", None) is not None:
        shell.history_host.on_switch(env)
    if ws is None and env == "fashion" and getattr(getattr(shell, "fashion", None), "fa_ctx", None) is not None:
        import fashion_layout as FAL
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: FAL.refresh(shell.fashion))
    _next_steps(shell, env)


def _next_steps(shell, env: str) -> None:
    """«Seguir en ›» desde el módulo o espacio actual (shell_route.next_steps), sin lo que la licencia no abre."""
    import shell_route as SR
    try:
        import workspaces.gate as WG
        ent = shell._entitlements()
        allowed = (lambda k: k == "library" or WG.target_access(k, ent).ok)
    except Exception:
        allowed = None
    keys = SR.next_steps(env, shell.tabs.order, allowed)
    shell.tabs.set_next([(k, _step_name(k)) for k in keys])


def _step_name(key: str) -> str:
    if key == "library":
        return "Library"
    if key.startswith("ws:"):
        import workspaces.registry as R
        w = R.get(key)
        return SS.nice_name(w) if w is not None else key[3:]
    return SB.NAMES.get(key, key)


def on_folder(shell, folder: str) -> None:
    folder = (folder or "").strip()
    if getattr(shell, "_route_folder", None) != folder:   # sesión nueva: su ruta guardada (shell_route.route)
        shell._route_folder = folder
        import shell_route as SR
        cur = shell.tabs.current
        shell.tabs.reset()
        shell.tabs.set_route(SR.route(folder))
        if cur in SB.NAMES:
            shell.tabs.show_module(cur, _doc_title(shell, cur))
        env = getattr(shell, "env", "") or ""
        if env:
            _next_steps(shell, env)
    shell.tabs.set_session(os.path.basename(folder.rstrip("\\/")) if folder else "")
    import references_hook as RH
    RH.sync_all(shell)          # el panel de Referencias de cada módulo, al tablero de esta sesión
    shell.tabs.pill.setToolTip((folder + "\n" if folder else "") + "Elegir otra sesión (Ctrl+O)")


def _doc_title(shell, env: str) -> str:
    """Nombre de lo que tiene abierto el módulo, si se sabe (si no, el del módulo)."""
    view = getattr(shell, env, None)
    try:
        if env == "graphics":
            return (view.d or {}).get("name", "") or ""
        if env in ("vector", "flow", "fashion"):
            doc = getattr(view, "doc", None)    # el nombre del documento: el del archivo de FLOW es un código
            if isinstance(doc, dict) and str(doc.get("name") or "").strip():
                return str(doc["name"]).strip()
            p = getattr(view, "path", "") or ""
            return os.path.splitext(os.path.basename(p))[0] if p else ""
        if env == "render":
            return "" if view.fresh else view.doc["name"]
        if env == "forms":
            view = view.inside.asm if view.inside else view.front                                 # el ensamblaje abierto, o la pieza
            return "" if view.fresh else view.s.doc["name"]
        if env == "sculpt":
            return "" if view.fresh else view.model.doc["name"]
        if env in ("video", "motion", "music", "podcast", "broadcast"):
            import video_shell as VS
            return VS.title(view)
        if env in ("studio", "edits"):
            cur = getattr(view, "cur", None)
            p = getattr(cur, "path", "") if cur is not None else ""
            return os.path.basename(p) if p else ""
    except Exception:
        return ""
    return ""
