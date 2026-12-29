"""PORTRAIT STUDIO, página «Entrega» (Qt): galería para que el cliente elija, lo que contesta y la entrega final.

La lógica es de `portrait.delivery`; la ventana de compartir, la común (`share_ui.ShareDialog`); los enlaces, los de
«Enlaces compartidos». Se mezcla con `PortraitView` (`DeliveryMixin`) y usa sus avisos, su hilo (`_run`) y su
historial. `drive_factory` y `share_dialog` se sustituyen en las pruebas: ninguna llama a Drive de verdad.
"""
from __future__ import annotations

import os
import re

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QWidget)

import portrait.compcard as CC
import portrait.delivery as DV
import portrait.model as RM
import portrait.thumbs as TH
import portrait.selection as SEL
import ui as UI
import workspaces.view_kit as VK
from textos import claro

NO_DRIVE = "Conecta Google Drive en Ajustes › Almacenamiento y nube para compartir."


def _row(*widgets) -> UI.FlowLayout:
    """Botones que saltan de línea si no caben: en una pantalla de portátil la página no se sale por la derecha."""
    h = UI.FlowLayout()
    for w in widgets:
        h.addWidget(w)
    return h


class DeliveryMixin:
    drive_factory = None          # pruebas: función que da el Drive simulado
    share_dialog = None           # pruebas: función(datos) -> resultado de la ventana, o None si se cancela

    # ------------------------------------------------------------------ construcción
    def _delivery_page(self) -> QWidget:
        page = VK.Page("Entrega", "Primero, una galería con marca de agua para que el cliente elija; después, las fotos "
                                  "acabadas a su medida. Los originales no se tocan.")
        self.d_send = page.primary("  Enviar para elegir…", "send", "Copias reducidas y con marca de agua")
        self.d_send.clicked.connect(lambda: self.send_gallery())

        card = page.card("Qué fotos")
        self.d_scope = QComboBox()
        for k, t in DV.SCOPES.items():
            self.d_scope.addItem(t, k)
        self.d_scope.activated.connect(lambda _: self._d_fill())
        self.d_count = VK.note("", "muted")
        top = QHBoxLayout()
        top.addWidget(self.d_scope)
        top.addWidget(self.d_count, 1)
        card.add(top)
        self.d_grid = QListWidget()
        self.d_grid.setObjectName("list")
        self.d_grid.setViewMode(QListWidget.IconMode)
        self.d_grid.setIconSize(QSize(120, 120))
        self.d_grid.setGridSize(QSize(150, 172))
        self.d_grid.setResizeMode(QListWidget.Adjust)
        self.d_grid.setMovement(QListWidget.Static)
        self.d_grid.setWordWrap(True)
        self.d_grid.setUniformItemSizes(True)
        self.d_grid.setSelectionMode(QAbstractItemView.NoSelection)
        card.add(self.d_grid)

        gal, fin = page.row("Galería para elegir", "Entrega final")
        self.d_gal = gal.add(VK.note("", "muted"))
        self.d_sens = gal.add(VK.note("", "warn"))
        self.d_old = gal.add(VK.note("", "warn"))
        self.d_people = QLineEdit()
        self.d_people.setPlaceholderText("Correos, separados por comas")
        gal.add(self.d_people)
        self.d_copy = VK.button("Copiar el enlace", "ghost", "paste")
        self.d_copy.clicked.connect(self.copy_gallery_link)
        self.d_close = VK.button("Quitar el acceso", "ghost", "lock", "Nadie podrá abrirlo; aquí no se borra nada")
        self.d_close.clicked.connect(lambda: self.close_share("gallery"))
        self.d_all = VK.button("Enlaces compartidos ›", "ghost", None, "Todo lo que has compartido, y su caducidad")
        self.d_all.clicked.connect(self._open_links)
        gal.add(_row(self.d_copy, self.d_close, self.d_all))
        gal.lay.addStretch(1)

        fin.add(VK.note("Marca para qué son. Lo que necesita un permiso del cliente no sale sin él.", "muted"))
        self.d_checks: dict = {}
        self.d_profiles = QGridLayout()
        self.d_profiles.setHorizontalSpacing(12)
        self.d_profiles.setVerticalSpacing(4)
        self.d_profiles.setColumnStretch(1, 1)
        fin.add(self.d_profiles)
        self.d_fin = fin.add(VK.note("", "muted"))
        self.d_fold = fin.add(VK.note("", "warn"))
        self.d_make = VK.button("Preparar en una carpeta", "ghost", "folder")
        self.d_make.clicked.connect(lambda: self.make_delivery())
        self.d_up = VK.button("Compartir la entrega…", "ghost", "cloud")
        self.d_up.clicked.connect(lambda: self.send_delivery())
        self.d_open = VK.button("Abrir la carpeta", "ghost", "open")
        self.d_open.clicked.connect(self.open_delivery)
        self.d_unshare = VK.button("Quitar el acceso", "ghost", "lock", "Se cierra el enlace; tus archivos siguen aquí")
        self.d_unshare.clicked.connect(lambda: self.close_share("delivery"))
        fin.add(_row(self.d_make, self.d_up, self.d_open, self.d_unshare))
        fin.lay.addStretch(1)

        self.d_comp = page.card("Comp card")
        self.d_comp.add(VK.note("Una tarjeta A5 de dos caras: portada con su nombre y, detrás, cuatro fotos, medidas y "
                                "contacto. Es un diseño de Graphics: lo cambias allí como quieras.", "muted"))
        self.d_comp_note = self.d_comp.add(VK.note("", "muted"))
        self.d_comp_data = VK.button("Medidas y contacto…", "ghost", "pencil")
        self.d_comp_data.clicked.connect(self._d_comp_dialog)
        self.d_comp_make = VK.button("Crear la comp card", "ghost", "plus",
                                     "Con las cinco primeras fotos: antes las que eligió el cliente y las mejor valoradas")
        self.d_comp_make.clicked.connect(lambda: self.make_comp_card())
        self.d_comp_open = VK.button("Abrir en GRAPHICS", "ghost", "graphics")
        self.d_comp_open.clicked.connect(self.open_comp_card)
        self.d_comp_pdf = VK.button("PDF para imprenta", "ghost", "export", "Con sangrado y marcas de corte")
        self.d_comp_pdf.clicked.connect(lambda: self.comp_card_pdf())
        self.d_comp.add(_row(self.d_comp_data, self.d_comp_make, self.d_comp_open, self.d_comp_pdf))

        ans = page.card("Lo que contesta el cliente")
        self.d_ans_note = ans.add(VK.note("", "muted"))
        self.d_ans = QListWidget()
        self.d_ans.setObjectName("list")
        self.d_ans.setWordWrap(True)
        self.d_ans.setFixedHeight(130)
        self.d_ans.currentRowChanged.connect(lambda _: self._d_answer_buttons())
        ans.add(self.d_ans)
        self.d_look = VK.button("Buscar respuestas", "ghost", "refresh")
        self.d_look.clicked.connect(lambda: self.collect_answers())
        self.d_yes = VK.button("Marcar todas las que elige", "ghost", "check",
                               "Solo las que dicen claramente que la eligen; lo dudoso se queda por decidir")
        self.d_yes.clicked.connect(self.accept_answers)
        self.d_one = VK.button("Es una elegida", "ghost", "star")
        self.d_one.clicked.connect(lambda: self.decide_answer("select"))
        self.d_retouch = VK.button("Pide un cambio", "ghost", "edits")
        self.d_retouch.clicked.connect(lambda: self.decide_answer("retouch"))
        self.d_no = VK.button("Descartar el comentario", "ghost", "x")
        self.d_no.clicked.connect(lambda: self.decide_answer("dismiss"))
        ans.add(_row(self.d_look, self.d_yes, self.d_one, self.d_retouch, self.d_no))
        self._d_rows: dict = {}
        self._d_shown: list = []
        self._d_answers: list = []
        self._d_doc = ""
        return page

    # ------------------------------------------------------------------ leer y pintar
    def _d_reload(self) -> None:
        """Al entrar en la página: vuelve a leer las fotos y sus marcas."""
        self._d_rows = {s["id"]: SEL.photo_rows(s) for s in (self.doc["sessions"] if self.doc else [])
                        if os.path.isdir(s["folder"])}
        if self.doc and self._d_doc != self.doc["id"]:                 # otra sesión: lo de la anterior no se arrastra
            self._d_doc = self.doc["id"]
            last = next((g for g in reversed(self.doc["galleries"]) if g.get("kind") == "private"), None)
            self.d_people.setText(", ".join((last or {}).get("people") or
                                            [p["email"] for p in DV.gallery_people(self.doc)]))
            VK.clear_layout(self.d_profiles)
            self.d_checks = {}
            before = (self._d_last() or {}).get("scope")              # la de la última entrega: repetirla da lo mismo
            if self.d_scope.findData(before) >= 0:
                self.d_scope.setCurrentIndex(self.d_scope.findData(before))
            elif any(r["marks"]["client"] for rows in self._d_rows.values() for r in rows):
                self.d_scope.setCurrentIndex(self.d_scope.findData("client"))
            else:
                self.d_scope.setCurrentIndex(0)
        self._d_fill()

    def _d_fill(self) -> None:
        d = self.doc
        scope = self.d_scope.currentData()
        rows = {s["id"]: self._d_rows.get(s["id"]) or [] for s in d["sessions"]} if d else {}
        self._d_shown = [r for s in (d["sessions"] if d else []) if rows[s["id"]]
                         for r in DV.chosen({**d, "sessions": [s]}, scope, rows)]
        self.d_grid.clear()
        base = 0
        for r in self._d_shown:
            how = DV.finished(r)[0]
            base += how == "base"
            it = TH.ThumbItem(self._thumbs, r, f"{r['name']}\n" + ("sin editar" if how == "base" else
                                                                       DV.HOW[how].replace("con ", "")))
            it.setToolTip("Sale " + DV.HOW[how])
            self.d_grid.addItem(it)
        n = len(self._d_shown)
        self.d_grid.setVisible(n > 0)
        self.d_grid.setFixedHeight(196 if n < 8 else 364)              # una fila o dos; el resto, con la rueda
        self.d_count.setText((f"{n} foto{'s' if n != 1 else ''}" + (" · " + DV.BASE_NOTE.format(n=base) if base else ""))
                             if n else (RM.lost_text(d) if d else "") or
                             "No hay fotos aquí: elígelas en «Selección» (⚑) o cambia el filtro.")
        self._d_state()

    def _d_state(self) -> None:
        """Enlaces, permisos, archivos y respuestas (sin volver a leer las fotos)."""
        d, n = self.doc, len(self._d_shown)
        sens = bool(d and d["privacy"]["sensitive"])
        links = DV.links(self.cfg, d) if d else []
        live = {("delivery" if x["kind"] == "delivery" else "gallery"): x for x in links if x["revoked_at"] is None}
        self._d_live = live
        # galería
        self.d_sens.setVisible(sens)
        self.d_people.setVisible(sens)
        g = live.get("gallery")
        rec = next((x for x in reversed(d["galleries"]) if g and x["ref"] == g["origin_ref"]), None) if d else None
        if g is None:
            old = [x for x in links if x["kind"] != "delivery"]
            self.d_gal.setText("Acceso quitado: ya no se puede abrir." if old else "Todavía no se ha enviado nada.")
        else:
            who = "por correo a " + ", ".join((rec or {}).get("people") or []) if g["kind"] == "private" else \
                "con enlace"
            self.d_gal.setText(f"«{g['title']}» · {RM.count(len((rec or {}).get('photos') or []), 'foto')} · {who}\n" + _until(g))
        self.d_send.setText("  Poner al día la galería…" if g else "  Enviar para elegir…")
        lost = RM.lost_text(d) if d else ""
        self.d_send.setEnabled(n > 0 and not lost)
        old = [] if g is None or lost else self._d_changed(rec, "enviarla", "enviarlas")
        self.d_old.setText("\n".join(old + ["Ponla al día para que el cliente vea lo de ahora."] * bool(old)))
        self.d_old.setVisible(bool(old))
        self.d_copy.setVisible(bool(g and g["url"]) and not sens)
        self.d_close.setVisible(g is not None)
        if sens:
            opened = [x for x in live.values() if x["kind"] != "private"]
            self.d_sens.setText(
                "Sesión sensible, pero hay un enlace abierto de antes: quien lo tenga puede ver las fotos. Quita el "
                "acceso; al enviarla por correo se cierra solo." if opened else
                "Sesión sensible: solo por correo a las personas que pongas aquí, siempre con marca de agua. No hay "
                "enlace abierto.")
        # entrega
        if d and not self.d_checks:
            for i, p in enumerate(DV.profiles_for(d, self.profiles.get(d["type"]))):
                cb = QCheckBox(p["name"])
                cb.setChecked(p["ok"] and p["id"] in ((self._d_last() or {}).get("profiles") or ["full"]))
                cb.toggled.connect(lambda _on: self._d_buttons())
                why = QLabel()
                why.setObjectName("muted")
                why.setWordWrap(True)
                self.d_profiles.addWidget(cb, i, 0, Qt.AlignTop)
                self.d_profiles.addWidget(why, i, 1)
                self.d_checks[p["id"]] = (cb, why)
        for p in DV.profiles_for(d, self.profiles.get(d["type"])) if d else []:
            cb, why = self.d_checks[p["id"]]
            if not p["ok"]:
                cb.setChecked(False)
            cb.setEnabled(p["ok"])
            cb.setToolTip("" if p["ok"] else p["why"])
            why.setText(p["size"] if p["ok"] else p["why"])
        e = self._d_last()
        up = live.get("delivery")
        txt = [f"Última entrega: {RM.count(len(e['files']), 'archivo')} en «{DV.OUT_DIR}»."] if e else []
        if up:
            txt.append("Compartida por Drive. " + _until(up))
        if sens:
            txt.append(DV.SENSITIVE_DRIVE)
        self.d_fin.setText("\n".join(txt))
        self.d_fin.setVisible(bool(txt))
        old = [lost] if lost else self._d_changed(e, "prepararla", "prepararlas")
        if old and not lost:
            old.append("Prepárala otra vez" + (" y actualiza la compartida." if up else "."))
        self.d_fold.setText("\n".join(old + (DV.exposed(self.cfg, d) if up else [])))
        self.d_fold.setVisible(bool(self.d_fold.text()))
        self.d_open.setVisible(e is not None)
        self.d_up.setVisible(not sens)
        self.d_up.setText("Actualizar la entrega compartida…" if up else "Compartir la entrega…")
        self.d_unshare.setVisible(up is not None)
        self._d_buttons()
        # comp card
        self.d_comp.setVisible(bool(d) and CC.offered(d, self.profiles.get(d["type"])))
        if d:
            ok, why = CC.state(d)
            card = CC.last(d)
            info = [t for k, t in CC.FIELDS.items() if CC.data(d)[k]]
            self.d_comp_note.setText(why if not ok else
                                     ("Hecha: está en Graphics. " if card else "") +
                                     (f"Lleva {', '.join(info).lower()}." if info else
                                      "Sin medidas todavía: lo que no escribas no sale."))
            self.d_comp_make.setEnabled(ok and n > 0)
            self.d_comp_make.setText("Crear otra" if card else "Crear la comp card")
            self.d_comp_open.setVisible(card is not None)
            self.d_comp_pdf.setVisible(card is not None)
            self.d_comp_pdf.setEnabled(ok)
        # respuestas
        self._d_answers = DV.answers(self.cfg, d) if d else []
        self.d_ans.clear()
        from collab import inbox as IB
        names = {os.path.normcase(r["path"]): r["name"] for rows in self._d_rows.values() for r in rows}
        for it in self._d_answers:
            name = names.get(os.path.normcase(it["path"] or "")) or it["title"] or os.path.basename(it["path"])
            seems = {IB.SELECT: "parece que la elige", IB.RETOUCH: "parece que pide un cambio"}.get(
                it["suggestion"], "sin decidir")
            self.d_ans.addItem(f"{name} · {it['author'] or 'Cliente'}: "
                               f"«{it['text']}» · {seems}")
        chosen = sum(1 for rows in self._d_rows.values() for r in rows if r["marks"]["client"])
        self.d_ans_note.setText(
            f"{len(self._d_answers)} por decidir · {chosen} elegidas por el cliente. El cliente comenta en Drive; nada "
            "cambia hasta que lo confirmas." if links else
            "Cuando mandes la galería, sus comentarios aparecerán aquí y tú decides qué cuenta como elegida.")
        self.d_ans.setVisible(bool(self._d_answers))
        self.d_look.setEnabled(bool(live))
        self._d_answer_buttons()

    @staticmethod
    def _names(ns: list[str]) -> str:
        return ", ".join(ns[:3]) + (f" y {len(ns) - 3} más" if len(ns) > 3 else "")

    def _d_changed(self, entry: dict | None, one: str, many: str) -> list[str]:
        """Lo que ha cambiado en fotos ya enviadas o preparadas, en frases."""
        out, ed, no = [], DV.edited(entry, self.doc), DV.rejected(entry)
        if ed:
            out.append(f"Has editado {RM.count(len(ed), 'foto')} después de {one if len(ed) == 1 else many}: {self._names(ed)}.")
        if no:
            out.append(f"{RM.count(len(no), 'foto que has', 'fotos que has')} rechazado todavía {'está' if len(no) == 1 else 'están'} "
                       f"ahí: {self._names(no)}.")
        return out

    def _d_last(self) -> dict | None:
        return next((e for e in reversed(self.doc["deliveries"]) if e["files"] and not e.get("design")), None) \
            if self.doc else None

    def _d_buttons(self) -> None:
        on = bool(self._d_shown) and not RM.lost(self.doc) and any(cb.isChecked() for cb, _ in self.d_checks.values())
        self.d_make.setEnabled(on)
        self.d_up.setEnabled(on)

    def _d_answer_buttons(self) -> None:
        from collab import inbox as IB
        self.d_yes.setVisible(any(x["suggestion"] == IB.SELECT and x["path"] for x in self._d_answers))
        cur = self._d_answer()
        for b in (self.d_one, self.d_retouch, self.d_no):
            b.setVisible(bool(self._d_answers))
            b.setEnabled(cur is not None)

    def _d_answer(self) -> dict | None:
        i = self.d_ans.currentRow()
        return self._d_answers[i] if 0 <= i < len(self._d_answers) else None

    def _open_links(self) -> None:
        import settings_link as SL
        if not SL.open_links():
            self._info("«Enlaces compartidos» se abre desde la ventana principal de PhootFlow.")

    # ------------------------------------------------------------------ enviar
    def _d_drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        if not self.ask:                          # sin cuadros (pruebas, selftest): nunca un Drive de verdad
            return None
        import module_share_ui as MSU
        return MSU._drive(self.cfg)

    def _d_dialog(self, kind: str, rows: list[dict], title: str, private: bool = False) -> dict | None:
        """La ventana común de compartir. En lo sensible solo ofrece perfiles con marca."""
        if self.share_dialog is not None:
            return self.share_dialog({"kind": kind, "name": self.doc["name"], "count": len(rows), "private": private})
        if not self.ask:
            return {"name": self.doc["name"], "profile": "", "days": "default", "mark_scope": "", "comments": True}
        import share_ui as SU
        from collab.transport import person_share as PSH
        images = [im for im in (SU.qimage_rgb(QImage(r["thumb"])) for r in rows[:7] if r["thumb"]) if im is not None]
        dlg = SU.ShareDialog(self, kind, self.doc["name"], len(rows), images, self.cfg,
                             PSH.PROFILE if private else "", title=title, only_marked=private)
        return dlg.result if dlg.exec() == QDialog.Accepted else None

    def _emails(self) -> list[dict]:
        from collab.transport import person_share as PSH
        c = self.doc["client"]
        out = []
        for i, m in enumerate(dict.fromkeys(x for x in re.split(r"[,;\s]+", self.d_people.text()) if x)):
            if not PSH.valid_email(m):
                raise DV.NotAllowed(f"«{m}» no es un correo.")
            mine = m.lower() == (c["email"] or "").lower()
            out.append({"id": "cliente" if mine else f"p{i}-{m.lower()}", "name": (c["name"] if mine else "") or m,
                        "email": m})
        if not out:
            raise DV.NotAllowed("Es una sesión sensible: pon al menos un correo.")
        return out

    def _d_job(self, fn, tag: str, n: int, done, wait: bool, label: str) -> bool:
        """`_run` con las razones en llano: `fn` puede lanzar y aquí llega como {"stop": texto}."""
        def safe(progress, cancel):
            try:
                return fn(progress, cancel)
            except Exception as e:  # noqa: BLE001 - se enseña; lo compartido a medias queda apuntado por quien lo sube
                return {"stop": str(e) or type(e).__name__}

        def fin(th):
            out = th.result or {"stop": th.error or "No se ha podido hacer."}
            done(out)
        return self._run(safe, tag, max(2, n), fin, wait or not self.ask, label)

    def send_gallery(self, wait: bool = False) -> bool:
        if not self.doc or not self._d_shown:
            return False
        sens = self.doc["privacy"]["sensitive"]
        people = None
        try:
            if sens:
                people = self._emails()
        except DV.NotAllowed as e:
            self._warn(claro(e))
            return False
        plan = DV.plan_gallery(self.cfg, self.doc, self._d_shown)
        if not plan["rows"]:
            self._warn("No queda ninguna foto que enviar:\n" + "\n".join(f"· {n}: {w}" for n, w in plan["out"]))
            return False
        res = self._d_dialog("gallery", plan["rows"], "Galería por correo" if sens else "Galería para elegir", sens)
        if not res:
            return False
        n = len(plan["rows"])
        who = ("por correo a " + ", ".join(p["email"] for p in people)) if sens else "con un enlace"
        lines = [f"Salen {n} foto{'s' if n != 1 else ''} {who}, en copias reducidas."]
        lines += [f"No sale {a}: {w}" for a, w in plan["out"]] + plan["notes"]
        if not self._confirm("\n".join(lines) + "\n\n¿Subirlas a tu Drive y compartirlas?"):
            return False
        drive = self._d_drive()
        if drive is None:
            self._warn(NO_DRIVE)
            return False
        profile = res.get("profile", "")
        if res.get("mark_scope") == "always":
            from collab.transport import protection_prefs as PPF
            PPF.set_default(self.cfg, "gallery", profile)
        self.save_now()
        doc, rows = self.doc, plan["rows"]
        return self._d_job(
            lambda pr, ca: DV.publish_gallery(drive, self.cfg, doc, rows, res.get("name", ""), profile,
                                              res.get("days", "default"), people, "", pr, ca),
            "gallery", 2 * n, self._d_gallery_done, wait, "Preparando y subiendo la galería…")

    def _d_gallery_done(self, out: dict) -> None:
        self._changed("Enviar la galería")            # también si falla: puede haberse cerrado un enlace antes
        self.save_now()
        self._d_state()
        self._refresh_dashboard()
        self._refresh_privacy()
        if out.get("stop"):
            self._warn("No se ha enviado:\n" + out["stop"])
            return
        if out.get("url") and not self.doc["privacy"]["sensitive"]:
            QGuiApplication.clipboard().setText(out["url"])
            self._info("Galería enviada. El enlace está copiado: pégalo en el mensaje al cliente.")
        else:
            self._info("Galería enviada por correo a " + ", ".join(out.get("people") or []) + ".")

    def copy_gallery_link(self) -> None:
        g = self._d_live.get("gallery")
        if g and g["url"]:
            QGuiApplication.clipboard().setText(g["url"])
            self.saved_lbl.setText("Enlace copiado")

    def close_share(self, what: str, wait: bool = False) -> bool:
        """Quita el acceso a la galería o a la entrega. Aquí no se borra nada."""
        from collab.transport import drive as LD
        rec = self._d_live.get(what)
        if rec is None or not self._confirm(f"¿Quitar el acceso a «{rec['title']}»? Nadie podrá abrirlo. Tus archivos y "
                                            "lo que ha contestado el cliente siguen aquí."):
            return False
        drive = self._d_drive()
        if drive is None:
            self._warn(NO_DRIVE + " Hasta entonces el acceso sigue abierto.")
            return False
        doc = self.doc

        def work(_p, _c):
            ln = LD.Links.for_cfg(self.cfg)
            try:
                ln.take_down(rec, drive, "desde Portrait")
            finally:
                ln.close()
            RM.log(doc, "unshare", f"Se quita el acceso a «{rec['title']}»")
            return {"ok": True}

        def done(out):
            self._changed("Quitar el acceso")
            self.save_now()
            self._d_state()
            self._refresh_privacy()
            if out.get("stop"):
                self._warn("No se ha podido quitar el acceso todavía; queda pendiente y se volverá a intentar:\n" +
                           out["stop"])
            else:
                self._info(f"Acceso quitado: «{rec['title']}» ya no se puede abrir.")
        return self._d_job(work, "close", 1, done, wait, "Quitando el acceso…")

    # ------------------------------------------------------------------ respuestas
    def collect_answers(self, wait: bool = False) -> bool:
        from collab.transport import drive_inbox as DI
        drive = self._d_drive()
        if drive is None:
            self._warn(NO_DRIVE)
            return False

        def done(out):
            self._d_state()
            if out.get("stop") or out.get("errors"):
                self._warn("No se ha podido mirar todo:\n" + (out.get("stop") or "\n".join(map(str, out["errors"]))))
            else:
                n = len(self._d_answers)
                self.saved_lbl.setText(f"{n} respuesta{'s' if n != 1 else ''} por decidir" if n else "Nada nuevo")
        return self._d_job(lambda _p, _c: DI.collect(drive, self.cfg), "answers", 1, done, wait,
                           "Buscando lo que ha comentado el cliente…")

    def accept_answers(self) -> int:
        n = DV.confirm_chosen(self.cfg, self.doc) if self.doc else 0
        self._d_marks_changed()
        self.saved_lbl.setText(f"{n} marcada{'s' if n != 1 else ''} como elegida{'s' if n != 1 else ''} por el cliente")
        return n

    def decide_answer(self, action: str) -> bool:
        it = self._d_answer()
        if it is None:
            return False
        try:
            if action == "dismiss":
                from collab import inbox as IB
                box = IB.Inbox.for_cfg(self.cfg)
                try:
                    box.dismiss(it["id"])
                finally:
                    box.close()
            else:
                DV.confirm(self.cfg, it["id"], action)
        except (ValueError, OSError) as e:
            self._warn(claro(e))
            return False
        self._d_marks_changed()
        return True

    def _d_marks_changed(self) -> None:
        self._d_rows = {s["id"]: SEL.photo_rows(s) for s in self.doc["sessions"] if os.path.isdir(s["folder"])}
        self._d_fill()

    # ------------------------------------------------------------------ entrega final
    def _d_picked_profiles(self) -> list[str]:
        return [p for p, (cb, _) in self.d_checks.items() if cb.isChecked() and cb.isEnabled()]

    def make_delivery(self, wait: bool = False, then=None) -> bool:
        profs = self._d_picked_profiles()
        rows = list(self._d_shown)
        if not self.doc or not rows or not profs:
            return False
        doc = self.doc

        def done(out):
            if out.get("stop"):
                self._warn("No se ha podido preparar:\n" + out["stop"])
                return
            over = DV.leftovers(doc, out)
            e = DV.record(doc, out)
            self._changed("Preparar la entrega")
            self.save_now()
            self._d_library(out["files"])
            self._d_state()
            self._refresh_dashboard()
            self._refresh_privacy()
            k = RM.count(len(out["files"]), "archivo preparado", "archivos preparados")
            msg = [f"{k}."] if not out["cancelled"] else [f"Parado: {k}."]
            if over and self.ask is not False and self._confirm(
                    f"En la carpeta {'queda' if len(over) == 1 else 'quedan'} {RM.count(len(over), 'archivo')} de una entrega "
                    f"anterior que ya no {'va' if len(over) == 1 else 'van'}: {self._names([os.path.basename(p) for p in over])}. "
                    "¿Mandarlos a la Papelera? Las fotos originales no se tocan."):
                import portrait.privacy as PV
                PV.trash(self.cfg, doc, over, self.trash_fn)
                self._changed("Quitar lo que ya no va")
                self.save_now()
                self._d_state()
            msg += [f"No sale {n}: {w}" for n, w in out["out"]] + out["notes"][:8]
            msg += [f"Con error {n}: {w}" for n, w in out["errors"][:8]]
            if then is not None and e is not None and not out["cancelled"] and not out["errors"]:
                then(e, msg)
            else:
                (self._warn if out["errors"] else self._info)("\n".join(msg))
        scope = self.d_scope.currentData()
        return self._d_job(lambda pr, ca: dict(DV.export(doc, rows, profs, pr, ca), scope=scope), "export", len(rows) * len(profs), done,
                           wait, "Preparando la entrega…")

    # ------------------------------------------------------------------ comp card
    def _d_comp_dialog(self) -> None:
        info = CC.data(self.doc)
        dlg = QDialog(self)
        dlg.setWindowTitle("Comp card")
        f = QFormLayout(dlg)
        f.addRow(VK.note("Lo que dejes vacío no sale.", "muted"))
        edits = {}
        for k, t in {"name": "Nombre", **CC.FIELDS, "contact": "Contacto"}.items():
            edits[k] = QLineEdit(info[k])
            f.addRow(t, edits[k])
        edits["contact"].setPlaceholderText("Agencia, correo o web que quieras que se vea")
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() == QDialog.Accepted:
            self.set_comp_data(**{k: e.text() for k, e in edits.items()})

    def set_comp_data(self, **values) -> None:
        CC.set_data(self.doc, **values)
        self._changed("Datos de la comp card")
        self._d_state()

    def make_comp_card(self, wait: bool = False) -> bool:
        if not self.doc or not self._d_shown:
            return False
        doc, rows = self.doc, list(self._d_shown)

        def done(out):
            if out.get("stop"):
                self._warn(out["stop"])
                return
            self._changed("Crear la comp card")
            self.save_now()
            self._d_state()
            self._refresh_privacy()
            self._info(f"Comp card creada con {len(out['files'])} fotos. Ábrela en Graphics para darle el último toque.")
        return self._d_job(lambda pr, ca: CC.create(self.cfg, doc, rows, pr, ca), "comp", CC.PHOTOS, done, wait,
                           "Preparando la comp card…")

    def open_comp_card(self) -> None:
        e = CC.last(self.doc) if self.doc else None
        if e is None:
            return
        if not os.path.isfile(e["design"]):
            self._warn("El diseño ya no está en Graphics: crea la comp card otra vez.")
        elif self.host is not None and hasattr(self.host, "open_from_flow"):
            self.save_now()
            self.host.open_from_flow("graphics", e["design"])

    def comp_card_pdf(self) -> str:
        """El PDF se escribe aquí mismo (Qt pinta en el hilo de la ventana)."""
        e = CC.last(self.doc) if self.doc else None
        if e is None:
            return ""
        try:
            path, notes = CC.export_pdf(self.doc, e)
        except (DV.NotAllowed, OSError, ValueError) as x:
            self._warn(str(x))
            return ""
        self._changed("Comp card en PDF")
        self.save_now()
        self._d_library([e["files"][-1]])
        self._refresh_privacy()
        self._info("\n".join([f"PDF guardado: {path}", *notes]))
        return path

    def _d_library(self, files: list[dict]) -> None:
        """LIBRARY sabe de dónde sale cada archivo; lo de una sesión sensible no se le cuenta."""
        if self.doc["privacy"]["sensitive"]:
            return
        import library.exports as LE
        for f in files:
            LE.record_export(f["path"], f["source"], "portrait", cfg_dir=self.cfg)

    def send_delivery(self, wait: bool = False) -> bool:
        """Prepara los archivos marcados y los comparte sin marca, con la ventana de siempre."""
        if not self.doc or not self._d_shown or not self._d_picked_profiles():
            return False
        if self.doc["privacy"]["sensitive"]:
            self._warn(DV.SENSITIVE_DRIVE)
            return False
        drive = self._d_drive()
        if drive is None:
            self._warn(NO_DRIVE)
            return False
        res = self._d_dialog("delivery", self._d_shown, "Compartir la entrega")
        if not res:
            return False
        doc = self.doc

        def then(e, msg):
            if not self._confirm("\n".join(msg) + "\n\nSalen sin marca y a su tamaño. ¿Subirlos a tu Drive y "
                                                  "compartirlos?"):
                return
            self._d_job(lambda pr, _c: DV.publish_delivery(drive, self.cfg, doc, e, res.get("name", ""),
                                                           res.get("days", "default"), res.get("comments", True),
                                                           lambda a, b, *_: pr(a, b)),
                        "delivery", len(e["files"]), self._d_delivery_done, wait, "Subiendo la entrega…")
        return self.make_delivery(wait, then)

    def _d_delivery_done(self, out: dict) -> None:
        self._changed("Compartir la entrega")
        self.save_now()
        self._d_state()
        self._refresh_dashboard()
        self._refresh_privacy()
        if out.get("stop"):
            self._warn("No se ha compartido:\n" + out["stop"])
            return
        QGuiApplication.clipboard().setText(out["url"])
        self._info("Entrega compartida. El enlace está copiado: pégalo en el mensaje al cliente.")

    def open_delivery(self) -> None:
        e = self._d_last()
        if e:
            folder = os.path.dirname(os.path.dirname(e["files"][0]["path"]))
            if os.path.isdir(folder):
                QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
            else:
                self._warn(f"No se encuentra la carpeta:\n{folder}")


def _until(rec: dict) -> str:
    st = rec["status"]
    if st["days_left"] is None:
        return {"none": "Sin caducidad.", "pending": "Pendiente de quitar el acceso."}.get(st["state"], st["label"])
    n = st["days_left"]
    return "Caducado." if st["state"] == "expired" else f"Caduca en {n} día{'s' if n != 1 else ''}."
