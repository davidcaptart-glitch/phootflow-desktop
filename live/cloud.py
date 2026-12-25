"""«Con tu nube»: las fotos del directo para los invitados en el Google Drive del fotógrafo (sin Qt; D-395, D-400, lámina
«Invitados por la wifi»). PhootFlow no aloja nada.

    c = Cloud(cfg, sesion); c.open("Boda de Marta y Luis", studio="…"); c.start(); c.link(); c.state(); c.stop()

- **Una carpeta por evento**, `PhootFlow/Invitados/<evento>`, con «cualquiera con el enlace puede ver». Solo toca lo que crea
  (`drive.file`, D-334). El enlace consta en «Enlaces compartidos» (`collab.transport.drive.Links`, origen «live»).
- **Qué sale**: las que conservas o solo las favoritas (`session.wall`); nunca lo que no has mirado, lo descartado ni lo quitado de la
  pantalla del evento o de los invitados. **Quién sale**: la regla común (`guests.allowed`) antes de cada tanda.
- **Qué sube**: una copia de `px` píxeles sin metadatos, con tu marca pequeña si quieres. El original no sale nunca.
- **Preset** (`look`): sustituye al de la sesión, no se pone encima. Sin elegir («»), la copia es el JPG de «Directo» tal cual, que ya lleva
  el suyo; con otro, la foto se vuelve a revelar desde el original con ese look **en lugar** del de la sesión. Las que ya tienen un look
  propio o un retoque de Studio o Edits salen como las dejaste.
- **Quitar una foto**: la papelera de Drive no quita el acceso a quien tiene el enlace. Se saca de la carpeta compartida a una privada, se
  comprueba que ya no la ve nadie más y solo entonces va a la papelera. Hasta comprobarlo consta en `state()["stuck"]`.
- **Sin internet** o sin sitio, lo nuevo espera y sigue solo. Cada foto consta en `directo.json` antes de subir: un corte no la repite.
- **Caducidad**: la aplica PhootFlow al abrirse (`Links.enforce_expiry`) o aquí si está abierto. Quitar el acceso no borra las fotos.
"""
from __future__ import annotations

import copy
import dataclasses
import http.client
import os
import re
import shutil
import threading
import time

import drive as gdrive

from . import guests as G

KEPT, FAV = G.KEPT, G.FAV
CLEAN, CORNER = G.CLEAN, G.CORNER
ORIGIN, KIND = "live", "gallery"
S, P = "cloud", "cloud_photos"                              # secciones de directo.json
FOLDERS = ("PhootFlow", "Invitados")
TAG = "pfLive"
PX, SMALL = 2048, 1600
EACH = {PX: 900_000, SMALL: 560_000}                        # lo que suele ocupar una copia, hasta saberlo por las subidas
EXPECT = 1000                                               # fotos con las que se calcula si caben
RESERVE = 50_000_000                                        # con el Drive lleno del todo deja de entrar el correo de Gmail
DAYS, DAY = 30, 86400
BATCH, CHECK_EVERY, QUOTA_EVERY = 8, 60.0, 60.0


class Trouble(RuntimeError):
    """auth = hay que volver a conectar; folder = la carpeta ya no está; preset = ya no se encuentra; shared = se quitó el acceso y sigue
    abierto; drive = otra cosa de Drive."""

    def __init__(self, code: str, text: str = ""):
        super().__init__(text or code)
        self.code = code


class Offline(Trouble):
    pass


class Full(Trouble):
    pass


def trouble(e: Exception) -> Trouble:
    """Qué ha pasado, para decirlo claro y saber si se reintenta."""
    if isinstance(e, Trouble):
        return e
    if isinstance(e, gdrive.DriveError):
        text, code = str(e), e.code
        if code is None:                                    # al renovar el permiso
            m = re.search(r"autorización \((\d+)\)", text)
            return Offline("busy", text) if m and (int(m[1]) >= 500 or m[1] == "429") else Trouble("auth", text)
        if code == 401:
            return Trouble("auth", text)
        if "storageQuota" in text or code == 507:
            return Full("full", text)
        if code >= 500 or code == 429 or "ateLimit" in text:
            return Offline("busy", text)
        return Trouble("folder" if code == 404 else "drive", text)
    if isinstance(e, (OSError, TimeoutError, ValueError, http.client.HTTPException)):
        return Offline("offline", str(e))                   # sin red, o un portal de wifi que contesta con su página
    return Trouble("drive", str(e))


def connected(cfg: str) -> bool:
    return gdrive.Drive(cfg).connected()


def room(quota: dict, need: float) -> dict:
    """{limit, used, free, need, missing, fits}; sin límite, `free` = None."""
    limit, used = int(quota.get("limit") or 0), int(quota.get("usage") or 0)
    free = max(0, limit - used) if limit else None
    missing = 0 if free is None else max(0, int(need) - max(0, free - RESERVE))
    return {"limit": limit, "used": used, "free": free, "need": int(need), "missing": missing, "fits": not missing}


class Cloud:
    def __init__(self, cfg: str, session, drive=None, on_change=None):
        """`drive` = lo que hace de `drive.Drive` (las pruebas dan uno simulado)."""
        self.cfg, self.s, self.on_change = cfg, session, on_change
        self._given, self._made = drive, None
        self.tmp = os.path.join(session.wd, "nube")         # copias mientras suben; no queda ninguna
        self.offline, self.error, self.detail = False, "", ""
        self.full = False
        self.unread: list[str] = []
        self.blocked: dict[str, str] = {}
        self.stuck: dict[str, str] = {}                     # foto -> por qué no se ha podido quitar aún
        self.failed: dict[str, tuple] = {}                  # foto -> (versión, motivo): no se puede preparar
        self.uploading = ""
        self._quota: dict | None = None
        self._asked = self._checked = -1e9
        self._lk = threading.RLock()
        self._go = threading.Lock()
        self._stop, self._poke = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        if self.is_open():
            self._presets()

    # -------------------------------------------------------------- lo guardado
    def _get(self, k, default=None):
        return self.s.store.get(S, k, default) if self.s.store else default

    def _put(self, **kw) -> None:
        with self._lk:
            for k, v in kw.items():
                self.s.store.put(S, k, v)
            self._flush()

    def _row(self, k: str, row: dict | None) -> None:
        with self._lk:
            self.s.store.put(P, k, row)
            self._flush()

    def _flush(self) -> None:
        try:
            self.s.store.flush()
        except OSError:
            pass

    def is_open(self) -> bool:
        return bool(self._get("opened")) and not self._get("closed")

    def _drive(self):
        if self._given is not None:
            return self._given
        if self._made is None:
            self._made = gdrive.Drive(self.cfg)
        if not self._made.connected():
            raise Trouble("auth", "Google Drive no está conectado")
        return self._made

    def _ref(self) -> str:
        return os.path.normcase(os.path.abspath(self.s.out))

    def _links(self):
        from collab.transport import drive as LD
        return LD.Links.for_cfg(self.cfg)

    def _presets(self) -> None:
        import event_presets as EP
        EP.attach(self.s.wd)

    # -------------------------------------------------------------- lo que decide el fotógrafo
    def open(self, title: str, studio: str = "", until: float = 0, days: int = DAYS, which: str = KEPT, look: str = "",
             mark: str = CORNER, px: int = PX) -> None:
        """Abre (sin red, en cuanto la haya). `look` = «» para dejarlas como salen de la sesión."""
        title = str(title or "").strip()[:100]
        if not title or (mark != CLEAN and not str(studio or "").strip()):
            raise Trouble("event")
        if self.is_open():
            raise Trouble("already_open")
        with self._lk:
            for sec in (S, P):
                for k in list(self.s.store.section(sec)):
                    self.s.store.put(sec, k, None)
        self.stuck, self.failed, self.blocked, self.full, self.error = {}, {}, {}, False, ""
        now = time.time()
        self._put(opened=now, title=title, studio=str(studio or "").strip()[:80], until=self._limit(until or now + days * DAY),
                  which=which if which in (KEPT, FAV) else KEPT, look=self._keep(look), mark=mark, px=px if px in EACH else PX)
        self.poke()

    @staticmethod
    def _limit(until: float) -> float:
        now = time.time()
        return min(max(float(until), now + 60), now + 366 * DAY)

    def _keep(self, look: str) -> str:
        """El preset elegido, con su copia en la sesión: sale igual aunque luego se cambie o se borre."""
        import event_presets as EP
        if EP.is_preset(look):
            if EP.spec_of(look) is None:
                raise Trouble("preset")
            EP.remember(self.s.wd, [look])
        return look or ""

    def configure(self, **kw) -> None:
        """which, look, mark, studio, px. Cambiar el preset o la marca vuelve a subir las copias; `px`, solo vale para las nuevas."""
        out = {k: kw[k] for k in ("mark", "studio") if k in kw}
        if kw.get("which") in (KEPT, FAV):
            out["which"] = kw["which"]
        if "look" in kw:
            out["look"] = self._keep(kw["look"])
        if kw.get("px") in EACH:
            out["px"] = kw["px"]
        if out.get("mark", self._get("mark")) != CLEAN and not str(out.get("studio", self._get("studio")) or "").strip():
            raise Trouble("event")
        self.failed, self.full = {}, False
        self._put(**out)
        self.poke()

    def smaller(self) -> None:
        """«Subirlas más pequeñas»: las que faltan; las ya subidas se quedan como están."""
        self.configure(px=SMALL)

    def pause(self, on: bool = True) -> None:
        """Deja de subir. Lo que haya que quitar se sigue quitando."""
        self._put(paused=True if on else None)
        self.poke()

    def set_until(self, until: float) -> None:
        until = self._limit(until)
        rec = self._rec()
        if rec and rec["revoked_at"] is None:
            ln = self._links()
            try:
                ln.extend(rec["id"], until)
            finally:
                ln.close()
        self._put(until=until)
        self.poke()

    def extend(self, days: int = DAYS) -> None:
        self.set_until(max(self._get("until") or 0, time.time()) + days * DAY)

    def hide(self, keys, on: bool = True) -> None:
        """Que no salga para los invitados, aunque la conserves (vale también para la wifi y la galería con servidor)."""
        with self._lk:
            for k in keys:
                self.s.store.put("guest_off", k, True if on else None)
            self._flush()
        self.poke()

    def close(self) -> None:
        """«Quitar el acceso»: sin red queda pendiente y se reintenta, también al abrir PhootFlow otro día."""
        if not self.is_open():
            return
        self._put(closing=True)
        rec = self._rec()
        if rec and rec["revoked_at"] is None:
            ln = self._links()
            try:
                ln.mark_pending(rec["id"], "manual")
            finally:
                ln.close()
        self.poke()

    def link(self) -> str:
        """La dirección para el QR; «» mientras no esté compartida."""
        return self._get("url", "") if self.is_open() and not self._get("closing") else ""

    def retry(self) -> None:
        """Vuelve a mirar el sitio y la conexión ahora (tras hacer hueco o volver a conectar)."""
        self._made, self._quota, self._asked, self.full = None, None, -1e9, False
        self.poke()

    # -------------------------------------------------------------- el sitio
    def each(self) -> int:
        """Lo que ocupa una copia: la media de las subidas a este tamaño, o lo habitual."""
        px = self._get("px", PX)
        sizes = [r["size"] for r in list(self._rows().values()) if r.get("size") and r.get("px") == px]
        return round(sum(sizes) / len(sizes)) if len(sizes) >= 10 else EACH[px]

    def space(self, px: int = PX, photos: int = 0) -> dict:
        """Con red: si caben las copias de un evento. La ventana lo llama en un hilo."""
        n = photos or max(EXPECT, len(self.s.photos))
        try:
            return dict(room(self._drive().quota(), n * EACH[px]), photos=n, each=EACH[px])
        except Exception as e:  # noqa: BLE001
            raise trouble(e) from None

    # -------------------------------------------------------------- qué debería verse
    def _rows(self) -> dict:
        with self._lk:
            return dict(self.s.store.section(P)) if self.s.store else {}

    def wanted(self) -> dict[str, dict]:
        """{foto: {path, name, version, sources, again}}, sin mirar aún quién sale. `again` = hay que revelarla con el preset."""
        st, which = self.s.store, self._get("which", KEPT)
        off, gone = st.section("guest_off"), set(st.get(G.S, "gone", []) or [])
        out = {}
        for r in self.s.wall("fav" if which == FAV else "kept"):
            k = r["key"]
            ph = self.s.photos.get(k)
            if ph is None or k in off or k in gone:
                continue
            again = self._again(ph)
            v = f"{r['version']}|{self._get('look') if again else ''}|{self._get('mark')}|{self._get('studio')}"
            out[k] = {"path": r["path"], "name": r["name"], "version": v, "again": again, "sources": [ph.path, *ph.extras]}
        return out

    def _again(self, ph) -> bool:
        from . import develop as D
        look = self._get("look", "")
        return bool(look) and not ph.look and look != (self.s.st.look or "Natural") and not D.retouched(self.s.folder, ph.path)

    def _allowed(self, want: dict) -> dict:
        ok, no, self.unread = G.allowed(self.cfg, want)
        for k in want:
            self.blocked.pop(k, None)
        self.blocked.update(no)
        return ok

    # -------------------------------------------------------------- una pasada
    def sync(self) -> bool:
        """Deja la carpeta como debe estar. True si ha hecho algo. Se puede cortar en cualquier punto: la siguiente lo acaba."""
        with self._go:
            if not self.is_open():
                return False
            was, did = self._mood(), False
            try:
                did = self._sync()
                self.offline, self.error, self.detail = False, "", ""
            except Exception as e:  # noqa: BLE001 - se dice y se reintenta
                t = trouble(e)
                self.offline, self.detail = isinstance(t, Offline), str(t)
                self.error = "" if isinstance(t, (Offline, Full)) else t.code
                self.full = self.full or isinstance(t, Full)
            finally:
                self.uploading = ""
                shutil.rmtree(self.tmp, ignore_errors=True)
            if did or was != self._mood():
                self._tell()
            return did

    def _mood(self) -> tuple:
        return self.offline, self.error, self.full, dict(self.stuck), dict(self.blocked), list(self.unread), self.is_open()

    def _rec(self) -> dict | None:
        if not self._get("lid"):
            return None
        ln = self._links()
        try:
            return ln.get(self._get("lid"))
        finally:
            ln.close()

    def _sync(self) -> bool:
        from collab.transport import drive as LD
        rec = self._rec()
        if rec:                                             # también se puede quitar o alargar desde «Enlaces compartidos»
            if rec["revoked_at"] is not None:
                self._put(closed=rec["revoked_at"], why=rec["revoked_why"], closing=None)
                return True
            if rec["expires"] != self._get("until"):        # None = sin caducidad, puesto allí
                self._put(until=rec["expires"])
            if (rec["revoked_why"] or "").startswith(LD.PENDING):
                self._put(closing=True)
        expired = bool(self._get("until")) and self._get("until") <= time.time()
        if self._get("closing") or expired:
            self._end("manual" if self._get("closing") else "caducado")
            return True
        d = self._drive()
        did = False
        want, have = self.wanted(), self._rows()
        new = [k for k, w in want.items() if (have.get(k) or {}).get("version") != w["version"]]
        now = time.monotonic()
        fresh = now - self._checked > CHECK_EVERY
        if fresh:
            if self._get("url") and gone(d, self._get("folder")):
                raise Trouble("folder", "La carpeta ya no está en tu Drive.")
            self._allowed({k: w for k, w in want.items() if k in have})     # un «no» que ha llegado después
            self._checked = now
        out = [k for k in have if k not in want or k in self.blocked or have[k].get("leaving")]
        if out:                                             # primero se quita, después se añade
            did = self._withdraw(d, out)
        for k in set(self.blocked) - set(want):
            self.blocked.pop(k)
        if self._get("paused"):
            return did
        if not self._get("url"):
            self._share(d)
            did = True
            self._tell()
        new = [k for k in new if self.failed.get(k, ("",))[0] != want[k]["version"] and (fresh or k not in self.blocked)]
        self.full = self.full and bool(new)
        for i in range(0, len(new), BATCH):
            ok = self._allowed({k: want[k] for k in new[i:i + BATCH]})
            if self.unread:
                break
            for k in ok:
                if self._stop.is_set() or self._get("paused") or self._get("closing"):
                    return did
                if self._send(d, k, ok[k]):
                    did = True
                    self._tell()
        return did

    # -------------------------------------------------------------- la carpeta y su enlace
    def _share(self, d) -> None:
        parent = "root"
        for name in FOLDERS:
            parent = d.ensure_folder(name, parent)
        folder = self._get("folder", "")
        if not folder:
            base = re.sub(r'[\\/:*?"<>|\s]+', " ", self._get("title")).strip() or "Evento"
            name, n = base, 2
            while True:                                     # nunca mezclar con la de otro evento que se llame igual
                there = d.children(parent, name)
                if not there or (not d.children(there[0]["id"]) and not self._foreign(d, there[0]["id"])):
                    break                                   # vacía y sin compartir: es la nuestra, que se cortó
                name, n = f"{base} ({n})", n + 1
            folder = d.ensure_folder(name, parent)
            self._put(folder=folder)
        ln = self._links()
        try:                                                # apuntado antes de compartir: si se corta aquí, caduca igual
            rec = ln.record(ORIGIN, self._ref(), KIND, self._get("title"), folder, "", "reader", self._get("mark"))
            ln.extend(rec["id"], self._get("until"))
            if rec["id"] != self._get("lid"):               # los archivos de una carpeta anterior, ya cerrada, no son de este enlace
                from collab.transport import drive_inbox as DI
                DI._ready(ln.st)
                with ln.st.tx() as db:
                    db.execute("delete from drive_file where link_id = ?", (rec["id"],))
            self._put(lid=rec["id"])
            url = d.share_link(folder, "reader")
            ln.record(ORIGIN, self._ref(), KIND, self._get("title"), folder, url, "reader", self._get("mark"))
        finally:
            ln.close()
        self._put(url=url)

    @staticmethod
    def _foreign(d, fid: str) -> list:
        from collab.transport import drive_people as DP
        return DP.foreign_on(d, fid)

    def _end(self, why: str) -> None:
        """Quita el acceso y comprueba que se ha quitado. Las fotos se quedan en el Drive del fotógrafo."""
        rec = self._rec()
        if rec:
            d = self._drive()
            ln = self._links()
            try:
                if gone(d, rec["folder_id"]):
                    ln.mark_revoked(rec["id"], why)
                else:
                    d.unshare(rec["folder_id"])
                    left = [p for p in self._foreign(d, rec["folder_id"]) if p["type"] == "anyone"]
                    if left:                                # lo hereda de una carpeta de encima que se compartió a mano
                        ln.mark_pending(rec["id"], why + ": sigue abierta para quien tenga el enlace")
                        raise Trouble("shared")
                    ln.mark_revoked(rec["id"], why)
            except Trouble:
                raise
            except Exception as e:  # noqa: BLE001
                ln.mark_pending(rec["id"], f"{why}: {e}")
                raise
            finally:
                ln.close()
        self._put(closed=time.time(), why=why, closing=None)

    # -------------------------------------------------------------- quitar
    def _withdraw(self, d, keys: list[str]) -> bool:
        did, box = False, None
        for k in keys:
            row = self._rows().get(k) or {}
            fid = row.get("id")
            if not fid and row.get("try") and self._get("folder"):          # se cortó al subirla: puede estar allí
                fid = next(iter(d.find_tagged(self._get("folder"), TAG, k)), "")
            if fid:
                if not row.get("leaving"):
                    self._row(k, dict(row, id=fid, leaving=True))
                if box is None:
                    box = self._box(d)
                try:
                    take_out(d, fid, self._get("folder"), box)
                except Exception as e:  # noqa: BLE001
                    t = trouble(e)
                    self.stuck[k] = str(t)
                    if isinstance(t, Offline) or t.code == "auth":
                        raise t from None
                    continue                                # las demás se intentan igual
                ln = self._links()
                try:
                    from collab.transport import drive_inbox as DI
                    DI._ready(ln.st)
                    with ln.st.tx() as db:
                        db.execute("delete from drive_file where file_id = ?", (fid,))
                finally:
                    ln.close()
            self.stuck.pop(k, None)
            self._row(k, None)
            did = True
        return did

    def _box(self, d) -> str:
        from collab.transport import module_share as MS
        box = d.ensure_folder(MS.RETIRED, "root")
        if self._foreign(d, box):
            raise Trouble("box", f"La carpeta «{MS.RETIRED}» está compartida: lo que se quita seguiría a la vista. Quita ese acceso en Drive.")
        return box

    # -------------------------------------------------------------- subir
    def _send(self, d, k: str, w: dict) -> bool:
        self.uploading = k
        self._tell()
        self._fits(d, self.each())                          # antes de preparar nada
        try:
            path = self._copy(k, w)
        except FileNotFoundError:
            return False                                    # la están revelando otra vez: a la próxima
        except Exception as e:  # noqa: BLE001 - esta no se puede; las demás siguen
            self.failed[k] = (w["version"], str(e))
            return False
        self.failed.pop(k, None)
        size = os.path.getsize(path)
        self._fits(d, size)
        now = self.wanted().get(k)                          # preparar tarda: puede haberse quitado mientras
        if not now or now["version"] != w["version"] or self._stop.is_set():
            return False
        row, folder = self._rows().get(k) or {}, self._get("folder")
        fid = row.get("id", "")
        if not fid and row.get("try"):
            fid = next(iter(d.find_tagged(folder, TAG, k)), "")
        if fid and gone(d, fid, folder):                    # la borraron a mano en Drive
            fid = ""
        if fid:
            d.update_content(fid, path)
        else:
            self._row(k, {"try": True})
            fid = d.upload_tagged(path, folder, {TAG: k}, name=w["name"] + ".jpg")
        self._row(k, {"id": fid, "version": w["version"], "size": size, "px": self._get("px"), "at": time.time()})
        if self._quota and self._quota.get("limit"):
            self._quota["usage"] = int(self._quota.get("usage") or 0) + size
        from collab.transport import drive_inbox as DI
        ln = self._links()
        try:                                                # así un «no» posterior se ve también en «Enlaces compartidos»
            DI.record_files(ln.st, self._get("lid"), [(fid, w["sources"][0])])
        finally:
            ln.close()
        return True

    def _fits(self, d, size: int) -> None:
        now = time.monotonic()
        if self._quota is None or now - self._asked > QUOTA_EVERY:
            self._quota, self._asked = dict(d.quota()), now
        r = room(self._quota, size)
        if not r["fits"]:
            raise Full("full")
        self.full = False

    def _copy(self, k: str, w: dict) -> str:
        from protection import profiles as PP
        from protection import renditions as R
        src = w["path"]
        if w["again"]:
            src = self._redevelop(k)
        px = self._get("px", PX)
        base = PP.get(self._get("mark", CLEAN), self.cfg)
        prof = dict(base, max_px=min(px, base.get("max_px") or px))
        try:
            return R.render(src, prof, self.tmp, f"{k}|{w['version']}", {"studio": self._get("studio", "")})["path"]
        except R.RenditionError:
            if not os.path.isfile(src):
                raise FileNotFoundError(src) from None
            raise

    def _redevelop(self, k: str) -> str:
        """La foto otra vez desde el original, con el preset de los invitados en lugar del de la sesión: nunca los dos."""
        import event_presets as EP
        from PIL import Image

        from . import develop as D
        look = self._get("look")
        if EP.is_preset(look) and EP.spec_of(look) is None:
            raise Trouble("preset", "El preset elegido ya no se encuentra.")
        with self.s._lk:
            ph, st = copy.copy(self.s.photos[k]), dataclasses.replace(self.s.st)
        ph.look = look
        img = D.develop(ph, st, self.s.folder, self._get("px", PX), f"{ph.path}#nube")
        os.makedirs(self.tmp, exist_ok=True)
        path = os.path.join(self.tmp, "revelada.png")
        Image.fromarray((img * 255 + .5).astype("uint8")).save(path, compress_level=1)
        return path

    # -------------------------------------------------------------- lo que se enseña
    def state(self) -> dict:
        """Sin red."""
        g = self._get
        rows = [r for r in self._rows().values() if r.get("id") and not r.get("leaving")]
        lst = self.listing() if self.is_open() else []
        wait = sum(r["state"] in ("queue", "up") for r in lst)
        q = room(self._quota, wait * self.each()) if self._quota else None
        return {"open": self.is_open(), "opened": g("opened"), "closed": g("closed"), "why": g("why", ""), "closing": bool(g("closing")), "paused": bool(g("paused")),
                "title": g("title", ""), "studio": g("studio", ""), "which": g("which", KEPT), "look": g("look", ""), "mark": g("mark", CORNER), "px": g("px", PX),
                "until": g("until"), "left": G.days_left(g("until")) if g("until") else None, "shared": bool(g("url")), "uploaded": len(rows),
                "bytes": sum(r.get("size", 0) for r in rows), "waiting": wait, "offline": self.offline, "error": self.error, "detail": self.detail,
                "full": self.full, "space": q, "unread": list(self.unread), "blocked": dict(self.blocked), "stuck": dict(self.stuck),
                "failed": {k: v[1] for k, v in self.failed.items()}}

    def listing(self) -> list[dict]:
        """Las que salen, van a salir o no pueden: `state` = out | up (subiendo) | queue | blocked | off | stuck | failed, en orden de toma."""
        if not self.s.store:
            return []
        have, want = self._rows(), self.wanted()
        off = self.s.store.section("guest_off")
        out = []
        for r in self.s.wall("fav" if self._get("which") == FAV else "kept"):
            k = r["key"]
            row, w = have.get(k) or {}, want.get(k)
            state = ("stuck" if k in self.stuck else "blocked" if k in self.blocked else "off" if k in off else "queue" if not w else
                     "out" if row.get("version") == w["version"] and not row.get("leaving") else "up" if k == self.uploading else
                     "failed" if self.failed.get(k, ("",))[0] == w["version"] else "queue")
            out.append({"key": k, "name": r["name"], "path": r["path"], "version": str(r["version"]), "state": state,
                        "why": self.stuck.get(k) or self.blocked.get(k) or (self.failed.get(k, ("", ""))[1] if state == "failed" else "")})
        return out

    def _tell(self) -> None:
        if self.on_change:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - la ventana no puede parar la subida
                pass

    # -------------------------------------------------------------- hilo
    def poke(self) -> None:
        self._poke.set()

    def start(self) -> None:
        """En el hilo principal: los detectores de caras no se pueden crear en otro."""
        if self._thread:
            return
        import engine as E
        E.prepare_detectors(1)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="directo-nube", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    def _loop(self) -> None:
        fails = 0
        while not self._stop.is_set():
            self._poke.clear()
            self.sync()
            fails = fails + 1 if self.offline or self.error or self.stuck or self.full or self.unread else 0
            self._poke.wait(min(60, 3 * 2 ** min(fails, 5)) if fails else 3)


def gone(d, fid: str, folder: str = "") -> bool:
    """¿Ya no está en Drive (o está en la papelera, o fuera de `folder`)?"""
    try:
        m = d.metadata(fid)
    except gdrive.DriveError as e:
        if e.code == 404:
            return True
        raise
    return bool(m.get("trashed")) or bool(folder and folder not in (m.get("parents") or []))


def take_out(d, fid: str, folder: str, box: str) -> None:
    """Saca un archivo de la carpeta compartida y comprueba en Drive que ya no lo ve nadie más; solo entonces, a la papelera. La papelera
    sola no quita el acceso. Se puede repetir si se cortó a medias."""
    from collab.transport import drive_people as DP
    try:
        parents = d.metadata(fid).get("parents") or []
        if folder in parents:
            d.move(fid, box, folder)
        if DP.foreign_on(d, fid):
            d.unshare(fid)                                  # un enlace propio de la foto, puesto a mano en Drive
        left = DP.foreign_on(d, fid)
        if left or folder in (d.metadata(fid).get("parents") or []):
            raise Trouble("visible", "Sigue a la vista en Drive" + (f": {DP.who(left)}" if left else ""))
        d.trash(fid)
    except gdrive.DriveError as e:
        if e.code != 404:                                   # 404 = ya no existe
            raise
