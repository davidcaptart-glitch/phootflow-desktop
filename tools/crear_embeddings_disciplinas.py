"""Calcula los textos de disciplinas de SPORTS STUDIO para la IA de escena (CLIP ViT-B/32 de Xenova, el mismo del
que sale el codificador de imagen de `scene_ai`). Se ejecuta una vez en el equipo de desarrollo; el resultado
(`assets/sports/disciplinas_embeddings.npy` + `.json`) va en el repositorio y la app no necesita el codificador de
texto ni `tokenizers`.

    python tools/crear_embeddings_disciplinas.py [carpeta_con_el_modelo]

Usa el mismo modelo de texto que `tools/crear_embeddings_estancias.py` (lo descarga allí si falta). Las claves son
los ids de `assets/sports/disciplinas.json` (menos «otro»).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import crear_embeddings_estancias as CE  # noqa: E402

OUT = os.path.join(ROOT, "assets", "sports", "disciplinas_embeddings.npy")

PROMPTS = {
    "futbol": ["a photo of a soccer match", "football players running for the ball on a grass pitch",
               "a soccer goalkeeper diving to save a shot"],
    "futbol_sala": ["a photo of a futsal match on an indoor court", "indoor five-a-side football players in a sports hall"],
    "baloncesto": ["a photo of a basketball game", "a basketball player shooting at the hoop",
                   "basketball players on an indoor court"],
    "balonmano": ["a photo of a handball match", "a handball player jumping to throw the ball at the goal"],
    "voleibol": ["a photo of a volleyball match", "volleyball players jumping at the net to spike the ball",
                 "beach volleyball players on the sand"],
    "rugby": ["a photo of a rugby match", "rugby players in a scrum", "a rugby player running with the oval ball"],
    "hockey": ["a photo of a field hockey match", "a hockey player with a stick", "roller hockey players on a rink"],
    "waterpolo": ["a photo of a water polo match", "water polo players in a swimming pool with the ball"],
    "tenis": ["a photo of a tennis match", "a tennis player hitting the ball with a racket on a tennis court"],
    "padel": ["a photo of a padel match", "padel players on a glass-walled court with rackets"],
    "atletismo": ["a photo of an athletics competition", "a sprinter on a running track",
                  "an athlete doing the long jump or high jump"],
    "running": ["a photo of a road race", "runners with race bibs in a marathon on the street",
                "a trail running race in the mountains"],
    "ciclismo": ["a photo of a cycling race", "cyclists riding road bikes in a race", "a mountain bike race"],
    "natacion": ["a photo of a swimming competition", "a swimmer in a pool lane", "swimmers diving from the blocks"],
    "gimnasia": ["a photo of a gymnastics competition", "a gymnast on the balance beam",
                 "a rhythmic gymnast with a ribbon"],
    "artes_marciales": ["a photo of a martial arts fight", "two judo fighters on a tatami", "a karate or taekwondo bout",
                        "a boxing match in a ring"],
    "motor": ["a photo of a motor race", "racing cars on a circuit", "a motorcycle race on a track",
              "a rally car on a dirt road"],
}


def main(folder: str) -> None:
    CE.PROMPTS = PROMPTS
    CE.OUT = OUT
    CE.main(folder)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else
         os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos", "clip_texto"))
