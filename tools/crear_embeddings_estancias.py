"""Calcula los textos de estancias de REAL ESTATE STUDIO para la IA de escena (CLIP ViT-B/32 de Xenova, el mismo
del que sale el codificador de imagen de `scene_ai`). Se ejecuta una vez en el equipo de desarrollo; el resultado
(`assets/realestate/estancias_embeddings.npy` + `.json`) va en el repositorio y la app no necesita el codificador de
texto ni `tokenizers`.

    python tools/crear_embeddings_estancias.py [carpeta_con_el_modelo]

Necesita `onnx/text_model_quantized.onnx` y `tokenizer.json` de https://huggingface.co/Xenova/clip-vit-base-patch32
(MIT). Si no están en la carpeta indicada (por defecto `%APPDATA%\\PhootFlow\\modelos\\clip_texto`), se descargan
allí la primera vez (≈64 MB + 2 MB). Las claves son las de `realestate.model.ROOMS`.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BASE = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/"
FILES = {"text_model_quantized.onnx": "onnx/text_model_quantized.onnx", "tokenizer.json": "tokenizer.json"}
OUT = os.path.join(ROOT, "assets", "realestate", "estancias_embeddings.npy")

PROMPTS = {
    "salon": ["a photo of a living room", "a living room with a sofa and a coffee table",
              "an interior photo of a bright living room in an apartment"],
    "comedor": ["a photo of a dining room", "a dining table with chairs in a home"],
    "cocina": ["a photo of a kitchen", "a modern kitchen with cabinets and countertops",
               "a kitchen with an oven and a sink in an apartment"],
    "dormitorio": ["a photo of a bedroom", "a bedroom with a bed and nightstands", "a bedroom in a house"],
    "bano": ["a photo of a bathroom", "a bathroom with a sink, a toilet and a shower", "a bathtub in a bathroom"],
    "recibidor": ["a photo of an entrance hall", "the front door and the hallway of a home"],
    "pasillo": ["a photo of a corridor in a house", "a narrow hallway with doors"],
    "despacho": ["a photo of a home office", "an office room with a desk and a computer"],
    "terraza": ["a photo of a terrace", "a rooftop terrace with outdoor furniture"],
    "balcon": ["a photo of a balcony", "a small balcony with a railing"],
    "jardin": ["a photo of a garden", "a backyard with grass and plants"],
    "piscina": ["a photo of a swimming pool", "an outdoor swimming pool at a house"],
    "fachada": ["the facade of a building", "the exterior of a house seen from the street",
                "a photo of an apartment building from outside"],
    "vistas": ["a view from a window", "a panoramic view of the city from a balcony", "a landscape view"],
    "garaje": ["a photo of a garage", "a parking space in an underground garage"],
    "trastero": ["a photo of a storage room", "an empty storage room with shelves"],
    "comunes": ["the lobby of an apartment building", "a shared staircase in a residential building",
                "a community gym or common area"],
    "local": ["an empty commercial premises", "a retail shop interior", "an empty warehouse interior"],
}


def _fetch(folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    for name, rel in FILES.items():
        dst = os.path.join(folder, name)
        if os.path.isfile(dst):
            continue
        print("Descargando", rel, "…")
        tmp = dst + ".part"
        urllib.request.urlretrieve(BASE + rel, tmp)
        os.replace(tmp, dst)


def main(folder: str) -> None:
    import onnxruntime as ort
    from tokenizers import Tokenizer
    _fetch(folder)
    tok = Tokenizer.from_file(os.path.join(folder, "tokenizer.json"))
    tok.enable_padding(length=77, pad_id=49407)
    tok.enable_truncation(77)
    sess = ort.InferenceSession(os.path.join(folder, "text_model_quantized.onnx"), providers=["CPUExecutionProvider"])
    names = {i.name for i in sess.get_inputs()}
    keys, rows = [], []
    for key, prompts in PROMPTS.items():
        enc = tok.encode_batch(prompts)
        feed = {"input_ids": np.array([e.ids for e in enc], np.int64)}
        if "attention_mask" in names:
            feed["attention_mask"] = np.array([e.attention_mask for e in enc], np.int64)
        outs = dict(zip([o.name for o in sess.get_outputs()], sess.run(None, feed)))
        e = outs.get("text_embeds", next(iter(outs.values())))
        e = e / np.linalg.norm(e, axis=1, keepdims=True)
        m = e.mean(axis=0)
        rows.append(m / np.linalg.norm(m))
        keys.append(key)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    np.save(OUT, np.stack(rows).astype(np.float32))
    with open(os.path.splitext(OUT)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump({"model": "Xenova/clip-vit-base-patch32 (openai/clip-vit-base-patch32)", "logit_scale": 100.0,
                   "keys": keys, "prompts": PROMPTS}, fh, ensure_ascii=False, indent=1)
    print("Hecho:", OUT, len(keys), "estancias")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else
         os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos", "clip_texto"))
