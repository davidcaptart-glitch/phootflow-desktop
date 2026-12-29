"""PORTRAIT STUDIO, página «Privacidad» (Qt): lo compartido, retirar un permiso y borrar las copias del cliente.

Se mezcla con `PortraitView` (`PrivacyMixin`); la lógica es de `portrait.privacy`. `choose_links` y `choose_copies`
sustituyen a los cuadros en las pruebas; `trash_fn`, a la Papelera de Windows.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView,
                               QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

import portrait.model as RM
import portrait.privacy as PV
import workspaces.view_kit as VK
from textos import claro, coma
from workspaces import photo_sessions as PS


def size_text(n: int) -> str:
    return f"{coma(n / 2 ** 30):.1f} GB" if n >= 2 ** 30 else f"{coma(n / 2 ** 20):.1f} MB" if n >= 2 ** 20 else \
        f"{max(1, round(n / 1024))} KB"


def _link_text(r: dict) -> str:
    left = r["status"]["days_left"]
    bits = [f"«{r['title']}»", r["kind"].lower(), r["who"]]
    if r["uses"]:
        bits.append("para " + ", ".join(RM.CONSENT_USES.get(u, u) for u in r["uses"]))
    bits.append(r["status"]["label"].lower() if left is None else f"caduca en {left} día{'s' if left != 1 else ''}")
    return " · ".join(bits)


class PrivacyMixin:
    choose_links = None           # pruebas: función(lo afectado) -> enlaces a los que quitar el acceso
    choose_copies = None          # pruebas: función(lista) -> rutas elegidas, o None si se cancela
    trash_fn = None               # pruebas: función(rutas); por defecto, la Papelera

    def _privacy_cards(self, page) -> None:
        a, b = page.row("Lo que está compartido", "Copias de este cliente")
        self.pv_shared_note = a.add(VK.note("", "muted"))
        self.pv_shared = QListWidget()
        self.pv_shared.setObjectName("list")
        self.pv_shared.setWordWrap(True)
        self.pv_shared.setFixedHeight(110)
        a.add(self.pv_shared)
        self.pv_unshare = VK.button("Quitar el acceso", "ghost", "lock", "Al enlace elegido. Aquí no se borra nada")
        self.pv_unshare.clicked.connect(lambda: self.unshare_selected())
        h = QHBoxLayout()
        h.addWidget(self.pv_unshare)
        h.addStretch(1)
        a.add(h)
        self.pv_shared.currentRowChanged.connect(lambda i: self.pv_unshare.setEnabled(i >= 0))
        a.lay.addStretch(1)

        b.add(VK.note("Si el cliente pide que borres lo suyo: primero ves la lista exacta y eliges. Va a la Papelera de "
                      "Windows. Las fotos originales nunca se tocan.", "muted"))
        self.pv_copies = VK.button("Ver y borrar las copias…", "ghost", "trash")
        self.pv_copies.clicked.connect(lambda: self.delete_copies())
        self.pv_faces = VK.button("Olvidar sus caras…", "ghost", "eyes",
                                  "Lo que «Personas» de Events recuerda de esta sesión, si lo tienes encendido")
        self.pv_faces.clicked.connect(self.forget_faces)
        h = QHBoxLayout()
        h.addWidget(self.pv_copies)
        h.addWidget(self.pv_faces)
        h.addStretch(1)
        b.add(h)
        b.lay.addStretch(1)
        self._pv_rows: list = []

    def _refresh_shared(self) -> None:
        self._pv_rows = PV.shared(self.cfg, self.doc) if self.doc else []
        self.pv_shared.clear()
        for r in self._pv_rows:
            self.pv_shared.addItem(_link_text(r))
        n = len(self._pv_rows)
        self.pv_shared.setVisible(n > 0)
        self.pv_unshare.setVisible(n > 0)
        self.pv_unshare.setEnabled(False)
        self.pv_shared_note.setText(
            f"{n} enlace{'s' if n != 1 else ''} con fotos de esta sesión todavía se puede{'n' if n != 1 else ''} abrir."
            if n else "Nada: no hay ningún enlace abierto con fotos de esta sesión.")

    # ------------------------------------------------------------------ quitar accesos
    def unshare_selected(self, wait: bool = False) -> bool:
        i = self.pv_shared.currentRow()
        if not 0 <= i < len(self._pv_rows):
            return False
        r = self._pv_rows[i]
        if not self._confirm(f"¿Quitar el acceso a «{r['title']}»? Nadie podrá abrirlo."):
            return False
        return self._revoke([r], "desde Privacidad", wait)

    def _revoke(self, rows: list[dict], why: str, wait: bool = False) -> bool:
        if not rows:
            return False
        drive = self._d_drive()
        if drive is None:
            self._warn("No hay conexión con Google Drive: esos enlaces siguen abiertos. Conéctalo en Ajustes › "
                       "Almacenamiento y nube y vuelve a intentarlo.")
            return False
        doc = self.doc

        def done(out):
            self._changed("Quitar el acceso")
            self.save_now()
            self._refresh_privacy()
            if self.frame.current() == "delivery":
                self._d_state()
            bad = [out["stop"]] if out.get("stop") else out["bad"]
            if bad:
                self._warn("No se ha podido quitar todo el acceso; se volverá a intentar:\n" + "\n".join(bad))
            else:
                n = out["n"]
                self._info(f"Acceso quitado a {n} enlace{'s' if n != 1 else ''}.")

        def work(_p, _c):
            n, bad = PV.revoke(self.cfg, doc, rows, drive, why)
            return {"n": n, "bad": bad}
        return self._d_job(work, "revoke", len(rows), done, wait, "Quitando el acceso…")

    # ------------------------------------------------------------------ retirar un permiso
    def _withdrawn(self, use: str) -> None:
        """Se acaba de retirar un permiso: lo ya compartido con él se dice, y se ofrece quitar el acceso."""
        aff = PV.affected(self.cfg, self.doc, use)
        if not (aff["links"] or aff["others"] or aff["files"]):
            return
        if self.choose_links is not None:
            rows = self.choose_links(aff)
        elif self.ask:
            rows = self._withdraw_dialog(use, aff)
        else:
            rows = []
        self._revoke(rows, "se retiró el permiso")

    def _withdraw_dialog(self, use: str, aff: dict) -> list[dict]:
        dlg = QDialog(self)
        dlg.setWindowTitle("Permiso retirado")
        dlg.setMinimumWidth(560)
        v = QVBoxLayout(dlg)
        v.addWidget(VK.note(f"Desde ahora no sale nada más para «{RM.CONSENT_USES[use]}». Pero ya se había compartido:"))
        lst = QListWidget()
        lst.setObjectName("list")
        lst.setWordWrap(True)
        for r in aff["links"] + aff["others"]:
            it = QListWidgetItem(_link_text(r) + ("" if r["own"] else " · compartido desde otro módulo"))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["own"] else Qt.Unchecked)
            it.setData(Qt.UserRole, r)
            lst.addItem(it)
        if lst.count():
            lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            lst.setFixedHeight(min(260, 24 + 40 * lst.count()))
            v.addWidget(lst)
            v.addWidget(VK.note("Marca a cuáles quitar el acceso. Quien ya descargó una foto la conserva: díselo si hace "
                                "falta.", "muted"))
        if aff["more"]:
            v.addWidget(VK.note("En esos enlaces también van fotos para: " + ", ".join(aff["more"]) + ". Se cierran "
                                "enteros; después puedes volver a compartir solo lo que sigue permitido.", "warn"))
        if aff["files"]:
            n = len(aff["files"])
            v.addWidget(VK.note(f"Hay {n} archivo{'s' if n != 1 else ''} hecho{'s' if n != 1 else ''} para ese uso en este "
                                "equipo: se pueden mandar a la Papelera en «Copias de este cliente».", "muted"))
        bb = QDialogButtonBox()
        if lst.count():
            bb.addButton("Quitar el acceso", QDialogButtonBox.AcceptRole)
        bb.addButton("Dejarlo como está" if lst.count() else "Entendido", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return []
        return [lst.item(i).data(Qt.UserRole) for i in range(lst.count()) if lst.item(i).checkState() == Qt.Checked]

    def _after_sensitive(self, on: bool) -> None:
        """Al marcarla sensible: lo que quedó fuera de su espacio (un enlace abierto, un diseño en Graphics) se dice."""
        if not on:
            return
        out = [f"El enlace «{r['title']}» sigue abierto: quien lo tenga puede ver las fotos." for r in self._pv_rows
               if r["link"]["kind"] != "private"]
        if any(e.get("design") and os.path.isfile(e["design"]) for e in self.doc["deliveries"]):
            out.append("La comp card sigue en Graphics: bórrala en «Copias de este cliente» si no debe verse allí.")
        if out:
            self._warn("Desde ahora esta sesión no sale en Library ni en «Recientes». Pero:\n· " + "\n· ".join(out))

    # ------------------------------------------------------------------ copias
    def delete_copies(self) -> int:
        if not self.doc:
            return 0
        items = PV.copies(self.cfg, self.doc)
        if not items:
            self._info("No hay copias hechas desde PhootFlow de esta sesión.")
            return 0
        if self.choose_copies is not None:
            paths = self.choose_copies(items)
        elif self.ask:
            paths = self._copies_dialog(items)
        else:
            paths = None
        if not paths:
            return 0
        res = PV.trash(self.cfg, self.doc, paths, self.trash_fn)
        self._changed("Borrar copias")
        self.save_now()
        self._refresh_privacy()
        self._refresh_dashboard()
        n = len(res["done"])
        msg = [f"{n} copia{'s' if n != 1 else ''} en la Papelera."]
        msg += [f"No se ha borrado {os.path.basename(p)}: {w}" for p, w in res["kept"][:10]]
        if self._pv_rows:
            msg.append("Lo que está en Drive sigue allí: quita el acceso arriba, en «Lo que está compartido».")
        (self._warn if res["kept"] else self._info)("\n".join(msg))
        return n

    def _copies_dialog(self, items: list[dict]) -> list[str] | None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Copias de este cliente")
        dlg.resize(860, 560)
        v = QVBoxLayout(dlg)
        v.addWidget(VK.note("Esto es exactamente lo que irá a la Papelera. Quita la marca a lo que quieras conservar."))
        tree = self._copies_tree(items)
        v.addWidget(tree, 1)
        v.addWidget(VK.note("No se tocan " + PV.KEPT, "muted"))
        if self._pv_rows:
            n = len(self._pv_rows)
            v.addWidget(VK.note(f"Además hay {n} enlace{'s' if n != 1 else ''} de Drive abierto{'s' if n != 1 else ''}: "
                                "esto no lo cierra. Hazlo en «Lo que está compartido».", "warn"))
        bb = QDialogButtonBox()
        go = bb.addButton("", QDialogButtonBox.AcceptRole)
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)

        def count(*_a):
            n = len(_checked(tree))
            go.setText(f"Mandar {n} a la Papelera")
            go.setEnabled(n > 0)
        tree.itemChanged.connect(count)
        count()
        return _checked(tree) if dlg.exec() == QDialog.Accepted else None

    def _copies_tree(self, items: list[dict]) -> QTreeWidget:
        tree = QTreeWidget()
        tree.setHeaderLabels(["Archivo", "Tamaño", "Carpeta"])
        tree.setSelectionMode(QAbstractItemView.NoSelection)
        tree.setUniformRowHeights(True)
        tree.setTextElideMode(Qt.ElideMiddle)
        for g, name in PV.GROUPS.items():
            rows = [i for i in items if i["group"] == g]
            if not rows:
                continue
            ok = [i for i in rows if i["ok"]]
            top = QTreeWidgetItem([f"{name} · {len(ok)}", size_text(sum(i["size"] for i in ok)), ""])
            if ok:
                top.setFlags(top.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            for i in rows:
                it = QTreeWidgetItem([os.path.basename(i["path"]) + ("" if i["ok"] else f" · se queda: {i['why']}"),
                                      size_text(i["size"]), PS.short(os.path.dirname(i["path"]))])
                it.setToolTip(2, i["path"])
                if i["ok"]:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(0, Qt.Checked)
                    it.setData(0, Qt.UserRole, i["path"])
                else:
                    it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
                    it.setDisabled(True)
                top.addChild(it)
            tree.addTopLevelItem(top)
            top.setExpanded(len(rows) <= 40)
        tree.header().setSectionResizeMode(0, QHeaderView.Interactive)
        tree.header().resizeSection(0, 380)
        return tree

    def forget_faces(self) -> int:
        if not self.doc or not self.doc["sessions"]:
            return 0
        if not self._confirm("¿Olvidar las caras de esta sesión? «Personas» de Events deja de reconocer por ellas en otras "
                             "sesiones y se pierden los nombres puestos en esta. Las fotos no se tocan y esto no se puede "
                             "deshacer."):
            return 0
        try:
            n = PV.forget_faces(self.doc, self.faces_path)
        except OSError as e:
            self._warn(f"No se ha podido: {claro(e)}")
            return 0
        self._changed("Olvidar caras")
        self.save_now()
        self._refresh_privacy()
        self._info(f"Olvidadas {n} persona{'s' if n != 1 else ''} de esta sesión." if n else
                   "No había caras guardadas de esta sesión.")
        return n

    faces_path = ""               # pruebas: otro `conocidas.json`


def _checked(tree: QTreeWidget) -> list[str]:
    out = []
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        for k in range(top.childCount()):
            it = top.child(k)
            if it.data(0, Qt.UserRole) and it.checkState(0) == Qt.Checked:
                out.append(it.data(0, Qt.UserRole))
    return out
