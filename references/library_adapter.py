"""LIBRARY: las referencias de todos los tableros, vistas sin copiarlas (R-3; sin Qt).

- entidad `refs:mine` «Mis referencias» (tipo «references»), que **tiene** cada tablero (`refs:<huella>`, con el
  nombre de su proyecto);
- cada imagen = activo «reference» (origen, autor, «Solo referencia», paleta, color de etiqueta, notas y etiquetas),
  **es referencia de** su tablero. Las enlazadas se indexan en su sitio: no se copian.

Se cambia en el panel de referencias (`editable_in` = «references»): LIBRARY no las edita.
"""
from __future__ import annotations

import hashlib
import os

from library import adapters as AD
from library import catalog as C
from library import private as PV
from references import model as RM

MINE = "refs:mine"


def board_ref(board: RM.Board) -> str:
    return "refs:" + hashlib.sha1(C.norm_path(board.root).encode("utf-8")).hexdigest()[:12]


class ReferencesAdapter(AD.Adapter):
    name, editable_in = "references", "references"

    def collect(self) -> dict:
        out = {"entities": [], "relations": [], "assets": []}
        bs = RM.boards(self.cfg)
        if not bs:
            return out
        out["entities"].append(AD._ent(MINE, "references", "Mis referencias", self.name, self.editable_in,
                                       "Imágenes de referencia de todos los proyectos"))
        hidden = PV.roots(self.cfg)
        for b in bs:
            if PV.inside(b.root, hidden):            # el moodboard de una sesión sensible se queda en ella
                continue
            bref = board_ref(b)
            out["entities"].append(AD._ent(bref, "references", b.name, self.name, self.editable_in,
                                           data={"project": b.project, "root": b.root}))
            out["relations"].append((MINE, "has", bref))
            for it in b.items:
                p = b.path_of(it)
                if it["kind"] != "image" or not p or not os.path.isfile(p):
                    continue
                meta = {"url": it["source"]["url"], "author": it["source"]["author"], "ref_only": it["ref_only"],
                        "palette": it["palette"], "label": it["label"], "notes": it["notes"],
                        "content": it["content"]}
                out["assets"].append((p, {"type": "reference", "module": "references", "name": it["title"],
                                          "meta": meta, "tags": it["tags"]}))
                out["relations"].append((C.asset_ref(C.asset_id(p)), "reference_of", bref))
        return out
