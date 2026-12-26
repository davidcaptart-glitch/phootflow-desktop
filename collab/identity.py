"""Quién firma en COLLABORATION (D-447; sin Qt). Cada comentario, decisión, aprobación, propuesta e hito queda con la
persona que ha entrado con su cuenta PhootFlow (`cuenta_phootflow.active_person` → «account:<id>»), no con «Tú».

- Sin cuenta (apagada o sin sesión): todo como hoy, firma `OWNER` («Tú», quien usa este equipo).
- Con cuenta, `me` = «account:<id>». Es dueño (lo puede todo, como «Tú») solo si es la cuenta ligada a estos datos
  (`owner_account`, en `meta` de colab.db). Otra persona que entre aquí firma como ella y no aprueba en nombre de
  nadie: solo lo que su papel le deje.
- Lo hecho antes de tener cuenta (firmado «Tú») se liga a su dueño **preguntando** la primera vez que entra
  (`needs_claim` → `claim` o `decline`). No se reescribe el registro de actividad: la ligadura es un dato aparte
  y `owner_ids` hace que lo de «Tú» cuente como suyo. Sin nada anterior, la primera cuenta que entra queda ligada sola.
"""
from __future__ import annotations

import os

OWNER = "Tú"
KEY_OWNER = "owner_account"
KEY_DECLINED = "owner_declined"
PREFIX = "account:"


def person(cfg_dir: str | None):
    """La persona que ha entrado (ActivePerson) o None. Nunca va a la red ni lanza."""
    if not cfg_dir:
        return None
    try:
        import cuenta_phootflow as CP
        return CP.active_person(CP.current(cfg_dir))
    except Exception:  # noqa: BLE001
        return None


def cfg_of(store) -> str | None:
    p = getattr(store, "path", "") or ""
    if not p or p == ":memory:":
        return getattr(store, "cfg_dir", None)
    return getattr(store, "cfg_dir", None) or os.path.dirname(os.path.dirname(os.path.abspath(p)))


def _meta(store, k: str) -> str:
    try:
        r = store.q("select v from meta where k = ?", (k,))
        return r[0]["v"] if r else ""
    except Exception:  # noqa: BLE001
        return ""


def _set_meta(store, k: str, v: str | None) -> None:
    with store._lock:
        if v is None:
            store._db.execute("delete from meta where k = ?", (k,))
        else:
            store._db.execute("insert or replace into meta values (?, ?)", (k, v))


def _prior(store) -> bool:
    """¿Hay algo firmado «Tú» de antes?"""
    for sql in ("select 1 from activity where principal_id = ? limit 1",
                "select 1 from review_decision where principal = ? limit 1",
                "select 1 from review_comment where author = ? limit 1",
                "select 1 from review_request where created_by = ? limit 1"):
        try:
            if store.q(sql, (OWNER,)):
                return True
        except Exception:  # noqa: BLE001 - tabla aún sin crear
            continue
    return False


class Who:
    """Quién firma con estos datos. `person_fn` (pruebas) da la persona; si no, la de la cuenta PhootFlow."""

    def __init__(self, store, person_fn=None):
        self.store = store
        p = person_fn() if person_fn else person(cfg_of(store))
        self.person = p
        self.me = PREFIX + p.account_id if p else OWNER
        owner = _meta(store, KEY_OWNER)
        if p and not owner and not _prior(store) and _meta(store, KEY_DECLINED) != p.account_id:
            _set_meta(store, KEY_OWNER, p.account_id)        # nada anterior: la primera cuenta, sin preguntar
            owner = p.account_id
        self.owner_account = owner

    # ---- dueño
    @property
    def owner_ids(self) -> set:
        """Quién cuenta como dueño: «Tú» (lo de antes) y la cuenta ligada."""
        out = {OWNER}
        if self.owner_account:
            out.add(PREFIX + self.owner_account)
        return out

    def is_owner(self, principal: str) -> bool:
        """«Tú» guardado = el dueño de antes (lo nuevo nunca se firma «Tú» con una cuenta: `by`)."""
        return principal in self.owner_ids

    @property
    def i_am_owner(self) -> bool:
        return self.me == OWNER or self.me in self.owner_ids

    def by(self, principal: str | None) -> str:
        """Lo que se firma: «Tú» (o nada) = la persona que ha entrado."""
        return self.me if principal in (None, "", OWNER) else principal

    def mine(self) -> set:
        """Lo que es «lo mío» al leer (bandeja, pendientes, avisos)."""
        return {self.me} | (self.owner_ids if self.i_am_owner else set())

    # ---- ligar lo de antes
    def needs_claim(self) -> bool:
        p = self.person
        return bool(p and not self.owner_account and _prior(self.store)
                    and _meta(self.store, KEY_DECLINED) != p.account_id)

    def claim(self) -> None:
        """Sí: lo de antes («Tú») es de esta cuenta. No cambia el registro de actividad."""
        if self.person is None:
            raise ValueError("Hay que entrar con la cuenta para ligar lo de antes")
        if self.owner_account and self.owner_account != self.person.account_id:
            raise ValueError("Estos datos ya son de otra cuenta")
        _set_meta(self.store, KEY_OWNER, self.person.account_id)
        _set_meta(self.store, KEY_DECLINED, None)
        self.owner_account = self.person.account_id

    def decline(self) -> None:
        """No: lo de antes no es mío. Se queda como «Tú» y no se vuelve a preguntar a esta cuenta."""
        if self.person is not None:
            _set_meta(self.store, KEY_DECLINED, self.person.account_id)

    def label(self, principal: str) -> str:
        """«Tú» si es quien está (o lo de antes, si es suyo); si no, tal cual."""
        if principal == self.me or (principal in self.owner_ids and self.i_am_owner):
            return OWNER
        return principal
