"""Páginas «Galería» y «Entrega» de NIGHTLIFE (Qt): una para cada persona, con la misma lista «Para quién» a la izquierda.
Lógica en `nightlife.delivery`; la ventana de compartir es la común (`share_ui.ShareDialog`)."""
from __future__ import annotations

import copy
import datetime as dt
import os

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QScrollArea, QVBoxLayout, QWidget)

import celebration.thumbs as CT
import nightlife.delivery as ND
import nightlife.hub as NH
import nightlife.model as NM
import nightlife.privacy as NV
import theme
import workspaces.view_kit as VK
from workspaces import photo_delivery as FD
from workspaces import registry as R
from textos import claro

SHOWN = 10                   # fotos que se enseñan en «Entrega»: es un recordatorio, no la selección


class _Row(QFrame):
    """Una persona de la lista."""
    picked = Signal(str)

    def __init__(self, r: dict, count: int, state: str, color: str, on: bool, accent: dict):
        super().__init__()
        self.rid = r["id"]
        self.setObjectName("nightRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"{r['name']}, {count} fotos, {state}")
        lit = theme.per_theme({t: VK.mix(accent["color"], theme.of("SURFACE", t), VK.ACTIVE_ALPHA) for t in theme.THEMES})       # el de cada aspecto, para el cambio
        self.setStyleSheet("QFrame#nightRow { border-radius: 8px; border-left: 2px solid "
                           f"{accent['color'] if on else 'transparent'}; background: {lit if on else 'transparent'}; }}"
                           f"QFrame#nightRow:focus {{ border: 1px solid {accent['color']}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 8, 8)
        kind = QLabel(ND.KINDS[r["kind"]])
        kind.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        h.addLayout(NH.card_row(kind, NH.strong(r["name"]), VK.note(r["note"])), 1)
        n, st = NH.strong(str(count)), QLabel(state)
        st.setStyleSheet(f"color: {color}; font-size: 11px;")
        for w in (n, st):
            w.setAlignment(Qt.AlignRight)
            w.setWordWrap(False)
        h.addLayout(NH.card_row(n, st))

    def mousePressEvent(self, _e) -> None:
        self.picked.emit(self.rid)

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.picked.emit(self.rid)
        else:
            super().keyPressEvent(e)


class People(QWidget):
    def __init__(self, sec: "ShareSection"):
        super().__init__()
        self.sec = sec
        self.setFixedWidth(250)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 24, 6, 12)
        v.addWidget(NH.strong("Para quién", size=15))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lv = QVBoxLayout(body)
        lv.setContentsMargins(0, 0, 6, 0)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        lv.addLayout(self.rows)
        self.b_add = VK.button("Añadir a alguien", "ghost", "plus")
        self.b_add.clicked.connect(sec.add_person)
        self.b_del = VK.button("Quitar de la lista", "ghost", "x", "Solo a quien añadiste tú")
        self.b_del.clicked.connect(sec.remove_person)
        lv.addLayout(NH.line(self.b_add))
        lv.addLayout(NH.line(self.b_del))
        lv.addStretch(1)
        area.setWidget(body)
        v.addWidget(area, 1)
        v.addWidget(VK.note("Los nombres y las horas vienen de «Evento».", "faint"))

    def fill(self, items: list) -> None:
        VK.clear_layout(self.rows)
        acc = VK.active_colors(R.get("nightlife"))
        for r, n, state, color in items:
            w = _Row(r, n, state, color, r["id"] == self.sec.rid, acc)
            w.picked.connect(self.sec.pick)
            self.rows.addWidget(w)
            w.show()                                    # ya, no en la vuelta siguiente: al rehacerla parpadeaba vacía
        self.b_del.setVisible(any(r["id"] == self.sec.rid and r["kind"] == "other" for r, *_x in items))


class ShareSection(QObject):
    def __init__(self, view, hub: NH.Hub):
        super().__init__(view)
        self.v, self.h = view, hub
        self.accent = NH.color()
        self.rid = ""
        self.doc_id = ""
        self.opts: dict = {}               # persona → lo elegido en «Cambiar…» (marca, caducidad, nombre)
        self.scope: dict = {}
        self.rows: list = []
        self.plan: dict = {"ok": [], "out": [], "doubt": [], "notes": []}
        self.now: tuple | None = None
        self.found: list = []
        self.people = [People(self), People(self)]
        self.gallery, self.delivery = self._wrap(0, self._gallery()), self._wrap(1, self._delivery())
        hub.loaded.connect(self.refresh)

    @property
    def doc(self):
        return self.v.doc

    @property
    def r(self) -> dict | None:
        return ND.recipient(self.doc, self.rid) if self.doc else None

    def _wrap(self, i: int, page: QWidget) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.people[i])
        h.addWidget(page, 1)
        return w

    # ------------------------------------------------------------------ construcción
    def _gallery(self) -> QWidget:
        page = self.g_page = VK.Page("Galería", "Copias reducidas, para que elija cuáles quiere")
        self.b_send = page.primary("Enviar la galería…", "send")
        self.b_send.clicked.connect(lambda: self.send())
        self.g_empty = page.add(VK.note("", "empty"))
        c = self.c_what = page.card("Qué se envía")
        self.count = c.add(NH.strong())
        grp = QButtonGroup(self)
        self.way = {k: NH.chip(t, grp) for k, t in ND.WAYS.items()}
        for b in self.way.values():
            b.clicked.connect(lambda _=False: self.refresh())
        self.way["link"].setChecked(True)
        c.add(NH.line(*self.way.values()))
        self.mails = QLineEdit()
        self.mails.setPlaceholderText("Correos, separados por comas")
        self.mails.editingFinished.connect(self._mails_done)
        c.add(self.mails)
        self.way_note = c.add(VK.note(""))
        self.notes = c.add(VK.note("", "warn"))
        c = self.c_doubt = NH.frame(page.card(), theme.WARN)
        self.d_text = c.add(VK.note(""))
        self.d_text.setTextFormat(Qt.RichText)
        self.d_grid = CT.PhotoGrid(self.h.thumbs, theme.WARN, 130)
        self.d_grid.opened.connect(lambda k: self.answer([k], False))
        self.d_area = c.add(NH.scrolled(self.d_grid, 240))
        yes, no = VK.button("Enviarlas", "ghost", "check"), VK.button("Dejarlas fuera", "ghost", "x")
        yes.clicked.connect(lambda: self.answer(None, True))
        no.clicked.connect(lambda: self.answer(None, False))
        c.add(NH.line(yes, no))
        c = self.c_ans = page.card("Lo que contesta")
        self.a_note = c.add(VK.note(""))
        self.ans = QListWidget()
        self.ans.setObjectName("list")
        self.ans.setWordWrap(True)
        self.ans.setFixedHeight(120)
        self.ans.currentRowChanged.connect(lambda _i: self._answer_buttons())
        c.add(self.ans)
        self.b_look = VK.button("Buscar respuestas", "ghost", "refresh")
        self.b_look.clicked.connect(self.collect)
        self.b_yes_all = VK.button("Marcar todas las que elige", "ghost", "check",
                                   "Solo las que lo dicen claramente; lo dudoso se queda por decidir")
        self.b_yes_all.clicked.connect(self.accept_all)
        self.b_one = [VK.button(t, "ghost", i) for t, i in (("La elige", "check"), ("Pide un cambio", "edits"),
                                                            ("Descartar el comentario", "x"))]
        for b, a in zip(self.b_one, ("select", "retouch", "dismiss")):
            b.clicked.connect(lambda _=False, a=a: self.decide(a))
        c.add(NH.line(self.b_look, self.b_yes_all, *self.b_one))
        c = self.c_link = page.card("Galería compartida")
        self.link = c.add(VK.note(""))
        self.stale = c.add(VK.note("", "warn"))
        self.b_copy = VK.button("Copiar el enlace", "ghost", "paste")
        self.b_copy.clicked.connect(self.copy_link)
        self.b_close = VK.button("Quitar el acceso", "ghost", "lock", "Nadie podrá abrirla; aquí no se borra nada")
        self.b_close.clicked.connect(lambda: self.close(self.now and self.now[0]))
        c.add(NH.line(self.b_copy, self.b_close))
        self.c_ok = page.card("Salen")
        self.grid = CT.PhotoGrid(self.h.thumbs, self.accent, 150)
        self.grid.asked.connect(lambda k, _p: self.answer([k], False))
        self.c_ok.add(self.grid)
        self.c_ok.add(VK.note("Con el botón derecho, dejas una fuera.", "faint"))
        c = self.c_out = page.card("No salen")
        self.out = c.add(VK.note(""))
        self.b_forget = VK.button("Volver a revisar", "ghost", "undo")
        self.b_forget.clicked.connect(self.forget)
        c.add(NH.line(self.b_forget))
        c = self.c_mark = page.card()
        self.mark = VK.note("")
        self.b_mark = VK.button("Cambiar…", "ghost")
        self.b_mark.clicked.connect(self.change)
        h = QHBoxLayout()
        h.addWidget(self.mark, 1)
        h.addWidget(self.b_mark)
        c.add(h)
        return page

    def _delivery(self) -> QWidget:
        page = self.d_page = VK.Page("Entrega", "Las fotos acabadas, a su medida")
        self.d_empty = page.add(VK.note("", "empty"))
        c = self.c_scope = page.card("Cuáles")
        grp = QButtonGroup(self)
        self.sc = {k: NH.chip(t, grp) for k, t in ND.SCOPES.items()}
        for k, b in self.sc.items():
            b.clicked.connect(lambda _=False, k=k: self._scope(k))
        c.add(NH.line(*self.sc.values()))
        self.sc_note = c.add(VK.note(""))
        self.sc_grid = CT.PhotoGrid(self.h.thumbs, self.accent, 120)
        c.add(self.sc_grid)
        c = self.c_use = page.card("Para qué son")
        self.uses = {}
        for k, u in ND.USES.items():
            b = QCheckBox(u["name"])
            b.setChecked(k == "full")
            b.toggled.connect(lambda _on: self._fill_folder())
            size = VK.note(u["size"])
            size.setWordWrap(False)
            h = QHBoxLayout()
            h.addWidget(b)
            h.addStretch(1)
            h.addWidget(size)
            c.add(h)
            self.uses[k] = b
        c = self.c_folder = page.card()
        self.f_title, self.f_note = c.add(NH.strong()), c.add(VK.note(""))
        self.f_warn = c.add(VK.note("", "warn"))
        self.b_make = VK.button("Preparar en una carpeta", "primary", "folder")
        self.b_make.clicked.connect(self.make)
        self.b_share = VK.button("Compartir la entrega…", "ghost", "send")
        self.b_share.clicked.connect(self.share)
        self.b_folder = VK.button("Abrir la carpeta", "ghost", "open")
        self.b_folder.clicked.connect(self._open_folder)
        self.b_dcopy = VK.button("Copiar el enlace", "ghost", "paste")
        self.b_dcopy.clicked.connect(self._copy_delivery)
        self.b_dclose = VK.button("Quitar el acceso", "ghost", "lock")
        self.b_dclose.clicked.connect(lambda: self.close(self._delivery_link()))
        c.add(NH.line(self.b_make, self.b_share))
        c.add(NH.line(self.b_folder, self.b_dcopy, self.b_dclose))
        return page

    # ------------------------------------------------------------------ para quién
    def pick(self, rid: str) -> None:
        self.rid = rid
        d = self.doc
        last = next((g for g in reversed(d["galleries"]) if g.get("who") == rid), {})
        self.way[last.get("way") if last.get("way") in ND.WAYS else "link"].setChecked(True)
        self.mails.setText(d["emails"].get(rid, "") or ", ".join(last.get("people") or []))
        self.refresh()

    def _mails_done(self) -> None:
        t = self.mails.text().strip()
        if self.doc and self.rid and self.doc["emails"].get(self.rid, "") != t:
            self.doc["emails"][self.rid] = t
            if not t:
                del self.doc["emails"][self.rid]
            self.v._changed("Correos", "emails." + self.rid)

    def add_person(self) -> None:
        name = self.v._ask_text("Añadir a alguien", "¿Cómo se llama? Le tocan las fotos que has elegido tú (★).")
        if name and self.doc is not None:
            rid = NM.new_id("r")
            self.doc["recipients"].append({"id": rid, "name": name[:120]})
            self.v._changed("Añadir a alguien")
            self.pick(rid)

    def remove_person(self) -> None:
        r = self.r
        if r is None or r["kind"] != "other":
            return
        if any(x["revoked_at"] is None for x in ND.links(self.h.cfg, self.doc, r["id"])):
            self.v._info(f"{r['name']} aún puede abrir lo que le has compartido. Quítale antes el acceso.")
            return
        self.doc["recipients"] = [x for x in self.doc["recipients"] if x["id"] != r["id"]]
        self.v._changed("Quitar de la lista")
        self.rid = ""
        self.refresh()

    def _state(self, r: dict, ps: list) -> tuple[str, str]:
        d, rid = self.doc, r["id"]
        live = ND.shared_now(self.h.cfg, d, rid)
        n = len(ND.chosen_by(self.h.cfg, d, rid)) if live or any(g.get("who") == rid for g in d["galleries"]) else 0
        if n:
            return f"ha elegido {n}", theme.OK
        if live:
            return "enviada", theme.OK
        said = d["said"].get(rid, {})
        if r["kind"] == "artist" and any(ND._posing(p) and p["key"] not in said for p in ps):
            return "por revisar", theme.WARN
        return "sin enviar", theme.MUTED

    # ------------------------------------------------------------------ pintar
    def refresh(self) -> None:
        d = self.doc
        if d is None:
            return
        if d["id"] != self.doc_id:
            self.doc_id, self.opts, self.scope, self.rid = d["id"], {}, {}, ""
        rs = ND.recipients(d, self.h.photos)
        if self.rid not in {r["id"] for r in rs}:
            self.rid = ""
            if rs:
                return self.pick(rs[0]["id"])
        items = []
        for r in rs:
            ps = ND.photos_for(d, self.h.photos, r, self.h.day)
            items.append((r, len(ps), *self._state(r, ps)))
            if r["id"] == self.rid:
                self.rows = ps
        for p in self.people:
            p.fill(items)
        r = self.r
        self.plan = ND.plan(self.h.cfg, d, r, self.rows) if r else {"ok": [], "out": [], "doubt": [], "notes": []}
        self._fill_gallery(r)
        self._fill_delivery(r)

    def _why_none(self, r: dict | None) -> str:
        if r is None:
            return "Pon en «Evento» la promotora, la sala o los artistas, o añade a alguien."
        if not self.h.photos:
            return "Todavía no hay fotos analizadas. Enlaza la sesión en «Fotos» y analízala en EVENTS."
        if r["kind"] == "artist":
            return ("Pon la hora de su actuación en «Evento»." if r["win"] is None else
                    "No hay fotos de su franja. " + NH.NP.clock_note(self.doc, self.h.photos, self.h.day))
        return "Marca con ★ en EVENTS (o ⚑ en STUDIO) las que quieras entregarle." if r["kind"] != "venue" else \
            "No hay fotos de escenario o ambiente."

    def _fill_gallery(self, r: dict | None) -> None:
        d, p, has = self.doc, self.plan, bool(self.rows)
        self.g_page.set_title(f"Galería para {r['name']}" if r else "Galería")
        self.g_empty.setText("" if has else self._why_none(r))
        self.g_empty.setVisible(not has)
        for c in (self.c_what, self.c_mark):
            c.setVisible(has)
        private = d["privacy"]["private"]
        if private:
            self.way["mail"].setChecked(True)
        self.way["link"].setEnabled(not private)
        way = self.cur_way()
        n, k = len(p["ok"]), len(p["doubt"])
        kind = {"artist": "de su actuación", "venue": "de escenario y ambiente"}.get(r["kind"] if r else "", "elegidas por ti")
        self.count.setText(" · ".join([f"{len(self.rows)} {kind}", f"{'sale' if n == 1 else 'salen'} {n}"] +
                                      ([f"{k} por revisar"] if k else [])))
        self.mails.setVisible(way == "mail")
        self.way_note.setText(ND.PRIVATE if private else "Solo la abren esas personas, con su cuenta. Siempre con marca de agua."
                              if way == "mail" else "La abre cualquiera que tenga el enlace, también si lo reenvían.")
        self.lost = NH.NP.lost_text(d)                    # sin una carpeta no se sabe qué sobra: no se toca lo compartido
        notes = ([self.lost] if self.lost else []) + p["notes"]
        self.notes.setText("\n".join("• " + t for t in notes))
        self.notes.setVisible(bool(notes))
        self.c_doubt.setVisible(k > 0)
        self.d_text.setText(f"<b style='color:{theme.WARN}'>{NH.n_photos(k)} por revisar.</b> Sale gente de cerca y no se sabe "
                            f"si es público. ¿{'La' if k == 1 else 'Las'} envías? Pulsa una para dejar fuera solo esa.")
        self.d_grid.set_tiles([CT.Tile(x["key"], x["thumb"], "plain", x["title"], actions=False) for x in p["doubt"]])
        self.grid.set_tiles([CT.Tile(x["key"], x["thumb"], "chosen", x["title"], actions=False) for x in p["ok"]])
        self.c_ok.setVisible(n > 0)
        by: dict = {}
        for x, why in p["out"]:
            by.setdefault(why, []).append(x["name"])
        self.out.setText("\n".join(f"{why} ({NH.n_photos(len(x))}: {', '.join(x[:6])}{'…' if len(x) > 6 else ''})"
                                   for why, x in by.items()))
        said = bool(d["said"].get(self.rid))
        self.c_out.setVisible(bool(by) or said)
        self.c_out.title.setText("NO SALEN" if by else "YA REVISADAS")
        self.b_forget.setVisible(said)
        self._fill_mark(way)
        self._fill_link(way)
        self._fill_answers()
        self.b_send.setText("Poner al día la galería…" if self.now else "Enviar la galería…")
        self.b_send.setEnabled(n > 0 and k == 0 and not self.lost)
        self.b_send.setToolTip(self.lost or ("Antes, revisa las fotos dudosas" if k else "" if n else "No hay ninguna foto que pueda salir"))

    def _fill_mark(self, way: str) -> None:
        import protection.profiles as PF
        import share_core as SC
        from collab.transport import person_share as PSH
        from collab.transport import protection_prefs as PPF
        o = self.opts.get((self.rid, way), {})
        prof = PF.get(PPF.NO_MARK if o.get("mark_scope") else o.get("profile") or (PSH.PROFILE if way == "mail" else SC.default_profile("gallery", self.h.cfg)),
                      self.h.cfg)
        days = o.get("days", "default")
        days = SC.default_days("private" if way == "mail" else "gallery", self.h.cfg) if days == "default" else days
        self.mark.setText(("Con tu marca de agua" if PPF.marked(prof) else "Sin marca de agua") +
                          f" y a {min(int(prof.get('max_px') or ND.GALLERY_PX), ND.GALLERY_PX)} px. " +
                          (f"Caduca a los {days} días." if days else "Sin caducidad."))

    def _fill_link(self, way: str) -> None:
        self.now = ND.shared_now(self.h.cfg, self.doc, self.rid) if self.rid else None
        self.c_link.setVisible(self.now is not None)
        if self.now is None:
            return
        rec, g = self.now
        until, state = rec["status"]["expires"], rec["status"]["state"]
        self.link.setText(f"«{rec['title']}» · {NH.n_photos(len(g.get('photos') or []))} · " +
                          ("por correo a " + ", ".join(g.get("people") or []) if rec["kind"] == "private" else "con enlace") +
                          (f" · hasta el {dt.datetime.fromtimestamp(until):%d/%m/%Y}" if until else " · sin caducidad") +
                          (" · pendiente de quitar el acceso" if state == "pending" else ""))
        self.b_copy.setVisible(bool(rec.get("url")))
        old, ok = set(g.get("photos") or []), {x["key"] for x in self.plan["ok"]}
        gone, new = (0, 0) if self.lost else (len(old - ok), len(ok - old))
        bits = ([f"{gone} de las enviadas ya no {'debería' if gone == 1 else 'deberían'} estar"] if gone else []) + \
            ([f"{new} sin enviar"] if new else [])
        text = [" y ".join(bits) + ". Pon al día la galería" + (" o quita el acceso." if gone else ".")] if bits else []
        ed = ND.edited(g, self.plan["ok"])
        if ed:
            text.append(f"Has editado {NH.n_photos(len(ed))} después de {'enviarla' if len(ed) == 1 else 'enviarlas'}: lo que han "
                        "visto es lo de antes. Pon al día la galería si quieres que lo vean.")
        self.stale.setText("\n".join(text))
        self.stale.setVisible(bool(text))

    # ------------------------------------------------------------------ revisar y enviar
    def cur_way(self) -> str:
        return ND.way_of(self.doc, next(k for k, b in self.way.items() if b.isChecked()))

    def answer(self, keys, go: bool) -> None:
        ND.answer(self.doc, self.rid, keys or [x["key"] for x in self.plan["doubt"]], go)
        self.v._changed("Enviarlas" if go else "Dejarlas fuera")
        self.refresh()

    def forget(self) -> None:
        self.doc["said"].pop(self.rid, None)
        self.v._changed("Volver a revisar")
        self.refresh()

    def _dialog(self, kind: str, count: int, thumbs: list, mail: bool = False, **kw) -> dict | None:
        name = f"{self.doc['name']} · {self.r['name']}"
        if self.h.share_dialog is not None:
            return self.h.share_dialog({"kind": kind, "count": count, "mail": mail, "name": name})
        import share_ui as SU
        from collab.transport import person_share as PSH
        ims = [im for im in (SU.qimage_rgb(QImage(t)) for t in thumbs[:7] if t) if im is not None]
        dlg = SU.ShareDialog(self.v, kind, name, count, ims, self.h.cfg, PSH.PROFILE if mail else "", only_marked=mail, **kw)
        return dlg.result if dlg.exec() == QDialog.Accepted else None

    def change(self) -> None:
        way = self.cur_way()
        res = self._dialog("gallery", len(self.plan["ok"]), [x["thumb"] for x in self.plan["ok"]], way == "mail",
                           title="Galería")
        if res:
            self.opts[(self.rid, way)] = res
            self._fill_mark(way)

    def send(self) -> None:
        self.refresh()                                   # los permisos, como están ahora
        d, r, way, p = self.doc, self.r, self.cur_way(), self.plan
        if not p["ok"] or p["doubt"]:
            return
        self._mails_done()
        people = None
        try:
            if way == "mail":
                people = ND.people_from(self.mails.text(), r["name"])
        except ND.NotAllowed as e:
            self.v._info(claro(e))
            return
        n, o = len(p["ok"]), self.opts.get((r["id"], way), {})
        to = "por correo a " + ", ".join(x["email"] for x in people) if people else "con un enlace"
        lines = [f"Para {r['name']}: {NH.n_photos(n)} {to}. {self.mark.text()}"] + p["notes"]
        if p["out"]:
            lines.append(f"No {'sale' if len(p['out']) == 1 else 'salen'} {len(p['out'])}.")
        if self.now and self.now[0]["origin_ref"] != ND.ref_of(d, r["id"], way):
            lines.append("La galería abierta por el otro camino se cierra.")
        if not self.v._ask("\n".join(lines) + "\n\n¿Subirlas a tu Drive y compartirlas?"):
            return
        drive = self.h.drive()
        if drive is None:
            self.v._info(NH.NO_DRIVE)
            return
        from collab.transport import protection_prefs as PPF
        cfg, prof = self.h.cfg, PPF.NO_MARK if o.get("mark_scope") else o.get("profile", "")
        snap, rows = copy.deepcopy(d), list(self.rows)

        def done(out, err):
            if out:
                ND.record_gallery(d, out["entry"])
                NV.log(cfg, d, "gallery", f"{r['name']} · {'por correo' if way == 'mail' else 'con enlace'}", NH.n_photos(n))
                if o.get("mark_scope"):
                    PPF.mark_off(cfg, "gallery", o["mark_scope"], out["entry"]["ref"], out["entry"]["title"])
                self.h.keep(d, "Enviar la galería")
            self.refresh()
            if err:
                self.v._info("No se ha enviado:\n" + err)
            elif out.get("url"):
                QGuiApplication.clipboard().setText(out["url"])
                self.v._info("Galería enviada. El enlace está copiado: pégalo en el mensaje.")
            else:
                self.v._info(f"Galería enviada {to}.")
        self.h.start(lambda pr, ca: ND.publish(drive, cfg, snap, r, rows, way, people, o.get("name", ""), prof,
                                               o.get("days", "default"), pr, ca),
                     2 * n, "Preparando y subiendo la galería…", done)

    def copy_link(self) -> None:
        if self.now and self.now[0].get("url"):
            QGuiApplication.clipboard().setText(self.now[0]["url"])
            self.v.saved_lbl.setText("Enlace copiado")

    def close(self, rec: dict | None) -> None:
        if not rec or not self.v._ask(f"¿Quitar el acceso a «{rec['title']}»? Nadie podrá abrirlo. Tus archivos y lo que "
                                      "ha contestado siguen aquí."):
            return
        drive, cfg, d = self.h.drive(), self.h.cfg, self.doc
        if drive is None:
            self.v._info(NH.NO_DRIVE + " Hasta entonces el acceso sigue abierto.")
            return

        def done(_out, err):
            NV.log(cfg, d, "pending" if err else "close", rec["title"], "se volverá a intentar" if err else "")
            self.refresh()
            self.v._info("No se ha podido quitar todavía; queda pendiente y se volverá a intentar:\n" + err if err else
                         "Acceso quitado: ya no se puede abrir.")
        self.h.start(lambda _p, _c: FD.close(cfg, drive, rec, "desde Nightlife"), 2, "Quitando el acceso…", done)

    # ------------------------------------------------------------------ respuestas
    def _fill_answers(self) -> None:
        from collab import inbox as IB
        d = self.doc
        past = bool(self.rid) and any(x["kind"] != "delivery" for x in ND.links(self.h.cfg, d, self.rid))
        self.c_ans.setVisible(past)
        self.found = ND.answers(self.h.cfg, d, self.rid) if past else []
        names = {os.path.normcase(x["path"]): x["name"] for x in self.h.photos}
        self.ans.clear()
        for it in self.found:
            seems = {IB.SELECT: "parece que la elige", IB.RETOUCH: "parece que pide un cambio"}.get(it["suggestion"],
                                                                                                 "sin decidir")
            name = names.get(os.path.normcase(it["path"] or ""), it["title"])
            self.ans.addItem(f"{name} · {it['author'] or 'Alguien'}: «{it['text']}» · {seems}")
        if past:
            n = len(ND.chosen_by(self.h.cfg, d, self.rid))
            self.a_note.setText(f"{len(self.found)} por decidir · ha elegido {n}. Comenta en Drive y nada cambia hasta que lo "
                                "confirmas.")
        self.ans.setVisible(bool(self.found))
        self.b_yes_all.setVisible(any(x["suggestion"] == IB.SELECT and x["path"] for x in self.found))
        self.b_look.setEnabled(self.now is not None)
        self._answer_buttons()

    def _answer_buttons(self) -> None:
        for b in self.b_one:
            b.setVisible(bool(self.found))
            b.setEnabled(0 <= self.ans.currentRow() < len(self.found))

    def collect(self) -> None:
        drive, cfg = self.h.drive(), self.h.cfg
        if drive is None:
            self.v._info(NH.NO_DRIVE)
            return
        from collab.transport import drive_inbox as DI

        def done(out, err):
            self.refresh()
            bad = err or "\n".join(map(str, (out or {}).get("errors") or []))
            if bad:
                self.v._info("No se ha podido mirar todo:\n" + bad)
            else:
                self.v.saved_lbl.setText(f"{len(self.found)} por decidir" if self.found else "Nada nuevo")
        self.h.start(lambda _p, _c: DI.collect(drive, cfg), 2, "Buscando lo que han comentado…", done)

    def _answered(self, n: int) -> None:
        if n:
            NV.log(self.h.cfg, self.doc, "answer", f"{self.r['name']} ha elegido", NH.n_photos(n))
        self.refresh()

    def decide(self, action: str) -> None:
        i = self.ans.currentRow()
        if 0 <= i < len(self.found):
            try:
                FD.decide(self.h.cfg, self.found[i]["id"], action)
            except (ValueError, OSError) as e:
                self.v._info(claro(e))
                return
            self._answered(int(action == "select"))

    def accept_all(self) -> None:
        self._answered(FD.confirm_chosen(self.h.cfg, self.found))

    # ------------------------------------------------------------------ entrega
    def _scope(self, k: str) -> None:
        self.scope[self.rid] = k
        self._fill_delivery(self.r)

    def _fill_delivery(self, r: dict | None) -> None:
        d, has = self.doc, bool(self.rows)
        self.d_page.set_title(f"Entrega para {r['name']}" if r else "Entrega")
        self.d_empty.setText("" if has else self._why_none(r))
        self.d_empty.setVisible(not has)
        for c in (self.c_scope, self.c_use, self.c_folder):
            c.setVisible(has)
        if not has:
            self.d_rows, self.d_plan = [], {"ok": [], "out": [], "doubt": [], "notes": []}
            return
        by = {k: ND.scope_rows(self.h.cfg, d, r, self.rows, k) for k in ND.SCOPES}
        self.sent = any(g.get("who") == r["id"] for g in d["galleries"])
        k = self.scope.get(r["id"]) or next((x for x in ("client", "mine") if by[x]), "all")
        for x, b in self.sc.items():
            b.setText(f"{ND.SCOPES[x]} · {len(by[x])}")
            b.setEnabled(bool(by[x]))
            b.setToolTip("" if by[x] else "Aún no ha elegido ninguna: cuando conteste, salen aquí" if x == "client" else "No hay ninguna foto suya así")
            b.setChecked(x == k)
        self.d_rows = by[k]
        self.d_plan = ND.plan(self.h.cfg, d, r, self.d_rows)
        love = ND.chosen_by(self.h.cfg, d, r["id"])
        self.sc_grid.set_tiles([CT.Tile(x["key"], x["thumb"], "plain", ("♥ " if os.path.normcase(x["path"]) in love else "") +
                                        x["title"], actions=False) for x in self.d_plan["ok"][:SHOWN]])
        more = len(self.d_plan["ok"]) - SHOWN
        t = [f"Aquí, las {SHOWN} primeras; salen {more} más."] if more > 0 else []
        if self.sent and not love:
            t.append("Aún no ha contestado: puedes entregar las que elegiste tú, sin esperar.")
        self.sc_note.setText(" ".join(t))
        self.sc_note.setVisible(bool(t))
        self._fill_folder()

    def _delivery_link(self) -> dict | None:
        return next((x for x in ND.links(self.h.cfg, self.doc, self.rid) if x["kind"] == "delivery" and
                     x["revoked_at"] is None), None)

    def _fill_folder(self) -> None:
        r = self.r
        if r is None or not self.rows:
            return
        p, us = self.d_plan, [k for k, b in self.uses.items() if b.isChecked()]
        n, m = len(p["ok"]), len(us)
        self.f_title.setText(NH.folder_label(ND.folder_of(self.doc, r)))
        self.f_note.setText(f"{NH.n_photos(n * m, 'archivo', 'archivos')}: {NH.n_photos(n)} en "
                            f"{NH.n_photos(m, 'medida', 'medidas')}. Los originales no se tocan.")
        bad = [f"{len(p['doubt'])} por revisar en «Galería»."] if p["doubt"] else []
        bad += [f"{ND.USES[u]['name']}: {why}" for u in us for ok, why in [ND.use_state(self.doc, u, p["ok"])] if not ok]
        bad += [f"No {'sale' if len(p['out']) == 1 else 'salen'} {len(p['out'])}."] if p["out"] else []
        bad = ([self.lost] if self.lost else []) + bad
        out = [x for x in ND.exposed(self.h.cfg, self.doc, self.h.photos) if x["what"] == "entrega" and x["who"] == r["id"]]
        if out:
            bad.insert(0, ND.exposed_text(out) + " Prepárala otra vez y vuelve a compartirla, o quita el acceso.")
        self.f_warn.setText("\n".join(bad + p["notes"]))
        self.f_warn.setVisible(bool(bad or p["notes"]))
        self.b_make.setEnabled(n > 0 and m > 0 and not p["doubt"] and not self.lost)
        e, link = ND.delivery_for(self.doc, r["id"]), self._delivery_link()
        ready, private = bool(e and e["files"]), self.doc["privacy"]["private"]
        self.b_share.setEnabled(ready and not private and not self.lost)
        self.b_share.setToolTip("Es un evento privado: la entrega se queda en la carpeta" if private else "" if ready else
                                "Prepárala antes en una carpeta")
        self.b_folder.setVisible(ready)
        self.b_dcopy.setVisible(bool(link and link.get("url")))
        self.b_dclose.setVisible(link is not None)

    def make(self) -> None:
        d, r, rows, cfg = self.doc, self.r, list(self.d_rows), self.h.cfg
        us = [k for k, b in self.uses.items() if b.isChecked()]
        snap = copy.deepcopy(d)

        def done(res, err):
            if err or not res:
                self.v._info("No se ha preparado:\n" + err)
                return
            if ND.record_delivery(d, r, res):
                NV.log(cfg, d, "delivery", f"{r['name']} · en una carpeta", NH.n_photos(len(res["files"]), "archivo", "archivos"))
                self.h.keep(d, "Preparar la entrega")
            self.refresh()
            t = "Cancelado: " if res["cancelled"] else ""
            t += f"{NH.n_photos(len(res['files']), 'archivo', 'archivos')} en «{NH.folder_label(res['folder'])}»."
            extra = [f"{a}: {b}" for a, b in res["out"]] + res["notes"] + [str(x) for x in res["errors"]]
            self.v._info("\n".join([t] + extra))
        self.h.start(lambda pr, ca: ND.export(cfg, snap, r, rows, us, pr, ca, send=self.h.trash), len(rows) * len(us),
                     "Preparando la entrega…", done)

    def share(self) -> None:
        d, r, cfg = self.doc, self.r, self.h.cfg
        e = ND.delivery_for(d, r["id"])
        if not e:
            return
        n = len(e.get("last") or [])
        res = self._dialog("delivery", n, [x["thumb"] for x in self.d_plan["ok"]], title="Compartir la entrega")
        if not res or not self.v._ask(f"Para {r['name']}: {NH.n_photos(n, 'archivo', 'archivos')} a su medida y sin marca, con un "
                                      "enlace que abre cualquiera que lo tenga.\n\n¿Subirlos a tu Drive y compartirlos?"):
            return
        drive = self.h.drive()
        if drive is None:
            self.v._info(NH.NO_DRIVE)
            return
        snap, photos, work = copy.deepcopy(d), list(self.h.photos), copy.deepcopy(e)

        def done(out, err):
            if out:
                e["ref"], e["url"], e["sent"] = work["ref"], work["url"], work["sent"]
                NV.log(cfg, d, "delivery", f"{r['name']} · con enlace", NH.n_photos(n, "archivo", "archivos"))
                self.h.keep(d, "Compartir la entrega")
            self.refresh()
            if err:
                self.v._info("No se ha compartido:\n" + err)
            else:
                QGuiApplication.clipboard().setText(out["url"])
                self.v._info("Entrega compartida. El enlace está copiado.")
        self.h.start(lambda pr, _c: ND.publish_delivery(drive, cfg, snap, r, work, photos, res.get("name", ""),
                                                        res.get("days", "default"), res.get("comments", True),
                                                        lambda a, b, *_x: pr(a, b)), n, "Subiendo la entrega…", done)

    def _open_folder(self) -> None:
        e = ND.delivery_for(self.doc, self.rid)
        NH.open_folder(e["folder"] if e else "")

    def _copy_delivery(self) -> None:
        x = self._delivery_link()
        if x and x.get("url"):
            QGuiApplication.clipboard().setText(x["url"])
            self.v.saved_lbl.setText("Enlace copiado")
