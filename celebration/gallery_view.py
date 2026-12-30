"""Página «Galería» de CELEBRATION STUDIO (Qt): lo elegido, a los novios o a quien toque. Lógica en
`celebration.delivery`; la ventana de compartir es la común (`share_ui.ShareDialog`).

Antes de enviar: qué sale, qué no y por qué, y las fotos dudosas (en su momento está alguien que no da permiso). Se
pulsan aquellas en las que esa persona aparece y se confirma que en las demás no; hasta entonces no se envía nada.
`drive_factory` y `share_dialog` se sustituyen en las pruebas: ninguna llama a Drive de verdad."""
from __future__ import annotations

import copy
import datetime as dt
import os

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLineEdit, QListWidget, QProgressDialog, QPushButton,
                               QVBoxLayout, QWidget)

import celebration.delivery as CD
import celebration.thumbs as CT
import theme
import ui as UI
import workspaces.view_kit as VK
from textos import claro

NO_DRIVE = "Conecta Google Drive en Ajustes › Almacenamiento y nube para compartir."


def _n(n: int, one: str = "foto", many: str = "fotos") -> str:
    return f"{n} {one if n == 1 else many}"


class _Job(QThread):
    progress = Signal(int, int)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.result, self.error, self.stop = fn, None, "", False

    def run(self) -> None:
        try:
            self.result = self.fn(lambda a, b: self.progress.emit(a, b), lambda: self.stop)
        except Exception as e:  # noqa: BLE001 — se enseña; lo compartido a medias lo apunta quien lo sube
            self.error = str(e) or type(e).__name__


class GallerySection(QObject):
    drive_factory = None          # pruebas: función que da el Drive simulado
    share_dialog = None           # pruebas: función(datos) → resultado de la ventana, o None si se cancela

    def __init__(self, view):
        super().__init__(view)
        self.v = view
        self.sel = view.selection
        self.sync = False
        self.job: _Job | None = None
        self.rows: list = []
        self.plan: dict = {"ok": [], "out": [], "doubt": [], "notes": []}
        self.shows: dict = {}                # persona → claves marcadas «aquí sale», aún sin confirmar
        self.now: tuple | None = None
        self.found: list = []
        self.doc_id = ""
        self.page = self._build()
        self.sel.loaded.connect(self._loaded)

    @property
    def doc(self) -> dict | None:
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _build(self) -> QWidget:
        page = VK.Page("Galería", "Las fotos elegidas, en copias reducidas y con marca de agua, para que las vean y "
                                  "digan cuáles quieren. Los originales no se tocan.")
        self.b_send = page.primary("Enviar la galería…", "send")
        self.b_send.clicked.connect(lambda: self.send())
        self.c_ok, side = page.row("Salen", "", stretches=(5, 4))
        side.setObjectName("")
        side.lay.setContentsMargins(0, 0, 0, 0)
        side.lay.setSpacing(14)

        def box(title):
            return side.add(VK.Card(title))
        card = box("Qué se envía")
        self.count = card.add(VK.note("", "muted"))
        self.count.setStyleSheet(f"color: {theme.TEXT_STRONG}; font-weight: 600;")
        row = QHBoxLayout()
        self.way = {}
        grp = QButtonGroup(self)
        for k, t in CD.WAYS.items():
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False: self.refresh())
            grp.addButton(b)
            row.addWidget(b)
            self.way[k] = b
        self.way["link"].setChecked(True)
        row.addStretch(1)
        card.add(row)
        self.mails = QLineEdit()
        self.mails.setPlaceholderText("Correos, separados por comas")
        card.add(self.mails)
        self.way_note = card.add(VK.note("", "muted"))
        self.b_sel = VK.button("Ir a Selección", "ghost")
        self.b_sel.clicked.connect(lambda: self.v.show_section("selection"))
        card.add(self._line(self.b_sel))
        self.notes = card.add(VK.note("", "warn"))
        self.doubts = QVBoxLayout()
        self.doubts.setSpacing(16)
        side.add(self.doubts)
        self.c_out = box("No salen")
        self.out = self.c_out.add(VK.note("", "muted"))
        self.b_forget = VK.button("Volver a revisar quién sale", "ghost", "undo")
        self.b_forget.clicked.connect(self.forget)
        self.c_out.add(self._line(self.b_forget))
        self.c_link = box("Galería compartida")
        self.link = self.c_link.add(VK.note("", "muted"))
        self.stale = self.c_link.add(VK.note("", "warn"))
        self.b_copy = VK.button("Copiar el enlace", "ghost", "paste")
        self.b_copy.clicked.connect(self.copy_link)
        self.b_close = VK.button("Quitar el acceso", "ghost", "lock", "Nadie podrá abrirla; aquí no se borra nada")
        self.b_close.clicked.connect(lambda: self.close())
        self.b_links = VK.button("Enlaces compartidos ›", "ghost", None, "Todo lo que has compartido, y su caducidad")
        self.b_links.clicked.connect(self._open_links)
        self.c_link.add(self._line(self.b_copy, self.b_close, self.b_links))
        self.c_ans = box("Lo que contestan")
        self.a_note = self.c_ans.add(VK.note("", "muted"))
        self.ans = QListWidget()
        self.ans.setObjectName("list")
        self.ans.setWordWrap(True)
        self.ans.setFixedHeight(130)
        self.ans.currentRowChanged.connect(lambda _i: self._answer_buttons())
        self.c_ans.add(self.ans)
        self.b_look = VK.button("Buscar respuestas", "ghost", "refresh")
        self.b_look.clicked.connect(lambda: self.collect())
        self.b_all = VK.button("Marcar todas las que eligen", "ghost", "check",
                               "Solo las que lo dicen claramente; lo dudoso se queda por decidir")
        self.b_all.clicked.connect(self.accept_all)
        self.b_yes = VK.button("Es una elegida", "ghost", "star")
        self.b_yes.clicked.connect(lambda: self.decide("select"))
        self.b_change = VK.button("Pide un cambio", "ghost", "edits")
        self.b_change.clicked.connect(lambda: self.decide("retouch"))
        self.b_no = VK.button("Descartar el comentario", "ghost", "x")
        self.b_no.clicked.connect(lambda: self.decide("dismiss"))
        self.c_ans.add(self._line(self.b_look, self.b_all, self.b_yes, self.b_change, self.b_no))
        side.lay.addStretch(1)
        self.grid = CT.PhotoGrid(self.sel.thumbs, theme.ACCENT, 190)
        self.c_ok.add(self.grid)
        self.c_ok.lay.addStretch(1)
        return page

    @staticmethod
    def _line(*ws) -> UI.FlowLayout:
        h = UI.FlowLayout()                    # los que no caben siguen debajo
        for w in ws:
            h.addWidget(w)
        return h

    # ------------------------------------------------------------------ leer y pintar
    def cur_way(self) -> str:
        return next(k for k, b in self.way.items() if b.isChecked())

    def reload(self) -> None:
        """Al entrar: la Selección lee lo de Events (en su hilo) y avisa."""
        if self.doc is not None:
            if self.doc["id"] != self.doc_id:
                self.doc_id, self.shows = self.doc["id"], {}
                last = self.doc["galleries"][-1] if self.doc["galleries"] else {}
                self.way[last.get("way") if last.get("way") in CD.WAYS else "link"].setChecked(True)
                self.mails.setText(", ".join(last.get("people") or [c["email"] for c in self.doc["contacts"]
                                                                    if c["email"]][:2]))
            self.sel.reload()

    def _loaded(self) -> None:
        if self.v.frame.current() == "gallery":
            self.refresh()

    @staticmethod
    def _cap(r: dict) -> str:
        return f"{r['title'].replace(r['name'], r['stem'], 1)} · {r['label'][3:-len(r['stem']) - 4]}"

    def refresh(self) -> None:
        d = self.doc
        if d is None:
            return
        way = self.cur_way()
        self.rows = CD.rows(d, self.sel.photos, self.sel.assigned, self.sel._kinds())
        p = self.plan = CD.plan(self.v.cfg, d, self.rows, way)
        n, k = len(p["ok"]), len({r["key"] for _w, rs in p["doubt"] for r in rs})
        self.count.setText(" · ".join([_n(len(self.rows), "elegida", "elegidas")] + (
            [f"{'sale' if n == 1 else 'salen'} {n}"] + ([f"{k} por revisar"] if k else []) +
            ([f"no {'sale' if len(p['out']) == 1 else 'salen'} {len(p['out'])}"] if p["out"] else []) if self.rows else ["elige antes las fotos en «Selección»"])))
        self.b_sel.setVisible(not self.rows)
        self.mails.setVisible(way == "mail")
        self.way_note.setText("Solo la abren esas personas, con su cuenta. Vale como entrega privada para quien no quiere "
                              "que se publique su imagen. Siempre con marca de agua." if way == "mail" else
                              "La abre cualquiera que tenga el enlace, también si lo reenvían.")
        import celebration.photos as CPH
        self.lost = CPH.lost_text(d)                     # sin una carpeta no se sabe qué sobra: no se toca lo compartido
        self.notes.setText("\n".join("• " + t for t in ([self.lost] if self.lost else []) + p["notes"]))
        self.notes.setVisible(bool(self.lost) or bool(p["notes"]) and bool(self.rows))
        self._fill_doubts()
        by: dict = {}
        for r, why in p["out"]:
            by.setdefault(why, []).append(r["title"])
        self.out.setText("\n".join(f"{why} ({_n(len(x))}: {', '.join(x[:6])}{'…' if len(x) > 6 else ''})"
                                   for why, x in by.items()))
        said = any(r["key"] in d["who"] for r in self.rows)
        self.b_forget.setVisible(said)
        self.out.setVisible(bool(by))
        self.c_out.setVisible(bool(by) or said)
        self.c_out.title.setText("NO SALEN" if by else "YA REVISADAS")
        love = CD.hearts(self.rows)
        self.grid.set_tiles([CT.Tile(r["key"], r["thumb"], "chosen", ("♥ " if r["key"] in love else "") + self._cap(r),
                                     actions=False) for r in p["ok"]])
        self.c_ok.setVisible(n > 0)
        self._fill_link()
        self._fill_answers(len(love))
        self.b_send.setText("Poner al día la galería…" if self.now and self.now[1].get("way", way) == way else
                            "Enviar la galería…")
        self.b_send.setEnabled(n > 0 and k == 0 and self.job is None and not self.lost)
        self.b_send.setToolTip(self.lost or ("Antes, revisa las fotos dudosas" if k else ""))

    def _fill_doubts(self) -> None:
        VK.clear_layout(self.doubts)
        for who, rs in self.plan["doubt"]:
            pid = who["id"]
            marks = self.shows.setdefault(pid, set())
            marks &= {r["key"] for r in rs}
            c = VK.Card(f"¿Sale {who['name']}?")
            import celebration.model as CM
            state = CM.CONSENT_TEXT[CM.consent_state(who)]
            state = state[0].lower() + state[1:]
            if CD.why_not(who, self.cur_way()) != "no da permiso":
                state = "es menor y falta su permiso firmado (se apunta en Privacidad)"
            c.add(VK.note(f"{who['name']} · {state}. Está en el momento de "
                          f"{'esta' if len(rs) == 1 else 'estas'} {_n(len(rs))}. Pulsa aquellas en las que aparece: no "
                          "se enviarán.", "warn"))
            g = CT.PhotoGrid(self.sel.thumbs, theme.DANGER, 150)
            c.add(g)
            self.doubts.addWidget(c)
            b = VK.button("", "ghost", "check")

            def paint(g=g, rs=rs, marks=marks, b=b, name=who["name"]):
                g.set_tiles([CT.Tile(r["key"], r["thumb"], "proposed" if r["key"] in marks else "plain",
                                     "Aquí sale" if r["key"] in marks else self._cap(r), actions=False) for r in rs])
                left = len(rs) - len(marks)
                b.setText(f"{name} no sale en ninguna" if not marks else
                          f"{name} sale en {len(marks)}" + (f" y no en las otras {left}" if left else ""))

            def toggle(key, marks=marks, paint=paint):
                marks.symmetric_difference_update({key})
                paint()
            g.opened.connect(toggle)
            b.clicked.connect(lambda _=False, i=pid, rs=rs: self.reviewed(i, [r["key"] for r in rs]))
            c.add(self._line(b))
            paint()

    def reviewed(self, pid: str, keys: list) -> None:
        marks = self.shows.pop(pid, set())
        CD.answer(self.doc, [k for k in keys if k in marks], pid, True)
        CD.answer(self.doc, [k for k in keys if k not in marks], pid, False)
        self.v._changed("Decir quién sale")
        self.refresh()

    def forget(self) -> None:
        for r in self.rows:
            self.doc["who"].pop(r["key"], None)
        self.v._changed("Volver a revisar quién sale")
        self.refresh()

    def _fill_link(self) -> None:
        self.now = CD.shared_now(self.v.cfg, self.doc)
        past = bool(CD.links(self.v.cfg, self.doc))
        self.c_link.setVisible(past)
        for w in (self.b_copy, self.b_close, self.stale):
            w.setVisible(self.now is not None)
        if self.now is None:
            self.link.setText("Acceso quitado: ya no se puede abrir.")
            return
        rec, g = self.now
        until = rec["status"]["expires"]
        self.link.setText(f"«{rec['title']}» · {_n(len(g.get('photos') or []))} · " +
                          ("por correo a " + ", ".join(g.get("people") or []) if rec["kind"] == "private" else
                           "con enlace") +
                          (f" · hasta el {dt.datetime.fromtimestamp(until):%d/%m/%Y}" if until else " · sin caducidad") +
                          (" · pendiente de quitar el acceso" if rec["status"]["state"] == "pending" else ""))
        self.b_copy.setVisible(bool(rec.get("url")))
        way = g.get("way", "mail" if rec["kind"] == "private" else "link")
        ok = self.plan["ok"] if way == self.cur_way() else CD.plan(self.v.cfg, self.doc, self.rows, way)["ok"]
        new, gone = (0, 0) if self.lost else CD.changes(g, ok)
        bits = ([f"{_n(gone, 'foto compartida ya no debería', 'fotos compartidas ya no deberían')} estar"] if gone else
                []) + ([f"{_n(new, 'foto', 'fotos')} sin enviar"] if new else [])
        text = [" y ".join(bits) + ". Pon al día la galería" + (" o quita el acceso." if gone else ".")] if bits else []
        ed = CD.edited(g, ok)
        if ed:
            love = len(CD.hearts(ed))
            text.append(f"Has editado {_n(len(ed))} después de {'enviarla' if len(ed) == 1 else 'enviarlas'}" +
                        (f", {'una' if love == 1 else love} con ♥" if love else "") + ": lo que han visto es lo de antes. Pon al día "
                        "la galería si quieres que lo vean.")
        self.stale.setText("\n".join(text))
        self.stale.setVisible(bool(text))

    # ------------------------------------------------------------------ enviar
    def _drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        import module_share_ui as MSU
        return MSU._drive(self.v.cfg)

    def _dialog(self, mail: bool) -> dict | None:
        rs = self.plan["ok"]
        if self.share_dialog is not None:
            return self.share_dialog({"count": len(rs), "mail": mail, "name": self.doc["name"]})
        import share_ui as SU
        from collab.transport import person_share as PSH
        ims = [im for im in (SU.qimage_rgb(QImage(r["thumb"])) for r in rs[:7] if r["thumb"]) if im is not None]
        dlg = SU.ShareDialog(self.page, "gallery", self.doc["name"], len(rs), ims, self.v.cfg,
                             PSH.PROFILE if mail else "", title="Galería por correo" if mail else "Compartir la galería",
                             only_marked=mail)
        return dlg.result if dlg.exec() == QDialog.Accepted else None

    def _start(self, fn, n: int, label: str, done) -> None:
        """En un hilo con progreso y Cancelar (en las pruebas, `sync`, aquí mismo). `done(resultado, error)`."""
        if self.job is not None:
            return
        j = self.job = _Job(fn)
        if self.sync:
            j.run()
            self.job = None
            done(j.result, j.error)
            return
        dlg = QProgressDialog(label, "Cancelar", 0, max(2, n), self.page)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        j.progress.connect(lambda a, _b: dlg.setValue(a))
        dlg.canceled.connect(lambda: setattr(j, "stop", True))

        def fin():
            self.job = None
            dlg.close()
            dlg.deleteLater()
            done(j.result, j.error)
        j.finished.connect(fin)
        j.start()

    def send(self) -> None:
        d, way = self.doc, self.cur_way()
        self.refresh()                                   # los permisos, como están ahora
        if d is None or not self.plan["ok"] or self.plan["doubt"]:
            return
        people = None
        try:
            if way == "mail":
                people = CD.people_from(self.mails.text(), d)
        except CD.NotAllowed as e:
            self.v._info(claro(e))
            return
        res = self._dialog(way == "mail")
        if not res:
            return
        n = len(self.plan["ok"])
        base = sum(CD.finished(r)[0] == "base" for r in self.plan["ok"])
        lines = [("Sale " if n == 1 else "Salen ") + _n(n) + (" por correo a " + ", ".join(p["email"] for p in people)
                                                               if people else " con un enlace") + ", en copias reducidas."]
        lines += [f"{_n(base)} sin editar todavía: con el revelado de partida."] if base else []
        lines += [f"No {'sale' if len(self.plan['out']) == 1 else 'salen'} {len(self.plan['out'])}."] \
            if self.plan["out"] else []
        lines += self.plan["notes"]
        if self.now and self.now[0]["origin_ref"] != CD.ref_of(d, way):
            lines.append("La galería que tienes abierta por el otro camino se cierra.")
        if not self.v._ask("\n".join(lines) + "\n\n¿Subirlas a tu Drive y compartirlas?"):
            return
        drive = self._drive()
        if drive is None:
            self.v._info(NO_DRIVE)
            return
        prof = res.get("profile", "")
        if res.get("mark_scope") == "always":
            from collab.transport import protection_prefs as PPF
            PPF.set_default(self.v.cfg, "gallery", prof)
        snap, rows, cfg = copy.deepcopy(d), list(self.rows), self.v.cfg
        self._start(lambda pr, ca: CD.publish(drive, cfg, snap, rows, way, people, res.get("name", ""), prof,
                                              res.get("days", "default"), pr, ca),
                    2 * n, "Preparando y subiendo la galería…", lambda out, err: self._sent(d, way, out, err))

    def _sent(self, d: dict, way: str, out: dict | None, err: str) -> None:
        if out:
            CD.record(d, out["entry"])
            if d is self.doc:
                self.v._changed("Enviar la galería")
                self.v.save_now()
            else:                                        # se abrió otra celebración mientras subía
                import celebration.store as CS
                CS.save(self.v.cfg, d)
        if self.doc is not None:
            self.refresh()
        if err:
            self.v._info("No se ha enviado:\n" + err)
        elif out.get("url"):
            QGuiApplication.clipboard().setText(out["url"])
            self.v._info("Galería enviada. El enlace está copiado: pégalo en el mensaje.")
        else:
            self.v._info("Galería enviada por correo a " + ", ".join(out.get("people") or []) + ".")

    def copy_link(self) -> None:
        if self.now and self.now[0].get("url"):
            QGuiApplication.clipboard().setText(self.now[0]["url"])
            self.v.saved_lbl.setText("Enlace copiado")

    def close(self) -> None:
        if not self.now:
            return
        rec = self.now[0]
        if not self.v._ask(f"¿Quitar el acceso a «{rec['title']}»? Nadie podrá abrirla. Tus archivos y lo que han "
                           "contestado siguen aquí."):
            return
        drive = self._drive()
        if drive is None:
            self.v._info(NO_DRIVE + " Hasta entonces el acceso sigue abierto.")
            return

        def done(_out, err):
            self.refresh()
            self.v._info("No se ha podido quitar todavía; queda pendiente y se volverá a intentar:\n" + err if err else
                         "Acceso quitado: ya no se puede abrir.")
        cfg = self.v.cfg
        self._start(lambda _p, _c: CD.close(cfg, drive, rec), 2, "Quitando el acceso…", done)

    def _open_links(self) -> None:
        import settings_link as SL
        if not SL.open_links():
            self.v._info("«Enlaces compartidos» se abre desde la ventana principal de PhootFlow.")

    # ------------------------------------------------------------------ respuestas
    def _fill_answers(self, love: int) -> None:
        from collab import inbox as IB
        self.found = CD.answers(self.v.cfg, self.doc)
        past = not self.c_link.isHidden()
        self.c_ans.setVisible(past)
        self.ans.clear()
        names = {os.path.normcase(r["path"]): r["title"] for r in self.rows}
        for it in self.found:
            seems = {IB.SELECT: "parece que la eligen", IB.RETOUCH: "parece que piden un cambio"}.get(
                it["suggestion"], "sin decidir")
            name = names.get(os.path.normcase(it["path"] or ""), os.path.basename(it["path"] or "") or it["title"])
            self.ans.addItem(f"{name} · {it['author'] or 'Cliente'}: "
                             f"«{it['text']}» · {seems}")
        self.a_note.setText(f"{len(self.found)} por decidir · ♥ {_n(love, 'elegida', 'elegidas')} por ellos. Comentan "
                            "en Drive y nada cambia hasta que lo confirmas.")
        self.ans.setVisible(bool(self.found))
        self.b_all.setVisible(any(x["suggestion"] == IB.SELECT and x["path"] for x in self.found))
        self.b_look.setEnabled(self.now is not None)
        self._answer_buttons()

    def _answer_buttons(self) -> None:
        for b in (self.b_yes, self.b_change, self.b_no):
            b.setVisible(bool(self.found))
            b.setEnabled(0 <= self.ans.currentRow() < len(self.found))

    def collect(self) -> None:
        drive = self._drive()
        if drive is None:
            self.v._info(NO_DRIVE)
            return
        from collab.transport import drive_inbox as DI

        def done(out, err):
            self.refresh()
            bad = err or "\n".join(map(str, (out or {}).get("errors") or []))
            if bad:
                self.v._info("No se ha podido mirar todo:\n" + bad)
            else:
                self.v.saved_lbl.setText(f"{_n(len(self.found), 'respuesta', 'respuestas')} por decidir"
                                         if self.found else "Nada nuevo")
        cfg = self.v.cfg
        self._start(lambda _p, _c: DI.collect(drive, cfg), 2, "Buscando lo que han comentado…", done)

    def decide(self, action: str) -> None:
        i = self.ans.currentRow()
        if 0 <= i < len(self.found):
            try:
                CD.decide(self.v.cfg, self.found[i]["id"], action)
            except (ValueError, OSError) as e:
                self.v._info(claro(e))
            self.refresh()

    def accept_all(self) -> None:
        n = CD.confirm_chosen(self.v.cfg, self.doc)
        self.refresh()
        self.v.saved_lbl.setText(f"♥ {_n(n, 'marcada', 'marcadas')}")

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop = True
            self.job.wait(5000)
