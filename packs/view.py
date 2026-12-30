"""Ventana «Jornada de partido» (lámina JornadaPartido, D-406): datos, fotos, piezas, exportar y guardar como pack.

Se abre desde SPORTS (un evento: los datos ya puestos) o desde GRAPHICS (Archivo › «Packs de diseños…»: eliges estilo y
de dónde salen los datos, de un partido de SPORTS o escritos a mano). Todo lo que decide está en el motor (`packs.*`,
sin Qt); aquí solo se enseña y se manda. Estilo común: nombres de `theme.py` y piezas de `workspaces.view_kit`.

El pack de cada partido se guarda solo en `%APPDATA%\\PhootFlow\\packs\\jornadas\\<club>_<evento>.pfpack`: al volver,
si algo cambió en SPORTS, se dice qué y en qué piezas, y no se pisa lo retocado.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QRadioButton, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import graphics_engine as G
import shell_buttons as B
import shell_inside_old as OLD
import theme as T
import sports.match as SM
from packs import engine as PE
from packs import kinds as K
from packs import match_data as MD
from packs import photos as PP
from packs import render as PR
from packs import roundtrip as RT
from packs import styles as ST
from workspaces import view_kit as VK
import sistema

STEPS = (("data", "Datos"), ("photos", "Fotos"), ("pieces", "Piezas"), ("export", "Exportar"))
PHOTO_PIECES = (("previa", "Previa"), ("resultado", "Resultado"), ("mvp", "Mejor jugador"), ("resumen", "Resumen"))
STRIP = (592, 140)               # las cinco piezas de un estilo, una al lado de otra
THUMB = 150                      # ancho de cada pieza en la rejilla de «Las cinco piezas»
MANUAL_FIELDS = (("club", "Tu equipo", "Ribera"), ("rival", "Rival", "Villar Norte"), ("date", "Cuándo", "Sábado 16 de mayo"),
                 ("time", "Hora", "18:00"), ("place", "Dónde", "Campo de La Ribera"),
                 ("competition_line", "Competición y jornada", "Liga · Jornada 24"), ("score", "Resultado", "3-1"))      # clave, rótulo, un ejemplo


def jornadas_dir(cfg_dir: str) -> str:
    return os.path.join(PE.packs_dir(cfg_dir), "jornadas")


class _Run(QThread):
    done = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(("ok", self.fn()))
        except Exception as e:          # se dice en la ventana; nada se pierde
            self.done.emit(("error", e))


class PackWindow(QWidget):
    """La ventana. `doc` + `event_id` = desde SPORTS; sin ellos, datos escritos a mano (desde GRAPHICS)."""

    def __init__(self, cfg_dir: str, doc: dict | None = None, event_id: str = "", host=None, on_club_changed=None,
                 style: str = "", template: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.Window, True)
        self.setObjectName("root")                 # el fondo de la interfaz (theme.py)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.cfg, self.doc, self.host, self.on_club_changed = cfg_dir, doc, host, on_club_changed
        self.ev = next((e for e in (doc or {}).get("events", []) if e["id"] == event_id), None)
        self.sync = False                # pruebas: el trabajo largo, en el momento
        self._threads: list = []
        self.rows: list[dict] = []
        self.privacy: list[str] = []     # lo que un permiso retirado ha cambiado en el pack guardado
        self.setWindowTitle("Jornada de partido")
        self.resize(1280, 670)
        self.pack = self._open_pack(style, template)
        self.style_doc = self._style(self.pack["style"])
        self.cache = G.ImageCache()
        self._build()
        self.refresh()
        OLD.wear(self)

    # ------------------------------------------------------------------ pack
    def _data(self) -> dict:
        return MD.from_sports(self.doc, self.ev) if self.ev else self.pack_data_manual()

    def pack_data_manual(self) -> dict:
        return dict(MD.empty(), **(getattr(self, "pack", None) or {}).get("data", {}))

    def pack_path(self) -> str:
        if self.ev:
            name = f"{self.doc['id']}_{self.ev['id']}{PE.EXT}"
        else:
            name = f"manual_{getattr(self, 'pack', {}).get('id', PE.new_id())}{PE.EXT}"
        return os.path.join(jornadas_dir(self.cfg), name)

    def _style(self, sid: str) -> dict:
        try:
            return ST.get(sid, self.cfg)
        except KeyError:
            return ST.all_styles(self.cfg)[0]

    def _open_pack(self, style: str, template: dict | None) -> dict:
        self.pending_rows: list[dict] = []
        source = {"kind": "sports", "club": self.doc["id"], "event": self.ev["id"]} if self.ev else \
            {"kind": "manual"}
        name = self.ev.get("name", "") if self.ev else ""
        if self.ev:
            path = os.path.join(jornadas_dir(self.cfg), f"{self.doc['id']}_{self.ev['id']}{PE.EXT}")
            if os.path.exists(path):
                try:
                    pack = PE.load(path)
                    self.rows = PP.rows(self.doc, self.ev)
                    self.privacy = PP.recheck(pack, self.doc, self.ev, self.rows, MD.from_sports(self.doc, self.ev))
                    if self.privacy:
                        PE.save(pack, path)
                    self.pending_rows = PE.pending(pack, MD.from_sports(self.doc, self.ev))
                    if style:
                        pack["style"] = style
                    return pack
                except (OSError, ValueError):
                    pass
        data = MD.from_sports(self.doc, self.ev) if self.ev else MD.empty()
        if template:
            pack = PE.from_template(template, data, source, name or "")
        else:
            pack = PE.new_pack("match", style or "grada", data, source, name or "")
        if self.ev:
            self.rows = PP.rows(self.doc, self.ev)
            for pid, paths in PP.propose(self.doc, self.ev, self.rows).items():
                PE.set_photos(pack, pid, paths)
            PP.keep_frames(pack, self.rows)
        return pack

    def save(self) -> None:
        os.makedirs(jornadas_dir(self.cfg), exist_ok=True)
        PE.save(self.pack, self.pack_path())

    # ------------------------------------------------------------------ armazón
    def _build(self) -> None:
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        side = QWidget()
        nl = QVBoxLayout(side)
        nl.setContentsMargins(0, 12, 0, 12)
        head = QLabel("JORNADA DE PARTIDO", objectName="cardTitle")
        head.setContentsMargins(14, 0, 0, 6)
        nl.addWidget(head)
        self.nav = QListWidget(objectName="wsNav")
        for i, (key, text) in enumerate(STEPS):
            it = QListWidgetItem(f"{i + 1}   {text}")
            it.setData(Qt.UserRole, key)
            self.nav.addItem(it)
        self.nav.currentItemChanged.connect(lambda it, _p: it and it.data(Qt.UserRole) != getattr(
            self, "current", None) and self.go(it.data(Qt.UserRole)))
        nl.addWidget(self.nav, 1)
        self.src_lbl = VK.note("", "faint")
        self.src_lbl.setWordWrap(True)
        self.src_lbl.setContentsMargins(14, 0, 8, 0)
        nl.addWidget(self.src_lbl)
        side.setFixedWidth(220)
        lay.addWidget(side)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.pages = {"data": self._data_page(), "photos": self._photos_page(), "pieces": self._pieces_page(),
                      "export": self._export_page()}
        for p in self.pages.values():
            self.stack.addWidget(p)
        self.go("pieces" if self.pending_rows or self.privacy else "data")

    def go(self, key: str) -> None:
        self.current = key
        row = [k for k, _ in STEPS].index(key)
        if self.nav.currentRow() != row:
            self.nav.setCurrentRow(row)
        self.stack.setCurrentWidget(self.pages[key])
        self.refresh()

    def refresh(self) -> None:
        if not hasattr(self, "pages"):
            return
        if self.ev:
            self.src_lbl.setText(f"Datos de SPORTS\n{self.doc['name']} – {self.ev.get('rival', '')}\n"
                                 f"{MD.date_text(self.ev.get('date', ''))}")
        else:
            self.src_lbl.setText("Datos escritos a mano")
        {"data": self._fill_data, "photos": self._fill_photos, "pieces": self._fill_pieces,
         "export": self._fill_export}[self.current]()
        cards = {"data": self.data_cards, "photos": self.photo_cards, "pieces": self.piece_cards,
                 "export": self.export_cards}[self.current]
        for c in cards:
            c.lay.addStretch(1)                  # lo de cada tarjeta, arriba

    # ------------------------------------------------------------------ 1 · datos
    def _data_page(self) -> QWidget:
        page = VK.Page("Los datos", "Se escriben una vez. Lo que añadas aquí se guarda también en el partido.")
        self.data_cards = page.row("De SPORTS" if self.ev else "Los datos", "Alineación", "Así va quedando",
                                   stretches=(3, 3, 3))
        self.data_next = page.primary("Seguir: las fotos")
        self.data_next.clicked.connect(lambda: self.go("photos"))
        return page

    def _fill_data(self) -> None:
        c1, c2, c3 = self.data_cards
        for c in self.data_cards:
            _clear(c)
        d = self.pack["data"]
        if self.ev:
            r = SM.rules(self.ev.get("sport", "")) or {}
            for label, val in (("Equipos", f"{d['club_short']} – {d['rival']}"),
                               ("Competición", d["competition_line"]), ("Cuándo", f"{d['date']} · {d['time']}"),
                               ("Dónde", d["place"]), ("Resultado", d["score"] or "—")):
                c1.add(self._kv(label, val))
            c1.add(QLabel("ESCUDOS", objectName="faint"))
            for key, who in (("crest_club", d["club"]), ("crest_rival", d["rival"])):
                row = QHBoxLayout()
                cr = d[key]
                row.addWidget(QLabel(who))
                row.addWidget(VK.note("guardado" if cr["path"] else f"sin escudo: saldrán sus iniciales «"
                                      f"{cr['initials']}»", "muted"), 1)
                b = VK.button("Cambiar", "ghost")
                b.clicked.connect(lambda _=False, k=key: self.pick_crest(k))
                row.addWidget(b)
                c1.add(row)
            for issue in SM.check(self.doc, self.ev):
                c1.add(VK.note(issue["text"], "warn" if issue["level"] == "warn" else "muted"))
            ok = SM.sums_ok(self.doc, self.ev)
            if ok:
                c1.add(VK.note("Suma bien: " + ok, "muted"))
            c2.add(QLabel(r.get("lineup", "Alineación").upper(), objectName="faint"))
            for p in d["lineup"]:
                c2.add(QLabel(f"{p['number']:>3}   {p['label']}" + ("" if p["public"] else "   · solo dorsal")))
            if any(not p["public"] for p in d["lineup"]):
                c2.add(VK.note("Quien no puede publicarse sale solo con el dorsal: así consta en SPORTS.", "warn"))
            c2.add(QLabel("GOLEADORES" if r.get("scoring") != "points" else "PUNTOS", objectName="faint"))
            for line in d["scorers_us"] or [f"{p['label']}  {p['points']}" for p in d["points"]] or ["—"]:
                c2.add(QLabel(line))
        else:
            self.manual_edits = {}
            for key, label, example in MANUAL_FIELDS:
                e = QLineEdit(d.get(key, "") if isinstance(d.get(key), str) else "")
                e.setPlaceholderText("Por ejemplo: " + example)
                e.setAccessibleName(label)
                e.editingFinished.connect(lambda k=key, w=e: self.set_manual(k, w.text()))
                c1.add(QLabel(label, objectName="faint"))
                c1.add(e)
                self.manual_edits[key] = e
            c2.add(VK.note("Sin SPORTS también funciona: escribe lo que quieras que salga. La alineación y los "
                           "goleadores, separados por comas.", "muted"))
            for key, label, example in (("lineup", "Alineación (dorsal y nombre)", "1 Nora, 4 Leo, 10 Vega"),
                                        ("scorers_us", "Goleadores", "Vega 12', Soler 77'"), ("mvp", "Mejor jugador", "10 Vega")):
                val = d.get(key) or []
                if key == "mvp":
                    val = [{"number": d.get("mvp_number"), "label": val}] if val else []
                e = QLineEdit(", ".join(f"{x.get('number') or ''} {x['label']}".strip() if isinstance(x, dict) else str(x) for x in val))
                e.setPlaceholderText(example)
                e.setAccessibleName(label)
                e.editingFinished.connect(lambda k=key, w=e: self.set_manual(k, w.text()))
                self.manual_edits[key] = e
                c2.add(QLabel(label, objectName="faint"))
                c2.add(e)
        self.club_colors = QCheckBox("Los colores cambian con el club")
        self.club_colors.setChecked(self.pack.get("club_colors", True))
        self.club_colors.toggled.connect(self.set_club_colors)
        c3.add(self._preview_row(["previa", "alineacion", "resultado"], "post", 110))
        c3.add(self.club_colors)
        if self.ev:
            t = QCheckBox("Ponerla en el resumen (clasificación)")
            t.setChecked(SM.match_of(self.ev)["table"]["on"])
            t.toggled.connect(self.set_table)
            c3.add(t)

    def _kv(self, k: str, v: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel(k, objectName="muted"))
        h.addStretch(1)
        h.addWidget(QLabel(v or "—"))
        return w

    def set_manual(self, key: str, text: str) -> None:
        d = dict(self.pack["data"])
        if key == "lineup":
            d[key] = [{"number": t.split()[0] if t.split() and t.split()[0].isdigit() else "",
                       "label": " ".join(t.split()[1:]) if t.split() and t.split()[0].isdigit() else t.strip(),
                       "line": "", "public": True, "x": 0.5, "y": 0.5} for t in text.split(",") if t.strip()]
            pos = SM.formation(d[key])
            for p, (x, y) in zip(d[key], pos):
                p["x"], p["y"] = x, y
        elif key == "mvp":
            n, _, name = text.strip().partition(" ")
            d["mvp_number"], d["mvp"] = (n, name.strip()) if n.isdigit() else ("", text.strip())
        elif key == "scorers_us":
            d[key] = [t.strip() for t in text.split(",") if t.strip()]
        else:
            d[key] = text.strip()
            if key == "score":
                a = SM.parse_score(text)
                d["score_us"], d["score_them"] = (str(a[0]), str(a[1])) if a else ("", "")
        PE.apply(self.pack, d)
        self.save()

    def pick_crest(self, key: str) -> None:
        p = self._ask_file("Escudo", "Imágenes (*.png *.jpg *.jpeg *.webp *.svg)")
        if not p:
            return
        if key == "crest_club":
            self.doc["crest"] = p
        else:
            self.ev.setdefault("match", {})["crest_rival"] = p
        if self.on_club_changed:
            self.on_club_changed(self.doc)
        self.reload_data()

    def set_table(self, on: bool) -> None:
        m = self.ev.setdefault("match", {})
        m.setdefault("table", {"on": False, "rows": []})["on"] = bool(on)
        if self.on_club_changed:
            self.on_club_changed(self.doc)
        self.reload_data()

    def set_club_colors(self, on: bool) -> None:
        self.pack["club_colors"] = bool(on)
        self.save()
        self.refresh()

    def reload_data(self) -> None:
        """Vuelve a leer SPORTS y pone los datos nuevos (lo retocado a mano no se toca)."""
        if self.ev:
            PE.apply(self.pack, MD.from_sports(self.doc, self.ev))
            self.save()
        self.refresh()

    # ------------------------------------------------------------------ 2 · fotos
    def _photos_page(self) -> QWidget:
        page = VK.Page("Las fotos", "Propuestas de la sesión de EVENTS. Cambias la que quieras con un toque.")
        self.photo_cards = page.row("Cada pieza, su foto", "Para la pieza elegida", stretches=(2, 5))
        self.photo_piece = "previa"
        self.photo_next = page.primary("Ver las cinco piezas")
        self.photo_next.clicked.connect(lambda: self.go("pieces"))
        return page

    def _fill_photos(self) -> None:
        c1, c2 = self.photo_cards
        for c in self.photo_cards:
            _clear(c)
        if self.ev and not self.rows:
            self.rows = PP.rows(self.doc, self.ev)
        for pid, name in PHOTO_PIECES:
            paths = self.pack["photos"].get(pid, [])
            b = QPushButton(f"{name}\n{len(paths)} foto{'s' if len(paths) != 1 else ''}" if pid == "resumen" else
                            f"{name}\n{os.path.basename(paths[0]) if paths else 'sin foto'}", checkable=True)
            b.setChecked(pid == self.photo_piece)
            b.clicked.connect(lambda _=False, p=pid: self._set_photo_piece(p))
            c1.add(b)
        c1.add(VK.note("La alineación no lleva foto en estos estilos.", "faint"))
        self.photo_list = QListWidget()
        self.photo_list.setViewMode(QListWidget.IconMode)
        self.photo_list.setIconSize(QSize(120, 120))
        self.photo_list.setResizeMode(QListWidget.Adjust)
        self.photo_list.setMinimumHeight(360)
        chosen = set(self.pack["photos"].get(self.photo_piece, []))
        for r in self.rows:
            it = QListWidgetItem(os.path.basename(r["path"]))
            th = r.get("thumb") or r["path"]
            it.setIcon(QIcon(QPixmap(th).scaled(120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            it.setData(Qt.UserRole, r["path"])
            if not r["ok"]:
                it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
                it.setToolTip(PP.why_text(r))
            it.setSelected(r["path"] in chosen)
            self.photo_list.addItem(it)
        self.photo_list.itemClicked.connect(self._photo_clicked)
        c2.add(self.photo_list, 1)
        s = PP.summary(self.rows)
        if s["blocked"]:
            c2.add(VK.note(f"{_n(s['blocked'], 'foto no se propone', 'fotos no se proponen')}: sale "
                           f"{', '.join(s['blocked_names']) or 'alguien'} y no se puede publicar su imagen. "
                           "Tampoco se va al fondo.", "warn"))
        if s["unconfirmed"]:
            c2.add(VK.note(f"{_n(s['unconfirmed'], 'foto está', 'fotos están')} sin confirmar quién sale. No se "
                           "proponen hasta que lo confirmes en SPORTS.", "warn"))
        if not self.rows:
            c2.add(VK.note("No hay fotos de EVENTS para este partido: elige una del disco.", "empty"))
        row = QHBoxLayout()
        b = VK.button("Otra foto del disco…", "ghost")
        b.clicked.connect(self.photo_from_disk)
        row.addWidget(b)
        self.cut = QCheckBox("Recortar la figura (el fondo se quita en tu equipo)")
        self.cut.setChecked(bool(self.pack.get("cut", True)))
        self.cut.toggled.connect(self.set_cut)
        row.addWidget(self.cut)
        row.addStretch(1)
        c2.add(row)

    def _set_photo_piece(self, pid: str) -> None:
        self.photo_piece = pid
        self.refresh()

    def _photo_clicked(self, it: QListWidgetItem) -> None:
        self.choose_photo(it.data(Qt.UserRole))

    def choose_photo(self, path: str) -> None:
        """Pone la foto en la pieza elegida (en el resumen, añade o quita hasta cuatro)."""
        pid = self.photo_piece
        cur = list(self.pack["photos"].get(pid, []))
        if pid == "resumen":
            if path not in cur and len(cur) >= 4:
                return self._info("El resumen lleva cuatro fotos: quita antes una (tócala otra vez).")
            cur = [p for p in cur if p != path] if path in cur else cur + [path]
        else:
            cur = [path]
        PE.set_photos(self.pack, pid, cur)
        PP.keep_frames(self.pack, getattr(self, "rows", []) or [])
        self.save()
        self.refresh()

    def photo_from_disk(self) -> None:
        p = self._ask_file("Una foto", "Fotos (*.jpg *.jpeg *.png *.tif *.tiff *.webp)")
        if p:
            self.choose_photo(p)

    def set_cut(self, on: bool) -> None:
        self.pack["cut"] = bool(on)
        self.save()

    def cutouts(self) -> dict:
        """Recortes ya hechos (PNG en los diseños de GRAPHICS); los que faltan se hacen en un hilo al exportar."""
        return dict(self.pack.get("cutouts") or {}) if self.pack.get("cut", True) else {}

    def make_cutouts(self) -> dict:
        """Quita el fondo de las fotos que van en capas «cutout» del estilo (la foto nunca se toca)."""
        import numpy as np
        from PIL import Image
        done = dict(self.pack.get("cutouts") or {})
        need = set()
        for pid, sizes in self.style_doc["pieces"].items():
            if any(L.get("cutout") for Ls in sizes.values() for L in Ls):
                need |= set(self.pack["photos"].get(pid, []))
        for p in sorted(need):
            if p in done and os.path.exists(done[p]):
                continue
            try:
                with Image.open(p) as im:
                    rgb = np.asarray(im.convert("RGB"))
                rgba, used = G.remove_background(rgb)
                done[p] = G.save_cutout(rgba, G.cutout_path(self.cfg, p, used))
            except Exception:
                continue                  # sin recorte, la foto entera: se ve igual de bien
        return done

    # ------------------------------------------------------------------ 3 · piezas
    def _pieces_page(self) -> QWidget:
        page = VK.Page("Las cinco piezas, en las tres medidas", "Todo a la vista. Doble clic en una para "
                                                                "retocarla en GRAPHICS.")
        self.piece_cards = page.row("", "Antes de exportar", stretches=(6, 2))
        self.sel_piece = "resultado"
        self.style_box = QComboBox()
        self.style_box.currentIndexChanged.connect(lambda _i: self.set_style(self.style_box.currentData()))
        nxt = page.primary("Seguir: exportar")                      # como «Seguir: las fotos»: aún no exporta nada
        nxt.clicked.connect(lambda: self.go("export"))
        at = page.head_row.indexOf(nxt)
        page.head_row.insertWidget(at, self.style_box)
        page.head_row.insertWidget(at, QLabel("Estilo"))
        return page

    def _fill_pieces(self) -> None:
        self.pull_graphics()
        grid_card, side = self.piece_cards
        for c in self.piece_cards:
            _clear(c)
        self.style_box.blockSignals(True)
        self.style_box.clear()
        for s in ST.all_styles(self.cfg):
            self.style_box.addItem(s["name"], s["id"])
        self.style_box.setCurrentIndex(max(0, self.style_box.findData(self.pack["style"])))
        self.style_box.blockSignals(False)
        grid = QGridLayout()
        pieces = K.kind("match")["pieces"]
        for c, pc in enumerate(pieces):
            grid.addWidget(QLabel(pc["name"], objectName="muted"), 0, c + 1, Qt.AlignCenter)
        self.piece_labels, self.fit_boxes = {}, {}
        for r, sz in enumerate(PE.SIZE_ORDER):
            s = PE.SIZES[sz]
            grid.addWidget(QLabel(f"{s['name']}\n{s['ratio']}", objectName="muted"), r + 1, 0)
            for c, pc in enumerate(pieces):
                lab = _PieceLabel(pc["id"], sz)
                lab.clicked.connect(self.select_piece)
                lab.double.connect(self.open_in_graphics)
                lab.setPixmap(self.piece_pixmap(pc["id"], sz, THUMB))
                lab.setEnabled(self.pack["pieces"][pc["id"]]["on"])
                grid.addWidget(lab, r + 1, c + 1, Qt.AlignCenter)
                self.piece_labels[(pc["id"], sz)] = lab
        grid_card.add(grid)
        self._fill_side(side)

    def piece_pixmap(self, pid: str, size: str, width: int) -> QPixmap:
        d, info = PR.design(self.pack, pid, size, self.style_doc, self.cutouts())
        self.fit_boxes.update(info["fits"]) if hasattr(self, "fit_boxes") else None
        img: QImage = G.render_image(d, self.cache, width / d["w"], True)
        return QPixmap.fromImage(img)

    def _fill_side(self, side) -> None:
        if self.privacy:
            side.add(VK.note("Un permiso ha cambiado", "warn"))
            for text in self.privacy + ["Lo que ya habías exportado sigue en su carpeta: bórralo y, si lo publicaste, retíralo."]:
                side.add(VK.note(text, "muted"))
        if self.pending_rows:
            side.add(VK.note("Hay un dato nuevo en SPORTS", "warn"))
            for row in self.pending_rows:
                pieces = ", ".join(K.piece("match", p)["name"].lower() for p in row["pieces"]) or "ninguna"
                side.add(VK.note(f"«{row['key']}»: era {_short(row['old'])} y ahora es {_short(row['new'])}. "
                                 f"Afecta a: {pieces}.", "muted"))
                if row["kept"]:
                    side.add(VK.note("Lo que escribiste tú se queda: " + ", ".join(
                        f"{K.piece('match', p)['name']} · {s}" for p, s in row["kept"]), "muted"))
            h = QHBoxLayout()
            for text, fn in (("Cambiar en estas", self.apply_pending), ("Una por una", self.apply_one),
                             ("Ahora no", self.dismiss_pending)):
                b = VK.button(text, "primary" if text == "Cambiar en estas" else "ghost")
                b.clicked.connect(fn)
                h.addWidget(b)
            side.add(h)
        miss = PE.missing(self.pack, self.style_doc)
        for m in miss:
            side.add(VK.note(m["text"], "warn"))
            h = QHBoxLayout()
            b1 = VK.button(m["action"], "primary")
            b1.clicked.connect(lambda _=False: self.go("data"))
            b2 = VK.button("Dejarla así", "ghost")
            b2.clicked.connect(lambda _=False, m=m: (PE.leave(self.pack, m["piece"], m["slot"]), self.save(),
                                                     self.refresh()))
            h.addWidget(b1)
            h.addWidget(b2)
            side.add(h)
        for w in PE.long_names(self.pack, self.fit_boxes):
            side.add(VK.note("SI UN NOMBRE NO CABE", "faint"))
            side.add(VK.note(w["message"], "muted"))
            e = QLineEdit(self.pack["names"].get("rival_short") or w["suggest"])
            b = VK.button("Usar este nombre corto", "ghost")
            b.clicked.connect(lambda _=False, e=e: (PE.set_short_name(self.pack, e.text()), self.save(),
                                                    self.refresh()))
            side.add(e)
            side.add(b)
        if not (self.pending_rows or miss):
            side.add(VK.note("Todo listo para exportar.", "muted"))
        # retocar la pieza elegida sin perder el enlace
        pc = K.piece("match", self.sel_piece)
        side.add(QLabel(f"EN ESTA PIEZA · {pc['name'].upper()}", objectName="faint"))
        opt = PE.optional(self.style_doc)
        if opt:
            side.add(QLabel("EN ESTE ESTILO, CON UN CLIC", objectName="faint"))
            for sid in opt:
                cb = QCheckBox(PE.OPTIONAL_NAMES.get(sid, sid))
                cb.setChecked(PE.shown(self.pack, self.style_doc, sid))
                cb.toggled.connect(lambda v, sid=sid: (PE.set_shown(self.pack, sid, v), self.save(), self.refresh()))
                side.add(cb)
        on = QCheckBox("Exportar esta pieza")
        on.setChecked(self.pack["pieces"][pc["id"]]["on"])
        on.toggled.connect(lambda v: (PE.set_on(self.pack, pc["id"], v), self.save(), self.refresh()))
        side.add(on)
        for s in pc["slots"]:
            if s["kind"] != "text":
                continue
            v = PE.value(self.pack, pc["id"], s["id"])
            row = QHBoxLayout()
            e = QLineEdit(v if isinstance(v, str) else "")
            e.setPlaceholderText(s["id"])
            e.editingFinished.connect(lambda sid=s["id"], w=e: self.set_text(pc["id"], sid, w.text()))
            row.addWidget(e, 1)
            hand = PE.is_hand(self.pack, pc["id"], s["id"])
            row.addWidget(QLabel("a mano" if hand else ("enlazado" if s["bind"] else "texto"), objectName="faint"))
            if hand and s["bind"]:
                b = VK.button("Volver a enlazar", "ghost")
                b.clicked.connect(lambda _=False, sid=s["id"]: (PE.relink(self.pack, pc["id"], sid), self.save(),
                                                                self.refresh()))
                row.addWidget(b)
            side.add(row)
        for sz in PE.SIZE_ORDER:
            if RT.retouched(self.pack, pc["id"], sz) and RT.entry(self.pack, pc["id"], sz)["style"] == self.pack["style"]:
                side.add(VK.note(f"{PE.SIZES[sz]['name']}: retocada en GRAPHICS. Los datos le siguen llegando.",
                                 "muted"))
                b = VK.button("Volver a como era", "ghost")
                b.clicked.connect(lambda _=False, sz=sz: (RT.drop(self.pack, pc["id"], sz), self.save(),
                                                          self.refresh()))
                side.add(b)
        side.add(VK.note("Si algo lo cambiaste tú y también en SPORTS, te enseño los dos y eliges.", "faint"))

    def select_piece(self, pid: str, _size: str = "") -> None:
        self.sel_piece = pid
        self.refresh()

    def set_text(self, pid: str, sid: str, text: str) -> None:
        if text == (PE.value(self.pack, pid, sid) or ""):
            return
        PE.set_hand(self.pack, pid, sid, text)
        self.save()
        self.refresh()

    def pull_graphics(self) -> list:
        """Trae lo retocado en GRAPHICS desde la última vez (al volver a la ventana, antes de pintar y de exportar)."""
        got = RT.pull_all(self.pack, self._style)
        if got:
            self.save()
        return got

    def changeEvent(self, ev) -> None:
        super().changeEvent(ev)
        if ev.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "pages"):
            if self.pull_graphics():
                self.refresh()

    def set_style(self, sid: str) -> None:
        if not sid or sid == self.pack["style"]:
            return
        mine = [k for k, e in RT.entries(self.pack).items() if e.get("free") and e.get("style") == self.pack["style"]]
        if mine and not self._ask(f"{_n(len(mine), 'pieza retocada', 'piezas retocadas')} en GRAPHICS no se "
                                  "verán con otro estilo (los textos sí). Vuelven si eliges otra vez este. "
                                  "¿Cambiar el estilo?"):
            self.style_box.setCurrentIndex(max(0, self.style_box.findData(self.pack["style"])))
            return
        self.pack["style"] = sid
        self.style_doc = self._style(sid)
        self.save()
        self.refresh()

    def apply_pending(self) -> None:
        PE.apply(self.pack, self._data())
        self.pending_rows = []
        self.save()
        self.refresh()

    def apply_one(self) -> None:
        """«Una por una»: pregunta pieza a pieza."""
        new = self._data()
        for row in list(self.pending_rows):
            for pid in row["pieces"]:
                if self._ask(f"¿Cambiar «{row['key']}» en {K.piece('match', pid)['name'].lower()}?"):
                    PE.apply(self.pack, new, keys=[row["key"]], pieces=[pid])
        self.pack["data"] = new
        self.pending_rows = []
        self.save()
        self.refresh()

    def dismiss_pending(self) -> None:
        self.pending_rows = []
        self.refresh()

    def open_in_graphics(self, pid: str, size: str) -> str:
        """Guarda la pieza como diseño de GRAPHICS (enlazado al pack) y la abre allí; devuelve la ruta. Lo que se
        cambie allí vuelve al pack (`packs.roundtrip`); antes de la primera vez se dice qué vuelve y qué no."""
        self.pull_graphics()
        e = RT.entry(self.pack, pid, size)
        if e and os.path.exists(e["path"]) and e.get("style") == self.pack["style"]:
            path = e["path"]                          # la misma pieza retocada: se sigue donde se dejó
        else:
            if not self._ask(RT.BEFORE_OPEN):
                return ""
            d, _ = PR.design(self.pack, pid, size, self.style_doc, self.cutouts())
            d["name"] = f"{self.pack['name']} · {d['name']}"
            path = G.save(d, G.designs_dir(self.cfg))
            RT.link(self.pack, pid, size, path)
            self.save()
        if self.host is not None and hasattr(self.host, "open_in"):
            self.host.open_in("graphics", path, "sports" if self.ev else "graphics", True)
        return path

    # ------------------------------------------------------------------ 4 · exportar
    def _export_page(self) -> QWidget:
        page = VK.Page("Exportar todo", "Quince archivos de una vez, cada uno con su nombre y su medida.")
        self.export_cards = page.row("Qué sale", "Comprobado", stretches=(3, 2))
        self.export_btn = page.primary("Exportar")
        self.export_btn.clicked.connect(self.export)
        return page

    def _fill_export(self) -> None:
        c1, c2 = self.export_cards
        for c in self.export_cards:
            _clear(c)
        n = sum(1 for p in self.pack["pieces"].values() if p["on"])
        self.size_checks = {}
        for sz in PE.SIZE_ORDER:
            s = PE.SIZES[sz]
            dims = f"{s['w']} × {s['h']}" if s["unit"] == "px" else "PDF de imprenta"
            cb = QCheckBox(f"{s['name']} {s['ratio']} · {n} piezas · {dims}")
            cb.setChecked(sz in self.pack["sizes"])
            self.size_checks[sz] = cb
            c1.add(cb)
        self.fmt_png = QRadioButton("PNG")
        self.fmt_jpg = QRadioButton("JPG")
        (self.fmt_jpg if self.pack.get("fmt") == "jpg" else self.fmt_png).setChecked(True)
        h = QHBoxLayout()
        h.addWidget(QLabel("Para redes"))
        h.addWidget(self.fmt_png)
        h.addWidget(self.fmt_jpg)
        h.addStretch(1)
        c1.add(h)
        self.bleed = QCheckBox("Cartel: sangrado de 3 mm y marcas")
        self.bleed.setChecked(self.pack.get("bleed", True))
        c1.add(self.bleed)
        self.folder = QLineEdit(self.pack.get("folder") or self._default_folder())
        b = VK.button("Elegir…", "ghost")
        b.clicked.connect(self._pick_folder)
        h = QHBoxLayout()
        h.addWidget(self.folder, 1)
        h.addWidget(b)
        c1.add(QLabel("DÓNDE", objectName="faint"))
        c1.add(h)
        c1.add(VK.note("Se llaman solas: 01_previa_post.png, 01_previa_historia.png… Nunca se pisa un archivo.",
                       "faint"))
        blocked = [p for p in self.pack["data"].get("lineup", []) if not p.get("public", True)]
        c2.add(VK.note("Todos los datos puestos." if not PE.missing(self.pack, self.style_doc) else
                       "Falta algún dato: mira «Piezas».", "muted" if not PE.missing(self.pack, self.style_doc) else "warn"))
        c2.add(VK.note(("Quien no puede publicarse sale solo con el dorsal." if blocked else
                        "Nadie sin permiso en las fotos."), "muted"))
        c2.add(VK.note("No publica nada en redes por ti.", "faint"))
        self.export_result = QLabel("")
        self.export_result.setWordWrap(True)
        c2.add(self.export_result)
        for text, fn in (("Abrir la carpeta", self.open_folder), ("Guardar como pack…", self.save_as_pack)):
            bb = VK.button(text, "ghost")
            bb.clicked.connect(fn)
            c2.add(bb)

    def _default_folder(self) -> str:
        if self.ev and self.ev.get("sessions"):
            return os.path.join(self.ev["sessions"][0]["folder"], "Jornada")
        return os.path.join(os.path.expanduser("~"), "Pictures", "PhootFlow", "Jornada")

    def _pick_folder(self) -> None:
        p = QFileDialog.getExistingDirectory(self, "Dónde guardar las piezas", self.folder.text())
        if p:
            self.folder.setText(p)

    def export(self) -> None:
        self.pull_graphics()
        if self.ev:                                 # el permiso puede haber cambiado con la ventana abierta
            self.rows = PP.rows(self.doc, self.ev)
            changed = PP.recheck(self.pack, self.doc, self.ev, self.rows, self._data())
            if changed and changed != self.privacy:
                self.privacy = changed
                self.save()
                self.refresh()
                self._info("\n".join(changed) + "\n\nMira las piezas y vuelve a exportar.")
                return
        sizes = [s for s, cb in self.size_checks.items() if cb.isChecked()]
        if not sizes:
            self._info("Elige al menos una medida.")
            return
        self.pack.update(sizes=sizes, fmt="jpg" if self.fmt_jpg.isChecked() else "png", bleed=self.bleed.isChecked(),
                         folder=self.folder.text())
        self.save()
        self.export_btn.setEnabled(False)
        self.export_result.setText("Exportando…")
        pack, st, folder = PE.normalize(self.pack), self.style_doc, self.folder.text()
        cut = self.pack.get("cut", True)

        def work():
            cuts = self.make_cutouts() if cut else {}
            res = PR.export_all(dict(pack, cutouts=cuts), st, folder, sizes, pack["fmt"],
                                marks=pack["bleed"], cutouts=cuts)
            res["cutouts"] = cuts
            return res
        self._run(work, self._exported)

    def _exported(self, res) -> None:
        self.export_btn.setEnabled(True)
        kind, val = res
        if kind == "error":
            self.export_result.setText(f"No se pudo exportar: {val}")
            return
        if val.get("cutouts"):
            self.pack["cutouts"] = val["cutouts"]
            self.save()
        notes = "\n".join(sorted(set(val["notes"])))
        self.export_result.setText(f"Hecho: {len(val['files'])} archivos en {self.folder.text()}" +
                                   (f"\n{notes}" if notes else ""))
        self.last_export = val

    def open_folder(self) -> None:
        if os.path.isdir(self.folder.text()):
            sistema.open_path(self.folder.text())

    def save_as_pack(self) -> str:
        name, ok = self._ask_text("Guardar como pack", "Cómo se llama (para repetirla la próxima jornada):",
                                  self.pack["name"])
        if not ok:
            return ""
        path = PE.save_template(self.cfg, self.pack, name)
        self._info("Guardado en «Mis packs». Se guardan las piezas, sus retoques, el estilo y los colores; no se "
                   "guardan resultados, nombres, dorsales ni fotos de nadie.")
        return path

    # ------------------------------------------------------------------ utilidades
    def _run(self, fn, then) -> None:
        if self.sync:
            try:
                then(("ok", fn()))
            except Exception as e:
                then(("error", e))
            return
        t = _Run(fn)
        t.done.connect(then)
        t.finished.connect(lambda: self._threads.remove(t) if t in self._threads else None)
        self._threads.append(t)
        t.start()

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "Jornada de partido", text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Jornada de partido", text) == QMessageBox.Yes

    def _ask_text(self, title: str, text: str, value: str) -> tuple[str, bool]:
        return QInputDialog.getText(self, title, text, text=value)

    def _ask_file(self, title: str, flt: str) -> str:
        return QFileDialog.getOpenFileName(self, title, "", flt)[0]

    def _preview_row(self, pieces: list[str], size: str, width: int) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.fit_boxes = getattr(self, "fit_boxes", {})
        for pid in pieces:
            lab = QLabel()
            lab.setPixmap(self.piece_pixmap(pid, size, width))
            h.addWidget(lab)
        h.addStretch(1)
        return w

    def closeEvent(self, ev) -> None:
        for t in list(self._threads):
            t.wait(30000)
        try:
            self.save()
        except OSError:
            pass
        super().closeEvent(ev)


class _PieceLabel(QLabel):
    clicked = Signal(str, str)
    double = Signal(str, str)

    def __init__(self, pid: str, size: str):
        super().__init__()
        self.pid, self.size = pid, size
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        self.clicked.emit(self.pid, self.size)

    def mouseDoubleClickEvent(self, e):
        self.double.emit(self.pid, self.size)


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _clear(card) -> None:
    """Vacía una tarjeta de `view_kit` sin quitarle su rótulo."""
    keep = 1 if card.title is not None else 0
    while card.lay.count() > keep:
        it = card.lay.takeAt(keep)
        if it.widget():
            it.widget().hide()
            it.widget().setParent(None)
        elif it.layout():
            VK.clear_layout(it.layout())


def _short(v) -> str:
    if isinstance(v, list):
        return f"{len(v)} líneas"
    if isinstance(v, dict):
        return v.get("path") or v.get("initials") or "—"
    return f"«{v}»" if v else "nada"


def open_window(cfg_dir: str, parent=None, **kw) -> PackWindow:
    w = PackWindow(cfg_dir, parent=parent, **kw)
    w.show()
    return w


# ------------------------------------------------------------------ desde GRAPHICS: estilo y de dónde salen los datos
def sports_matches(cfg_dir: str) -> list[tuple[dict, dict]]:
    """(club, partido) de SPORTS que los packs saben llevar (fútbol y baloncesto), el más reciente primero."""
    try:
        from sports.store import STORE
    except ImportError:
        return []
    out = []
    try:
        clubs = STORE.list_projects(cfg_dir)
    except OSError:
        return []
    for c in clubs:
        try:
            doc = STORE.load(cfg_dir, c["id"])
        except (OSError, ValueError, KeyError):
            continue
        for e in doc.get("events", []):
            if SM.rules(e.get("sport", "")) is not None:
                out.append((doc, e))
    return sorted(out, key=lambda de: de[1].get("date", ""), reverse=True)


class _StyleCard(QStyledItemDelegate):
    """Un estilo: sus cinco piezas a lo ancho, el nombre y su frase. Todas las tarjetas miden lo mismo; la elegida, con el borde del módulo."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, _o, _i) -> QSize:     # noqa: N802
        room = self.view.maximumViewportSize().width() - self.view.verticalScrollBar().sizeHint().width() - 4     # con la barra, la haya o no
        n = max(1, room // 300)
        w = room // n
        return QSize(w, round((w - 34) * STRIP[1] / STRIP[0]) + 34 + 3 * QFontMetrics(self.view.font()).height())

    def paint(self, p, o, i) -> None:
        on, tone = bool(o.state & QStyle.State_Selected), B.tone_of(OLD.tone(self.view))
        r = QRectF(o.rect).adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        hot = bool(o.state & (QStyle.State_MouseOver | QStyle.State_HasFocus))
        p.setPen(QPen(QColor(tone), 2) if on else QPen(QColor(T.EDGE_HOVER if hot else T.EDGE), 1))
        p.setBrush(QColor(T.SURFACE_3))
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 10, 10)
        w = r.width() - 26
        pic = QRectF(r.x() + 13, r.y() + 13, w, w * STRIP[1] / STRIP[0])
        i.data(Qt.DecorationRole).paint(p, pic.toRect())
        name, _, what = str(i.data(Qt.DisplayRole)).partition("\n")
        f = QFont(self.view.font())
        h = QFontMetrics(f).height()
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        y = pic.bottom() + 6
        p.drawText(QRectF(pic.x(), y, w, h), Qt.AlignLeft | Qt.AlignVCenter, name)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(QRectF(pic.x(), y + h, w, 2 * h), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, what)
        p.restore()


class StyleList(QListWidget):
    """Los estilos en tarjetas iguales, dos o más por fila según el ancho."""

    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Static)
        self.setResizeMode(QListWidget.Adjust)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setItemDelegate(_StyleCard(self))
        self.setMinimumHeight(338)

    def resizeEvent(self, e) -> None:     # noqa: N802
        super().resizeEvent(e)
        self.scheduleDelayedItemsLayout()

    def retone(self, _tone: str) -> None:
        self.scheduleDelayedItemsLayout()


class SourceDialog(QWidget):
    """«Packs» de GRAPHICS (lámina, pantalla 2): eliges estilo y de dónde salen los datos."""
    chosen = Signal(object)

    def __init__(self, cfg_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.Window, True)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("Packs")
        self.cfg = cfg_dir
        lay = QVBoxLayout(self)
        page = VK.Page("Packs", "Escribes los datos una vez y salen todas las piezas, en todas las medidas.")
        lay.addWidget(page)
        st_card = page.card("Jornada de partido · elige un estilo")
        self.styles = StyleList()
        sample = PE.new_pack("match", "grada", _sample_data())
        cache = G.ImageCache()
        for s in ST.all_styles(cfg_dir):
            it = QListWidgetItem(f"{s['name']}\n{s['description']}")
            it.setData(Qt.UserRole, s["id"])
            it.setIcon(QIcon(_strip(sample, s, cache)))
            self.styles.addItem(it)
        self.styles.setCurrentRow(0)
        st_card.add(self.styles)
        src, start = page.row("¿De dónde salen los datos?", "Partir de", stretches=(3, 2))
        self.matches = sports_matches(cfg_dir)
        self.r_sports = QRadioButton("De un partido de SPORTS" if self.matches else "De un partido de SPORTS · aún no hay ninguno")
        self.r_manual = QRadioButton("Los escribo yo · sin SPORTS también funciona")
        self.r_table = QRadioButton("Desde una tabla · Próximamente")
        self.r_table.setEnabled(False)
        self.match_box = QComboBox()
        for doc, e in self.matches:
            self.match_box.addItem(f"{doc['name']} – {e.get('rival', '')} · {MD.date_text(e.get('date', ''))}")
        (self.r_sports if self.matches else self.r_manual).setChecked(True)
        self.r_sports.setEnabled(bool(self.matches))
        self.match_box.setVisible(bool(self.matches))
        self.r_sports.toggled.connect(self.match_box.setEnabled)
        self.match_box.setEnabled(self.r_sports.isChecked())
        self.options = QWidget()
        opts = QVBoxLayout(self.options)
        opts.setContentsMargins(0, 0, 0, 0)
        opts.setSpacing(6)
        src.add(self.options)
        for w in (self.r_sports, self.match_box, self.r_manual, self.r_table):
            opts.addWidget(w)
        mine = PE.list_templates(cfg_dir, "match")
        self.tpl_box = QComboBox()
        self.tpl_box.addItem("Empezar de cero", None)
        for t in mine:
            self.tpl_box.addItem(f"Mis packs · {t['name']}", t)
        start.add(self.tpl_box)
        start.add(VK.note("Lo que guardes con «Guardar como pack…» sale aquí. Después vendrán más: boda, noche, mini sesión.", "faint"))
        for c in (src, start):
            c.lay.addStretch(1)
        go = page.primary("Usar este")
        go.clicked.connect(self.accept)
        self.resize(1120, 730)
        OLD.wear(self)

    def retone(self, tone: str) -> None:
        """Con el marco nuevo, cada origen en su caja: la elegida, con el borde del color del módulo; la que no se puede, apagada."""
        self.options.setStyleSheet("" if not tone else f"""
QRadioButton {{ padding: 3px 12px; border: 1px solid {T.EDGE}; border-radius: 9px; background: {T.SURFACE_2}; }}
QRadioButton:hover {{ background: {T.SURFACE_3}; }}
QRadioButton:checked {{ border: 2px solid {B.tone_of(tone)}; padding: 2px 11px; background: {T.SURFACE_3}; font-weight: 600; }}
QRadioButton:focus {{ border-color: {T.TEXT_STRONG}; text-decoration: none; }}
QRadioButton:disabled {{ color: {T.MUTED}; background: transparent; border-style: dashed; }}
QRadioButton::indicator:disabled {{ border-color: {T.EDGE}; background: transparent; }}""")

    def choice(self) -> dict:
        it = self.styles.currentItem()
        out = {"style": it.data(Qt.UserRole) if it else "grada", "template": self.tpl_box.currentData()}
        if self.r_sports.isChecked() and self.matches:
            doc, e = self.matches[self.match_box.currentIndex()]
            out.update(doc=doc, event_id=e["id"])
        return out

    def accept(self) -> None:
        self.chosen.emit(self.choice())
        self.close()


def _sample_data() -> dict:
    d = MD.empty()
    d.update(club="Ribera", club_short="Ribera", rival="Villar Norte", date="Sábado 16 de mayo", time="18:00",
             place="Campo de La Ribera", competition_line="Liga · Jornada 24", score="3-1", score_us="3",
             score_them="1", scorers_us=["Vega 12' 58'", "Soler 77'"], mvp="VEGA", mvp_number="10",
             lineup_title="Once inicial", crest_club={"path": "", "initials": "R"},
             crest_rival={"path": "", "initials": "VN"})
    return d


def _strip(pack: dict, st: dict, cache) -> QPixmap:
    """Las cinco piezas de un estilo en pequeño, una al lado de otra (con datos de muestra)."""
    w, h = 112, 140                              # al doble: en la tarjeta se ve reducida y nítida
    out = QPixmap(5 * (w + 8) - 8, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    for i, pc in enumerate(K.kind("match")["pieces"]):
        d, _ = PR.design(pack, pc["id"], "post", st)
        p.drawImage(i * (w + 8), 0, G.render_image(d, cache, w / d["w"], True))
    p.end()
    return out


def from_graphics(cfg_dir: str, parent=None, host=None, on_club_changed=None) -> SourceDialog:
    """Archivo › «Packs de diseños…» de GRAPHICS: el selector y, al elegir, la ventana."""
    dlg = SourceDialog(cfg_dir, parent)

    def save_club(doc):
        """Un escudo o la clasificación puestos desde aquí se guardan en el club (con su versión, como siempre)."""
        from sports.store import STORE
        STORE.save(cfg_dir, doc)

    def open_it(c):
        dlg.window_ = open_window(cfg_dir, parent, host=host, style=c["style"], template=c["template"],
                                  doc=c.get("doc"), event_id=c.get("event_id", ""),
                                  on_club_changed=on_club_changed or (save_club if c.get("doc") else None))
    dlg.chosen.connect(open_it)
    dlg.show()
    return dlg
