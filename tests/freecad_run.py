"""FreeCAD de verdad, sin ventana, para probar lo que se le escribe. No es parte de PhootFlow: se busca en `PHOOTFLOW_FREECAD` (la ruta de
`freecadcmd`) y, sin él, estas pruebas se saltan. Sus ajustes van a una carpeta temporal: no toca los del usuario."""
import json
import os
import subprocess
import tempfile

CMD = os.environ.get("PHOOTFLOW_FREECAD", "")
HAS = os.path.isfile(CMD)
WHY = "falta FreeCAD (PHOOTFLOW_FREECAD)"

_JOB = '''
import json, os, sys, traceback
import FreeCAD as App, Part
job = json.load(open(r"%s", encoding="utf-8"))
out = {"runs": []}
try:
    def make():
        if job["file"]:
            doc = App.openDocument(job["file"])
            seen = doc.Pieza.Shape.copy()
            if job["first"]:
                doc.recompute()
            bad = [o.Label for o in doc.Objects if "Up-to-date" not in o.State]
            return {"doc": doc, "body": doc.Pieza, "ok": not bad or not job["first"], "notes": [o.Label + ": " + o.getStatusString() for o in doc.Objects if o.Label in bad],
                    "seen": seen.Volume}
        space = {"__name__": "guion"}
        exec(compile(open(job["script"], encoding="utf-8").read(), "guion", "exec"), space)
        return space["result"]
    r = make()
    out.update(ok=r["ok"], notes=r["notes"], version=App.Version()[:3], seen=r.get("seen"), kinds=[o.TypeId for o in r["doc"].Objects])
    for n, change in enumerate([[]] + job["changes"]):
        if n and job["fresh"]:
            App.closeDocument(r["doc"].Name)
            r = make()
        for what, name, value in change:
            if what == "param":
                r["doc"].Medidas.set(r["doc"].Medidas.getCellFromAlias(name), repr(value))
            else:
                r["doc"].getObject(what).setDatum(name, App.Units.Quantity(value, App.Units.Length))
        r["doc"].recompute()
        s = r["body"].Shape if r["body"] else r["doc"].getObject("Forma_exacta").Shape
        path = os.path.join(job["dir"], "sale-%%d.step" %% n)
        s.exportStep(path)
        out["runs"].append({"path": path, "volume": s.Volume, "valid": s.isValid(), "bad": [o.Label for o in r["doc"].Objects if "Invalid" in o.State]})
    r["doc"].saveAs(os.path.join(job["dir"], "guardada.FCStd"))
except Exception:
    out["error"] = traceback.format_exc()
json.dump(out, open(os.path.join(job["dir"], "sale.json"), "w", encoding="utf-8"))
'''


def run(text: str = "", changes=(), seconds: float = 300.0, fresh: bool = False, file: str = "", first: bool = True) -> dict:
    """Ejecuta un guion, aplica cada cambio ([["param", alias, valor] | [croquis, cota, valor]…]) y deja la pieza de cada vez en STEP.
    `fresh` = cada cambio, sobre la pieza recién hecha en vez de sobre el anterior.
    `file` = abrir ese `.FCStd` en vez de ejecutar un guion; `first` = pulsar Actualizar al abrir, antes de cambiar nada."""
    d = tempfile.mkdtemp(prefix="pf_fc_")
    script, job, drive = (os.path.join(d, n) for n in ("guion.FCMacro", "job.json", "drive.py"))
    with open(script, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with open(job, "w", encoding="utf-8") as f:
        json.dump({"script": script, "changes": [list(c) for c in changes], "dir": d, "fresh": fresh, "file": file, "first": first}, f)
    with open(drive, "w", encoding="utf-8") as f:
        f.write(_JOB % job)
    env = {**os.environ, "FREECAD_USER_HOME": d, "FREECAD_USER_DATA": d, "FREECAD_USER_TEMP": d}
    p = subprocess.run([CMD, drive], capture_output=True, cwd=d, env=env, timeout=seconds, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with open(os.path.join(d, "sale.json"), encoding="utf-8") as f:
            return json.load(f) | {"dir": d}
    except OSError:
        raise AssertionError("FreeCAD no ha contestado: " + (p.stdout + p.stderr).decode("utf-8", "replace")[-800:]) from None
