"""Práctica de noche del modelo del PC en Graphics (ai_system/train/practice.py): intenta, PhootFlow puntúa y se
guarda lo que sale bien (lo que no, lo arregla el profesor de PhootFlow).

    python tools/practicar_ia.py --modelo C:\\IA\\Qwen3.5-4B-Q8_0.gguf --lora C:\\IA\\mejor-lora-f16.gguf --horas 7
    python tools/practicar_ia.py ... --n 20 --intentos 3
    python tools/practicar_ia.py --cuantos 7          # cuántos encargos caben en 7 horas (sin arrancar nada)

No toca PhootFlow: carpeta temporal, el `llama-server.exe` de siempre (`PHOOTFLOW_IA_LOCAL`) y nada sale del equipo.
Los ejemplos van a %APPDATA%\\PhootFlow\\ia\\kaggle\\practica\\<día>\\ (no a «subir»: juntarlos al dataset lo decide
David). Nunca usa peticiones del examen ni parecidas, ni del juego apartado, ni de días anteriores.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def _arg(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def main(argv) -> int:
    from ai_system.train import practice as PR
    if "--cuantos" in argv:
        h = float(_arg(argv, "--cuantos", "7"))
        for s in (0.1, 0.15, 0.3):
            print(f"{h:g} h, {PR.ATTEMPTS} intentos, si sale bien {s:.0%} de las veces: ≈ {PR.per_night(h, success=s)} "
                  "encargos")
        return 0
    model, lora = _arg(argv, "--modelo"), _arg(argv, "--lora")
    hours = float(_arg(argv, "--horas", "0") or 0)
    n = int(_arg(argv, "--n", "0") or 0) or (PR.per_night(hours) if hours else 10)
    attempts = int(_arg(argv, "--intentos", str(PR.ATTEMPTS)))
    if not model or not os.path.isfile(model) or (lora and not os.path.isfile(lora)):
        print("Di --modelo (GGUF) y, si hay, --lora: no los encuentro.")
        return 1
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from ai_system import local_api as LA
    from ai_system.train import daily as D
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    real = LA.files

    def files(cfg_dir=""):
        f = dict(real(cfg_dir))
        f["model"] = os.path.abspath(model)
        f["mmproj"] = os.path.join(os.path.dirname(os.path.abspath(model)), "sin-proyector")
        return f
    LA.files = files
    up = os.path.join(D.folder(cfg), "subir")
    avoid = []
    if os.path.isdir(up):
        for f in sorted(os.listdir(up)):
            if f.endswith(".jsonl") and (f.startswith("entrenar-") or f == D.APARTADO):
                avoid += D.asks(D._read_jsonl(os.path.join(up, f)))
    work = temporales.carpeta("phootflow_practica_")
    server = LA.LlamaServer(work, idle=0)
    if lora:
        server.extra = ["--lora", os.path.abspath(lora)]
    prov = LA.Local(server, work)
    prov.default_model = os.path.splitext(os.path.basename(model))[0]
    prov.models = {prov.default_model: next(iter(prov.models.values()))}
    day = time.strftime("%Y-%m-%d")
    print(f"Práctica: hasta {n} encargos{f' o {hours:g} h' if hours else ''}, {attempts} intentos cada uno; "
          f"{len(avoid)} peticiones que no pueden salir.", flush=True)

    def show(eid, spec, source, used):
        print(f"{eid:>4} {source:<9} intento {used}  {spec.text[:70]!r}", flush=True)
    try:
        res = PR.practice(n, prov, seed=int(day.replace("-", "")) % 1_000_003, attempts=attempts, avoid=avoid,
                          hours=hours, on_item=show, work=work)
    finally:
        server.stop()
        temporales.quitar(work)
    out = os.path.join(D.folder(cfg), "practica", day)
    os.makedirs(out, exist_ok=True)
    D._write_jsonl(os.path.join(out, f"entrenar-practica-{day}.jsonl"), res["examples"])
    with open(os.path.join(out, "informe.md"), "w", encoding="utf-8") as f:
        f.write(PR.report_md(res["report"]))
    print(PR.report_md(res["report"]))
    print("Guardado en", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
