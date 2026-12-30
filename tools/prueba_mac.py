"""PhootFlow en los Mac de GitHub (D-470, D-471): qué no se instala, qué no se importa y qué pruebas fallan, por causa.

    python tools/prueba_mac.py instalar                # cada requisito por separado; lo que falla se apunta y se sigue
    python tools/prueba_mac.py importar                # cada módulo, en su propio proceso
    python tools/prueba_mac.py pruebas 0 4 <registros> # el trozo 0 de 4 de la batería, sin pantalla
    python tools/prueba_mac.py resumen <carpeta>       # junta lo de todos los trozos en Markdown

Solo mira: no cambia nada ni para en el primer fallo. Los resultados van a `mac_resultados/`. Lo lanza a mano
`.github/workflows/pruebas_mac.yml`; el resultado se guarda en `docs/hoja_de_ruta/mac.md`."""
from __future__ import annotations

import collections
import concurrent.futures as cf
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "mac_resultados")
ERR = re.compile(r"^(?:[\w.]+\.)?(\w*(?:Error|Exception|Interrupt|Expired|NotFound))(?::\s*(.*))?$")
WIN = re.compile(r"winreg|windll|WinDLL|win32|startfile|msvcrt|winrt|WINDIR|wintypes|DPAPI|\bctypes\b.*attribute|"
                 r"creationflags|STARTUPINFO|powershell|cmd\.exe|HKEY|\.exe\b", re.I)


def _save(name: str, data) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def _last(text: str) -> str:
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return next((x for x in reversed(lines) if ERR.match(x) or x.startswith("ERROR")), lines[-1] if lines else "")[:300]


def requirements() -> list[tuple[str, bool]]:
    out = []
    for name, nodeps in (("requirements.txt", False), ("requirements-nodeps.txt", True)):
        with open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if line:
                    out.append((line, nodeps))
    return out


def install() -> None:
    bad = {}
    for req, nodeps in requirements():
        cmd = [sys.executable, "-m", "pip", "install", "--only-binary", ":all:", *(["--no-deps"] if nodeps else []), req]
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        print("bien " if r.returncode == 0 else "NO   ", req, flush=True)
        if r.returncode:
            bad[req] = _last(r.stderr)
    _save("instalar.json", {"total": len(requirements()), "fallan": bad})


def modules() -> list[str]:
    tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    out = []
    for p in tracked:
        if p.startswith(("tests/", "tools/", "admin_licencias")) or p.endswith("__main__.py"):
            continue
        parts = p[:-3].split("/")
        if len(parts) > 1 and not os.path.exists(os.path.join(ROOT, *parts[:-1], "__init__.py")):
            continue
        out.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return sorted(set(out))


def _import(m: str) -> tuple[str, str]:
    try:
        r = subprocess.run([sys.executable, "-c", f"import importlib; importlib.import_module({m!r})"], cwd=ROOT,
                           capture_output=True, text=True, errors="replace", timeout=180)
    except subprocess.TimeoutExpired:
        return m, "no acaba en 3 min"
    return m, "" if r.returncode == 0 else (_last(r.stderr) or f"sale con {r.returncode}")


def imports() -> None:
    mods = modules()
    with cf.ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        res = dict(ex.map(_import, mods))
    bad = {m: e for m, e in res.items() if e}
    print(f"{len(mods) - len(bad)} de {len(mods)} se importan")
    _save("importar.json", {"total": len(mods), "fallan": bad})


def tests(i: int, n: int, logs: str, only: list[str] | None = None) -> int:
    """`only`: estos módulos y no toda la batería (`tools/motor_mac.py`)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import bateria
    every = only or bateria.modules()
    r = subprocess.run([sys.executable, "tools/bateria.py", "-j", "0", "--plataforma", "offscreen", "--max", "400",
                        "--total", "4500", "--latido", "120", "--pila", "--registros", logs, *every[i::n]], cwd=ROOT)
    try:
        with open(os.path.join(logs, bateria.LAST), encoding="utf-8") as f:
            last = json.load(f)
    except (OSError, ValueError):
        last = {}
    out = {}
    for m in every[i::n]:
        d = last.get(m) or {}
        errors, ran, skipped = [], 0, 0
        for p in sorted(glob.glob(os.path.join(logs, "**", m + ".log"), recursive=True))[-1:]:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            k = re.findall(r"^Ran (\d+) tests?", text, re.M)
            ran = int(k[-1]) if k else 0
            k = re.findall(r"skipped=(\d+)", text)
            skipped = int(k[-1]) if k else 0
            for block in re.split(r"^={60,}$", text, flags=re.M)[1:]:
                head = re.search(r"^(?:ERROR|FAIL): (\S+)", block, re.M)
                why = [x.strip() for x in block.splitlines() if ERR.match(x.strip())]
                if head:
                    errors.append([head[1], (why[-1] if why else "")[:300]])
        out[m] = {"estado": d.get("state") or d.get("estado") or "sin pasar", "pruebas": ran, "saltadas": skipped, "errores": errors}
    _save(f"pruebas_{i}.json", out)
    return r.returncode


def cause(e: str) -> str:
    """Una causa por la que agrupar: lo propio de Windows, lo que falta instalar, los archivos y el resto por su error."""
    if WIN.search(e):
        return "Usa algo que solo existe en Windows"
    m = re.search(r"No module named '([\w.]+)'", e)
    if m:
        return f"Falta la librería o el módulo «{m[1].split('.')[0]}»"
    if re.search(r"\\|[A-Z]:/|/Users/|/private/var|No such file", e):
        return "Rutas o archivos distintos en Mac"
    k = ERR.match(e)
    return {"AssertionError": "Da otro resultado que en Windows"}.get(k[1], k[1]) if k else "Otra"


def summary(folder: str) -> str:
    def load(name):
        out = []
        for p in sorted(glob.glob(os.path.join(folder, "**", name), recursive=True)):
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
        return out
    lines = ["# PhootFlow en los Mac de GitHub", ""]
    for d in load("instalar.json")[:1]:
        lines += [f"## Librerías: {d['total'] - len(d['fallan'])} de {d['total']} se instalan", ""]
        lines += [f"- `{k}`: {v}" for k, v in d["fallan"].items()] + [""]
    for d in load("importar.json")[:1]:
        lines += [f"## Módulos: {d['total'] - len(d['fallan'])} de {d['total']} se importan", ""]
        by = collections.defaultdict(list)
        for m, e in d["fallan"].items():
            by[e].append(m)
        for e, ms in sorted(by.items(), key=lambda x: -len(x[1])):
            lines.append(f"- {len(ms)} · `{e[:160]}`: {', '.join(ms[:12])}{'…' if len(ms) > 12 else ''}")
        lines.append("")
    res = {}
    for d in load("pruebas_*.json"):
        res.update(d)
    if res:
        states = collections.Counter(v["estado"] for v in res.values())
        ran, bad = sum(v["pruebas"] for v in res.values()), sum(len(v["errores"]) for v in res.values())
        skipped = sum(v.get("saltadas", 0) for v in res.values())
        lines += [f"## Pruebas: {ran - bad - skipped} de {ran} pasan" + (f" y {skipped} se saltan" if skipped else ""), "",
                  "Módulos de pruebas: " + ", ".join(f"{n} {s}" for s, n in states.most_common()) + ".", ""]
        by = collections.defaultdict(list)
        for m, v in res.items():
            for name, e in v["errores"]:
                by[cause(e)].append((m, name, e))
        for c, xs in sorted(by.items(), key=lambda x: -len(x[1])):
            lines.append(f"### {len(xs)} · {c}")
            top = collections.Counter(e[:150] for _m, _n, e in xs).most_common(6)
            lines += [f"- {n}× `{e}`" for e, n in top]
            ms = collections.Counter(m for m, _n, _e in xs)
            lines += ["- En: " + ", ".join(f"{m} ({n})" for m, n in ms.most_common(15)) + ("…" if len(ms) > 15 else ""), ""]
        odd = [f"{m} ({v['estado']})" for m, v in res.items() if not v["errores"] and v["estado"] != "bien"]
        if odd:
            lines += ["### Sin detalle", "- " + ", ".join(sorted(odd)), ""]
    return "\n".join(lines) + "\n"


def main(a: list[str]) -> int:
    if a[:1] == ["instalar"]:
        install()
    elif a[:1] == ["importar"]:
        imports()
    elif a[:1] == ["pruebas"] and len(a) == 4:
        return tests(int(a[1]), int(a[2]), a[3])
    elif a[:1] == ["resumen"] and len(a) == 2:
        sys.stdout.write(summary(a[1]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
