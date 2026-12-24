"""Proceso del motor de sólidos: lo lanza `forms.engine`; nadie lo importa desde PhootFlow.

Lee una línea JSON por trabajo ({id, op, dir}), con sus datos en `dir/in.json`, y contesta con líneas JSON
(`ready`, `progress`, `done`, `failed`); el resultado, en `dir/out.json`. Solo escribe dentro de `dir`. Un fallo de una
operación es un `failed`; si OCCT tumba el proceso, lo nota `forms.engine`.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packages", required=True)
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    # la salida es solo del protocolo: lo que OCCT escriba en la consola va al registro
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n", buffering=1)
    os.dup2(2, 1)

    def say(**kw):
        proto.write(json.dumps(kw, ensure_ascii=False) + "\n")
        proto.flush()

    t = time.perf_counter()
    sys.path.insert(0, a.packages)
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        from forms import occt_assembly as A
        from forms import occt_export as X
        from forms import occt_import as I
        from forms import occt_laser as L
        from forms import occt_ops as O
        from forms import occt_reuse as R
        from forms import occt_sheet as H
        from forms import occt_weld  # noqa: F401 - sus pasos se apuntan solos en `rebuild`
    except Exception as e:                             # noqa: BLE001 - falta una DLL, bloqueado…
        say(event="ready_failed", message=f"{type(e).__name__}: {e}")
        return 1
    say(event="ready", engine="occt", version=O.version(), pid=os.getpid(),
        load_ms=round((time.perf_counter() - t) * 1000))
    ops = {**O.OPS, **I.OPS, **A.OPS, **H.OPS, **X.OPS, **L.OPS}
    if a.test:
        ops.update({**O.TEST_OPS, **I.TEST_OPS})
    for line in sys.stdin:
        try:
            msg = json.loads(line)
            n, op, d = msg["id"], msg["op"], msg["dir"]
        except (ValueError, KeyError, TypeError):
            continue
        try:
            if op not in ops:
                raise ValueError(f"operación desconocida: {op}")
            with open(os.path.join(d, "in.json"), encoding="utf-8") as f:
                data = json.load(f)
            t = time.perf_counter()
            halt = os.path.join(d, "stop")                     # dejarlo a medias sin parar el proceso, que perdería lo que ya sabe
            R.stop = lambda: os.path.exists(halt)
            out = ops[op](data, d, lambda v, s="": say(id=n, event="progress", value=v, text=s)) or {}
            out["ms"] = round((time.perf_counter() - t) * 1000, 1)
            part = os.path.join(d, "out.json.part")
            with open(part, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False)
            os.replace(part, os.path.join(d, "out.json"))
            say(id=n, event="done")
        except R.Stopped:
            say(id=n, event="stopped")
        except Exception as e:                         # noqa: BLE001
            say(id=n, event="failed", message=f"{type(e).__name__}: {e}", said=str(e) if type(e) is ValueError else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
