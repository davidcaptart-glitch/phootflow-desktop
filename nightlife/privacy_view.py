"""Página «Privacidad» de NIGHTLIFE (Qt): evento privado, menores, retirar las fotos de alguien y el registro. Lógica en
`nightlife.privacy`. Las fotos las señala quien usa el programa: aquí no se reconoce ninguna cara."""
from __future__ import annotations

import copy
import time

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit,
                               QTableWidget, QTableWidgetItem, QWidget)

import celebration.thumbs as CT
import nightlife.delivery as ND
import nightlife.hub as NH
import nightlife.photos as NP
import nightlife.privacy as NV
import theme
import workspaces.view_kit as VK
from workspaces import photo_delivery as FD
from textos import claro

LOG_SHOWN = 200


class PrivacySection(QObject):
    def __init__(self, view, hub: NH.Hub):
        super().__init__(view)
        self.v, self.h = view, hub
        self.accent = NH.color()
        self.mode = "remove"               # remove | minors
        self.when = "all"
        self.marks: set = set()
        self.last: dict | None = None      # lo que se acaba de retirar
        self.doc_id = ""
        self.page = self._build()
        hub.loaded.connect(self._loaded)

    @property
    def doc(self):
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _build(self) -> QWidget:
        page = VK.Page("Privacidad")
        a, b = page.row("", "")
        self.sw_private, self.sw_minors = NH.Switch("Evento privado"), NH.Switch("Hay menores")
        self.sw_private.clicked.connect(lambda on: self.set_private(on))
        self.sw_minors.clicked.connect(lambda on: self.v._set("privacy.minors", on, "Hay menores"))
        for c, sw, t, x in ((a, self.sw_private, "Evento privado", "Solo por correo a personas concretas, siempre con marca. "
                             "Sin enlaces abiertos."),
                            (b, self.sw_minors, "Hay menores", "Lo marcas tú. Sus fotos no salen sin que alguien firme. El "
                             "programa no calcula edades.")):
            h = QHBoxLayout()
            h.addLayout(NH.card_row(NH.strong(t), VK.note(x)), 1)
            h.addWidget(sw, 0, Qt.AlignVCenter)
            c.add(h)
        self.b_minors = VK.button("Marcar en qué fotos salen…", "ghost", "person")
        self.b_minors.clicked.connect(lambda: self.set_mode("minors"))
        b.add(NH.line(self.b_minors))
        c = self.c_pend = NH.frame(page.card(), theme.DANGER)
        self.pend = c.add(NH.strong("", theme.DANGER))
        self.b_retry = VK.button("Reintentar", "ghost", "refresh")
        self.b_retry.clicked.connect(lambda: self.retry())
        c.add(NH.line(self.b_retry))
        c = self.c_done = NH.frame(page.card(), theme.OK)
        self.done_t, self.done_n = c.add(NH.strong(size=16)), c.add(VK.note(""))
        self.b_back = VK.button("Devolverlas", "ghost", "undo", "Vuelven a estar disponibles; no se reenvía nada")
        self.b_back.clicked.connect(self.give_back_last)
        self.b_again = VK.button("Retirar a otra persona…", "ghost", "eye_off")
        self.b_again.clicked.connect(self.again)
        c.add(NH.line(self.b_again, self.b_back))
        c = self.c_msg = NH.frame(page.card(), theme.WARN)
        self.msg = c.add(VK.note(""))
        self.b_msg = VK.button("Copiar el mensaje", "ghost", "paste")
        self.b_msg.clicked.connect(self.copy_message)
        c.add(NH.line(self.b_msg))
        c = self.c_pick = NH.frame(page.card(), self.accent)
        self.p_title = NH.strong(size=16)
        self.who = QLineEdit()
        self.who.setFixedWidth(260)
        h = QHBoxLayout()
        h.addWidget(self.p_title, 1)
        h.addWidget(self.who)
        c.add(h)
        self.p_note = c.add(VK.note(""))
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        c.add(self.chips)
        self.grid = CT.PhotoGrid(self.h.thumbs, self.accent, 120)
        self.grid.opened.connect(self.toggle)
        self.area = c.add(NH.scrolled(self.grid, 330))
        self.area.setFixedHeight(330)
        self.p_empty = c.add(VK.note("No hay fotos en esa franja.", "empty"))
        c = self.c_from = page.card("Se quitarán")
        self.froms = QGridLayout()
        self.froms.setColumnStretch(1, 1)
        c.add(self.froms)
        self.f_warn = c.add(VK.note("", "warn"))
        c.add(VK.note("Y no volverán a salir en ninguna galería ni entrega de este evento. Los originales se quedan contigo."))
        self.b_do = VK.button("Quitarlas de todo…", "primary", "eye_off")
        self.b_do.clicked.connect(self.apply)
        self.b_cancel = VK.button("Cancelar", "ghost")
        self.b_cancel.clicked.connect(lambda: self.set_mode("remove"))
        c.add(NH.line(self.b_do, self.b_cancel))
        c = self.c_log = page.card("Registro de este evento")
        c.add(VK.note("Solo en este equipo. Solo se añade: no se puede cambiar."))
        self.log = QTableWidget(0, 4)
        self.log.setObjectName("list")
        self.log.setHorizontalHeaderLabels(("Cuándo", "Qué", "De qué", "Detalle"))
        self.log.verticalHeader().hide()
        self.log.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.log.setSelectionMode(QAbstractItemView.NoSelection)
        self.log.setShowGrid(False)
        self.log.setFixedHeight(220)
        hh = self.log.horizontalHeader()
        for i in (0, 1, 3):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        c.add(self.log)
        self.l_more = c.add(VK.note("", "faint"))
        self.b_pdf = VK.button("Guardar en PDF…", "ghost", "save")
        self.b_pdf.clicked.connect(self.save_pdf)
        c.add(NH.line(self.b_pdf))
        return page

    # ------------------------------------------------------------------ pintar
    def _loaded(self) -> None:
        self.refresh()
        if self.doc and self.doc["pending"]:
            self.retry(quiet=True)                     # «se repite sola»

    def set_mode(self, mode: str) -> None:
        self.mode, self.marks = mode, set()
        self.who.clear()
        if mode == "minors":
            self.last = None
            self.marks = {k for k in self.doc["minor_photos"] if k in self.h.by}
        self.refresh()

    def shown(self) -> list[dict]:
        d, gone = self.doc, self.doc["withdrawn"]
        ps = self.h.photos
        if self.mode == "remove" and self.when == "gone":
            return [p for p in ps if p["key"] in gone]
        ps = [p for p in ps if p["key"] not in gone]
        if self.when == "sent":
            sent = {k for g in d["galleries"] for k in g.get("photos") or []}
            files = {NV._norm(f["source"]) for e in d["deliveries"] for f in e.get("files") or []}
            return [p for p in ps if p["key"] in sent or NV._norm(p["path"]) in files]
        if isinstance(self.when, tuple):
            return [p for p in ps if NP.in_window(p, self.h.day, self.when)]
        return ps

    def refresh(self) -> None:
        d = self.doc
        if d is None:
            return
        if d["id"] != self.doc_id:
            self.doc_id, self.mode, self.when, self.marks, self.last = d["id"], "remove", "all", set(), None
        self.sw_private.setChecked(d["privacy"]["private"])
        self.sw_minors.setChecked(d["privacy"]["minors"])
        self.b_minors.setVisible(d["privacy"]["minors"])
        if self.mode == "minors" and not d["privacy"]["minors"]:
            self.mode, self.marks = "remove", set()
        n = sum(len(x["paths"]) for x in d["pending"])
        self.c_pend.setVisible(n > 0)
        self.pend.setText(f"Sin quitar todavía: {NH.n_photos(n)} siguen a la vista en " +
                          ", ".join(f"«{x['title']}»" for x in d["pending"]) + ". Se volverá a intentar solo.")
        self._fill_done()
        self.c_pick.setVisible(self.last is None and bool(self.h.photos))
        if self.last is None:
            self._fill_pick()
        self._fill_from()
        self._fill_log()

    def _fill_done(self) -> None:
        x = self.last
        self.c_done.setVisible(x is not None)
        text = NV.message(self.doc, x) if x else ""
        self.c_msg.setVisible(bool(text))
        if x is None:
            return
        self.done_t.setText(f"{NH.n_photos(x['n'])} {'retirada' if x['n'] == 1 else 'retiradas'}")
        lines = [f"✓ Ya no se {'abre' if x['n'] == 1 else 'abren'} en " + ", ".join(f"«{t}»" for t, _n in x["links"]) + "."] \
            if x["links"] else []
        lines += [f"✓ {NH.n_photos(x['done'], 'copia', 'copias')}, en la Papelera de Windows."] if x["done"] else []
        lines += ["✓ Marcadas «Retirada»: no entran en nada nuevo."]
        lines += [f"⚠ Sin borrar: {p} ({why})." for p, why in x["kept"]]
        lines += [f"⚠ También está en «{t}», que se compartió desde otro sitio: quita allí el acceso." for t, _n in x["other"]]
        self.done_n.setText("\n".join(lines))
        told = ", ".join(f"{w} ({NH.n_photos(n)})" for w, n in x["told"])
        self.msg.setText(f"Lo que ya se descargaron no lo puede quitar el programa. Las tenía: {told}. Aquí tienes el mensaje "
                         "para pedir que las borren; lo envías tú.")

    def _fill_pick(self) -> None:
        d, minors = self.doc, self.mode == "minors"
        self.p_title.setText("Fotos en las que sale un menor" if minors else "Alguien pide que quites sus fotos")
        self.who.setPlaceholderText("Quién firma (vacío: nadie)" if minors else "Persona de la chaqueta roja")
        self.p_note.setText("Pulsa las fotos en las que sale un menor. Sin firma, no salen en ninguna galería ni entrega." if minors
                            else "Pulsa las fotos en las que sale. Buscar por hora ayuda: ¿cuándo estaba?")
        VK.clear_layout(self.chips)
        wins = sorted({w for a in d["artists"] if (w := NP.window(d, a))})
        opts = [("all", "Toda la noche")] + [(w, "De " + NP.hours(w)) for w in wins] + [("sent", "Solo las ya enviadas")]
        if d["withdrawn"] and not minors:
            opts.append(("gone", f"Ya retiradas · {len(d['withdrawn'])}"))
        if self.when not in {k for k, _t in opts}:
            self.when = "all"
        self.grp = QButtonGroup(self)
        for k, t in opts:
            b = NH.chip(t, self.grp)
            b.setChecked(k == self.when)
            b.clicked.connect(lambda _=False, k=k: self.set_when(k))
            self.chips.addWidget(b)
            b.show()                                    # ya, no en la vuelta siguiente: al rehacerlas parpadeaban
        self.chips.addStretch(1)
        ps = self.shown()
        self._tiles(ps)
        self.area.setVisible(bool(ps))
        self.p_empty.setVisible(not ps)

    def _tiles(self, ps: list) -> None:
        signed = self.doc["minor_photos"] if self.mode == "minors" else {}
        self.grid.set_tiles([CT.Tile(p["key"], p["thumb"], "proposed" if p["key"] in self.marks else "plain",
                                     (f"✓ firma {signed[p['key']]}" if signed.get(p["key"]) else "✓ " + p["title"])
                                     if p["key"] in self.marks else p["title"], f"{p['time']:%H:%M}" if p["time"] else "",
                                     actions=False) for p in ps])

    def set_when(self, k) -> None:
        if "gone" in (k, self.when) and k != self.when:
            self.marks = set()                         # devolver y retirar no se mezclan
        self.when = k
        self.refresh()

    def toggle(self, key: str) -> None:
        self.marks ^= {key}
        self._tiles(self.shown())
        self._fill_from()

    def picked(self) -> list[dict]:
        return [self.h.by[k] for k in sorted(self.marks) if k in self.h.by]

    def _fill_from(self) -> None:
        ps, minors, back = self.picked(), self.mode == "minors", self.when == "gone" and self.mode == "remove"
        self.c_from.setVisible(self.last is None and (bool(ps) or minors) and bool(self.h.photos))
        VK.clear_layout(self.froms)
        self.f_warn.hide()
        self.b_cancel.setVisible(minors)
        n = len(ps)
        if minors or back:
            self.c_from.title.setText(f"{NH.n_photos(n)} {'marcada' if n == 1 else 'marcadas'}".upper())
            self.b_do.setText("Guardar" if minors else "Devolverlas")
            return
        self.b_do.setText("Quitarlas de todo…")
        self.c_from.title.setText(f"{'Se quitará' if n == 1 else 'Se quitarán'} {NH.n_photos(n)} de".upper())
        if not ps:
            return
        w = NV.where(self.h.cfg, self.doc, ps)
        rows = [(t, f"{NH.n_photos(k)} · {'se cierra' if k == 1 else 'se cierran'} en Drive") for t, k in w["links"]]
        rows += [(f"{ND.OUT_DIR} › {t}", f"{NH.n_photos(k, 'copia', 'copias')} · a la Papelera") for t, k in w["copies"]]
        for i, (t, x) in enumerate(rows or [("No están en ninguna galería ni entrega de este evento", "")]):
            m = NH.strong("✕" if rows else "–", theme.DANGER if rows else theme.MUTED)
            r = VK.note(x)
            r.setAlignment(Qt.AlignRight)
            for col, lab in enumerate((m, NH.strong(t), r)):
                self.froms.addWidget(lab, i, col)
        if w["other"]:
            self.f_warn.setText("Se compartieron también desde otro sitio, y eso no se toca aquí: " +
                                ", ".join(f"«{t}» ({k})" for t, k in w["other"]) + ". Quítalo en «Enlaces compartidos».")
            self.f_warn.show()

    def _fill_log(self) -> None:
        rows = NV.read_log(self.h.cfg, self.doc)
        self.c_log.setVisible(bool(rows))
        self.log.setRowCount(min(len(rows), LOG_SHOWN))
        for i, r in enumerate(rows[:LOG_SHOWN]):
            for j, t in enumerate((time.strftime("%d/%m/%Y %H:%M", time.localtime(r["at"])), NV.KINDS[r["kind"]], r["what"],
                                   r["detail"])):
                self.log.setItem(i, j, QTableWidgetItem(t))
        self.l_more.setText(f"Aquí, los últimos {LOG_SHOWN} de {len(rows)}. En el PDF van todos.")
        self.l_more.setVisible(len(rows) > LOG_SHOWN)

    # ------------------------------------------------------------------ evento privado
    def set_private(self, on: bool) -> None:
        """Al pasar a privado, lo que esté abierto con un enlace se cierra (se pregunta antes)."""
        d, cfg = self.doc, self.h.cfg
        if d is None or d["privacy"]["private"] == on:
            return
        left = NV.open_links(cfg, d) if on else []
        self.v._set("privacy.private", on, "Evento privado")
        if not left:
            return
        names = ", ".join(f"«{x['title']}»" for x in left)
        if not self.v._ask(f"Ahora mismo cualquiera con el enlace puede abrir {names}.\n\n¿Quitar ese acceso?"):
            self.v._info(f"Siguen abiertas con enlace: {names}. Puedes quitar el acceso en «Galería» y «Entrega».")
            return
        drive = self.h.drive()

        def done(out, err):
            self.h.loaded.emit()
            bad = [err] if err else out[1]
            self.v._info("Sin cerrar todavía; siguen abiertas:\n" + "\n".join(bad) if bad else "Acceso quitado: ya no se abren.")
        self.h.start(lambda _p, _c: NV.close_open(cfg, d, drive), 2, "Quitando el acceso…", done)

    # ------------------------------------------------------------------ hacerlo
    def apply(self) -> None:
        ps, d, cfg = self.picked(), self.doc, self.h.cfg
        if self.mode == "minors":
            return self._minors()
        if not ps:
            return
        if self.when == "gone":
            NV.give_back(cfg, d, [p["key"] for p in ps])
            self.marks = set()
            self.h.keep(d, "Devolver fotos")
            self.h.loaded.emit()
            return
        if not self.v._ask(f"¿Quitar {NH.n_photos(len(ps))} de todas las galerías y entregas de este evento?\n\nLas copias de la "
                           "entrega van a la Papelera. Los originales no se tocan."):
            return
        w = NV.where(cfg, d, ps)
        drive = self.h.drive() if w["links"] else None
        for p in ps:                                   # marcadas y guardadas antes de tocar Drive
            d["withdrawn"][p["key"]] = {"at": time.time(), "who": self.who.text().strip() or "Alguien", "id": ""}
        self.h.keep(d, "Retirar fotos")
        who, work, trash = self.who.text(), copy.deepcopy(d), self.h.trash

        def done(res, err):
            self.h.take(d, work)                       # también si falló a medias: lo hecho, hecho está
            self.h.keep(d, "Retirar fotos")
            if d is self.doc:
                if res:
                    self.last = dict(res, n=len(ps), other=w["other"])
                self.marks = set()
                self.who.clear()
                self.h.loaded.emit() if not d["pending"] else self.refresh()
            if err:
                self.v._info("No se ha podido acabar. Las fotos ya están marcadas y no volverán a salir:\n" + err)
        self.h.start(lambda _p, _c: NV.retire(cfg, work, ps, who, drive, trash), 2, "Quitando las fotos…", done)

    def _minors(self) -> None:
        d = self.doc
        old, new, who = dict(d["minor_photos"]), set(self.marks), self.who.text().strip()
        off = [k for k in old if k not in new and k in self.h.by]
        on = [k for k in new if k not in old or who and old[k] != who]
        if off:
            NV.mark_minors(self.h.cfg, d, off, None)
        if on:
            NV.mark_minors(self.h.cfg, d, sorted(on), who)
        self.v._changed("Marcar menores")
        self.set_mode("remove")
        self.h.loaded.emit()
        out = ND.exposed(self.h.cfg, d, self.h.photos)
        if out:
            self.v._info(ND.exposed_text(out) + "\n\nEstá en «Galería» y «Entrega»: ponlas al día o quita el acceso.")

    def again(self) -> None:
        self.last = None
        self.when = "all"
        self.refresh()

    def give_back_last(self) -> None:
        d = self.doc
        NV.give_back(self.h.cfg, d, [k for k, x in d["withdrawn"].items() if x["id"] == self.last["id"]])
        self.last = None
        self.h.keep(d, "Devolver fotos")
        self.h.loaded.emit()

    def copy_message(self) -> None:
        QGuiApplication.clipboard().setText(NV.message(self.doc, self.last))
        self.v.saved_lbl.setText("Mensaje copiado")

    def retry(self, quiet: bool = False) -> None:
        """Lo pendiente de quitar. Solo, al entrar en el evento (`quiet`): sin ventanas."""
        d, cfg = self.doc, self.h.cfg
        drive = self.h.drive()
        if drive is None:
            if not quiet:
                self.v._info(NH.NO_DRIVE + " Hasta entonces, siguen a la vista.")
            return
        work = copy.deepcopy(d)

        def done(out, err):
            if out:
                d["pending"] = work["pending"]
                self.h.keep(d, "Quitar lo pendiente")
            if d is self.doc:
                self.refresh()
            if not quiet and (err or out and out[1]):
                self.v._info("Todavía no se ha podido:\n" + (err or "\n".join(x["why"] for x in d["pending"])))
        self.h.start(lambda _p, _c: NV.retry(cfg, work, drive), 2, "Quitando lo pendiente…", done)

    def save_pdf(self) -> None:
        name = (FD._clean_name(self.doc["name"]) or "Noche") + " - registro.pdf"
        path = self._ask_path(name)
        if path:
            try:
                NV.log_pdf(self.h.cfg, self.doc, path)
                self.v.saved_lbl.setText("Registro guardado")
            except OSError as e:
                self.v._info(f"No se ha podido guardar: {claro(e)}")

    def _ask_path(self, name: str) -> str:
        return QFileDialog.getSaveFileName(self.v, "Guardar el registro", name, "PDF (*.pdf)")[0]
