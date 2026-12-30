"""Ajustes › Almacenamiento y nube (D-428/D-429, lámina EntradaPhootFlow, panel 15). Lo mismo que el paso 1 de la
entrada, para cambiarlo cuando quieras: dónde trabajas, tu carpeta, tus nubes, qué se copia, el estado de las copias,
recuperar una copia y los conflictos. Solo interruptores que funcionan (`storage.setup`); lo que toca el disco o la
red, en un hilo. La sección la monta `build(screen, page)` desde `app_settings_ui.SettingsScreen._build_storage`.
"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import theme as T
from storage import setup as SU

MODE_CARDS = (("local", "Solo en este equipo", "Nada sale de aquí. Si el disco se rompe, no hay otra copia.", ""),
              ("hybrid", "Híbrido", "Todo se queda en este equipo, y lo que terminas se copia a tu nube.",
               "Recomendado"),
              ("cloud", "En la nube", "Todo sube a tu nube y tus otros equipos ven el mismo trabajo. Liberas sitio "
               "aquí solo cuando aceptas la lista.", ""))

QSS = f"""
QPushButton#stCard {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 8px; text-align: left;
    padding: 12px; color: {T.TEXT}; }}
QPushButton#stCard:hover {{ border-color: {T.MUTED}; }}
QPushButton#stCard:checked {{ border: 2px solid {T.ACCENT}; }}
QLabel#stWarn {{ background: rgba(255, 184, 0, 0.08); border: 1px solid {T.WARN}; border-radius: 8px;
    padding: 10px; color: {T.TEXT}; }}
"""


def _gb(n: int | None) -> str:
    if n is None:
        return "—"
    from textos import coma
    return f"{coma(round(n / (1 << 30), 1))} GB" if n >= (1 << 30) / 10 else f"{max(1, round(n / (1 << 20)))} MB"


class _Bridge(QObject):
    done = Signal(str, object)


class Card(QPushButton):
    def __init__(self, key: str, title: str, desc: str, badge: str):
        super().__init__()
        self.key = key
        self.setObjectName("stCard")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(86)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)       # las tres, igual de altas
        v = self.v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        top = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("ajTitle")
        top.addWidget(t)
        if badge:
            b = QLabel(badge)
            b.setStyleSheet(f"color: white; background: {T.ACCENT_FILL}; border-radius: 4px; padding: 1px 6px;"
                            "font-size: 10px;")
            top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)
        d = QLabel(desc)
        d.setObjectName("ajDesc")
        d.setWordWrap(True)
        v.addWidget(d)
        for w in (t, d):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addStretch(1)

    def resizeEvent(self, e):       # noqa: N802 — un botón no mide lo que lleva dentro: su alto es el del texto con ese ancho
        super().resizeEvent(e)
        self._tall()

    def event(self, e):             # y con la letra del marco nuevo, el suyo
        out = super().event(e)
        if e.type() in (QEvent.LayoutRequest, QEvent.Show) and hasattr(self, "v"):
            self._tall()
        return out

    def _tall(self) -> None:
        z = max(86, self.v.heightForWidth(self.width()) + 4)
        if z != self.minimumHeight():
            self.setMinimumHeight(z)


PERSONAL_DESC = ("CELEBRATION, SPORTS y PORTRAIT, con sus consentimientos firmados, en una carpeta privada de tu "
                 "nube que nunca se comparte. Lo que sirve para reconocer a cada persona se queda siempre aquí.")
PERSONAL_OFF = "Solo en este equipo (y en tu disco externo, si eliges uno). Lo que reconoce a cada persona, siempre aquí."

class Storage(QObject):
    """La sección; `screen` = la pantalla de Ajustes o la entrada (da `cfg`, `_ask`, `_info`). `entry` = el paso 1 de
    la entrada: sin el estado de las copias ni recuperar. `changed()` tras cada cambio."""

    changed = Signal()

    def __init__(self, screen, page, entry: bool = False):
        super().__init__(screen)
        self.s = screen
        self.entry = entry
        self.cfg_dir = screen.cfg
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        page.setStyleSheet(page.styleSheet() + QSS)
        self._build(page)
        self.refresh()

    # ---------------------------------------------------------------- datos
    def conf(self) -> dict:
        import storage.config as SC
        return SC.load(self.cfg_dir)

    def save(self, cfg: dict) -> None:
        import storage.config as SC
        SC.save(self.cfg_dir, cfg)

    def run(self, tag: str, fn) -> None:
        """`fn()` en un hilo; su resultado llega a `_done(tag, …)` en la ventana."""
        def go():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                res = e
            self.bridge.done.emit(tag, res)
        threading.Thread(target=go, name=f"ajustes-almacenamiento-{tag}", daemon=True).start()

    # ---------------------------------------------------------------- montar
    def _build(self, p) -> None:
        import app_settings_ui as U
        g = p.group("Dónde trabajas")
        if not self.entry:
            top = QWidget()
            th = QHBoxLayout(top)
            th.setContentsMargins(0, 0, 0, 0)
            th.addStretch(1)
            self.b_entry = U.button("Repasar la entrada…")
            self.b_entry.clicked.connect(self.review_entry)
            th.addWidget(self.b_entry)
            g.add_widget(top)
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(10)
        self.cards = {}
        for key, title, desc, badge in MODE_CARDS:
            c = Card(key, title, desc, badge)
            c.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            h.addWidget(c, 1)
            self.cards[key] = c
        g.add_widget(box)
        self.warn = QLabel("")
        self.warn.setObjectName("stWarn")
        self.warn.setWordWrap(True)
        g.add_widget(self.warn)

        g = p.group("Tu carpeta de trabajo")
        self.b_folder = U.button("Elegir…")
        self.b_folder.clicked.connect(self.pick_folder)
        self.r_folder = g.add("", "", self.b_folder, key="work_folder")

        g = p.group("Tus nubes")
        self.b_drive = U.button("Conectar Google Drive")
        self.b_drive.clicked.connect(self.drive_button)
        self.r_drive = g.add("Google Drive", "", self.b_drive, key="drive")
        b = U.button("Añadir…")
        b.clicked.connect(self.add_synced)
        self.r_synced = g.add("OneDrive, Dropbox u otra carpeta", "Si ya la tienes instalada, elige su carpeta", b,
                              key="synced")
        self.b_other = U.button("Buscar mi trabajo…")
        self.b_other.clicked.connect(self.other_pc)
        self.r_other = g.add("Ya uso PhootFlow en otro equipo", "Conecta la misma nube y sigue con ese trabajo aquí",
                             self.b_other, key="other_pc")

        g = p.group("Copias de seguridad")
        self.toggles = {}
        rows = (("finished", "Fotos terminadas y lo que exportas", "Se copian solas al terminar"),
                ("projects", "Proyectos y diseños", "Al cerrar cada uno"),
                ("originals", "Originales de la cámara", "Ocupan mucho: te digo antes cuántos GB"))
        self.rows, self.base_desc = {}, {k: d for k, _t, d in rows}
        for key, title, desc in rows:
            t = U.Toggle(False)
            t.clicked.connect(lambda on, k=key: self.set_backup(k, on))
            self.toggles[key] = t
            self.rows[key] = g.add(title, desc, t, key=f"backup_{key}")
        self.t_personal = U.Toggle(True)
        self.t_personal.clicked.connect(self.set_personal)
        self.rows["personal"] = g.add(
            "Proyectos con datos de personas", PERSONAL_DESC, self.t_personal, key="backup_personal")
        self.b_disk = U.button("Elegir disco…")
        self.b_disk.clicked.connect(self.pick_disk)
        self.rows["disk"] = g.add("También en un disco externo", "Se copia cuando lo enchufas", self.b_disk,
                                  key="backup_disk")

        if self.entry:
            return
        g = p.group("Estado de las copias")
        self.b_restore = U.button("Recuperar una copia…")
        self.b_restore.clicked.connect(self.restore_dialog)
        self.r_state = g.add("Copiado", "", self.b_restore, key="backup_state")
        self.b_scans = U.button("Comprobar mi nube")
        self.b_scans.clicked.connect(self.check_scans)
        self.r_scans = g.add("Escaneos de personas", SCANS_DESC, self.b_scans, key="backup_scans")
        self.b_conf = U.button("Ver en Library")
        self.b_conf.clicked.connect(self.open_conflicts)
        self.r_conf = g.add("Conflictos", "", self.b_conf, key="conflicts")

    # ---------------------------------------------------------------- refrescar
    def refresh(self) -> None:
        cfg = self.conf()
        m = SU.mode(cfg)
        for k, c in self.cards.items():
            c.setChecked(k == m)
        w = SU.warnings(cfg)
        self.warn.setText(w[0] if w else "")
        self.warn.setVisible(bool(w))
        folder = SU.work_folder(cfg)
        self.r_folder.title.setText(folder)
        self.r_folder.desc.setText(f"{_gb(SU.free_space(folder))} libres en ese disco. Aquí irán tus trabajos nuevos.")
        self.r_folder.desc.show()
        b = SU.backups(cfg)
        for k, t in self.toggles.items():
            why = SU.can(cfg, k)
            t.setChecked(bool(b[k]))
            t.setEnabled(why is None or b[k])
            t.setToolTip(why or "")
            if k in self.base_desc and not (k == "originals" and why is None):
                extra = "" if why is None else (" · solo aquí" if m == "local" else
                                                 " · se enciende al conectar tu nube")
                self.rows[k].desc.setText(self.base_desc[k] + extra)
        on = SU.personal_cloud(cfg)
        self.t_personal.setChecked(on)
        self.t_personal.setEnabled(bool(b["projects"]))
        self.rows["personal"].desc.setText(PERSONAL_DESC if on else PERSONAL_OFF)
        self._drive_text(cfg)
        self.rows["disk"].desc.setText(self._disk_text(cfg))
        self.rows["disk"].desc.show()
        if not self.entry:
            self.run("state", lambda: self._state_now())
        if not b["originals"]:
            self.run("originals", self._originals_size)

    def _drive_text(self, cfg) -> None:
        try:
            import drive as D
            on = D.Drive(self.cfg_dir).connected()
        except Exception:  # noqa: BLE001
            on = False
        self.r_drive.desc.setText("Conectado · carpeta «PhootFlow» en tu Drive" if on else
                                  "Sin conectar. Se abre tu navegador y entras en Google: PhootFlow no ve tu "
                                  "contraseña, y solo ve la carpeta que crea él")
        self.r_drive.desc.show()
        self.b_drive.setText("Desconectar" if on else "Conectar Google Drive")
        self._drive_on = on

    def _disk_text(self, cfg) -> str:
        from storage import external as EX
        ds = [d for d in EX.disks(cfg) if d.get("folders")]
        if not ds:
            return "Se copia cuando lo enchufas. Elige el disco y qué carpetas copiar"
        d = ds[0]
        n = len(d["folders"])
        return f"«{d.get('label')}» · {n} carpeta{'s' if n != 1 else ''} · se copia cuando lo enchufas"

    def _state_now(self):
        from storage import backup_state as BS
        from storage import status as ST
        st = BS.state(self.cfg_dir)
        try:
            n = len(ST.Storage.for_cfg(self.cfg_dir).queue.conflicts())
        except Exception:  # noqa: BLE001
            n = 0
        return st, n

    def _originals_size(self):
        from library import modules as M
        from storage import originals as ORIG
        return ORIG.estimate(M.known_sessions(self.cfg_dir))

    def _done(self, tag: str, res) -> None:
        if tag == "state" and not isinstance(res, Exception):
            st, n = res
            self.r_state.desc.setText(state_text(st))
            self.r_scans.desc.setText(scans_text(st["scans"]))
            self.b_scans.setEnabled(any(a["kind"] == "cloud" for a in st["accounts"]))
            self.r_state.desc.show()
            self.r_conf.desc.setText("Ninguno" if not n else f"{n} archivo{'s' if n != 1 else ''} con dos versiones "
                                     "distintas: tú eliges cuál se queda, en Library")
            self.r_conf.desc.show()
            self.b_conf.setEnabled(bool(n))
        elif tag == "originals" and not isinstance(res, Exception):
            self._orig = res
            self.rows["originals"].desc.setText(f"Ocupan mucho: {res.text()} en tus sesiones" if res.count else
                                                "Ocupan mucho: te digo antes cuántos GB. Ahora no hay originales en "
                                                "tus sesiones")
            self.rows["originals"].desc.show()
        elif tag == "cloud_est":
            self._cloud_answer(res)
        elif tag == "scans":
            self._scans_answer(res)
        elif tag == "scans_gone":
            from textos import claro
            self.b_scans.setEnabled(True)
            self.s._info("Escaneos de personas", f"No se han podido quitar todos: {claro(res)}\n\nVuelve a comprobarlo." if isinstance(res, Exception) else
                         "Ya están en la papelera. Vacíala para que no quede nada: la de Google Drive, o la de este equipo si tu nube es una "
                         "carpeta sincronizada.")
        elif tag == "drive":
            self.b_drive.setEnabled(True)
            looking, self._looking = getattr(self, "_looking", False), False
            if isinstance(res, tuple) and res[0] == "found":
                self._other_pc_answer(res[1], res[2])
            elif looking and not isinstance(res, Exception):
                self.s._info("Ya uso PhootFlow en otro equipo", "En esa nube no hay trabajo de PhootFlow todavía: "
                             "empiezas aquí. Cuando el otro equipo use la misma nube en modo «En la nube», lo verás.")
            if isinstance(res, Exception):
                from textos import claro
                self.s._info("Google Drive", f"No se ha conectado: {claro(res)}\n\nPuedes probar otra vez cuando "
                                             "quieras; mientras, todo sigue en este equipo.")
            self.refresh()
        elif tag == "restore":
            self.b_restore.setEnabled(True)
            if isinstance(res, Exception):
                from textos import claro
                self.s._info("Recuperar una copia", claro(res))
            else:
                from storage import backup_state as BS
                self.s._info("Recuperar una copia", BS.restore_report(res))

    # ---------------------------------------------------------------- acciones
    def set_mode(self, m: str) -> None:
        cfg = self.conf()
        acc = SU.account(cfg) or self._drive_account(cfg, create=False)
        if m == "cloud" and SU.mode(cfg) != "cloud" and acc and not getattr(self, "_cloud_ok", False):
            self.refresh()                               # D-437: antes, lo que subiría, el sitio y el tiempo
            self.run("cloud_est", lambda: self._cloud_estimate(acc))
            return
        self._cloud_ok = False
        if m == "cloud" and acc:
            from storage import cloud_mode as CM
            CM.enable(self.cfg_dir, acc, originals=getattr(self, "_cloud_orig", False), cfg=cfg)
        SU.set_mode(cfg, m, acc)
        self.save(cfg)
        self.refresh()
        self.changed.emit()

    def _cloud_estimate(self, acc: str):
        from storage import cloud_mode as CM
        prov = None
        try:
            from storage import providers as PR
            a = next(x for x in self.conf().get("accounts", []) if x["id"] == acc)
            prov = PR.make(dict(a, extra=dict(a.get("extra") or {}, cfg_dir=self.cfg_dir)))
        except Exception:  # noqa: BLE001 - sin poder mirar la cuenta, se estima sin su sitio libre
            prov = None
        return CM.estimate(self.cfg_dir, prov, originals=False), CM.estimate(self.cfg_dir, None, originals=True)

    def _cloud_answer(self, res) -> None:
        from storage import cloud_mode as CM
        if isinstance(res, Exception):
            from textos import claro
            self.s._info("En la nube", claro(res))
            return
        base, with_orig = res
        if base.fits is False:
            self.s._info("En la nube", "No cabe en tu nube: " + base.text())
            return
        if not self.s._ask("En la nube", "Subirá tus proyectos, sesiones y entregas: " + base.text() + ".\n\n"
                           "Sigues trabajando con la copia de este equipo; sube sola en segundo plano y tus otros "
                           "equipos con la misma cuenta ven el mismo trabajo.\n\n¿Pasar a «En la nube»?"):
            return
        extra = with_orig.bytes - base.bytes
        self._cloud_orig = bool(extra) and self.s._ask(
            "Originales a la nube", CM.ORIGINALS_TEXT + f"\n\nSon {extra / 1e9:.1f} GB más.\n\n¿Subirlos también?")
        self._cloud_ok = True
        self.set_mode("cloud")
        self._cloud_orig = False

    def set_backup(self, key: str, on: bool) -> None:
        cfg = self.conf()
        if key == "originals" and on:
            est = getattr(self, "_orig", None)
            txt = est.text() if est is not None else "muchos GB"
            if not self.s._ask("Originales a la nube", f"Tus originales son {txt}. Subirlos tarda y ocupa sitio en "
                               "tu nube. Nunca se mueven ni se tocan aquí.\n\n¿Encenderlos?"):
                self.refresh()
                return
        SU.set_backup(cfg, key, on)
        self.save(cfg)
        self.refresh()
        self.changed.emit()

    def set_personal(self, on: bool) -> None:
        cfg = self.conf()
        SU.set_personal_cloud(cfg, on)
        self.save(cfg)
        self.refresh()
        self.changed.emit()

    def pick_folder(self) -> None:
        cfg = self.conf()
        d = QFileDialog.getExistingDirectory(self.s, "Tu carpeta de trabajo", SU.work_folder(cfg))
        if d:
            SU.set_work_folder(cfg, d)
            self.save(cfg)
            self.refresh()

    def _drive_account(self, cfg: dict, create: bool = True) -> str | None:
        a = next((x for x in cfg.get("accounts", []) if x.get("provider") == "gdrive"), None)
        if a is None and create:
            a = {"id": "gdrive", "provider": "gdrive", "label": "Google Drive", "root": "root", "extra": {}}
            cfg.setdefault("accounts", []).append(a)
        return a["id"] if a else None

    def drive_button(self) -> None:
        if getattr(self, "_drive_on", False):
            self.drive_disconnect()
            return
        self.b_drive.setEnabled(False)
        self.b_drive.setText("Esperando al navegador…")
        self.run("drive", self._connect_drive)

    def drive_disconnect(self) -> None:
        if not self.s._ask("Desconectar Google Drive", "PhootFlow olvidará el permiso para subir a tu Drive. Lo que ya "
                           "subiste y sus enlaces siguen igual.\n\n¿Desconectar?"):
            return
        try:
            import drive as D
            D.Drive(self.cfg_dir).disconnect()
        except Exception as e:  # noqa: BLE001
            from textos import claro
            self.s._info("Google Drive", f"No se pudo desconectar: {claro(e)}")
        self.refresh()

    def add_synced(self) -> None:
        import app_settings as AS
        d = QFileDialog.getExistingDirectory(self.s, "Carpeta sincronizada (Drive para escritorio, OneDrive, Dropbox…)")
        if not d:
            return
        cfg = self.conf()
        AS.add_synced(cfg, d)
        self.save(cfg)
        self.refresh()
        if hasattr(self.s, "_refresh_storage"):
            self.s._refresh_storage()

    def _connect_drive(self, connect: bool = True):
        """Conectar y crear la carpeta «PhootFlow», sin subir nada (D-428)."""
        import drive as D
        if connect:
            D.Drive(self.cfg_dir).connect()
        cfg = self.conf()
        aid = self._drive_account(cfg)
        from storage import config as SC
        from storage import other_pc as OP
        prov = SC.provider_for(cfg, aid)
        found = None if OP.asked(cfg) else OP.detect(prov)   # D-438: ¿ya hay trabajo de otro equipo?
        if found is None:
            prov.mkdir("PhootFlow")
        if SU.mode(cfg) in SU.NEEDS_ACCOUNT and found is None:
            SU.set_mode(cfg, SU.mode(cfg), aid)
        self.save(cfg)
        return ("found", found, aid) if found else True

    def _other_pc_answer(self, found, aid: str) -> None:
        """Seguir con el trabajo que ya hay en la nube o empezar aparte. Sin respuesta, nada se enciende."""
        from storage import other_pc as OP
        if self.s._ask("Ya hay trabajo en tu nube", found.text() + "\n\n«Sí» = seguir con este trabajo: este "
                       "equipo verá lo mismo. Si aquí tienes algo distinto con el mismo nombre, se quedan los dos; "
                       "no se pisa nada.\n«No» = elegir otra cosa."):
            OP.join(self.cfg_dir, aid, found)
        elif self.s._ask("Empezar aparte", "¿Usar en este equipo una carpeta propia en la misma nube? Lo que ya "
                         "hay no se toca.\n\n«No» = no hacer nada por ahora."):
            from storage import config as SC
            OP.apart(self.cfg_dir, aid, SC.provider_for(self.conf(), aid))
        self.refresh()
        self.changed.emit()

    def other_pc(self) -> None:
        """«Ya uso PhootFlow en otro equipo»: conectar la nube y buscar ese trabajo."""
        self._looking = True
        if getattr(self, "_drive_on", False):            # ya conectada: solo mirar
            self.run("drive", lambda: self._connect_drive(connect=False))
        else:
            self.drive_button()

    def pick_disk(self) -> None:
        from storage import external as EX
        root = QFileDialog.getExistingDirectory(self.s, "El disco externo para las copias (su unidad, p. ej. E:\\)")
        if not root:
            return
        root = os.path.splitdrive(os.path.abspath(root))[0] + os.sep if os.name == "nt" else root
        folder = QFileDialog.getExistingDirectory(self.s, "Qué carpeta copiar a ese disco (tus fotos, por ejemplo)")
        if not folder:
            return
        cfg = self.conf()
        try:
            acc = EX.prepare(root, "Disco de copias")
        except OSError as e:
            from textos import claro
            self.s._info("Disco externo", f"No se puede usar ese disco: {claro(e)}")
            return
        if not next((a for a in cfg.get("accounts", []) if a.get("id") == acc["id"]), None):
            cfg.setdefault("accounts", []).append(acc)
        cur = next(a for a in cfg["accounts"] if a["id"] == acc["id"])
        EX.set_folders(cfg, acc["id"], list(cur.get("folders") or []) + [folder])
        self.save(cfg)
        try:
            import storage.hooks as SH
            SH.watch_disks(self.cfg_dir)
        except Exception:  # noqa: BLE001
            pass
        self.refresh()

    def restore_dialog(self) -> None:
        d = RestoreDialog(self.cfg_dir, self.s)
        if d.exec() != QDialog.Accepted or not d.choice:
            return
        acc, prefix, dest = d.choice
        self.b_restore.setEnabled(False)

        def go():
            from storage import backup_state as BS
            from storage import config as SC
            return BS.restore(SC.provider_for(SC.load(self.cfg_dir), acc), prefix, dest)
        self.run("restore", go)

    def check_scans(self) -> None:
        from storage import backup_state as BS
        self.b_scans.setEnabled(False)
        self.run("scans", lambda: BS.scans_sent(self.cfg_dir))

    def _scans_answer(self, res) -> None:
        from storage import backup_state as BS
        self.b_scans.setEnabled(True)
        if isinstance(res, Exception):
            from textos import claro
            self.s._info("Escaneos de personas", f"No se ha podido mirar en tu nube: {claro(res)}\n\nNo sabemos si hay alguno. Prueba otra vez con conexión.")
            return
        n = sum(len(v) for v in res.values())
        if not n:
            self.s._info("Escaneos de personas", "En la carpeta de PhootFlow de tu nube no hay ningún escaneo de personas.")
            return
        many = n != 1
        if self.s._ask("Escaneos de personas", f"Una versión anterior subió {n} archivo{'s' if many else ''} de escaneos de personas a tu nube. "
                       f"Va{'n' if many else ''} cifrado{'s' if many else ''}: solo se abre{'n' if many else ''} en el equipo donde se "
                       "hicieron.\n\nLos de este equipo no se tocan. ¿Mandarlos a la papelera?"):
            self.b_scans.setEnabled(False)
            self.run("scans_gone", lambda: BS.scans_remove(self.cfg_dir, res))

    def review_entry(self) -> None:
        """Los siete pasos de la entrada otra vez, con lo que ya está puesto."""
        sh = getattr(self.s, "shell", None)
        if sh is None:
            return
        import shell_welcome_host as SWH
        SWH.show_first_run(sh, force=True)

    def open_conflicts(self) -> None:
        sh = getattr(self.s, "shell", None)
        try:
            import shell_wiring as SW
            if sh is not None and SW.show_library(sh):
                scr = sh.library_screen
                scr.go("explore")
                if getattr(scr, "cloud", None) is not None:
                    scr.cloud.set_filter("conflict")
        except Exception:  # noqa: BLE001
            pass


SCANS_DESC = "No salen de este equipo: ni a la nube, ni a un disco, ni en un enlace."


def scans_text(s: dict) -> str:
    n, k = s["scans"], s["projects"]
    if not n:
        return SCANS_DESC
    return (f"{SCANS_DESC} Tienes {n} en {k} proyecto{'s' if k != 1 else ''} de TATTOO: en tu nube o en otro equipo "
            f"{'esos proyectos se abren' if k != 1 else 'ese proyecto se abre'} sin {'ellos' if n != 1 else 'él'}.")


def state_text(st: dict) -> str:
    """Una frase con lo copiado, dónde, cuándo y lo que falta."""
    import time
    parts = []
    for a in st.get("accounts", []):
        if not (a["done"] or a["pending"] or a["failed"]):
            continue
        where = a["label"] + ("" if a["kind"] == "cloud" else (" (enchufado)" if a["present"] else " (sin enchufar)"))
        when = time.strftime("%d/%m %H:%M", time.localtime(a["last"])) if a["last"] else "nunca"
        bit = f"{where}: {a['done']} copiados, el último el {when}"
        if a["pending"]:
            bit += f"; faltan {a['pending']}"
        if a["failed"]:
            bit += f"; {a['failed']} con error"
        parts.append(bit)
    for x in st.get("local_only", []):
        parts.append(f"{x['what']}: {x['where'].lower()}" + (" y en el disco" if x["disk"] else ""))
    return " · ".join(parts) or "Aún no hay nada copiado"


class RestoreDialog(QDialog):
    """Elegir qué copia traer y a qué carpeta nueva o vacía (nunca encima de nada)."""

    def __init__(self, cfg_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Recuperar una copia")
        self.cfg_dir = cfg_dir
        self.choice = None
        v = QVBoxLayout(self)
        t = QLabel("Elige qué copia traer. Va a una carpeta nueva o vacía: no se pisa nada, y cada archivo se "
                   "compara con la copia.")
        t.setWordWrap(True)
        v.addWidget(t)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        h = QHBoxLayout()
        h.addStretch(1)
        c = QPushButton("Cancelar")
        c.clicked.connect(self.reject)
        self.ok = QPushButton("Elegir carpeta y recuperar…")
        self.ok.setObjectName("primary")
        self.ok.clicked.connect(self._go)
        h.addWidget(c)
        h.addWidget(self.ok)
        v.addLayout(h)
        self.resize(520, 420)
        self._fill()

    def _fill(self) -> None:
        from storage import config as SC
        from storage import external as EX
        cfg = SC.load(self.cfg_dir)
        for a in cfg.get("accounts", []):
            if a.get("provider") not in ("gdrive", "synced", EX.KIND):
                continue
            base = "" if a.get("provider") == EX.KIND else "PhootFlow"
            try:
                entries = [e for e in SC.provider_for(cfg, a["id"]).list(base) if e.is_dir]
            except Exception:  # noqa: BLE001 - sin conectar, sin enchufar
                it = QListWidgetItem(f"{a.get('label')}: no disponible ahora")
                it.setFlags(Qt.NoItemFlags)
                self.list.addItem(it)
                continue
            for e in entries:
                if e.name == "Versiones anteriores":
                    continue
                it = QListWidgetItem(f"{a.get('label')} › {e.name}")
                it.setData(Qt.UserRole, (a["id"], e.path))
                self.list.addItem(it)
        if not self.list.count():
            self.list.addItem("Aún no hay copias que recuperar")
        self.list.setCurrentRow(0)

    def _go(self) -> None:
        it = self.list.currentItem()
        data = it.data(Qt.UserRole) if it else None
        if not data:
            return
        dest = QFileDialog.getExistingDirectory(self, "Carpeta nueva o vacía para lo recuperado")
        if not dest:
            return
        if os.listdir(dest):
            dest = os.path.join(dest, f"Recuperado - {os.path.basename(data[1])}")
            n = 2
            base = dest
            while os.path.exists(dest):
                dest, n = f"{base} {n}", n + 1
        self.choice = (data[0], data[1], dest)
        self.accept()


def build(screen, page, entry: bool = False) -> Storage:
    return Storage(screen, page, entry)

