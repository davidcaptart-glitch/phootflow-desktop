"""La batería de pruebas entera, o una parte: un proceso por módulo, varios a la vez.

    python tools/bateria.py                       # todo, 4 a la vez
    python tools/bateria.py -j 6 test_vector tattoo_   # los módulos que se llamen así o lo contengan
    python tools/bateria.py --fallos              # solo lo que falló la última vez
    python tools/bateria.py --lentos 30           # cuántos enseña en la lista de los más lentos
    python tools/bateria.py --detalle test_flow   # además, cuánto tarda cada prueba
    python tools/bateria.py --mezcla 7            # en otro orden, para cazar las que dependen de otra
    python tools/bateria.py -j 0 --total 4800 --latido 120 --pila   # como en GitHub: tantos como núcleos, con tope y
                                                                    # diciendo cuál tarda y dónde se ha quedado

Cada módulo va con `QT_QPA_PLATFORM=windows` si alguna de sus pruebas necesita OpenGL o ventanas de verdad (`platform`) y
con `offscreen` si no. De los de ventanas van pocos a la vez (`--ventanas`): se quitan el foco unos a otros. Pasado el
tiempo máximo se corta el proceso con los que haya lanzado. Lo que falla se repite **una** vez, solo, al acabar lo demás:
si entonces pasa, es «inestable» (se dice siempre: no es un acierto). `--baja` los pone con prioridad baja para seguir
trabajando mientras; con otras sesiones ocupando todo el PC, así no les toca turno y se cortarían por tiempo.

Para la compilación de GitHub (un Windows sin pantalla ni tarjeta, donde nadie cierra un diálogo): `--total` = tiempo
máximo de toda la batería (se cortan los que sigan y lo que falta sale como «sin pasar»), `--latido` = cada tantos
segundos dice qué módulos llevan más de eso y por qué prueba van, y `--pila` = poco antes del tope de un módulo escribe
en su registro dónde está cada hilo (`faulthandler`): el resumen dice en qué línea se quedó el que no acaba.

Cada vez usa su carpeta de registros en `%TEMP%\\phootflow-bateria` (quedan las últimas `KEEP`: dos sesiones a la vez no se
pisan); con los tiempos de la última vez se empieza por los más largos. Sale con 1 si algo falla también a la segunda.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
OUT = os.path.join(tempfile.gettempdir(), "phootflow-bateria")
TIMES = "tiempos.json"
LAST = "ultima.json"
LIMIT = 600
KEEP = 8
SEED = ""                                # orden mezclado (`--mezcla`)
LOW = False                              # prioridad baja (`--baja`)
GL = re.compile(r"OpenGL|SceneOffscreen|OffscreenRenderer|QT_QPA_PLATFORM=windows|!= \"offscreen\"")
BASE = re.compile(r"^(?:from tests\.(test_\w+) import|from tests import (?:\w+, )*(test_\w+))", re.M)
SKIPS = re.compile(r"skip\w*\(.*OpenGL|SkipTest\(.*OpenGL")
ONLY_OFF = re.compile(r"solo offscreen")
OK, FAIL, CRASH, LATE, EMPTY, NOT_RUN = "bien", "falla", "se cae", "no acaba", "sin pruebas", "sin pasar"
DUMP = "PF_BATERIA_PILA"                 # segundos tras los que el hijo escribe dónde está cada hilo (`--pila`)
PILA = False


def modules(names=(), tests: str = TESTS) -> list[str]:
    """Los módulos de pruebas, por orden alfabético. `names`: el nombre exacto (con o sin «test_» o «.py») o un trozo."""
    every = sorted(f[:-3] for f in os.listdir(tests) if f.startswith("test_") and f.endswith(".py"))
    if not names:
        return every
    out, unknown = set(), []
    for n in names:
        n = os.path.basename(str(n).replace("\\", "/")).removesuffix(".py").removeprefix("tests.")
        got = [m for m in every if m in (n, "test_" + n)] or [m for m in every if n in m]
        out.update(got)
        if not got:
            unknown.append(n)
    if unknown:
        raise SystemExit("No hay pruebas que se llamen así: " + ", ".join(unknown))
    return sorted(out)


def platform(module: str, tests: str = TESTS) -> str:
    """«windows» si el módulo tiene pruebas que se saltarían sin OpenGL o sin ventanas de verdad."""
    with open(os.path.join(tests, module + ".py"), encoding="utf-8") as f:
        src = f.read()
    if sys.platform != "win32" or ONLY_OFF.search(src):
        return "offscreen"
    if GL.search(src):
        return "windows"
    for other in {x for pair in BASE.findall(src) for x in pair if x}:                      # la clase base, y su condición, pueden estar en otro módulo
        path = os.path.join(tests, other + ".py")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                if SKIPS.search(f.read()):
                    return "windows"
    return "offscreen"


def read_result(code: int | None, log: str) -> tuple[str, int, int]:
    """(cómo acabó, pruebas pasadas, saltadas) por el código de salida y lo escrito. `code` None = se cortó."""
    ran = re.findall(r"^Ran (\d+) tests? in", log, re.M)
    skipped = re.findall(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", log, re.M)
    n, s = int(ran[-1]) if ran else 0, int(skipped[-1]) if skipped else 0
    if code is None:
        return LATE, n, s
    if code == 0:
        return (OK if n else EMPTY), n, s
    if code == 5 or re.search(r"^NO TESTS RAN", log, re.M):
        return EMPTY, n, s
    return (FAIL if code == 1 else CRASH), n, s


def reasons(log: str, n: int = 4) -> list[str]:
    """Qué falló, en pocas líneas: la prueba y su error."""
    out = []
    for m in re.finditer(r"^(?:FAIL|ERROR): (\S+).*?(?=^=====|^Ran |\Z)", log, re.M | re.S):
        err = [x for x in m.group(0).splitlines() if re.match(r"[A-Za-z_.]*(Error|Exception|Exit|Interrupt|Timeout)\b", x)]
        out.append(m.group(1) + (" · " + err[-1][:150] if err else ""))
    if not out and "Windows fatal exception" in log:
        out.append(log[log.index("Windows fatal exception"):].splitlines()[0])
        where = re.findall(r'File "([^"]+)", line (\d+) in (\S+)', log[log.rindex("most recent call first"):])
        out += [f"en {os.path.basename(f)}:{ln} {fn}" for f, ln, fn in where[:1]]
    if not re.search(r"^Ran \d+ tests? in", log, re.M):                          # cortado o caído: por dónde iba
        at = re.findall(r"^(\w+) \(tests\.[\w.]+\)", log, re.M)
        out += [f"iba por {at[-1]}"] if at else []
        out += stuck_at(log)
    return out[:n] + ([f"… y {len(out) - n} más"] if len(out) > n else [])


def stuck_at(log: str) -> list[str]:
    """Con `--pila`: la línea del programa (no de Python ni de las librerías) donde estaba el hilo de las pruebas cuando
    se acabó su tiempo, y la de lo que esperaba si es otra («esperando en …»)."""
    if "Timeout (" not in log:
        return []
    dump = log[log.rindex("Timeout ("):]
    for block in re.split(r"\n(?=Thread 0x|Current thread)", dump):
        if "unittest" not in block:
            continue
        frames = re.findall(r'File "([^"]+)", line (\d+) in (\S+)', block)
        own = [(f, ln, fn) for f, ln, fn in frames if _own(f)]
        if not own:
            return []
        f, ln, fn = own[0]
        top = frames[0]
        where = f"se quedó en {os.path.relpath(f, ROOT)}:{ln} {fn}"
        return [where + (f" (esperando en {os.path.basename(top[0])}:{top[1]} {top[2]})" if top != own[0] else "")]
    return []


def _own(path: str) -> bool:
    p = os.path.normcase(os.path.abspath(path))
    return p.startswith(os.path.normcase(ROOT) + os.sep) and "site-packages" not in p


def no_gl(log: str) -> int:
    """Cuántas pruebas se saltaron por no haber OpenGL ni ventanas: si no es 0 con «offscreen», falta decírselo a `platform`."""
    return len(re.findall(r"skipped ['\"].*(?:OpenGL|sin ventanas)", log))


def cpu_time(p: subprocess.Popen) -> float:
    """Segundos de procesador que ha gastado el proceso (sin sus hijos). Con el PC cargado dice más que el reloj."""
    if sys.platform != "win32":
        return 0.0
    import ctypes
    from ctypes import wintypes
    t = [wintypes.FILETIME() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(p._handle)), *(ctypes.byref(x) for x in t)):
        return 0.0
    return sum((x.dwHighDateTime << 32) + x.dwLowDateTime for x in t[2:]) / 1e7


def busy(seconds: float = 1.0) -> int:
    """Tanto por ciento de procesador ocupado ahora mismo (0 si no se sabe): los tiempos con el PC cargado no valen."""
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    def read():
        t = [wintypes.FILETIME() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in t))
        return [(x.dwHighDateTime << 32) + x.dwLowDateTime for x in t]
    a = read()
    time.sleep(seconds)
    idle, kernel, user = (y - x for x, y in zip(a, read()))
    return round(100 * (1 - idle / max(1, kernel + user)))


class Run:
    """Un módulo en su proceso, con su carpeta temporal (se borra al acabar, también si se cae)."""

    def __init__(self, module: str, out: str, again: bool = False, detail: bool = False, plat: str = "", limit: float = 0):
        self.module, self.plat, self.again = module, plat or platform(module), again
        self.log = os.path.join(out, module + (".2.log" if again else ".log"))
        self.tmp = tempfile.mkdtemp(prefix="b")                 # corto: con rutas de más de 260 letras Windows no abre
        env = {**os.environ, "QT_QPA_PLATFORM": self.plat, "PYTHONUTF8": "1", "PYTHONFAULTHANDLER": "1",
               "TEMP": self.tmp, "TMP": self.tmp}
        how = [os.path.abspath(__file__), "--hijo"] if detail or SEED or PILA else ["-m", "unittest", "-v"]
        flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if LOW else 0
        if PILA:
            env[DUMP] = str(max(5.0, (limit or LIMIT) - 20))
        self.t0 = time.monotonic()
        with open(self.log, "wb") as f:
            self.p = subprocess.Popen([sys.executable, *how, "tests." + module, *([SEED] if SEED else [])], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                      stdout=f, stderr=subprocess.STDOUT, creationflags=flags)

    def kill(self) -> None:
        """Lo corta, con los procesos que haya lanzado él (y ninguno más)."""
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True)
        self.p.kill()
        self.p.wait()

    def poll(self, limit: float) -> dict | None:
        """None mientras sigue; si no, su resultado."""
        code, took = self.p.poll(), time.monotonic() - self.t0
        if code is None and took < limit:
            return None
        if code is None:
            self.kill()
        cpu = cpu_time(self.p)
        shutil.rmtree(self.tmp, ignore_errors=True)
        with open(self.log, encoding="utf-8", errors="replace") as f:
            log = f.read()
        state, n, skipped = read_result(code, log)
        why = [] if state == OK else reasons(log)
        if state == CRASH:
            why.insert(0, f"código 0x{code & 0xFFFFFFFF:X}")
        if state == LATE:
            why.insert(0, f"cortado a los {limit:.0f} s")
        return {"state": state, "tests": n, "skipped": skipped, "secs": round(took, 1), "cpu": round(cpu, 1),
                "no_gl": no_gl(log), "platform": self.plat, "why": why, "log": self.log}


def run_all(mods: list[str], jobs: int = 4, windows: int = 2, limit: float = LIMIT, out: str = OUT, times: dict | None = None,
            detail: bool = False, plat: str = "", start=Run, say=print, total: float = 0, beat: float = 0,
            clock=time.monotonic) -> dict:
    """{módulo: resultado}. `result["retry"]` = el de la repetición, si falló a la primera. `total` = segundos como
    mucho para todo (0 = sin tope): pasado, se cortan los que sigan y lo que falta queda «sin pasar». `beat` = cada
    tantos segundos, qué módulos llevan más de eso en marcha y por qué prueba van."""
    times = times or {}
    os.makedirs(out, exist_ok=True)
    todo = sorted(mods, key=lambda m: -times.get(m, 60.0))                       # los largos primero: no queda uno solo al final
    plats = {m: plat or platform(m) for m in mods}
    live, res = [], {}
    t0 = last_beat = clock()
    over = lambda: bool(total) and clock() - t0 >= total                          # noqa: E731

    def cut(r) -> None:
        """Cortado porque se acabó el tiempo de toda la batería."""
        r.kill()
        shutil.rmtree(getattr(r, "tmp", "") or "", ignore_errors=True)
        log = _read(getattr(r, "log", ""))
        took = round(clock() - getattr(r, "t0", t0), 1)
        res[r.module] = {"state": LATE, "tests": 0, "skipped": 0, "secs": took, "cpu": 0.0, "no_gl": 0,
                         "platform": r.plat, "log": getattr(r, "log", ""),
                         "why": [f"cortado: se acabó el tiempo de toda la batería ({total / 60:.0f} min)"] + reasons(log)}
        say(f"✗ {r.module}: cortado al acabarse el tiempo de la batería")

    def heartbeat() -> None:
        nonlocal last_beat
        if not beat or clock() - last_beat < beat:
            return
        last_beat = clock()
        slow = [r for r in live if clock() - getattr(r, "t0", t0) >= beat]
        if slow:
            say(f"… {len(res)}/{len(mods)} hechos, {(clock() - t0) / 60:.0f} min. Siguen: " + "; ".join(
                f"{r.module} ({clock() - getattr(r, 't0', t0):.0f} s" + (f", en {at}" if (at := now_at(getattr(r, 'log', ''))) else "") + ")"
                for r in slow))

    try:
        while (todo or live) and not over():
            for m in list(todo):
                if len(live) >= jobs:
                    break
                if plats[m] == "windows" and sum(r.plat == "windows" for r in live) >= max(1, windows):
                    continue
                todo.remove(m)
                live.append(start(m, out, detail=detail, plat=plats[m], limit=limit))
            for r in list(live):
                d = r.poll(limit)
                if d is not None:
                    live.remove(r)
                    res[r.module] = d
                    if d["state"] != OK:
                        say(f"✗ {r.module}: {d['state']} ({len(res)}/{len(mods)})")
            heartbeat()
            time.sleep(0.05)
        for r in list(live):
            live.remove(r)
            cut(r)
        for m in todo:
            res[m] = {"state": NOT_RUN, "tests": 0, "skipped": 0, "secs": 0.0, "cpu": 0.0, "no_gl": 0, "platform": plats[m],
                      "log": "", "why": ["no le ha tocado: se acabó el tiempo de toda la batería"]}
        for m in sorted(m for m, d in res.items() if d["state"] not in (OK, EMPTY, NOT_RUN)):    # una sola vez y a solas
            if over() or (res[m]["why"][:1] and res[m]["why"][0].startswith("cortado: se acabó")):
                continue
            room = limit if not total else max(1.0, min(limit, total - (clock() - t0)))
            r = start(m, out, again=True, detail=detail, plat=plats[m], limit=room)
            live.append(r)
            while (d := r.poll(room)) is None:
                time.sleep(0.05)
            live.remove(r)
            res[m]["retry"] = d
            say(f"  {m}, otra vez: {d['state']}")
    finally:
        for r in live:                                                           # Ctrl+C: no queda ninguno suelto
            r.kill()
            shutil.rmtree(r.tmp, ignore_errors=True)
    return res


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except (OSError, TypeError):
        return ""


def now_at(path: str) -> str:
    """La prueba por la que va un módulo en marcha, por su registro (la última que ha empezado)."""
    at = re.findall(r"^(\w+) \(tests\.[\w.]+\)", _read(path), re.M)
    return at[-1] if at else ""


def new_folder(root: str = OUT) -> str:
    """La carpeta de registros de esta vez; las más antiguas se quitan."""
    os.makedirs(root, exist_ok=True)
    old = sorted(d for d in os.listdir(root) if re.fullmatch(r"\d{8}-\d{6}-\d+", d))
    for d in old[:-(KEEP - 1)]:
        shutil.rmtree(os.path.join(root, d), ignore_errors=True)
    path = os.path.join(root, f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}")
    os.makedirs(path, exist_ok=True)
    return path


def verdict(d: dict) -> str:
    """«bien», «inestable» (falló y a la segunda pasó) o cómo falló."""
    if d["state"] == OK:
        return OK
    return "inestable" if (d.get("retry") or {}).get("state") == OK else d["state"]


def summary(res: dict, secs: float, slow: int = 20) -> str:
    v = {m: verdict(d) for m, d in res.items()}
    bad = [m for m in sorted(v) if v[m] not in (OK, "inestable")]
    odd = [m for m in sorted(v) if v[m] == "inestable"]
    n, sk = sum(d["tests"] for d in res.values()), sum(d["skipped"] for d in res.values())
    out = [f"{len(res)} módulos, {n} pruebas ({sk} saltadas) en {secs / 60:.1f} min: "
           + (f"{len(bad)} fallan" if bad else "todo bien") + (f", {len(odd)} inestables" if odd else "")]
    for title, ms in (("FALLAN", bad), ("INESTABLES (a la segunda pasan)", odd)):
        if ms:
            out.append(title)
        for m in ms:
            out.append(f"  {m} [{res[m]['platform']}]: {res[m]['state']} · {res[m]['log']}")
            out += ["      " + w for w in res[m]["why"]]
    gl = [m for m in sorted(res) if res[m].get("no_gl") and res[m]["platform"] == "offscreen"]
    if gl:
        out.append("SE SALTAN PRUEBAS POR NO HABER OPENGL: " + ", ".join(f"{m} ({res[m]['no_gl']})" for m in gl))
    top = sorted(res, key=lambda m: -res[m]["secs"])[:slow]
    if top:
        out.append(f"LOS MÁS LENTOS (suman {sum(res[m]['secs'] for m in top) / 60:.1f} de {sum(d['secs'] for d in res.values()) / 60:.1f} min de proceso)")
        out += [f"  {res[m]['secs']:6.1f} s ({res[m]['cpu']:.0f} de procesador)  {m} [{res[m]['platform']}, {res[m]['tests']}]" for m in top]
    return "\n".join(out)


def _load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def shuffle(suite, seed: str):
    """Las pruebas de cada clase y las clases, en otro orden (el mismo para la misma semilla): lo que solo pasa detrás de otra, cae."""
    import random
    import unittest
    by = {}

    def walk(s):
        for t in s:
            walk(t) if isinstance(t, unittest.TestSuite) else by.setdefault(type(t), []).append(t)
    walk(suite)
    r, classes = random.Random(seed), list(by)
    r.shuffle(classes)
    for c in classes:
        r.shuffle(by[c])
    return unittest.TestSuite(unittest.TestSuite(by[c]) for c in classes)


def _child(module: str, seed: str = "") -> int:
    """El módulo con lo que tarda cada prueba (y la preparación de cada clase, que se apunta a la primera suya)."""
    import unittest
    sys.path.insert(0, os.getcwd())                                              # el padre lo lanza en la raíz (`ROOT`)
    if os.environ.get(DUMP):                                                     # `--pila`: dónde está cada hilo, antes del tope
        import faulthandler
        faulthandler.dump_traceback_later(float(os.environ[DUMP]), exit=False)
    took, mark = [], [time.perf_counter()]

    class Result(unittest.TextTestResult):
        def stopTest(self, test):
            now = time.perf_counter()
            took.append((now - mark[0], unittest.TestCase.id(test)))
            mark[0] = now
            super().stopTest(test)
    t0 = time.perf_counter()
    suite = unittest.defaultTestLoader.loadTestsFromName(module)
    if seed:
        suite = shuffle(suite, seed)
    mark[0] = time.perf_counter()
    ok = unittest.TextTestRunner(resultclass=Result, verbosity=2).run(suite).wasSuccessful()
    print(f"\nTIEMPOS (importar: {mark[0] and time.perf_counter() - t0 - sum(s for s, _ in took):.1f} s)")
    for s, name in sorted(took, reverse=True)[:15]:
        print(f"  {s:6.2f} s  {name.removeprefix(module + '.')}")
    sys.stdout.flush()
    return 0 if ok else 1


def main(argv=None) -> int:
    global LOW, SEED, PILA, OUT
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--hijo"]:
        return _child(*argv[1:3])
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Pasa las pruebas, un proceso por módulo.")
    ap.add_argument("modulos", nargs="*", help="solo estos (el nombre o un trozo)")
    ap.add_argument("-j", type=int, default=4, metavar="N", help="cuántos a la vez (4; 0 = tantos como núcleos)")
    ap.add_argument("--ventanas", type=int, default=2, metavar="N", help="de ellos, con ventanas de verdad (2)")
    ap.add_argument("--max", type=float, default=LIMIT, metavar="S", help=f"segundos como mucho por módulo ({LIMIT})")
    ap.add_argument("--plataforma", choices=("windows", "offscreen"), default="", help="la misma para todos")
    ap.add_argument("--fallos", action="store_true", help="solo lo que falló o fue inestable la última vez")
    ap.add_argument("--lentos", type=int, default=20, metavar="N", help="cuántos de los más lentos enseña (20)")
    ap.add_argument("--detalle", action="store_true", help="cuánto tarda cada prueba, en el registro de su módulo")
    ap.add_argument("--mezcla", default="", metavar="SEMILLA", help="las pruebas de cada módulo en otro orden: descubre las que dependen de otra")
    ap.add_argument("--baja", action="store_true", help="con prioridad baja, para seguir usando el PC")
    ap.add_argument("--total", type=float, default=0, metavar="S", help="segundos como mucho para toda la batería (sin tope)")
    ap.add_argument("--latido", type=float, default=0, metavar="S", help="cada S segundos, qué módulos llevan más de S y por dónde van")
    ap.add_argument("--pila", action="store_true", help="poco antes del tope de un módulo, escribe dónde está cada hilo")
    ap.add_argument("--registros", default="", metavar="CARPETA", help=f"dónde dejar los registros ({OUT})")
    a = ap.parse_args(argv)
    LOW, SEED, PILA = a.baja, a.mezcla, a.pila
    OUT = os.path.abspath(a.registros) if a.registros else OUT
    jobs = a.j if a.j > 0 else (os.cpu_count() or 2)
    mods = modules(a.modulos)
    if a.fallos:
        old = _load(os.path.join(OUT, LAST))
        mods = [m for m in mods if m in old and verdict(old[m]) != OK]
        if not mods:
            print("La última vez no falló nada.")
            return 0
    load = busy()
    if load > 40:
        print(f"Aviso: el PC ya está ocupado al {load} %. Los tiempos no valen para comparar.")
    times = _load(os.path.join(OUT, TIMES))
    t0 = time.monotonic()
    print(f"{len(mods)} módulos, {jobs} a la vez" + (f", {a.total / 60:.0f} min como mucho" if a.total else ""), flush=True)
    res = run_all(mods, jobs, a.ventanas, a.max, new_folder(OUT), times, detail=a.detalle, plat=a.plataforma,
                  say=lambda s: print(s, flush=True), total=a.total, beat=a.latido)
    times = _load(os.path.join(OUT, TIMES))                                      # otra sesión puede haber apuntado los suyos
    times.update({m: d["secs"] for m, d in res.items()})
    for name, d in ((TIMES, times), (LAST, {**(_load(os.path.join(OUT, LAST)) if a.modulos or a.fallos else {}), **res})):
        tmp = os.path.join(OUT, f"{name}.{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        try:
            os.replace(tmp, os.path.join(OUT, name))
        except OSError:                                                          # otra lo está escribiendo: se queda el suyo
            os.remove(tmp)
    print(summary(res, time.monotonic() - t0, a.lentos))
    if a.detalle:
        for m in mods:
            with open(res[m]["log"], encoding="utf-8", errors="replace") as f:
                print(m + " " + f.read().rpartition("TIEMPOS")[2].strip())
    return int(any(verdict(d) not in (OK, "inestable") for d in res.values()))


if __name__ == "__main__":
    sys.exit(main())
