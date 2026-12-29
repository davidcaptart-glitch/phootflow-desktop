"""Rehace los ejemplos de GRAPHICS para Kaggle con la regla de plantillas que se ve (29-12-2026, §9 de
docs/ia_modelo_pequeno.md) y prepara el paquete.

    python tools/rehacer_ejemplos_ia.py --n 450        # rehace el apartado y 450 encargos de Graphics
    python tools/rehacer_ejemplos_ia.py --empaquetar   # añade la práctica de la noche (si hay) y hace el .zip

Va con el interruptor de plantillas encendido (graphics_ai_templates): `templates.list` por medida, las del catálogo
y el profesor que toma la primera sin marcos de foto. Antes copia `subir/` entera a `subir-antes-<día>/` (no la pisa
si ya existe): lo de antes hace falta para comparar. De los archivos de antes se quedan solo los encargos de FLOW y
VECTOR, con su nombre y su número, para que Kaggle los siga contando como vistos. Los de Graphics rehechos van en
`entrenar-rehecho-<día>.jsonl`. Solo procesador, con prioridad baja; nada sale del equipo.
"""
import json
import os
import shutil
import sys
import time
import zipfile

os.environ["PHOOTFLOW_IA_PLANTILLAS"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def _arg(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def _low_priority() -> None:
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # por debajo de lo normal
        else:
            os.nice(10)
    except Exception:  # noqa: BLE001
        pass


def module_of(row: dict) -> str:
    names = " ".join(t["function"]["name"] for t in row.get("tools") or [])
    return "flow" if "flow__" in names else "vector" if "vector__" in names else "graphics"


def pack(base: str, up: str, day: str) -> str:
    """La práctica de la noche (la más nueva de `practica/`) a `subir/` y el .zip para Kaggle."""
    prac = os.path.join(base, "practica")
    if os.path.isdir(prac):
        for d in sorted(os.listdir(prac))[-1:]:
            for f in os.listdir(os.path.join(prac, d)):
                if f.startswith("entrenar-practica-") and f.endswith(".jsonl"):
                    shutil.copy2(os.path.join(prac, d, f), os.path.join(up, f))
    zpath = os.path.join(base, f"subir-{day}.zip")
    with zipfile.ZipFile(zpath + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(os.listdir(up)):
            if f.endswith(".jsonl"):
                z.write(os.path.join(up, f), f)
    os.replace(zpath + ".part", zpath)
    return zpath


def main(argv) -> int:
    _low_priority()
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import graphics_ai_templates as AT
    AT.set_on(True)
    from ai_system.train import build as B
    from ai_system.train import daily as D
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    base = D.folder(cfg)
    up = os.path.join(base, "subir")
    day = time.strftime("%Y-%m-%d")
    if "--empaquetar" in argv:
        z = pack(base, up, day)
        print("Paquete:", z, f"{os.path.getsize(z) / 1e6:.1f} MB", sorted(f for f in os.listdir(up)))
        return 0
    n = int(_arg(argv, "--n", "450"))
    keep = os.path.join(base, f"subir-antes-{day}")
    if not os.path.isdir(keep):
        shutil.copytree(up, keep)
    print("Lo de antes, en", keep, flush=True)

    def show(i, *_a):
        print(f"  {i}", end="", flush=True)
    held = B.generate(D.APARTADO_N, seed=D.APARTADO_SEED, on_item=show)
    D._write_jsonl(os.path.join(up, D.APARTADO), held["examples"])
    print(f"\nApartado: {held['report']['errands']} encargos, {held['report']['examples']} turnos", flush=True)
    res = B.generate(n, seed=int(day.replace("-", "")) % 1_000_003, avoid=D.asks(held["examples"]), on_item=show)
    D._write_jsonl(os.path.join(up, f"entrenar-rehecho-{day}.jsonl"), res["examples"])
    with open(os.path.join(base, f"informe-ejemplos-rehecho-{day}.md"), "w", encoding="utf-8") as f:
        f.write(B.report_md(res["report"]))
    print(f"\nGraphics rehecho: {res['report']['errands']} encargos, {res['report']['examples']} turnos", flush=True)
    for f in sorted(os.listdir(keep)):
        if not (f.startswith("entrenar-") and f.endswith(".jsonl")) or f.startswith(("entrenar-rehecho-", "entrenar-practica-")):
            continue
        rows = [r for r in D._read_jsonl(os.path.join(keep, f)) if module_of(r) != "graphics"]
        if rows:
            D._write_jsonl(os.path.join(up, f), rows)
        elif os.path.exists(os.path.join(up, f)):
            os.remove(os.path.join(up, f))
        print(f"{f}: quedan {len({r['errand'] for r in rows})} encargos de FLOW y VECTOR", flush=True)
    z = pack(base, up, day)
    print("Paquete:", z, f"{os.path.getsize(z) / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
