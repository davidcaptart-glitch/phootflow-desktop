"""Cifrar una carpeta de datos de una persona y la vuelta atrás (D-449, D-450; sin Qt). **Apagado**: solo lo usan las
pruebas (`storage.vault.ENABLED`); nunca sobre los datos reales. Las fotos no: eso es el segundo paso.

`encrypt_folder(carpeta, llave)` y `decrypt_folder(carpeta, llave)` hacen lo mismo en los dos sentidos:
1. **Copia comprobada antes de tocar nada.** Cada archivo se escribe convertido en `<carpeta>.cifrando`
   (`.descifrando` a la vuelta) y se comprueba: se descifra en memoria y se compara su huella con la del original.
   Las bases (`.db`, `.sqlite`) van con SQLCipher (`sqlcipher_export`, clave propia de cada base sacada de la llave)
   y se comprueban con `integrity_check` y el volcado entero.
2. **Cambio archivo a archivo.** El original pasa a `<carpeta>.antes` (o `.cifrada` a la vuelta), en el mismo disco,
   y el convertido ocupa su sitio. Nada se borra: lo de antes queda ahí hasta que la persona lo quite.
3. **Diario** (`diario.jsonl` en la carpeta de trabajo, con fsync por línea). Si se corta la luz a mitad, volver a
   llamar sigue donde iba: lo comprobado no se repite y un cambio a medias se termina.
4. **Disco lleno**: se mira antes (el doble de lo que hay que convertir, más margen). Si aun así se llena a mitad, se
   para con `NoSpace`; el original no se ha tocado y al volver a llamar sigue.

Lo del equipo y la propia llave no se cifran (`SKIP`): `llave.json`, `intentos.json`, modelos, licencia, la carpeta
de las otras personas. `cifrado.json` en la carpeta dice que va cifrada, con una huella HMAC por archivo (nunca el
SHA-256 del contenido en claro: dejaría comprobar si un archivo es uno conocido).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import time

from storage import home as H
from storage import vault as V

MARK = "cifrado.json"
JOURNAL = "diario.jsonl"
DB_EXT = (".db", ".sqlite")
SIDE = ("-wal", "-shm", "-journal")
SKIP = {V.KEYFILE, V.TRIES, MARK} | set(H.MACHINE)
MARGIN = 64 * 1024 * 1024
SUFFIX = {"encrypt": (".cifrando", ".antes"), "decrypt": (".descifrando", ".cifrada")}


class ConvertError(Exception):
    pass


class NoSpace(ConvertError):
    def __init__(self, need: int, free: int):
        super().__init__(f"No hay sitio: hacen falta {need // 2**20} MB y quedan {free // 2**20} MB. No se ha tocado nada.")
        self.need, self.free = need, free


class Mismatch(ConvertError):
    """La copia convertida no es igual que el original: no se ha cambiado nada."""


# ------------------------------------------------------------------ qué se convierte
def is_encrypted(folder: str) -> bool:
    return os.path.isfile(os.path.join(folder, MARK))


def plan(folder: str) -> list[str]:
    """Las rutas relativas (con «/») que se convierten, en orden."""
    out = []
    for d, ds, fs in os.walk(folder):
        rel_d = os.path.relpath(d, folder)
        if rel_d == ".":
            ds[:] = [x for x in ds if x not in SKIP and not x.startswith(".")]
        ds.sort()
        for f in sorted(fs):
            rel = f if rel_d == "." else os.path.join(rel_d, f).replace(os.sep, "/")
            if rel in SKIP or f.endswith(SIDE) or f.endswith((".pfv-tmp", ".tmp")):
                continue
            out.append(rel)
    return out


def _is_db(rel: str) -> bool:
    return rel.lower().endswith(DB_EXT)


def _db_key(vault: V.Vault, rel: str) -> str:
    return "x'" + vault.subkey("sqlcipher|" + rel).hex() + "'"


def _mac(vault: V.Vault, data: bytes) -> str:
    return hmac.new(vault.subkey("manifest"), data, hashlib.sha256).hexdigest()


# ------------------------------------------------------------------ diario
class Journal:
    def __init__(self, path: str):
        self.path = path
        self.done: dict[str, dict] = {}
        self.switched: set[str] = set()
        self.state = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue                         # la última línea, a medias por el corte: no cuenta
                    if e.get("k") == "copied":
                        self.done[e["rel"]] = e
                    elif e.get("k") == "switched":
                        self.switched.add(e["rel"])
                    elif e.get("k") == "state":
                        self.state = e["v"]

    def add(self, **e) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        if e.get("k") == "copied":
            self.done[e["rel"]] = e
        elif e.get("k") == "switched":
            self.switched.add(e["rel"])
        elif e.get("k") == "state":
            self.state = e["v"]


# ------------------------------------------------------------------ convertir un archivo
def _sig(path: str) -> list:
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns]


def _plain_db_snapshot(src: str, tmp: str) -> None:
    """Una copia coherente de la base en claro (con lo del WAL dentro), sin tocar la de verdad."""
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        b = sqlite3.connect(tmp)
        try:
            a.backup(b)
        finally:
            b.close()
    finally:
        a.close()


def _dump_hash(conn) -> str:
    """Huella de todo lo que hay en la base (esquema, filas y user_version); igual con sqlite3 y con SQLCipher."""
    h = hashlib.sha256()
    objs = conn.execute("select type, name, tbl_name, coalesce(sql, '') from sqlite_master "
                        "where name not like 'sqlite_%' order by type, name").fetchall()
    for typ, name, _tbl, sql in objs:
        h.update(repr((typ, name, sql)).encode("utf-8"))
        if typ != "table" or sql.upper().startswith("CREATE VIRTUAL"):
            continue
        q = '"' + name.replace('"', '""') + '"'
        cols = len(conn.execute(f"select * from {q} limit 0").description or ())
        order = ", ".join(str(i + 1) for i in range(cols)) or "1"
        for row in conn.execute(f"select * from {q} order by {order}"):
            h.update(repr(row).encode("utf-8"))
    uv = conn.execute("pragma user_version").fetchone()[0]
    h.update(f"uv={uv}".encode())
    return h.hexdigest()


def _cipher():
    from sqlcipher3 import dbapi2 as SC        # opcional (requirements); sin ella, las bases no se convierten
    return SC


def _open_cipher(path: str, key: str):
    SC = _cipher()
    c = SC.connect(path)
    c.execute("pragma cipher_log_level = NONE")     # nada en stderr con una clave equivocada
    c.execute("pragma key = \"%s\"" % key)
    return c


def _export(SC, src: str, dst: str, src_key: str | None, dst_key: str) -> None:
    c = SC.connect(src)
    try:
        c.execute("pragma cipher_log_level = NONE")
        if src_key:
            c.execute("pragma key = \"%s\"" % src_key)
        c.execute("ATTACH DATABASE ? AS dst KEY ?", (dst, dst_key))
        c.execute("SELECT sqlcipher_export('dst')")
        uv = c.execute("pragma user_version").fetchone()[0]
        c.execute(f"pragma dst.user_version = {int(uv)}")
        c.execute("DETACH DATABASE dst")
    finally:
        c.close()


def _convert_db(vault, rel, src, dst, mode) -> str:
    """Escribe `dst` convertida y la comprueba. Devuelve la huella del contenido (HMAC del volcado)."""
    SC = _cipher()
    key = _db_key(vault, rel)
    tmp = dst + ".tmp"
    for p in (dst, tmp):
        if os.path.exists(p):
            os.remove(p)
    if mode == "encrypt":
        snap = dst + ".claro.tmp"
        _plain_db_snapshot(src, snap)
        try:
            ref = sqlite3.connect(snap)
            try:
                want = _dump_hash(ref)
            finally:
                ref.close()
            _export(SC, snap, tmp, None, key)
        finally:
            _remove(snap)
        c = _open_cipher(tmp, key)
    else:
        e = _open_cipher(src, key)
        try:
            want = _dump_hash(e)
        finally:
            e.close()
        _export(SC, src, tmp, key, "")
        c = sqlite3.connect(tmp)
    try:
        ok = c.execute("pragma integrity_check").fetchone()[0] == "ok" and _dump_hash(c) == want
    finally:
        c.close()
    if not ok:
        _remove(tmp)
        raise Mismatch(f"La base {rel} no ha quedado igual: no se ha cambiado nada")
    _fsync(tmp)
    os.replace(tmp, dst)
    return _mac(vault, want.encode())


def _convert_file(vault, rel, src, dst, mode) -> str:
    with open(src, "rb") as f:
        data = f.read()
    if mode == "encrypt":
        plain = data
        out = vault.encrypt_bytes(plain)
        back = vault.decrypt_bytes(out)
    else:
        plain = vault.decrypt_bytes(data)          # Damaged si el cifrado está mal: no se cambia nada
        out = plain
        back = plain
    if hashlib.sha256(back).digest() != hashlib.sha256(plain).digest():
        raise Mismatch(f"{rel} no ha quedado igual: no se ha cambiado nada")
    tmp = dst + ".tmp"
    with open(tmp, "wb") as g:
        g.write(out)
        g.flush()
        os.fsync(g.fileno())
    with open(tmp, "rb") as g:                     # lo que quedó en el disco, otra vez
        disk = g.read()
    if mode == "encrypt":
        ok = vault.decrypt_bytes(disk) == plain
    else:
        ok = disk == plain
    if not ok:
        _remove(tmp)
        raise Mismatch(f"{rel} no se ha escrito bien en el disco: no se ha cambiado nada")
    os.replace(tmp, dst)
    return _mac(vault, plain)


def _fsync(path: str) -> None:
    with open(path, "rb+") as f:
        os.fsync(f.fileno())


def _remove(p: str) -> None:
    try:
        os.remove(p)
    except OSError:
        pass


# ------------------------------------------------------------------ la conversión entera
def encrypt_folder(folder: str, vault: V.Vault, progress=None) -> dict:
    """Cifra `folder` (los datos de una persona). Devuelve un resumen. Volver a llamar tras un corte sigue."""
    if is_encrypted(folder) and not os.path.isdir(folder + SUFFIX["encrypt"][0]):
        return {"done": True, "files": 0, "already": True}
    return _run(folder, vault, "encrypt", progress)


def decrypt_folder(folder: str, vault: V.Vault, progress=None) -> dict:
    """La vuelta atrás completa: deja `folder` en claro; lo cifrado queda en `<carpeta>.cifrada`."""
    if not is_encrypted(folder) and not os.path.isdir(folder + SUFFIX["decrypt"][0]):
        return {"done": True, "files": 0, "already": True}
    return _run(folder, vault, "decrypt", progress)


def _run(folder: str, vault: V.Vault, mode: str, progress) -> dict:
    vault._need()
    folder = os.path.abspath(folder)
    work, keep = (folder + s for s in SUFFIX[mode])
    j = Journal(os.path.join(work, JOURNAL))
    t0 = time.perf_counter()
    if j.state != "switching":
        items = plan(folder)
        if mode == "decrypt":
            manifest = _read_mark(folder)
            items = [r for r in items if r in manifest]
        todo = [r for r in items if not _still_done(j, folder, work, r)]
        need = sum(os.path.getsize(os.path.join(folder, *r.split("/"))) for r in todo) * 2 + MARGIN
        os.makedirs(work, exist_ok=True)
        free = shutil.disk_usage(work).free
        if free < need:
            raise NoSpace(need, free)
        if not j.state:
            j.add(k="state", v="copying", mode=mode, files=len(items))
        for n, rel in enumerate(todo):
            src = os.path.join(folder, *rel.split("/"))
            dst = os.path.join(work, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                mac = (_convert_db if _is_db(rel) else _convert_file)(vault, rel, src, dst, mode)
            except OSError as e:
                if getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) in (39, 112):
                    _remove(dst + ".tmp")
                    raise NoSpace(need, shutil.disk_usage(work).free) from None
                raise
            j.add(k="copied", rel=rel, sig=_sig(src), mac=mac)
            if progress:
                progress("copy", n + 1, len(todo))
        if mode == "decrypt":
            manifest = _read_mark(folder)
            for rel in items:
                if j.done[rel]["mac"] != manifest[rel]:
                    raise Mismatch(f"{rel} no es lo que se cifró: no se ha cambiado nada")
        j.add(k="state", v="switching")
    # cambio archivo a archivo: original a «keep», convertido a su sitio
    items = [r for r in j.done if os.path.exists(os.path.join(work, *r.split("/"))) or r in j.switched]
    for n, rel in enumerate(sorted(items)):
        if rel in j.switched:
            continue
        src = os.path.join(folder, *rel.split("/"))
        new = os.path.join(work, *rel.split("/"))
        old = os.path.join(keep, *rel.split("/"))
        os.makedirs(os.path.dirname(old), exist_ok=True)
        if os.path.exists(src) and not os.path.exists(old):
            os.replace(src, old)
        for side in SIDE:                                # lo que acompaña a una base en claro, con ella
            if _is_db(rel) and os.path.exists(src + side):
                os.replace(src + side, old + side)
        if os.path.exists(new):
            os.replace(new, src)
        j.add(k="switched", rel=rel)
        if progress:
            progress("switch", n + 1, len(items))
    if mode == "encrypt":
        _write_mark(folder, {r: j.done[r]["mac"] for r in j.done}, vault)
    else:
        mk = os.path.join(folder, MARK)
        if os.path.exists(mk):
            os.makedirs(keep, exist_ok=True)
            os.replace(mk, os.path.join(keep, MARK))
    shutil.rmtree(work, ignore_errors=True)
    return {"done": True, "files": len(j.done), "seconds": round(time.perf_counter() - t0, 3), "kept": keep}


def _still_done(j: Journal, folder: str, work: str, rel: str) -> bool:
    e = j.done.get(rel)
    if not e:
        return False
    src = os.path.join(folder, *rel.split("/"))
    return os.path.exists(os.path.join(work, *rel.split("/"))) and os.path.exists(src) and _sig(src) == e["sig"]


def _write_mark(folder: str, macs: dict, vault: V.Vault) -> None:
    p = os.path.join(folder, MARK)
    d = {"kind": "phootflow-encrypted", "v": 1, "person": vault.person, "files": macs}
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def _read_mark(folder: str) -> dict:
    try:
        with open(os.path.join(folder, MARK), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("files") or {}
    except (OSError, ValueError):
        raise ConvertError("No se sabe qué se cifró en esta carpeta") from None


def verify(folder: str, vault: V.Vault) -> list[str]:
    """Lo que no se puede abrir de una carpeta cifrada (vacío = todo bien). Solo lee."""
    bad = []
    for rel, mac in _read_mark(folder).items():
        p = os.path.join(folder, *rel.split("/"))
        try:
            if _is_db(rel):
                c = _open_cipher(p, _db_key(vault, rel))
                try:
                    got = _mac(vault, _dump_hash(c).encode())
                finally:
                    c.close()
            else:
                with open(p, "rb") as f:
                    got = _mac(vault, vault.decrypt_bytes(f.read()))
            if got != mac:
                bad.append(rel)
        except Exception:  # noqa: BLE001 - lo que sea: no se abre
            bad.append(rel)
    return bad
