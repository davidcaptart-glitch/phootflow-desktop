"""Adaptadores de LIBRARY: las entidades que ya tienen casa en un workspace, vistas sin copiarlas (sin Qt).

Cada adaptador lee el almacén de su workspace y devuelve, con `collect()`:

    {"entities": [entidad], "relations": [(sujeto, predicado, objeto)], "assets": [(ruta, {type, module, …})]}

- entidad = {"ref", "type", "name", "description", "image", "data", "tags", "source", "editable_in",
  "sensitive", "privacy": {"publish", "reason"}}. `editable_in` = el workspace donde se cambia: LIBRARY no la edita.
- relaciones implícitas = lo que el workspace ya sabe (un club tiene equipos, un equipo deportistas, una foto
  confirmada muestra a un deportista). Se calculan al leer; no se guardan en el catálogo.
- assets = archivos que el workspace conoce (logos de una marca, fotos de un producto): se indexan por referencia
  con el tipo que les da su workspace.

Referencias: `brand:<id>`, `sports:<club>` / `sports:<club>/team:<id>` (…/athlete, season, event, coach,
competition), `sport:<disciplina>`, `session:<hash de la carpeta>`, `product:<proyecto>` / `…/p:<producto>`.
Solo lectura: un archivo dañado de un workspace se salta (y lo dice `errors`).
"""
from __future__ import annotations

import hashlib
import os

from library import catalog as C


def _ent(ref, type, name, source, editable_in, description="", data=None, sensitive=False, privacy=None, tags=()):
    return {"ref": ref, "type": type, "name": name or ref, "description": description or "", "image": "",
            "data": data or {}, "tags": list(tags), "source": source, "editable_in": editable_in,
            "sensitive": sensitive, "privacy": privacy or {"publish": True, "reason": ""}, "archived": False}


def session_ref(folder: str) -> str:
    return "session:" + hashlib.sha1(C.norm_path(folder).encode("utf-8")).hexdigest()[:12]


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in C.norm(s)).strip("-")[:60]


class Adapter:
    name = "adapter"
    editable_in = ""

    def __init__(self, cfg_dir: str):
        self.cfg = cfg_dir

    def collect(self) -> dict:
        raise NotImplementedError


class BrandAdapter(Adapter):
    """BRAND STUDIO / brand_core: la única gestión de identidad. Logos y recursos de la marca = activos suyos."""
    name, editable_in = "brand", "ws:brand"

    def collect(self) -> dict:
        from brand_core import store as BS
        out = {"entities": [], "relations": [], "assets": []}
        for s in BS.list_brands(self.cfg):
            b = BS.load_raw(self.cfg, s["id"])
            if not b:
                continue
            ref = f"brand:{b['id']}"
            ident = b.get("identity") if isinstance(b.get("identity"), dict) else {}
            out["entities"].append(_ent(ref, "brand", b.get("name"), self.name, self.editable_in,
                                        ident.get("description") or ident.get("tagline") or "",
                                        {"status": b.get("status", ""), "revision": b.get("revision", 1)}))
            if b.get("parent"):
                out["relations"].append((f"brand:{b['parent']}", "has", ref))
            for lg in b.get("logos") or []:
                p = (lg.get("asset") or {}).get("path")
                if p:
                    out["assets"].append((p, {"type": "vector.logo" if os.path.splitext(p)[1].lower() in
                                                      (".svg", ".pfvector", ".eps", ".ai") else None,
                                              "module": "brand", "workspace": "brand",
                                              "meta": {"variant": lg.get("variant")}}))
                    out["relations"].append((C.asset_ref(C.asset_id(p)), "belongs_to", ref))
            for r in b.get("assets") or []:
                p = (r.get("asset") or {}).get("path")
                if p:
                    out["assets"].append((p, {"module": "brand", "workspace": "brand"}))
                    out["relations"].append((C.asset_ref(C.asset_id(p)), "belongs_to", ref))
            for g in b.get("guidelines") or []:
                p = g.get("doc") if isinstance(g, dict) else None
                if p and os.path.isabs(p):
                    out["assets"].append((p, {"type": "document.brand_manual", "module": "flow", "workspace": "brand"}))
                    out["relations"].append((C.asset_ref(C.asset_id(p)), "belongs_to", ref))
        return out


class SportsAdapter(Adapter):
    """SPORTS STUDIO: clubes, temporadas, equipos, deportistas (con su consentimiento), eventos y sus sesiones, y
    las fotos **confirmadas** de cada deportista o equipo (`sports.assign`). Nunca caras ni sugerencias."""
    name, editable_in = "sports", "ws:sports"

    def collect(self) -> dict:
        from sports import store as SS
        from sports import model as SM
        from sports import catalog as SCAT
        from sports import assign as SA
        import celebration.model as CM
        from workspaces import photo_sessions as PS
        out = {"entities": [], "relations": [], "assets": []}
        sports_seen = {}
        names = SCAT.names(self.cfg)
        for s in SS.STORE.list_projects(self.cfg):
            try:
                club = SS.STORE.load(self.cfg, s["id"])
            except (OSError, ValueError):
                continue
            cref = f"sports:{club['id']}"
            E, R = out["entities"], out["relations"]
            E.append(_ent(cref, "sports_club", club["name"], self.name, self.editable_in, club.get("notes", "")[:300],
                          {"city": club.get("city", ""), "colors": club.get("colors", ""), "kind": club.get("kind")}))
            for sp in club.get("sports") or []:
                sports_seen[sp] = True
                R.append((cref, "in_sport", f"sport:{sp}"))
            for se in club["seasons"]:
                sref = f"{cref}/season:{se['id']}"
                E.append(_ent(sref, "season", f"{se['name']} · {club['name']}", self.name, self.editable_in,
                              data={"start": se.get("start", ""), "end": se.get("end", "")}))
                R.append((cref, "has", sref))
            coaches = {}
            for t in club["teams"]:
                tref = f"{cref}/team:{t['id']}"
                E.append(_ent(tref, "team", t["name"], self.name, self.editable_in,
                              data={"category": t.get("category", ""), "gender": t.get("gender", "")}))
                R.append((cref, "has", tref))
                if t.get("season"):
                    R.append((f"{cref}/season:{t['season']}", "has", tref))
                if t.get("sport"):
                    sports_seen[t["sport"]] = True
                    R.append((tref, "in_sport", f"sport:{t['sport']}"))
                if t.get("coach"):
                    k = _slug(t["coach"])
                    coaches.setdefault(k, t["coach"])
                    R.append((f"{cref}/coach:{k}", "coaches", tref))
            for k, nm in coaches.items():
                E.append(_ent(f"{cref}/coach:{k}", "coach", nm, self.name, self.editable_in, sensitive=True,
                              privacy={"publish": False, "reason": "sin consentimiento registrado en el club"}))
                R.append((cref, "has", f"{cref}/coach:{k}"))
            for a in club["athletes"]:
                aref = f"{cref}/athlete:{a['id']}"
                st = CM.consent_state(a)
                why = {"ok": "", "private": "sin permiso para publicar", "no": "no quiere salir en fotos",
                       "pending": "consentimiento pendiente", "tutor": "menor sin quién firma"}.get(st, st)
                E.append(_ent(aref, "athlete", a["name"], self.name, self.editable_in,
                              data={"number": a.get("number", ""), "position": a.get("position", ""),
                                    "minor": a.get("minor", False), "active": a.get("active", True),
                                    "consent": st},
                              sensitive=True, privacy={"publish": st == "ok", "reason": why}))
                R.append((cref, "has", aref))
                for tid in a.get("teams") or []:
                    R.append((f"{cref}/team:{tid}", "has", aref))
            comps = {}
            for ev in club["events"]:
                eref = f"{cref}/event:{ev['id']}"
                E.append(_ent(eref, "event", SM.event_title(club, ev), self.name, self.editable_in,
                              data={"date": ev.get("date", ""), "place": ev.get("place", "")}))
                parent = f"{cref}/season:{ev['season']}" if ev.get("season") else cref
                R.append((parent, "has", eref))
                if ev.get("competition"):
                    k = _slug(ev["competition"])
                    cpref = f"{cref}/competition:{k}"
                    if cpref not in comps:
                        comps[cpref] = ev["competition"]
                        E.append(_ent(cpref, "competition", ev["competition"], self.name, self.editable_in))
                        R.append((parent, "has", cpref))
                        R.append((cref, "participates", cpref))
                    R.append((cpref, "has", eref))
                if ev.get("sport"):
                    R.append((eref, "in_sport", f"sport:{ev['sport']}"))
                for tid in ev.get("teams") or []:
                    R.append((f"{cref}/team:{tid}", "participates", eref))
                for ses in ev.get("sessions") or []:
                    sref = session_ref(ses["folder"])
                    E.append(_ent(sref, "session", ses.get("label") or os.path.basename(ses["folder"]), self.name,
                                  self.editable_in, data={"folder": ses["folder"]}))
                    R.append((eref, "has", sref))
                    # fotos confirmadas de deportistas y equipos (nunca las sugeridas)
                    try:
                        d = SA.load(PS.out_dir(ses), club=club["id"], event=ev["id"])
                    except (OSError, ValueError):
                        continue
                    for asg in d.get("assign") or []:
                        if asg.get("state") != "confirmed" or asg.get("ref") == SA.RIVAL:
                            continue
                        p = os.path.join(ses["folder"], asg["photo"])
                        target = f"{cref}/{'athlete' if asg['kind'] == 'athlete' else 'team'}:{asg['ref']}"
                        out["assets"].append((p, {"module": "events", "workspace": "sports"}))
                        R.append((C.asset_ref(C.asset_id(p)), "depicts", target))
        for sp in sports_seen:
            out["entities"].append(_ent(f"sport:{sp}", "sport", names.get(sp, sp), self.name, ""))
        return out


class ProductAdapter(Adapter):
    """PRODUCT STUDIO: proyectos (con su carpeta de fotos) y productos; las imágenes muestran su producto."""
    name, editable_in = "product", "ws:product"

    def collect(self) -> dict:
        from product import store as PST
        out = {"entities": [], "relations": [], "assets": []}
        for s in PST.STORE.list_projects(self.cfg):
            try:
                doc = PST.STORE.load(self.cfg, s["id"])
            except (OSError, ValueError):
                continue
            pref = f"product:{doc['id']}"
            data = {"folder": doc["folder"]} if doc.get("folder") else {}
            data.update({"brand": doc.get("brand", ""), "client": doc.get("client", ""),
                         "collection": doc.get("collection", "")})
            out["entities"].append(_ent(pref, "project", doc["name"], self.name, self.editable_in,
                                        doc.get("notes", "")[:300], data))
            for p in doc.get("products") or []:
                ref = f"{pref}/p:{p['id']}"
                out["entities"].append(_ent(ref, "product", p["name"], self.name, self.editable_in,
                                            p.get("notes", "")[:300], {"sku": p.get("sku", "")}, tags=p.get("tags", [])))
                out["relations"].append((pref, "has", ref))
                for im in p.get("images") or []:
                    rec = (doc.get("assets") or {}).get(im.get("asset"))
                    if not rec or not rec.get("path"):
                        continue
                    ext = os.path.splitext(rec["path"])[1].lower()
                    t = "image.cutout" if im.get("process") == "cutout" else (
                        "photo.product" if ext not in (".png", ".webp", ".gif") else None)
                    out["assets"].append((rec["path"], {"type": t, "module": "product", "workspace": "product"}))
                    out["relations"].append((C.asset_ref(C.asset_id(rec["path"])), "depicts", ref))
        return out


class ProjectsAdapter(Adapter):
    """Los proyectos de un espacio con su `ProjectStore` (o un módulo con `list_projects`/`load`): el proyecto como
    entidad, sus archivos por referencia (`doc["assets"]`, fichas de `flow_assets`) «pertenecen a» él, y las sesiones
    de Events que enlaza (`sessions` o `sources` con su carpeta) son parte de él. Solo lee; se edita en su espacio."""
    store_module = ""
    entity_type = "project"

    def __init__(self, cfg_dir: str):
        super().__init__(cfg_dir)
        self.editable_in = f"ws:{self.name}"

    def _store(self):
        import importlib
        mod = importlib.import_module(self.store_module)
        return getattr(mod, "STORE", mod)

    def collect(self) -> dict:
        out = {"entities": [], "relations": [], "assets": []}
        try:
            st = self._store()
            listing = st.list_projects(self.cfg)
        except Exception:                            # noqa: BLE001 — un espacio que falla no para la biblioteca
            return out
        for s in listing:
            try:
                doc = st.load(self.cfg, s["id"])
            except Exception:                        # noqa: BLE001 — proyecto dañado: se salta
                continue
            if not isinstance(doc, dict) or not doc.get("id"):
                continue
            if (doc.get("privacy") or {}).get("sensitive") is True:
                continue                             # una sesión sensible (boudoir…) solo se ve en su espacio
            pref = f"{self.name}:{doc['id']}"
            c = doc.get("client") if isinstance(doc.get("client"), dict) else {}
            client = str(c.get("name") or c.get("alias") or "")[:120]
            folders = [x["folder"] for key in ("sessions", "sources") for x in (doc.get(key) or [])
                       if isinstance(x, dict) and isinstance(x.get("folder"), str) and x["folder"]]
            data = {"client": client, "status": str(doc.get("status") or "")}
            if len(folders) == 1:
                data["folder"] = folders[0]
            out["entities"].append(_ent(pref, self.entity_type, doc.get("name") or doc["id"], self.name,
                                        self.editable_in, str(doc.get("notes") or "")[:300], data))
            for folder in folders:
                out["relations"].append((pref, "has", session_ref(folder)))
            for rec in (doc.get("assets") or {}).values():
                path = rec.get("path") if isinstance(rec, dict) else None
                if not isinstance(path, str) or not path:
                    continue
                out["assets"].append((path, {"type": None, "module": self.name, "workspace": self.name}))
                out["relations"].append((C.asset_ref(C.asset_id(path)), "belongs_to", pref))
        return out


def _projects(name: str, module: str, entity: str = "project") -> type:
    return type(f"{name.title().replace('-', '')}Adapter", (ProjectsAdapter,),
                {"name": name, "store_module": module, "entity_type": entity})


# Los espacios con proyectos que ya funcionan. CELEBRATION está en pausa con cambios sin guardar: se añade al
# reanudarlo (`_projects("celebration", "celebration.store", "event")`).
WORKSPACE_PROJECTS = (_projects("dtf", "dtf.store"), _projects("tattoo", "tattoo.store"),
                      _projects("portrait", "portrait.store"), _projects("signage", "signage.store"),
                      _projects("nightlife", "nightlife.store", "event"),
                      _projects("real-estate", "realestate.store"), _projects("engraving", "engraving.store"))

ADAPTERS = (BrandAdapter, SportsAdapter, ProductAdapter) + WORKSPACE_PROJECTS


def default_adapters(cfg_dir: str) -> list[Adapter]:
    """Los de los 7 módulos primero (`library.modules`: Events, Studio, Edits, Graphics, Vector, Flow, Fashion) y
    luego los de los workspaces."""
    from library import modules as M
    from references import library_adapter as RLA      # referencias de apoyo («Mis referencias»)
    return [cls(cfg_dir) for cls in M.MODULE_ADAPTERS + ADAPTERS + (RLA.ReferencesAdapter,)]
