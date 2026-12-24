"""«Mi marca»: las piezas de BRAND STUDIO para quien no tiene el espacio (D-325, D-329; lámina «PanelMarca», vistas 2
a 4). Es una pantalla del Shell, como Library o Ajustes, y es lo único que abre la puerta del Shell sin WS-BRAND.

- Colores (con su nombre y su código), letras de títulos y de texto, logotipo para fondo claro y para fondo oscuro, y
  «Así queda» con todo junto. Los cambios se guardan solos en la marca de `brand_core` (la misma que usan GRAPHICS,
  FLOW y VECTOR); los documentos que la tienen puesta avisan con «La marca ha cambiado» y nada se actualiza solo.
- Si había varias marcas, la primera vez se elige cuál se edita (`brand_core.panel.set_mine`); las demás se siguen
  viendo y poniendo, y nada se borra. Sin ninguna, se crea aquí.
- Una línea, solo aquí, dice qué añade Brand Studio; «Ver ›» lo cuenta y «×» la quita para siempre. «Ver planes» no
  sale mientras WS-BRAND no se venda.
- `show(shell)` la pone en la zona de trabajo con su pestaña; «‹ Volver» regresa al módulo de antes.

Estilo común: objectName de theme.QSS y colores de theme.py; los colores de la marca solo se pintan en sus muestras y
en «Así queda».
"""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QFileDialog, QFontComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QPushButton, QRadioButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import theme as T
from brand_core import kit as BK
from brand_core import model as BM
from brand_core import panel as BP
from brand_core import store as BS

ROLE_NAMES = ("Principal", "Secundario", "Fondo", "Texto")
NOTICE_KEY = "brand/mine_notice_off"
STUDIO_FEATURES = ("Todas las marcas que quieras", "Manual de marca en PDF", "Tarjetas, carteles y papelería",
                   "Mockups y láminas", "Portal para tus clientes")


def settings() -> QSettings:
    return QSettings("PhootFlow", "PhootFlow")


def sellable() -> bool:
    """¿Se vende ya WS-BRAND? Mientras no, «Ver planes» no sale."""
    try:
        import derechos as D
        return bool(D.CATALOGO_V1["productos"]["WS-BRAND"]["vendible"])
    except Exception:  # noqa: BLE001
        return False


def _label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _button(text: str, name: str = "ghost") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    return b


def _card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("wsCard")
    v = QVBoxLayout(f)
    v.setContentsMargins(18, 16, 18, 16)
    v.setSpacing(10)
    if title:
        v.addWidget(_label(title, "cardTitle"))
    return f, v


def color_names(b: dict) -> list[tuple[str, str]]:
    """(nombre, código) de cada color: el suyo, o Principal, Secundario, Fondo, Texto por su sitio."""
    out = []
    for i, c in enumerate(b.get("colors") or []):
        name = c.get("name") or (ROLE_NAMES[i] if i < len(ROLE_NAMES) else f"Color {i + 1}")
        out.append((name, c["hex"]))
    return out


class Preview(QWidget):
    """«Así queda»: la marca junta, pintada con sus colores, sus letras y su logotipo."""

    def __init__(self):
        super().__init__()
        self.b = None
        self.setMinimumSize(300, 230)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_brand(self, b):
        self.b = b
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        b = self.b
        if not b:
            p.fillRect(r, QColor(T.SURFACE_3))
            return
        pal = BM.palette(b) + ["#1F4D3A", "#D9623B", "#F3E9DA", "#1B1F1C"]
        main, second, back, ink = (QColor(c[:7]) for c in pal[:4])
        f = BM.fonts_for(b)
        top = QRectF(r.x(), r.y(), r.width(), r.height() * 0.58)
        low = QRectF(r.x(), top.bottom(), r.width(), r.bottom() - top.bottom())
        p.fillRect(top, main)
        p.fillRect(low, back)
        lg = BM.logo_for(b, pal[0])
        path = (lg or {}).get("asset", {}).get("path", "")
        if path and os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                pm = pm.scaled(int(top.width() * 0.34), int(top.height() * 0.7), Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
                p.drawPixmap(int(top.x() + top.width() * 0.06), int(top.center().y() - pm.height() / 2), pm)
        ft = QFont(f["title"] or "Georgia")
        ft.setPixelSize(max(14, int(top.height() * 0.16)))
        ft.setBold(True)
        p.setFont(ft)
        p.setPen(back)
        p.drawText(top.adjusted(top.width() * 0.44, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap,
                   b.get("name") or "Mi marca")
        fb = QFont(f["body"] or "Segoe UI")
        fb.setPixelSize(max(10, int(low.height() * 0.13)))
        p.setFont(fb)
        p.setPen(ink)
        p.drawText(low.adjusted(16, 10, -16, 0), Qt.AlignTop | Qt.AlignLeft,
                   (b.get("identity") or {}).get("tagline") or "Así se ven tus colores y tus letras juntos.")
        btn = QRectF(low.x() + 16, low.bottom() - low.height() * 0.42, low.width() * 0.32, low.height() * 0.28)
        p.setPen(Qt.NoPen)
        p.setBrush(second)
        p.drawRoundedRect(btn, 6, 6)
        p.setPen(QColor("#FFFFFF") if BM.C.luminance(pal[1][:7]) < 0.5 else QColor("#111111"))
        p.drawText(btn, Qt.AlignCenter, "Ver más")
        p.end()


class ColorChip(QWidget):
    """Una muestra grande con su nombre y su código: clic = cambiarlo; clic derecho = nombre o quitar."""
    changed = Signal()

    def __init__(self, screen: "MyBrandScreen", idx: int, name: str, hex_: str):
        super().__init__()
        self.screen, self.idx = screen, idx
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.sw = QPushButton()
        self.sw.setFixedSize(64, 40)
        self.sw.setCursor(Qt.PointingHandCursor)
        self.sw.setToolTip("Clic: cambiar el color · clic derecho: nombre o quitar")
        self.sw.setStyleSheet(f"QPushButton {{ background: {hex_}; border: 1px solid rgba(255,255,255,0.18);"
                              f" border-radius: 8px; }}")
        self.sw.clicked.connect(self.pick)
        self.sw.setContextMenuPolicy(Qt.CustomContextMenu)
        self.sw.customContextMenuRequested.connect(self.menu)
        v.addWidget(self.sw)
        v.addWidget(_label(name))
        v.addWidget(_label(hex_.upper(), "faint"))

    def pick(self):
        cur = self.screen.b["colors"][self.idx]["hex"]
        c = self.screen.ask_color(cur)
        if c:
            self.screen.b["colors"][self.idx]["hex"] = c
            self.screen.save()

    def menu(self, pos):
        m = QMenu(self)
        a_name = m.addAction("Ponerle nombre…")
        a_del = m.addAction("Quitar este color")
        act = m.exec(self.sw.mapToGlobal(pos))
        if act is a_name:
            name, ok = QInputDialog.getText(self, "Nombre del color", "Nombre:",
                                            text=self.screen.b["colors"][self.idx].get("name", ""))
            if ok:
                self.screen.b["colors"][self.idx]["name"] = name.strip()
                self.screen.save()
        elif act is a_del:
            del self.screen.b["colors"][self.idx]
            self.screen.save()


class MyBrandScreen(QScrollArea):
    """La pantalla. `back` = volver al módulo de antes."""

    back = Signal()

    def __init__(self, cfg_dir: str, shell=None):
        super().__init__()
        self.cfg = cfg_dir
        self.shell = shell
        self.b = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setObjectName("root")
        body = QWidget()
        self.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(28, 22, 28, 22)
        self.lay.setSpacing(16)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        self.h1 = _label("Mi marca", "h1")
        col.addWidget(self.h1)
        self.sub = _label("Se usa en GRAPHICS, FLOW y VECTOR. Los cambios se guardan solos.", "muted")
        col.addWidget(self.sub)
        head.addLayout(col, 1)
        self.b_back = _button("‹ Volver")
        self.b_back.clicked.connect(self.back.emit)
        head.addWidget(self.b_back, 0, Qt.AlignTop)
        self.lay.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(16)
        self.lay.addLayout(self.body)
        self.lay.addStretch(1)
        self.ask_color = self._ask_color     # sustituibles en pruebas
        self.ask_file = self._ask_file
        self.refresh()

    # ---------------------------------------------------------------- diálogos
    def _ask_color(self, cur: str) -> str:
        c = QColorDialog.getColor(QColor(cur), self, "Color de la marca")
        return c.name(QColor.HexRgb).upper() if c.isValid() else ""

    def _ask_file(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, "Logotipo", "", "Imágenes (*.png *.jpg *.jpeg *.svg *.webp)")
        return path

    def title(self) -> str:
        return f"Mi marca · {self.b['name']}" if self.b else "Mi marca"

    # ---------------------------------------------------------------- contenido
    def _clear(self):
        import workspaces.view_kit as VK
        VK.clear_layout(self.body)

    def refresh(self) -> None:
        self._clear()
        if BP.needs_choice(self.cfg):
            return self._chooser()
        bid = BP.mine(self.cfg)
        self.b = BS.load_raw(self.cfg, bid) if bid else None
        if self.b is None:
            return self._create()
        self.h1.setText(self.title())
        self._editor()

    def _create(self):
        self.h1.setText("Mi marca")
        card, v = _card("Crea tu marca")
        v.addWidget(_label("Pon un nombre; después eliges sus colores, sus letras y su logotipo.", "muted", True))
        self.name_ed = QLineEdit()
        self.name_ed.setPlaceholderText("Nombre de la marca")
        v.addWidget(self.name_ed)
        b = _button("Crear mi marca", "primary")
        b.clicked.connect(lambda: self.create(self.name_ed.text()))
        v.addWidget(b, 0, Qt.AlignLeft)
        self.body.addWidget(card)

    def create(self, name: str) -> dict | None:
        if not name.strip():
            return None
        b = BS.create(self.cfg, name.strip())
        BP.set_mine(self.cfg, b["id"])
        BK.set_active(self.cfg, b["id"])
        self.refresh()
        return b

    def _chooser(self):
        """Vista 3: varias marcas de antes. Se elige una para editar; las demás se siguen usando."""
        brands = BS.list_brands(self.cfg)
        self.h1.setText("Mi marca")
        card, v = _card()
        v.addWidget(_label(f"Tienes {len(brands)} marcas. ¿Cuál quieres poder editar?", "h1"))
        self.choice = QButtonGroup(self)
        for i, s in enumerate(brands):
            full = BS.load(self.cfg, s["id"]) or {}
            pal = BM.palette(full) if full else []
            row = QRadioButton(f"  {s.get('name') or 'Marca sin nombre'}")
            pm = QPixmap(16, 16)
            pm.fill(QColor(pal[0][:7] if pal else T.FAINT))
            row.setIcon(pm)
            row.setProperty("bid", s["id"])
            row.setChecked(s["id"] == (BK.active_id(self.cfg) or brands[0]["id"]))
            self.choice.addButton(row, i)
            v.addWidget(row)
        others = len(brands) - 1
        words = {1: "La otra no se borra: la sigues", 2: "Las otras dos no se borran: las sigues"}
        v.addWidget(_label(words.get(others, f"Las otras {others} no se borran: las sigues")
                           + " poniendo en tus diseños.", "muted", True))
        ok = _button("Usar esta", "primary")
        ok.clicked.connect(self.choose)
        v.addWidget(ok, 0, Qt.AlignLeft)
        self.body.addWidget(card)
        info, iv = _card("Qué pasa con lo que ya tenías")
        for t in ("✓ Todas tus marcas se ven y se ponen como siempre.", "✓ Tus diseños no cambian.",
                  "✓ Manuales, tarjetas y mockups siguen guardados. Si vuelves a tener Brand Studio, están ahí.",
                  "✗ No se crean marcas nuevas aquí: eso es de Brand Studio."):
            iv.addWidget(_label(t, "muted", True))
        self.body.addWidget(info)

    def choose(self, bid: str | None = None) -> None:
        if bid is None:
            btn = self.choice.checkedButton()
            bid = btn.property("bid") if btn else ""
        if bid:
            BP.set_mine(self.cfg, bid)
            BK.set_active(self.cfg, bid)
        self.refresh()

    def _editor(self):
        b = self.b
        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        # colores
        card, v = _card("Colores")
        g = QHBoxLayout()
        g.setSpacing(10)
        for i, (name, hx) in enumerate(color_names(b)):
            g.addWidget(ColorChip(self, i, name, hx))
        add = QPushButton("+")
        add.setObjectName("ghost")
        add.setFixedSize(64, 40)
        add.setToolTip("Añadir un color")
        add.clicked.connect(self.add_color)
        g.addWidget(add, 0, Qt.AlignTop)
        g.addStretch(1)
        v.addLayout(g)
        left.addWidget(card)
        # letras
        card, v = _card("Letras")
        f = BM.fonts_for(b)
        self.f_title, self.f_body = QFontComboBox(), QFontComboBox()
        grid = QGridLayout()
        for r, (lab, cb, fam) in enumerate((("Títulos", self.f_title, f["title"]), ("Texto", self.f_body, f["body"]))):
            grid.addWidget(_label(lab, "muted"), r, 0)
            cb.setCurrentFont(QFont(fam)) if fam else cb.setEditText("")
            cb.currentFontChanged.connect(lambda _f: self.set_fonts())
            grid.addWidget(cb, r, 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        left.addWidget(card)
        # logotipo
        card, v = _card("Logotipo")
        lg_row = QHBoxLayout()
        lg_row.setSpacing(12)
        for bg, word in (("light", "Para fondo claro"), ("dark", "Para fondo oscuro")):
            lg = next((x for want in (bg, "any") for x in b.get("logos") or [] if x.get("background") == want), None)
            col = QVBoxLayout()
            tile = QLabel()
            tile.setFixedSize(118, 76)
            tile.setAlignment(Qt.AlignCenter)
            tile.setStyleSheet(f"background: {T.TEXT_STRONG if bg == 'light' else BM.palette(b)[0][:7] if BM.palette(b) else T.SURFACE_3};"
                               f" border-radius: 8px; color: {T.CHROME if bg == 'light' else T.TEXT_STRONG};")
            path = (lg or {}).get("asset", {}).get("path", "")
            pm = QPixmap(path) if path and os.path.exists(path) else QPixmap()
            if not pm.isNull():
                tile.setPixmap(pm.scaled(104, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                tile.setText("Sin logotipo")
            col.addWidget(tile)
            col.addWidget(_label(word, "faint"))
            lg_row.addLayout(col)
        ch = _button("Cambiar…")
        ch.clicked.connect(lambda: self.change_logo())
        lg_row.addWidget(ch, 0, Qt.AlignVCenter)
        lg_row.addStretch(1)
        v.addLayout(lg_row)
        left.addWidget(card)
        left.addStretch(1)
        row.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(12)
        card, v = _card("Así queda")
        self.preview = Preview()
        self.preview.set_brand(BS.load(self.cfg, b["id"]) or b)
        v.addWidget(self.preview)
        right.addWidget(card)
        if not settings().value(NOTICE_KEY, False, type=bool):
            right.addWidget(self._notice())
        self.studio_card = self._studio_card()
        self.studio_card.hide()
        right.addWidget(self.studio_card)
        right.addStretch(1)
        row.addLayout(right, 2)
        self.body.addLayout(row)

    def _notice(self) -> QFrame:
        f = QFrame()
        f.setObjectName("wsCard")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 8, 8, 8)
        h.addWidget(_label("Brand Studio añade varias marcas, manual, mockups y más", "muted", True), 1)
        see = _button("Ver ›", "flat")
        see.clicked.connect(lambda: self.studio_card.setVisible(True))
        x = _button("×", "flat")
        x.setToolTip("No volver a mostrar")
        x.clicked.connect(lambda: (settings().setValue(NOTICE_KEY, True), f.hide()))
        h.addWidget(see)
        h.addWidget(x)
        self.notice = f
        return f

    def _studio_card(self) -> QFrame:
        card, v = _card("Brand Studio")
        for t in STUDIO_FEATURES:
            v.addWidget(_label("✓ " + t, "muted"))
        v.addWidget(_label("Es un espacio de pago. Viene incluido en COMPLETE y se añade a DESIGN o CREATIVE.",
                           "faint", True))
        r = QHBoxLayout()
        self.b_plans = _button("Ver planes ›")
        self.b_plans.setVisible(sellable())
        close = _button("Cerrar", "flat")
        close.clicked.connect(lambda: card.hide())
        r.addWidget(self.b_plans)
        r.addWidget(close)
        r.addStretch(1)
        v.addLayout(r)
        return card

    # ---------------------------------------------------------------- cambios
    def save(self) -> None:
        self.b = BS.save(self.cfg, self.b)
        self.refresh()

    def add_color(self) -> None:
        c = self.ask_color("#888888")
        if c:
            self.b.setdefault("colors", []).append(BM.new_color(c, "", "secondary" if self.b.get("colors") else
                                                                "primary"))
            self.save()

    def set_fonts(self) -> None:
        BM.set_fonts(self.b, self.f_title.currentFont().family(), self.f_body.currentFont().family())
        self.b = BS.save(self.cfg, self.b)
        self.preview.set_brand(BS.load(self.cfg, self.b["id"]) or self.b)

    def change_logo(self, background: str | None = None) -> None:
        if background is None:
            m = QMenu(self)
            a1 = m.addAction("Para fondo claro…")
            a2 = m.addAction("Para fondo oscuro…")
            from PySide6.QtGui import QCursor
            act = m.exec(QCursor.pos())
            background = "light" if act is a1 else "dark" if act is a2 else ""
        if not background:
            return
        path = self.ask_file()
        if not path:
            return
        import flow_assets as FA
        logos = [x for x in self.b.get("logos") or [] if x.get("background") != background]
        variant = "principal" if background == "light" else "negativo"
        logos.insert(0, BM.new_logo(FA.asset_record(path, "brand"), variant, background))
        self.b["logos"] = logos
        self.save()


# ------------------------------------------------------------------ en el Shell
def show(shell) -> bool:
    """Pone «Mi marca» en la zona de trabajo del Shell, con su pestaña. «‹ Volver» regresa al módulo de antes."""
    scr = getattr(shell, "my_brand_screen", None)
    prev = getattr(shell, "env", "")
    if scr is None:
        import library_ui as LU
        scr = MyBrandScreen(LU._cfg_dir(shell), shell)
        shell.my_brand_screen = scr
        shell.stack.addWidget(scr)
        scr.back.connect(lambda: _back(shell))
    else:
        scr.refresh()
    if shell.stack.currentWidget() is not scr:
        shell._my_brand_back = prev
        scr.b_back.setText("‹ Volver a " + prev.upper() if prev in getattr(shell, "env_btn", {}) else "‹ Volver")
    shell.stack.setCurrentWidget(scr)
    if hasattr(shell, "env_group"):
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "tabs") and hasattr(shell.tabs, "show_screen"):
        shell.tabs.show_screen("my_brand", scr.title())
    return True


def _back(shell) -> None:
    env = getattr(shell, "_my_brand_back", "") or "graphics"
    shell.switch(env)
