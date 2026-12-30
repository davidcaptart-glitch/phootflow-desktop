"""Compila PhootFlow.exe con PyInstaller. Lo usa el build: `python tools/compilar.py onefile` y `python tools/compilar.py onedir`.

PyInstaller solo ve los `import` escritos tal cual. Los espacios, muchas ventanas y los módulos 3D se cargan por su nombre
(`import_module`, `__import__`), y con una lista a mano se quedaban fuera sin que nada fallara: el .exe abría sin ellos. Aquí la lista
sale de los archivos: todos los módulos del programa, menos lo que no se reparte. Sin argumentos, la enseña.
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QT = ("PySide6.QtSvg", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
      "PySide6.QtPrintSupport", "PySide6.QtNetwork")
LIBS = ("manifold3d",)          # un solo módulo compilado, que se carga protegido
ALL = ("rawpy", "pillow_heif", "mediapipe", "onnxruntime", "psd_tools", "pypdfium2", "pypdfium2_raw", "fontTools")
DATA = (("assets", "assets"), ("forms", "motor_forms/forms"), ("sketch2d", "motor_forms/sketch2d"))    # los dos últimos los lee el Python del motor
NOT_SHIPPED = ("admin_licencias",)          # la administración de licencias nunca va en el programa


def modules(root: str = ROOT) -> list[str]:
    """Todos los módulos propios que se reparten. Los `forms.occt_*` los ejecuta el Python del motor, desde sus archivos."""
    out = [os.path.basename(p)[:-3] for p in glob.glob(os.path.join(root, "*.py"))]
    for init in glob.glob(os.path.join(root, "*", "__init__.py")):
        pkg = os.path.dirname(init)
        if os.path.basename(pkg) == "tests":
            continue
        for p in glob.glob(os.path.join(pkg, "**", "*.py"), recursive=True):
            m = os.path.relpath(p, root)[:-3].replace(os.sep, ".")
            out.append(m[:-9] if m.endswith(".__init__") else m)
    return sorted(m for m in out if not m.startswith(NOT_SHIPPED + ("forms.occt_",)))


def args(kind: str, root: str = ROOT) -> list[str]:
    out = ["--noconfirm", f"--{kind}", "--windowed", "--name", "PhootFlow", "--icon", "assets/icon.ico"]
    if kind == "onedir":
        out += ["--distpath", "dist_dir", "--workpath", "build_dir"]
    for src, dst in DATA:
        out += ["--add-data", f"{src};{dst}"]
    for m in ALL:
        out += ["--collect-all", m]
    out += ["--collect-data", "cv2"]
    for m in QT + LIBS + tuple(modules(root)):
        if m != "arranque":
            out += ["--hidden-import", m]
    return out + ["arranque.py"]


if __name__ == "__main__":
    if sys.argv[1:] in (["onefile"], ["onedir"]):
        os.chdir(ROOT)
        sys.path.insert(0, ROOT)
        import PyInstaller.__main__          # desde Python: la lista no cabe en una línea de órdenes de Windows
        PyInstaller.__main__.run(args(sys.argv[1]))
    else:
        print("\n".join(modules()))
