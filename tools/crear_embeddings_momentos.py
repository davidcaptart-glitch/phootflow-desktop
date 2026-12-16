"""Calcula los textos de los momentos de un evento para la IA narrativa de FLOW (`flow_moments`), con el mismo
CLIP ViT-B/32 de Xenova que usa `scene_ai`. Se ejecuta una vez en el equipo de desarrollo; el resultado
(`assets/flow/momentos_embeddings.npy` + `.json`) va en el repositorio y la app no necesita el codificador de texto.

    python tools/crear_embeddings_momentos.py [carpeta_con_el_modelo]

Reutiliza la descarga de `tools/crear_embeddings_estancias.py` (`%APPDATA%\\PhootFlow\\modelos\\clip_texto`). Las
claves son las de `flow_moments.MOMENTS`.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import crear_embeddings_estancias as CE  # noqa: E402
from flow_moments import MOMENTS, EMB  # noqa: E402

PROMPTS = {
    "preparativos": ["a bride getting ready, doing her makeup and hair", "a groom putting on his suit and tie",
                     "getting dressed before a wedding in a hotel room"],
    "detalles": ["a close-up of wedding rings", "a close-up of a bouquet of flowers",
                 "wedding decoration details on a table", "a close-up of shoes and a dress hanging"],
    "ceremonia": ["a wedding ceremony in a church", "a couple at the altar during a wedding ceremony",
                  "guests seated during a ceremony", "a priest during a religious ceremony"],
    "ceremonia_civil": ["an outdoor civil wedding ceremony with chairs in a garden",
                        "a couple exchanging vows outdoors in front of guests"],
    "salida": ["guests throwing rice and confetti at the newlyweds", "the couple walking out of the church"],
    "pareja": ["a romantic portrait of a bride and groom", "a couple posing together outdoors at sunset",
               "a portrait of a couple kissing"],
    "grupos": ["a large group photo of people posing", "a family group portrait at a wedding",
               "friends posing in a row for a photo"],
    "coctel": ["guests standing with drinks at a cocktail party", "people chatting and holding glasses outdoors",
               "waiters serving appetizers to standing guests"],
    "banquete": ["guests seated at round tables at a wedding dinner", "a banquet hall with tables and food",
                 "people eating dinner at a celebration"],
    "discursos": ["a person giving a speech with a microphone", "a toast with raised glasses at a table"],
    "tarta": ["cutting the wedding cake", "a big decorated celebration cake"],
    "primer_baile": ["a couple dancing their first dance alone on the dance floor",
                     "a bride and groom dancing together under lights"],
    "fiesta": ["people dancing at a party at night with colorful lights", "a crowded dance floor at a party",
               "a dj party with guests dancing"],
    "ninos": ["children playing at a celebration", "a portrait of a small child at a party"],
    "exterior": ["the outside of a church or a venue", "a landscape with a building and gardens",
                 "an empty venue before the guests arrive"],
}


def main(folder: str) -> None:
    import onnxruntime as ort
    from tokenizers import Tokenizer
    assert set(PROMPTS) == set(MOMENTS), set(PROMPTS) ^ set(MOMENTS)
    CE._fetch(folder)
    tok = Tokenizer.from_file(os.path.join(folder, "tokenizer.json"))
    tok.enable_padding(length=77, pad_id=49407)
    tok.enable_truncation(77)
    sess = ort.InferenceSession(os.path.join(folder, "text_model_quantized.onnx"), providers=["CPUExecutionProvider"])
    names = {i.name for i in sess.get_inputs()}
    keys, rows = [], []
    for key in MOMENTS:
        enc = tok.encode_batch(PROMPTS[key])
        feed = {"input_ids": np.array([e.ids for e in enc], np.int64)}
        if "attention_mask" in names:
            feed["attention_mask"] = np.array([e.attention_mask for e in enc], np.int64)
        outs = dict(zip([o.name for o in sess.get_outputs()], sess.run(None, feed)))
        e = outs.get("text_embeds", next(iter(outs.values())))
        e = e / np.linalg.norm(e, axis=1, keepdims=True)
        m = e.mean(axis=0)
        rows.append(m / np.linalg.norm(m))
        keys.append(key)
    os.makedirs(os.path.dirname(EMB), exist_ok=True)
    np.save(EMB, np.stack(rows).astype(np.float32))
    with open(os.path.splitext(EMB)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump({"model": "Xenova/clip-vit-base-patch32 (openai/clip-vit-base-patch32)", "logit_scale": 100.0,
                   "keys": keys, "prompts": PROMPTS}, fh, ensure_ascii=False, indent=1)
    print("Hecho:", EMB, len(keys), "momentos")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else
         os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos", "clip_texto"))
