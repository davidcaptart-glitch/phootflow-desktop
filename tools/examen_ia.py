"""Pasa el examen fijo de la IA (ai_system/exam.py) con la IA del equipo y compara dos pasadas (D-362).

    python tools/examen_ia.py                                  # el modelo de hoy (el de PhootFlow), Graphics
    python tools/examen_ia.py --modelo C:\\IA\\afinado.gguf     # otro modelo GGUF, sin tocar el de PhootFlow
    python tools/examen_ia.py --modelo C:\\IA\\Qwen3.5-4B-Q8_0.gguf --lora C:\\IA\\mejor-lora-f16.gguf
                                                               # el 4B con lo aprendido en Kaggle (D-362)
    python tools/examen_ia.py --modulo flow                    # el examen de Flow (8 encargos)
    python tools/examen_ia.py --solo ex-cv post-cafe           # solo esos encargos
    python tools/examen_ia.py --sin-gramatica                  # sin obligar las llamadas al esquema (como antes del 29-12)
    python tools/examen_ia.py --comparar antes.json despues.json

No toca PhootFlow: trabaja en una carpeta temporal y no cambia ni los ajustes, ni los encargos, ni el modelo de
PhootFlow. Usa el `llama-server.exe` de siempre (`PHOOTFLOW_IA_LOCAL` o %APPDATA%\\PhootFlow\\ia\\local). No sale nada
del equipo y no cuesta nada, pero tarda: unos minutos por encargo (el examen de Graphics, varias horas). El informe
(JSON y Markdown) va a %APPDATA%\\PhootFlow\\ia\\examenes\\. Lo lanza la persona.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
# En Windows, la plataforma de la aplicación (sin abrir ninguna ventana): offscreen ve «Arial Black» o «Bahnschrift
# Light» como estilos de otra fuente y medía esos textos hasta un 27 % distintos (13 de 181 en las plantillas, 25-12-2026).
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")      # medir los textos como PhootFlow
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)


def _arg(argv, name, many=False):
    if name not in argv:
        return [] if many else ""
    i = argv.index(name) + 1
    if many:
        out = []
        while i < len(argv) and not argv[i].startswith("--"):
            out.append(argv[i])
            i += 1
        return out
    return argv[i] if i < len(argv) else ""


def compare(a_path: str, b_path: str) -> int:
    from ai_system import exam as X
    with open(a_path, encoding="utf-8") as f:
        a = json.load(f)
    with open(b_path, encoding="utf-8") as f:
        b = json.load(f)
    text = X.compare(a, b)
    out = os.path.splitext(b_path)[0] + "-comparado.md"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("Guardado en", out)
    return 0


def main(argv) -> int:
    if "--comparar" in argv:
        files = _arg(argv, "--comparar", many=True)
        if len(files) != 2:
            print("Di dos informes: --comparar antes.json despues.json")
            return 2
        return compare(*files)
    module = _arg(argv, "--modulo") or "graphics"
    model = _arg(argv, "--modelo")
    lora = _arg(argv, "--lora")
    if lora and not os.path.isfile(lora):
        print("No encuentro lo aprendido (--lora):", lora)
        return 1
    only = _arg(argv, "--solo", many=True) or None
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PySide6.QtGui import QFontDatabase
    if not QFontDatabase.families():
        print("Qt no ve ninguna fuente: el resultado no se parecería a PhootFlow. Pon QT_QPA_FONTDIR.")
        return 2
    from ai_system import budget as BU
    from ai_system import exam as X
    from ai_system import local_api as LA
    if not X.frozen():
        print("El examen no es el congelado (otra huella): las notas no se podrían comparar. No sigo.")
        return 2
    cfg = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    if model:                                   # otro modelo: solo en este proceso, PhootFlow sigue con el suyo
        if not os.path.isfile(model):
            print("No encuentro el modelo:", model)
            return 1
        real = LA.files

        def files(cfg_dir=""):
            f = dict(real(cfg_dir))
            f["model"] = os.path.abspath(model)
            f["mmproj"] = os.path.join(os.path.dirname(os.path.abspath(model)), "sin-proyector")
            return f
        LA.files = files
    if not LA.installed(cfg):
        print("La IA del equipo no está: pon PHOOTFLOW_IA_LOCAL con la carpeta de llama.cpp y el modelo.")
        return 1
    work = temporales.carpeta("phootflow_examen_")        # encargos aparte: nada toca los de PhootFlow
    BU.Budget(work).set_limits(1.0, 10.0)
    server = LA.LlamaServer(work, idle=0)
    if lora:
        server.extra = ["--lora", os.path.abspath(lora)]
    grammar = "--sin-gramatica" not in argv
    prov = LA.Local(server, work, grammar=grammar)
    name = os.path.splitext(os.path.basename(model))[0] if model else LA.MODEL
    if lora:
        name += "+" + os.path.splitext(os.path.basename(lora))[0]
    if not grammar:
        name += "-sin-gramatica"
    prov.default_model = name
    prov.models = {name: next(iter(prov.models.values()))}

    def show(r):
        print(f"{r['id']:<26} {'UTILIZABLE' if r['usable'] else 'con avisos' if r.get('meets') else 'no        '} {r.get('wall', 0):>6} s  "
              f"mal {r.get('bad_calls', 0)}  {'; '.join(r.get('why', []))[:90]}", flush=True)
    print(f"Examen de {module} ({len(X.cases(module))} encargos) con {name}. Tarda: unos minutos por encargo.")
    try:
        rep = X.run(work, prov, module, only=only, on_case=show, memory=server.memory_mb)
    finally:
        server.stop()
    rep["grammar"] = {"on": grammar, "used": prov.grammar_used, "fallbacks": prov.grammar_fallbacks}
    out = os.path.join(cfg, "ia", "examenes")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"{module.replace(':', '-')}-{name}-{rep['when'].replace(':', '').replace(' ', '-')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print(f"\nUtilizables {rep['usable']}/{rep['total']} · cumplen todo pero con más avisos "
          f"{rep['meets_with_warnings']} · terminados {rep['finished']} · {rep['seconds']:.0f} s")
    print("Informe:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
