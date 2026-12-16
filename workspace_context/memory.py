"""Memoria de elecciones (WORKSPACE CONTEXT ENGINE, fase 7; sin Qt).

Cada vez que eliges en el selector dónde abrir una carpeta, se anota qué palabras tenía su nombre (y las de sus
carpetas de arriba, con menos peso) y qué elegiste. La próxima carpeta con esas palabras recibe una evidencia de
fuente «memoria» hacia lo que sueles elegir. Solo en este equipo, en `%APPDATA%\\PhootFlow\\workspaces\\memoria.json`:

    {"schema": 1, "enabled": true,
     "words": {"concierto": {"events:disco": {"n": 4, "last": "2026-12-16", "profiles": {"concierto-noche": 3}}}}}

- Solo aprende de elecciones tuyas: no de lo que se abrió solo (carpeta ya trabajada, regla «sin preguntar»).
- Nunca toca perfiles ni reglas; nunca abre nada sola (la memoria no da `auto`).
- Apagada (`enabled` false) no escribe ni sugiere. «Olvidar lo aprendido» borra el archivo; también por palabra.
- Lo antiguo pesa menos (`HALF_LIFE_DAYS`); como mucho `MAX_WORDS` palabras (se olvidan las más viejas).
"""
from __future__ import annotations

import json
import math
import os
import time

from workspace_context.model import MEMORY, Evidence, normalize

SCHEMA = 1
NAME = "memoria.json"
MIN_LEN = 4
MAX_WORDS = 500
HALF_LIFE_DAYS = 180
PARENT_WEIGHT = 0.5      # una palabra de la carpeta de arriba cuenta la mitad
MIN_TIMES = 2            # con menos veces no se sugiere nada
STOP = set(normalize(
    "fotos foto sesion sesiones carpeta carpetas nueva nuevo varios varias editadas originales descartadas "
    "entrega export exportar raw jpg jpeg imagenes imagen photos pictures desktop escritorio documentos usuarios "
    "users downloads descargas enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre "
    "diciembre lunes martes miercoles jueves viernes sabado domingo temp appdata local roaming onedrive dropbox "
    "google drive icloud volumes home").split())


def path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "workspaces", NAME)


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def keywords(text: str) -> list[str]:
    """Palabras que sirven para recordar: sin tildes, ≥ 4 letras, sin números ni palabras de relleno."""
    out = []
    for w in normalize(text).split():
        if (len(w) >= MIN_LEN and not any(c.isdigit() for c in w) and w not in STOP and not w.startswith("tmp")
                and w not in out):
            out.append(w)
    return out


def load(cfg_dir: str) -> dict:
    p = path(cfg_dir)
    data = {"schema": SCHEMA, "enabled": True, "words": {}}
    if not os.path.isfile(p):
        return data
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError
    except (OSError, ValueError):
        try:
            os.replace(p, p + ".dañado")
        except OSError:
            pass
        return data
    data.update(raw)
    data["enabled"] = bool(data.get("enabled", True))
    if not isinstance(data.get("words"), dict):
        data["words"] = {}
    return data


def save(cfg_dir: str, data: dict) -> None:
    p = path(cfg_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**data, "schema": SCHEMA}, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def set_enabled(cfg_dir: str, on: bool) -> None:
    data = load(cfg_dir)
    data["enabled"] = bool(on)
    save(cfg_dir, data)


def forget(cfg_dir: str, word: str = "") -> bool:
    """Olvida todo (sin `word`) o lo de una palabra. Mantiene si estaba encendida."""
    data = load(cfg_dir)
    if word:
        if data["words"].pop(normalize(word), None) is None:
            return False
    else:
        data["words"] = {}
    save(cfg_dir, data)
    return True


def _folder_words(folder: str) -> tuple[list[str], list[str]]:
    folder = os.path.normpath(folder or "")
    name = keywords(os.path.basename(folder))
    up = os.path.dirname(folder)
    parents = []
    for _ in range(2):
        for w in keywords(os.path.basename(up)):
            if w not in name and w not in parents:
                parents.append(w)
        up = os.path.dirname(up)
    return name, parents


def record(cfg_dir: str, folder: str, target: str, profile: str = "", today: str = "") -> bool:
    """Anota que con esta carpeta elegiste `target` (y `profile`). Apagada, no hace nada."""
    data = load(cfg_dir)
    if not data["enabled"] or not target:
        return False
    name, parents = _folder_words(folder)
    if not name and not parents:
        return False
    today = today or _today()
    for w in name + parents:
        slot = data["words"].setdefault(w, {}).setdefault(target, {"n": 0, "last": today, "profiles": {}})
        slot["n"] = int(slot.get("n", 0)) + 1
        slot["last"] = today
        if profile:
            prof = slot.setdefault("profiles", {})
            prof[profile] = int(prof.get(profile, 0)) + 1
    if len(data["words"]) > MAX_WORDS:   # se olvidan las palabras usadas hace más tiempo
        newest = lambda w: max((t.get("last", "") for t in data["words"][w].values()), default="")  # noqa: E731
        for w in sorted(data["words"], key=newest)[:len(data["words"]) - MAX_WORDS]:
            data["words"].pop(w)
    save(cfg_dir, data)
    return True


def _age_weight(last: str, today: str) -> float:
    try:
        days = (time.mktime(time.strptime(today, "%Y-%m-%d")) - time.mktime(time.strptime(last, "%Y-%m-%d"))) / 86400
    except (ValueError, OverflowError):
        return 1.0
    return 0.5 ** (max(days, 0.0) / HALF_LIFE_DAYS)


def evidence(cfg_dir: str, folder: str, today: str = "", data: dict | None = None) -> list[Evidence]:
    """Evidencias «memoria» para la carpeta: por cada destino, la palabra que más lo apoya."""
    data = data if data is not None else load(cfg_dir)
    if not data["enabled"] or not data["words"]:
        return []
    today = today or _today()
    name, parents = _folder_words(folder)
    best: dict[str, Evidence] = {}
    for w, weight in [(x, 1.0) for x in name] + [(x, PARENT_WEIGHT) for x in parents]:
        slots = data["words"].get(w)
        if not slots:
            continue
        counts = {t: s.get("n", 0) * _age_weight(s.get("last", ""), today) for t, s in slots.items()}
        total = sum(counts.values())
        raw_total = sum(s.get("n", 0) for s in slots.values())
        if raw_total < MIN_TIMES or total <= 0:
            continue
        for t, c in counts.items():
            n = slots[t].get("n", 0)
            if n < MIN_TIMES:
                continue
            share = c / total
            strength = round(share * min(1.0, raw_total / 4) * weight, 3)
            if strength <= 0.15:
                continue
            where = "el nombre" if weight == 1.0 else "la carpeta de arriba"
            reason = f"Sueles abrir aquí las carpetas con «{w}» en {where} ({n} veces)"
            if t not in best or strength > best[t].strength:
                best[t] = Evidence(t, MEMORY, strength, reason)
    return sorted(best.values(), key=lambda e: -e.strength)


def preferred_profile(cfg_dir: str, folder: str, target: str, data: dict | None = None) -> str:
    """El perfil que más has elegido con ese destino para carpetas con estas palabras, o ''."""
    data = data if data is not None else load(cfg_dir)
    if not data["enabled"]:
        return ""
    name, parents = _folder_words(folder)
    votes: dict[str, int] = {}
    for w in name + parents:
        for pid, n in ((data["words"].get(w) or {}).get(target) or {}).get("profiles", {}).items():
            votes[pid] = votes.get(pid, 0) + int(n)
    return max(votes, key=votes.get) if votes else ""


def summary(cfg_dir: str) -> list[dict]:
    """Para la interfaz: [{word, target, n, last}] de lo más usado a lo menos."""
    data = load(cfg_dir)
    rows = [{"word": w, "target": t, "n": s.get("n", 0), "last": s.get("last", "")}
            for w, slots in data["words"].items() for t, s in slots.items()]
    return sorted(rows, key=lambda r: (-r["n"], r["word"]))


def strength_sum(evs) -> float:   # (para pruebas y depuración)
    return math.fsum(e.strength for e in evs)
