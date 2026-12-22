"""Calcula los textos de lo que sale en una foto para buscar por contenido en LIBRARY (`library.content`), con el
mismo CLIP ViT-B/32 de Xenova del que sale el codificador de imagen de `scene_ai`. Se ejecuta una vez en el equipo de
desarrollo; el resultado (`assets/library/contenido_embeddings.npy` + `.json`) va en el repositorio y la app no
necesita el codificador de texto ni `tokenizers`.

    python tools/crear_embeddings_contenido.py [carpeta_con_el_modelo]

Usa el modelo de texto de `tools/crear_embeddings_estancias.py` (lo descarga allí si falta). Las claves son las de
`library.content.LABELS`: si se añade una, hay que añadir aquí sus frases y volver a ejecutarlo.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import crear_embeddings_estancias as CE  # noqa: E402

OUT = os.path.join(ROOT, "assets", "library", "contenido_embeddings.npy")

PROMPTS = {
    "retrato": ["a portrait photo of one person", "a close-up portrait of a person's face", "a headshot"],
    "grupo": ["a group photo of many people", "a group of friends posing together", "a crowd of people"],
    "ninos": ["a photo of children playing", "a photo of a child", "kids at a party"],
    "bebe": ["a photo of a baby", "a newborn baby sleeping"],
    "boda": ["a wedding photo", "a bride in a white wedding dress", "a bride and groom at their wedding"],
    "pareja": ["a romantic photo of a couple", "a couple holding hands"],
    "fiesta": ["a photo of a party", "people dancing at a celebration", "guests celebrating at an event"],
    "concierto": ["a photo of a concert", "a band playing music on a stage", "a singer with a microphone on stage"],
    "discoteca": ["a nightclub with colorful lights", "a DJ playing in a club", "people dancing in a dark club"],
    "deporte": ["a photo of a sports game", "athletes competing in a match", "a player with a ball"],
    "religion": ["the inside of a church", "a religious ceremony in a church", "a first communion ceremony"],
    "perro": ["a photo of a dog", "a dog playing outside"],
    "gato": ["a photo of a cat"],
    "caballo": ["a photo of a horse"],
    "coche": ["a photo of a car", "a car parked on the street"],
    "moto": ["a photo of a motorcycle"],
    "bicicleta": ["a photo of a bicycle", "a person riding a bike"],
    "comida": ["a photo of food on a plate", "a dish served in a restaurant", "food photography"],
    "bebida": ["a glass of wine or a cocktail", "drinks on a bar counter", "a cup of coffee"],
    "tarta": ["a photo of a cake", "a birthday cake with candles", "a wedding cake"],
    "flores": ["a photo of flowers", "a bouquet of flowers", "a flower arrangement"],
    "playa": ["a photo of a beach", "the sea and the sand on a sunny beach"],
    "montana": ["a photo of mountains", "a mountain landscape with peaks"],
    "bosque": ["a photo of a forest", "trees in the woods"],
    "campo": ["a photo of the countryside", "a green field in the countryside"],
    "ciudad": ["a photo of a city", "a city street with buildings", "a city skyline"],
    "edificio": ["the architecture of a building", "the facade of a building", "a historic monument"],
    "interior": ["the interior of a home", "a room with furniture", "an interior design photo"],
    "noche": ["a photo taken at night", "city lights at night"],
    "atardecer": ["a sunset", "the sky at sunset with orange light"],
    "nieve": ["a snowy landscape", "snow in winter"],
    "agua": ["a swimming pool", "a lake or a river", "water"],
    "producto": ["a product photo on a white background", "a product shot for an online shop", "a studio still life of an object"],
    "moda": ["a fashion photo", "a model wearing clothes", "a t-shirt or a garment on display"],
    "texto": ["a document with text", "a page with printed text", "a poster with large letters"],
    "logo": ["a logo", "a simple graphic logo on a plain background", "an icon"],
    "ilustracion": ["an illustration", "a drawing", "a cartoon", "digital art"],
    "pantalla": ["a screenshot of a computer screen", "a screenshot of an app"],
}


def main(folder: str) -> None:
    CE.PROMPTS = PROMPTS
    CE.OUT = OUT
    CE.main(folder)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else
         os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos", "clip_texto"))
