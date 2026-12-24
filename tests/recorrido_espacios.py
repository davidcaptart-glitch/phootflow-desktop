"""Recorrido entero de CELEBRATION y PORTRAIT, cortando el programa a mitad de cada etapa (como un corte de luz).

    python tests/recorrido_espacios.py celebration 300
    python tests/recorrido_espacios.py portrait 300

Cada etapa va en su propio proceso, con las vistas reales y la misma carpeta de datos. Con `corte`, el proceso se mata
de golpe (TerminateProcess: ni `finally`, ni guardar al salir) en mitad del trabajo; después se repite la etapa, como
haría la persona al volver a abrir PhootFlow. Al final se compara: los originales byte a byte, nada perdido, nada repetido
y ningún resto. Fotos sintéticas, Drive simulado (guardado en un archivo para que siga entre procesos) y sin red. La
prueba corta es `tests/test_recorrido_espacios.py`."""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
KILLED = 77


def die(code: int = KILLED) -> None:
    """Se va la luz: el proceso acaba aquí mismo."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), code)
    os._exit(code)


def cut_at(owner, name: str, n: int, after: bool = True) -> None:
    """Mata el proceso en la llamada `n` a `owner.name` (después o antes de hacerla)."""
    real, count = getattr(owner, name), [0]

    def f(*a, **k):
        count[0] += 1
        if count[0] == n and not after:
            die()
        out = real(*a, **k)
        if count[0] == n:
            die()
        return out
    setattr(owner, name, f)


# ------------------------------------------------------------------ el mundo
class World:
    def __init__(self, root: str, space: str, n: int):
        self.root, self.space, self.n = root, space, n
        self.cfg = os.path.join(root, "datos")
        self.folder = os.path.join(root, "Sesión")
        self.out = os.path.join(root, "Cliente")
        self.drive_file = os.path.join(root, "drive.bin")

    def drive(self):
        from tests.test_portrait_delivery import LinkDrive
        d = LinkDrive()
        if os.path.exists(self.drive_file):
            with open(self.drive_file, "rb") as f:
                d.__dict__.update(pickle.load(f))
        w = self

        def keep(name):
            real = getattr(d, name)

            def f(*a, **k):
                r = real(*a, **k)
                state = {k: v for k, v in d.__dict__.items() if not callable(v)}
                with open(w.drive_file + ".tmp", "wb") as h:
                    pickle.dump(state, h)
                os.replace(w.drive_file + ".tmp", w.drive_file)
                return r
            setattr(d, name, f)
        if not hasattr(type(d), "children"):
            d.children = lambda parent, name=None: [{"id": k, "name": f["name"]} for k, f in d.files.items()
                                                    if f.get("parent") == parent and not f.get("trashed") and name in (None, f["name"])]
        for name in ("ensure_folder", "upload_tagged", "update_content", "share_with", "add_anyone", "unshare_user", "unshare",
                     "trash"):
            if hasattr(d, name):
                keep(name)
        return d

    def originals(self) -> dict:
        out = {}
        for e in os.scandir(self.folder):
            if e.is_file() and e.name.lower().endswith(".jpg"):
                with open(e.path, "rb") as f:
                    out[e.name] = hashlib.sha256(f.read()).hexdigest()
        return out


def make_photos(w: World) -> None:
    import numpy as np
    from PIL import Image
    os.makedirs(w.folder)
    rng = np.random.default_rng(7)
    for i in range(w.n):
        small = rng.integers(30, 220, (6, 9, 3), dtype=np.uint8)
        size = (400, 600) if i % 5 == 4 else (600, 400)
        im = Image.fromarray(small).resize(size, Image.BICUBIC)
        px = np.asarray(im).astype(np.int16) + rng.integers(-14, 14, (size[1], size[0], 3))
        im = Image.fromarray(np.clip(px, 0, 255).astype(np.uint8))
        ex = im.getexif()
        t = 11 * 3600 + int(i * 11 * 3600 / w.n)                          # de 11:00 a 22:00
        ex.get_ifd(0x8769)[0x9003] = f"2027:06:12 {t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}"
        ex[0x010F], ex[0x0110] = "SONY", "ILCE-6700"
        im.save(os.path.join(w.folder, f"DSC{i:05d}.jpg"), quality=90, exif=ex)


# ------------------------------------------------------------------ etapas comunes: Events de verdad
def _events(w: World):
    import engine as E
    st = E.Settings()
    st.workers = 2
    E.prepare_detectors(2)
    out = os.path.join(w.folder, "Editadas")
    wd = os.path.join(out, ".phootflow")
    os.makedirs(wd, exist_ok=True)
    return E, st, out, wd, E.list_photos(w.folder)


def st_analyze(w: World, cut: int) -> None:
    from live.closing import events_pass
    E, st, _out, wd, photos = _events(w)
    if cut:
        real, k = E.analyze_many, [0]

        def many(ps, s, workers, on_done=None, cancelled=lambda: False, people=True):
            def done(i):
                k[0] += 1
                if k[0] % 10 == 0:                            # como el Worker de Events: lo nuevo, al diario
                    E.save_session(photos, st, wd, partial=True)
                if k[0] == cut:
                    die()
            return real(ps, s, workers, done, cancelled, people=people)
        E.analyze_many = many
    events_pass(photos, st, wd)
    E.save_session(photos, st, wd)
    E.save_review(photos, wd)
    print("analizadas", sum(bool(p.thumb) for p in photos))


def st_export(w: World, cut: int) -> None:
    from live.closing import events_pass
    E, st, out, wd, photos = _events(w)
    events_pass(photos, st, wd)
    kept = [p for p in photos if p.keep][:max(4, w.n // 3)]              # se entrega un tercio; lo demás, sin editar
    E.export_many(kept, st, out, on_done=(lambda a, _b: die() if a == cut else None) if cut else None)
    print("exportadas", len(kept))


# ------------------------------------------------------------------ CELEBRATION
def _cel(w: World):
    import tests._qt_env  # noqa: F401
    import aislar
    aislar.activate()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import celebration.store as CS
    import celebration.view as V
    v = V.CelebrationView(w.cfg)
    v._app, v.said = app, []
    v._info, v._ask = v.said.append, lambda *a, **k: True
    v.album.sync = v.selection.sync = v.gallery.sync = True
    drive = w.drive()
    v.gallery.drive_factory = lambda: drive
    v.gallery.share_dialog = lambda _d: {"name": "Marta y Javier", "profile": "", "days": "default", "mark_scope": ""}
    ps = CS.STORE.list_projects(w.cfg)
    if ps:
        assert v.open_path(CS.STORE.path_of(w.cfg, ps[0]["id"])), "no se abre el proyecto"
    return v


def cel_create(w: World, cut: int) -> None:
    import celebration.curation as CU
    import celebration.model as CM
    import celebration.photos as PH
    import celebration.profiles as CP
    v = _cel(w)
    if v.doc is None:
        v._set_doc(CM.new_project("Marta y Javier", "boda", "2027-06-12", CP.all_profiles(w.cfg)["boda"]))
        v._changed("Nueva celebración")
        v.save_now()
    d = v.doc
    if not d["sources"]:
        CM.link_source(d, w.folder)
        v._changed("Enlazar")
        v.save_now()
    ms = [m for m in d["moments"] if m["start"]][:3] or d["moments"][:3]
    for m, (a, b) in zip(ms, (("11:00", "13:59"), ("14:00", "18:59"), ("19:00", "22:59"))):
        CM.update(d, "moments", m["id"], start=a, end=b)
    for m in [m for m in d["moments"] if m not in ms]:
        CM.update(d, "moments", m["id"], start="", end="")
    v._changed("Horas")
    photos = PH.collect(d)
    asg = PH.assign(d, photos)
    pr = CU.propose(d, photos, asg)
    for k, m in enumerate(ms):
        CU.accept(d, pr, m["id"])
        v._changed(f"Elegir {m['name']}")
        v.save_now()                                             # lo que hace el temporizador al parar de tocar
        if cut and k + 1 == cut:
            die()
    more = [p["key"] for p in photos if p["keep"]][::3][:max(2, w.n // 3)]        # además, a mano: un tercio de la sesión
    CM.set_pick(d, more, "in")
    v._changed("Elegir a mano")
    v.save_now()
    print("elegidas", len([x for x in d["selection"].values() if x == "in"]))


def cel_album(w: World, cut: int) -> None:
    import celebration.album as CA
    v = _cel(w)
    s = v.album
    v.show_section("album")
    if cut:
        cut_at(CA, "prepare", cut)
    if not v.doc["albums"]:
        s.create()
    assert v.doc["albums"] and s.a, v.said
    print("álbum", len(s.a.d["pages"]), "páginas,", len(s.a.used()), "fotos")


def cel_page(w: World, cut: int) -> None:
    """Cambia la forma de una página y su título, y se corta justo después (`cut`) o no."""
    v = _cel(w)
    v.show_section("album")
    s = v.album
    i = next(i for i in range(len(s.a.d["pages"])) if s.a.kind(i) == "photos" and len(s.a.forms(i)) > 1)
    s.open_page(i)
    want = (s.a.form(i) + 1) % len(s.a.forms(i))
    s.redo(want)
    print("forma", i, s.a.form(i))
    sys.stdout.flush()
    if cut:
        die()


def cel_pdf(w: World, cut: int) -> None:
    import graphics_engine as G
    v = _cel(w)
    v.show_section("album")
    s = v.album
    s.show("pdf")
    os.makedirs(w.out, exist_ok=True)
    s._ask_path = lambda: os.path.join(w.out, "Álbum.pdf")
    if cut:
        cut_at(G, "paint_element", cut)
    s.save_pdf()
    assert os.path.exists(os.path.join(w.out, "Álbum.pdf")), v.said
    with open(os.path.join(w.out, "Álbum.pdf"), "rb") as f:
        b = f.read()
    assert b[:4] == b"%PDF" and b"%%EOF" in b[-64:], "PDF a medias"
    print("pdf", len(b) // 1024, "KB")


def cel_gallery(w: World, cut: int) -> None:
    from tests.test_portrait_delivery import LinkDrive
    if cut:
        cut_at(LinkDrive, "upload_tagged", cut)
    v = _cel(w)
    v.show_section("gallery")
    v.gallery.reload()
    v.gallery.send()
    assert v.doc["galleries"], v.said
    print("galería", len(v.doc["galleries"][0]["photos"]), v.doc["galleries"][0]["url"])


def cel_final(w: World, cut: int, moving: bool = False) -> None:
    """La entrega final a la carpeta del cliente. `moving`: el corte llega al pasar lo preparado a su sitio."""
    import celebration.final as CF
    import celebration.photos as PH
    v = _cel(w)
    d = v.doc
    photos = PH.collect(d)
    rows = CF.scope_rows(d, photos, PH.assign(d, photos), (), "picked")
    if cut:
        if moving:
            real, k = os.replace, [0]

            def rep(a, b):
                real(a, b)
                k[0] += os.path.dirname(os.path.normpath(b)).startswith(os.path.join(w.out, "Entrega") + os.sep)
                if k[0] == cut:
                    die()
            os.replace = rep
        else:
            cut_at(CF, "_render", cut)
    import celebration.album as CA
    res = CF.prepare(w.cfg, d, rows, os.path.join(w.out, "Entrega"), web=True, pack=True,
                     album=CA.Album.open(w.cfg, CA.entry_of(d)))
    if cut and moving and cut < 0:
        die()
    CF.record(d, res, "picked")
    v._changed("Preparar la entrega")
    v.save_now()
    assert not res["errors"], res["errors"]
    print("entrega", len(res["files"]), "nuevas", res["new"], "iguales", res["same"])


def cel_moved(w: World, cut: int) -> None:
    cel_final(w, cut, True)


# ------------------------------------------------------------------ PORTRAIT
def _por(w: World):
    import tests._qt_env  # noqa: F401
    import aislar
    aislar.activate()
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import portrait.store as RS
    import portrait.view as PV
    v = PV.PortraitView(w.cfg, None, QSettings(os.path.join(w.root, "p.ini"), QSettings.IniFormat))
    v._app, v.ask = app, False
    drive = w.drive()
    v.drive_factory = lambda: drive
    ps = RS.STORE.list_projects(w.cfg)
    if ps:
        assert v.open_path(RS.STORE.path_of(w.cfg, ps[0]["id"])), "no se abre la sesión"
    return v


def por_create(w: World, cut: int) -> None:
    import ratings as RT
    v = _por(w)
    if v.doc is None:
        v.create_project("Ana en estudio", "corporate", client="Ana")
        v.save_now()
    if not v.doc["sessions"]:
        v.link_folder(w.folder)
        v.save_now()
    names = sorted(w.originals())
    for k, n in enumerate(names[::3]):                              # una de cada tres, elegida
        RT.write(os.path.join(w.folder, n), flag=1, rating=4)
        if cut and k + 1 == cut:
            die()
    print("elegidas", len(names[::3]))


def por_retouch(w: World, cut: int) -> None:
    import portrait.retouch as RTC
    v = _por(w)
    v.show_section("retouch")
    v._ret_reload()
    if cut:
        cut_at(RTC, "apply_photo", cut)
    v._ret_reload()
    print("retocadas", v.apply_retouch(wait=True))


def por_gallery(w: World, cut: int) -> None:
    from tests.test_portrait_delivery import LinkDrive
    if cut:
        cut_at(LinkDrive, "upload_tagged", cut)
    v = _por(w)
    v.show_section("delivery")
    assert v.send_gallery(wait=True) and v.doc["galleries"]
    print("galería", len(v._d_shown))


def por_delivery(w: World, cut: int) -> None:
    import workspaces.photo_delivery as FD
    v = _por(w)
    v.show_section("delivery")
    if cut:
        cut_at(FD, "_write", cut)
    v.d_checks["full"][0].setChecked(True)
    assert v.make_delivery(wait=True) and v.doc["deliveries"]
    print("entrega", len(v.doc["deliveries"][-1]["files"]))


STAGES = {"analizar": st_analyze, "exportar": st_export, "elegir": cel_create, "album": cel_album, "pagina": cel_page,
          "pdf": cel_pdf, "galeria": cel_gallery, "final": cel_final, "pasar": cel_moved,
          "p_elegir": por_create, "p_retocar": por_retouch, "p_galeria": por_gallery, "p_entrega": por_delivery}


def plan(space: str, n: int) -> list[tuple[str, int]]:
    """[(etapa, corte)]: a la mitad de lo que hace cada una."""
    pick = max(2, n // 6)
    common = [("analizar", n // 2), ("exportar", max(2, n // 6))]
    if space == "celebration":
        return common + [("elegir", 2), ("album", pick // 2 + 1), ("pagina", 1), ("pdf", 20), ("galeria", pick // 2 + 1),
                         ("pasar", pick), ("final", pick)]
    return common + [("p_elegir", n // 6), ("p_retocar", n // 6), ("p_galeria", n // 6), ("p_entrega", n // 6)]


def child(w: World, stage: str, cut: int) -> tuple[int, str, float]:
    t = time.time()
    env = dict(os.environ, PYTHONUTF8="1", QT_QPA_PLATFORM="offscreen")
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--etapa", stage, w.root, w.space, str(w.n), str(cut)],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)
    return p.returncode, (p.stdout + ("\n" + p.stderr[-1500:] if p.returncode not in (0, KILLED) else "")).strip(), time.time() - t


# ------------------------------------------------------------------ comprobar
def tree(root: str) -> list[str]:
    return sorted(os.path.relpath(os.path.join(b, f), root).replace("\\", "/") for b, _d, fs in os.walk(root) for f in fs)


def repeated(names: list[str]) -> list[str]:
    import re
    return [n for n in names if re.search(r"-\d(\.\w+)$", n)]


def run(space: str, n: int, root: str = "", say=print) -> list[str]:
    """Hace el recorrido. Devuelve lo que ha salido mal (vacío = todo bien)."""
    w = World(root or tempfile.mkdtemp(prefix="pf_recorrido_"), space, n)
    make_photos(w)
    before, bad = w.originals(), []
    for stage, cut in plan(space, n):
        for k in (cut, 0) if stage != "pasar" else (cut,):       # «pasar» es el segundo corte de «final»
            code, out, t = child(w, stage, k)
            say(f"{'corte' if k else 'sigue':5} {stage:10} {t:6.1f} s  {out.splitlines()[0] if out else ''}")
            if code != (KILLED if k else 0):
                bad.append(f"{stage} ({'corte' if k else 'sigue'}): salida {code}\n{out[-1500:]}")
                if not k:
                    return bad
            if stage == "pagina" and k:
                shape = out
            elif stage == "pagina" and out == shape:             # al seguir parte de la forma cambiada, no de la primera
                bad.append("el cambio de la página se ha perdido")
            if w.originals() != before:
                bad.append(f"{stage}: los originales han cambiado")
    bad += (check_celebration if space == "celebration" else check_portrait)(w)
    return bad


def check_common(w: World) -> list[str]:
    bad = []
    with open(os.path.join(w.folder, "Editadas", ".phootflow", "analisis.json"), encoding="utf-8") as f:
        a = json.load(f)
    if len([k for k in a if k.lower().endswith(".jpg")]) != w.n:
        bad.append(f"análisis: {len(a)} de {w.n}")
    rest = [x for x in tree(w.root) if x.endswith((".part", ".tmp", ".tmp.jpg"))]
    if rest:
        bad.append(f"restos: {rest[:5]}")
    return bad


def _drive_checks(w: World, want: int) -> list[str]:
    d = w.drive()
    files = [f["name"] for f in d.files.values() if not f.get("folder") and not f.get("trashed")]
    bad = []
    if len(files) != want or len(set(files)) != len(files):
        bad.append(f"Drive: {len(files)} archivos ({len(set(files))} distintos), se esperaban {want}")
    seen = len(d.visible_to("cualquiera@example.com"))
    if seen < want:
        bad.append(f"Drive: el cliente ve {seen} de {want}")
    folders = [k for k, ps in d.perms.items() if any(p["type"] == "anyone" for p in ps)]
    if len(folders) != 1:
        bad.append(f"Drive: {len(folders)} enlaces abiertos")
    return bad


def check_celebration(w: World) -> list[str]:
    import celebration.album as CA
    import celebration.store as CS
    bad = check_common(w)
    d = CS.STORE.read(CS.STORE.path_of(w.cfg, CS.STORE.list_projects(w.cfg)[0]["id"]))
    picked = {k for k, v in d["selection"].items() if v == "in"}
    a = CA.Album.open(w.cfg, CA.entry_of(d))
    if set(a.used()) != picked or len(d["albums"]) != 1:
        bad.append(f"álbum: {len(set(a.used()))} fotos de {len(picked)}; {len(d['albums'])} álbumes")
    bad += _drive_checks(w, len(picked))
    names = tree(os.path.join(w.out, "Entrega"))
    if len(names) != 2 * len(picked) + 2 or repeated(names):
        bad.append(f"entrega: {len(names)} archivos, se esperaban {2 * len(picked) + 2}; repetidos {len(repeated(names))}: "
                   f"{repeated(names)[:3]}")
    rest = [x for x in os.listdir(w.out) if x not in ("Entrega", "Álbum.pdf")]
    if rest:
        bad.append(f"restos junto a la entrega: {rest}")
    return bad


def check_portrait(w: World) -> list[str]:
    import portrait.delivery as DV
    import portrait.store as RS
    import ratings as RT
    bad = check_common(w)
    d = RS.STORE.read(RS.STORE.path_of(w.cfg, RS.STORE.list_projects(w.cfg)[0]["id"]))
    want = sorted(w.originals())[::3]
    if [n for n in want if RT.read(os.path.join(w.folder, n))["flag"] != 1]:
        bad.append("se han perdido elegidas")
    bad += _drive_checks(w, len(want))
    names = [x for x in tree(os.path.join(w.folder, "Editadas")) if DV.OUT_DIR + "/" in x and x.endswith(".jpg")]
    if len(names) != len(want) or repeated(names):
        bad.append(f"entrega: {len(names)} archivos, se esperaban {len(want)}; repetidos {len(repeated(names))}")
    return bad


def main() -> int:
    if sys.argv[1] == "--etapa":
        _x, _y, stage, root, space, n, cut = sys.argv
        STAGES[stage](World(root, space, int(n)), int(cut))
        sys.stdout.flush()
        die(0)                                                   # sin cerrar las vistas: aquí solo importa el disco
    t = time.time()
    bad = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 300)
    print(f"{time.time() - t:.0f} s ·", "TODO BIEN" if not bad else "\n".join(["MAL:"] + bad))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
