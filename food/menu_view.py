"""«La carta» en el Panel de COMIDA (Qt): los platos, traerlos de una lista, montarla en FLOW, ponerla al día y sacar el
PDF. La lógica está en `food.menu`; la tabla y la ficha son las de CELEBRATION."""
from __future__ import annotations

import os

from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QMenu

import food.menu as FMN
import food.model as FM
import icons as I
from textos import claro
from workspaces import view_kit as VK

DISH_SPEC = [("section", "Sección", "text"), ("name", "Plato", "text"), ("desc", "Lo que lleva", "long"),
             ("price", "Precio", "text"), ("allergens", "Alérgenos", "text"), ("photo", "Foto", "ref", "photos"),
             ("show", "Sale en la carta", "bool")]
DISH_NOTE = "Los alérgenos salen como los escribas. PhootFlow nunca los pone ni los adivina."
STATE_TEXT = {"none": "", "current": "La carta de FLOW está al día.",
              "outdated": "Has cambiado algo desde que montaste la carta.",
              "missing": "No se encuentra la carta en FLOW: vuelve a montarla."}


class MenuMixin:
    """Necesita `doc`, `cfg`, `host`, `open_in`, `_info`, `_ask`, `_changed`, `_bg` y `saved_lbl`."""

    def _menu_card(self, pg) -> None:
        import celebration.view as CV
        c = self.m_card = pg.card("La carta", 1)
        names = lambda d: next((p["name"] for p in self.doc["photos"] if p["id"] == d["photo"]), "")  # noqa: E731
        self.dishes = CV.RecordTable(self, "dishes", "", [
            ("Sección", lambda d: d["section"]), ("Plato", lambda d: d["name"] or "(sin nombre)"),
            ("Precio", lambda d: d["price"] or "—"), ("Foto", names),
            ("Alérgenos", lambda d: ("" if d["show"] else "No sale en la carta · ") + (d["allergens"] or "sin apuntar"))],
            movable=True, add_text="Añadir plato")
        self.dishes.setMinimumHeight(190)
        c.add(self.dishes, 1)
        self.m_state = VK.note("", "muted")
        c.add(self.m_state)
        row = QHBoxLayout()
        self.b_list = VK.button("Traer los platos", "ghost")
        m = QMenu(self.b_list)
        m.addAction(I.icon("open", 16), "De una lista de Excel o CSV…", lambda: self.read_dishes())
        m.addAction(I.icon("image", 16), "De las fotos: un plato por foto", lambda: self.dishes_from_photos())
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar una lista para rellenar en Excel…", lambda: self.write_dishes())
        self.b_list.setMenu(m)
        self.b_mount = VK.button("Montar la carta", "ghost")
        self.b_mount.setToolTip("Crea la carta en FLOW, con sus fotos y precios; allí la terminas")
        m = QMenu(self.b_mount)
        for k, (name, *_r) in FMN.SIZES.items():
            m.addAction(name, lambda k=k: self.mount_menu(k))
        self.b_mount.setMenu(m)
        self.b_update = VK.button("Ponerla al día", "ghost")
        self.b_update.setToolTip("Pasa a la carta de FLOW lo que has cambiado aquí. Lo que cambiaste allí a mano se queda")
        self.b_update.clicked.connect(lambda: self.update_menu())
        self.b_open_menu = VK.button("Abrirla en FLOW", "ghost")
        self.b_open_menu.clicked.connect(lambda: self.open_menu())
        self.b_pdf = VK.button("PDF para la imprenta…", "ghost")
        self.b_pdf.clicked.connect(lambda: self.menu_pdf())
        for b in (self.b_list, self.b_mount, self.b_update, self.b_open_menu, self.b_pdf):
            row.addWidget(b)
        row.addStretch(1)
        c.add(row)

    def _refresh_menu(self) -> None:
        d = self.doc
        self.dishes.refresh()
        st = FMN.state(d) if d else "none"
        dishes = bool(d and FMN.sections(d))
        self.b_list.setEnabled(d is not None)
        self.b_mount.setEnabled(dishes)
        self.b_update.setVisible(st == "outdated")
        self.b_update.setEnabled(dishes)
        self.b_open_menu.setVisible(st in ("current", "outdated"))
        self.b_pdf.setVisible(st in ("current", "outdated"))
        if not d or not d["dishes"]:
            text = "Añade los platos, o tráelos de una lista de Excel. Con ellos se monta la carta completa en FLOW."
        else:
            text = " ".join(x for x in (STATE_TEXT[st], *FMN.issues(d)) if x) or "Ya puedes montar la carta."
        self.m_state.setText(text)

    # ------------------------------------------------------------------ los platos (lo que pide RecordTable)
    def _record_dialog(self, title: str, values: dict) -> dict | None:
        import celebration.view as CV
        dlg = CV.RecordDialog(self, title, DISH_SPEC, values, self.doc, DISH_NOTE)
        return dlg.values() if dlg.exec() == QDialog.Accepted else None

    def _dish(self, did: str) -> dict | None:
        return next((d for d in self.doc["dishes"] if d["id"] == did), None) if self.doc else None

    def add_record(self, _coll: str = "dishes") -> None:
        if self.doc is None:
            return
        last = self._dish(self.dishes.current() or "") or (self.doc["dishes"] or [{}])[-1]
        v = self._record_dialog("Plato nuevo", {"section": last.get("section", ""), "show": True})
        if v and v.get("name"):
            v["price"] = FMN.price_text(v["price"])
            new = FM.dish(v)
            at = self.doc["dishes"].index(last) + 1 if last.get("id") else 0
            self.doc["dishes"].insert(at, new)
            self._changed("Añadir un plato", render=False)
            self.dishes.refresh(new["id"])

    def edit_record(self, _coll: str, did: str) -> None:
        d = self._dish(did)
        v = d and self._record_dialog("Plato", d)
        if v:
            v["price"] = FMN.price_text(v["price"])
            d.update(FM.dish({**d, **v}))
            self._changed("Cambiar un plato", render=False)

    def remove_record(self, _coll: str, did: str) -> None:
        d = self._dish(did)
        if d is not None:
            self.doc["dishes"].remove(d)
            self._changed("Quitar un plato", render=False)
            self.saved_lbl.setText(f"«{d['name']}» fuera de la carta · Ctrl+Z lo devuelve")

    def move_record(self, _coll: str, did: str, step: int) -> None:
        ds, d = self.doc["dishes"], self._dish(did)
        i = ds.index(d)
        if 0 <= i + step < len(ds):
            ds.insert(i + step, ds.pop(i))
            self._changed("Ordenar los platos", render=False)

    def selection_changed(self, _coll: str) -> None:
        pass

    # ------------------------------------------------------------------ listas
    def dishes_from_photos(self) -> None:
        n = FMN.add_from_photos(self.doc) if self.doc else 0
        self._changed("Platos de las fotos", render=False)
        self._info("Todas las fotos tienen ya su plato." if not n else
                   ("Un plato puesto." if n == 1 else f"{n} platos puestos.") + " Escribe su precio y sus alérgenos.")

    def read_dishes(self, path: str | None = None) -> None:
        if self.doc is None:
            return
        path = path or QFileDialog.getOpenFileName(self, "Lista de platos", "", "Excel o CSV (*.xlsx *.xlsm *.csv)")[0]
        if not path:
            return
        try:
            rep = FMN.read_list(self.doc, path)
        except Exception as e:  # noqa: BLE001 - un Excel dañado puede fallar de muchas maneras
            self._info(f"No se ha podido leer la lista: {claro(e)}")
            return
        self._changed("Traer los platos", render=False)
        t = f"Platos nuevos: {rep['new']}. Cambiados: {rep['changed']}. Iguales: {rep['same']}."
        if rep["photos_missing"]:
            t += f"\n\nEstas fotos no están en esta carta: {', '.join(rep['photos_missing'][:6])}."
        if rep["no_name"]:
            t += "\n\nHay filas sin nombre de plato: no se han traído."
        self._info(t)

    def write_dishes(self, path: str | None = None) -> None:
        if self.doc is None:
            return
        path = path or QFileDialog.getSaveFileName(self, "Lista para rellenar", f"{self.doc['name']}.csv", "CSV (*.csv)")[0]
        if not path:
            return
        try:
            FMN.write_list(self.doc, path)
            self._info("Lista guardada. Rellénala en Excel, guárdala y tráela con «Traer los platos».")
        except OSError as e:
            self._info(f"No se ha podido guardar la lista (¿la tienes abierta en Excel?): {claro(e)}")

    # ------------------------------------------------------------------ FLOW y PDF
    def _flow_open(self):
        """La vista de FLOW si tiene abierta esta carta: se guarda antes, para no perder lo último."""
        fv = self.host.made("flow") if hasattr(self.host, "made") else None
        path = (self.doc.get("menu") or {}).get("flow", "")
        if fv is not None and getattr(fv, "doc", None) and path and \
                os.path.normcase(getattr(fv, "path", "") or "") == os.path.normcase(path):
            return fv
        return None

    def mount_menu(self, size: str = "a4") -> bool:
        with FM.seen(self._disk()):
            bad = FMN.issues(self.doc)
        if bad and not self._ask("Antes de montar la carta:\n\n" + "\n".join(f"· {x}" for x in bad)
                                 + "\n\n¿La monto así?"):
            return False
        try:
            with FM.seen(self._disk()):
                FMN.mount(self.cfg, self.doc, size)
        except (OSError, ValueError) as e:
            self._info(f"No se ha podido montar la carta: {claro(e)}")
            return False
        self._changed("Montar la carta", render=False)
        self.save_now()
        self.open_menu()
        return True

    def update_menu(self) -> bool:
        try:
            if fv := self._flow_open():
                fv.save_now()
            with FM.seen(self._disk()):
                rep = FMN.update(self.cfg, self.doc)
        except (OSError, ValueError) as e:
            self._info(f"No se ha podido poner al día: {claro(e)}")
            return False
        self._changed("Carta al día", render=False)
        self.save_now()
        self.open_menu()                        # si FLOW la tenía abierta, vuelve a leerla: no pisa lo nuevo
        self._info(FMN.report_text(rep))
        return True

    def open_menu(self) -> None:
        path = (self.doc.get("menu") or {}).get("flow", "")
        if self.open_in and path:
            self.open_in("flow", path)
        elif path:
            self._info(f"La carta está en FLOW: {path}")

    def menu_pdf(self, path: str | None = None) -> None:
        if fv := self._flow_open():
            fv.save_now()
        path = path or QFileDialog.getSaveFileName(self, "PDF para la imprenta", f"Carta {self.doc['name']}.pdf",
                                                   "PDF (*.pdf)")[0]
        if not path:
            return
        import copy
        doc = copy.deepcopy(self.doc)
        self.b_pdf.setEnabled(False)
        self.saved_lbl.setText("Revisando la carta…")

        def failed(t):
            self.b_pdf.setEnabled(True)
            self.saved_lbl.setText("")
            self._info(f"No se ha podido hacer el PDF: {t}")

        def write():
            self.saved_lbl.setText("Haciendo el PDF…")
            self._bg(lambda: FMN.write_pdf(doc, path), done, failed)

        def done(p):
            self.b_pdf.setEnabled(True)
            self.saved_lbl.setText("PDF guardado")
            self._info(f"PDF guardado en {p}.\n\nMíralo entero antes de mandarlo: precios, alérgenos y fotos.")

        def checked(issues):
            bad = FMN.issues(doc) + list(dict.fromkeys(i["message"] for i in issues))
            if FMN.state(doc) == "outdated":
                bad.insert(0, "Has cambiado algo desde que montaste la carta: el PDF sale con lo de antes.")
            more = f"\n· Y {len(bad) - 10} avisos más (están en FLOW)." if len(bad) > 10 else ""
            if bad and not self._ask("Antes de imprimir, mira esto:\n\n" + "\n".join(f"· {x}" for x in bad[:10]) + more
                                     + "\n\n¿Hago el PDF así?"):
                self.b_pdf.setEnabled(True)
                self.saved_lbl.setText("")
                return
            write()
        self._bg(lambda: FMN.check_pdf(doc), checked, failed)
