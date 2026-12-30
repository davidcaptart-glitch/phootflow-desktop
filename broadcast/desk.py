"""La mesa: un reloj que saca una imagen y su sonido cada 40 ms (a 25), y de ahí todo lo demás: lo que sale, cada cámara aparte, los micrófonos y quién sale.
Vive en su proceso (`desk_child`). Si no llega a tiempo a una imagen, se repite la anterior en todos los archivos por igual: nunca se descuadran."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from collections import deque

import numpy as np

import broadcast.director as D
import broadcast.mix as X
import broadcast.plato as P
import broadcast.sound as SO
import broadcast.sources as SR
from sound_core import RATE

LOW, STOP = 3e9, 7e8                       # bytes libres: con menos avisa; con menos, para y guarda
HOLD = 10.0                                # segundos que se respeta lo elegido a mano antes de seguir solo
SOFT = .4                                  # lo que dura el paso suave


def clean(name: str) -> str:
    import export_visible as EV
    return EV.safe_name(name)


class Desk:
    def __init__(self, plato: dict, board, make_video=None, free=None):
        self.board = board
        self.make_video = make_video
        self.free_of = free or (lambda d: shutil.disk_usage(d).free)
        self.cams: dict = {}
        self.mics: dict = {}
        self.lanes: dict = {}
        self.notes: list[dict] = []
        self.said = 0
        self.t0, self.k = time.monotonic(), 0             # reloj de la mesa e imagen que toca
        self.scene, self.before, self.changed = "", "", -999
        self.title, self.t_from, self.t_on = "", -999, False
        self.offer, self.held = "", -999.0
        self.levels: dict = {}
        self.follow, self.ears, self.level = "", None, None
        self.rec: dict | None = None
        self.state, self.folder = "ready", ""
        self.views = {"prog": (640, 360), "cams": True}
        self.took = deque(maxlen=250)
        self.late = 0
        self.free = 0
        self.lost: dict = {}
        self.retry: dict = {}
        self.over = False
        self._show, self._see = None, threading.Event()
        self.set_plato(plato)
        threading.Thread(target=self._viewer, name="vistas", daemon=True).start()

    # ------------------------------------------------------------ lo montado
    def set_plato(self, p: dict) -> None:
        p = P.normalize(p)
        size, fps = P.SIZES[p["size"]], p["fps"]
        old = getattr(self, "p", None)
        again = old is None or (old["size"], old["fps"]) != (p["size"], p["fps"])
        if self.rec is not None and (again or {c["id"]: c["dev"] for c in old["cams"]} != {c["id"]: c["dev"] for c in p["cams"]}
                                     or {m["id"]: m["dev"] for m in old["mics"]} != {m["id"]: m["dev"] for m in p["mics"]}):
            return self.note("warn", "Mientras se graba no se pueden cambiar cámaras ni micrófonos.")
        self.p, (self.w, self.h), self.fps = p, size, fps
        self.block = RATE // fps
        if again:
            self.t0, self.k = time.monotonic(), 0
            self.changed = self.t_from = -999
        want = {c["id"]: c for c in p["cams"]}
        for i in list(self.cams):
            if again or i not in want or self.cams[i].dev != want[i]["dev"]:
                self.cams.pop(i).close()
        for i, c in want.items():
            if i not in self.cams:
                self.cams[i] = SR.camera(c["dev"], self.w, self.h, fps)
                self.cams[i].open()
        past = {} if again else getattr(self, "past", {})                  # sin perder la imagen: tocar el volumen no puede dejar nada a oscuras
        self.past = {i: deque(past.get(i, ()) if old and any(o["id"] == i and o["dev"] == c["dev"] for o in old["cams"]) else (), maxlen=c["delay"] + 1)
                     for i, c in want.items()}
        want = {m["id"]: m for m in p["mics"]}
        wait = int((SO.HOLD + p["sound_delay"] / 1000) * RATE)
        for i in list(self.mics):
            if i not in want or self.lanes[i].dev != want[i]["dev"]:
                self.mics.pop(i).close()
                self.lanes.pop(i)
        for i, m in want.items():
            if i not in self.mics:
                self._open_mic(i, m["dev"], p["sound_delay"])
            elif self.lanes[i].target != wait:
                self.lanes[i].target, self.lanes[i].full = wait, False
        if again or (P.people(p), p["rules"], [c["dev"] for c in p["cams"]], [m["dev"] for m in p["mics"]]) != \
                (self.people, old["rules"], [c["dev"] for c in old["cams"]], [m["dev"] for m in old["mics"]]):
            self.mixer = SO.Mixer()
            self.people = P.people(p)
            self.dir = D.Live(len(self.people), **p["rules"])
            self.dir.follow = self.people.index(self.follow) if self.follow in self.people else None
            self.born = time.monotonic()
            self.heard = np.zeros((len(self.people), 0), np.float32)
            self.ears = None
        self.dir.host = self.people.index(p["host"]) if p["host"] in self.people else D.WIDE
        level = [next((m["level"] for m in p["mics"] if m["person"] == x and m["level"] is not None), None) for x in self.people]
        if self.ears is None or level != self.level:
            self.ears, self.level = D.Ears(len(self.people), RATE, level), level
        self.cards = {s["id"]: X.card(s["title"] or s["name"], s["sub"], self.w, self.h) for s in p["scenes"] if s["kind"] == "card"}
        self.titles = {t["id"]: X.Title(t["a"], t["b"], self.w, self.h) for t in p["titles"] if t["a"] or t["b"]}
        self.dark = {c["id"]: X.card(c["name"], "Sin imagen", self.w, self.h, True) for c in p["cams"]}
        self.none = X.card("Sin cámaras", "", self.w, self.h, True)
        if P.scene(p, self.scene) is None:
            self.scene = self.before = p["scenes"][0]["id"] if p["scenes"] else ""
        if self.title not in self.titles:
            self.title, self.t_on = "", False

    def _open_mic(self, i: str, dev: str, delay: int) -> None:
        self.lanes[i] = SO.Lane(delay)
        self.lanes[i].dev = dev
        self.mics[i] = SR.microphone(dev, self.lanes[i])
        self.mics[i].open()

    def note(self, kind: str, text: str) -> None:
        self.said += 1
        self.notes = [*self.notes, {"n": self.said, "kind": kind, "text": text}][-12:]

    # ------------------------------------------------------------ órdenes
    def order(self, d: dict) -> None:
        if "plato" in d:
            self.set_plato(d["plato"])
        if d.get("scene"):
            self.go(d["scene"], "hand")
        if "follow" in d:
            self.follow = d["follow"] or ""
            self.dir.follow = self.people.index(self.follow) if self.follow in self.people else None
            self.held = -999.0
        if "title" in d:
            self.put_title(d["title"])
        if d.get("accept") and self.offer:
            self.go(self.offer, "offer")
        if "views" in d:
            self.views.update(d["views"])
        if d.get("rec"):
            self.start(d["rec"], d.get("name") or self.p["name"])
        if d.get("stop"):
            self.stop()
        if d.get("quit"):
            self.over = True

    def go(self, scene: str, how: str) -> None:
        s = P.scene(self.p, scene)
        if s is None:
            return
        if how != "auto":
            self.held = self.now if how == "hand" else -999.0
            self.follow, self.dir.follow = "", None                     # elegir otra cosa a mano suelta a quien se seguía
            who = P.cam(self.p, s["cams"][0])["person"] if s["kind"] == "cam" else ""
            self.dir.reset(self.people.index(who) if who in self.people else D.WIDE)
        self.offer = ""
        if scene == self.scene:
            return
        self.before, self.scene, self.changed = self.scene, scene, self.k
        self._log({"f": self.rec_frame(), "scene": scene, "how": how})

    def put_title(self, i: str) -> None:
        if i and i not in self.titles:
            return
        if i:
            self.title, self.t_on = i, True
        else:
            self.t_on = False
        self.t_from = self.k
        self._log({"f": self.rec_frame(), "title": i})

    @property
    def now(self) -> float:
        return self.k / self.fps

    # ------------------------------------------------------------ grabar
    def rec_frame(self) -> int:
        return self.k - self.rec["k0"] if self.rec else 0

    def _log(self, d: dict) -> None:
        if self.rec is not None and self.state == "recording":
            self.rec["log"].write(json.dumps(d, ensure_ascii=False) + "\n")
            self.rec["log"].flush()

    def start(self, folder: str, name: str) -> None:
        import broadcast.track as TR
        if self.rec is not None:
            return
        try:
            os.makedirs(folder, exist_ok=True)
            if self.free_of(folder) < LOW:
                return self.note("error", "No se ha empezado: queda muy poco sitio en el disco. Libera espacio o elige otra carpeta.")
            make = self.make_video or TR.Video
            prog, each = P.bitrate(self.p)
            files, video, wavs, used = [], {}, {}, {"programa", "mezcla"}

            def path(kind, i, name, ext):
                base, n = clean(name), 2
                while base.casefold() in used:
                    base, n = f"{clean(name)} {n}", n + 1
                used.add(base.casefold())
                files.append({"kind": kind, "id": i, "file": base + ext})
                return os.path.join(folder, base + ext)
            files.append({"kind": "program", "id": "", "file": "Programa.avi"})
            video[""] = make(os.path.join(folder, "Programa.avi"), self.w, self.h, self.fps, prog, True)
            for c in self.p["cams"] if self.p["each"] else ():
                who = c["person"] or "General"
                video[c["id"]] = make(path("cam", c["id"], f"Cámara {who}", ".avi"), self.w, self.h, self.fps, each, False)
            for m in self.p["mics"]:
                wavs[m["id"]] = TR.Wav(path("mic", m["id"], f"Voz {m['person'] or 'todos'}", ".wav"), 1)
            files.append({"kind": "mix", "id": "", "file": "Mezcla.wav"})
            wavs[""] = TR.Wav(os.path.join(folder, "Mezcla.wav"), 2)
            info = {"v": 1, "name": name, "when": time.time(), "pid": os.getpid(), "state": "recording", "fps": self.fps, "size": [self.w, self.h],
                    "plato": self.p, "files": files, "frames": 0}
            P._write(os.path.join(folder, "grabacion.json"), info)
            log = open(os.path.join(folder, "cambios.jsonl"), "w", encoding="utf-8")
        except OSError as e:
            return self.note("error", f"No se puede grabar en esa carpeta ({e.strerror or e}). Elige otra.")
        self.rec = {"k0": self.k, "n0": self.k * self.block, "video": video, "wavs": wavs, "log": log, "info": info, "stop": 0, "lost": {}, "why": ""}
        self.folder, self.state = folder, "starting"
        self.rec["asked"] = time.monotonic()

    def _starting(self) -> None:
        """Los codificadores tardan en arrancar: se empieza a contar cuando están todos, y así no se pierde el principio."""
        r = self.rec
        if not all(getattr(v, "ready", True) or v.why for v in r["video"].values()) and time.monotonic() - r["asked"] < 8:
            return
        self.state, self.late = "recording", 0
        r["k0"], r["n0"] = self.k, self.k * self.block
        self._log({"f": 0, "scene": self.scene, "how": "start"})
        if self.t_on:
            self._log({"f": 0, "title": self.title})

    def stop(self, why: str = "") -> None:
        r = self.rec
        if r is None or self.state not in ("starting", "recording"):
            return
        if self.state == "starting":
            r["k0"] = self.k
        self.state = "stopping"
        r["why"], r["stop"] = why, time.monotonic()
        r["info"]["frames"] = self.rec_frame()
        for v in r["video"].values():
            v.end()
        for w in r["wavs"].values():
            w.close()
        r["log"].close()

    def _closing(self) -> None:
        r = self.rec
        open_ = [v for v in r["video"].values() if not v.done]
        if open_ and time.monotonic() - r["stop"] < 15:
            return
        for v in open_:                                        # uno que no acaba: lo escrito vale igual
            v.kill()
        r["info"].update(state="stopped", why=r["why"], missed=self.missed(), late=self.late, lost=r["lost"])
        P._write(os.path.join(self.folder, "grabacion.json"), r["info"])
        self.rec, self.state = None, "ready"
        self.note("done", r["why"])

    def missed(self) -> int:
        return max((v.missed for v in self.rec["video"].values()), default=0) if self.rec else 0

    # ------------------------------------------------------------ cada imagen
    def tick(self) -> None:
        for m in self.mics.values():
            m.tick()
        n = 0
        while time.monotonic() >= self.t0 + self.k / self.fps:
            t = time.perf_counter()
            behind = time.monotonic() - self.t0 - self.k / self.fps
            if behind > 2 and self.rec is None:                # estuvo parado (el equipo se durmió): se empieza desde ahora
                self.t0 = time.monotonic() - self.k / self.fps
            self.late += behind > 1.5 / self.fps
            self.one()
            self.took.append(time.perf_counter() - t)
            self.k += 1
            n += 1
            if n >= 5:
                break
        if self.state == "stopping":
            self._closing()

    def live(self, i: str) -> bool:
        c = self.cams.get(i)
        return c is not None and c.ok()

    def shot(self, i: str) -> np.ndarray:
        """La imagen de esa cámara que toca ahora, con su retraso."""
        q = self.past.get(i)
        return self.dark.get(i, self.none) if not q or not self.live(i) else q[0]

    def picture(self, scene: str) -> np.ndarray:
        s = P.scene(self.p, scene)
        if s is None:
            return self.none
        if s["kind"] == "card":
            return self.cards[s["id"]]
        return self.shot(s["cams"][0]) if s["kind"] == "cam" else X.two(*(self.shot(c) for c in s["cams"]))

    def one(self) -> None:
        if self.state == "starting":
            self._starting()
        for i, c in self.cams.items():
            if c.last is not None:
                self.past[i].append(c.last)
        self._sound()
        self._watch()
        a = self.picture(self.scene)
        since = (self.k - self.changed) / self.fps
        if self.p["soft"] and since < SOFT:
            a = X.fade(self.picture(self.before), a, (since + 1 / self.fps) / (SOFT + 1 / self.fps))
        if self.title:
            k = min(1.0, (self.k - self.t_from) / self.fps / .3)
            k = k if self.t_on else 1 - k
            if k > 0:
                a = a.copy()
                self.titles[self.title].put(a, k)
            elif not self.t_on:
                self.title = ""
        r = self.rec
        if r is not None and self.state == "recording":
            f = self.rec_frame()
            r["video"][""].image(f, a)
            for i in self.cams:
                if i in r["video"]:
                    r["video"][i].image(f, self.shot(i))
            bad = next((x.why for x in (*r["video"].values(), *r["wavs"].values()) if x.why), "")
            if bad:
                self.stop("No se podía seguir escribiendo en el disco. Lo grabado hasta ahí está guardado.")
        self._show = a
        self._see.set()
        if self.k % max(1, self.fps // 10) == 0:
            self.tell()
        if self.k % self.fps == 0:
            self._second()

    def _sound(self) -> None:
        n, rows, r = self.block, [], self.rec if self.state == "recording" else None
        said = np.zeros((len(self.people), n), np.float32)
        for m in self.p["mics"]:
            x = self.lanes[m["id"]].take(n)
            pw = float((x * x).mean()) if len(x) else 0.0
            self.levels[m["id"]] = max(pw, self.levels.get(m["id"], 0.0) * .75)
            if m["person"] in self.people and not m["mute"]:
                said[self.people.index(m["person"])] += x if x.ndim == 1 else x.mean(1)       # sin el volumen: lo que cuenta es cómo llega
            if r:
                r["wavs"][m["id"]].add(x)                      # cada voz, tal cual entra: ni ganancia ni silencio
            if not m["mute"]:
                rows.append((m["id"], x, m["gain"]))
        out = self.mixer.mix(rows, n)
        if r:
            r["wavs"][""].add(out)
            r["video"][""].sound(self.k * n - r["n0"], out)
        if not self.people:
            return
        self.heard, hop, who = np.concatenate([self.heard, said], 1), round(D.STEP * RATE), None
        while self.heard.shape[1] >= hop:
            who = self.dir.step(*self.ears.hear(list(self.heard[:, :hop])), time.monotonic() - self.born, self.ears.on)
            self.heard = self.heard[:, hop:]
        if who is not None:
            self._direct(who)

    def _best(self, who: int) -> str:
        """La escena para esa persona; si su cámara no está, la general; si tampoco, cualquiera que se vea."""
        name = self.people[who] if who >= 0 else ""
        two = [self.people[i] for i in self.dir.pair()] if who < 0 else []
        rows = [P.scene(self.p, P.for_two(self.p, *two)) if two else None, P.scene(self.p, P.for_person(self.p, name)), P.scene(self.p, P.for_person(self.p, "")), *self.p["scenes"]]
        return next((s["id"] for s in rows if s and s["kind"] != "card" and all(map(self.live, s["cams"]))), "")

    def _direct(self, who: int) -> None:
        s = P.scene(self.p, self.scene)
        if (self.p["mode"] == "hand" and not self.follow) or P.can_auto(self.p) or s is None or s["kind"] == "card":
            self.offer = ""
            return
        to = self._best(who)
        if not to or to == self.scene or (self.now - self.held < HOLD and all(map(self.live, s["cams"]))):
            self.offer = ""
        elif self.p["mode"] == "solo" or self.follow:
            self.go(to, "auto")
        else:
            self.offer = to

    def _watch(self) -> None:
        """Cámaras y micrófonos que se van y vuelven."""
        now = time.monotonic()
        if now - self.born < 4:
            return
        for kind, rows, things in (("cam", self.p["cams"], self.cams), ("mic", self.p["mics"], self.mics)):
            for x in rows:
                i, ok = x["id"], things[x["id"]].ok()
                name = x["name"] if kind == "cam" else f"El micrófono de {x['person'] or 'todos'}"
                if not ok and i not in self.lost:
                    self.lost[i] = now
                    self.retry[i] = now
                    if self.rec:
                        self.rec["lost"].setdefault(i, self.rec_frame())
                    self.note("warn", f"{name} no da señal. " + ("Lo grabado sigue; vuelve sola si la conectas." if kind == "cam" else "Lo demás sigue grabando."))
                elif ok and i in self.lost:
                    del self.lost[i]
                    self.note("ok", f"{name} ha vuelto.")
                elif not ok and now - self.retry[i] > 3 and not x["dev"].startswith("sim:"):
                    self.retry[i] = now
                    things[i].close()
                    if kind == "cam":
                        things[i] = SR.camera(x["dev"], self.w, self.h, self.fps)
                        things[i].open()
                    else:
                        self._open_mic(i, x["dev"], self.p["sound_delay"])
        s = P.scene(self.p, self.scene)
        if s and s["kind"] != "card" and not all(map(self.live, s["cams"])):       # lo que sale no puede quedarse a oscuras
            to = self._best(D.WIDE)
            if to and to != self.scene:
                self.go(to, "auto")

    def _second(self) -> None:
        try:
            self.free = self.free_of(self.folder or os.path.expanduser("~"))
        except OSError:
            self.free = 0
        self._rotate()
        if self.state == "recording" and self.free < STOP:
            self.stop("El disco se ha llenado. Lo grabado hasta ahí está guardado.")

    def _rotate(self) -> None:
        """Una persona sola con varias cámaras: otro ángulo cada cierto tiempo."""
        s = P.scene(self.p, self.scene)
        if not self.p["turn"] or len(self.people) > 1 or s is None or s["kind"] != "cam" or self.k - self.changed < self.p["turn"] * self.fps:
            return
        rows = [x["id"] for x in self.p["scenes"] if x["kind"] == "cam" and (x["id"] == self.scene or self.live(x["cams"][0]))]
        if len(rows) > 1:
            self.go(rows[(rows.index(self.scene) + 1) % len(rows)], "auto")

    # ------------------------------------------------------------ lo que se ve en la ventana
    def _viewer(self) -> None:
        n, seen = 0, {}
        while not self.over:
            self._see.wait(1)
            self._see.clear()
            a = self._show
            if a is None:
                continue
            w, h = self.views["prog"]
            self.board.show(0, X.bgr(a, min(w, 1280) // 2 * 2, min(h, 720) // 2 * 2))
            n += 1
            if self.views["cams"] and n % 3 == 0:
                for k, c in enumerate(list(self.p["cams"])):
                    src = self.cams.get(c["id"])
                    if src is not None and seen.get(k) != (key := (c["id"], src.count, src.ok())):
                        seen[k] = key
                        self.board.show(1 + k, X.bgr(self.shot(c["id"]), 480, 270))

    def tell(self) -> None:
        s = P.scene(self.p, self.scene)
        on = set(s["cams"]) if s else set()
        rec = self.rec is not None and self.state == "recording"
        self.board.say({"state": self.state, "scene": self.scene, "title": self.title if self.t_on else "", "offer": self.offer, "t": self.now,
                        "seconds": self.rec_frame() / self.fps if rec else 0, "folder": self.folder, "held": self.now - self.held < HOLD,
                        "levels": {i: round(SO.db(v), 1) for i, v in self.levels.items() if i in self.mics},
                        "talking": self.people[self.dir.talking] if self.people and self.dir.talking >= 0 else "",
                        "why": D.words(self.dir.why, self.people[self.dir.now] if self.dir.now >= 0 else "") if (self.p["mode"] != "hand" or self.follow) and not P.can_auto(self.p) and self.now - self.held >= HOLD else "",
                        "follow": self.follow,
                        "voices": {x: round(D._db(v), 1) for x, v in zip(self.people, self.ears.lev)},        # cómo llega cada uno: la prueba «que hable Ana»
                        "cams": {i: {"ok": c.ok(), "why": c.why, "count": c.count, "on": i in on} for i, c in self.cams.items()},
                        "mics": {i: {"ok": m.ok(), "why": m.why} for i, m in self.mics.items()},
                        "late": self.late, "missed": self.missed(), "free": self.free, "ms": round(1000 * float(np.mean(self.took)), 1) if self.took else 0,
                        "notes": self.notes})

    def close(self) -> None:
        self.over = True
        for x in (*self.cams.values(), *self.mics.values()):
            x.close()
