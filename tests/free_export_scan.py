"""Busca en el código cada función que exporta (escribe algo para fuera de PhootFlow) y dice si pasa por la versión
gratuita (`free_export`). Lo usa tests/test_free_export_inventory.py; también se puede ejecutar a mano:
`python tests/free_export_scan.py` lista las que no pasan y no están en el inventario."""
from __future__ import annotations

import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Lo que escribe una salida: exportadores de los motores, guardar como, elegir carpeta y publicar
WRITERS = {
    "export", "export_many", "export_raster", "export_image_pdf", "export_pdf", "export_svg", "export_vectorized",
    "export_video", "export_animation", "export_png", "render_final", "save_raster", "save_vector", "export_glb",
    "export_turntable", "export_file", "export_garment", "product_shots", "view_shot", "export_sheet",
    "export_zones", "write_zone_vector", "export_epub", "export_delivery", "export_delivery_set",
    "export_print_pdf", "export_panels_pdf", "export_tech_dxf", "export_tech_eps", "export_tech_pdf",
    "export_tech_svg", "export_package", "to_svg", "export_events", "write_tiff16", "export_preset", "send",
    "getSaveFileName", "getExistingDirectory", "publish", "save_as_vector_doc", "save_all", "export_for_events",
    "export_session", "save_delivery", "save_sizes"}
COVER = {"FE", "FEU"}                                 # free_export / free_export_ui
COVER_CALLS = {"note_exports", "_note_export", "fmt_blocked", "_free_blocked"}
SKIP_DIRS = {"tests", "tools", "servidor_licencias", "node_modules", "00 - GESTION", "assets", "docs"}


def _covered(fn) -> bool:
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in COVER:
            return True
        if isinstance(n, ast.Call):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if name in COVER_CALLS:
                return True
    return False


def scan() -> dict[str, tuple[list[str], bool]]:
    """{"ruta::función": ([llamadas], pasa por la gratuita)}."""
    out = {}
    for d, ds, fs in os.walk(ROOT):
        ds[:] = [x for x in ds if x not in SKIP_DIRS and not x.startswith((".", "_"))]
        for f in fs:
            if not f.endswith(".py") or f.startswith("admin_"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            try:
                with open(p, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                calls = sorted({f"{n.func.value.id}.{n.func.attr}" for n in ast.walk(fn)
                                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                                and n.func.attr in WRITERS and isinstance(n.func.value, ast.Name)})
                if calls:
                    key = f"{rel}::{fn.name}"
                    prev = out.get(key)
                    cov = _covered(fn) or (prev[1] if prev else False)
                    out[key] = (sorted(set(calls) | set(prev[0] if prev else [])), cov)
    return out


if __name__ == "__main__":
    import sys
    sys.path.insert(0, ROOT)
    from tests.test_free_export_inventory import INVENTORY
    for k, (calls, cov) in sorted(scan().items()):
        if not cov and k not in INVENTORY:
            print(k, ", ".join(calls), sep="\t")
