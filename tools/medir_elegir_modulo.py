"""Mide el acierto de module_cards.route con la batería de tests/data/elegir_modulo.json.

    python tools/medir_elegir_modulo.py            # reglas, sin IA
    python tools/medir_elegir_modulo.py --fallos   # además, cada fallo

Sirve igual para un modelo: `measure(model=fn)` con la función que recibe `model_request` y devuelve su respuesta.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import module_cards as M  # noqa: E402

BATTERY = os.path.join(HERE, "tests", "data", "elegir_modulo.json")


def items() -> list[dict]:
    with open(BATTERY, encoding="utf-8") as f:
        return json.load(f)["items"]


def ent_for(envs):
    if envs is None:
        return None
    import derechos as D
    import entitlements as E
    return E.Entitlements({D.env_grant(e): None for e in envs})


def code(r) -> str:
    """El resultado en el mismo formato que `expect` de la batería."""
    if r.kind == "module":
        return r.module
    if r.kind == "plan":
        return "plan:" + ">".join(s.module for s in r.steps)
    if r.kind == "ask":
        mods = sorted(o.module for o in r.options)
        return "ask:" + ("-".join(mods) if len(mods) == 2 else "*")
    if r.kind in ("soon", "locked"):
        return f"{r.kind}:{r.module}"
    if r.kind == "workspace":                  # «workspace:signage» (abra o no con la licencia)
        return "workspace:" + r.module.removeprefix("ws:")
    return r.kind


def measure(model=None, data=None, new=None) -> dict:
    """`new`: None = todas; 0 = las de afinar; 1 o 2 = la tanda escrita después de afinar (a ciegas)."""
    data = items() if data is None else data
    if new is not None:
        data = [it for it in data if int(it.get("new") or 0) == int(new)]
    per = defaultdict(lambda: [0, 0])
    fails = []
    for it in data:
        r = M.route(it["q"], it.get("ctx"), ent_for(it.get("envs")), model=model)
        got = code(r)
        ok = got == it["expect"] or got in it.get("also", [])
        per[it["cat"]][0] += ok
        per[it["cat"]][1] += 1
        if not ok:
            fails.append((it["q"], it["expect"], got))
    hit = sum(a for a, _ in per.values())
    tot = sum(b for _, b in per.values())
    return {"hit": hit, "total": tot, "rate": hit / tot if tot else 0.0,
            "by_cat": {k: (a, b) for k, (a, b) in sorted(per.items())}, "fails": fails}


def main() -> None:
    res = measure()
    print(f"Acierto sin IA: {res['hit']}/{res['total']} = {res['rate']:.1%}")
    for flag, name in ((0, "usadas para afinar"), (1, "1.ª tanda nueva"), (2, "2.ª tanda nueva, a ciegas"), (3, "3.ª tanda, Edits / Vector / Studio (57 % a ciegas, luego afinada)"), (4, "4.ª tanda, Edits / Vector / Studio, a ciegas"), (5, "5.ª tanda, Flow cartelería y SIGNAGE, a ciegas"), (6, "6.ª tanda, espacios nuevos (TATTOO, DTF, ENGRAVING, BRAND, REAL ESTATE; afinada)")):
        r = measure(new=flag)
        print(f"  {name}: {r['hit']}/{r['total']} = {r['rate']:.1%}")
    for k, (a, b) in res["by_cat"].items():
        print(f"  {k:<10} {a:>3}/{b:<3} {a / b:.0%}")
    if "--fallos" in sys.argv:
        for q, exp, got in res["fails"]:
            print(f"  ✗ «{q}»: esperaba {exp}, sale {got}")


if __name__ == "__main__":
    main()
