"""«Entrégame 120» de EVENTS (D-430, D-433), sin Qt: elegir un número EXACTO de fotos para entregar.

Todo es una **propuesta**: aquí no se marca, mueve ni borra ninguna foto. Lo decidido a mano (`hand`: «in» fija,
«out» fuera) manda siempre. Reutiliza `celebration.curation` (puntuación dentro de cada momento, ráfagas) sin cambiarlo.

- Fila de foto (`row_of`): la de `celebration.photos` más `doubts` (por qué es dudosa) y `fixable`. Una foto dudosa no
  entra sola nunca (`Result.missing` dice cuántas faltan y `doubtful()` las enseña de mejor a peor); la que la persona
  aprobó en la revisión no es dudosa. Las descartadas no entran: hay que recuperarlas a mano en la revisión.
- Momentos (`split_moments`): los de CELEBRATION si la carpeta está en un proyecto (`celebration_moments`); si no, por
  las pausas en la hora, con nombre de horas que se puede cambiar.
- `Pick.propose()`: 1) lo fijado a mano y las ★; 2) lo que hace falta para los mínimos por persona y equipo (primero
  quien menos fotos tiene); 3) lo mejor de cada momento hasta su cupo. Los mínimos mandan sobre el reparto automático,
  nunca sobre el que se puso a mano.
- `Result`: qué falta y por qué (`short` = con las fotos buenas que hay no se puede; `unmet` = no cabe en el número) y
  `Pick.options()` = qué se puede ceder, cada opción resuelta de verdad.
- `swap` quita una y mete otra del mismo momento sin romper los mínimos; `undo` deshace cada paso.
- Motivos (`why`): solo lo que se ha medido.
- `<salida>/.phootflow/entregas.json`: la propuesta a medias (`draft`) y las entregas aceptadas, con nombre.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import time
import uuid
from dataclasses import dataclass, field

import numpy as np

import celebration.curation as CU

FILE = "entregas.json"
DEFAULT_N, DEFAULT_PERSON = 120, 3
MAX_N = 9999
SPREADS = ("auto", "equal", "hand")
DAMP = 0.75               # reparto «según lo que hubo»: un momento con 10 veces más fotos no se lleva 10 veces más
GAPS = (90, 45, 20, 10, 5)   # minutos de pausa que separan momentos, de menos a más momentos
MIN_BLOCK = 4             # un grupo suelto de menos fotos se junta con el de al lado
EYES_OK = 0.6             # por encima, «Ojos abiertos» es un motivo
ALIKE_BITS = 8            # dHash: dos elegidas tan parecidas se enseñan juntas en «Muy parecidas»
SOFT = 0.6                # nitidez por debajo de esta fracción de la mediana = blanda (como engine.FIX_SOFT)


def _team_min(n: int, teams: int) -> int:
    """El mínimo por equipo de fábrica: tres cuartas partes del número, a partes iguales."""
    return round(n * 0.75 / teams) if teams else 0


def default_request(n: int = DEFAULT_N, teams: int = 0) -> dict:
    return {"n": int(n), "person": DEFAULT_PERSON, "team": _team_min(n, teams), "team_auto": True, "burst": True,
            "favs": True, "spread": "auto", "quotas": {}, "skip": []}


def clean_request(r) -> dict:
    out = default_request()
    r = r if isinstance(r, dict) else {}

    def num(k, lo, hi):
        try:
            return max(lo, min(hi, int(r[k])))
        except (KeyError, TypeError, ValueError):
            return out[k]
    out.update(n=num("n", 1, MAX_N), person=num("person", 0, 99), team=num("team", 0, MAX_N),
               team_auto=bool(r.get("team_auto", False)), burst=bool(r.get("burst", True)), favs=bool(r.get("favs", True)),
               spread=r.get("spread") if r.get("spread") in SPREADS else "auto",
               skip=[str(x) for x in r.get("skip") or [] if x])
    q = r.get("quotas")
    out["quotas"] = {str(k): max(0, int(v)) for k, v in q.items() if isinstance(v, (int, float))} \
        if isinstance(q, dict) else {}
    return out


# ------------------------------------------------------------------ las fotos
def rows_of(photos) -> list[dict]:
    """Filas de las fotos analizadas de la sesión (`engine.Photo`), sin abrirlas."""
    import celebration.photos as CPH
    ok = [p for p in photos if p.thumb and not p.error and not (p.live or {}).get("out")]
    sharp = [p.sharp for p in ok if p.sharp > 0]
    med = float(np.median(sharp)) if len(sharp) >= 5 else 0.0
    return [_row(p, med, CPH.camera_name(p.meta or {})) for p in ok]


def _row(p, med: float, camera: str) -> dict:
    fix = [] if p.enhance else list(p.fix or [])
    doubts, fixable = [], False
    if not (p.reviewed and p.keep):                 # lo que la persona aprobó no se pone en duda
        if p.faces and p.eyes_open < CU.EYES_CLOSED:
            doubts.append("Ojos cerrados")
        if "caras" in fix:
            doubts.append("Cara poco nítida")
            fixable = True
        elif med and 0 < p.sharp < SOFT * med and not p.enhance:
            doubts.append("Poco nítida")
            fixable = True
        if "luz" in fix:
            doubts.append("Oscura")
            fixable = True
        if "Ojos cerrados" in doubts:
            fixable = False
    return {"key": os.path.basename(p.path), "name": p.name or os.path.basename(p.path), "source": "", "camera": camera,
            "time": p.when, "keep": bool(p.keep), "fav": bool(p.fav), "sharp": float(p.sharp),
            "face_sharp": float(p.face_sharp), "faces": int(p.faces), "eyes_open": float(p.eyes_open),
            "dhash": int(p.dhash or 0), "warn": "", "reason": p.reason or "", "doubts": doubts, "fixable": fixable}


# ------------------------------------------------------------------ momentos
def _hour(t) -> str:
    return f"{t:%H:%M}"


def split_moments(rows: list[dict], gap_min: float | None = None) -> tuple[list[dict], dict]:
    """([{id, name, auto}], {clave: id}) por las pausas en la hora. Sin `gap_min`, la pausa que deja entre 3 y 8
    momentos, si la hay. Las fotos sin hora van a «Sin hora»."""
    timed = sorted((r for r in rows if r["time"] is not None), key=lambda r: r["time"])
    if gap_min is None:
        best = None
        for g in GAPS:
            n = len(_blocks(timed, g))
            if best is None or (best[0] < 3 and best[0] < n <= 8):
                best = (n, g)
        gap_min = best[1] if best else GAPS[0]
    moments, assigned = [], {}
    days = {r["time"].date() for r in timed}
    for i, b in enumerate(_blocks(timed, gap_min)):
        a, z = b[0]["time"], b[-1]["time"]
        name = (f"{a:%d/%m} " if len(days) > 1 else "") + _hour(a) + (f" – {_hour(z)}" if _hour(a) != _hour(z) else "")
        mid = f"t{i + 1}"
        moments.append({"id": mid, "name": name, "auto": True})
        assigned.update({r["key"]: mid for r in b})
    loose = [r["key"] for r in rows if r["time"] is None]
    if loose:
        moments.append({"id": "sin_hora", "name": "Sin hora", "auto": True})
        assigned.update({k: "sin_hora" for k in loose})
    return moments, assigned


def _blocks(timed: list[dict], gap_min: float) -> list[list[dict]]:
    out: list[list[dict]] = []
    for r in timed:
        if out and (r["time"] - out[-1][-1]["time"]).total_seconds() <= gap_min * 60:
            out[-1].append(r)
        else:
            out.append([r])
    i = 0
    while len(out) > 1 and i < len(out):             # los grupos sueltos, con el vecino más cercano en el tiempo
        if len(out[i]) >= MIN_BLOCK:
            i += 1
            continue
        before = (out[i][0]["time"] - out[i - 1][-1]["time"]) if i else dt.timedelta.max
        after = (out[i + 1][0]["time"] - out[i][-1]["time"]) if i + 1 < len(out) else dt.timedelta.max
        j = i - 1 if before <= after else i
        out[j:j + 2] = [out[j] + out[j + 1]]
        i = j
    return out


def celebration_moments(cfg_dir: str, folder: str, rows: list[dict]) -> tuple[list[dict], dict] | None:
    """Los momentos de la cronología si la carpeta está enlazada en un proyecto de CELEBRATION (solo se lee)."""
    try:
        import celebration.photos as CPH
        import celebration.store as CS
        me = os.path.normcase(os.path.abspath(folder))
        if not os.path.isdir(os.path.join(cfg_dir, "celebration")):       # mirar no crea carpetas
            return None
        for it in CS.list_projects(cfg_dir):
            doc = CS.load(cfg_dir, it["id"])
            src = next((s for s in doc["sources"] if os.path.normcase(os.path.abspath(s["folder"])) == me), None)
            if src is None or not doc["moments"]:
                continue
            ps = []
            for r in rows:
                off = src["offsets"].get(r["camera"], 0)
                ps.append(dict(r, key=f"{src['id']}/{r['key']}",
                               time=r["time"] + dt.timedelta(seconds=off) if r["time"] else None))
            got = CPH.assign(doc, ps)
            assigned = {p["key"].split("/", 1)[1]: got[p["key"]] or "otros" for p in ps}
            used = set(assigned.values())
            ms = [{"id": m["id"], "name": m["name"], "auto": False} for m in doc["moments"] if m["id"] in used]
            if not ms:
                continue
            if "otros" in used:
                ms.append({"id": "otros", "name": "Fuera de la cronología", "auto": False})
            return ms, assigned
    except Exception:  # noqa: BLE001 — sin CELEBRATION o con un proyecto dañado, por las pausas
        return None
    return None


# ------------------------------------------------------------------ equipos (SPORTS) y personas
def teams_of(out_dir: str, cfg_dir: str, keys) -> tuple[dict, dict]:
    """({foto: {equipo}}, {equipo: nombre}) de lo **confirmado** en SPORTS para esta sesión; el rival no cuenta."""
    try:
        import sports.assign as SA
        d = SA.load(out_dir)
    except Exception:  # noqa: BLE001
        return {}, {}
    by_name = {}
    for k in keys:
        by_name[k] = by_name[os.path.splitext(k)[0]] = k
    got: dict[str, set] = {}
    for a in d["assign"]:
        if a["kind"] == "team" and a["state"] == "confirmed" and a["ref"] != SA.RIVAL and a["photo"] in by_name:
            got.setdefault(by_name[a["photo"]], set()).add(a["ref"])
    refs = {t for s in got.values() for t in s}
    names = {}
    if refs and d["club"]:
        try:
            import sports.store as SS
            names = {t["id"]: t["name"] for t in SS.load(cfg_dir, d["club"])["teams"]}
        except Exception:  # noqa: BLE001 — club de otro PC: los equipos se cuentan igual
            names = {}
    return got, {t: names.get(t) or f"Equipo {i + 1}" for i, t in enumerate(sorted(refs))}


def people_of(people) -> tuple[dict, dict]:
    """({foto: {persona}}, {persona: nombre}) de `people.People`; vacío sin caras."""
    if people is None:
        return {}, {}
    ids = people.groups()
    show = set(ids)
    idx = {k: s & show for k, s in people.index().items() if s & show}
    return idx, {p: people.name(p, i + 1) for i, p in enumerate(ids)}


# ------------------------------------------------------------------ resultado
@dataclass
class Result:
    keys: list = field(default_factory=list)       # las propuestas, en orden de hora
    target: int = 0
    good: int = 0                                  # fotos buenas y distintas que hay
    short: dict = field(default_factory=dict)      # {(«p»|«t», id): (tiene, pide, buenas que hay)}: no hay más buenas
    unmet: dict = field(default_factory=dict)      # … no cabe en el número pedido
    over: int = 0                                  # fijadas a mano y ★ que pasan del número
    needed: int = 0                                # con cuántas se cumple todo lo que se puede cumplir

    @property
    def missing(self) -> int:
        return max(0, self.target - len(self.keys))

    @property
    def exact(self) -> bool:
        return len(self.keys) == self.target

    @property
    def fits(self) -> bool:
        return not self.unmet and not self.over


class Pick:
    """La elección en curso. `rows` de `rows_of`; `people`/`teams` = {foto: {ids}} con sus nombres."""

    def __init__(self, rows: list[dict], moments: list[dict] | None = None, assigned: dict | None = None,
                 people: dict | None = None, names: dict | None = None, teams: dict | None = None,
                 team_names: dict | None = None, request: dict | None = None):
        self.rows = sorted(rows, key=lambda r: (r["time"] is None, r["time"] or dt.datetime.min, r["key"]))
        self.by_key = {r["key"]: r for r in self.rows}
        self.people, self.names = people or {}, names or {}
        self.teams, self.team_names = teams or {}, team_names or {}
        self.expr: dict = {}                       # {foto: [expresión de cada cara]} si se ha leído
        self.request = clean_request(request) if request else default_request(teams=len(self.team_names))
        self.hand: dict[str, str] = {}
        self.sel: list[str] = []
        self.result = Result()
        self.cover: dict[str, list] = {}           # foto → por quién entró (mínimos)
        self._undo: list = []
        if moments is None:
            moments, assigned = split_moments(self.rows)
        self.set_moments(moments, assigned or {})

    # ---- momentos
    def set_moments(self, moments: list[dict], assigned: dict) -> None:
        self.moments = [dict(m) for m in moments]
        ids = {m["id"] for m in self.moments}
        self.assigned = {k: assigned.get(k, "") for k in self.by_key}
        if any(m not in ids for m in self.assigned.values()):
            self.moments.append({"id": "otros", "name": "Otras", "auto": True})
            self.assigned = {k: m if m in ids else "otros" for k, m in self.assigned.items()}
        self.seqs = CU.sequences(self.rows)
        self.seq_n = CU.seq_sizes(self.seqs)
        self._score()

    def _score(self) -> None:
        doc = {"moments": [{"id": m["id"], "kind": "", "priority": "media", "status": ""} for m in self.moments],
               "selection": {}}
        self.scores = CU.score(doc, self.rows, self.assigned)
        self.best_of: dict[int, str] = {}
        for r in self.rows:                        # la mejor de cada ráfaga: antes una buena que una dudosa
            s = self.seqs.get(r["key"])
            if s is not None and r["keep"]:
                b = self.best_of.get(s)
                if b is None or self._rank(r["key"]) > self._rank(b):
                    self.best_of[s] = r["key"]

    def _rank(self, k: str) -> tuple:
        return not self.by_key[k]["doubts"], self.scores[k]["score"]

    def rename_moment(self, mid: str, name: str) -> None:
        name = " ".join(name.split())
        for m in self.moments:
            if m["id"] == mid and name:
                m.update(name=name, auto=False)

    def join_moment(self, mid: str) -> None:
        """Junta un momento con el siguiente (el último, con el anterior)."""
        i = next((i for i, m in enumerate(self.moments) if m["id"] == mid), None)
        if i is None or len(self.moments) < 2:
            return
        a, b = (i, i + 1) if i + 1 < len(self.moments) else (i - 1, i)
        keep, gone = self.moments[a], self.moments[b]
        if keep["auto"] and gone["auto"] and " – " in keep["name"] + gone["name"]:
            keep["name"] = keep["name"].split(" – ")[0] + " – " + gone["name"].split(" – ")[-1]
        elif keep["auto"] and not gone["auto"]:
            keep.update(name=gone["name"], auto=False)
        ms = [m for m in self.moments if m is not gone]
        self.request["quotas"].pop(gone["id"], None)
        self.request["quotas"].pop(keep["id"], None)
        self.set_moments(ms, {k: keep["id"] if m == gone["id"] else m for k, m in self.assigned.items()})

    def moment_name(self, mid: str) -> str:
        return next((m["name"] for m in self.moments if m["id"] == mid), "")

    # ---- candidatas
    def eligible(self, k: str) -> bool:
        """Puede entrar sola: conservada, no puesta fuera, sin dudas (o fijada a mano)."""
        r = self.by_key.get(k)
        if r is None:
            return False
        h = self.hand.get(k)
        return h == "in" or (h != "out" and r["keep"] and (not r["doubts"] or (r["fav"] and self.request["favs"])))

    def _fixed(self) -> list[str]:
        out = [k for k, h in self.hand.items() if h == "in" and k in self.by_key]
        if self.request["favs"]:
            out += [r["key"] for r in self.rows if r["fav"] and r["keep"] and self.hand.get(r["key"]) is None]
        return list(dict.fromkeys(out))

    def _pool(self, fixed: list[str]) -> list[str]:
        """Las que se pueden proponer: con «una por ráfaga», la mejor de cada una y ninguna de las que ya tienen fija."""
        taken = {self.seqs[k] for k in fixed if k in self.seqs}
        best: dict = {}
        out = []
        for r in self.rows:
            k = r["key"]
            if not self.eligible(k):
                continue
            s = self.seqs.get(k) if self.request["burst"] else None
            if s is None:
                out.append(k)
            elif s not in taken and (s not in best or self._rank(k) > self._rank(best[s])):
                best[s] = k
        return out + list(best.values())

    # ---- mínimos
    def reqs(self) -> dict:
        """{(«p», persona) | («t», equipo): mínimo} según lo pedido."""
        r, out = self.request, {}
        if r["person"]:
            out.update({("p", p): r["person"] for p in self.names if p not in r["skip"]})
        if r["team"]:
            out.update({("t", t): r["team"] for t in self.team_names})
        return out

    def who(self, k: str) -> set:
        return {("p", p) for p in self.people.get(k, ())} | {("t", t) for t in self.teams.get(k, ())}

    def label(self, w: tuple) -> str:
        return (self.names if w[0] == "p" else self.team_names).get(w[1], "")

    def count(self, w: tuple, keys=None) -> int:
        src = self.people if w[0] == "p" else self.teams
        return sum(1 for k in (self.sel if keys is None else keys) if w[1] in src.get(k, ()))

    def moment_counts(self, keys=None) -> dict:
        out = {m["id"]: 0 for m in self.moments}
        for k in self.sel if keys is None else keys:
            out[self.assigned[k]] += 1
        return out

    # ---- reparto por momentos
    def quotas(self, n: int | None = None, avail: dict | None = None) -> dict:
        """{momento: cuántas}: suma `n` si hay bastantes. Los puestos a mano se respetan; los demás se ajustan."""
        r = self.request
        n = r["n"] if n is None else n
        if avail is None:
            fixed = self._fixed()
            avail = self.moment_counts(set(fixed) | set(self._pool(fixed)))
        hand = {m: min(q, avail.get(m, 0)) for m, q in r["quotas"].items() if m in avail} \
            if r["spread"] == "hand" else {}
        total = {m: 0 for m in avail}
        for k in self.by_key:
            total[self.assigned[k]] += 1
        w = {m: (1.0 if r["spread"] == "equal" else total[m] ** DAMP) for m in avail if m not in hand}
        out = dict(hand)
        out.update(_share(max(0, n - sum(hand.values())), w, avail))
        return {m["id"]: out.get(m["id"], 0) for m in self.moments}

    # ---- proponer
    def propose(self) -> Result:
        res, cover = self._solve(self.request["n"])
        self.sel, self.cover, self.result = list(res.keys), cover, res
        return res

    def _solve(self, n: int) -> tuple[Result, dict]:
        fixed = self._fixed()
        pool = self._pool(fixed)
        avail = self.moment_counts(set(fixed) | set(pool))
        res = Result(target=n, good=len(set(fixed) | set(pool)))
        need = self.reqs()
        have_max = {w: self.count(w, set(fixed) | set(pool)) for w in need}
        want = {w: min(v, have_max[w]) for w, v in need.items()}
        if len(fixed) >= n:
            res.over = len(fixed) - n
            sel, cover = fixed, {}
        else:
            hard = self.quotas(n, avail) if self.request["spread"] == "hand" else {}
            hard = {m: q for m, q in hard.items() if m in self.request["quotas"]}
            soft = self.quotas(n, avail)
            sel, cover = self._cover(fixed, pool, want, n, soft, hard)
            sel = self._fill(sel, pool, n, soft)
        for w, v in need.items():
            c = self.count(w, sel)
            if c < want[w]:
                res.unmet[w] = (c, v, have_max[w])
            elif c < v:
                res.short[w] = (c, v, have_max[w])
        res.needed = n
        if res.unmet:
            free, _c = self._cover(fixed, pool, want, len(pool) + len(fixed), {}, {})
            res.needed = max(n + 1, len(free))
        order = {r["key"]: i for i, r in enumerate(self.rows)}
        res.keys = sorted(sel, key=order.__getitem__)
        return res, cover

    def _cover(self, fixed, pool, want: dict, n: int, soft: dict, hard: dict) -> tuple[list, dict]:
        """Lo menos posible para los mínimos: cada vez, la foto que más necesidades cubre, pesando más quien menos
        fotos buenas tiene; a igualdad, dentro del cupo de su momento y la mejor. Luego se quita lo que sobra."""
        ws = [w for w in want if want[w]]
        sel, cover = list(fixed), {}
        if not ws or not pool:
            return sel, cover
        col = {w: j for j, w in enumerate(ws)}
        cand = [k for k in pool if k not in set(fixed) and any(w in col for w in self.who(k))]
        if not cand:
            return sel, cover
        M = np.zeros((len(cand), len(ws)), np.float32)
        for i, k in enumerate(cand):
            for w in self.who(k):
                if w in col:
                    M[i, col[w]] = 1.0
        left = np.array([want[w] - self.count(w, fixed) for w in ws], np.float32)
        rare = 1.0 / np.maximum(M.sum(0), 1.0)
        sc = np.array([self.scores[k]["score"] for k in cand], np.float32)
        mom = [self.assigned[k] for k in cand]
        used = self.moment_counts(fixed)
        free = np.ones(len(cand), bool)
        rows_m: dict = {}
        for i, m in enumerate(mom):
            rows_m.setdefault(m, []).append(i)
        blocked = np.zeros(len(cand), bool)
        room = np.ones(len(cand), np.float32)
        for m, idx in rows_m.items():
            blocked[idx] = m in hard and used[m] >= hard[m]
            room[idx] = 1.0 if used[m] < soft.get(m, n) else 0.0
        took: list[int] = []
        while len(sel) < n:
            open_ = (left > 0).astype(np.float32)
            if not open_.any():
                break
            hits = M @ open_
            val = np.where(free & ~blocked & (hits > 0), hits + 4.0 * (M @ (open_ * rare)) + 0.3 * room + 0.5 * sc, -1.0)
            i = int(np.argmax(val))
            if val[i] < 0:
                break
            free[i] = False
            took.append(i)
            sel.append(cand[i])
            cover[cand[i]] = [ws[j] for j in np.flatnonzero(M[i] * open_)]
            left -= M[i]
            m = mom[i]
            used[m] += 1
            idx = rows_m[m]
            blocked[idx] = m in hard and used[m] >= hard[m]
            room[idx] = 1.0 if used[m] < soft.get(m, n) else 0.0
        for i in sorted(took, key=lambda i: sc[i]):      # las que ya no hacen falta por lo que entró después
            on = M[i] > 0
            if (left[on] + 1 <= 0).all():
                left += M[i]
                sel.remove(cand[i])
                cover.pop(cand[i], None)
        return sel, cover

    def _fill(self, sel: list, pool: list, n: int, soft: dict) -> list:
        """El resto, lo mejor de cada momento hasta su cupo; a igualdad, quien menos sale."""
        sel, have = list(sel), set(sel)
        used = self.moment_counts(sel)
        rest: dict = {}
        for k in pool:
            if k not in have:
                rest.setdefault(self.assigned[k], []).append(k)
        want = {m: max(0, soft.get(m, 0) - used[m]) for m in rest}
        cap = {m: len(ks) for m, ks in rest.items()}
        hand = self.request["quotas"] if self.request["spread"] == "hand" else {}
        room = n - len(sel)
        if sum(want.values()) != room:                   # los mínimos se han llevado parte del cupo de otros
            w = {m: float(v) for m, v in want.items() if v}
            if sum(want.values()) < room:
                extra = {m: cap[m] - want[m] for m in rest if m not in hand}
                add = _share(room - sum(want.values()), {m: float(c) for m, c in extra.items() if c > 0}, extra)
                want = {m: want[m] + add.get(m, 0) for m in rest}
            else:
                want = _share(room, w, want)
        seen: dict = {}
        for k in sel:
            for p in self.people.get(k, ()):
                seen[p] = seen.get(p, 0) + 1
        for m, ks in rest.items():
            q = min(want.get(m, 0), len(ks))
            if q <= 0:
                continue
            ks = sorted(ks, key=lambda k: -self.scores[k]["score"])
            head = ks[:max(q * 3, 40)]                   # solo entre las mejores: que salga más gente no baja la calidad
            for _ in range(q):
                b = max(head, key=lambda k: self.scores[k]["score"] - self._tired(k, seen))
                head.remove(b)
                sel.append(b)
                for p in self.people.get(b, ()):
                    seen[p] = seen.get(p, 0) + 1
        return sel

    def _tired(self, k: str, seen: dict) -> float:
        ps = self.people.get(k, ())
        return min(0.2, 0.01 * sum(seen.get(p, 0) for p in ps) / len(ps)) if ps else 0.0

    # ---- si no cuadra
    def options(self) -> list[dict]:
        """Qué se puede ceder, resuelto de verdad: [{id, title, text, n, request, unmet}], la primera recomendada."""
        r0, res = self.request, self.result
        out = []
        if res.over:                                     # más fijas y ★ que fotos pedidas: nunca se quita una sola
            n = len(res.keys)
            out.append({"id": "more", "title": f"Entregar {n}", "text": "Entran todas las que has fijado y tus ★.",
                        "n": n, "unmet": 0, "request": dict(copy.deepcopy(r0), n=n, team_auto=False)})
            if r0["favs"] and any(self.by_key[k]["fav"] and self.hand.get(k) != "in" for k in res.keys):
                out.append({"id": "favs", "title": "Que las ★ no sean fijas",
                            "text": f"Compiten con las demás hasta quedarse en {r0['n']}.", "n": r0["n"], "unmet": 0,
                            "request": dict(copy.deepcopy(r0), favs=False)})
            return out
        if not res.unmet:
            return out

        def attempt(oid, title, text, **ch):
            keep = self.request
            self.request = dict(copy.deepcopy(r0), **ch)
            try:
                got, _c = self._solve(self.request["n"])
                out.append({"id": oid, "title": title, "text": text(got), "n": len(got.keys), "unmet": len(got.unmet),
                            "request": copy.deepcopy(self.request)})
            finally:
                self.request = keep
        p_un = [w for w in res.unmet if w[0] == "p"]
        if p_un and r0["person"] > 1:
            lo = 0
            for p in range(r0["person"] - 1, 0, -1):
                keep = self.request
                self.request = dict(r0, person=p)
                try:
                    if not any(w[0] == "p" for w in self._solve(r0["n"])[0].unmet):
                        lo = p
                        break
                finally:
                    self.request = keep
            if lo:
                attempt("person", f"Bajar a {lo} por persona",
                        lambda g: f"Todas salen al menos {_times(lo)}" + (f", menos {self._list(g.short)}: no hay más "
                                                                         "fotos buenas" if g.short else "") + ".",
                        person=lo, team_auto=False)
        t_un = [w for w in res.unmet if w[0] == "t"]
        if t_un and r0["team"] > 1:
            lo = min(res.unmet[w][0] for w in t_un)
            if lo > 0:
                attempt("team", f"Bajar a {lo} por equipo", lambda g: f"Cada equipo sale en {lo} fotos o más.", team=lo, team_auto=False)
        if r0["spread"] == "hand":
            attempt("spread", "Dejar que el reparto se ajuste solo",
                    lambda g: "Los momentos que pusiste a mano pueden cambiar." + _left(g), spread="auto", quotas={}, team_auto=False)
        if res.needed > r0["n"]:
            attempt("more", f"Entregar {res.needed}",
                    lambda g: "Se cumple todo lo que has pedido" + (f", menos lo de {self._list(g.short)}" if g.short
                                                                   else "") + "." + _left(g),
                    n=res.needed, team_auto=False)
        k = len(res.unmet)
        out.append({"id": "same", "title": f"Seguir con {r0['n']}, aunque falte",
                    "text": f"{self._list(res.unmet)} {'se queda' if k == 1 else 'se quedan'} por debajo de lo que "
                            "pedías.", "n": len(res.keys), "unmet": k, "request": copy.deepcopy(r0)})
        return out

    def _list(self, ws, top: int = 3) -> str:
        ns = [self.label(w) for w in ws]
        if len(ns) > top:
            return ", ".join(ns[:top]) + f" y {len(ns) - top} más"
        return " y ".join([", ".join(ns[:-1]), ns[-1]] if len(ns) > 1 else ns)

    def doubtful(self) -> list[str]:
        """Las que no entran solas (dudosas, o repetidas de una ráfaga ya representada), de mejor a peor."""
        have = set(self.sel)
        used = {self.seqs[k] for k in have if k in self.seqs}
        out = []
        for r in self.rows:
            k = r["key"]
            if k in have or not r["keep"] or self.hand.get(k) == "out":
                continue
            rep = self.request["burst"] and self.seqs.get(k) in used and k in self.seqs
            if r["doubts"] or rep:
                out.append((len(r["doubts"]) + rep, -self.scores[k]["score"], k))
        return [k for *_x, k in sorted(out)]

    # ---- a mano
    def _step(self) -> None:
        self._undo.append((list(self.sel), dict(self.hand), copy.deepcopy(self.request), self.result, dict(self.cover)))
        del self._undo[:-200]

    def can_undo(self) -> bool:
        return bool(self._undo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self.sel, self.hand, self.request, self.result, self.cover = self._undo.pop()
        return True

    def set_request(self, **ch) -> Result:
        """Cambia lo pedido y vuelve a proponer; lo decidido a mano se queda."""
        self._step()
        if "team" in ch:                                  # puesto a mano: ya no sigue al número
            ch.setdefault("team_auto", False)
        self.request = clean_request(dict(self.request, **ch))
        self.fit_team()
        return self.propose()

    def fit_team(self) -> None:
        """El mínimo por equipo de fábrica sigue al número pedido; el que se puso a mano, no."""
        if self.request["team_auto"]:
            self.request["team"] = _team_min(self.request["n"], len(self.team_names))

    def set_quota(self, mid: str, q: int) -> None:
        """Un momento a mano; los demás se ajustan para que siga saliendo el número."""
        cur = self.quotas()
        if self.request["spread"] != "hand":
            self.request.update(spread="hand", quotas={})
        others = sum(v for m, v in self.request["quotas"].items() if m != mid)
        self.request["quotas"][mid] = max(0, min(int(q), self.request["n"] - others))
        if len(self.request["quotas"]) >= len(cur):       # el último libre: se suelta el que se tocó antes
            old = next(m for m in self.request["quotas"] if m != mid) if len(cur) > 1 else None
            if old:
                self.request["quotas"].pop(old)

    def pin(self, k: str, on: bool = True) -> None:
        """Fija una foto que ya está: no la quita ninguna propuesta nueva."""
        self._step()
        if on:
            self.hand[k] = "in"
        elif self.hand.get(k) == "in":
            self.hand.pop(k)
        self._refresh()

    def drop(self, k: str) -> None:
        """Quita una sin meter otra: el número pedido baja en uno."""
        if k not in self.sel:
            return
        self._step()
        self.sel.remove(k)
        self.hand[k] = "out"
        self.request["n"] = max(1, self.request["n"] - 1)
        self._refresh()

    def complete(self, keys) -> None:
        """Mete a mano estas (de las dudosas) y deja el número en las que queden: un solo paso."""
        self._step()
        for k in keys:
            if k not in self.sel and k in self.by_key and self.by_key[k]["keep"]:
                self.sel.append(k)
                self.hand[k] = "in"
        self.request["n"] = max(1, len(self.sel))
        self._refresh()

    def skip_person(self, p: str, on: bool = True) -> None:
        """No pedir un mínimo para esa persona (público, un familiar…), sin cambiar lo elegido."""
        self._step()
        s = [x for x in self.request["skip"] if x != p]
        self.request["skip"] = s + [p] if on else s
        self._refresh()

    def leaves_for(self, k: str) -> str | None:
        """La que saldría si se mete `k` a mano, sin hacerlo."""
        gone = self.add(k)
        if k in self.sel:
            self.undo()
        return gone

    def candidates(self, k: str, top: int = 12) -> list[str]:
        """Las que pueden entrar por `k`, la que toca primero: que nadie se quede por debajo de su mínimo, del mismo
        momento y, luego, la mejor (del mismo equipo a igualdad)."""
        rest = [x for x in self.sel if x != k]
        need = {w: v - self.count(w, rest) for w, v in self.reqs().items()}
        lack = {w for w, d in need.items() if d > 0}
        have = set(self.sel)
        used = {self.seqs[x] for x in rest if x in self.seqs} if self.request["burst"] else set()
        team, m0 = self.teams.get(k, set()), self.assigned[k]
        out = []
        for x in (r["key"] for r in self.rows):
            if x in have or self.hand.get(x) == "out" or not self.eligible(x):
                continue
            if x in self.seqs and self.seqs[x] in used:
                continue
            out.append((-len(self.who(x) & lack), self.assigned[x] != m0, not (team & self.teams.get(x, set())),
                        -self.scores[x]["score"], x))
        out.sort()
        return [x for *_y, x in out[:top]]

    def swap(self, k: str, new: str | None = None) -> str | None:
        """Quita `k` (no se vuelve a proponer) y mete otra: `new`, o la que toca. None si no queda ninguna."""
        if k not in self.sel:
            return None
        chosen = new is not None
        if new is None:
            new = next(iter(self.candidates(k, 1)), None)
        if new is None or new in self.sel or new not in self.by_key:
            return None
        self._step()
        rest = [x for x in self.sel if x != k]
        lack = [w for w, v in self.reqs().items() if self.count(w, rest) < v and w in self.who(new)]
        self.sel[self.sel.index(k)] = new
        self.hand[k] = "out"
        self.cover.pop(k, None)
        if chosen:
            self.hand[new] = "in"
        elif lack:
            self.cover[new] = lack
        self._refresh()
        return new

    def add(self, k: str) -> str | None:
        """Mete una foto elegida a mano sin cambiar el número: sale la que menos falta hace del mismo momento (o de
        otro). Si aún no se llega al número, no sale ninguna. Devuelve la que sale."""
        if k in self.sel or k not in self.by_key or not self.by_key[k]["keep"]:
            return None
        self._step()
        gone = None
        if len(self.sel) >= self.request["n"]:
            need = {w: v for w, v in self.reqs().items()}
            cnt = {w: self.count(w) for w in need}
            mine = self.who(k)
            fixed = set(self._fixed())

            def cost(x):
                hurt = sum(1 for w in self.who(x) if w in need and cnt[w] + (w in mine) - 1 < need[w])
                same = self.seqs.get(x) is not None and self.seqs.get(x) == self.seqs.get(k)
                return hurt, not same, self.assigned[x] != self.assigned[k], self.scores[x]["score"]
            free = [x for x in self.sel if x not in fixed]
            if free:
                gone = min(free, key=cost)
                self.sel.remove(gone)
                self.cover.pop(gone, None)
        self.sel.append(k)
        self.hand[k] = "in"
        self._refresh()
        return gone

    def set_count(self, n: int) -> None:
        """Quedarse con las que hay (o con `n`) sin volver a proponer."""
        self._step()
        self.request["n"] = max(1, int(n))
        self._refresh()

    def _refresh(self) -> None:
        """Rehace las cuentas de lo elegido ahora, sin cambiarlo."""
        order = {r["key"]: i for i, r in enumerate(self.rows)}
        self.sel.sort(key=order.__getitem__)
        res = Result(keys=list(self.sel), target=self.request["n"], good=self.result.good, needed=self.request["n"])
        fixed = self._fixed()
        pool = set(fixed) | set(self._pool(fixed)) | set(self.sel)
        for w, v in self.reqs().items():
            c = self.count(w)
            if c < v:
                m = self.count(w, pool)
                (res.unmet if c < min(v, m) else res.short)[w] = (c, v, m)
        res.over = max(0, len(self.sel) - self.request["n"])
        self.result = res

    # ---- motivos
    def why(self, k: str) -> tuple[list[str], list[str]]:
        """(a favor, en contra), solo con lo medido. El primero a favor es el que se enseña bajo la foto."""
        r, s = self.by_key[k], self.scores[k]
        good, bad = [], list(r["doubts"])
        if self.hand.get(k) == "in":
            good.append("La has fijado tú")
        if r["fav"]:
            good.append("★ Tuya")
        for w in sorted(self.cover.get(k, ()), key=lambda w: (w[0], self.count(w)))[:2]:
            nm = self.label(w)
            if w[0] == "p" and self.count(w) <= self.request["person"]:
                good.append(f"Hace falta para {nm}")
            elif w[0] == "t" and self.count(w) <= self.request["team"]:
                good.append(f"Hace falta para {nm}")
        q = self.seqs.get(k)
        if q is not None and self.best_of.get(q) == k:
            good.append(f"La mejor de una ráfaga de {self.seq_n[q]}")
        elif q is not None:
            bad.append(f"Hay otra mejor en su ráfaga de {self.seq_n[q]}")
        if any(x.startswith("De las más nítidas") for x in s["why"]):
            good.append("Cara de las más nítidas" if r["faces"] else "De las más nítidas")
        ex = [e for e in self.expr.get(k, ()) if e]
        if ex:
            import eyes
            iss = {i for e in ex for i in e.get("issues", ())} - {"eyes"}
            if not iss and max(e.get("smile", 0) for e in ex) >= eyes.EXPR_SMILE:
                good.append("Buena expresión")
            bad += [eyes.EXPR_ISSUES[i] for i in sorted(iss) if i in eyes.EXPR_ISSUES]
        if r["faces"] and r["eyes_open"] >= EYES_OK:
            good.append("Ojos abiertos")
        if any(x.startswith("De las menos nítidas") for x in s["issues"]) and not r["doubts"]:
            bad.append("De las menos nítidas de su momento")
        if not r["keep"]:
            bad.append("Descartada" + (f": {r['reason']}" if r["reason"] else ""))
        if not good:
            good.append(f"De las mejores de «{self.moment_name(self.assigned[k])}»")
        return good, bad

    def burst(self, k: str) -> list[str]:
        """Las de su ráfaga, por hora (ella incluida)."""
        q = self.seqs.get(k)
        return [r["key"] for r in self.rows if self.seqs.get(r["key"]) == q] if q is not None else [k]

    def alike(self) -> list[tuple[str, str]]:
        """Parejas elegidas casi iguales (que no son de la misma ráfaga: otro momento o más separadas)."""
        ks = [k for k in self.sel if self.by_key[k]["dhash"]]
        out = []
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                if CU._ham(self.by_key[a]["dhash"], self.by_key[b]["dhash"]) <= ALIKE_BITS:
                    out.append((a, b))
        return out

    def people_table(self) -> list[dict]:
        """[{id, name, have, want, avail, photos}] de quien menos sale a quien más."""
        fixed = self._fixed()
        pool = set(fixed) | set(self._pool(fixed)) | set(self.sel)
        want = self.request["person"]
        out = []
        for p, nm in self.names.items():
            out.append({"id": p, "name": nm, "have": self.count(("p", p)), "want": 0 if p in self.request["skip"]
                        else want, "avail": self.count(("p", p), pool), "photos": self.count(("p", p), self.by_key)})
        return sorted(out, key=lambda d: (d["have"] - d["want"] >= 0, d["have"], d["name"].lower()))

    def photos_with(self, p: str) -> list[str]:
        """Las fotos de una persona que no están elegidas, las buenas primero."""
        have = set(self.sel)
        return sorted((k for k, s in self.people.items() if p in s and k in self.by_key and k not in have
                       and self.by_key[k]["keep"]),
                      key=lambda k: (len(self.by_key[k]["doubts"]), -self.scores[k]["score"]))

    # ---- guardar
    def to_json(self) -> dict:
        return {"request": copy.deepcopy(self.request), "sel": list(self.sel), "hand": dict(self.hand),
                "moments": [dict(m) for m in self.moments], "assigned": dict(self.assigned)}

    def from_json(self, d: dict) -> bool:
        """Recupera una propuesta a medias. Lo que ya no está o se ha descartado se cae. True si queda algo."""
        if not isinstance(d, dict) or not isinstance(d.get("sel"), list):
            return False
        self.request = clean_request(d.get("request"))
        ms = [m for m in d.get("moments") or [] if isinstance(m, dict) and m.get("id") and m.get("name")]
        if ms and isinstance(d.get("assigned"), dict):
            self.set_moments([{"id": str(m["id"]), "name": str(m["name"]), "auto": bool(m.get("auto"))} for m in ms],
                             d["assigned"])
        hand = d.get("hand") if isinstance(d.get("hand"), dict) else {}
        self.hand = {k: h for k, h in hand.items() if k in self.by_key and h in ("in", "out")
                     and (h == "out" or self.by_key[k]["keep"])}
        self.sel = [k for k in dict.fromkeys(d["sel"]) if k in self.by_key and self.by_key[k]["keep"]]
        self._refresh()
        return bool(self.sel)


def _times(n: int) -> str:
    return "una vez" if n == 1 else f"{n} veces"


def _left(g: Result) -> str:
    return f" A {len(g.unmet)} les seguiría faltando." if g.unmet else ""


def _share(n: int, weights: dict, caps: dict) -> dict:
    """Reparte `n` enteros en proporción a los pesos sin pasar de `caps` (mayores restos). Con sitio, suma `n`."""
    out = {m: 0 for m in weights}
    live = {m: w for m, w in weights.items() if w > 0 and caps.get(m, 0) > 0}
    left = min(int(n), sum(caps[m] for m in live))
    while left > 0 and live:
        tot = sum(live.values())
        raw = {m: left * w / tot for m, w in live.items()}
        full = [m for m in live if raw[m] >= caps[m] - out[m]]
        if full:                                       # los que se llenan, llenos; lo que sobra, entre los demás
            for m in full:
                left -= caps[m] - out[m]
                out[m] = caps[m]
                live.pop(m)
            continue
        base = {m: int(v) for m, v in raw.items()}
        rest = left - sum(base.values())
        for m in sorted(live, key=lambda m: (base[m] - raw[m], str(m)))[:rest]:
            base[m] += 1
        for m, v in base.items():
            out[m] += v
        break
    return out


# ------------------------------------------------------------------ disco: propuesta a medias y entregas aceptadas
def _path(work_dir: str) -> str:
    return os.path.join(work_dir, FILE)


def load(work_dir: str) -> dict:
    """{"v", "draft": dict | None, "deliveries": [...]}; un archivo dañado se aparta, no se pisa."""
    p = _path(work_dir)
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError
    except FileNotFoundError:
        d = {}
    except ValueError:
        try:
            os.replace(p, p + ".dañado")
        except OSError:
            pass
        d = {}
    except OSError:
        d = {}
    out = dict(d)
    out["v"] = 1
    out["draft"] = d.get("draft") if isinstance(d.get("draft"), dict) else None
    out["deliveries"] = [x for x in d.get("deliveries") or [] if isinstance(x, dict) and x.get("id")
                         and isinstance(x.get("keys"), list)]
    return out


def save(work_dir: str, d: dict) -> None:
    os.makedirs(work_dir, exist_ok=True)
    tmp = _path(work_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _path(work_dir))


def save_draft(work_dir: str, pick: Pick | None) -> None:
    d = load(work_dir)
    d["draft"] = pick.to_json() if pick is not None else None
    save(work_dir, d)


def free_name(d: dict, name: str) -> str:
    name = " ".join((name or "").split()) or "Entrega"
    used = {x.get("name", "").lower() for x in d["deliveries"]}
    if name.lower() not in used:
        return name
    i = 2
    while f"{name} ({i})".lower() in used:
        i += 1
    return f"{name} ({i})"


def accept(work_dir: str, pick: Pick, name: str) -> dict:
    """Guarda lo elegido como entrega con nombre (nunca pisa otra). No toca las marcas de las fotos."""
    d = load(work_dir)
    it = {"id": "e" + uuid.uuid4().hex[:10], "name": free_name(d, name), "created": time.time(),
          "keys": list(pick.sel), "request": copy.deepcopy(pick.request)}
    d["deliveries"].append(it)
    d["draft"] = pick.to_json()
    save(work_dir, d)
    return it


DELIVERIES_DIR = "Entregas"


def delivery_folder(out_dir: str, it: dict) -> str:
    """`Entregas/<nombre>`: la suya si ya la tiene; si no, una que no exista (nunca se mezcla con otra)."""
    from people import folder_name
    base = os.path.join(out_dir, DELIVERIES_DIR)
    if it.get("folder"):
        return os.path.join(base, it["folder"])
    name = folder_name(it["name"])
    i, got = 2, name
    while os.path.exists(os.path.join(base, got)):
        got = f"{name} ({i})"
        i += 1
    it["folder"] = got
    return os.path.join(base, got)


def copy_delivery(files: list[tuple[str, str]], progress=None, cancel=lambda: False) -> tuple[int, list[str]]:
    """Copia [(origen, destino)] comprobando el tamaño; (copiadas, las que fallaron). Una copia igual no se repite."""
    import shutil
    done, bad = 0, []
    for i, (src, dst) in enumerate(files):
        if cancel():
            break
        try:
            s = os.stat(src)
            d = os.stat(dst) if os.path.exists(dst) else None
            if d is None or d.st_size != s.st_size or d.st_mtime_ns != s.st_mtime_ns:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst + ".part")
                if os.path.getsize(dst + ".part") != s.st_size:
                    raise OSError("la copia no tiene el mismo tamaño")
                os.replace(dst + ".part", dst)
            done += 1
        except OSError:
            bad.append(os.path.basename(src))
        if progress:
            progress(i + 1, len(files))
    return done, bad


def set_folder(work_dir: str, did: str, folder: str) -> None:
    d = load(work_dir)
    for x in d["deliveries"]:
        if x["id"] == did:
            x["folder"] = folder
    save(work_dir, d)


def remove_delivery(work_dir: str, did: str) -> dict | None:
    """Deshacer «Aceptar»: quita la entrega de la lista (lo ya exportado se conserva)."""
    d = load(work_dir)
    it = next((x for x in d["deliveries"] if x["id"] == did), None)
    if it is not None:
        d["deliveries"].remove(it)
        save(work_dir, d)
    return it
