"""Revisa la carpeta de capturas de PhootFlow antes de enseñarla fuera. Solo mira: no cambia, mueve ni borra nada (salvo con `ordenar`).

    python tools/revisar_capturas.py [carpeta] [informe=<ruta.md>] [leer] [solo=Vector,Edits]

Por módulo: cada pantalla de noche y de día, las principales a 1366, el índice completo, lo guardado antes del último cambio visible del módulo,
repetidas y nombres que se rompen al comprimir o al pasar a otro equipo (tildes, eñes, signos). `leer`: además lee el texto de cada captura con el lector
de Windows (en el equipo, sin internet) y dice dónde sale una ruta, un correo o un nombre de `PRIVATE`; en Mac no hay lector y lo dice.
`ordenar solo=<módulos>`: pone los nombres sin tildes ni signos y a las de 1366 el número de su pantalla, también en el índice; nunca pisa otra.
Por defecto, «PhootFlow Capturas», junto al programa."""
import csv
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(os.path.dirname(ROOT), "PhootFlow Capturas")
HEAD = ["archivo", "entorno", "modulo", "pantalla", "aspecto", "tamaño", "qué se hace aquí", "estado"]
NAME = re.compile(r"^(\d+[a-z]?)_(.+)_(noche|dia)(_1366)?\.png$")
# lo que se ve de cada módulo: si cambia después de la captura, la captura puede estar vieja
SEEN = {
    "Forms": ["forms_*.py", "forms/*_ui.py"], "Impresion3D": ["print3d/*_ui.py", "print3d/view.py", "print3d/pages.py", "print3d/home.py", "print3d/stage.py",
                                                          "print3d/cards.py", "print3d/tray_ui.py"],
    "Render": ["render_*.py"], "Sculpt": ["sculpt_*.py"],
    "Clave": ["usuario_clave_ui.py"], "Mascota": ["assistant_*.py", "mascots_ui.py"], "Usuario": ["usuario_ui.py", "usuario_cuenta_ui.py"],
    "Pantallas": ["shell_welcome*.py", "diary_ui.py", "library_ui.py", "library_frame.py", "library_cloud_ui.py", "app_settings_ui.py", "academy/ui/*.py",
                  "recent_works_ui.py", "collab_ui.py", "history_ui.py", "share_ui.py", "ai_order_ui.py"],
    "Brand": ["brand_studio/*.py"], "DTF": ["dtf/*_ui.py", "dtf/view.py"], "Edits": ["edits.py", "edits_ui.py", "edits_frame*.py", "edits_layout.py", "edits_*_ui.py"],
    "Engraving": ["engraving/*page.py", "engraving/view.py", "engraving/designer.py", "engraving/design_stage.py"],
    "Graphics": ["graphics.py", "graphics_view*.py", "graphics_home.py", "graphics_frame*.py", "graphics_layout.py", "graphics_*_ui.py", "graphics_dialogs.py",
                 "graphics_widgets.py"],
    "Illustration": ["illustration/view.py", "illustration/*page.py"], "Signage": ["signage/*page.py", "signage/view.py", "signage/page_kit.py"],
    "Tattoo": ["tattoo/*_ui.py", "tattoo/view.py", "tattoo/stage.py"], "Tattoo/Historial del cliente": ["tattoo/client_ui.py"],
    "Vector": ["vector.py", "vector_studio.py", "vector_frame*.py", "vector_layout.py", "vector_*_ui.py", "vector_hooks.py", "vector_dibujo.py"],
    "Vector DWG": ["vector_technical_dxf_ui.py"],
    "Celebration": ["celebration/*view.py", "celebration/*_ui.py"], "Directo": ["live/*view.py", "live/ui_kit.py"], "Live": ["live/*view.py", "live/ui_kit.py"],
    "Events": ["events_frame*.py", "events_layout.py", "events_*_ui.py", "events_pick_pages.py", "review*.py", "session_setup_ui.py"],
    "Flow": ["flow.py", "flow_frame*.py", "flow_home.py", "flow_layout.py", "flow_*_ui.py", "flow_extras.py"],
    "Food": ["food/*view.py"], "Nightlife": ["nightlife/*view.py", "nightlife/*_ui.py"], "Portrait": ["portrait/*view.py", "portrait/*_ui.py"],
    "Product": ["product/*view.py", "product/*_ui.py"], "RealEstate": ["realestate/*view.py", "realestate/*_ui.py"], "Sports": ["sports/*view.py", "sports/*_ui.py"],
    "Studio": ["studio.py", "studio_frame*.py", "studio_layout.py", "studio_*_ui.py"], "Fashion": ["fashion.py", "fashion_frame*.py", "fashion_layout.py", "fashion_*_ui.py"],
    "Jewelry": ["jewelry/*page.py", "jewelry/pages.py", "jewelry/view.py", "jewelry/ui_kit.py"],
}
SPACES = ["workspaces/view_kit.py", "workspaces/view_layout.py", "workspaces/photo_grid.py", "workspaces/photowall.py", "workspaces/cards.py", "workspaces/wall.py"]
COMMON = ["theme.py", "shell_frame*.py", "shell_buttons.py", "icons.py"]
IN_SPACE = {"Celebration", "Food", "Nightlife", "Portrait", "Product", "RealEstate", "Sports", "Brand", "DTF", "Engraving", "Illustration", "Signage", "Tattoo",
            "Jewelry", "Directo", "Live"}
PRIVATE = [r"[\w.+-]+@(?!example|[\w-]+\.example)[\w-]+\.\w{2,}", r"[A-Z]:[\\/]Users(?![\\/]Pub[lI]ic)", r"[A-Z]:[\\/]Proyectos", r"dfran", r"captart", r"AppData"]


def plain(name: str) -> str:
    """El nombre sin tildes ni signos: el mismo en cualquier equipo y dentro de un ZIP."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"_+", "_", re.sub(r"[^\w.\- ]", "", s))


def tidy_names(names: list) -> dict:
    """{nombre: nombre nuevo} de los que cambian: sin tildes ni signos, y las de 1366 con el número que tiene esa pantalla a 1920."""
    big = {}
    for n in names:
        if (m := NAME.match(plain(n))) and not m[4]:
            big.setdefault(m[2], set()).add(m[1])
    out = {}
    for n in names:
        new, m = plain(n), NAME.match(plain(n))
        nums = big.get(m[2], set()) if m else set()
        if m and m[4] and len(nums) == 1 and m[1] not in nums:
            new = f"{next(iter(nums))}_{m[2]}_{m[3]}{m[4]}.png"
        if new != n:
            out[n] = new
    after = [out.get(n, n).lower() for n in names]
    return {a: b for a, b in out.items() if after.count(b.lower()) == 1}


def tidy(folder: str) -> int:
    names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.png")))
    todo = tidy_names(names)
    if not todo:
        return 0
    rows, _bad = read_index(folder)
    for a in todo:                                       # en dos pasos: el nombre nuevo de una puede ser el de antes de otra
        os.rename(os.path.join(folder, a), os.path.join(folder, a + ".mover"))
    for a, b in todo.items():
        os.rename(os.path.join(folder, a + ".mover"), os.path.join(folder, b))
    tmp = os.path.join(folder, "indice.csv.nuevo")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(HEAD)
        w.writerows(sorted([todo.get(r["archivo"], r["archivo"]), *[r.get(k, "") for k in HEAD[1:]]] for r in rows))
    os.replace(tmp, os.path.join(folder, "indice.csv"))
    return len(todo)


def commits(patterns: list, since: float) -> list:
    """[(cuándo, título)] de los cambios guardados después de `since` en esos archivos."""
    if not patterns:
        return []
    out = subprocess.run(["git", "log", f"--since=@{int(since)}", "--format=%ct|%s", "--", *[":(glob)" + p for p in patterns]], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8").stdout
    return [(int(a), b) for a, _x, b in (ln.partition("|") for ln in out.splitlines()) if a.isdigit()]


def read_index(folder: str) -> tuple:
    """(filas, avisos) de indice.csv."""
    path = os.path.join(folder, "indice.csv")
    if not os.path.isfile(path):
        return [], ["no tiene indice.csv"]
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        text = f.read()
    rows = list(csv.reader(text.splitlines(), delimiter=";"))
    bad = []
    if not rows or rows[0] != HEAD:
        bad.append("la cabecera del índice no es la acordada")
    if "\ufffd" in text:
        bad.append("el índice tiene letras rotas")
    return [dict(zip(HEAD, r)) for r in rows[1:] if r], bad


def check(folder: str, module: str) -> dict:
    """Lo que hay que mirar de un módulo: {total, screens, notes: [frases], old: [(cuándo, título)], oldest}."""
    pngs = sorted(os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.png")))
    rows, notes = read_index(folder)
    have, small, odd = {}, 0, []
    for n in pngs:
        m = NAME.match(n)
        if not m:
            odd.append(n)
            continue
        small += bool(m[4])
        have.setdefault((m[1], m[2]), set()).add(m[3] + (m[4] or ""))
    loose = [f"{a}_{b}" for (a, b), v in have.items() if not v & {"dia", "noche"}]
    if loose:
        notes.append(f"a 1366 con un número que no es el de su pantalla: {', '.join(loose[:4])}{'…' if len(loose) > 4 else ''} ({len(loose)})")
        have = {k: v for k, v in have.items() if v & {"dia", "noche"}}
    for what, miss in (("día", "dia"), ("noche", "noche")):
        lost = [f"{a}_{b}" for (a, b), v in have.items() if miss not in v]
        if lost:
            notes.append(f"sin {what}: {', '.join(lost[:8])}{'…' if len(lost) > 8 else ''} ({len(lost)})")
    if not small:
        notes.append("ninguna a 1366")
    if odd:
        notes.append(f"nombre fuera de la norma: {', '.join(odd[:5])} ({len(odd)})")
    listed = [r.get("archivo", "") for r in rows]
    for title, some in (("sin fila en el índice", sorted(set(pngs) - set(listed))), ("en el índice y sin archivo", sorted(set(listed) - set(pngs))),
                        ("dos veces en el índice", sorted({x for x in listed if listed.count(x) > 1})),
                        ("sin explicar qué se hace", [r["archivo"] for r in rows if len(r.get("qué se hace aquí", "")) < 4]),
                        ("nombre que se rompe fuera (tildes o signos)", [n for n in pngs if plain(n) != n])):
        if some:
            notes.append(f"{title}: {', '.join(some[:4])}{'…' if len(some) > 4 else ''} ({len(some)})")
    states = {r.get("estado", "") for r in rows} - {"cerrada"}
    if states:
        notes.append("estado: " + ", ".join(sorted(states)))
    same = {}
    for n in pngs:
        with open(os.path.join(folder, n), "rb") as f:
            same.setdefault(hashlib.sha256(f.read()).hexdigest(), []).append(n)
    for g in same.values():
        if len(g) > 1:
            notes.append("la misma imagen: " + " = ".join(g))
    oldest = min((os.path.getmtime(os.path.join(folder, n)) for n in pngs), default=0)
    pats = SEEN.get(module, []) + (SPACES if module.split("/")[0] in IN_SPACE else [])
    if module not in SEEN:
        notes.append("no sé qué archivos son los de este módulo (falta en SEEN)")
    return {"total": len(pngs), "screens": len(have), "small": small, "notes": notes, "old": commits(pats, oldest) if pngs else [], "oldest": oldest}


OCR = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Wait-Op($op,$type){$t=$m.MakeGenericMethod($type).Invoke($null,@($op));$t.Wait();$t.Result}
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$out=New-Object System.IO.StreamWriter($args[1],$false,(New-Object System.Text.UTF8Encoding($false)))
foreach($p in [System.IO.File]::ReadAllLines($args[0])){
  $f=Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
  $s=Wait-Op ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $d=Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $b=Wait-Op ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $r=Wait-Op ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
  $out.WriteLine($p+"`t"+($r.Text -replace "[\r\n\t]"," ")); $s.Dispose(); $b.Dispose()
}
$out.Close()
"""


def read_text(paths: list) -> dict | None:
    """{ruta: texto} con el lector de Windows; None si aquí no lo hay."""
    if sys.platform != "win32":
        return None
    tmp = tempfile.mkdtemp(prefix="leer_")
    ps, src, dst = (os.path.join(tmp, n) for n in ("leer.ps1", "lista.txt", "texto.txt"))
    try:
        with open(ps, "w", encoding="utf-8-sig") as f:
            f.write(OCR)
        with open(src, "w", encoding="utf-8") as f:
            f.write("\n".join(paths))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps, src, dst], capture_output=True, text=True, errors="replace")
        if r.returncode or not os.path.isfile(dst):
            print("No se han podido leer:", r.stderr[-300:])
            return None
        with open(dst, encoding="utf-8") as f:
            return dict(ln.rstrip("\n").split("\t", 1) for ln in f if "\t" in ln)
    finally:
        for p in (ps, src, dst):
            if os.path.isfile(p):
                os.remove(p)
        os.rmdir(tmp)


def private(text: str) -> list:
    return sorted({m.group(0) for p in PRIVATE for m in re.finditer(p, text, re.I)})


def main(argv: list) -> int:
    base = next((a for a in argv if os.path.isdir(a)), FOLDER)
    opts = dict(a.split("=", 1) for a in argv if "=" in a)
    only = {x for x in opts.get("solo", "").split(",") if x}
    when = lambda t: time.strftime("%d/%m %H:%M", time.localtime(t))                     # noqa: E731
    out, bad, total, everything = [], 0, 0, []
    for folder, dirs, files in sorted(os.walk(base)):
        dirs.sort()
        rel = os.path.relpath(folder, base).replace("\\", "/")
        if not any(f.lower().endswith((".png", ".csv")) for f in files):
            if not dirs:
                out.append(f"- **{rel}**: carpeta vacía")
            continue
        module = rel.split("/", 1)[-1]
        if only and module not in only:
            continue
        if "ordenar" in argv and only:
            print(f"{rel}: {tidy(folder)} nombres cambiados")
        c = check(folder, module)
        total += c["total"]
        everything += [os.path.join(folder, f) for f in sorted(files) if f.endswith(".png")]
        extra = [f for f in files if not f.endswith(".png") and f != "indice.csv"]
        if extra:
            c["notes"].append("sobra: " + ", ".join(extra[:5]))
        lines = [f"  - {n}" for n in c["notes"]]
        if c["old"]:
            lines.append(f"  - puede estar vieja: {len(c['old'])} cambio(s) desde la más antigua ({when(c['oldest'])})")
            lines += [f"    - {when(t)} · {s[:150]}" for t, s in c["old"][:6]]
        bad += bool(lines)
        out += [f"- **{rel}**: {c['screens']} pantallas, {c['total']} capturas, {c['small']} a 1366" + ("" if lines else " · bien"), *lines]
    if "leer" in argv:
        texts = read_text([os.path.abspath(p) for p in everything])
        out += ["", "## Datos personales"]
        if texts is None:
            out.append("- Sin mirar: aquí no hay lector de texto.")
        else:
            hits = [(p, private(t)) for p, t in texts.items() if private(t)]
            out += [f"- {os.path.relpath(p, base)}: {', '.join(h)}" for p, h in hits] or [f"- Ninguno a la vista en {len(texts)} capturas leídas."]
            if opts.get("textos"):
                with open(opts["textos"], "w", encoding="utf-8") as f:
                    json.dump({os.path.relpath(p, base): t for p, t in texts.items()}, f, ensure_ascii=False, indent=0)
    common = commits(COMMON, time.time() - 86400 * 2)
    text = "\n".join([f"# Capturas: {total} en {base if base != FOLDER else os.path.basename(base)}", "", *out, "",
                      "## Cambios comunes de los dos últimos días (pueden verse en todas)", *[f"- {when(t)} · {s[:150]}" for t, s in common[:15]]])
    print(text)
    if opts.get("informe"):
        with open(opts["informe"], "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
