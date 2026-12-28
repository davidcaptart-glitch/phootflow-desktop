"""Turnos del entorno gratuito (D-485, D-486, D-488), sin Qt ni red: la regla, pura y con el reloj de fuera.

Quien la aplica de verdad es el servidor (migración 022, `licencia.turno_elegir`), con su hora y por cuenta **y**
ordenador. Esto es la misma regla para el programa (enseñar qué se puede) y para las pruebas: los casos de
tests/data/turnos_casos.json se comprueban contra los dos.

Estado = {"turnos": [{"entorno", "desde"}…] en orden, "fijo": código | None, "antes": código | None,
"conocidos": [códigos]}. Un turno dura hasta que empieza otro. `conocidos` = los entornos que existían al quedar fijo:
solo uno que salga después es nuevo. `antes` = el fijo mientras dura el turno de un entorno nuevo (se vuelve a él).
- El primero se elige sin esperar.
- Cambiar: solo cuando el turno de ahora lleva `dias` (30) y a un entorno que no se haya probado.
- A uno ya probado solo se vuelve para quedárselo (`quedarse=True`): queda fijo (D-488.2).
- Probados todos y acabado el último turno, hay que elegir uno para quedárselo; quedarse con el de ahora, cuando sea.
- Fijo: ya no se rota, salvo que salga un entorno nuevo (no probado): da un turno (D-488.3); después, quedarse con
  el nuevo o volver al fijo, y queda fijo otra vez.
- Dejar de pagar (D-488.4): `sin_esperar=True` deja elegir ya; lo probado sigue probado.
Los entornos posibles (`disponibles`) los da el catálogo: uno nuevo entra solo.
"""
from __future__ import annotations

DIAS = 30
DIA = 86400.0

# Por qué no (los mismos códigos que el servidor)
NO_EXISTE = "no_existe"
PRONTO = "pronto"          # aún no han pasado los días: dice desde cuándo
PROBADO = "probado"        # ya probado: solo para quedárselo
FIJO = "fijo"              # ya elegido para siempre y no hay nada nuevo
MISMO = "mismo"            # es el de ahora (para quedárselo, quedarse=True)


class TurnoError(ValueError):
    def __init__(self, code: str, desde: float | None = None):
        super().__init__(code)
        self.code = code
        self.desde = desde


def nuevo() -> dict:
    return {"turnos": [], "fijo": None, "antes": None, "conocidos": []}


def _probados(st: dict) -> list[str]:
    out = []
    for t in st.get("turnos") or []:
        if t["entorno"] not in out:
            out.append(t["entorno"])
    return out


def status(st: dict, disponibles, ahora: float, dias: int = DIAS, sin_esperar: bool = False) -> dict:
    """Lo que se enseña y lo que comprueba `elegir`.

    actual     el entorno de ahora, o None (sin elegir: sin ningún entorno abierto)
    probados   en el orden en que se probaron
    fijo       el elegido para siempre, o None
    desde      cuándo se puede cambiar (None = ya, o nunca si es fijo sin nada nuevo)
    nuevos     disponibles sin probar (a los que se puede ir)
    quedarse   True si toca quedarse con uno (vistos todos y acabado el turno)
    puede      {entorno: None | código del porqué no} (sin `quedarse`)
    """
    disp = list(disponibles)
    turnos = st.get("turnos") or []
    actual = turnos[-1]["entorno"] if turnos else None
    probados = _probados(st)
    fijo = st.get("fijo")
    ancla = fijo or st.get("antes")
    conocidos = set(st.get("conocidos") or []) if ancla else set()
    nuevos = [e for e in disp if e not in probados and e not in conocidos]
    if not turnos or sin_esperar:
        desde = None
    else:
        desde = float(turnos[-1]["desde"]) + dias * DIA
        if desde <= ahora:
            desde = None
    quedarse = bool(turnos) and not nuevos and desde is None and fijo is None
    puede = {}
    for e in disp:
        if e == actual:
            puede[e] = MISMO
        elif ancla is not None and e != ancla and e not in nuevos:
            puede[e] = FIJO
        elif desde is not None:
            puede[e] = PRONTO
        elif e not in nuevos:
            puede[e] = PROBADO
        else:
            puede[e] = None
    return {"actual": actual, "probados": probados, "fijo": fijo, "desde": desde, "nuevos": nuevos,
            "quedarse": quedarse, "puede": puede}


def elegir(st: dict, entorno: str, disponibles, ahora: float, dias: int = DIAS, quedarse: bool = False,
           sin_esperar: bool = False) -> dict:
    """El estado nuevo, o TurnoError con el porqué. Nunca cambia `st`."""
    disp = list(disponibles)
    if entorno not in disp:
        raise TurnoError(NO_EXISTE)
    s = status(st, disp, ahora, dias, sin_esperar)
    turnos = [dict(t) for t in st.get("turnos") or []]
    why = s["puede"][entorno]
    if why == MISMO:
        if not quedarse:
            raise TurnoError(MISMO)
        if s["fijo"] == entorno:
            raise TurnoError(FIJO)
        return {"turnos": turnos, "fijo": entorno, "antes": None, "conocidos": disp}   # el de ahora: cuando sea
    if why == PRONTO:
        raise TurnoError(PRONTO, s["desde"])
    if why == FIJO:
        raise TurnoError(FIJO)
    if why == PROBADO and not quedarse:
        raise TurnoError(PROBADO)
    turnos.append({"entorno": entorno, "desde": float(ahora)})
    if quedarse:
        return {"turnos": turnos, "fijo": entorno, "antes": None, "conocidos": disp}
    # un entorno nuevo tras haber fijado otro: mientras dura su turno no hay fijo; al acabar, el nuevo o volver al de antes
    ancla = st.get("fijo") or st.get("antes")
    return {"turnos": turnos, "fijo": None, "antes": ancla,
            "conocidos": list(st.get("conocidos") or []) if ancla else []}
