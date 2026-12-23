"""ENTITY HUB: gestión creativa completa de una entidad, sobre LIBRARY (sin Qt). Diseño en
docs/entity_hub_arquitectura.md.

No es un entorno ni un segundo sistema: las entidades, los proyectos, los activos y sus relaciones son los de
LIBRARY (`library.catalog`), que a su vez lee marcas, clubes y productos de sus workspaces sin copiarlos. ENTITY HUB
solo guarda **su configuración** por entidad:

    %APPDATA%\\PhootFlow\\entity_hub\\entidades\\<huella de la ref>.json
    {"ref", "template", "areas": {"hidden": [], "extra": [área], "order": []}, "members": [miembro],
     "portal": {...}, "reviews": [revisión], "log": [entrada]}

- Áreas = **consultas** a LIBRARY (plantillas por tipo de entidad en `assets/entity_hub/plantillas.json`, las del
  usuario en `entity_hub\\plantillas\\*.json` mandan por id). Un activo sale en todas las áreas que encajan: nada se
  copia y un cambio o una versión nueva del archivo se ve en todas a la vez.
- Proyectos y campañas = entidades de LIBRARY relacionadas con la entidad, con pasos (`project_templates`).
- Miembros con rol (`assets/entity_hub/roles.json`, vocabulario de permisos de COLLABORATION). Pertenecer no da
  nada: cada miembro ve **solo su alcance** (áreas, proyectos o entidades —su equipo, él mismo—). Lo que la
  privacidad no deja publicar solo lo ve quien gestiona o la persona que sale en ello.
- Revisión: comentarios y decisiones (aprobar, cambios, rechazar) por miembro y con su permiso; una aprobación pone
  el activo «aprobado» en LIBRARY (con rastro).
- Portal = `portal_plan`: la lista explícita de elementos y los permisos por miembro, con la apariencia de la marca,
  en la forma de un Share de COLLABORATION. Publicarlo es de COLLABORATION (aún sin hacer): aquí no se sube nada.

Desde COLLABORATION C5 (D-14) los miembros y las revisiones **viven en `collab`**: cada entidad tiene su espacio
(`collab.spaces`, `kind = entity`, contexto = la entidad) con un participante por miembro (nombre, correo, rol,
permisos añadidos y quitados), y su revisión (`collab.review`, `origin = entity_hub`), donde la aprobación vale para
la huella del archivo (D-15) en lugar de la fecha. El JSON de la entidad guarda solo el alcance de cada miembro
(`member_scope`: áreas, proyectos, entidades, persona). `config()` sigue dando `members` y `reviews` con la misma
forma de siempre. Los miembros y revisiones de antes se pasan a `collab` la primera vez (una decisión cuyo archivo
cambió desde entonces queda en una «versión desconocida»).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

from library import catalog as C
from library import schema as S

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "entity_hub")
ROOT = "entity_hub"
AREA_KINDS = ("overview", "assets", "entities", "projects", "people", "collaboration", "activity", "archive")
ASSET_KINDS = ("assets",)
DECISIONS = {"approved": "Aprobado", "changes": "Pide cambios", "rejected": "Rechazado"}
STEP_STATES = {"pending": "Pendiente", "doing": "En curso", "done": "Hecho", "skipped": "No hace falta"}
OWNER = "owner"          # quien gestiona la entidad en este equipo («Tú»): no es un colaborador y lo puede todo
OWNER_RV = "Tú"          # el mismo en `collab.review` (`collab.review.OWNER`)
MAX_LOG = 2000


class HubError(ValueError):
    pass


def _read_list(path: str, key: str) -> list[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    items = d.get(key) if isinstance(d, dict) and isinstance(d.get(key), list) else (
        [d] if isinstance(d, dict) and d.get("id") else [])
    return [x for x in items if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"]]


def _load_data(cfg_dir: str | None, fname: str, key: str, user_sub: str) -> dict[str, dict]:
    out = {x["id"]: x for x in _read_list(os.path.join(ASSETS, fname), key)}
    d = os.path.join(cfg_dir, ROOT, user_sub) if cfg_dir else ""
    for n in sorted(os.listdir(d)) if d and os.path.isdir(d) else []:
        if n.lower().endswith(".json"):
            for x in _read_list(os.path.join(d, n), key):
                out[x["id"]] = x
    return out


def templates(cfg_dir: str | None = None) -> dict[str, dict]:
    return _load_data(cfg_dir, "plantillas.json", "templates", "plantillas")


def project_templates(cfg_dir: str | None = None) -> dict[str, dict]:
    return _load_data(cfg_dir, "plantillas.json", "project_templates", "proyectos")


def roles(cfg_dir: str | None = None) -> dict[str, dict]:
    return _load_data(cfg_dir, "roles.json", "roles", "roles")


def permissions() -> list[str]:
    try:
        with open(os.path.join(ASSETS, "roles.json"), encoding="utf-8") as f:
            return list(json.load(f)["permissions"])
    except (OSError, ValueError, KeyError):
        return ["view"]


def _clean_area(a) -> dict | None:
    if not isinstance(a, dict) or not a.get("id"):
        return None
    out = dict(a)
    out["label"] = str(a.get("label") or a["id"])
    out["kind"] = a.get("kind") if a.get("kind") in AREA_KINDS else "assets"
    for k in ("asset_types", "entity_types", "predicates", "workspaces"):
        out[k] = [str(x) for x in a.get(k) or []]
    return out


class Hub:
    def __init__(self, catalog: C.Catalog, cfg_dir: str):
        self.cat = catalog
        self.cfg = cfg_dir
        self.dir = os.path.join(cfg_dir, ROOT, "entidades")
        os.makedirs(self.dir, exist_ok=True)
        self.templates = templates(cfg_dir)
        self.project_templates = project_templates(cfg_dir)
        self.roles = roles(cfg_dir)
        self.perms = permissions()

    # ================================================================== configuración
    def _path(self, ref: str) -> str:
        return os.path.join(self.dir, hashlib.sha1(ref.encode("utf-8")).hexdigest()[:16] + ".json")

    def _entity(self, ref: str) -> dict:
        e = self.cat.entity(ref)
        if not e:
            raise HubError("No existe esa entidad.")
        return e

    # ================================================================== COLLABORATION (D-14)
    def _collab(self):
        """(store, espacios, revisiones) de COLLABORATION; quien llama cierra el store."""
        from collab import review as RV
        from collab import spaces as SPC
        from collab.store import Store
        st = Store.for_cfg(self.cfg)
        return st, SPC.Spaces(st, self.cfg), RV.Reviews(st)

    def _space(self, sp, ref: str, create: bool = True) -> str | None:
        from collab import model as CM
        got = sp.for_context(CM.clean_ref({"kind": "asset", "entity": ref}))
        if got:
            return got[0]["id"]
        if not create:
            return None
        return sp.create("entity", self._entity(ref)["name"], context={"kind": "asset", "entity": ref})["id"]

    def _review_id(self, rv, ref: str, create: bool = True) -> str | None:
        from collab import review as RV
        got = rv.all(origin="entity_hub", link_id=ref)
        if got:
            return got[0]["id"]
        if not create:
            return None
        r = rv.create(f"{self._entity(ref)['name']} · revisión", (), origin="entity_hub", link_id=ref)
        with rv.st.tx() as db:                    # la de una entidad está siempre abierta
            db.execute("update review_request set state = ? where id = ?", (RV.READY, r["id"]))
        return r["id"]

    def _migrate(self, d: dict, raw: dict) -> None:
        """Miembros y revisiones del JSON de antes → COLLABORATION, una vez. Los ids viejos quedan en `member_ids`."""
        ref = d["ref"]
        if raw.get("members") and not raw.get("collab_members"):
            st, sp, _ = self._collab()
            try:
                sid = self._space(sp, ref)
                ids = {}
                for m in raw["members"]:
                    if not isinstance(m, dict) or m.get("role") not in self.roles:
                        continue
                    try:
                        p = sp.add(sid, m.get("name") or "Colaborador", m["role"], email=m.get("email") or "",
                                   extra=m.get("extra") or (), denied=m.get("denied") or ())
                    except Exception:  # noqa: BLE001 - un miembro raro no para a los demás
                        continue
                    ids[m.get("id", "")] = p["principal_id"]
                    d["member_scope"][p["principal_id"]] = {k: m.get(k) for k in ("areas", "projects", "entities",
                                                                                   "person", "added")}
                d["member_ids"] = ids
            finally:
                st.close()
        if raw.get("reviews") and not raw.get("collab_reviews"):
            st, _, rv = self._collab()
            try:
                rid = self._review_id(rv, ref)
                ids = d.get("member_ids") or {}
                for r in raw["reviews"]:
                    if not isinstance(r, dict):
                        continue
                    a = self.cat.asset(r.get("asset", "")) if r.get("asset") else None
                    if not a:
                        continue
                    key = self._item(rv, rid, a)
                    who = OWNER_RV if r.get("member") == OWNER else ids.get(r.get("member"), r.get("member", ""))
                    if who and who != OWNER_RV:          # en la revisión, con el papel que le dan sus permisos
                        old = next((m for m in raw.get("members") or [] if isinstance(m, dict)
                                    and m.get("id") == r.get("member")), {})
                        rv.set_participant(rid, who, "approver" if "approve" in self.member_permissions(old)
                                           else "reviewer")
                    if r.get("kind") == "decision" and r.get("decision") in DECISIONS:
                        same = abs(float(r.get("mtime") or 0) - a["mtime"]) < 0.01
                        ver = (rv.item(rid, key)["version"] if same
                               else f"desconocida:{r.get('mtime')}")
                        rv.import_decision(rid, key, ver, who, r["decision"], r.get("text", ""), r.get("at"),
                                           external_id="hub:" + r.get("id", ""))
                    elif r.get("kind") == "comment" and r.get("text"):
                        rv.comment(rid, who or "Colaborador", r["text"], key=key, external_id="hub:" + r.get("id", ""),
                                   now=r.get("at"), anchor=r.get("region"))
            finally:
                st.close()
        d["collab_members"] = d["collab_reviews"] = True

    def _item(self, rv, rid: str, a: dict) -> str:
        """La clave del archivo en la revisión de la entidad (lo añade la primera vez)."""
        key = a["id"]
        try:
            rv.item(rid, key)
        except Exception:  # noqa: BLE001
            rv.add_items(rid, [{"key": key, "path": a.get("path") or "", "title": a["name"]}])
        return key

    def _members(self, d: dict) -> list[dict]:
        st, sp, _ = self._collab()
        try:
            sid = self._space(sp, d["ref"], create=False)
            out = []
            for p in sp.participants(sid) if sid else ():
                sc = d["member_scope"].get(p["principal_id"]) or {}
                out.append({"id": p["principal_id"], "name": p["principal"]["display"],
                            "email": p["principal"].get("email", ""), "person": sc.get("person") or "",
                            "role": p["role"], "areas": [str(x) for x in sc.get("areas") or []],
                            "projects": [str(x) for x in sc.get("projects") or []],
                            "entities": [str(x) for x in sc.get("entities") or []],
                            "extra": list(p.get("extra") or []), "denied": list(p.get("denied") or []),
                            "added": sc.get("added") or p.get("invited_at")})
            return out
        finally:
            st.close()

    def config(self, ref: str) -> dict:
        """Configuración del hub de la entidad (la de siempre si no hay). Un JSON dañado se aparta. `members` y
        `reviews` se leen de COLLABORATION."""
        e = self._entity(ref)
        p = self._path(ref)
        d: dict = {}
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
                if not isinstance(d, dict):
                    raise ValueError
            except (OSError, ValueError):
                try:
                    os.replace(p, p + f".dañado-{int(time.time())}")
                except OSError:
                    pass
                d = {}
        d = copy.deepcopy(d)
        d["ref"] = ref
        if d.get("template") not in self.templates:
            d["template"] = self.default_template(e["type"])
        a = d.get("areas") if isinstance(d.get("areas"), dict) else {}
        d["areas"] = {"hidden": [str(x) for x in a.get("hidden") or []],
                      "extra": [x for x in (_clean_area(x) for x in a.get("extra") or []) if x],
                      "order": [str(x) for x in a.get("order") or []]}
        d["log"] = [x for x in d.get("log") or [] if isinstance(x, dict)]
        d["portal"] = d.get("portal") if isinstance(d.get("portal"), dict) else {}
        d["member_scope"] = d.get("member_scope") if isinstance(d.get("member_scope"), dict) else {}
        raw = {k: d.get(k) for k in ("members", "reviews", "collab_members", "collab_reviews")}
        if (raw["members"] and not raw["collab_members"]) or (raw["reviews"] and not raw["collab_reviews"]):
            self._migrate(d, raw)
            self.save(d)
        d["members"] = self._members(d)
        d["reviews"] = self._reviews(ref)
        return d

    def save(self, cfg: dict) -> None:
        """Guarda lo del hub. Miembros y revisiones no van aquí: viven en COLLABORATION."""
        cfg["log"] = cfg["log"][-MAX_LOG:]
        out = {k: v for k, v in cfg.items() if k not in ("members", "reviews")}
        out["collab_members"] = out["collab_reviews"] = True
        p = self._path(cfg["ref"])
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)

    @staticmethod
    def _log(cfg: dict, action: str, detail: str = "", by: str = "") -> None:
        cfg["log"].append({"at": time.time(), "action": action, "detail": detail, "by": by})

    def default_template(self, entity_type: str) -> str:
        for t in reversed(list(self.templates.values())):      # las del usuario (cargadas después) mandan
            if entity_type in (t.get("default_for") or []):
                return t["id"]
        return "generic" if "generic" in self.templates else next(iter(self.templates))

    def set_template(self, ref: str, tid: str, by: str = "") -> dict:
        """Cambia la estructura (p. ej. una empresa que es un restaurante). No mueve ni borra nada."""
        if tid not in self.templates:
            raise HubError(f"No existe la plantilla «{tid}».")
        cfg = self.config(ref)
        old = cfg["template"]
        cfg["template"] = tid
        self._log(cfg, "template", f"{old} → {tid}", by)
        self.save(cfg)
        return cfg

    # ================================================================== áreas
    def areas(self, ref: str, cfg: dict | None = None) -> list[dict]:
        """Las áreas de la entidad: las de su plantilla + las propias, sin las ocultas, en su orden."""
        cfg = cfg or self.config(ref)
        base = [x for x in (_clean_area(a) for a in self.templates[cfg["template"]].get("areas") or []) if x]
        ids = {a["id"] for a in base}
        allx = base + [a for a in cfg["areas"]["extra"] if a["id"] not in ids]
        allx = [a for a in allx if a["id"] not in cfg["areas"]["hidden"]]
        order = {k: i for i, k in enumerate(cfg["areas"]["order"])}
        return sorted(allx, key=lambda a: order.get(a["id"], len(order) + allx.index(a)))

    def customize_areas(self, ref: str, hidden=None, extra=None, order=None, by: str = "") -> dict:
        cfg = self.config(ref)
        if hidden is not None:
            cfg["areas"]["hidden"] = [str(x) for x in hidden if x != "overview"]
        if extra is not None:
            cfg["areas"]["extra"] = [x for x in (_clean_area(a) for a in extra) if x]
        if order is not None:
            cfg["areas"]["order"] = [str(x) for x in order]
        self._log(cfg, "areas", "", by)
        self.save(cfg)
        return cfg

    def area(self, ref: str, area_id: str) -> dict:
        a = next((a for a in self.areas(ref) if a["id"] == area_id), None)
        if not a:
            raise HubError(f"La entidad no tiene el área «{area_id}».")
        return a

    def _area_assets(self, area: dict, pool: set[str], light: list[dict] | None = None) -> list[dict]:
        """Los activos de un área. Con `light` (`Catalog.light` de la entidad) se filtra sin decodificar nada: para
        contar."""
        if light is not None:
            if area["kind"] == "archive":
                rows = [r for r in light if r["status"] == "archived"]
            elif area["kind"] in ASSET_KINDS:
                st = set(area.get("status") or [k for k in C.STATUSES if k != "archived"])
                tt = set(self.cat._expand_types(area["asset_types"] or [S.ANY]))
                rows = [r for r in light if r["status"] in st and (not tt or r["type"] in tt)]
            else:
                return []
            if area["workspaces"]:
                rows = [r for r in rows if r["workspace"] in area["workspaces"] or r["module"] in area["workspaces"]]
            return rows
        if area["kind"] == "archive":
            rows = self.cat.find(status=["archived"])
        elif area["kind"] in ASSET_KINDS:
            st = [k for k in C.STATUSES if k != "archived"]
            rows = self.cat.find(types=area["asset_types"] or [S.ANY], status=area.get("status") or st)
        else:
            return []
        rows = [r for r in rows if r["id"] in pool]
        if area["workspaces"]:
            rows = [r for r in rows if r["workspace"] in area["workspaces"] or r["module"] in area["workspaces"]]
        return rows

    def area_content(self, ref: str, area_id: str, pool: set[str] | None = None) -> dict:
        """Lo que hay en un área: activos (consulta a LIBRARY sobre los de la entidad) y entidades relacionadas."""
        area = self.area(ref, area_id)
        pool = self.cat.assets_of(ref) if pool is None else pool
        out = {"area": area, "assets": [], "entities": [], "groups": {}}
        if area["kind"] in ASSET_KINDS + ("archive",):
            out["assets"] = self._area_assets(area, pool)
        if area["entity_types"] and area["kind"] in ("assets", "entities", "people", "projects"):
            out["entities"] = self._area_entities(ref, area)
            if area.get("group_by"):
                for e in out["entities"]:
                    out["groups"].setdefault(str(e.get("data", {}).get(area["group_by"]) or "—"), []).append(e)
        if area["kind"] == "collaboration":
            cfg = self.config(ref)
            out["members"] = cfg["members"]
            out["portal"] = cfg["portal"]
            out["pending_reviews"] = self.pending_reviews(ref)
        if area["kind"] == "activity":
            out["activity"] = self.activity(ref)
        if area["kind"] == "overview":
            out["overview"] = self.overview(ref)
        return out

    def _area_entities(self, ref: str, area: dict) -> list[dict]:
        if not area["entity_types"]:
            return []
        pred = area["predicates"][0] if len(area["predicates"]) == 1 else None
        return self.cat.find_entities(types=area["entity_types"], related_to=ref, deep=True, predicate=pred)

    def entity_counts(self, ref: str) -> dict[str, int]:
        """Cuántas entidades hay en cada área de entidades (para el árbol: sin tocar los archivos)."""
        return {a["id"]: len(self._area_entities(ref, a)) for a in self.areas(ref)
                if a["kind"] in ("entities", "people", "projects")}

    def areas_of_asset(self, ref: str, aid: str) -> list[str]:
        """En qué áreas de la entidad sale un activo (puede ser en varias: es el mismo archivo)."""
        aid = C.aid_of(aid)
        pool = self.cat.assets_of(ref)
        if aid not in pool:
            return []
        return [a["id"] for a in self.areas(ref) if any(r["id"] == aid for r in self._area_assets(a, {aid}))]

    # ================================================================== resumen y actividad
    def overview(self, ref: str) -> dict:
        e = self._entity(ref)
        cfg = self.config(ref)
        pool = self.cat.assets_of(ref)
        rows = self.cat.light(pool)
        rel = lambda types: self.cat.find_entities(types=types, related_to=ref, deep=True)  # noqa: E731
        counts = {}
        for a in self.areas(ref, cfg):
            if a["kind"] in ASSET_KINDS + ("archive",):
                counts[a["id"]] = len(self._area_assets(a, pool, rows))
            elif a["kind"] in ("entities", "people", "projects"):
                counts[a["id"]] = len(self._area_entities(ref, a))
        ws = {}
        for r in rows:
            k = r["workspace"] or r["module"]
            ws[k] = ws.get(k, 0) + 1
        managers = [m for m in cfg["members"] if "manage" in self.member_permissions(m) or m["role"] == "direction"]
        portal = cfg["portal"]
        return {"entity": e, "template": cfg["template"], "type_label": self.cat.schema.entity_label(e["type"]),
                "contact": {k: e.get("data", {}).get(k, "") for k in ("email", "phone", "web", "city")},
                "responsible": managers, "brands": rel(["brand"]), "projects": rel(["project", "campaign"]),
                "products": rel(["product"]), "collections": rel(["collection"]), "asset_total": len(rows),
                "areas": counts, "workspaces": dict(sorted(ws.items(), key=lambda kv: -kv[1])),
                "activity": self.activity(ref, limit=12, rows=rows), "members": cfg["members"],
                "collaboration": {"portal": bool(portal.get("enabled")), "members": len(cfg["members"]),
                                  "pending": len(self.pending_reviews(ref)),
                                  "expired": bool(portal.get("expires") and portal["expires"] < time.time())}}

    def activity(self, ref: str, limit: int = 100, since: float | None = None,
                 rows: list[dict] | None = None) -> list[dict]:
        """Actividad junta: activos nuevos y cambiados, cambios de tipo/estado, relaciones, entidades, proyectos,
        revisiones, miembros, permisos y portal. La más reciente primero."""
        out = []
        for r in self.cat.closure(ref):
            for h in self.cat.history(r):
                out.append({"at": h["at"], "kind": "entity." + h["action"], "ref": r, "detail": h["detail"],
                            "by": h["by"]})
        rows = self.cat.light(self.cat.assets_of(ref)) if rows is None else rows   # `rows` = las de `overview`
        trails = self.cat.trails([a["id"] for a in rows])      # una consulta por 900, no una por archivo
        for a in rows:
            out.append({"at": a["added"], "kind": "asset.new", "ref": a["ref"], "detail": a["name"], "by": ""})
            if a["mtime"] and a["mtime"] > a["added"] + 1:
                out.append({"at": a["mtime"], "kind": "asset.updated", "ref": a["ref"], "detail": a["name"], "by": ""})
            for t in trails.get(a["id"], ()):
                if t["old"] is not None:
                    out.append({"at": t["at"], "kind": f"asset.{t['field']}", "ref": a["ref"],
                                "detail": f"{a['name']}: {t['old']} → {t['new']}", "by": t["by"]})
        for x in self.config(ref)["log"]:
            out.append({"at": x["at"], "kind": "hub." + x["action"], "ref": ref, "detail": x["detail"],
                        "by": x.get("by", "")})
        if since is not None:
            out = [x for x in out if x["at"] >= since]
        seen, uniq = set(), []                   # una relación queda en la historia de sus dos puntas: una vez
        for x in out:
            k = (round(x["at"], 3), x["kind"], str(x["detail"]))
            if k not in seen:
                seen.add(k)
                uniq.append(x)
        out = uniq
        out.sort(key=lambda x: -x["at"])
        return out[:limit] if limit else out

    # ================================================================== proyectos
    def new_project(self, ref: str, name: str, template: str = "project", by: str = "") -> dict:
        """Proyecto o campaña de la entidad: una entidad de LIBRARY con sus pasos, relacionada con la entidad."""
        if template not in self.project_templates:
            raise HubError(f"No existe la plantilla de proyecto «{template}».")
        e = self._entity(ref)
        t = self.project_templates[template]
        kind = t.get("kind") if t.get("kind") in ("project", "campaign") else "project"
        steps = [{"id": s["id"], "label": s.get("label", s["id"]), "kind": s.get("kind", "work"),
                  "workspace": s.get("workspace", ""), "asset_types": list(s.get("asset_types") or []),
                  "state": "pending"} for s in t.get("steps") or [] if isinstance(s, dict) and s.get("id")]
        p = self.cat.create_entity(kind, name, data={"template": template, "steps": steps, "entity": ref}, by=by)
        pred = next((x for x in ("owns", "has") if self.cat.schema.allowed(x, e["type"], kind)), None)
        if not pred:
            self.cat.delete_entity(p["ref"], by=by)
            raise HubError(f"Un/a {self.cat.schema.entity_label(e['type'])} no puede tener proyectos en LIBRARY.")
        self.cat.relate(ref, pred, p["ref"], by=by)
        cfg = self.config(ref)
        self._log(cfg, "project", name, by)
        self.save(cfg)
        return p

    def add_to_project(self, project_ref: str, aids, by: str = "") -> int:
        n = 0
        for aid in aids:
            self.cat.relate(C.asset_ref(C.aid_of(aid)), "belongs_to", project_ref, by=by)
            n += 1
        return n

    def project_status(self, project_ref: str) -> dict:
        """Pasos del proyecto con los activos que ya hay de cada uno (por tipo) y lo que falta."""
        p = self.cat.entity(project_ref)
        if not p:
            raise HubError("No existe ese proyecto.")
        pool = self.cat.assets_of(project_ref)
        rows = self.cat.assets(pool)
        steps = []
        for s in p.get("data", {}).get("steps") or []:
            found = [r for r in rows if s.get("asset_types") and any(
                self.cat.schema.is_a(r["type"], t) for t in s["asset_types"])]
            steps.append(dict(s, assets=[r["id"] for r in found]))
        done = sum(1 for s in steps if s["state"] in ("done", "skipped"))
        return {"project": p, "steps": steps, "progress": done / len(steps) if steps else 1.0, "assets": len(rows)}

    def set_step(self, project_ref: str, step_id: str, state: str, by: str = "") -> dict:
        if state not in STEP_STATES:
            raise HubError(f"Estado desconocido: «{state}».")
        p = self.cat.entity(project_ref)
        steps = copy.deepcopy(p["data"].get("steps") or [])
        st = next((s for s in steps if s["id"] == step_id), None)
        if not st:
            raise HubError("Ese paso no existe.")
        st["state"] = state
        return self.cat.update_entity(project_ref, data={"steps": steps}, by=by)

    # ================================================================== miembros y permisos
    def member_permissions(self, m: dict) -> set[str]:
        if m.get("id") == OWNER:
            return set(self.perms)
        r = self.roles.get(m.get("role"), {})
        perms = set(r.get("permissions") or []) | set(m.get("extra") or [])
        return {p for p in perms - set(m.get("denied") or []) if p in self.perms}

    def add_member(self, ref: str, name: str, role: str, areas=None, projects=(), entities=(), email: str = "",
                   person: str = "", by: str = "") -> dict:
        """Añade un colaborador. Sin `areas` se proponen las del rol, que pueden ser ninguna: pertenecer a la entidad
        no da acceso a nada por sí solo. `entities` = su equipo, él mismo…"""
        if role not in self.roles:
            raise HubError(f"No existe el rol «{role}».")
        if not str(name).strip():
            raise HubError("Falta el nombre.")
        cfg = self.config(ref)
        valid = {a["id"] for a in self.areas(ref, cfg)}
        if areas is None:
            areas = [a for a in self.roles[role].get("default_areas") or [] if a == "*" or a in valid]
        st, sp, _ = self._collab()
        try:
            try:
                p = sp.add(self._space(sp, ref), str(name).strip(), role, email=email or "", by=by or "owner")
            except Exception as e:  # noqa: BLE001 - lo dice COLLABORATION (p. ej. ya está)
                raise HubError(str(e)) from e
        finally:
            st.close()
        cfg["member_scope"][p["principal_id"]] = {"areas": [str(a) for a in areas],
                                                 "projects": [str(x) for x in projects],
                                                 "entities": [str(e) for e in entities], "person": person,
                                                 "added": time.time()}
        self._log(cfg, "member.add", f"{str(name).strip()} ({self.roles[role].get('label', role)})", by)
        self.save(cfg)
        return self.member(ref, p["principal_id"])

    def update_member(self, ref: str, mid: str, by: str = "", **fields) -> dict:
        cfg = self.config(ref)
        m = next((x for x in cfg["members"] if x["id"] == mid), None)
        if not m:
            raise HubError("Ese colaborador no está.")
        if "role" in fields and fields["role"] not in self.roles:
            raise HubError(f"No existe el rol «{fields['role']}».")
        st, sp, _ = self._collab()
        try:
            sid = self._space(sp, ref)
            sp.update(sid, mid, by=by or "owner", **{k: fields[k] for k in ("role", "extra", "denied") if k in fields})
            who = {k: str(fields[k]).strip() for k in ("name", "email") if k in fields}
            if who:
                from collab import model as CM
                sets = {"display": who["name"]} if who.get("name") else {}
                if "email" in who:
                    sets.update(email=who["email"], email_hash=CM.email_hash(who["email"]))
                with st.tx() as db:
                    st.update(db, "principal", {"id": mid}, sets)
        finally:
            st.close()
        sc = cfg["member_scope"].setdefault(mid, {})
        for k in ("areas", "projects", "entities", "person"):
            if k in fields:
                sc[k] = fields[k]
        self._log(cfg, "member.permissions", f"{m['name']}: {', '.join(k for k in fields)}", by)
        self.save(cfg)
        return self.member(ref, mid)

    def remove_member(self, ref: str, mid: str, by: str = "") -> None:
        cfg = self.config(ref)
        m = next((x for x in cfg["members"] if x["id"] == mid), None)
        if m:
            st, sp, _ = self._collab()
            try:
                sp.revoke(self._space(sp, ref), mid, by=by or "owner")     # lo que hizo se conserva
            finally:
                st.close()
            self._log(cfg, "member.remove", m["name"], by)
            self.save(cfg)

    def member(self, ref: str, mid: str, cfg: dict | None = None) -> dict:
        if mid == OWNER:
            return {"id": OWNER, "name": "Tú", "role": OWNER, "areas": ["*"], "projects": [], "entities": [],
                    "extra": [], "denied": [], "email": "", "person": ""}
        cfg = cfg or self.config(ref)
        m = next((x for x in cfg["members"] if x["id"] == mid), None)
        if not m:
            raise HubError("Ese colaborador no está.")
        return m

    def visible_assets(self, ref: str, mid: str) -> set[str]:
        """Lo que un miembro puede ver: su alcance (áreas, proyectos, entidades) dentro de la entidad, menos lo que la
        privacidad o el propio archivo (`perms.portal = false`) no dejan, salvo a quien gestiona."""
        cfg = self.config(ref)
        m = self.member(ref, mid, cfg)
        perms = self.member_permissions(m)
        if "view" not in perms:
            return set()
        pool = self.cat.assets_of(ref)
        allowed: set[str] = set()
        areas = self.areas(ref, cfg)
        for a in areas:
            if "*" in m["areas"] or a["id"] in m["areas"]:
                allowed |= {r["id"] for r in self._area_assets(a, pool)}
        for p in m["projects"]:
            allowed |= self.cat.assets_of(p) & pool
        for e in m["entities"]:
            allowed |= self.cat.assets_of(e) & pool
        if "manage" in perms:
            return allowed
        out = set()
        mine = set(m["entities"]) | ({m["person"]} if m.get("person") else set())
        for a in self.cat.assets(allowed):
            if a["perms"].get("portal") is False:
                continue
            if self.cat.privacy(a["id"])["blocked"]:
                shows = {r["object"] for r in self.cat.relations(a["ref"], predicate="depicts", direction="out")}
                if not (shows & mine):
                    continue
            out.add(a["id"])
        return out

    def can(self, ref: str, mid: str, action: str, aid: str | None = None, area: str | None = None) -> tuple[bool, str]:
        """¿Puede este miembro hacer esto (sobre este activo o área)? (sí/no, por qué)."""
        m = self.member(ref, mid)
        if action not in self.perms:
            return False, f"Acción desconocida: «{action}»."
        if action not in self.member_permissions(m):
            return False, f"Su rol ({self.roles[m['role']].get('label', m['role'])}) no permite «{action}»."
        if area is not None and not ("*" in m["areas"] or area in m["areas"]):
            return False, "Esa área no está en su alcance."
        if aid is not None and C.aid_of(aid) not in self.visible_assets(ref, mid):
            return False, "Ese archivo no está en su alcance."
        return True, ""

    # ================================================================== revisión
    def comment(self, ref: str, mid: str, aid: str, text: str, region=None) -> dict:
        ok, why = self.can(ref, mid, "comment", aid)
        if not ok:
            raise HubError(why)
        cfg = self.config(ref)
        m = self.member(ref, mid, cfg)
        a = self.cat.asset(aid)
        st, _, rv = self._collab()
        try:
            rid = self._review_id(rv, ref)
            c = rv.comment(rid, OWNER_RV if mid == OWNER else mid, str(text)[:4000], key=self._item(rv, rid, a),
                           anchor=region)
        finally:
            st.close()
        self._log(cfg, "comment", a["name"], m["name"])
        self.save(cfg)
        return {"id": c["id"], "kind": "comment", "asset": a["id"], "member": mid, "by": m["name"],
                "text": c["body"], "region": region, "at": c["created"]}

    def decide(self, ref: str, mid: str, aid: str, decision: str, text: str = "") -> dict:
        """Aprobar, pedir cambios o rechazar. Solo con permiso «approve» (o «review» para pedir cambios). Aprobar
        deja el activo «aprobado» en LIBRARY; nunca lo cambia ni lo mueve."""
        if decision not in DECISIONS:
            raise HubError(f"Decisión desconocida: «{decision}».")
        ok, why = self.can(ref, mid, "approve" if decision == "approved" else "review", aid)
        if not ok and decision != "approved":
            ok, why = self.can(ref, mid, "approve", aid)
        if not ok:
            raise HubError(why)
        cfg = self.config(ref)
        m = self.member(ref, mid, cfg)
        a = self.cat.asset(aid)
        st, _, rv = self._collab()
        try:
            rid = self._review_id(rv, ref)
            key = self._item(rv, rid, a)
            rv.refresh(rid)                                   # si cambió, la decisión va a la versión nueva
            who = OWNER_RV if mid == OWNER else mid
            if who != OWNER_RV:                               # en la revisión, con su papel de hoy
                rv.set_participant(rid, who, "approver" if "approve" in self.member_permissions(m) else "reviewer")
            d = rv.decide(rid, key, who, decision, note=str(text)[:4000])
        finally:
            st.close()
        r = {"id": d["id"], "kind": "decision", "decision": decision, "asset": a["id"], "mtime": a["mtime"],
             "version": d["version"], "member": mid, "by": m["name"], "text": d["note"], "at": d["at"]}
        self._log(cfg, "decision", f"{a['name']}: {DECISIONS[decision]}", m["name"])
        self.save(cfg)
        if decision == "approved":
            self.cat.update_asset(a["id"], status="approved", by=m["name"], source="review")
        return r

    def _reviews(self, ref: str) -> list[dict]:
        """Comentarios y decisiones de la entidad con la forma de siempre (de `collab.review`), por fecha."""
        st, sp, rv = self._collab()
        try:
            rid = self._review_id(rv, ref, create=False)
            if not rid:
                return []
            sid = self._space(sp, ref, create=False)
            names = {p["principal_id"]: p["principal"]["display"]
                     for p in (sp.participants(sid, include_revoked=True) if sid else ())}
            names[OWNER_RV] = "Tú"
            out = []
            for d in st.q("select * from review_decision where review_id = ? order by at, rowid", (rid,)):
                out.append({"id": d["id"], "kind": "decision", "decision": d["decision"], "asset": d["key"],
                            "version": d["version"], "member": OWNER if d["principal"] == OWNER_RV else d["principal"],
                            "by": names.get(d["principal"], d["principal"]), "text": d["note"], "at": d["at"]})
            for c in st.q("select * from review_comment where review_id = ? order by created, rowid", (rid,)):
                out.append({"id": c["id"], "kind": "comment", "asset": c["key"],
                            "member": OWNER if c["author"] == OWNER_RV else c["author"],
                            "by": names.get(c["author"], c["author"]), "text": c["body"],
                            "region": json.loads(c["anchor"]) if c.get("anchor") else None, "at": c["created"]})
            return sorted(out, key=lambda r: r["at"])
        finally:
            st.close()

    def reviews(self, ref: str, aid: str | None = None) -> list[dict]:
        rs = self._reviews(ref)
        return [r for r in rs if aid is None or r["asset"] == C.aid_of(aid)]

    def review_state(self, ref: str, aid: str) -> str:
        """El estado de la revisión común (`collab.review`) para la versión actual del archivo: si cambió desde la
        última decisión, vuelve a «pending» y lo decidido queda en la versión vieja."""
        from collab import review as RV
        a = self.cat.asset(aid)
        if not a:
            return "pending"
        st, _, rv = self._collab()
        try:
            rid = self._review_id(rv, ref, create=False)
            if not rid:
                return "pending"
            try:
                rv.item(rid, a["id"])
            except Exception:  # noqa: BLE001 - nunca revisado
                return "pending"
            rv.refresh(rid)
            it = next((x for x in rv.items(rid) if x["key"] == a["id"]), None)
        finally:
            st.close()
        return {RV.APPROVED: "approved", RV.CHANGES: "changes", RV.REJECTED: "rejected"}.get(
            (it or {}).get("status"), "pending")

    def pending_reviews(self, ref: str) -> list[str]:
        """Activos en el portal con alguien que puede aprobar y sin decisión vigente."""
        cfg = self.config(ref)
        if not cfg["portal"].get("enabled"):
            return []
        approvers = [m for m in cfg["members"] if "approve" in self.member_permissions(m)]
        if not approvers:
            return []
        items = {i["asset"] for i in self.portal_plan(ref)["items"]}
        return sorted(a for a in items if self.review_state(ref, a) == "pending")

    # ================================================================== portal
    def set_portal(self, ref: str, enabled: bool = True, areas=None, projects=None, title: str | None = None,
                   appearance: str | None = None, expires: float | None = None, include=None, exclude=None,
                   by: str = "") -> dict:
        """Qué se comparte de la entidad: áreas y proyectos enteros, más/menos archivos sueltos. Caducidad manual
        (se avisa, no se cierra sola). `appearance` = "entity" (la marca de la entidad) o "studio" (la tuya)."""
        cfg = self.config(ref)
        p = dict(cfg["portal"])
        p["enabled"] = bool(enabled)
        for k, v in (("areas", areas), ("projects", projects), ("include", include), ("exclude", exclude)):
            if v is not None:
                p[k] = [C.aid_of(x) if k in ("include", "exclude") else str(x) for x in v]
        if title is not None:
            p["title"] = str(title)
        if appearance is not None:
            p["appearance"] = appearance if appearance in ("entity", "studio") else "entity"
        if expires is not None:
            p["expires"] = float(expires) or None
        cfg["portal"] = p
        self._log(cfg, "portal", "activado" if p["enabled"] else "desactivado", by)
        self.save(cfg)
        return p

    def appearance(self, ref: str, mode: str = "entity") -> dict:
        """Colores y logo del portal: los de la marca de la entidad (BRAND STUDIO) o, si no hay, neutros."""
        e = self._entity(ref)
        out = {"source": mode, "name": e["name"], "colors": [], "logo": ""}
        if mode != "entity":
            return out
        brands = ([e] if e["type"] == "brand" else []) + self.cat.find_entities(types=["brand"], related_to=ref,
                                                                                deep=True)
        for b in brands:
            if b["ref"].startswith("brand:"):
                try:
                    from brand_core import model as BM, store as BS
                    bd = BS.load(self.cfg, b["ref"].split(":", 1)[1])
                    if bd:
                        out["colors"] = BM.palette(bd)[:6]
                        lg = BM.logo_for(bd, "light") if hasattr(BM, "logo_for") else None
                        lg = lg or (bd.get("logos") or [None])[0]
                        if lg and (lg.get("asset") or {}).get("path"):
                            out["logo"] = C.asset_id(lg["asset"]["path"])
                        out["brand"] = b["ref"]
                        break
                except Exception:          # una marca dañada no impide el portal
                    continue
        if not out["logo"]:
            logos = self.cat.find(types=["vector.logo", "vector.crest"])
            pool = self.cat.assets_of(ref)
            mine = [a for a in logos if a["id"] in pool]
            out["logo"] = mine[0]["id"] if mine else ""
        return out

    # ------------------------------------------------------------------ menores y quién sale (portal)
    MINOR_RISK_TYPES = ("sports_club", "team", "athlete", "event", "session")   # clubes y celebraciones
    PERSON_TYPES = ("person", "athlete", "coach")

    def minors_state(self, ref: str) -> tuple[str, str]:
        """("yes" | "unknown" | "no", por qué). «No» solo cuando el fotógrafo declara que esta entidad no tiene menores
        (`declare_no_minors`, queda en el registro) y ninguna de sus personas consta como menor. Sin declararlo, un
        club, un equipo o un evento cuentan como con menores, y una entidad sin personas o con alguna sin la edad
        clara, como «no se sabe»."""
        e = self._entity(ref)
        minors, unknown, people = [], [], 0
        for r in self.cat.closure(ref):
            x = self.cat.entity(r)
            if not x or x["type"] not in self.PERSON_TYPES:
                continue
            people += 1
            minor = (x.get("data") or {}).get("minor")
            if minor is True:
                minors.append(x["name"])
            elif minor is not False:
                unknown.append(x["name"])
        if minors:
            return "yes", f"{minors[0]} es menor."
        if (self.config(ref)["portal"].get("no_minors") or {}).get("at"):
            return "no", ""
        if e["type"] in self.MINOR_RISK_TYPES:
            return "yes", "Es un club, un equipo o un evento: puede haber menores."
        if unknown:
            return "unknown", f"Sin la edad clara: {', '.join(unknown[:3])}."
        if not people:
            return "unknown", "No hay personas registradas: no se sabe si hay menores."
        return "unknown", "Todas sus personas tienen la edad clara: confírmalo para publicar sin confirmar quién sale."

    def declare_no_minors(self, ref: str, value: bool = True, by: str = "") -> None:
        """El fotógrafo declara (o retira) que en esta entidad no hay menores. Queda en el registro."""
        cfg = self.config(ref)
        p = dict(cfg["portal"])
        p["no_minors"] = {"at": time.time(), "by": by or OWNER} if value else {}
        cfg["portal"] = p
        self._log(cfg, "portal.no_minors" if value else "portal.no_minors_off", "", by)
        self.save(cfg)

    IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".heic", ".heif", ".avif", ".gif")

    LOGO_TYPES = ("vector.logo", "vector.crest")
    LOGO_SOURCES = ("brand", "sports")              # la marca (BRAND STUDIO) o el club (SPORTS)

    def is_trusted_logo(self, a: dict) -> bool:
        """Un logo o escudo en el que no sale nadie: su subtipo lo puso una persona (fijado a mano) o viene de la
        marca o del club, nunca deducido del nombre o la extensión, y nada de lo que sale es una foto (una silueta
        vectorizada de la foto de un niño no cuenta)."""
        if a.get("type") not in self.LOGO_TYPES:
            return False
        o = a.get("origin") or {}
        if not (a.get("type_locked") or (o.get("how") == "given" and
                                          (o.get("workspace") in self.LOGO_SOURCES
                                           or o.get("module") in self.LOGO_SOURCES))):
            return False
        for r in self.cat.lineage(a["ref"])[1:]:
            x = self.cat.asset(r.split(":", 1)[1])
            if x and str(x.get("type", "")).startswith(("photo", "image")):
                return False
        return True

    def unconfirmed_people(self, a: dict) -> bool:
        """¿Hay alguien sin confirmar quién es? Cuenta como imagen todo lo que es foto o imagen en LIBRARY **o** se
        subiría como imagen (por su extensión: un cartel JPG de Graphics también). Sí si se ven más personas (caras o
        cuerpos de Events: solo detectar) que personas confirmadas con «sale en», o si no se sabe cuántas hay. Un
        derivado toma el recuento y los «sale en» de su original (`Catalog.lineage`)."""
        ext = os.path.splitext(a.get("path") or "")[1].lower()
        if not (str(a.get("type", "")).startswith(("photo", "image")) or ext in self.IMAGE_EXT):
            return False
        if self.is_trusted_logo(a):                 # un escudo o logo de verdad: nadie sale
            return False
        confirmed = {r["object"] for r in self.cat.depicts_all(a["ref"])}
        seen = None
        for r in self.cat.lineage(a["ref"]):
            x = a if r == a["ref"] else self.cat.asset(r.split(":", 1)[1])
            n = ((x or {}).get("meta") or {}).get("people")
            if isinstance(n, int) and not isinstance(n, bool):
                seen = n if seen is None else max(seen, n)
        return seen is None or seen > len(confirmed)

    def allow_unconfirmed(self, ref: str, aid: str, allow: bool = True, by: str = "") -> None:
        """El fotógrafo incluye a mano una foto sin confirmar quién sale, **para esta versión** (huella del archivo):
        si la foto cambia, se vuelve a preguntar."""
        from collab.review import version_of
        cfg = self.config(ref)
        a = self.cat.asset(C.aid_of(aid))
        if not a or not a.get("path"):
            raise HubError("No encuentro ese archivo.")
        p = dict(cfg["portal"])
        ok = dict(p.get("allow_unconfirmed") or {})
        if allow:
            ok[a["id"]] = version_of(a["path"])
        else:
            ok.pop(a["id"], None)
        p["allow_unconfirmed"] = ok
        cfg["portal"] = p
        self._log(cfg, "portal.allow_unconfirmed" if allow else "portal.disallow_unconfirmed", a["name"], by)
        self.save(cfg)

    def _allowed_unconfirmed(self, p: dict, a: dict) -> bool:
        from collab.review import version_of
        v = (p.get("allow_unconfirmed") or {}).get(a["id"])
        return bool(v) and bool(a.get("path")) and os.path.isfile(a["path"]) and version_of(a["path"]) == v

    def portal_plan(self, ref: str) -> dict:
        """El portal como Share de COLLABORATION: lista **explícita** de elementos (fijada al publicar) y un permiso
        por miembro, nunca más allá de su alcance. Lo que la privacidad no deja publicar se queda fuera."""
        cfg = self.config(ref)
        p = cfg["portal"]
        pool = self.cat.assets_of(ref)
        areas = {a["id"]: a for a in self.areas(ref, cfg)}
        item_areas: dict[str, list[str]] = {}
        for aid_ in p.get("areas") or []:
            if aid_ in areas:
                for r in self._area_assets(areas[aid_], pool):
                    item_areas.setdefault(r["id"], []).append(aid_)
        for pr in p.get("projects") or []:
            for a in self.cat.assets_of(pr) & pool:
                item_areas.setdefault(a, []).append(pr)
        for a in p.get("include") or []:
            if a in pool:
                item_areas.setdefault(a, []).append("include")
        notes = []
        blocked = 0
        items = []
        minors, minors_why = self.minors_state(ref)
        unconfirmed_out, unconfirmed_in = [], 0
        excluded = 0
        for a in self.cat.assets(item_areas):
            if a["id"] in (p.get("exclude") or []) or a["perms"].get("portal") is False:
                excluded += 1
                continue
            if self.cat.privacy(a["id"])["blocked"]:
                blocked += 1
                continue
            unconf = self.unconfirmed_people(a)
            if unconf and minors != "no" and not self._allowed_unconfirmed(p, a):
                unconfirmed_out.append({"asset": a["id"], "name": a["name"]})     # «Sin confirmar quién sale»
                continue
            unconfirmed_in += unconf
            items.append({"asset": a["id"], "name": a["name"], "type": a["type"], "where": item_areas[a["id"]],
                          "version": a["mtime"], "state": self.review_state(ref, a["id"]),
                          "unconfirmed": unconf})
        if blocked:
            notes.append(f"{blocked} archivo(s) fuera del portal por privacidad (personas sin permiso de publicar).")
        if unconfirmed_out:
            notes.append(f"{len(unconfirmed_out)} foto(s) fuera: sin confirmar quién sale ({minors_why} Puedes "
                         "incluirlas a mano, una a una).")
        if unconfirmed_in:
            notes.append(f"{unconfirmed_in} foto(s) publicadas sin confirmar quién sale.")
        if p.get("expires") and p["expires"] < time.time():
            notes.append("El portal ha caducado: sigue abierto hasta que lo cierres.")
        ids = {i["asset"] for i in items}
        grants = []
        for m in cfg["members"]:
            vis = self.visible_assets(ref, m["id"]) & ids
            perms = sorted(self.member_permissions(m))
            if vis and perms:
                grants.append({"principal": m["id"], "display": m["name"], "role": m["role"], "permissions": perms,
                               "items": sorted(vis), "email": (m.get("email") or "").strip().lower(),
                               "scope": {k: sorted(m.get(k) or []) for k in ("areas", "projects", "entities")}})
        return {"enabled": bool(p.get("enabled")), "title": p.get("title") or self._entity(ref)["name"],
                "appearance": self.appearance(ref, p.get("appearance", "entity")), "scope": {
                    "areas": p.get("areas") or [], "projects": p.get("projects") or []},
                "items": items, "grants": grants, "expires": p.get("expires"), "notes": notes,
                "minors": minors, "unconfirmed_out": unconfirmed_out, "transport": None,
                "blocked": blocked, "excluded": excluded}
