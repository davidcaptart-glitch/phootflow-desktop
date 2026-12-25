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
import importlib
import os

from library import catalog as C
from textos import claro


def _ent(ref, type, name, source, editable_in, description="", data=None, sensitive=False, privacy=None, tags=()):
    return {"ref": ref, "type": type, "name": name or ref, "description": description or "", "image": "",
            "data": data or {}, "tags": list(tags), "source": source, "editable_in": editable_in,
            "sensitive": sensitive, "privacy": privacy or {"publish": True, "reason": ""}, "archived": False}


def session_ref(folder: str) -> str:
    return "session:" + hashlib.sha1(C.norm_path(folder).encode("utf-8")).hexdigest()[:12]


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in C.norm(s)).strip("-")[:60]


def read_projects(store, cfg_dir: str, label: str) -> tuple[list[dict], list[str]]:
    """(proyectos, errores) de un espacio. Uno que no se puede leer **se dice** (`list_projects` lo salta en silencio):
    para saber quién no quiere salir, no leerlo no es lo mismo que no tener nada. No crea carpetas."""
    from storage import home as H
    base = H.work_dir(cfg_dir, f"{store.root_name}/proyectos")
    try:
        names = sorted(os.listdir(base))
    except FileNotFoundError:
        return [], []
    except OSError as e:
        return [], [f"{label}: {claro(e)}"]
    docs, errors = [], []
    for pid in names:
        p = os.path.join(base, pid, store.project_file)
        if not os.path.isfile(p):
            continue
        try:
            docs.append(store.read(p))
        except Exception as e:  # noqa: BLE001 - se dice: no se da por permitido
            errors.append(f"{label}: no se puede leer el proyecto «{pid}» ({claro(e)})")
    return docs, errors


def _unreadable(path: str) -> bool:
    """Existe y no es JSON válido (uno que no existe no es un error: aún no hay nada)."""
    import json
    if not os.path.isfile(path):
        return False
    try:
        with open(path, encoding="utf-8") as fh:
            json.load(fh)
        return False
    except (OSError, ValueError):
        return True


def _unsigned_minor(p: dict) -> bool:
    """Un menor por el que nadie ha firmado: no sale nunca, ni en una entrega privada (D-343)."""
    return bool(p.get("minor")) and not (p.get("consent") or {}).get("by")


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
        clubs, out["errors"] = read_projects(SS.STORE, self.cfg, "SPORTS")
        for club in clubs:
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
                              sensitive=True, privacy={"publish": st == "ok", "reason": why,
                                                       "hard": _unsigned_minor(a)}))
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
                    if not d.get("assign") and _unreadable(SA.path_of(PS.out_dir(ses))):
                        out["errors"].append(f"SPORTS: no se puede leer quién sale en «{ses.get('label') or ses['folder']}»")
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

# ------------------------------------------------------------------ quién no quiere salir, en cada espacio
class SpacePrivacy(Adapter):
    """Lo que un espacio sabe de quién no quiere salir en qué foto, como «sale en» confirmado a una persona que no deja
    publicar (`Catalog.privacy` lo lee igual que los de LIBRARY). Así la regla común de compartir
    (`collab.transport.module_share.plan`) frena un «no» puesto en ese espacio y el aviso de «Quitarla de los enlaces»
    lo encuentra. Un proyecto que no se puede leer va a `errors`: no se da por permitido. `blocks(doc)` = [(ruta de la
    foto, entidad)]."""
    workspace = ""
    store_module = ""
    label = ""

    def __init__(self, cfg_dir: str):
        super().__init__(cfg_dir)
        self.name = self.workspace
        self.editable_in = f"ws:{self.workspace}"

    def blocks(self, doc: dict):
        raise NotImplementedError

    def _person(self, ref: str, name: str, reason: str, hidden: bool = False, hard: bool = False, **data) -> dict:
        """`hidden` = no es alguien con nombre («Un menor», «Puede salir Ana»): no sale en las listas de LIBRARY (como
        archivada), pero cuenta igual para la privacidad."""
        e = _ent(ref, "person", name, self.name, self.editable_in, data=data, sensitive=True,
                 privacy={"publish": False, "reason": reason, "hard": hard})
        e["archived"] = hidden
        return e

    def collect(self) -> dict:
        out = {"entities": [], "relations": [], "assets": [], "errors": []}
        try:
            store = importlib.import_module(self.store_module).STORE
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{self.label}: {claro(e)}")
            return out
        docs, out["errors"] = read_projects(store, self.cfg, self.label)
        seen = set()
        for doc in docs:
            try:
                found = list(self.blocks(doc))
            except Exception as e:  # noqa: BLE001 - se dice: no se da por permitido
                out["errors"].append(f"{self.label}: no se puede saber quién sale en «{doc.get('name') or doc.get('id')}» "
                                     f"({claro(e)})")
                continue
            for path, ent in found:
                if ent["ref"] not in seen:
                    seen.add(ent["ref"])
                    out["entities"].append(ent)
                out["assets"].append((path, {"module": "events", "workspace": self.name}))
                out["relations"].append((C.asset_ref(C.asset_id(path)), "depicts", ent["ref"]))
        return out


class CelebrationPrivacy(SpacePrivacy):
    """Las fotos donde sale (dicho en «¿sale?») alguien sin permiso, y las de los momentos donde está y aún no se ha
    dicho si sale: CELEBRATION no las deja salir hasta saberlo, y fuera de él tampoco."""
    workspace, store_module, label = "celebration", "celebration.store", "CELEBRATION"

    def blocks(self, doc):
        import celebration.delivery as CD
        import celebration.photos as CPH
        no = CD.refuses(doc, "link")
        if not no:
            return []
        photos = CPH.collect(doc)
        moment = CPH.assign(doc, photos)
        folder = {s["id"]: s["folder"] for s in doc["sources"]}
        where = {p["id"]: CPH.person_moments(doc, p["id"]) for p in no}
        who = doc.get("who") or {}
        out = []
        for ph in photos:
            if ph["source"] not in folder:
                continue
            path = os.path.join(folder[ph["source"]], ph["name"])
            said = who.get(ph["key"], {})
            for p in no:
                base = f"celebration:{doc['id']}/person:{p['id']}"
                if said.get(p["id"]) is True:
                    out.append((path, self._person(base, p["name"], CM_REASON.get(_state(p), "no da permiso"),
                                                   hard=_unsigned_minor(p))))
                elif p["id"] not in said and moment.get(ph["key"]) in where[p["id"]]:
                    out.append((path, self._person(base + "/maybe", f"Puede salir {p['name']}",
                                                   "no tiene permiso y no se ha dicho si sale: míralo en CELEBRATION",
                                                   hidden=True, maybe=True)))
        return out


def _state(p: dict) -> str:
    import celebration.model as CM
    return CM.consent_state(p)


CM_REASON = {"no": "no quiere salir en fotos", "private": "sin permiso para publicar",
             "pending": "consentimiento pendiente", "tutor": "menor sin quién firma"}


class NightlifePrivacy(SpacePrivacy):
    """Las retiradas a petición de alguien y, si hay menores, las marcadas con un menor por el que nadie ha firmado."""
    workspace, store_module, label = "nightlife", "nightlife.store", "NIGHTLIFE"

    def blocks(self, doc):
        folder = {s["id"]: s["folder"] for s in doc.get("sessions") or []}

        def path(key):
            sid, _, name = str(key).partition("/")
            return os.path.join(folder[sid], name) if sid in folder and name else None
        out = []
        gone = self._person(f"nightlife:{doc['id']}/withdrawn", "Alguien que pidió quitar sus fotos",
                            "pidió que se quitaran sus fotos de este evento", hidden=True, hard=True)
        for k in doc.get("withdrawn") or {}:
            if path(k):
                out.append((path(k), gone))
        if (doc.get("privacy") or {}).get("minors"):
            minor = self._person(f"nightlife:{doc['id']}/minor", "Un menor", "sale un menor y nadie ha firmado", hidden=True, hard=True)
            for k, by in (doc.get("minor_photos") or {}).items():
                if by == "" and path(k):
                    out.append((path(k), minor))
        return out


class PortraitPrivacy(SpacePrivacy):
    """Una sesión sensible (boudoir…): sus fotos solo salen desde PORTRAIT, con el permiso del cliente para cada uso."""
    workspace, store_module, label = "portrait", "portrait.store", "PORTRAIT"

    def blocks(self, doc):
        if not (doc.get("privacy") or {}).get("sensitive"):
            return []
        who = self._person(f"portrait:{doc['id']}/client", "Cliente de una sesión sensible",
                           "es una sesión sensible: solo se entrega desde PORTRAIT", hidden=True)
        out = []
        for s in doc.get("sessions") or []:
            try:
                names = os.listdir(s["folder"])
            except OSError:
                continue
            out += [(os.path.join(s["folder"], n), who) for n in names
                    if os.path.isfile(os.path.join(s["folder"], n))]
        return out


SPACE_PRIVACY = (CelebrationPrivacy, NightlifePrivacy, PortraitPrivacy)

# Espacios que no guardan quién sale ni consentimientos (la prueba exige que cada espacio registrado esté aquí o tenga
# su adaptador de privacidad; SPORTS lo dice en `SportsAdapter`).
NO_PEOPLE = {"brand": "marcas y logotipos, sin personas", "dtf": "diseños para imprimir, sin personas",
             "engraving": "piezas para grabar, sin personas", "food": "fotos de platos de comida, sin personas",
             "illustration": "personajes dibujados, sin personas de verdad",
             "jewelry": "anillos y su taller, sin fotos de personas",
             "live": "no guarda permisos de nadie: quién sale lo dicen los demás espacios y se mira antes de publicar", "print3d": "piezas para imprimir, sin personas",
             "product": "productos, sin personas",
             "real-estate": "inmuebles, sin personas", "signage": "vehículos y rótulos, sin personas",
             "tattoo": "las fotos de la persona se quedan en su carpeta privada y LIBRARY nunca las deja salir (D-305)"}
PRIVACY_OF = {"sports": SportsAdapter, **{c.workspace: c for c in SPACE_PRIVACY}}

ADAPTERS = (BrandAdapter, SportsAdapter, ProductAdapter) + WORKSPACE_PROJECTS + SPACE_PRIVACY


def sharing_adapters(cfg_dir: str, own: str = "") -> list[Adapter]:
    """Los de los espacios (no los 7 módulos): lo que la regla común de compartir necesita para saber quién sale. Sin el
    de privacidad de `own` (el espacio que comparte ya aplica sus reglas)."""
    return [cls(cfg_dir) for cls in ADAPTERS if not (own and getattr(cls, "workspace", None) == own)]


def default_adapters(cfg_dir: str) -> list[Adapter]:
    """Los de los 7 módulos primero (`library.modules`: Events, Studio, Edits, Graphics, Vector, Flow, Fashion) y
    luego los de los workspaces."""
    from library import modules as M
    from references import library_adapter as RLA      # referencias de apoyo («Mis referencias»)
    return [cls(cfg_dir) for cls in M.MODULE_ADAPTERS + ADAPTERS + (RLA.ReferencesAdapter,)]
