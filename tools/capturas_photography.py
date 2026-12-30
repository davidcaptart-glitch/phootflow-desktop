"""Capturas de los espacios de Photography, con fotos dibujadas (`tools/escenas_dibujadas.py`) y trabajo inventado.

    python tools/capturas_photography.py <carpeta> <espacio> [1920x1080] [noche|dia] [página,página…]
    python tools/capturas_photography.py casar <carpeta>        # al final: el mismo número de noche y de día

Es `tools/capturas_espacios.py` con los ejemplos de estos espacios: aquí solo está lo que se enseña en cada uno."""
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.capturas_espacios as CP  # noqa: E402  (lee los argumentos y prepara la pantalla antes que Qt)
import tools.capturas_ejemplos as CE  # noqa: E402
import tools.escenas_dibujadas as ED  # noqa: E402

pump = CP.pump


def quiet(v) -> None:
    """Las preguntas del ejemplo se contestan que sí; las de las capturas, ya no pasan por aquí."""
    v._was = {k: getattr(v, k) for k in ("_info", "_warn", "_confirm", "_ask") if hasattr(v, k)}
    v._info = v._warn = lambda *_a, **_k: None
    for k in ("_confirm", "_ask"):
        if k in v._was:
            setattr(v, k, lambda *_a, **_k: True)


def loud(v) -> None:
    for k in v._was:
        v.__dict__.pop(k, None)


def analyze(folder: str) -> None:
    from tests.test_celebration_recorrido import analyze as run
    run(folder)


def models(_cfg: str) -> None:
    """Los modelos de caras ya descargados en este equipo, por la carpeta de solo lectura que da `aislar` (no se baja nada)."""
    import engine as E
    import masks
    d = os.path.join(os.environ["APPDATA"], "PhootFlow", "modelos")
    if os.path.isfile(os.path.join(d, masks.SEG_FILE)):
        masks.configure(d)
    if os.path.isfile(os.path.join(d, "face_landmarker.task")):
        E.setup_eyes(d)


def pair(dest: str) -> None:
    """La misma pantalla, el mismo número de noche y de día (manda la noche); lo que solo salió en uno de los dos, fuera."""
    path = os.path.join(dest, "indice.csv")
    with open(path, encoding="utf-8", newline="") as f:
        head, *rows = csv.reader(f, delimiter=";")
    cut = lambda f: re.fullmatch(r"\d+_(.+)_(noche|dia)(_1366)?\.png", f).groups()  # noqa: E731
    big = {cut(r[0])[0]: r[0][:2] for r in rows if cut(r[0])[1:] == ("noche", None)}
    both = big.keys() & {cut(r[0])[0] for r in rows if cut(r[0])[1] == "dia"}
    order = {k: i + 1 for i, k in enumerate(sorted(both, key=lambda k: int(big[k])))}
    out = []
    for r in rows:
        k, th, small = cut(r[0])
        was = os.path.join(dest, r[0])
        if k not in order:
            os.remove(was)
            continue
        r[0] = f"{order[k]:02d}_{k}_{th}{small or ''}.png"
        os.replace(was, os.path.join(dest, r[0]) + "~")
        out.append(r)
    for r in out:
        os.replace(os.path.join(dest, r[0]) + "~", os.path.join(dest, r[0]))
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerows([head, *sorted(out)])
    print(len(both), "pantallas")


# ------------------------------------------------------------------ retrato
def portrait(_sh, v, cfg, tmp) -> None:
    import portrait.model as RM
    from tests.test_portrait_delivery import LinkDrive
    quiet(v)
    models(cfg)
    drive = LinkDrive()
    v.drive_factory = lambda: drive
    folder = os.path.join(tmp, "Retratos", "Vera Montes")
    photos = ED.camera(folder, "portrait", 18, "2027-03-02 10:00", 180)
    analyze(folder)
    v.create_project("Vera Montes, book de actriz", "actor_model", "2027-03-02", "Vera Montes")
    for i, sh in enumerate(v.doc["shots"][:3]):
        RM.update(v.doc, "shots", sh["id"], status="done")
    RM.apply_lighting_preset(v.doc, "loop")
    v._changed("Planificar")
    v._refresh_all() if hasattr(v, "_refresh_all") else v._refresh_plan()
    v.link_folder(folder)
    names = [os.path.basename(p) for p in photos]
    good = [names[i] for i in (0, 2, 4, 6, 9, 12, 14)]
    v.show_section("selection")
    for row in range(v.s_grid.count()):
        it = v.s_grid.item(row)
        it.setSelected(it.data(CP.Qt.UserRole) in good)
    v.apply_marks(flag=1, rating=4)
    v.show_section("assistant")
    v.review_assistant(wait=True)
    v.show_section("retouch")
    v.apply_retouch(wait=True)
    v.show_section("light")
    v.l_list.setCurrentRow(1)
    v.show_section("privacy")
    for use in ("portfolio", "casting"):
        v.pv_uses[use].setChecked(True)
    v.show_section("delivery")
    v.share_dialog = lambda i: {"name": i["name"], "profile": "", "days": "default", "mark_scope": "", "comments": True}
    v.send_gallery(wait=True)
    for n, text in ((good[1], "Me encanta, la elijo"), (good[3], "Esta también, la elijo")):
        fid = next(k for k, f in drive.files.items() if not f.get("folder") and os.path.splitext(n)[0] in f["name"])
        drive.say(fid, text)
    v.collect_answers(wait=True)
    v.__dict__.pop("share_dialog")
    loud(v)


def _pick(name: str, *rows, wait: float = 2.5):
    def fn(v) -> None:
        w = getattr(v, name)
        w.clearSelection()
        for r in rows:
            if r < w.count():
                w.item(r).setSelected(True)
                w.setCurrentItem(w.item(r))
        CP.pump(wait)
    return fn


# ------------------------------------------------------------------ los demás: su propio recorrido de pruebas, con las fotos dibujadas
def replay(space: str, cls, method: str, cfg: str, tmp: str, *patches) -> object:
    """Hace el recorrido de pruebas del espacio en la carpeta de datos de la ventana y devuelve la prueba (con su Drive simulado)."""
    import shutil
    from unittest import mock
    t = cls(method)
    root = os.path.join(tmp, "Trabajos")
    os.makedirs(root)
    keep = shutil.rmtree
    ps = [mock.patch("tempfile.mkdtemp", lambda *_a, **_k: root), mock.patch("shutil.rmtree", lambda *_a, **_k: None), *patches]
    for p in ps[:1] + ps[2:]:
        p.start()
    real = os.path.join
    os.path.join = lambda a, *b: cfg if a == root and b == ("cfg",) else real(a, *b)      # los datos, en los de la ventana
    try:
        t.setUp()
        ps[0].stop()
        ps[1].start()
        (t.full if hasattr(t, "full") else getattr(t, method))()
        if hasattr(t, "close"):
            t.close()
    finally:
        os.path.join = real
        shutil.rmtree = keep
        for p in ps[2:]:
            p.stop()
    return t


def told(space: str, *swaps):
    """El módulo de pruebas del recorrido con otros nombres: lo que en una prueba da igual, en una captura se lee."""
    import types
    path = os.path.join(CP.ROOT, "tests", f"test_{space}_recorrido.py")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    for a, b in swaps:
        if a not in src:
            print("  ya no está en la prueba:", a)
        src = src.replace(a, b)
    m = types.ModuleType(f"muestra_{space}")
    m.__file__ = path
    sys.modules[m.__name__] = m
    exec(compile(src, path, "exec"), m.__dict__)
    return m


def reopen(v, space: str, cfg: str, drive=None) -> None:
    import importlib
    store = importlib.import_module(space + ".store").STORE
    ids = store.list_projects(cfg)
    doc = store.load(cfg, max(ids, key=lambda x: str(x.get("modified", "")))["id"])
    v._set_doc(doc)
    if drive is not None:
        for w in (v, getattr(v, "gallery", None), getattr(v, "final", None)):
            if w is not None and hasattr(w, "drive_factory"):
                w.drive_factory = lambda: drive


def celebration(_sh, v, cfg, tmp) -> None:
    from unittest import mock
    M = told("celebration", ("Comunión de Lucía", "Boda de Marta y Andrés"), ('"comunion"', '"boda"'), ('"David"', '"Nora"'))
    models(cfg)
    was = M.camera

    def camera(folder, n, make, model, late, seed):
        was(folder, n, make, model, late, seed)                  # los EXIF, los de la prueba; los píxeles, dibujados
        paint(folder, "wedding", seed)
    t = replay("celebration", M.Recorrido, "test_recorrido", cfg, tmp, mock.patch.object(M, "camera", camera))
    import celebration.model as CM
    import celebration.store as CS
    doc = CS.STORE.load(cfg, CS.STORE.list_projects(cfg)[0]["id"])
    roles = {"Marta": "pareja", "Lucía": "nino", "Hugo": "nino"}
    for p in doc["participants"]:
        CM.update(doc, "participants", p["id"], role=roles.get(p["name"], p["role"]))
    kinds = {"Ceremonia": "ceremonia", "Comida": "banquete", "Tarta": "tarta"}
    place = CM.add(doc, "places", name="Finca Los Tilos")
    for m in doc["moments"]:
        CM.update(doc, "moments", m["id"], kind=kinds.get(m["name"], m["kind"]), place=place["id"])
    CM.add(doc, "groups", name="Familia de Marta", members=[p["id"] for p in doc["participants"]])
    CS.STORE.save(cfg, doc)
    reopen(v, "celebration", cfg, t.drive)


def paint(folder: str, kind: str, seed: int = 0, at=None) -> None:
    from PIL import Image
    for i, n in enumerate(sorted(x for x in os.listdir(folder) if x.endswith(".jpg"))):
        p = os.path.join(folder, n)
        with Image.open(p) as im:
            ex = im.getexif()
            ex.get_ifd(0x8769)
        ED.scene(kind, at(i) if at else i, seed).save(p, quality=92, exif=ex)


def sports(_sh, v, cfg, tmp) -> None:
    from unittest import mock
    M = told("sports", (";Prueba;2", ";Vidal;2"), (";Prueba;3", ";Soler;3"), ("Leo Prueba", "Leo Vidal"))
    models(cfg)

    def camera(folder, n, make, model):
        ED.camera(folder, "sport", n, "2026-11-14 11:00", 5 * n, make, model, seed=len(folder) % 7, first=0, digits=4)
        analyze(folder)
        p = os.path.join(folder, "Editadas", ".phootflow", "analisis.json")
        with open(p, encoding="utf-8") as f:
            rows = json.load(f)
        for i, r in enumerate(rows.values()):                    # donde están dibujados
            r["data"]["objects"] = [["persona", .9, x / 1500, .13, (x + 250) / 1500, .97] for x in (295, 625, 955)[: 1 + (i % 3 != 0) + (i % 3 == 2)]]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(rows, f)
    t = replay("sports", M.Recorrido, "test_copias", cfg, tmp, mock.patch.object(M, "camera", camera))
    reopen(v, "sports", cfg, getattr(t, "drive", None))


def nightlife(_sh, v, cfg, tmp) -> None:
    from unittest import mock
    M = told("nightlife")
    models(cfg)
    was = M.camera

    def camera(folder, n, make, model, seed):
        was(folder, n, make, model, seed)
        paint(folder, "night", seed)
    t = replay("nightlife", M.Recorrido, "test_recorrido", cfg, tmp, mock.patch.object(M, "camera", camera))
    reopen(v, "nightlife", cfg, t.drive)


def realestate(_sh, v, cfg, tmp) -> None:
    from unittest import mock
    import numpy as np
    M = told("realestate", ("Piso de prueba", "Piso calle Olmo"), ('self.assertEqual(light[0]["edit"], "composite")', "pass"), ("self.assertTrue(RM.disclosure(light[0]))", "pass"))
    names = {"salon": 0, "cocina": 2, "dormitorio": 4, "bano": 6, "terraza": 6}

    def room(seed):
        a = np.asarray(ED.scene("room", names.get(M.ROOMS[seed], 7)).resize((M.W, M.H)), np.float32) / 255
        lin = a ** 2.2 * .3
        y0, y1, x0, x1 = int(.26 * M.H), int(.48 * M.H), int(.373 * M.W), int(.627 * M.W)
        lin[y0:y1, x0:x1] *= 5                                    # la ventana, mucho más clara que el cuarto
        return lin
    make = os.makedirs
    replay("realestate", M.Recorrido, "test_whole_job", cfg, tmp, mock.patch.object(M, "_room", room),
           mock.patch("os.makedirs", lambda d, *a, **k: None if d == cfg else make(d, *a, **k)))
    reopen(v, "realestate", cfg)


def product(_sh, v, cfg, tmp) -> None:
    M = told("product", ('[f"Producto {i + 1:03d}" for i in range(self.PRODUCTS)]', '["Sérum facial", "Crema de noche", "Crema de manos", "Bruma corporal"]'), ("NUEVA", "ALB-010"))
    from unittest import mock
    setup = M.Recorrido.setUp

    def prepared(self):
        setup(self)
        for i, fs in enumerate(self.card.values()):
            for f in fs:
                ED.scene("product", i).resize((640, 896)).save(f)
    replay("product", M.Recorrido, "test_recorrido", cfg, tmp, mock.patch.object(M.Recorrido, "setUp", prepared))
    reopen(v, "product", cfg)


def food(sh, v, cfg, tmp) -> None:
    from unittest import mock
    import tools.platos_dibujados as PD
    M = told("food")
    setup = M.Recorrido.setUp

    def prepared(self):
        setup(self)
        for n in self.names:
            PD.dish(n).save(os.path.join(self.dir, n + ".jpg"), quality=94)
        self.before = {n: M.sha(os.path.join(self.dir, n + ".jpg")) for n in self.names}
    replay("food", M.Recorrido, "test_recorrido", cfg, tmp, mock.patch.object(M.Recorrido, "setUp", prepared))
    reopen(v, "food", cfg)
    menu = {"Hamburguesa": ("Principales", "13,5", "gluten, huevo, lácteos, sésamo"), "Patatas": ("Para compartir", "6", ""),
            "Ensalada": ("Entrantes", "11", "lácteos"), "Tarta": ("Postres", "6,5", "gluten, huevo, lácteos"),
            "Croquetas": ("Para compartir", "9,5", "gluten, huevo, lácteos")}
    ask = v._record_dialog
    for d in list(v.doc["dishes"]):
        s, p, a = menu[d["name"]]
        v._record_dialog = lambda _t, vals, s=s, p=p, a=a: {**vals, "section": s, "price": p, "allergens": a}
        v.edit_record("dishes", d["id"])
    v._record_dialog = ask
    say, v._info = v._info, lambda *_a: None
    v.update_menu()
    v._info = say
    idle(lambda: not v.jobs)
    sh.switch("ws:food", quiet=True)                            # «Ponerla al día» la abre en FLOW


def _in_flow(v) -> None:
    v.open_menu()
    CP.pump(1.5)


def _step(key: str):
    def f(v) -> None:
        v.show_step(key)
        CP.pump(.6)
        idle(lambda: not v.jobs)
    return f


CE.MORE[("food", "improve")] = (("Cuánto se nota", "De suave a fuerte, plato a plato", _step("amount")),
                                ("Limpiar el plato", "Migas y manchas: quitas o dejas cada una", _step("clean")),
                                ("El fondo", "La mesa de siempre u otra detrás del mismo plato", _step("background")))
CE.MORE[("food", "delivery")] = (("Guardar los tamaños", "Un archivo para cada sitio, sin tocar la foto", _step("deliver")),)
CE.MORE[("food", "delivery")] += (("La carta en Flow", "La carta montada, con sus precios y alérgenos", _in_flow),)
CE.PAGE.update({("food", "improve"): _step("overview"), ("food", "delivery"): _step("crops")})


def live(_sh, v, _cfg, tmp) -> None:
    import tools.directo_de_muestra as DM
    DM.start(v, os.path.join(tmp, "Trabajos"))


def _close_live(v) -> None:
    v.open_close()
    idle(lambda: v.close_page.plan is not None and v.close_page.job is None)


def _wait_review(v) -> None:
    v.frame.go("review")
    CP.pump(1.5)


CE.MORE[("live", "review")] = (("Cerrar el evento", "Lo que se va a hacer, antes de aceptar", _close_live),
                               ("Recibir de la cámara", "De la cámara o del móvil, por la wifi", lambda v: v.open_receive()))
CE.PAGE[("live", "review")] = _wait_review
CE.MAKE.update({"live": live, "food": food, "portrait": portrait, "celebration": celebration, "sports": sports, "nightlife": nightlife, "real-estate": realestate, "product": product})


def _chosen(v) -> None:
    """Las elegidas de la muestra: el recorrido de botones deshace lo último, y en «Selección» eso son las marcas."""
    import portrait.selection as SEL
    s = v.doc["sessions"][0]
    if not SEL.picked_count(s["folder"]):
        rows = SEL.photo_rows(s)
        v.apply_marks([rows[i] for i in (0, 2, 4, 6, 9, 12, 14)], flag=1, rating=4)
        v._ret_reload()
        v._light_reload()


def _retouch(v) -> None:
    v.show_section("retouch")
    _chosen(v)
    v._ret_reload()
    _pick("r_list", 1, wait=.3)(v)
    v.preview_retouch()
    idle(lambda: v._prev_thread is None)


def _light(v) -> None:
    v.show_section("light")
    _chosen(v)
    _pick("l_list", 1, wait=.3)(v)
    v.read_light(wait=True)
    v.preview_light("fill", wait=True)


def idle(ok, secs: float = 40) -> None:
    for _ in range(int(secs / .2)):
        if ok():
            break
        CP.pump(.2)


def _settle(key: str):
    """El apartado, cuando ya ha terminado de calcular lo que enseña."""
    def f(v) -> None:
        v.show_section(key)
        CP.pump(.8)
        idle(lambda: not v.jobs)
    return f


def _match(v) -> None:
    """Deporte › Eventos: el primer partido elegido, con sus sesiones."""
    v.show_section("events")
    v.tables["events"].t.selectRow(0) if hasattr(v, "tables") else None


def _athlete(v) -> None:
    """Deporte › Buscar fotos: quien más fotos tiene."""
    v.show_section("finder")
    CP.pump(.5)
    v.finder.list.setCurrentRow(2)
    CP.pump(1)


CE.PAGE.update({("sports", "events"): _match, ("sports", "finder"): _athlete, ("real-estate", "hdr"): _settle("hdr"), ("real-estate", "lighting"): _settle("lighting"), ("portrait", "selection"): _pick("s_grid", 2), ("portrait", "retouch"): _retouch, ("portrait", "light"): _light})
CE.WHAT.update({("portrait", k): t for k, t in {
    "panel": "Cómo va la sesión, de un vistazo", "plan": "Las tomas, el vestuario y la luz antes de disparar", "photos": "Las carpetas de fotos de la sesión",
    "selection": "Elegir las fotos buenas", "assistant": "Lo que PhootFlow propone en cada foto; nada se hace sin aceptarlo", "retouch": "Retocar la piel sin que se note",
    "light": "Leer la luz y rellenar sombras o cambiar el fondo", "privacy": "Lo que ha permitido el cliente", "types": "Los tipos de retrato y su plan de partida",
    "delivery": "Galería para elegir y entrega final"}.items()})
CP.ENV.update({k: "Photography" for k in ("portrait", "celebration", "sports", "product", "real-estate", "nightlife", "live")})

def outside(sh) -> list[str]:
    """Lo que en una pantalla estrecha queda fuera por la derecha de su zona (hay que desplazar de lado para verlo)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QComboBox, QScrollArea
    out = []
    for sa in sh.findChildren(QScrollArea):
        if not sa.isVisible() or sa.widget() is None:
            continue
        for w in sa.widget().findChildren(QAbstractButton) + sa.widget().findChildren(QComboBox):
            p = w.parentWidget()
            while p is not None and p is not sa and not isinstance(p, (QAbstractItemView, QScrollArea)):
                p = p.parentWidget()
            if p is sa and w.isVisible() and w.mapTo(sa.viewport(), QPoint(0, 0)).x() + w.width() > sa.viewport().width() + 3:
                out.append(CP.Shots.name(w))
    return out


def _save(self, name, what, over=None):
    if CP.SMALL and over is None and (bad := outside(self.sh)):
        print("SE SALE", name, bad[:6], flush=True)
    return _saved(self, name, what, over)


_saved, CP.Shots.save = CP.Shots.save, _save


def leave(code: int) -> None:
    """`main` acaba con `os._exit`, que no pasa por la limpieza: sin esto queda la carpeta de prueba entera, y a las 1024 no hay modelos."""
    import aislar
    aislar._finish()
    _exit(code)


_exit, os._exit = os._exit, leave

if __name__ == "__main__":
    pair(CP.ARGS[1]) if CP.ARGS[0] == "casar" else CP.main()
