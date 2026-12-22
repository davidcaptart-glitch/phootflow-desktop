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
- **Quién sale**: un «no» confirmado (`Catalog.privacy` con su `lineage`) **bloquea** (`Blocked`); no saber quién
  sale solo **avisa** antes de enviar (`warnings`): aquí el fotógrafo elige a mano qué y a quién.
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
    def check(self, sources=()) -> dict:
        """{blocked: [motivos], warnings: [avisos]} de los archivos que enseñan las alternativas (`sources`: la foto
        de Studio, lo que se colocó en un diseño). Un «no» confirmado bloquea; no saber quién sale solo avisa."""
        blocked, warns = [], []
        if not sources:
            return {"blocked": [], "warnings": []}
        if self.cat is None:
            return {"blocked": [], "warnings": ["No se ha podido comprobar quién sale: LIBRARY no está disponible."]}
        from entity_hub.hub import Hub
        hub = Hub(self.cat, self.cfg)
        for src in sources:
            a = self.cat.by_path(src)
            name = os.path.basename(src)
            if not a:
                warns.append(f"«{name}» no está en LIBRARY: no se sabe quién sale.")
                continue
            pv = self.cat.privacy(a["id"])
            if pv["blocked"]:
                blocked += [f"«{name}»: {r}" for r in pv["reasons"]]
            elif hub.unconfirmed_people(a):
                warns.append(f"En «{name}» sale gente sin confirmar quién es: revísalo antes de enviar.")
        return {"blocked": blocked, "warnings": warns}

    # ------------------------------------------------------------------ crear
    def create(self, fid: str, branch_ids, people, labels: dict | None = None, title: str = "",
               sources=(), message: str = "", by: str = OWNER) -> dict:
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
        chk = self.check(sources)
        if chk["blocked"]:
            raise Blocked("No se puede enseñar: " + " ".join(chk["blocked"]))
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
        if x is None and pid != OWNER:
            raise M.CollabError(f"{pid} no está en esta propuesta.")
        return x or {"id": OWNER, "name": OWNER, "chooses": True}

    def choose(self, rid: str, pid: str, branch: str, transport: str = "manual", verified: bool | None = None,
               note: str = "", now: float | None = None) -> dict:
        """`pid` elige `branch` (sobre la imagen que se le enseñó). Su elección anterior en esta propuesta deja de
        contar. Quien solo opina no elige (se le apunta como comentario)."""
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
        """{branch | None, label, by: [...], waiting: [nombres], disagree: frase | ""}. Lo que eliges tú manda; si
        no, solo hay elegida cuando todos los que eligen coinciden."""
        p = self.get(rid)
        picks = self.picks(rid)
        names = {x["id"]: x["name"] for x in p["people"]}
        if OWNER in picks:
            pk = picks[OWNER]
            return {"branch": pk["branch"], "label": pk["label"], "by": [OWNER], "waiting": [], "disagree": ""}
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
                    "disagree": text + ": decides tú."}
        if got and not waiting:
            pk = next(iter(got.values()))
            return {"branch": pk["branch"], "label": pk["label"], "by": list(got), "waiting": [], "disagree": ""}
        return {"branch": None, "label": "", "by": list(got), "waiting": waiting, "disagree": ""}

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
