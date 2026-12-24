"""Escribe docs/modulos/fichas_modulos.md desde las fichas (assets/modulos/*.json), para leerlas y aprobarlas.

    python tools/fichas_modulos.py

Las fichas se editan en los JSON, no en el documento: la prueba comprueba que el documento es el de las fichas."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import module_cards as M  # noqa: E402

OUT = os.path.join(HERE, "docs", "modulos", "fichas_modulos.md")
STATE = {"available": "Disponible", "soon": "Próximamente"}


def _cell(t: str) -> str:
    return str(t).replace("|", "\\|").replace("\n", " ")


def render() -> str:
    cs = M.cards()
    _, rules = M._load()
    o = ["# Fichas de los módulos de PhootFlow", "",
         "Generado con `python tools/fichas_modulos.py` desde `assets/modulos/*.json`: se cambia en los JSON. Es la "
         "fuente única para las personas (bienvenida, ayuda, Academy) y para la IA (`module_cards.route`, que elige "
         "módulo). La licencia va aparte: la decide `workspaces.gate`, nunca la ficha.", "",
         "## Resumen", "", "| Módulo | Estado | En una frase |", "|---|---|---|"]
    for c in cs.values():
        o.append(f"| **{c['name']}** | {STATE.get(c['state'], c['state'])}"
                 f"{' · lugar común' if c.get('kind') == 'place' else ''} | {_cell(c['tagline'])} |")
    cmp = M.comparison()
    o += ["", "## Studio, Edits, Vector y Graphics", "", f"**{cmp['line']}**", "",
          "| Módulo | " + " | ".join(cmp["columns"].values()) + " |", "|---" * (len(cmp["columns"]) + 1) + "|"]
    for r in cmp["rows"]:
        o.append(f"| **{r['name']}** | " + " | ".join(_cell(r.get(k, "")) for k in cmp["columns"]) + " |")
    for c in cs.values():
        o += ["", f"## {c['name']}", "", "| | |", "|---|---|",
              f"| En una frase | {_cell(c['tagline'])} |",
              f"| Para qué sirve | {_cell(c['purpose'])} |",
              f"| Cuándo usarlo | {'<br>'.join('· ' + _cell(x) for x in c.get('use_when', []))} |"]
        if c.get("not_when"):
            o.append("| Cuándo no (y cuál entonces) | " + "<br>".join(
                f"· {_cell(x['when'])} → **{cs[x['use']]['name']}**" for x in c["not_when"]) + " |")
        o.append(f"| «Quiero…» | {'<br>'.join('· ' + _cell(x) for x in c.get('examples', []))} |")
        o.append(f"| Qué entra | {'<br>'.join('· ' + _cell(x) for x in c.get('inputs', []))} |")
        o.append(f"| Qué sale | {'<br>'.join('· ' + _cell(x) for x in c.get('outputs', []))} |")
        if c.get("next"):
            o.append("| Sigue con | " + "<br>".join(
                f"· **{cs[x['module']]['name']}**: {_cell(x['why'])}" for x in c["next"]) + " |")
        if c.get("meanwhile"):
            o.append("| Mientras tanto | " + "<br>".join(
                f"· **{cs[x['module']]['name']}**: {_cell(x['why'])}" for x in c["meanwhile"]) + " |")
        o.append("| Si vienes de… | " + "<br>".join(
            f"· **{_cell(x['program'])}**: {_cell(x['text'])}" for x in c.get("coming_from", [])) + " |")
        o.append(f"| Palabras | {_cell(', '.join(p for p, w in c.get('signals', []) if w > 0))} |")
        o.append(f"| De dónde sale | {_cell(c.get('source', ''))} |")
    o += ["", "## Los espacios de foto", "",
          "Salen al pulsar «?» o F1 dentro del espacio. No puntúan: a qué espacio va una petición está más abajo."]
    for c in M.spaces().values():
        name = lambda ref: M.card(ref)["name"]     # noqa: E731
        o += ["", f"### {c['name']}", "", "| | |", "|---|---|",
              f"| En una frase | {_cell(c['tagline'])} |", f"| Para qué sirve | {_cell(c['purpose'])} |",
              f"| Cuándo usarlo | {'<br>'.join('· ' + _cell(x) for x in c['use_when'])} |",
              "| Cuándo no (y cuál entonces) | " + "<br>".join(
                  f"· {_cell(x['when'])} → **{name(x['use'])}**" for x in c["not_when"]) + " |",
              f"| «Quiero…» | {'<br>'.join('· ' + _cell(x) for x in c['examples'])} |",
              f"| Qué entra | {'<br>'.join('· ' + _cell(x) for x in c['inputs'])} |",
              f"| Qué sale | {'<br>'.join('· ' + _cell(x) for x in c['outputs'])} |",
              "| Sigue con | " + "<br>".join(f"· **{name(x['module'])}**: {_cell(x['why'])}" for x in c["next"]) + " |",
              "| Si vienes de… | " + "<br>".join(
                  f"· **{_cell(x['program'])}**: {_cell(x['text'])}" for x in c["coming_from"]) + " |"]
    o += ["", "## Los que se confunden", "",
          "Si una petición encaja casi igual en los dos, se hace **una sola pregunta** con sus dos respuestas.", "",
          "| Pareja | Regla | Pregunta | Respuestas |", "|---|---|---|---|"]
    for f in rules["confusions"]:
        pair = " / ".join(cs[m]["name"] for m in f["pair"])
        ans = " · ".join(f"{v} → {cs[k]['name']}" for k, v in f["options"].items())
        o.append(f"| **{pair}** | {_cell(f['rule'])} | {_cell(f['question'])} | {_cell(ans)} |")
    g = rules["generic_question"]
    o += ["", f"Sin ninguna pista: «{g['question']}» " +
          " · ".join(f"{v} → {cs[k]['name']}" for k, v in g["options"].items()), "",
          "## Lo que va a un espacio", "",
          "Si la licencia no abre el espacio, se dice y se ofrece el módulo de al lado.", "",
          "| Petición | Espacio | Por qué | Si no se abre |", "|---|---|---|---|"]
    for w in rules.get("workspaces", []):
        inst = w.get("instead")
        o.append(f"| {_cell(', '.join(p for p, _ in w['words'][:4]))}… | {w['name']} | {_cell(w['why'])} | "
                 f"{_cell(cs[inst['module']]['name'] + ': ' + inst['why']) if inst else '—'} |")
    o += ["", "## Lo que PhootFlow no hace", "", "| Petición | Se dice | Y se ofrece |", "|---|---|---|"]
    for x in rules["out_of_scope"]:
        inst = x.get("instead")
        o.append(f"| {_cell(', '.join(p for p, _ in x['words'][:4]))}… | {_cell(x['message'])} | "
                 f"{_cell(cs[inst['module']]['name'] + ': ' + inst['why']) if inst else '—'} |")
    o += ["", "## Cómo se elige (sin IA)", "",
          "1. Se buscan las palabras de cada ficha en la petición (sin tildes, en plural, con faltas de oído como "
          "«imbitación» o «maketar», y una falta de letra en las palabras largas). Nombrar el módulo manda.",
          "2. Lo que PhootFlow no hace se dice y, si hay, se ofrece lo más parecido.",
          "3. Varios trabajos seguidos («…y luego…», «primero…») son un plan, en el orden dicho o en el de siempre: "
          + " → ".join(cs[m]["name"] for m in rules["pipeline"] if m in cs and m != "library") + ".",
          "4. Si dos módulos quedan casi igual, una pregunta; si nada encaja, la pregunta general. Con algo abierto, "
          "lo vago («quita el fondo») se hace ahí.",
          "5. Licencia y «próximamente»: se dice y se da alternativa. Elegir módulo nunca ejecuta nada.",
          "6. Con un modelo de IA el contrato es el mismo (`model_request` → `from_model`), y su respuesta se vuelve "
          "a comprobar.", ""]
    return "\n".join(o)


def main() -> None:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(render())
    print(OUT)


if __name__ == "__main__":
    main()
