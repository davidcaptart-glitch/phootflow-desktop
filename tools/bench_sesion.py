"""Banco de pruebas de EVENTS con una sesión grande sintética (por defecto 2000 fotos).

Genera fotos JPEG sintéticas (con fecha EXIF, ráfagas, giradas, movidas y oscuras) en una carpeta temporal y mide,
con el mismo orden que `app.Worker.analyze`:

  1. listar, 2. analizar (con el guardado cada 50 fotos que hace la ventana: al diario, `partial=True`), 3. tipo de
  sesión, recorte, calibrar, seleccionar y reglas, 4. guardar análisis y revisión, 5. reanudar (abrir otra vez: caché
  + revisión), 6. exportar: una muestra de verdad (`--export`, por foto) y lo que cuesta una vez por sesión (informe,
  XMP de las descartadas, lista de exportadas; con `--zip`, el ZIP de originales de todas las conservadas),
  7. ventana: rellenar la rejilla, pintar miniaturas desplazándose, filtros, 8. revisión: abrirla y recorrerla.

De cada paso: tiempo y memoria (conjunto de trabajo y su pico, Windows). Al final, un informe en Markdown en
`<carpeta>/informe_bench.md` y en pantalla.

    python tools/bench_sesion.py                    # 2000 fotos de 3000×2000, 3 hilos
    python tools/bench_sesion.py --n 200 --px 1500  # rápido
    python tools/bench_sesion.py --dir D:/bench --keep
    python tools/bench_sesion.py --n 10000 --px 2400 --export 30 --zip   # una sesión muy grande

Las fotos se reutilizan si la carpeta ya las tiene (`--regen` para rehacerlas). Sin `--keep` la carpeta se borra al
acabar. No usa fotos reales ni la red, y no toca los ajustes de la ventana de verdad (QSettings en una carpeta
temporal). Lo usa también `tests/test_events_bench.py` (prueba lenta opcional: `PHOOTFLOW_SLOW=1`; sin ella, una
sesión de 12 fotos).
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import gc
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

MB = 1024 * 1024


# ---------------------------------------------------------------- memoria
class _PMC(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def memory() -> tuple[float, float]:
    """(conjunto de trabajo, pico) del proceso en MB; (0, 0) fuera de Windows."""
    if os.name != "nt":
        try:
            import resource
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            return peak, peak
        except Exception:
            return 0.0, 0.0
    c = _PMC()
    c.cb = ctypes.sizeof(c)
    k32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PMC), ctypes.c_ulong]
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
        return 0.0, 0.0
    return c.WorkingSetSize / MB, c.PeakWorkingSetSize / MB


# ---------------------------------------------------------------- fotos sintéticas
def synth(i: int, px: int, rng: np.random.Generator) -> np.ndarray:
    """Una foto: fondo con líneas, 1–3 figuras con «cabeza», textura; a veces girada, movida u oscura."""
    portrait = i % 3 == 0
    w, h = (int(px * 2 / 3), px) if portrait else (px, int(px * 2 / 3))
    s = w / 800
    a = np.empty((h, w, 3), np.uint8)
    a[:] = rng.integers(10, 70, 3)
    for x in range(int(30 * s), w, int(55 * s)):
        cv2.line(a, (x, 0), (x + int(rng.integers(-40, 40) * s), h - 1), tuple(int(v) for v in rng.integers(60, 140, 3)),
                 max(1, int(3 * s)))
    for _ in range(int(rng.integers(1, 4))):
        cx, cy = int(rng.uniform(0.2, 0.8) * w), int(rng.uniform(0.45, 0.7) * h)
        bw, bh = int(rng.uniform(80, 160) * s), int(rng.uniform(220, 400) * s)
        col = tuple(int(v) for v in rng.integers(120, 230, 3))
        cv2.rectangle(a, (cx - bw, cy - bh // 3), (cx + bw, cy + bh), col, -1)
        cv2.circle(a, (cx, cy - bh // 3 - int(60 * s)), int(55 * s), (175, 140, 120), -1)
        for y in range(cy, cy + bh, int(18 * s)):
            cv2.line(a, (cx - bw, y), (cx + bw, y), tuple(c // 2 for c in col), 1)
    kind = i % 40
    if kind == 7:  # girada
        m = cv2.getRotationMatrix2D((w / 2, h / 2), float(rng.uniform(-5, 5)), 1.0)
        a = cv2.warpAffine(a, m, (w, h), borderMode=cv2.BORDER_REFLECT)
    elif kind == 13:  # movida
        a = cv2.GaussianBlur(a, (0, 0), 4 * s)
    elif kind == 21:  # oscura
        a = (a * 0.05).astype(np.uint8)
    noise = rng.integers(-6, 7, a.shape, dtype=np.int16)
    return np.clip(a.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def generate(folder: str, n: int, px: int, workers: int = 6) -> float:
    """Escribe n JPEG (DSC_00001.jpg…) con fecha EXIF: cada 25 fotos una ráfaga de 3 casi iguales.
    Devuelve los segundos que ha tardado."""
    os.makedirs(folder, exist_ok=True)
    t0 = time.perf_counter()
    start = dt.datetime(2026, 6, 20, 17, 0, 0)

    def one(i):
        p = os.path.join(folder, f"DSC_{i + 1:05d}.jpg")
        if os.path.exists(p):
            return
        burst = i % 25 in (1, 2)  # 1 y 2 repiten la 0 de su bloque con otro ruido
        base = i - (i % 25) if burst else i
        rng = np.random.default_rng(base)
        a = synth(base, px, rng)
        if burst:
            r2 = np.random.default_rng(10_000 + i)
            a = np.clip(a.astype(np.int16) + r2.integers(-3, 4, a.shape, dtype=np.int16), 0, 255).astype(np.uint8)
        when = start + dt.timedelta(seconds=i * 7 + (0 if not burst else -6 + (i % 25)))
        ex = Image.Exif()
        ex[0x0132] = when.strftime("%Y:%m:%d %H:%M:%S")
        ex[0x8769] = {0x9003: when.strftime("%Y:%m:%d %H:%M:%S")}
        ex[0x010F], ex[0x0110] = "PhootFlow", "Banco sintético"
        tmp = p + ".part"
        Image.fromarray(a[:, :, ::-1]).save(tmp, "JPEG", quality=90, exif=ex)
        os.replace(tmp, p)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, range(n)))
    return time.perf_counter() - t0


# ---------------------------------------------------------------- medidas
class Report:
    def __init__(self):
        self.rows: list[tuple[str, float, float, float, str]] = []
        self.peak_sampled = 0.0
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._sample, daemon=True)
        self._th.start()

    def _sample(self):
        while not self._stop.wait(0.25):
            self.peak_sampled = max(self.peak_sampled, memory()[0])

    def step(self, name: str, t0: float, note: str = ""):
        dtm = time.perf_counter() - t0
        ws, peak = memory()
        self.rows.append((name, dtm, ws, peak, note))
        print(f"  {name:<44} {dtm:8.1f} s  {ws:7.0f} MB (pico {peak:.0f})  {note}", flush=True)
        return dtm

    def close(self):
        self._stop.set()

    def markdown(self, head: dict) -> str:
        out = ["# Banco de EVENTS con una sesión sintética", ""]
        out += [f"- {k}: {v}" for k, v in head.items()]
        out += ["", "| Paso | Tiempo | Memoria | Pico | Nota |", "|---|---:|---:|---:|---|"]
        out += [f"| {n} | {t:.1f} s | {w:.0f} MB | {p:.0f} MB | {note} |" for n, t, w, p, note in self.rows]
        return "\n".join(out) + "\n"


def run(n: int = 2000, px: int = 3000, folder: str = "", workers: int = 3, regen: bool = False, ui: bool = True,
        review_steps: int = 60, export_n: int = 0, zip_all: bool = False) -> dict:
    """Ejecuta el banco y devuelve {"rows", "ok", "problems", "folder", "report"}."""
    import engine as E
    import session_setup as SSU
    import styles as S

    folder = folder or os.path.join(tempfile.gettempdir(), f"phootflow_bench_{n}_{px}")
    if regen and os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)
    rep = Report()
    problems: list[str] = []
    print(f"Sesión sintética: {n} fotos de {px} px en {folder} ({workers} hilos)", flush=True)

    t0 = time.perf_counter()
    gen = generate(folder, n, px)
    rep.step("Generar las fotos", t0, f"{gen:.0f} s (0 si ya estaban)")

    out = os.path.join(folder, "Editadas")
    wd = os.path.join(out, ".phootflow")
    shutil.rmtree(out, ignore_errors=True)

    def settings():
        return E.Settings(ratios=["4:5", "16:9"], sizes=["max", "1080"], workers=workers,
                          cache_dir=os.path.join(wd, "previas"), resume=True)

    st = settings()
    t0 = time.perf_counter()
    photos = E.list_photos(folder)
    rep.step("Listar", t0, f"{len(photos)} fotos")
    if len(photos) != n:
        problems.append(f"list_photos da {len(photos)} fotos, no {n}")

    # --- analizar, como Worker.analyze (guardado cada 50)
    t0 = time.perf_counter()
    E.load_session(photos, st, wd)
    saves, save_t = [0], [0.0]
    lock = threading.Lock()
    count = [0]

    def on_done(i):
        with lock:
            count[0] += 1
            if count[0] % 50 == 0:
                ts = time.perf_counter()
                E.save_session(photos, st, wd, partial=True)
                save_t[0] += time.perf_counter() - ts
                saves[0] += 1
            if count[0] % 250 == 0:
                print(f"    … {count[0]}/{n}  {time.perf_counter() - t0:.0f} s  {memory()[0]:.0f} MB", flush=True)

    E.analyze_many(photos, st, workers, on_done)
    err = [p for p in photos if p.error]
    t_an = rep.step("Analizar", t0, f"{(time.perf_counter() - t0) / max(n, 1):.2f} s/foto; "
                                     f"{saves[0]} guardados intermedios = {save_t[0]:.1f} s; {len(err)} con error")
    if err:
        problems.append(f"{len(err)} fotos con error al analizar: {err[0].error}")
    t0 = time.perf_counter()
    E.face_pass_many(photos, workers, lambda k, m: None)
    rep.step("Caras de la vista previa (face_pass_many)", t0)

    thumbs = sum(len(p.thumb) for p in photos) / MB
    prev = sum(len(p.preview) for p in photos) / MB
    if prev:
        problems.append(f"{prev:.0f} MB de vistas previas en memoria (cache_dir no se usó)")

    t0 = time.perf_counter()
    E.save_session(photos, st, wd)
    size = os.path.getsize(os.path.join(wd, "analisis.json")) / MB
    rep.step("Guardar el análisis", t0, f"analisis.json {size:.1f} MB; miniaturas en memoria {thumbs:.0f} MB")

    t0 = time.perf_counter()
    name, _ = S.detect_scene(photos)
    st.style, st.style_name = dict(S.PRESETS[name]), name
    E.smart_crops(photos, name)
    st.style = dict(st.style, **E.calibrate_session(photos, st))
    E.cull(photos, st)
    E.load_review(photos, wd)
    SSU.apply_rules(photos, st.smart_crop, st.auto_enhance)
    keep = sum(p.keep for p in photos)
    rep.step("Tipo, recorte, calibrar, seleccionar", t0, f"tipo {name}; {keep} para editar, {n - keep} descartadas")

    # una revisión a medias: 1 de cada 3 revisadas, algunas rechazadas, favoritas y recorte a mano
    for i, p in enumerate(photos):
        if i % 3 == 0:
            p.reviewed, p.keep = True, i % 9 != 0
            p.fav = i % 30 == 0
            if i % 60 == 0:
                p.crops[E.CUSTOM_CROP] = (0.1, 0.1, 0.8, 0.8)
    t0 = time.perf_counter()
    E.save_review(photos, wd, {"stage": "revisando", "last": n // 2})
    rep.step("Guardar la revisión", t0, f"revision.json {os.path.getsize(os.path.join(wd, 'revision.json')) / 1024:.0f} KB")
    expect = {os.path.basename(p.path): (p.keep, p.reviewed, p.fav, p.best) for p in photos}

    # --- reanudar: abrir la carpeta otra vez
    del photos
    gc.collect()
    t0 = time.perf_counter()
    st2 = settings()
    photos = E.list_photos(folder)
    reused = E.load_session(photos, st2, wd)
    t_res = rep.step("Reanudar: leer la caché", t0, f"{reused}/{n} recuperadas")
    if reused != n:
        problems.append(f"al reanudar solo se recuperan {reused} de {n}")
    t0 = time.perf_counter()
    E.analyze_many(photos, st2, workers)  # no debe repetir ninguna
    E.smart_crops(photos, name)
    st2.style = dict(dict(S.PRESETS[name]), **E.calibrate_session(photos, st2))
    E.cull(photos, st2)
    rev = E.load_review(photos, wd)
    rep.step("Reanudar: seleccionar y revisión", t0, f"{rev} revisadas recuperadas")
    got = {os.path.basename(p.path): (p.keep, p.reviewed, p.fav, p.best) for p in photos}
    diff = [k for k, v in expect.items() if v[1] and got.get(k) != v]
    if diff:
        problems.append(f"{len(diff)} fotos revisadas no vuelven igual al reanudar (p. ej. {diff[0]}: "
                        f"{expect[diff[0]]} -> {got.get(diff[0])})")
    if t_res > max(10.0, t_an / 20):
        problems.append(f"reanudar tarda {t_res:.0f} s")

    if export_n:
        _bench_export(photos, st2, folder, out, rep, problems, export_n, zip_all, workers)

    rows_ui = {}
    if ui:
        rows_ui = _bench_ui(photos, folder, out, rep, problems, review_steps)

    rep.close()
    head = {"Fecha": dt.datetime.now().isoformat(timespec="minutes"), "Fotos": n, "Tamaño": f"{px} px (lado largo)",
            "Hilos": workers, "Carpeta": folder, "Pico de memoria (muestreado)": f"{rep.peak_sampled:.0f} MB",
            "Pico de memoria (Windows)": f"{memory()[1]:.0f} MB"}
    head.update(rows_ui)
    md = rep.markdown(head) + ("\n## Problemas\n\n" + "\n".join(f"- {p}" for p in problems) + "\n"
                               if problems else "\nSin problemas.\n")
    path = os.path.join(folder, "informe_bench.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    return {"rows": rep.rows, "ok": not problems, "problems": problems, "folder": folder, "report": path,
            "markdown": md}


def _bench_export(photos, st, folder, out, rep: Report, problems: list, k: int, zip_all: bool, workers: int):
    """Exportar: k conservadas de verdad (para el tiempo por foto) y lo que se hace una vez para toda la sesión."""
    import engine as E
    keep = [p for p in photos if p.keep and not p.error]
    sample = keep[:k]
    t0 = time.perf_counter()
    files = E.export_many(sample, st, out, "bench")
    t = time.perf_counter() - t0
    per = t / max(len(sample), 1)
    errs = [p for p in sample if p.error]
    rep.step("Exportar: muestra", t0, f"{len(sample)} fotos, {files} archivos, {per:.1f} s/foto con {workers} hilos; "
                                      f"las {len(keep)} conservadas: ~{per * len(keep) / 3600:.1f} h")
    if errs:
        problems.append(f"{len(errs)} fotos con error al exportar: {errs[0].error}")
    t0 = time.perf_counter()
    again = E.export_many(sample, st, out, "bench")  # reanudar: no repite nada
    rep.step("Exportar: reanudar (lo ya hecho)", t0, f"{again} archivos nuevos")
    if again:
        problems.append(f"al reanudar la exportación se repiten {again} archivos")
    t0 = time.perf_counter()
    E.write_report(photos, out)
    rep.step("Informe (informe.csv de todas)", t0,
             f"{os.path.getsize(os.path.join(out, 'informe.csv')) / 1024:.0f} KB")
    t0 = time.perf_counter()
    xs = [E.xmp_sidecar(p, st) for p in photos if not p.keep and not p.error]
    rep.step("XMP de las descartadas", t0, f"{len(xs)} archivos")
    if zip_all:
        t0 = time.perf_counter()
        src = sum(os.path.getsize(f) for p in keep for f in E.original_files(p)) / MB
        z = E.archive_originals(photos, out, src_dir=folder)
        dz = os.path.getsize(z) / MB
        rep.step("ZIP de originales (todas las conservadas)", t0, f"{src:.0f} MB -> {dz:.0f} MB")
        os.remove(z)


def _bench_ui(photos, folder, out, rep: Report, problems: list, review_steps: int) -> dict:
    """La ventana de Events con la sesión ya analizada: rejilla, filtros y revisión. Sin pantalla."""
    import tests._qt_env  # noqa: F401  (offscreen + fuentes de Windows)
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    # los ajustes de la ventana, en una carpeta temporal: nunca los de David
    qs_dir = temporales.carpeta("phootflow_bench_qs_")
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, qs_dir)
    import app as A
    A.QSettings = lambda *a, **k: QSettings(os.path.join(qs_dir, "phootflow.ini"), QSettings.IniFormat)
    qapp = A.make_app()
    import review

    t0 = time.perf_counter()
    m = A.Main()
    m.resize(1600, 1000)
    m.show()
    qapp.processEvents()
    rep.step("Ventana: crear", t0)
    m.src.setText(folder)
    m.out.setText(out)
    m.photos = photos
    t0 = time.perf_counter()
    m.fill_grid()
    qapp.processEvents()
    rep.step("Ventana: rellenar la rejilla", t0, f"{m.grid.count()} elementos")

    # desplazarse por toda la rejilla pintando (las miniaturas se decodifican al verse)
    sb = m.grid.verticalScrollBar()
    t0 = time.perf_counter()
    pages, worst = 0, 0.0
    for v in range(sb.minimum(), sb.maximum() + 1, max(1, sb.pageStep())):
        ts = time.perf_counter()
        sb.setValue(v)
        m.grid.viewport().repaint()
        qapp.processEvents()
        worst = max(worst, time.perf_counter() - ts)
        pages += 1
    rep.step("Ventana: recorrer la rejilla pintando", t0, f"{pages} pantallas, la peor {worst * 1000:.0f} ms")
    if worst > 0.5:
        problems.append(f"una pantalla de la rejilla tarda {worst * 1000:.0f} ms en pintarse")

    t0 = time.perf_counter()
    for k in ("keep", "drop", "fav", "warn", "all"):
        m.set_filter(k)
        qapp.processEvents()
    rep.step("Ventana: 5 filtros", t0)

    t0 = time.perf_counter()
    rows, worst = list(range(0, len(photos), max(1, len(photos) // 20)))[:20], 0.0
    for row in rows:
        ts = time.perf_counter()
        m.grid.setCurrentRow(row)
        qapp.processEvents()
        worst = max(worst, time.perf_counter() - ts)
    rep.step("Ventana: elegir fotos (vista previa)", t0, f"{len(rows)} fotos, la peor {worst * 1000:.0f} ms")

    t0 = time.perf_counter()
    import engine as E
    style = m.settings().style
    dlg = review.ReviewDialog(m, lambda ph, bw: A.render_preview(ph, dict(style, bw=False, _no_look=True)),
                              lambda ph, bw: None, lambda ph: False, 0, on_change=lambda *a: None)
    dlg.show()
    qapp.processEvents()
    rep.step("Revisión: abrir", t0, f"{len(dlg.photos)} fotos")
    t0 = time.perf_counter()
    worst = 0.0
    step = max(1, len(dlg.photos) // max(1, review_steps))
    rows = list(range(0, len(dlg.photos), step))
    for row in rows:
        ts = time.perf_counter()
        dlg.show_photo(row)
        qapp.processEvents()
        worst = max(worst, time.perf_counter() - ts)
    rep.step("Revisión: recorrer", t0, f"{len(rows)} fotos, la peor {worst * 1000:.0f} ms")
    if worst > 3:
        problems.append(f"una foto de la revisión tarda {worst:.1f} s")
    dlg.reject()
    dlg.deleteLater()
    m.dirty = False
    m.close()
    m.deleteLater()
    qapp.processEvents()
    shutil.rmtree(qs_dir, ignore_errors=True)
    E.prepare_detectors(1)
    return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--px", type=int, default=3000, help="lado largo de cada foto")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dir", default="")
    ap.add_argument("--keep", action="store_true", help="no borrar la carpeta al acabar")
    ap.add_argument("--regen", action="store_true", help="rehacer las fotos aunque ya estén")
    ap.add_argument("--no-ui", action="store_true", help="solo el motor (sin ventana ni revisión)")
    ap.add_argument("--export", type=int, default=0, help="exportar de verdad N conservadas (tiempo por foto)")
    ap.add_argument("--zip", action="store_true", help="con --export: ZIP de originales de todas las conservadas")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run(a.n, a.px, a.dir, a.workers, a.regen, not a.no_ui, export_n=a.export, zip_all=a.zip)
    print()
    print(r["markdown"])
    print(f"Informe: {r['report']}")
    if not a.keep:
        keep_report = os.path.join(tempfile.gettempdir(), f"informe_bench_{a.n}.md")
        shutil.copyfile(r["report"], keep_report)
        shutil.rmtree(r["folder"], ignore_errors=True)
        print(f"Carpeta borrada; informe copiado a {keep_report}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
