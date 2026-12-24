"""Servidor de la galería de invitados, de mentira y en memoria: lo justo del contrato de `PhootFlow Capture Live` que usa
`live/guests.py`. Las mismas pruebas pasan también contra el de verdad (`tests/test_live_guests.py`, si está en este equipo)."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeServer:
    def __init__(self):
        self.g, self.files, self.log = None, {}, []
        self.down = False                                      # sin cobertura: corta la conexión
        self.die_after = None                                  # se corta tras tantas peticiones
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def go(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if fake.die_after is not None:
                    fake.die_after -= 1
                if fake.down or (fake.die_after is not None and fake.die_after < 0):
                    self.close_connection = True
                    self.connection.close()
                    return
                code, out = fake.answer(self.command, self.path, dict(self.headers), body)
                data = out if isinstance(out, bytes) else json.dumps(out).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_PUT = do_PATCH = go

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def stop(self):
        self.http.shutdown()
        self.http.server_close()

    def answer(self, method, path, h, body):
        self.log.append((method, path))
        d = json.loads(body) if body and body[:1] == b"{" else {}
        auth = h.get("Authorization", "")
        if path == "/api/p/galerias":
            if self.g and self.g["clave"] == d["clave"]:
                return 200, {"id": self.g["id"]}
            self.g = {"id": secrets.token_urlsafe(16), "enlace": d["enlace"], "clave": d["clave"], "set": d, "fotos": {}, "pet": {}, "sub": {},
                      "veto": [], "cerrada": False}
            return 201, {"id": self.g["id"]}
        if path.startswith("/api/g"):                          # el invitado
            if not self.g or auth != "Galeria " + self.g["enlace"]:
                return 404, {"error": "no_existe"}
            if self.g["cerrada"]:
                return 410, {"error": "cerrada"}
            hid = {p["foto"] for p in self.g["pet"].values()}
            if path == "/api/g":
                s = self.g["set"]
                return 200, {"id": self.g["id"], "ev": s["ev"], "momentos": s["momentos"], "grupos": s["grupos"], "bajar": s["bajar"], "subir": s["subir"],
                             "fotos": [[i, f["t"], f["m"], f["g"], f["w"], f["h"], f["c"], f["n"]] for i, f in self.g["fotos"].items() if i not in hid]}
            if path == "/api/g/retirar":
                self.g["pet"][secrets.token_urlsafe(16)] = dict(d, desde=0, oculta=True)
                return 200, {"oculta": True}
            i = secrets.token_urlsafe(16)
            self.g["sub"][i] = body
            return 201, {"id": i}
        if path.startswith("/f/"):
            _, _, gid, i, size = path.split("?")[0].split("/")
            b = self.files.get((i, size[:-4])) if i in self.g["fotos"] else None
            return (200, b) if b else (404, {"error": "foto"})
        if not self.g or auth != "Estudio " + self.g["clave"]:
            return 401, {"error": "clave"}
        parts = path[len("/api/p"):].strip("/").split("/")
        if self.g["cerrada"]:
            return (200, {}) if parts[0] == "cerrar" else (410, {"error": "cerrada"})
        if parts[0] == "cerrar":
            self.g["cerrada"], self.g["fotos"] = True, {}
            self.files.clear()
        elif parts[0] == "" and method == "PATCH":
            self.g["enlace"] = d.pop("enlace", self.g["enlace"])
            self.g["set"].update(d)
        elif parts[0] == "foto":
            if parts[1] in self.g["veto"]:
                return 409, {"error": "retirada"}
            self.files[(parts[1], parts[2])] = body
        elif parts[0] == "publicar":
            for i in d.get("quitar", []):
                self.g["fotos"].pop(i, None)
                self.g["pet"] = {k: p for k, p in self.g["pet"].items() if p["foto"] != i}
                for s in ("mini", "media", "grande"):
                    self.files.pop((i, s), None)
            lost = [i for i in d.get("fotos", {}) if any((i, s) not in self.files for s in ("mini", "media", "grande"))]
            self.g["fotos"].update({i: f for i, f in d.get("fotos", {}).items() if i not in lost})
            return 200, {"faltan": lost, "retiradas": []}
        elif parts[0] == "avisos":
            return 200, {"peticiones": [dict(p, id=k) for k, p in self.g["pet"].items()],
                         "subidas": [{"id": k, "nombre": "", "desde": 0, "w": 8, "h": 8} for k in self.g["sub"]]}
        elif parts[0] == "peticion":
            p = self.g["pet"].pop(parts[1])
            if d["quitar"]:
                self.g["veto"].append(p["foto"])
                self.g["fotos"].pop(p["foto"], None)
        elif parts[0] == "subida":
            if method == "GET":
                return 200, self.g["sub"][parts[1]]
            self.g["sub"].pop(parts[1])
        else:
            return 404, {"error": "ruta"}
        return 200, {"ok": True}
