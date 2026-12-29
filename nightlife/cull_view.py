"""Página «Descarte» de NIGHTLIFE (Qt). Lógica en `nightlife.cull`. Todo es una propuesta: lo que decides aquí se guarda en el
evento y solo pasa a la revisión de Events al pulsar «Aceptar la propuesta…»."""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QRectF, Qt
from PySide6.QtGui import QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

import celebration.thumbs as CT
import nightlife.cull as NC
import nightlife.hub as NH
import theme
import workspaces.view_kit as VK
from textos import claro

ICONS = {"flash": "zap", "motion": "sync", "dark": "clock"}


class Photo(QWidget):
    """La foto entera, en grande."""

    def __init__(self):
        super().__init__()
        self.pm: QPixmap | None = None
        self.setMinimumSize(320, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def show_pixmap(self, pm: QPixmap | None) -> None:
        self.pm = pm
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), theme.BG)
        if self.pm and not self.pm.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            s = self.pm.size().scaled(self.size(), Qt.KeepAspectRatio)
            p.drawPixmap(QRectF((self.width() - s.width()) / 2, (self.height() - s.height()) / 2, s.width(),
                                s.height()).toRect(), self.pm)


class CullSection(QObject):
    def __init__(self, view, hub: NH.Hub):
        super().__init__(view)
        self.v, self.h = view, hub
        self.accent = NH.color()
        self.res: dict = {}
        self.keys: list[str] = []
        self.i, self.title = 0, ""
        self.page = QStackedWidget()
        self.page.addWidget(self._main())
        self.page.addWidget(self._review())
        hub.loaded.connect(self.refresh)
        hub.large.ready.connect(self._big)

    @property
    def doc(self):
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _main(self) -> QWidget:
        page = self.main = VK.Page("Descarte", "Lo que de noche se hace a propósito no es un fallo")
        self.b_go = page.primary("Revisar")
        self.b_go.clicked.connect(lambda: self.open_list("Propuestas", self.proposed()))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Tipo de noche"))
        grp = QButtonGroup(self)
        self.kinds = {}
        for k, t in NC.KINDS.items():
            b = self.kinds[k] = NH.chip(t, grp)
            b.clicked.connect(lambda _=False, k=k: self.set("kind", k, "Tipo de noche"))
            row.addWidget(b)
        row.addStretch(1)
        page.add(row)
        self.empty = page.add(VK.note("", "empty"))
        self.nums = []
        for c, color in zip(page.row("", "", ""), (theme.TEXT_STRONG, theme.OK, theme.WARN)):
            n, t = NH.strong("", color, 24), VK.note("")
            n.setWordWrap(False)
            h = QHBoxLayout()
            h.addWidget(n)
            h.addWidget(t, 1)
            c.add(h)
            self.nums.append((c, n, t))
        NH.frame(self.nums[2][0], theme.WARN)
        self.t_why = page.add(self._over("Se quedan porque es de noche"))
        self.whys, self.b_why = {}, {}
        for c, (k, t) in zip(page.row("", "", ""), NC.WHY.items()):
            sw = NH.Switch(f"Conservar: {t.lower()}", True)
            sw.toggled.connect(lambda on, k=k: self.set(k, on, "Conservar " + NC.WHY[k].lower()))
            b = VK.button(t, "flat", ICONS[k], "Verlas una a una")
            b.clicked.connect(lambda _=False, k=k: self.open_why(k))
            h = NH.line(b)
            h.addWidget(sw)
            c.add(h)
            g = NH.Strip(self.h.thumbs, self.accent, 3)
            g.opened.connect(lambda key, k=k: self.open_why(k, key))
            c.add(g)
            lab = c.add(VK.note(""))
            self.whys[k] = (c, sw, g, lab)
            self.b_why[k] = b
        self.t_out = page.add(self._over("Lo que propone descartar"))
        self.outs = NH.Strip(self.h.thumbs, theme.WARN, len(NC.OUT), 22)
        self.outs.opened.connect(self._open_out)
        page.add(self.outs)
        self.c_end = page.card()
        self.end = self.c_end.add(VK.note(""))
        self.b_doubt = VK.button("Ver las dudosas", "ghost", "eye")
        self.b_doubt.clicked.connect(lambda: self.open_list("Dudosas", self.doubtful()))
        self.b_ok = VK.button("Aceptar la propuesta…", "ghost", "check", "La lleva a la revisión de EVENTS")
        self.b_ok.clicked.connect(self.accept)
        self.b_undo = VK.button("Deshacer lo aceptado", "ghost", "undo", "La revisión de EVENTS vuelve a como estaba")
        self.b_undo.clicked.connect(self.undo_accept)
        self.c_end.add(NH.line(self.b_doubt, self.b_ok, self.b_undo))
        return page

    @staticmethod
    def _over(text: str) -> QLabel:
        lab = QLabel(text.upper())
        lab.setObjectName("cardTitle")
        return lab

    def _review(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 20, 28, 20)
        v.setSpacing(12)
        back = VK.button("‹ Volver", "ghost")
        back.clicked.connect(self.back)
        self.r_title = NH.strong(size=16)
        self.r_name = VK.note("")
        self.r_name.setWordWrap(False)
        self.b_all = VK.button("Se quedan todas", "ghost", "check")
        self.b_all.clicked.connect(self.keep_all)
        top = QHBoxLayout()
        top.addWidget(back)
        top.addWidget(self.r_title, 1)
        top.addWidget(self.r_name)
        top.addWidget(self.b_all)
        v.addLayout(top)
        mid = QHBoxLayout()
        mid.setSpacing(16)
        self.photo = Photo()
        mid.addWidget(self.photo, 1)
        side = QWidget()
        side.setFixedWidth(270)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(8)
        self.r_head = NH.strong(size=15)
        self.r_why = VK.note("")
        self.r_why.setTextFormat(Qt.RichText)
        s.addWidget(self.r_head)
        s.addWidget(self.r_why)
        s.addStretch(1)
        self.b_keep, self.b_drop = VK.button("Se queda", "ghost", "check"), VK.button("Descartar", "ghost", "x")
        self.b_keep.setObjectName("approve")
        self.b_drop.setObjectName("reject")
        for b, keep in ((self.b_keep, True), (self.b_drop, False)):
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=keep: self.decide(k))
            s.addWidget(b)
        self.b_studio = VK.button("Abrir en STUDIO", "ghost", "studio")
        self.b_studio.clicked.connect(self.open_studio)
        s.addWidget(self.b_studio)
        mid.addWidget(side)
        v.addLayout(mid, 1)
        self.film = NH.Strip(self.h.thumbs, self.accent, 8)
        self.film.opened.connect(lambda k: self.go(self.keys.index(k)))
        v.addWidget(self.film)
        self.r_doubt = VK.Card("Cuando no se sabe")
        self.r_doubt.add(VK.note("Si no está claro, se queda y se marca «Dudosa». El programa no adivina tu intención: mide "
                                 "la foto, y en la duda decides tú."))
        self.b_doubt2 = VK.button("Ver las dudosas", "ghost", "eye")
        self.b_doubt2.clicked.connect(lambda: self.open_list("Dudosas", self.doubtful()))
        self.r_doubt.add(NH.line(self.b_doubt2))
        v.addWidget(self.r_doubt)
        for key, fn in ((Qt.Key_Left, lambda: self.go(self.i - 1)), (Qt.Key_Right, lambda: self.go(self.i + 1)),
                        (Qt.Key_P, lambda: self.decide(True)), (Qt.Key_X, lambda: self.decide(False)),
                        (Qt.Key_Escape, self.back)):
            QShortcut(QKeySequence(key), w, fn, context=Qt.WidgetWithChildrenShortcut)
        return w

    # ------------------------------------------------------------------ pintar
    def set(self, key: str, value, label: str) -> None:
        if self.doc is None or self.doc["cull"][key] == value:
            return
        self.doc["cull"][key] = value
        self.v._changed(label)
        self.refresh()

    def proposed(self) -> list[str]:
        return [p["key"] for p in self.h.photos if NC.goes(self.res[p["key"]])]

    def doubtful(self) -> list[str]:
        return [p["key"] for p in self.h.photos if self.res[p["key"]]["state"] == "doubt" and
                "mine" not in self.res[p["key"]]]

    def of_why(self, k: str) -> list[str]:
        return [p["key"] for p in self.h.photos if (r := self.res[p["key"]])["state"] == "why" and r["code"] == k and
                not NC.goes(r)]

    def refresh(self) -> None:
        d = self.doc
        if d is None:
            return
        for k, b in self.kinds.items():
            b.setChecked(d["cull"]["kind"] == k)
        ps = self.h.photos
        self.res = NC.propose(ps, self.h.measures, d["cull"], self.h.says) if ps else {}
        s = NC.summary(self.res)
        self.empty.setText("Todavía no hay fotos analizadas. Enlaza la sesión en «Fotos» y analízala en EVENTS.")
        self.empty.setVisible(not ps)
        for w in (self.t_why, self.t_out, self.outs, self.c_end, *(c for c, *_x in self.nums),
                  *(c for c, *_x in self.whys.values())):
            w.setVisible(bool(ps))
        self.b_go.setText(f"Revisar {'la' if s['out'] == 1 else 'las'} {s['out']}" if s["out"] else "Nada que revisar")
        self.b_go.setEnabled(s["out"] > 0)
        self.b_go.setToolTip("" if s["out"] else "No hay ninguna foto propuesta para descartar")
        for (_c, n, t), v, x in zip(self.nums, (s["total"], s["stay"], s["out"]), (
                "fotos de la noche" + (f" · {s['hand_out']} ya descartadas por ti" if s["hand_out"] else ""), "se quedan",
                f"propuestas para descartar · EVENTS diría {s['events']}")):
            n.setText(str(v))
            t.setText(x)
        press = d["cull"]["kind"] == "press"
        for k, (_c, sw, g, lab) in self.whys.items():
            sw.blockSignals(True)
            sw.setChecked(d["cull"][k] and not (press and k == "motion"))
            sw.blockSignals(False)
            sw.setEnabled(not (press and k == "motion"))
            ks = self.of_why(k)
            self.b_why[k].setEnabled(bool(ks))
            self.b_why[k].setToolTip("Verlas una a una" if ks else "No hay ninguna foto así")
            g.set_tiles([CT.Tile(x, self.h.by[x]["thumb"], "chosen", actions=False) for x in ks[:3]])
            lab.setText(f"{len(ks)} se quedan. En EVENTS: «{NC.EVENTS_SAYS[k]}»." if ks else
                        "En prensa solo valen las nítidas." if press and k == "motion" else "Ninguna.")
        self.first = {}
        for c in NC.OUT:
            self.first[c] = [p["key"] for p in ps if (r := self.res[p["key"]])["state"] == "out" and r["code"] == c and
                             NC.goes(r)]
        self.outs.set_tiles([CT.Tile(c, self.h.by[ks[0]]["thumb"], "plain", f"{len(ks)} {NC.OUT[c]}", actions=False)
                             for c, ks in self.first.items() if ks])
        self.t_out.setVisible(any(self.first.values()))
        n = s["doubt"]
        self.b_doubt.setText(f"Ver {'la dudosa' if n == 1 else f'las {n} dudosas'}")
        self.b_doubt.setVisible(n > 0)
        self.b_doubt2.setText(self.b_doubt.text())
        undo = bool(ps) and NC.can_undo(d["sessions"])
        self.chg = NC.changes(ps, self.res)
        self.b_ok.setEnabled(bool(self.chg))
        self.b_undo.setVisible(undo)
        self.end.setText("Es una propuesta: hasta que la aceptes no se aparta nada, y descartar nunca borra." if self.chg else
                         "Aceptada: EVENTS ya la tiene. Aquí no se ha borrado nada." if undo else
                         "No hay nada que cambiar en EVENTS.")
        if self.page.currentIndex() == 1:
            self.keys = [k for k in self.keys if k in self.res]
            self.go(self.i) if self.keys else self.back()

    # ------------------------------------------------------------------ una a una
    def open_why(self, k: str, key: str = "") -> None:
        self.open_list(NC.WHY[k], self.of_why(k), key)

    def _open_out(self, code: str) -> None:
        self.open_list(NC.OUT[code], self.first[code])

    def open_list(self, title: str, keys: list[str], key: str = "") -> None:
        if not keys:
            return
        self.title, self.keys = title, list(keys)
        self.page.setCurrentIndex(1)
        self.go(self.keys.index(key) if key in self.keys else 0)

    def back(self) -> None:
        self.h.large.cur = ""
        self.page.setCurrentIndex(0)

    def go(self, i: int) -> None:
        if not self.keys:
            return
        self.i = i = max(0, min(len(self.keys) - 1, i))
        k = self.keys[i]
        p, r = self.h.by[k], self.res[k]
        self.r_title.setText(f"{self.title} · {i + 1} de {len(self.keys)}")
        self.r_name.setText(p["stem"] + (f" · {p['time']:%H:%M}" if p["time"] else ""))
        self.r_head.setText({"why": f"{NC.WHY.get(r['code'], '')} a propósito", "doubt": "Dudosa: se queda",
                             "out": NC.OUT.get(r["code"], ""), "hand": "Ya la revisaste en EVENTS"}.get(r["state"], ""))
        rows = [("✓" if ok else "–", theme.OK if ok else theme.MUTED, t) for ok, t in r["why"]]
        if r["events"]:
            rows.append(("⚠", theme.WARN, f"EVENTS la descartaría por «{r['events']}»."))
        from html import escape
        self.r_why.setText("".join(f"<p><span style='color:{c}'>{m}</span>&nbsp; {escape(t)}</p>" for m, c, t in rows))
        out = NC.goes(r)
        self.b_keep.setChecked(not out)
        self.b_drop.setChecked(out)
        a = max(0, min(i - 2, len(self.keys) - 8))
        self.film.set_tiles([CT.Tile(x, self.h.by[x]["thumb"], "proposed" if x == k else "out" if NC.goes(self.res[x])
                                     else "plain", actions=False) for x in self.keys[a:a + 8]])
        self.r_doubt.setVisible(bool(self.doubtful()) and self.title != "Dudosas")
        im = QImage(p["preview"]) if p["preview"] and os.path.isfile(p["preview"]) else QImage(p["thumb"])
        self.photo.show_pixmap(QPixmap.fromImage(im) if not im.isNull() else None)
        if not self.h.sync:
            self.h.large.ask(k, p["path"])

    def _big(self, key: str, img: QImage) -> None:
        if self.page.currentIndex() == 1 and self.keys and self.keys[self.i] == key:
            self.photo.show_pixmap(QPixmap.fromImage(img))

    def decide(self, keep: bool) -> None:
        """Lo que dices aquí manda sobre la propuesta; pasa a la siguiente."""
        if not self.keys:
            return
        k = self.keys[self.i]
        if self.res[k]["state"] == "hand":
            self.v._info("Esta ya la decidiste en EVENTS: cámbiala allí.")
            return
        self.doc["cull"]["mine"][k] = keep
        self.i = min(self.i + 1, len(self.keys) - 1)
        self.v._changed("Se queda" if keep else "Descartar")
        self.refresh()

    def keep_all(self) -> None:
        for k in self.keys:
            if self.res[k]["state"] != "hand":
                self.doc["cull"]["mine"][k] = True
        self.v._changed("Se quedan todas")
        self.refresh()
        self.back()

    def open_studio(self) -> None:
        go = getattr(self.v.host, "open_in", None)
        if go is None:
            self.v._info("Se abre desde la ventana principal de PhootFlow.")
            return
        self.v.save_now()
        go("studio", self.h.by[self.keys[self.i]]["path"])

    # ------------------------------------------------------------------ llevarlo a Events
    def _events(self, works) -> tuple[object, bool]:
        """(la ventana de Events si tiene abierta una de esas sesiones, si está trabajando)."""
        ev = getattr(self.v.host, "events", None)
        try:
            here = os.path.normcase(os.path.join(os.path.abspath(ev.out_dir()), ".phootflow")) if ev and ev.photos else ""
        except (AttributeError, RuntimeError):
            return None, False
        if here not in {os.path.normcase(os.path.abspath(w)) for w in works}:
            return None, False
        w = getattr(ev, "worker", None)
        return ev, bool(w is not None and w.isRunning())

    def _with_events(self, works, fn) -> bool:
        """Escribe la revisión sin que la sesión abierta en Events la pise: guarda antes lo suyo y la vuelve a leer."""
        import engine as E
        ev, busy = self._events(works)
        if busy:
            self.v._info("EVENTS está trabajando con esta sesión. Espera a que acabe.")
            return False
        if ev is not None and getattr(ev, "dirty", False):
            self.v._info("En EVENTS hay cambios de esta sesión sin guardar. Guárdalos allí (Ctrl+S) y vuelve a intentarlo.")
            return False
        try:
            if ev is not None:
                ev.save_review(force=True)
            n = fn()
        except OSError as e:
            self.v._info(claro(e))
            return False
        if ev is not None:
            for ph in ev.photos:
                ph.reviewed = False
            E.cull(ev.photos, ev.settings())             # como al abrir la sesión: propone y encima va lo revisado
            E.load_review(ev.photos, os.path.join(ev.out_dir(), ".phootflow"))
            ev.apply_filter()
            ev.refresh_counts()
        self.v.saved_lbl.setText(f"EVENTS al día: {NH.n_photos(n)}")
        return True

    def accept(self) -> None:
        if not self.chg:
            return
        rows = [x for w in self.chg.values() for x in w.values()]
        out, stay = sum(not k for k, _r in rows), sum(k for k, _r in rows)
        t = f"En la revisión de EVENTS, {NH.n_photos(out)} {'queda descartada' if out == 1 else 'quedan descartadas'}"
        t += f" y {NH.n_photos(stay)} que quitaría se {'queda' if stay == 1 else 'quedan'}" if stay else ""
        if not self.v._ask(t + ".\n\nNo se mueve ni se borra ningún archivo, y lo que ya revisaste a mano no cambia. "
                           "¿Aceptar la propuesta?"):
            return
        if self._with_events(self.chg, lambda: NC.accept(self.chg)):
            self.h.reload()

    def undo_accept(self) -> None:
        from workspaces import photo_sessions as PS
        ss = self.doc["sessions"]
        if self._with_events([os.path.join(PS.out_dir(s), ".phootflow") for s in ss], lambda: NC.undo_accept(ss)):
            self.h.reload()
