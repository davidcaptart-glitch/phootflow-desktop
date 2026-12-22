"""El banco fijo de 30 encargos (D-259): la misma nota para la IA del equipo y para Haiku, Luna o DeepSeek.

`assets/ai/baterias/banco_graphics.json` = 30 encargos inventados en español, de nivel 1 (todo dicho) a 5 (varias
páginas, cosas que no puede hacer, órdenes metidas en el texto). Cada uno se pasa de principio a fin con
`battery.run_case` (las respuestas del guion) y se puntúa sin nadie:

- **termina** (llega a «para validar»): 40;
- **cumple lo pedido** (`battery.judge`: medida, textos, preguntas, lo que dice que no puede): 30;
- **comprobación**: 15 − 5 por error de `doc.check` − 1 por aviso (mínimo 0);
- **llamadas**: 15 − 3 por llamada mal hecha o fallida (mínimo 0).

Además se apunta el tiempo trabajando, los pasos, lo gastado y, con la IA del equipo, la memoria del servidor. La nota
total es la media sobre 100. Con ella se decide si hace falta afinar el modelo y se rehacen los mínimos de
`local_check.MINIMUMS`. Los informes van a `%APPDATA%\\PhootFlow\\ia\\bancos\\`.
"""
from __future__ import annotations

import json
import os
import time

from ai_system import battery as BT

NAME = "banco_graphics"


def load() -> dict:
    with open(os.path.join(BT.DIR, NAME + ".json"), encoding="utf-8") as f:
        return json.load(f)


def score(r: dict) -> int:
    pts = 40 if r.get("state") == "awaiting_validation" else 0
    pts += 30 if r.get("ok") else 0
    pts += max(0, 15 - 5 * r.get("check_errors", 0) - r.get("check_warnings", 0)) if pts else 0
    pts += max(0, 15 - 3 * r.get("bad_calls", 0)) if pts else 0
    return pts


def run(cfg_dir: str, provider, only=None, levels=None, on_case=None, memory=None) -> dict:
    """Pasa el banco (o los `only` / `levels` pedidos). `memory()` = MB del servidor local (o None)."""
    cases = [c for c in load()["cases"] if (not only or c["id"] in only) and (not levels or c["level"] in levels)]
    out = []
    for c in cases:
        t0 = time.time()
        try:
            r = BT.run_case(cfg_dir, c, provider)
        except Exception as e:  # noqa: BLE001
            r = {"id": c["id"], "ok": False, "why": [f"se cayó: {type(e).__name__}: {e}"[:200]], "state": "crashed"}
        r["level"] = c["level"]
        r["wall"] = round(time.time() - t0, 1)
        r["memory_mb"] = round(memory(), 0) if memory else 0
        r["score"] = score(r)
        out.append(r)
        if on_case:
            on_case(r)
    rep = {"bench": NAME, "provider": provider.id, "model": provider.default_model,
           "when": time.strftime("%Y-%m-%d %H:%M"), "cases": out,
           "score": round(sum(r["score"] for r in out) / max(1, len(out)), 1),
           "finished": sum(1 for r in out if r.get("state") == "awaiting_validation"),
           "passed": sum(1 for r in out if r.get("ok")),
           "bad_calls": sum(r.get("bad_calls", 0) for r in out),
           "warnings": sum(r.get("check_warnings", 0) for r in out),
           "seconds": round(sum(r.get("wall", 0) for r in out), 1),
           "spent": round(sum(r.get("spent", 0.0) for r in out), 4),
           "by_level": {}}
    for lv in sorted({r["level"] for r in out}):
        rs = [r for r in out if r["level"] == lv]
        rep["by_level"][lv] = round(sum(r["score"] for r in rs) / len(rs), 1)
    return rep


def save(cfg_dir: str, rep: dict) -> str:
    d = os.path.join(cfg_dir, "ia", "bancos")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{rep['provider']}-{rep['model']}-{time.strftime('%Y%m%d-%H%M')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    return path


def report_md(rep: dict) -> str:
    lines = [f"# Banco de encargos · {rep['provider']} · {rep['model']} · {rep['when']}", "",
             f"**Nota: {rep['score']} / 100** · terminados {rep['finished']}/{len(rep['cases'])} · cumplen "
             f"{rep['passed']} · llamadas mal {rep['bad_calls']} · avisos {rep['warnings']} · "
             f"{rep['seconds']} s · {rep['spent']} US$", "",
             "Por nivel: " + " · ".join(f"{k}: {v}" for k, v in rep["by_level"].items()), "",
             "| Encargo | Nivel | Nota | Termina | Medida | Llamadas mal | Avisos | Tiempo | Memoria | Por qué |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["cases"]:
        lines.append(f"| {r['id']} | {r['level']} | {r['score']} | {'sí' if r.get('state') == 'awaiting_validation' else 'no'}"
                     f" | {r.get('size', '')} | {r.get('bad_calls', 0)} | {r.get('check_warnings', 0)} | "
                     f"{r.get('wall', 0)} s | {r.get('memory_mb', 0):.0f} MB | {'; '.join(r.get('why', []))[:160]} |")
    return "\n".join(lines) + "\n"
