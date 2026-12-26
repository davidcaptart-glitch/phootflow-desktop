"""Proponer alternativas al cliente (HISTORIAL H4, sin Qt; plan aprobado por el coordinador el 22/12/2026).

El fotógrafo elige de 2 a 6 ramas **con nombre** de un archivo (`MIN_ALTS`…`MAX_ALTS`; las automáticas privadas no:
primero se les pone nombre) y a quién se las enseña. Cada rama sale como **una fotografía fija**: la imagen de su
cabeza en ese momento, con la huella de su estado (`state_sha`), copiada en `colaboracion/propuestas/<id>/`. Lo que
pase después en la rama no cambia lo propuesto.

- **Nombres**: el cliente ve «Propuesta 1, 2, 3…» o el nombre que el fotógrafo ponga para él (`labels`); nunca el de la
  rama ni el del archivo (pueden llevar notas internas o nombres de otros clientes).
- **Quién elige**: por defecto **una sola persona aprobadora** (la primera, si no se dice); las demás opinan.
  Con varias, no hay elegida mientras no coincidan: `chosen` dice «Ana eligió la Propuesta 1 y Luis la Propuesta 3»
  y decide el fotógrafo (lo que decide «Tú» manda).
- **Quién sale**, por rama: `sources` = {rama: [fotos]} (una lista, o la clave `ALL`, vale para todas; una rama sin
  fotos conocidas se comprueba con todas: lo prudente). Un «no» confirmado (`Catalog.privacy` con su `lineage`)
  **bloquea** el envío hasta que el fotógrafo quite esa rama (`remove_branch`; nunca se quita sola) y se dice qué rama
  y qué foto (`PrivacyBlocked.branches`); no saber quién sale solo **avisa** (`warnings`). Se comprueba al crear y
  otra vez justo al enviar o reenviar (`recheck`); si ya estaba enviada, se avisa y se ofrece quitar el acceso, sin
  hacerlo. Quedan al menos `MIN_ALTS` ramas.
- **Lo del cliente** llega a la bandeja como propuesta (D-20, `ingest`) y solo cuenta al confirmarlo (`confirm`).
- **Aplicar** (`apply_choice`): solo si la rama elegida sigue en el estado propuesto (misma huella); si cambió se dice
  y no se marca nada. Si sigue: aprobado (`HistoryStore.approve`) y el hito «Elegida por el cliente» con su origen
  (`CHOSEN_TAG`, junto a los que ya haya). «Hacerla principal» se ofrece, nunca se hace solo.

Las ramas propuestas quedan marcadas `shared` en el historial (la limpieza no las toca) hasta `withdraw`.
La revisión es una de `collab.review` (origen `ORIGIN`, un elemento por rama, clave = id de la rama, versión = su
huella); el envío por Drive y correo está en `collab.transport.proposal_drive`.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time

from collab import model as M
from collab import review as RV
from collab.transport.drive_people import Blocked

MIN_ALTS, MAX_ALTS = 2, 6
ORIGIN = "history.proposal"
CHOSEN_TAG = "client-choice"
CHOSEN_NAME = "Elegida por el cliente"
OWNER = RV.OWNER


ALL = "*"


class PrivacyBlocked(Blocked):
    """No se puede enviar: en alguna rama sale alguien con un «no» confirmado. `branches` = {rama: [motivos]};
    `sent` = ya se había enviado (se ofrece quitar el acceso, no se hace solo)."""

    def __init__(self, msg: str, branches: dict, sent: bool = False):
        super().__init__(msg)
        self.branches = branches
        self.sent = sent


class CannotRender(M.CollabError):
    """El módulo de este archivo aún no puede sacar la imagen de una rama."""


def default_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "colaboracion", "propuestas")


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _named(label: str | None) -> str:
    """«la Propuesta 2» o «Luz de tarde» para una frase."""
    if not label:
        return "una alternativa"
    return f"la {label}" if label.startswith("Propuesta") else f"«{label}»"


def _label(p: dict, branch: str) -> str:
    return next((it["label"] for it in p["items"] if it["branch"] == branch), "?")


class Proposals:
    """`history` = `history.store.HistoryStore`; `render(fila del archivo, rama, estado, ruta) -> ruta` saca la imagen
    (por defecto `collab.proposal_render.render`); `catalog` = LIBRARY para comprobar quién sale (sin él, se avisa)."""

    def __init__(self, cfg_dir: str, history, reviews: RV.Reviews | None = None, inbox=None, catalog=None,
                 render=None, clock=time.time):
        self.cfg = cfg_dir
        self.hist = history
        self.rv = reviews or RV.Reviews.for_cfg(cfg_dir)
        self._own_rv = reviews is None
        if inbox is None:
            from collab.inbox import Inbox
            inbox = Inbox(self.rv.st)
        self.box = inbox
        self.cat = catalog
        self._render = render
        self.clock = clock
        self.dir = default_dir(cfg_dir)

    def close(self) -> None:
        if self._own_rv:
            self.rv.close()

    # ------------------------------------------------------------------ guardar
    def _path(self, rid: str) -> str:
        return os.path.join(self.dir, rid, "propuesta.json")

    def get(self, rid: str) -> dict:
        try:
            with open(self._path(rid), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            raise M.CollabError("Esa propuesta no existe.") from None

    def save(self, p: dict) -> None:
        path = self._path(p["id"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def all(self, fid: str | None = None) -> list[dict]:
        out = []
        if os.path.isdir(self.dir):
            for rid in sorted(os.listdir(self.dir)):
                try:
                    p = self.get(rid)
                except M.CollabError:
                    continue
                if fid is None or p["fid"] == fid:
                    out.append(p)
        return sorted(out, key=lambda x: x["created"])

    # ------------------------------------------------------------------ comprobar
    @staticmethod
    def norm_sources(sources, branch_ids) -> dict[str, list[str] | None]:
        """{rama: [fotos] | None} de cada rama de la propuesta. `[]` = se sabe que no lleva fotos; None (o la rama sin
        clave, o `sources` None) = **no se ha podido saber**: `check` la comprueba con todas las fotos conocidas y lo
        avisa. Lo de `ALL` (o una lista sin rama) va en todas."""
        if sources is None:
            return {b: None for b in branch_ids}
        if not isinstance(sources, dict):
            sources = {ALL: list(sources)}
        common = list(sources.get(ALL) or [])
        out: dict[str, list[str] | None] = {}
        for b in branch_ids:
            v = sources.get(b)
            out[b] = None if v is None else list(dict.fromkeys(common + list(v)))
        if ALL in sources and ALL not in branch_ids and not any(b in sources for b in branch_ids):
            out = {b: list(common) for b in branch_ids}        # solo la lista común: se sabe, vale para todas
        return out

    def check(self, sources=None, branch_ids=None, labels: dict | None = None) -> dict:
        """{blocked: {rama: [motivos]}, warnings: [avisos]}. Con una lista (sin ramas) la clave es `ALL`. Un «no»
        confirmado bloquea su rama; no saber quién sale solo avisa. Una rama de la que no se sabe qué fotos lleva se
        comprueba con todas las conocidas y se avisa (`labels` = {rama: nombre para el aviso})."""
        if branch_ids is None:
            branch_ids = [ALL]
            sources = {ALL: list(sources or [])} if not isinstance(sources, dict) else sources
        per = self.norm_sources(sources, branch_ids)
        labels = labels or {}
        known = list(dict.fromkeys(x for v in per.values() if v for x in v))
        unknown = [b for b, v in per.items() if v is None]
        warns: list[str] = []
        if unknown:
            names = [_named(labels.get(b)) for b in unknown]
            what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]
            warns.append(f"De {what} no se ha podido saber qué fotos lleva" + ("n" if len(names) > 1 else "") +
                         (": se ha comprobado con todas las de la propuesta." if known else
                          ": no se ha podido comprobar quién sale. Revísalo antes de enviar."))
        per = {b: (known if v is None else v) for b, v in per.items()}
        blocked: dict[str, list[str]] = {}
        paths = list(dict.fromkeys(x for v in per.values() for x in v))
        if not paths:
            return {"blocked": {}, "warnings": warns}
        if self.cat is None:
            return {"blocked": {}, "warnings": warns + ["No se ha podido comprobar quién sale: LIBRARY no está "
                                                        "disponible."]}
        from entity_hub.hub import Hub
        hub = Hub(self.cat, self.cfg)
        verdict = {}
        for src in paths:
            a = self.cat.by_path(src)
            name = os.path.basename(src)
            if not a:
                verdict[src] = ([], f"«{name}» no está en LIBRARY: no se sabe quién sale.")
                continue
            pv = self.cat.privacy(a["id"])
            if pv["blocked"]:
                verdict[src] = ([f"en «{name}»: {r}" for r in pv["reasons"]], "")
            elif hub.unconfirmed_people(a):
                verdict[src] = ([], f"En «{name}» sale gente sin confirmar quién es: revísalo antes de enviar.")
            else:
                verdict[src] = ([], "")
        for b, srcs in per.items():
            for src in srcs:
                bad, warn = verdict[src]
                if bad:
                    blocked.setdefault(b, []).extend(bad)
                if warn and warn not in warns:
                    warns.append(warn)
        return {"blocked": blocked, "warnings": warns}

    def _blocked_text(self, blocked: dict, items: list[dict], names: dict) -> str:
        parts = []
        for b, why in blocked.items():
            it = next((i for i in items if i["branch"] == b), None)
            lab = f"la {it['label']} (rama «{names.get(b, b)}»)" if it else f"la rama «{names.get(b, b)}»"
            parts.append(f"{lab}: " + "; ".join(dict.fromkeys(why)))
        return ("No se puede enviar: " + " · ".join(parts) +
                ". Quita esa rama de la propuesta para enviar las demás.")

    def recheck(self, rid: str) -> dict:
        """Justo antes de enviar o reenviar: vuelve a comprobar quién sale (el «no» pudo llegar después). Lanza
        `PrivacyBlocked` (con `sent` si ya se envió: se ofrece quitar el acceso, no se hace solo); devuelve los avisos."""
        p = self.get(rid)
        branches = [it["branch"] for it in p["items"]]
        chk = self.check(p.get("sources"), branches, {it["branch"]: it["label"] for it in p["items"]})
        p["warnings"] = chk["warnings"]
        self.save(p)
        if chk["blocked"]:
            names = {}
            for b in chk["blocked"]:
                try:
                    names[b] = self.hist.branch(b)["name"] if self.hist is not None else b
                except Exception:  # noqa: BLE001
                    names[b] = b
            sent = any(g.get("perm") for g in ((p.get("drive") or {}).get("people") or {}).values())
            msg = self._blocked_text(chk["blocked"], p["items"], names)
            if sent:
                msg += " Ya está enviada: quita el acceso para que dejen de verla."
            raise PrivacyBlocked(msg, chk["blocked"], sent)
        return chk

    def remove_branch(self, rid: str, branch: str, by: str = OWNER) -> dict:
        """El fotógrafo quita una rama de la propuesta (la que bloquea, por ejemplo). Quedan al menos `MIN_ALTS`. Al
        reenviar se retira de Drive."""
        p = self.get(rid)
        it = next((i for i in p["items"] if i["branch"] == branch), None)
        if it is None:
            raise M.CollabError("Esa alternativa no está en la propuesta.")
        if len(p["items"]) - 1 < MIN_ALTS:
            raise M.CollabError(f"Una propuesta necesita al menos {MIN_ALTS} alternativas: añade otra o retírala.")
        p["items"] = [i for i in p["items"] if i["branch"] != branch]
        (p.get("sources") or {}).pop(branch, None)
        try:
            self.rv.remove_item(rid, branch, by=by)
        except M.CollabError:
            pass                                    # una revisión ya cerrada no cambia
        self.hist.unmark_shared(p["fid"], rid)
        for i in p["items"]:
            self.hist.mark_shared(p["fid"], i["action"], rid)
        self.save(p)
        return p

    # ------------------------------------------------------------------ crear
    def create(self, fid: str, branch_ids, people, labels: dict | None = None, title: str = "",
               sources=None, message: str = "", by: str = OWNER) -> dict:
        """Nueva propuesta (aún sin enviar). `people` = [{id, name, email, chooses?}] (si nadie elige, elige la
        primera). `labels` = {rama: nombre para el cliente}. Devuelve la propuesta con `warnings`."""
        branch_ids = list(dict.fromkeys(branch_ids))
        if not MIN_ALTS <= len(branch_ids) <= MAX_ALTS:
            raise M.CollabError(f"Elige entre {MIN_ALTS} y {MAX_ALTS} alternativas.")
        people = [dict(x) for x in people if x.get("id")]
        if not people:
            raise M.CollabError("Falta a quién enseñárselas.")
        if len({x["id"] for x in people}) != len(people):
            raise M.CollabError("Hay una persona repetida.")
        if not any(x.get("chooses") for x in people):
            people[0]["chooses"] = True
        for x in people:
            x["chooses"] = bool(x.get("chooses"))
            x["email"] = (x.get("email") or "").strip()
            x["name"] = (x.get("name") or x["id"]).strip()
        f = self.hist.file(fid)
        heads = []
        for bid in branch_ids:
            b = self.hist.branch(bid)
            if b["file"] != fid:
                raise M.CollabError("Esa rama es de otro archivo.")
            if b["auto"]:
                raise M.CollabError(f"«{b['name']}» es una alternativa automática: ponle nombre antes de "
                                    "proponerla.")
            if b["head"] is None:
                raise M.CollabError(f"«{b['name']}» está vacía.")
            heads.append(b)
        labels = labels or {}
        chk = self.check(sources, branch_ids, {b: (labels.get(b) or "").strip() or f"Propuesta {n}"
                                               for n, b in enumerate(branch_ids, 1)})
        if chk["blocked"]:
            raise PrivacyBlocked(self._blocked_text(chk["blocked"], [], {b["id"]: b["name"] for b in heads}),
                                 chk["blocked"])
        labels = labels or {}
        rid_dir = None
        items = []
        try:
            rv = self.rv.create(title.strip() or "Propuesta", origin=ORIGIN, link_id=fid, mode="all",
                                approvers=[x["id"] for x in people if x["chooses"]],
                                reviewers=[x["id"] for x in people if not x["chooses"]], by=by)
            rid = rv["id"]
            rid_dir = os.path.join(self.dir, rid)
            os.makedirs(rid_dir, exist_ok=True)
            for n, b in enumerate(heads, 1):
                self.hist.materialize(b["head"])
                a = self.hist.action(b["head"])
                state = self.hist.state(b["head"])
                label = (labels.get(b["id"]) or "").strip() or f"Propuesta {n}"
                img = os.path.join(rid_dir, f"{n}.jpg")
                out = self._do_render(f, b, state, img)
                if out != img:
                    shutil.copyfile(out, img)
                items.append({"branch": b["id"], "label": label, "n": n, "action": b["head"],
                              "state_sha": a["state_sha"], "image": img, "image_sha": _sha(img)})
            if len({it["label"] for it in items}) != len(items):
                raise M.CollabError("Dos alternativas tienen el mismo nombre para el cliente.")
            self.rv.add_items(rid, [{"key": it["branch"], "title": it["label"], "version": it["state_sha"]}
                                    for it in items], by=by)
            self.rv.submit(rid, by=by)
        except Exception:
            if rid_dir:
                shutil.rmtree(rid_dir, ignore_errors=True)
            raise
        for it in items:
            self.hist.mark_shared(fid, it["action"], rid)
        p = {"id": rid, "fid": fid, "module": f["module"], "title": rv["title"], "message": message,
             "created": self.clock(), "by": by, "people": people, "items": items, "warnings": chk["warnings"],
             "sources": self.norm_sources(sources, branch_ids),
             "status": "draft", "drive": {}, "files": {}, "applied": None}
        self.save(p)
        return p

    def _do_render(self, frow: dict, b: dict, state, out: str) -> str:
        fn = self._render
        if fn is None:
            from collab import proposal_render as PR
            fn = PR.render
        return fn(frow, b, state, out)

    # ------------------------------------------------------------------ elegir
    def _person(self, p: dict, pid: str) -> dict:
        x = next((x for x in p["people"] if x["id"] == pid), None)
        if x is None and not self.rv.who.is_owner(pid):      # el fotógrafo (la cuenta ligada, D-447) siempre elige
            raise M.CollabError(f"{pid} no está en esta propuesta.")
        return x or {"id": pid, "name": OWNER, "chooses": True}

    def choose(self, rid: str, pid: str, branch: str, transport: str = "manual", verified: bool | None = None,
               note: str = "", now: float | None = None) -> dict:
        """`pid` elige `branch` (sobre la imagen que se le enseñó). Su elección anterior en esta propuesta deja de
        contar. Quien solo opina no elige (se le apunta como comentario)."""
        pid = self.rv.who.by(pid)                             # «Tú» = la persona que ha entrado
        p = self.get(rid)
        x = self._person(p, pid)
        it = next((i for i in p["items"] if i["branch"] == branch), None)
        if it is None:
            raise M.CollabError("Esa alternativa no está en la propuesta.")
        if not x["chooses"]:
            raise M.CollabError(f"{x['name']} opina, pero no elige en esta propuesta.")
        for other in p["items"]:
            for d in self.rv._latest(rid, other["branch"], other["state_sha"]).values():
                if d["principal"] == pid and d["decision"] == "approved":
                    self.rv.withdraw(d["id"], by=pid, why="eligió otra")
        return self.rv.decide(rid, branch, pid, "approved", note=note, transport=transport, verified=verified,
                              now=now, version=it["state_sha"])

    def unchoose(self, rid: str, pid: str) -> int:
        p = self.get(rid)
        n = 0
        for it in p["items"]:
            for d in self.rv._latest(rid, it["branch"], it["state_sha"]).values():
                if d["principal"] == pid and d["decision"] == "approved":
                    n += self.rv.withdraw(d["id"], by=OWNER, why="quitada")
        return n

    def picks(self, rid: str) -> dict[str, dict]:
        """{persona: {branch, label, at, verified}}: la última elección de cada uno sobre lo propuesto."""
        p = self.get(rid)
        out: dict[str, dict] = {}
        for it in p["items"]:
            for d in self.rv._latest(rid, it["branch"], it["state_sha"]).values():
                if d["decision"] != "approved":
                    continue
                old = out.get(d["principal"])
                if old is None or d["at"] >= old["at"]:
                    out[d["principal"]] = {"branch": it["branch"], "label": it["label"], "at": d["at"],
                                           "verified": bool(d["verified"]), "decision": d["id"]}
        return out

    def chosen(self, rid: str) -> dict:
        """{branch | None, label, by: [...], waiting: [nombres], unconfirmed: [nombres], disagree: frase | ""}. Lo que
        eliges tú manda; si no, solo hay elegida cuando todos los que eligen coinciden. **Solo cuenta lo confirmado**
        (D-232): una elección sin verificar no elige, no hace «decides tú» y su persona sigue esperando."""
        p = self.get(rid)
        allp = self.picks(rid)
        picks = {k: v for k, v in allp.items() if v["verified"]}
        unconfirmed = [x["name"] for x in p["people"] if x["id"] in allp and x["id"] not in picks]
        names = {x["id"]: x["name"] for x in p["people"]}
        own = max(((k, v) for k, v in picks.items() if self.rv.who.is_owner(k)), key=lambda kv: kv[1]["at"],
                  default=None)
        if own:                                               # lo que eliges tú (el dueño) manda
            pk = own[1]
            return {"branch": pk["branch"], "label": pk["label"], "by": [own[0]], "waiting": [], "disagree": "",
                    "unconfirmed": unconfirmed}
        choosers = [x["id"] for x in p["people"] if x["chooses"]]
        got = {pid: picks[pid] for pid in choosers if pid in picks}
        waiting = [names[pid] for pid in choosers if pid not in got]
        labels = {pk["label"] for pk in got.values()}
        if len(labels) > 1:
            parts = []
            for pid in (x for x in choosers if x in got):
                lab = got[pid]["label"]
                what = f"la {lab}" if lab.startswith("Propuesta") else f"«{lab}»"
                parts.append(f"{names[pid]} {'eligió ' if not parts else ''}{what}")
            text = ", ".join(parts[:-1]) + " y " + parts[-1]
            return {"branch": None, "label": "", "by": list(got), "waiting": waiting,
                    "disagree": text + ": decides tú.", "unconfirmed": unconfirmed}
        if got and not waiting:
            pk = next(iter(got.values()))
            return {"branch": pk["branch"], "label": pk["label"], "by": list(got), "waiting": [], "disagree": "",
                    "unconfirmed": unconfirmed}
        return {"branch": None, "label": "", "by": list(got), "waiting": waiting, "disagree": "",
                "unconfirmed": unconfirmed}

    # ------------------------------------------------------------------ lo que llega de Drive (D-20)
    def ingest(self, rid: str, pid: str, branch: str, file_id: str, comment_id: str, text: str,
               reply_id: str = "", at: str = "") -> dict | None:
        """Lo que escribió `pid` sobre la imagen de `branch`: a la bandeja, como propuesta. Nunca decide solo."""
        p = self.get(rid)
        x = self._person(p, pid)
        it = next((i for i in p["items"] if i["branch"] == branch), None)
        if it is None:
            return None
        return self.box.propose(ORIGIN, file_id, comment_id, text, reply_id=reply_id, link_id=rid,
                                title=f"{p['title']} · {it['label']}", author=x["name"], at=at,
                                version=it["state_sha"])

    def _source(self, p: dict, item: dict) -> tuple[str, str]:
        ref = (p.get("files") or {}).get(item["file_id"])
        if not ref:
            raise M.CollabError("No se sabe de qué alternativa es este comentario.")
        return ref["person"], ref["branch"]

    def confirm(self, rid: str, iid: str, action: str | None = None) -> dict:
        """Confirma lo que llegó: «Elegida» = la elección de esa persona (si elige; si solo opina, queda como
        nota), «Pide cambios» = su decisión sobre esa alternativa, «Nota» = nada más que leída."""
        from collab import inbox as IB
        p = self.get(rid)
        item = self.box.get(iid)
        if not item or item["link_id"] != rid:
            raise M.CollabError("Eso no es de esta propuesta.")
        act = action or item["suggestion"]
        pid, branch = self._source(p, item)
        x = self._person(p, pid)
        if act == IB.SELECT and x["chooses"]:
            d = self.choose(rid, pid, branch, transport="drive", verified=True, note=item["text"][:500])
        elif act in (IB.SELECT, IB.RETOUCH):
            it = next(i for i in p["items"] if i["branch"] == branch)
            dec = "changes" if act == IB.RETOUCH else "approved"
            if dec == "approved":               # quien opina no elige: su «me gusta» queda como comentario
                c = self.rv.comment(rid, pid, item["text"] or "(sin texto)", key=branch, source="drive",
                                    version=it["state_sha"])
                return self.box.confirm_external(iid, IB.NOTE, {"review_comment": (c or {}).get("id", "")})
            d = self.rv.decide(rid, branch, pid, dec, note=item["text"][:500], transport="drive", verified=True,
                               version=it["state_sha"])
        else:
            return self.box.confirm_external(iid, IB.NOTE, {})
        return self.box.confirm_external(iid, act, {"review_decision": d.get("id", "")})

    # ------------------------------------------------------------------ aplicar
    def apply_choice(self, rid: str, branch: str | None = None, by: str = OWNER) -> dict:
        """Marca la elegida en el historial: aprobada y con el hito «Elegida por el cliente». Solo si la rama sigue
        en el estado que se propuso; si no, {ok: False, why} y no se toca nada."""
        by = self.rv.who.by(by)                               # el hito y la aprobación, firmados por quien entró
        if not self.rv.who.is_owner(by):
            return {"ok": False, "why": "Solo quien lleva este trabajo marca la elegida."}
        p = self.get(rid)
        ch = self.chosen(rid)
        branch = branch or ch["branch"]
        if not branch:
            return {"ok": False, "why": ch["disagree"] or "Aún no hay una alternativa elegida."}
        it = next((i for i in p["items"] if i["branch"] == branch), None)
        if it is None:
            return {"ok": False, "why": "Esa alternativa no está en la propuesta."}
        try:
            b = self.hist.branch(branch)
        except Exception:  # noqa: BLE001 - la rama se borró
            return {"ok": False, "why": f"La rama de la {it['label']} ya no existe."}
        head = self.hist.action(b["head"]) if b["head"] is not None else None
        if head is None or head["state_sha"] != it["state_sha"]:
            return {"ok": False, "why": f"«{b['name']}» ha cambiado desde que se propuso: lo elegido es la imagen "
                                        "de entonces. No se ha marcado como aprobada; vuelve a proponerla."}
        if branch != ch["branch"]:
            self.choose(rid, OWNER, branch)
        self.hist.approve(p["fid"], b["head"], by=by, version_id=it["state_sha"])
        self.hist.add_milestone(p["fid"], CHOSEN_NAME, b["head"], origin=CHOSEN_TAG, by=by,
                                note=f"{p['title']} · {it['label']}")
        p["applied"] = {"branch": branch, "action": b["head"], "at": self.clock(), "by": by}
        p["status"] = "chosen"
        self.save(p)
        return {"ok": True, "branch": branch, "action": b["head"], "can_make_main": not b["is_main"]}

    # ------------------------------------------------------------------ retirar
    def withdraw(self, rid: str, by: str = OWNER) -> dict:
        """La propuesta deja de estar abierta: las ramas ya no cuentan como compartidas. Quitar el acceso en Drive
        es de `proposal_drive.unpublish` (antes de esto)."""
        p = self.get(rid)
        self.hist.unmark_shared(p["fid"], rid)
        try:
            if self.rv.state(rid) not in (RV.FINAL, RV.ARCHIVED, RV.REJECTED):
                self.rv.reject(rid, by=by, note="Propuesta retirada")
        except M.CollabError:
            pass
        p["status"] = "withdrawn"
        self.save(p)
        return p
