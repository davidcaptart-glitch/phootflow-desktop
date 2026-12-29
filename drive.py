"""Subida a Google Drive y enlace para compartir (API REST de Drive v3, sin dependencias)."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request

import net
import webbrowser
from storage import private as PV
from storage.secrets import SecretFile

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
# D-05 / D-334: solo lo que crea PhootFlow (o lo que el usuario abre con él). Ámbito no sensible: no pide la
# verificación de Google para «restringidos». Quien conectó antes sigue con el permiso completo hasta que vuelva a
# conectar (`wide_permission` lo dice; Ajustes avisa una vez).
SCOPE = "https://www.googleapis.com/auth/drive.file"
FULL_SCOPE = "https://www.googleapis.com/auth/drive"
NOT_VISIBLE = (403, 404)
CHUNK = 16 * 1024 * 1024
FOLDER_MIME = "application/vnd.google-apps.folder"


class DriveError(RuntimeError):
    def __init__(self, msg: str = "", code: int | None = None):
        super().__init__(msg)
        self.code = code          # el código HTTP de Drive, si lo hubo (404 = ya no existe)


def not_visible(err: Exception) -> bool:
    """¿Es un «no existe o no puedes verlo»? Con `drive.file` es lo que da algo que PhootFlow no creó."""
    return isinstance(err, DriveError) and getattr(err, "code", None) in NOT_VISIBLE


def folder_id_from(text: str) -> str:
    """Acepta el enlace de una carpeta de Drive o directamente su ID."""
    text = text.strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", text) or re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", text)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", text):
        return text
    raise DriveError("No reconozco esa carpeta de Drive: pega el enlace de la carpeta")


class Drive:
    def __init__(self, cfg_dir: str):
        self.cfg = cfg_dir
        os.makedirs(cfg_dir, exist_ok=True)
        self.client_path = os.path.join(cfg_dir, "client_secret.json")
        self.token_path = os.path.join(cfg_dir, "drive_token.json")   # antiguo, en claro: se migra al leerlo
        self.secret = SecretFile(os.path.join(cfg_dir, "drive_token.bin"))  # cifrado con DPAPI (decisión D-06)
        self._tok = None

    # ---- credenciales
    def has_client(self) -> bool:
        return os.path.exists(self.client_path)

    def install_client(self, path: str) -> None:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if "installed" not in d:
            raise DriveError('Ese archivo no es una credencial de tipo "App de escritorio"')
        shutil.copyfile(path, self.client_path)

    @staticmethod
    def find_downloaded_client(folder: str = "") -> str:
        """El client_secret*.json de tipo «App de escritorio» más reciente de Descargas ('' si no hay)."""
        folder = folder or os.path.join(os.path.expanduser("~"), "Downloads")
        try:
            names = [n for n in os.listdir(folder) if n.lower().startswith("client_secret") and
                     n.lower().endswith(".json")]
        except OSError:
            return ""
        for n in sorted(names, key=lambda n: os.path.getmtime(os.path.join(folder, n)), reverse=True):
            p = os.path.join(folder, n)
            try:
                with open(p, encoding="utf-8") as f:
                    if "installed" in json.load(f):
                        return p
            except (OSError, ValueError):
                pass
        return ""

    def _client(self) -> dict:
        with open(self.client_path, encoding="utf-8") as f:
            return json.load(f)["installed"]

    def connected(self) -> bool:
        return self.has_client() and (self.secret.exists() or os.path.exists(self.token_path))

    def wide_permission(self) -> bool:
        """True si el permiso guardado es el de antes (todo el Drive). Sin conectar, False."""
        try:
            tok = self._tok or self._load_token()
        except Exception:                                      # sin conectar, dañado o de otro usuario
            return False
        scopes = (tok.get("scope") or FULL_SCOPE).split()      # los de antes no siempre lo guardaban
        return FULL_SCOPE in scopes

    def disconnect(self) -> None:
        self._tok = None
        self.secret.delete()
        if os.path.exists(self.token_path):
            os.remove(self.token_path)

    def connect(self, timeout: int = 240) -> None:
        """Abre el navegador para autorizar y guarda el permiso (flujo OAuth de escritorio con PKCE)."""
        c = self._client()
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        got = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if q.get("state", [""])[0] == state:
                    got.update({k: v[0] for k, v in q.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("<h2>PhootFlow: ya puedes cerrar esta pestaña.</h2>".encode())

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        redirect = f"http://127.0.0.1:{srv.server_port}"
        url = c["auth_uri"] + "?" + urllib.parse.urlencode({
            "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "access_type": "offline", "prompt": "consent", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})
        webbrowser.open(url)
        srv.timeout = 1
        end = time.time() + timeout
        while not got and time.time() < end:
            srv.handle_request()
        srv.server_close()
        if "code" not in got:
            raise DriveError("No se completó la autorización de Google" + (f": {got['error']}" if "error" in got else ""))
        tok = self._post_form(c["token_uri"], {
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "code": got["code"],
            "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect})
        if "refresh_token" not in tok:
            raise DriveError("Google no devolvió permiso permanente; vuelve a conectar")
        self._store(tok)

    def _post_form(self, url: str, data: dict) -> dict:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode())
        try:
            with net.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise DriveError(f"Google rechazó la autorización ({e.code}): {e.read().decode(errors='replace')[:300]}")

    def _store(self, tok: dict) -> None:
        tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
        self._tok = tok
        self.secret.write(tok)
        if os.path.exists(self.token_path):   # el de antes, en claro, ya no hace falta
            os.remove(self.token_path)

    def _load_token(self) -> dict:
        """El permiso guardado; el antiguo en claro (`drive_token.json`) se pasa al cifrado y se borra."""
        tok = self.secret.read()
        if tok is None and os.path.exists(self.token_path):
            with open(self.token_path, encoding="utf-8") as f:
                tok = json.load(f)
            self.secret.write(tok)
            os.remove(self.token_path)
        if tok is None:
            raise DriveError("Google Drive no está conectado")
        return tok

    def _access(self) -> str:
        from storage import people as PE
        why = PE.may_upload(self.cfg)                      # D-448: solo la nube de su dueño, con él dentro
        if why:
            raise DriveError(why, 423)
        if self._tok is None:
            self._tok = self._load_token()
        if time.time() >= self._tok.get("expires_at", 0):
            c = self._client()
            new = self._post_form(c["token_uri"], {
                "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                "refresh_token": self._tok["refresh_token"], "grant_type": "refresh_token"})
            new.setdefault("refresh_token", self._tok["refresh_token"])
            self._store(new)
        return self._tok["access_token"]

    # ---- llamadas
    def _call(self, method: str, url: str, body=None, headers=None, raw=False):
        h = {"Authorization": "Bearer " + self._access()}
        h.update(headers or {})
        data = body
        if isinstance(body, dict):
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json; charset=UTF-8"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with net.urlopen(req, timeout=120) as r:
                return r if raw else (json.loads(r.read() or b"{}"), r.headers)
        except urllib.error.HTTPError as e:
            if e.code == 308:
                return {}, e.headers
            raise DriveError(f"Drive respondió {e.code}: {e.read().decode(errors='replace')[:300]}", e.code)

    def check_folder(self, folder_id: str) -> str:
        d, _ = self._call("GET", f"{API}/files/{folder_id}?fields=id,name,mimeType&supportsAllDrives=true")
        if d.get("mimeType") != FOLDER_MIME:
            raise DriveError("Ese enlace no es una carpeta de Drive")
        return d["name"]

    def ensure_folder(self, name: str, parent: str) -> str:
        q = f"name = '{name.replace(chr(39), chr(92) + chr(39))}' and '{parent}' in parents and " \
            f"mimeType = '{FOLDER_MIME}' and trashed = false"
        d, _ = self._call("GET", f"{API}/files?" + urllib.parse.urlencode(
            {"q": q, "fields": "files(id)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}))
        if d.get("files"):
            return d["files"][0]["id"]
        d, _ = self._call("POST", f"{API}/files?supportsAllDrives=true&fields=id",
                          {"name": name, "mimeType": FOLDER_MIME, "parents": [parent]})
        return d["id"]

    def upload(self, path: str, parent: str, progress=None) -> str:
        """Subida reanudable por trozos (sirve para ZIP de varios GB)."""
        PV.keep_here(path)
        size = os.path.getsize(path)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        _, hd = self._call("POST", f"{UPLOAD}/files?uploadType=resumable&supportsAllDrives=true&fields=id",
                           {"name": os.path.basename(path), "parents": [parent]},
                           {"X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)})
        session = hd["Location"]
        sent = 0
        with open(path, "rb") as f:
            while True:
                chunk = f.read(CHUNK)
                rng = f"bytes {sent}-{sent + len(chunk) - 1}/{size}" if chunk else f"bytes */{size}"
                d, _ = self._call("PUT", session, chunk, {"Content-Range": rng, "Content-Type": mime})
                sent += len(chunk)
                if progress:
                    progress(sent, size)
                if d.get("id"):
                    return d["id"]
                if not chunk:
                    raise DriveError("La subida terminó sin confirmación de Drive")

    def share_link(self, file_id: str, role: str = "reader") -> str:
        """Enlace «cualquiera con el enlace»: `reader` puede ver; `commenter` además comentar (con su cuenta de
        Google). Es lo que usan las galerías y revisiones de Flow. Nunca la carpeta privada (D-436)."""
        PV.guard(self, file_id)
        self._call("POST", f"{API}/files/{file_id}/permissions?supportsAllDrives=true",
                   {"role": role, "type": "anyone"})
        d, _ = self._call("GET", f"{API}/files/{file_id}?fields=webViewLink&supportsAllDrives=true")
        return d["webViewLink"]

    def unshare(self, file_id: str) -> int:
        """Quita los permisos «cualquiera con el enlace» (no toca los de personas concretas). Devuelve cuántos."""
        d, _ = self._call("GET", f"{API}/files/{file_id}/permissions?fields=permissions(id,type)"
                                 "&supportsAllDrives=true")
        n = 0
        for p in d.get("permissions", []):
            if p.get("type") == "anyone":
                self._call("DELETE", f"{API}/files/{file_id}/permissions/{p['id']}?supportsAllDrives=true")
                n += 1
        return n

    def share_with(self, file_id: str, email: str, role: str = "reader", notify: bool = True,
                   message: str = "") -> str:
        """Comparte con una persona por su correo (permiso type=user). Google le envía un correo de aviso salvo
        `notify=False`. Devuelve el id del permiso, para quitarlo después solo a ella (`unshare_user`). Nunca la
        carpeta privada (D-436)."""
        PV.guard(self, file_id)
        args = {"supportsAllDrives": "true", "fields": "id", "sendNotificationEmail": "true" if notify else "false"}
        if notify and message:
            args["emailMessage"] = message
        d, _ = self._call("POST", f"{API}/files/{file_id}/permissions?" + urllib.parse.urlencode(args),
                          {"role": role, "type": "user", "emailAddress": email})
        return d["id"]

    def unshare_user(self, file_id: str, permission_id: str) -> None:
        self._call("DELETE", f"{API}/files/{file_id}/permissions/{permission_id}?supportsAllDrives=true")

    def permissions(self, file_id: str) -> list[dict]:
        """Los permisos reales de un archivo o carpeta, también los heredados de las de encima:
        [{id, type, role, email, inherited}]."""
        out, token = [], ""
        while True:
            q = {"supportsAllDrives": "true", "fields": "nextPageToken,permissions(id,type,role,emailAddress,"
                                                        "permissionDetails(inherited))"}
            if token:
                q["pageToken"] = token
            d, _ = self._call("GET", f"{API}/files/{file_id}/permissions?" + urllib.parse.urlencode(q))
            for p in d.get("permissions", []):
                det = p.get("permissionDetails") or []
                out.append({"id": p.get("id", ""), "type": p.get("type", ""), "role": p.get("role", ""),
                            "email": (p.get("emailAddress") or "").lower(),
                            "inherited": any(x.get("inherited") for x in det)})
            token = d.get("nextPageToken", "")
            if not token:
                return out

    def upload_tagged(self, path: str, parent: str, props: dict, name: str | None = None) -> str:
        """Sube un archivo pequeño con `appProperties` (para reconocerlo si se corta antes de apuntarlo)."""
        PV.keep_here(path)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        meta = {"name": name or os.path.basename(path), "parents": [parent], "appProperties": props}
        with open(path, "rb") as f:
            data = f.read()
        boundary = "pf" + os.urandom(8).hex()
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
                f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--".encode()
        d, _ = self._call("POST", f"{UPLOAD}/files?uploadType=multipart&supportsAllDrives=true&fields=id", body,
                          {"Content-Type": f"multipart/related; boundary={boundary}"})
        return d["id"]

    def find_tagged(self, parent: str, key: str, value: str) -> list[str]:
        """Los archivos de `parent` (sin la papelera) con appProperties `key` = `value`."""
        v = value.replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))
        q = f"'{parent}' in parents and trashed = false and appProperties has {{ key='{key}' and value='{v}' }}"
        d, _ = self._call("GET", f"{API}/files?" + urllib.parse.urlencode(
            {"q": q, "fields": "files(id)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}))
        return [f["id"] for f in d.get("files", [])]

    def update_content(self, file_id: str, path: str) -> str:
        """Sustituye el contenido de un archivo ya subido (mismo ID, mismo enlace y mismos comentarios)."""
        PV.keep_here(path)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            data = f.read()
        d, _ = self._call("PATCH", f"{UPLOAD}/files/{file_id}?uploadType=media&supportsAllDrives=true&fields=id",
                          data, {"Content-Type": mime})
        return d.get("id", file_id)

    def trash(self, file_id: str) -> None:
        """A la papelera de Drive (se puede recuperar 30 días); nunca borrado definitivo."""
        self._call("PATCH", f"{API}/files/{file_id}?supportsAllDrives=true&fields=id", {"trashed": True})

    def comments(self, file_id: str) -> list[dict]:
        """Comentarios del archivo con sus respuestas (todas las páginas)."""
        out, token = [], ""
        fields = ("nextPageToken,comments(id,content,createdTime,modifiedTime,resolved,deleted,author(displayName,me),"
                  "replies(id,content,createdTime,action,deleted,author(displayName,me)))")
        while True:
            q = {"fields": fields, "pageSize": "100", "includeDeleted": "false"}
            if token:
                q["pageToken"] = token
            d, _ = self._call("GET", f"{API}/files/{file_id}/comments?" + urllib.parse.urlencode(q))
            out += [c for c in d.get("comments", []) if not c.get("deleted")]
            token = d.get("nextPageToken", "")
            if not token:
                return out

    def reply(self, file_id: str, comment_id: str, text: str, resolve: bool = False) -> dict:
        body = {"content": text}
        if resolve:
            body["action"] = "resolve"
        d, _ = self._call("POST", f"{API}/files/{file_id}/comments/{comment_id}/replies"
                                  "?fields=id,content,createdTime,action", body)
        return d

    def link(self, file_id: str) -> str:
        d, _ = self._call("GET", f"{API}/files/{file_id}?fields=webViewLink&supportsAllDrives=true")
        return d["webViewLink"]

    # ---- explorar, descargar y mover (lo usa storage/providers/gdrive.py)
    FIELDS = "id,name,mimeType,size,modifiedTime,md5Checksum,parents,trashed"

    def metadata(self, file_id: str) -> dict:
        d, _ = self._call("GET", f"{API}/files/{file_id}?fields={self.FIELDS}&supportsAllDrives=true")
        return d

    def children(self, parent: str, name: str | None = None) -> list[dict]:
        """Lo que hay dentro de `parent` (sin la papelera), todas las páginas; con `name`, solo los que se llaman así."""
        q = f"'{parent}' in parents and trashed = false"
        if name is not None:
            q += f" and name = '{name.replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))}'"
        out, token = [], ""
        while True:
            args = {"q": q, "fields": f"nextPageToken,files({self.FIELDS})", "pageSize": "1000",
                    "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if token:
                args["pageToken"] = token
            d, _ = self._call("GET", f"{API}/files?" + urllib.parse.urlencode(args))
            out += d.get("files", [])
            token = d.get("nextPageToken", "")
            if not token:
                return out

    THUMB_MAX = 2 << 20

    def thumbnail(self, file_id: str) -> bytes | None:
        """La miniatura que Drive hace de un archivo (`thumbnailLink`), o None si no la tiene. Una llamada para
        el enlace y otra para la imagen, como mucho `THUMB_MAX` bytes; solo enlaces https."""
        d, _ = self._call("GET", f"{API}/files/{file_id}?fields=thumbnailLink&supportsAllDrives=true")
        link = (d or {}).get("thumbnailLink") or ""
        if not link.startswith("https://"):
            return None
        req = urllib.request.Request(link, headers={"Authorization": "Bearer " + self._access()})
        try:
            with net.urlopen(req, timeout=30) as r:
                data = r.read(self.THUMB_MAX + 1)
        except urllib.error.HTTPError as e:
            raise DriveError(f"Drive respondió {e.code} al pedir la miniatura", e.code)
        return data if 0 < len(data) <= self.THUMB_MAX else None

    def download(self, file_id: str, path: str, progress=None) -> str:
        """Descarga a `path` (se escribe en «.part» y se renombra al terminar)."""
        req = urllib.request.Request(f"{API}/files/{file_id}?alt=media&supportsAllDrives=true",
                                     headers={"Authorization": "Bearer " + self._access()})
        tmp, done = path + ".part", 0
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        try:
            try:
                r = net.urlopen(req, timeout=120)
            except urllib.error.HTTPError as e:
                raise DriveError(f"Drive respondió {e.code}: {e.read().decode(errors='replace')[:300]}", e.code)
            total = int(r.headers.get("Content-Length") or 0)
            with r, open(tmp, "wb") as f:
                for b in iter(lambda: r.read(CHUNK), b""):
                    f.write(b)
                    done += len(b)
                    if progress:
                        progress(done, total)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return path

    def move(self, file_id: str, new_parent: str | None = None, old_parent: str | None = None,
             new_name: str | None = None) -> dict:
        args = {"supportsAllDrives": "true", "fields": self.FIELDS}
        if new_parent and old_parent and new_parent != old_parent:
            args.update(addParents=new_parent, removeParents=old_parent)
        d, _ = self._call("PATCH", f"{API}/files/{file_id}?" + urllib.parse.urlencode(args),
                          {"name": new_name} if new_name else {})
        return d

    def quota(self) -> dict:
        """{limit, usage} en bytes (limit falta si la cuenta no tiene límite)."""
        d, _ = self._call("GET", f"{API}/about?fields=storageQuota")
        return d.get("storageQuota", {})
