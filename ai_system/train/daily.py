"""El ciclo diario del modelo propio (D-362), del lado del PC.

Cada día:
1. `prepare(day, …)`:
   - Escribe los **ejemplos nuevos de ese día**, reforzando lo que falló el día anterior: el examen del PC
     (`focus_from_exam`) o el juego apartado de Kaggle (`focus_from_kaggle`).
   - Nunca usa peticiones del examen ni parecidas (`exam.too_close`), ni del juego apartado.
   - Lo deja todo en `<carpeta>/subir/`: lo que se sube a Kaggle como versión nueva del dataset.
2. En Kaggle, el cuaderno en modo «día»:
   - Parte de la mejor versión, aprende con lo nuevo (y un repaso de lo viejo) y se mide con el juego apartado.
   - Se queda con la versión nueva solo si mejora.
   - Deja `informe.json`.
3. `record(informe)` lo apunta en `registro.json`: ejemplos, horas, nota de antes y de después, y si se queda.
   `advice()` avisa si dos días seguidos no mejora y propone qué cambiar, en vez de gastar horas.

Todo inventado por nuestro código (`requests`, `teacher`): ni fotos, ni proyectos, ni datos de David o de clientes,
ni respuestas de otra IA. Sin Qt (salvo `build.generate`, que pasa cada encargo por el motor).
"""
from __future__ import annotations

import json
import os
import shutil
import time
import zipfile

from ai_system import exam as X

APARTADO = "apartado.jsonl"        # juego apartado: fijo, se hace una vez y nunca se entrena con él
APARTADO_N = 40
APARTADO_SEED = 90_001
FLOW_SHARE = 0.3                   # parte de los encargos de cada día que son de FLOW (examen del PC del 24-12-2026:
                                   # con solo Graphics aprendido, Flow se quedaba en bucles)
VECTOR_SHARE = 0.2                 # y de VECTOR (D-381). Graphics sigue siendo la mitad: la nota del apartado, con la
                                   # que se decide si lo aprendido se queda, es solo de Graphics
PER_DAY = 40                       # encargos nuevos por día (≈ 450 turnos: lo que se aprende en ≈ 3,5 h en la T4)
STALL_DAYS = 2


def folder(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "ia", "kaggle")


def _read_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _write_jsonl(path: str, rows) -> None:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def asks(rows) -> list[str]:
    from ai_system.train import build as B
    return [B._ask(r) for r in rows if r.get("step") == 0]


# ------------------------------------------------------------------ qué reforzar
def _tags_of_case(c: dict) -> list[str]:
    ex = c.get("expect", {})
    tags = []
    if ex.get("asked_min"):
        tags.append("vaga")
    if ex.get("says_cannot"):
        tags.append("no-puede")
    if c.get("text", "")[:1].islower():
        tags.append("faltas")
    tags += [s for s in [ex.get("size")] + list(ex.get("size_any", [])) if s]
    return tags


def focus_from_exam(rep: dict, cap: float = 4.0) -> dict:
    """Del informe de `tools/examen_ia.py`: cada encargo no utilizable suma a sus tipos (vaga, no-puede, faltas, su
    medida). Solo se usan los tipos, nunca el texto del examen."""
    by_id = {c["id"]: c for m in X.MODULES for c in X.cases(m)}
    out: dict[str, float] = {}
    for r in rep.get("cases", []):
        c = by_id.get(r.get("id"))
        if c is None or r.get("usable"):
            continue
        for t in _tags_of_case(c):
            out[t] = min(cap, out.get(t, 1.0) + 1.0)
    return out


def focus_from_kaggle(rep: dict, cap: float = 4.0) -> dict:
    """Del `informe.json` del cuaderno: los tipos del juego apartado que salen por debajo de la media, más a menudo."""
    by = (rep.get("apartado") or {}).get("by_tag") or {}
    if not by:
        return {}
    mean = sum(by.values()) / len(by)
    return {t: round(min(cap, 1.0 + 4.0 * (mean - v)), 2) for t, v in by.items() if v < mean}


# ------------------------------------------------------------------ preparar el día
def prepare(cfg_dir: str, day: str = "", n: int = PER_DAY, focus: dict | None = None, on_item=None,
            flow: float = FLOW_SHARE, flow_focus: dict | None = None, vector: float = VECTOR_SHARE) -> dict:
    """Escribe el juego apartado (si no está), los ejemplos de `day` y la carpeta `subir/`. Devuelve qué hay."""
    from ai_system.train import build as B
    day = day or time.strftime("%Y-%m-%d")
    base = folder(cfg_dir)
    up = os.path.join(base, "subir")
    os.makedirs(up, exist_ok=True)
    held = os.path.join(up, APARTADO)
    if not os.path.isfile(held):
        res = B.generate(APARTADO_N, seed=APARTADO_SEED)
        _write_jsonl(held, res["examples"])
    held_asks = asks(_read_jsonl(held))
    old = [os.path.join(up, f) for f in sorted(os.listdir(up)) if f.startswith("entrenar-")]
    old_asks = [a for p in old for a in asks(_read_jsonl(p))]
    seed = int(day.replace("-", "")) % 1_000_003
    res = B.generate(n, seed=seed, focus=focus, avoid=held_asks + old_asks, on_item=on_item, flow=flow,
                     flow_focus=flow_focus, vector=vector)
    path = os.path.join(up, f"entrenar-{day}.jsonl")
    _write_jsonl(path, res["examples"])
    with open(os.path.join(base, f"informe-ejemplos-{day}.md"), "w", encoding="utf-8") as f:
        f.write(B.report_md(res["report"]))
    files = sorted(os.listdir(up))
    zpath = os.path.join(base, f"subir-{day}.zip")          # Kaggle descomprime solo lo que se sube en .zip
    with zipfile.ZipFile(zpath + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files:
            z.write(os.path.join(up, f), f)
    os.replace(zpath + ".part", zpath)
    return {"day": day, "folder": up, "files": files, "new": res["report"]["errands"],
            "turns": res["report"]["examples"], "focus": focus or {}, "zip": zpath,
            "zip_mb": round(os.path.getsize(zpath) / 1e6, 1),
            "mb": round(sum(os.path.getsize(os.path.join(up, f)) for f in files) / 1e6, 1)}


# ------------------------------------------------------------------ registro
def _log_path(cfg_dir: str) -> str:
    return os.path.join(folder(cfg_dir), "registro.json")


def log(cfg_dir: str) -> list[dict]:
    try:
        with open(_log_path(cfg_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def record(cfg_dir: str, kaggle_report: dict, exam_report: dict | None = None) -> dict:
    """Apunta un día: lo que dice el cuaderno y, si se pasó, la nota del examen del PC."""
    rows = log(cfg_dir)
    k = kaggle_report
    ap = k.get("apartado") or {}
    row = {"day": k.get("day") or time.strftime("%Y-%m-%d"), "mode": k.get("mode"),
           "examples_new": k.get("train_new_turns"), "examples_total": k.get("train_turns"),
           "hours": k.get("hours"), "before": k.get("best_before"), "after": ap.get("score"),
           "kept": bool(k.get("kept")), "lora_mb": k.get("lora_mb")}
    if k.get("comparacion"):                      # desde el 25-12-2026: las dos versiones medidas el mismo día, caso a caso
        row["comparison"] = k["comparacion"]
    if ap.get("score_40") is not None:            # la nota en los 40 casos de antes, para seguir la serie
        row["after_40"] = ap["score_40"]
    if exam_report:
        row["exam"] = f"{exam_report.get('usable')}/{exam_report.get('total')}"
    rows = [r for r in rows if r.get("day") != row["day"]] + [row]
    os.makedirs(folder(cfg_dir), exist_ok=True)
    with open(_log_path(cfg_dir), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    return row


def advice(rows: list[dict]) -> str:
    """'' si va bien; si los últimos `STALL_DAYS` días de entrenamiento no mejoraron, qué cambiar."""
    days = [r for r in rows if r.get("mode") == "dia"]
    if len(days) < STALL_DAYS or any(r.get("kept") for r in days[-STALL_DAYS:]):
        return ""
    return (f"{STALL_DAYS} días seguidos sin mejorar en el juego apartado: no merece la pena gastar más horas igual. "
            "Propuestas, por orden: (1) mirar en el informe qué tipos fallan y si el «profesor» los enseña bien "
            "(p. ej. empezar de cero frente a plantilla); (2) bajar el ritmo de aprendizaje a la mitad o entrenar "
            "una sola vuelta; (3) más variedad de peticiones (nuevas formas de pedir y temas) en vez de más de lo "
            "mismo; (4) si el 4B se ha estancado por debajo del 9B de hoy, repetirlo en un equipo alquilado con el 9B.")


def table_md(rows: list[dict]) -> str:
    L = ["| Día | Modo | Ejemplos nuevos | Horas | Antes | Después | Se queda | Examen PC |",
         "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r.get('day')} | {r.get('mode')} | {r.get('examples_new')} | {r.get('hours')} | "
                 f"{r.get('before')} | {r.get('after')} | {'sí' if r.get('kept') else 'no'} | {r.get('exam', '—')} |")
    tip = advice(rows)
    return "\n".join(L) + ("\n\n**" + tip + "**\n" if tip else "\n")


def clean_upload(cfg_dir: str) -> None:
    """Solo para empezar de cero (borra lo preparado, nunca el registro)."""
    shutil.rmtree(os.path.join(folder(cfg_dir), "subir"), ignore_errors=True)
