"""La escena común (`render3d.scene`) a GLB y de GLB, con el motor `render3d.glb`. Sin Qt.

De mm a metros al escribir y al revés al leer. Van y vuelven: objetos con su jerarquía, mallas con normales y UV,
materiales PBR con sus mapas (y emisión fuerte, transmisión, IOR y barniz con las extensiones de Khronos), luces
(`KHR_lights_punctual`) y cámaras. La luz `area` no existe en glTF: se escribe como foco, con sus datos en `extras`
para recuperarla aquí. Lo que no se puede leer va a `skipped` con su nombre; nunca se siguen rutas externas.
"""
from __future__ import annotations

import math

import numpy as np

from render3d import glb as GLB
from render3d import scene as SC
from render3d import uv as UV
from textos import claro

MM = 0.001
IMAGES = ("image/png", "image/jpeg", "image/webp")
READS = {"KHR_lights_punctual", "KHR_materials_emissive_strength", "KHR_materials_transmission", "KHR_materials_ior",
         "KHR_materials_clearcoat", "KHR_texture_transform", "KHR_materials_unlit", "KHR_mesh_quantization",
         "EXT_texture_webp"}


# ------------------------------------------------------------------ escribir
def _material(w: GLB.Writer, m: dict, tex: dict, used: set) -> dict:
    lin = GLB.rgba(m["color"])[:3] + [round(float(m["opacity"]), 5)]
    pbr = {"baseColorFactor": lin, "metallicFactor": m["metallic"], "roughnessFactor": m["roughness"]}
    out = {"name": m["name"], "pbrMetallicRoughness": pbr, "doubleSided": m["double_sided"]}
    maps = {k: tex[t] for k, t in m["maps"].items() if t in tex}
    if "base" in maps:
        pbr["baseColorTexture"] = {"index": maps["base"]}
    if "orm" in maps:
        pbr["metallicRoughnessTexture"] = {"index": maps["orm"]}
    if "normal" in maps:
        out["normalTexture"] = {"index": maps["normal"], "scale": m["normal_scale"]}
    if "occlusion" in maps:
        out["occlusionTexture"] = {"index": maps["occlusion"]}
    if m.get("detail"):                                # exacto si el color no tiene además su propia colocación
        d = m["detail"]
        for k in ("normalTexture", "occlusionTexture"):
            if k in out:
                out[k]["extensions"] = {"KHR_texture_transform": {"scale": d["scale"], "offset": d["offset"],
                                                                  "rotation": math.radians(d["rotation"])}}
                used.add("KHR_texture_transform")
    if "emissive" in maps:
        out["emissiveTexture"] = {"index": maps["emissive"]}
    if m["emissive"] != "#000000":
        out["emissiveFactor"] = GLB.rgba(m["emissive"])[:3]
    alpha = "blend" if m["alpha"] == "opaque" and m["opacity"] < 1 else m["alpha"]
    if alpha != "opaque":
        out["alphaMode"] = alpha.upper()
    if alpha == "mask":
        out["alphaCutoff"] = m["cutoff"]
    ext = {}
    if m["emissive"] != "#000000" and m["emissive_strength"] != 1:
        ext["KHR_materials_emissive_strength"] = {"emissiveStrength": m["emissive_strength"]}
    if m["transmission"] > 0:
        ext["KHR_materials_transmission"] = {"transmissionFactor": m["transmission"]}
    if m["ior"] != 1.5:
        ext["KHR_materials_ior"] = {"ior": m["ior"]}
    if m["clearcoat"] > 0:
        ext["KHR_materials_clearcoat"] = {"clearcoatFactor": m["clearcoat"],
                                          "clearcoatRoughnessFactor": m["clearcoat_roughness"]}
    if ext:
        out["extensions"] = ext
        used |= set(ext)
    return out


def _col(m: np.ndarray) -> list[float]:
    """Matriz por filas en mm → por columnas en metros."""
    m = np.array(m, float)
    m[:3, 3] *= MM
    return [float(v) for v in m.T.reshape(-1)]


def _aim(eye, direction, up=(0, 1, 0)) -> np.ndarray:
    """Matriz de una cámara o luz que mira hacia `direction` (en glTF miran a −Z)."""
    f = np.asarray(direction, float)
    f = f / np.linalg.norm(f)
    s = np.cross(f, np.asarray(up, float))
    if np.linalg.norm(s) < 1e-6:
        s = np.cross(f, (0, 0, -1.0) if abs(f[2]) < 0.9 else (1.0, 0, 0))
    s /= np.linalg.norm(s)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = s, np.cross(s, f), -f, eye
    return m


def glb_bytes(sc: dict, name: str = "Escena", generator: str = "PhootFlow") -> bytes:
    if not any(n["mesh"] in sc["meshes"] for n in sc["nodes"]):
        raise ValueError("La escena no tiene ningún objeto")
    w = GLB.Writer(generator, scene=0, scenes=[{"name": name, "nodes": []}], nodes=[], meshes=[], materials=[],
                   textures=[], images=[], samplers=[])
    gl, used, tex = w.gl, set(), {}
    wanted = {t for m in sc["materials"].values() for t in m["maps"].values()}
    for tid, t in sc["textures"].items():
        if tid not in wanted or t["mime"] not in IMAGES:
            continue
        wrap = 33071 if t.get("wrap") == "clamp" else 10497
        smp = {"magFilter": 9729, "minFilter": 9987, "wrapS": wrap, "wrapT": wrap}
        si = gl["samplers"].index(smp) if smp in gl["samplers"] else w.add("samplers", smp)
        src = w.image(t["data"], t["mime"], t.get("name") or tid)
        ref = {"sampler": si}
        if t["mime"] == "image/webp":
            ref["extensions"] = {"EXT_texture_webp": {"source": src}}
            used.add("EXT_texture_webp")
        else:
            ref["source"] = src
        tex[tid] = w.add("textures", ref)
    mats = {mid: w.add("materials", _material(w, m, tex, used)) for mid, m in sc["materials"].items()}
    meshes, wm = {}, SC.world_matrices(sc)
    scale = {n["id"]: tuple(np.round(np.maximum(np.linalg.norm(wm[n["id"]][:3, :3], axis=0), 1e-9), 6)) for n in sc["nodes"]}

    def key(n: dict) -> tuple:                         # la textura en mm depende de lo que agranda cada objeto su malla
        real = any((sc["materials"].get(p.get("mat")) or SC.MATERIAL)["tex"].get("map") == "real" for p in sc["meshes"][n["mesh"]]["prims"])
        return n["mesh"], scale[n["id"]] if real else (1.0, 1.0, 1.0)
    for mk in dict.fromkeys(key(n) for n in sc["nodes"] if n["mesh"] in sc["meshes"]):
        me, prims = sc["meshes"][mk[0]], []
        for p in me["prims"]:
            if not len(p["tri"]):
                continue
            m = sc["materials"].get(p.get("mat"))
            if m and m["maps"] and m["tex"] != SC.TEX:
                p = UV.placed(p, m["tex"], mk[1])
            att = {"POSITION": w.accessor((p["pos"] * MM).astype(np.float32), "VEC3", GLB.ARRAY_BUFFER, minmax=True),
                   "NORMAL": w.accessor(p["nrm"].astype(np.float32), "VEC3", GLB.ARRAY_BUFFER)}
            if p["uv"].any():
                att["TEXCOORD_0"] = w.accessor(p["uv"].astype(np.float32), "VEC2", GLB.ARRAY_BUFFER)
            pr = {"attributes": att, "indices": w.indices(p["tri"], len(p["pos"])), "mode": 4}
            if p.get("mat") in mats:
                pr["material"] = mats[p["mat"]]
            prims.append(pr)
        if prims:
            meshes[mk] = w.add("meshes", {"name": me["name"], "primitives": prims})
    shown = {n["id"] for n in SC.visible_nodes(sc)}
    idx = {n["id"]: i for i, n in enumerate(n for n in sc["nodes"] if n["id"] in shown)}
    for n in sc["nodes"]:                              # lo oculto no viaja
        if n["id"] not in idx:
            continue
        g = {"name": n["name"]}
        if not np.allclose(n["matrix"], np.eye(4)):
            g["matrix"] = _col(n["matrix"])
        if n["mesh"] in sc["meshes"] and key(n) in meshes:
            g["mesh"] = meshes[key(n)]
        kids = [idx[k["id"]] for k in sc["nodes"] if k.get("parent") == n["id"] and k["id"] in idx]
        if kids:
            g["children"] = kids
        w.add("nodes", g)
        if n.get("parent") not in idx:
            gl["scenes"][0]["nodes"].append(idx[n["id"]])
    lights = []
    for li in sc["lights"]:
        if not li["on"]:
            continue
        kind = {"sun": "directional", "area": "spot"}.get(li["type"], li["type"])
        d = {"type": kind, "name": li["name"], "color": GLB.rgba(li["color"])[:3], "intensity": SC.power(li)}
        if li["range"] > 0 and kind != "directional":
            d["range"] = li["range"] * MM
        if kind == "spot":
            inner, outer = (0.0, 89.0) if li["type"] == "area" else (li["inner"], li["outer"])
            d["spot"] = {"innerConeAngle": math.radians(inner), "outerConeAngle": math.radians(outer)}
        lights.append(d)
        g = {"name": li["name"], "matrix": _col(_aim(li["pos"], li["dir"])),
             "extensions": {"KHR_lights_punctual": {"light": len(lights) - 1}}}
        if li["type"] == "area":
            g["extras"] = {"phootflow": {"type": "area", "size": li["size"]}}
        gl["scenes"][0]["nodes"].append(w.add("nodes", g))
    if lights:
        gl["extensions"] = {"KHR_lights_punctual": {"lights": lights}}
        used.add("KHR_lights_punctual")
    for c in sc["cameras"]:
        d = np.subtract(c["target"], c["eye"])
        dist = float(np.linalg.norm(d))
        if dist < 1e-6:
            continue
        far = max(dist * 100 * MM, 1.0)
        if c["ortho"] > 0:
            cam = {"type": "orthographic", "orthographic": {"xmag": c["ortho"] / 2 * MM, "ymag": c["ortho"] / 2 * MM,
                                                            "znear": 0.0, "zfar": far}}
        else:
            cam = {"type": "perspective", "perspective": {"yfov": math.radians(c["fov"]), "znear": dist * MM / 100,
                                                          "zfar": far}}
        g = {"name": c["name"], "matrix": _col(_aim(c["eye"], d, c["up"])), "camera": w.add("cameras", {**cam, "name": c["name"]}),
             "extras": {"phootflow": {"distance": dist}}}
        gl["scenes"][0]["nodes"].append(w.add("nodes", g))
    if used:
        gl["extensionsUsed"] = sorted(used)
    return w.bytes()


def export(path: str, sc: dict, name: str = "Escena") -> str:
    return GLB.write(path, glb_bytes(sc, name))


# ------------------------------------------------------------------ leer
def _tex(info, k: str, texs: dict, out: dict, skipped: list, name: str) -> None:
    if not isinstance(info, dict) or info.get("index") not in texs:
        return
    if info.get("texCoord", 0) != 0:
        skipped.append(f"{name}: «{k}» usa un segundo juego de UV")
        return
    out[k] = texs[info["index"]]
    t = (info.get("extensions") or {}).get("KHR_texture_transform")
    place = SC.placement({"scale": t.get("scale"), "offset": t.get("offset"),
                          "rotation": math.degrees(SC._num(t.get("rotation"), 0.0))} if isinstance(t, dict) else None)
    if k == "normal" or (k == "occlusion" and "normal" in out and out.get("+") == place):
        if out.get("", SC.placement()) != place:       # el relieve puede llevar la suya
            out["+"] = place
    elif out.setdefault("", place) != place:           # las demás, una por material
        skipped.append(f"{name}: «{k}» con otra colocación que el color")


def _read_material(m: dict, texs: dict, skipped: list, i: int) -> dict:
    pbr, ext = m.get("pbrMetallicRoughness") or {}, m.get("extensions") or {}
    name = str(m.get("name") or f"Material {i + 1}")[:120]
    base = list(pbr.get("baseColorFactor") or [1, 1, 1, 1])
    maps: dict = {}
    _tex(pbr.get("baseColorTexture"), "base", texs, maps, skipped, name)
    _tex(pbr.get("metallicRoughnessTexture"), "orm", texs, maps, skipped, name)
    for k, src in (("normal", "normalTexture"), ("occlusion", "occlusionTexture"), ("emissive", "emissiveTexture")):
        _tex(m.get(src), k, texs, maps, skipped, name)
    place, detail = maps.pop("", None), maps.pop("+", None)
    for e in sorted(set(ext) - READS):
        skipped.append(f"{name}: {e}")
    coat = ext.get("KHR_materials_clearcoat") or {}
    return SC.material(
        name=name, color=GLB.hexcolor(base[:3]), opacity=base[3] if len(base) > 3 else 1.0,
        metallic=pbr.get("metallicFactor", 1.0), roughness=pbr.get("roughnessFactor", 1.0),
        emissive=GLB.hexcolor(m.get("emissiveFactor") or [0, 0, 0]),
        emissive_strength=(ext.get("KHR_materials_emissive_strength") or {}).get("emissiveStrength", 1.0),
        transmission=(ext.get("KHR_materials_transmission") or {}).get("transmissionFactor", 0.0),
        ior=(ext.get("KHR_materials_ior") or {}).get("ior", 1.5), clearcoat=coat.get("clearcoatFactor", 0.0),
        clearcoat_roughness=coat.get("clearcoatRoughnessFactor", 0.0), double_sided=m.get("doubleSided", False),
        alpha=str(m.get("alphaMode", "OPAQUE")).lower(), cutoff=m.get("alphaCutoff", 0.5),
        normal_scale=(m.get("normalTexture") or {}).get("scale", 1.0), maps=maps, tex=place, **({"detail": detail} if detail else {}))


def parse(data: bytes) -> tuple[dict, list[str]]:
    """(escena en mm, lo que no se ha podido leer). `GlbError` si el archivo no vale."""
    gl, binary = GLB.read(data, strict=False)
    need = set(gl.get("extensionsRequired") or []) - READS
    if need:
        raise GLB.GlbError("el archivo usa algo que PhootFlow no lee: " + ", ".join(sorted(map(str, need))))
    try:
        return _parse(gl, binary)
    except GLB.GlbError:
        raise
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, RecursionError, np.linalg.LinAlgError) as e:
        raise GLB.GlbError(f"glTF mal formado ({type(e).__name__})") from None


def _parse(gl: dict, binary: bytes) -> tuple[dict, list[str]]:
    from render3d.loaders import _node_matrix
    sc, skipped = SC.new_scene(), []
    texs = {}
    for i, t in enumerate(gl.get("textures") or []):
        src = ((t.get("extensions") or {}).get("EXT_texture_webp") or {}).get("source", t.get("source"))
        im = GLB._item(gl, "images", src) if src is not None else {}
        if "bufferView" not in im or im.get("mimeType") not in IMAGES:
            skipped.append(f"textura {i + 1}: externa o de un tipo que no se lee")
            continue
        smp = GLB._item(gl, "samplers", t["sampler"]) if "sampler" in t else {}
        texs[i] = SC.add_texture(sc, GLB.view_bytes(gl, binary, im["bufferView"]), im["mimeType"],
                                 str(im.get("name") or ""), "clamp" if smp.get("wrapS") == 33071 else "repeat")
    mats = [SC.add_material(sc, _read_material(m, texs, skipped, i)) for i, m in enumerate(gl.get("materials") or [])]
    meshes = {}
    for i, me in enumerate(gl.get("meshes") or []):
        name, prims = str(me.get("name") or f"Malla {i + 1}")[:120], []
        for pr in me.get("primitives") or []:
            att = pr.get("attributes") or {}
            if pr.get("mode", 4) != 4 or "POSITION" not in att:
                skipped.append(f"{name}: líneas, puntos o tiras")
                continue
            try:
                def get(k):
                    return GLB.accessor_array(gl, binary, att[k]).astype(np.float64) if k in att else None
                pos = get("POSITION")
                tri = (GLB.accessor_array(gl, binary, pr["indices"]).astype(np.int64) if "indices" in pr
                       else np.arange(len(pos)))
                mi = pr.get("material")
                if mi is not None and not (isinstance(mi, int) and 0 <= mi < len(mats)):
                    raise GLB.GlbError("material que no existe")
                prims.append(SC.prim(pos * 1000.0, tri, get("NORMAL"), get("TEXCOORD_0"),
                                     mats[mi] if mi is not None else None))
            except ValueError as e:
                skipped.append(f"{name}: {claro(e)}")
            if "COLOR_0" in att:
                skipped.append(f"{name}: colores por vértice")
        if prims:
            mid = SC.new_id()
            sc["meshes"][mid] = {"name": name, "prims": prims}
            meshes[i] = mid
        if me.get("weights"):
            skipped.append(f"{name}: formas de animación")
    if gl.get("animations") or gl.get("skins"):
        skipped.append("animación y esqueleto")
    lights = ((gl.get("extensions") or {}).get("KHR_lights_punctual") or {}).get("lights") or []
    nodes = gl.get("nodes") or []
    if gl.get("scenes"):
        roots = GLB._item(gl, "scenes", gl.get("scene", 0)).get("nodes") or []
    else:
        kids = {c for n in nodes for c in n.get("children") or []}
        roots = [i for i in range(len(nodes)) if i not in kids]
    seen, stack = set(), [(r, None, np.eye(4)) for r in reversed(roots)]
    while stack:
        i, parent, up = stack.pop()
        if i in seen:
            raise GLB.GlbError("árbol de objetos con ciclos")
        seen.add(i)
        n = GLB._item(gl, "nodes", i)
        m = _node_matrix(n)
        if m.shape != (4, 4) or not np.isfinite(m).all():
            raise GLB.GlbError("matriz no válida")
        m[:3, 3] *= 1000.0
        world, name = up @ m, str(n.get("name") or f"Objeto {i + 1}")[:120]
        ours = n.get("extras") if isinstance(n.get("extras"), dict) else {}
        ours = ours.get("phootflow") if isinstance(ours.get("phootflow"), dict) else {}
        li = ((n.get("extensions") or {}).get("KHR_lights_punctual") or {}).get("light")
        special = li is not None or "camera" in n
        eye, fwd = world[:3, 3], -world[:3, 2]
        if li is not None:
            d = lights[li]
            kind = {"directional": "sun", "spot": "spot", "point": "point"}[d["type"]]
            spot = d.get("spot") or {}
            sc["lights"].append(SC.light(
                "area" if ours.get("type") == "area" else kind, name=name, color=GLB.hexcolor(d.get("color") or [1, 1, 1]),
                intensity=d.get("intensity", 1.0), pos=eye.tolist(), dir=(fwd / max(np.linalg.norm(fwd), 1e-12)).tolist(),
                range=float(d.get("range") or 0) * 1000, inner=math.degrees(spot.get("innerConeAngle", 0.0)),
                outer=math.degrees(spot.get("outerConeAngle", math.pi / 4)), size=ours.get("size") or [600, 600]))
        if "camera" in n:
            c = GLB._item(gl, "cameras", n["camera"])
            dist = SC._num(ours.get("distance"), 1000.0)
            persp, orth = c.get("perspective") or {}, c.get("orthographic") or {}
            sc["cameras"].append(SC.camera(
                name=name, eye=eye.tolist(), target=(eye + fwd / max(np.linalg.norm(fwd), 1e-12) * dist).tolist(),
                up=world[:3, 1].tolist(), fov=math.degrees(persp.get("yfov", math.radians(30))),
                ortho=float(orth.get("ymag", 0)) * 2000.0))
        oid = parent
        if not special or n.get("children") or "mesh" in n:
            oid = SC.add_node(sc, meshes.get(n.get("mesh")), name, m, parent)
        stack += [(c, oid, world) for c in reversed(n.get("children") or [])]
    if not any(n["mesh"] for n in sc["nodes"]):
        raise GLB.GlbError("el archivo no tiene ninguna malla que se pueda leer")
    return sc, skipped


def load(path: str) -> tuple[dict, list[str]]:
    with open(path, "rb") as f:
        data = f.read(GLB.MAX_BYTES + 1)
    if len(data) > GLB.MAX_BYTES:
        raise GLB.GlbError("archivo demasiado grande")
    return parse(data)
