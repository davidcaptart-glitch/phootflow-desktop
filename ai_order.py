"""Encargo a la IA: el contrato entre la ventana (`ai_order_ui`, `ai_order_host`) y el motor (`ai_system`). Sin Qt.

La ventana (D-251…D-253, láminas IAChat1–5) solo **enseña** un `OrderState` y manda órdenes; no decide nada de
privacidad, de gasto ni de qué se puede hacer: esos textos los trae hechos el motor.

El motor se da de alta con `set_service(servicio)`. Sin servicio, o si `servicio.ready()` es falso (prueba apagada, sin
clave, modo Manual), la bienvenida es la de siempre. Un servicio:

    ready() -> bool                             # rápido, sin red: ¿se ofrece la IA ahora?
    draft(texto, fotos) -> Draft                # rápido, sin red: ¿sabe hacerlo?, qué saldrá y a quién, gasto del mes
    start(texto, fotos, con_fotos) -> Order     # crea el encargo y vuelve enseguida (trabaja en su hilo)
    orders() -> [Order]                         # los que siguen abiertos (también al volver a abrir PhootFlow)

Un `Order`:

    state -> OrderState                         # la última foto del encargo (inmutable; nunca bloquea)
    listen(fn) / unlisten(fn)                   # fn(OrderState) en cualquier hilo, con cada cambio
    send(orden, **datos)                        # nunca bloquea; una orden que ya no toca se ignora
    preview(pieza, lado) -> bytes | None        # PNG de cómo va, para la persona (no sale del equipo); en un hilo

Órdenes (`COMMANDS`): answer {values: {pregunta: valor}, rest: bool}, correct {key, value}, say {text, files}, choose
{idea}, more_ideas, no_photos, stop, resume, keep, undo, suggestion {answer: yes|no|mute}, editing {piece}, edited
{piece}, file_use {id, use}, detach {id}, restore (uno apartado vuelve a como estaba, sin gastar).

Adjuntos (D-254): un servicio con `attachments = True` recibe en `draft`, `start` y `say` objetos
`ai_attachments.Attachment` ya leídos (`ai_order_files.read`, en un hilo de la ventana), y dice él qué pasa con cada uno en
`Draft.files` y `OrderState.files` (`File`, con `ai_order_files.file_of`): si sale, si se queda y por qué. Sin
`attachments`, recibe rutas y a mitad del encargo no se añade nada. `Msg.files` = ids de esas fichas (o nombres).

Niveles (D-263), opcional: sin `tiers` no se ofrece elegir. `tiers(files=(), order=None) -> (Level, …)` = lo que se puede
elegir ahora, rápido y sin red (con `order`, lo que queda por probar en esa comparación); `tier()` = el id del de siempre
(Ajustes). Entonces `draft` y `start` reciben también `tier=<id>`: vale solo para ese encargo. `compare(order, id) ->
Order` repite el encargo con otro nivel, con las mismas respuestas y la misma idea, en un diseño nuevo que nace con
`compare_of` = el primero; si no se puede, ValueError con el motivo en llano. `comparison(order) -> [dict]` = el primero y
sus repeticiones en orden: id, tier (nombre), model, phase, spent (texto), spent_value, steps, time, piece, order y
restore (se puede recuperar). `discard_others(order)` para y aparta los demás; la ventana la llama cuando el elegido ya
está guardado. Una repetición que se queda en ASKING o CHOOSING «pregunta algo distinto»: no se inventa la respuesta.

`editing` = la persona va a retocar esa pieza a mano: el motor para, guarda y deja `Piece.path` listo **antes** de
avisar con `Piece.open_ready`; entonces la ventana la abre en su módulo. `edited` = ha vuelto.

`Simulator`/`SimService` recorren las cinco láminas sin IA, sin red y sin gasto (pruebas y capturas)."""
from __future__ import annotations

import base64
import threading
import time
from dataclasses import asdict, dataclass, field, replace

# fases del encargo
ASKING, CHOOSING, WORKING, STOPPED, DONE, KEPT, UNDONE, PROBLEM = (
    "asking", "choosing", "working", "stopped", "done", "kept", "undone", "problem")
PHASES = (ASKING, CHOOSING, WORKING, STOPPED, DONE, KEPT, UNDONE, PROBLEM)
WAITING = (ASKING, CHOOSING, PROBLEM)       # espera una respuesta: siempre solo el aviso
OPEN = (ASKING, CHOOSING, WORKING, STOPPED, DONE, PROBLEM)   # sigue en «Continuar»
COMMANDS = ("answer", "correct", "say", "choose", "more_ideas", "no_photos", "stop", "resume", "keep", "undo",
            "suggestion", "editing", "edited", "file_use", "detach", "restore")


@dataclass(frozen=True)
class Msg:
    who: str                    # me / ai
    text: str                   # texto llano (nunca HTML)
    files: tuple = ()           # ids de `OrderState.files`, o nombres
    kind: str = "text"          # text / title


@dataclass(frozen=True)
class File:
    """La ficha de un adjunto, ya decidida por el motor: la ventana la enseña tal cual."""
    id: str                     # «adj1»: el número no se reutiliza aunque se quite
    title: str = ""
    kind: str = "unknown"       # image / text / table / document / pdf / folder / unknown
    summary: str = ""
    use: str = "reference"      # design / reference
    fixed: bool = False         # el uso no se puede cambiar («Solo referencia» en Referencias)
    can_send: bool = False
    why: str = ""               # por qué sale o se queda, en llano
    warnings: tuple = ()
    ok: bool = True             # se ha podido leer
    thumb: bytes | None = None  # PNG
    removed: bool = False


@dataclass(frozen=True)
class Fact:
    """Una línea de «Lo que he entendido»."""
    key: str
    label: str
    value: str
    assumed: bool = False       # «lo supongo yo»
    source: str = ""            # said / guess / missing; vacío = lo que diga `assumed`


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    options: tuple = ()         # ((valor, texto), …)
    value: str = ""             # lo propuesto o ya contestado
    free: str = ""              # si no está vacío, se puede escribir otra cosa (texto de ayuda del campo)


@dataclass(frozen=True)
class Idea:
    id: str
    title: str
    text: str = ""
    piece: str = ""             # su vista previa: `preview(piece, lado)`


@dataclass(frozen=True)
class Step:
    text: str
    state: str = "no"           # ok / now / no / wait
    detail: str = ""


@dataclass(frozen=True)
class Piece:
    """Algo que se está haciendo. En la conversación se llama por su nombre; el módulo solo al retocar a mano."""
    id: str
    title: str
    env: str = "graphics"
    size: str = ""              # «50 × 70 cm»
    status: str = "now"         # no / now / ok / idea (aún no está hecha)
    note: str = ""              # «Página 9 de 24»
    rev: int = 0                # cambia cuando hay que volver a pedir la vista previa
    touched: tuple = ()         # lo último que ha tocado: ((x, y, w, h), …) en 0..1 de la pieza
    path: str = ""              # el documento, para abrirlo
    open_ready: bool = False    # guardado y listo para retocar a mano


@dataclass(frozen=True)
class Egress:
    """Qué sale del equipo y a quién. Los textos los pone el motor."""
    state: str = "none"         # none / sent / now
    head: str = ""              # «Ha salido a Anthropic:»
    text: str = ""


@dataclass(frozen=True)
class PhotoNotice:
    """Aviso de que sale una foto (D-165: con aviso, sin preguntar)."""
    title: str
    rows: tuple = ()            # ((«Qué», «…»), («Para qué», «…»), …)
    can_refuse: bool = True     # «Sin fotos»


@dataclass(frozen=True)
class Spend:
    """Lo gastado, ya escrito («≈ 0,07 €»); `ratio` = parte del tope del mes."""
    order: str = ""
    month: str = ""
    cap: str = ""
    ratio: float = 0.0
    full: bool = False


@dataclass(frozen=True)
class Problem:
    kind: str                   # key / offline / cap / cannot / other
    title: str
    text: str
    left: str = ""              # cómo ha quedado lo hecho
    actions: tuple = ()         # ((orden o «settings», texto, principal), …)


@dataclass(frozen=True)
class Use:
    """Una línea de la entrega: para qué sirve cada archivo."""
    title: str                  # «Para la imprenta»
    text: str                   # «PDF de 50 × 70 cm, con sangrado y marcas de corte»
    icon: str = "archive"


@dataclass(frozen=True)
class Delivery:
    title: str
    lines: tuple = ()
    uses: tuple = ()            # (Use, …)
    touched: tuple = ()         # qué ha tocado: («Cartel Nochevieja: nuevo», …)
    cost: tuple = ()            # medido: («Ha costado 0,021 US$ con Económico», «claude-haiku-5-5 · 14 pasos · 1 min 02 s»)


@dataclass(frozen=True)
class Suggestion:
    kind: str
    text: str
    yes: str = "Enséñamelas"
    note: str = ""              # «La ha pensado PhootFlow aquí y no cuesta.»


@dataclass(frozen=True)
class OrderState:
    id: str
    title: str = ""
    phase: str = ASKING
    rev: int = 0
    when: float = 0.0                           # último cambio
    log: tuple = ()                             # (Msg, …)
    stages: tuple = ()                          # la fila de arriba: (Step, …)
    facts: tuple = ()
    questions: tuple = ()
    ideas: tuple = ()
    steps: tuple = ()
    pieces: tuple = ()
    files: tuple = ()                           # (File, …), también los quitados
    working_on: str = ""                        # id de la pieza en la que trabaja
    now: str = ""                               # lo que hace ahora, en una línea
    egress: Egress = field(default_factory=Egress)
    photo: PhotoNotice | None = None
    spend: Spend = field(default_factory=Spend)
    problem: Problem | None = None
    delivery: Delivery | None = None
    suggestion: Suggestion | None = None
    compare_of: str = ""                        # repite otro encargo con otro nivel: el id del primero

    @property
    def waiting(self) -> bool:
        return self.phase in WAITING

    def piece(self, pid: str) -> Piece | None:
        return next((p for p in self.pieces if p.id == pid), None)

    def file(self, fid: str) -> File | None:
        return next((f for f in self.files if f.id == fid), None)

    def to_dict(self) -> dict:
        d = asdict(self)
        for f in d["files"]:
            if f["thumb"]:
                f["thumb"] = base64.b64encode(f["thumb"]).decode("ascii")
        return d


_NESTED = {"log": Msg, "stages": Step, "facts": Fact, "questions": Question, "ideas": Idea, "steps": Step,
           "pieces": Piece, "files": File}
_ONE = {"egress": Egress, "photo": PhotoNotice, "spend": Spend, "problem": Problem, "suggestion": Suggestion}


def _tup(v):
    return tuple(_tup(x) for x in v) if isinstance(v, (list, tuple)) else v


def _build(cls, d):
    if isinstance(d, cls):
        return d
    known = cls.__dataclass_fields__
    if cls is File and isinstance(d.get("thumb"), str):
        d = dict(d, thumb=base64.b64decode(d["thumb"]))
    return cls(**{k: _tup(v) for k, v in dict(d).items() if k in known})


def from_dict(d: dict) -> OrderState:
    """De JSON (lo que el motor guarda para seguir otro día); lo que no conoce se ignora."""
    out = {}
    for k, v in d.items():
        if k in _NESTED:
            out[k] = tuple(_build(_NESTED[k], x) for x in v or ())
        elif k in _ONE:
            if v is not None:
                out[k] = _build(_ONE[k], v)
        elif k == "delivery":
            if v is not None:
                v = dict(v)
                v["uses"] = tuple(_build(Use, u) for u in v.get("uses") or ())
                out[k] = Delivery(**{a: (b if a == "uses" else _tup(b)) for a, b in v.items()
                                     if a in Delivery.__dataclass_fields__})
        elif k in OrderState.__dataclass_fields__:
            out[k] = v
    if out.get("phase") not in PHASES:
        out["phase"] = STOPPED
    return OrderState(**out)


@dataclass(frozen=True)
class Level:
    """Un nivel que se puede elegir. Los textos son del motor: aquí no se decide ni el precio ni qué sale."""
    id: str                     # opaco: «cheap», «local», «deepseek:cheap»…
    name: str                   # «Económico»
    text: str = ""              # para qué sirve
    small: str = ""             # «claude-haiku-5-5 · 0,1 / 0,5 US$ por millón de tokens»
    model: str = ""
    ratio: float = 0.0          # veces el precio del más barato de pago (0 = no se compara)
    tag: str = ""               # «gratis», «solo pruebas»
    warn: str = ""              # lo que hay que saber antes de elegirlo: «Anthropic guarda los datos 30 días.»
    out: str = ""               # al repetir un encargo con él: qué vuelve a salir y a quién
    can: bool = True
    why: str = ""               # por qué no se puede con este encargo


def levels(s, files=(), order=None) -> tuple:
    """Los niveles que ofrece el servicio; vacío si no los tiene. Nunca lanza."""
    try:
        return tuple(s.tiers(files, order)) if hasattr(s, "tiers") else ()
    except Exception:
        return ()


def times(level: Level) -> str:
    """«unas 20 veces»; vacío si cuesta lo mismo que el más barato o no se compara."""
    return f"unas {round(level.ratio)} veces" if level.ratio >= 1.5 else ""


@dataclass(frozen=True)
class Draft:
    """Antes de encargar: si sabe hacerlo y qué va a salir (textos del motor)."""
    can: bool = True
    why: str = ""               # si no sabe: «Esto aún no sé hacerlo…»
    what: str = ""              # «Un cartel para la fiesta»
    egress: Egress = field(default_factory=Egress)
    photos: bool = False        # hay fotos que podrían salir: se ofrece «Sin fotos»
    month: str = ""
    cap: str = ""
    files: tuple = ()           # (File, …): qué pasaría con cada adjunto


# ------------------------------------------------------------------ el servicio
_SERVICE = {"s": None}


def set_service(s) -> None:
    _SERVICE["s"] = s


def service():
    """El servicio, solo si ahora se ofrece la IA; None = la bienvenida de siempre. Nunca lanza."""
    s = _SERVICE["s"]
    try:
        return s if s is not None and s.ready() else None
    except Exception:
        return None


def open_orders() -> list:
    """Los encargos sin cerrar, el último primero."""
    s = service()
    if s is None:
        return []
    try:
        return sorted((o for o in s.orders() if o.state.phase in OPEN), key=lambda o: -o.state.when)
    except Exception:
        return []


def money(v: float) -> str:
    return "0 US$" if v <= 0 else (f"{v:.2f}" if v >= .1 else f"{v:.3f}").replace(".", ",") + " US$"


def group(st: OrderState) -> str:
    """Los que se comparan entre sí comparten esto."""
    return st.compare_of or st.id


def status_text(st: OrderState) -> str:
    return {WORKING: "Trabajando", STOPPED: "Parado", DONE: "Por validar"}.get(st.phase, "Espera tu respuesta")


# ------------------------------------------------------------------ encargo simulado
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".hif", ".avif", ".arw", ".nef",
             ".cr2", ".cr3", ".dng", ".raf", ".orf", ".rw2")
_STEPS = (("Página de 50 × 70 cm", ""), ("Tu foto de fondo, oscurecida", "Mirando dónde cabe el texto"),
          ("Reloj de líneas doradas", ""), ("Título «Nochevieja»", "Buscando el tamaño para que se lea de lejos"),
          ("Fecha, hora y sala", ""), ("Precio", ""), ("Repaso: márgenes, contraste y tamaños", ""))
_TOUCH = ((0, 0, 1, 1), (0, 0, 1, 1), (.16, .1, .68, .48), (.1, .59, .8, .12), (.18, .73, .64, .1), (.28, .86, .44, .06), ())


class BaseOrder:
    """Lo común de un encargo: la foto del estado, quién escucha y publicar un cambio. El motor puede heredar de aquí."""

    def __init__(self, state: OrderState):
        self._lock = threading.RLock()
        self._st = state
        self._fns: list = []

    @property
    def state(self) -> OrderState:
        return self._st

    def listen(self, fn) -> None:
        with self._lock:
            if fn not in self._fns:
                self._fns.append(fn)

    def unlisten(self, fn) -> None:
        with self._lock:
            if fn in self._fns:
                self._fns.remove(fn)

    def update(self, **kw) -> OrderState:
        with self._lock:
            self._st = replace(self._st, rev=self._st.rev + 1, when=time.time(), **kw)
            st, fns = self._st, list(self._fns)
        for fn in fns:
            try:
                fn(st)
            except Exception:
                import traceback
                traceback.print_exc()
        return st

    def send(self, cmd: str, **data) -> None:
        raise NotImplementedError

    def preview(self, piece: str, side: int) -> bytes | None:
        return None


class Simulator(BaseOrder):
    """El cartel de la fiesta de principio a fin. `tick()` da un paso de trabajo (lo llama la prueba o un reloj)."""

    def __init__(self, text: str, files=(), with_photos: bool = True, painter=None, oid: str = "sim-1"):
        self.atts = {a.id: a for a in files if hasattr(a, "payload")}
        self.gone: set = set()
        names = tuple(self.atts) or tuple(str(f).replace("\\", "/").rsplit("/", 1)[-1] for f in files)
        super().__init__(OrderState(oid, "Cartel Nochevieja", ASKING, 0, time.time()))
        self.with_photos = with_photos
        self.photos = with_photos and any(_goes(f) for f in files)
        self.has_files = bool(files)
        self.painter = painter                  # fn(pieza, paso, lado) -> PNG
        self.level, self.idea, self.again = SIM_LEVELS[0], "", ""      # again: la idea que repite
        self.before = None                      # cómo estaba antes de apartarlo
        self.step = 0
        self.update(
            files=self._files(), log=(Msg("me", text, names), Msg("ai", "Me faltan tres cosas. Pulsa o escribe:")),
            stages=self._stages(0), egress=self._out("sent"), spend=self._spend(.01),
            questions=(Question("where", "¿Dónde lo va a ver la gente?", (("street", "En la calle"), ("venue", "En la sala"),
                                                                         ("instagram", "En Instagram"), ("many", "Varios")), "street"),
                       Question("hour", "¿A qué hora empieza?", (("22:00", "22:00"), ("23:00", "23:00")), "23:00", "Otra hora"),
                       Question("price", "¿Pongo el precio?", (("none", "Sin precio"),), "", "25 € con copa")))

    # -------------------------------------------------------- textos
    def _stages(self, n: int, wait: bool = True, name: str = "Cartel") -> tuple:
        names = ["Preguntas", "Elige una idea" if n == 1 else "Idea", name, "Tu visto bueno"]
        return tuple(Step(t, "ok" if i < n else ("wait" if wait else "now") if i == n else "no")
                     for i, t in enumerate(names))

    def _files(self) -> tuple:
        import ai_order_files as F
        return F.files_of(self.atts.values(), self.with_photos, self.gone)

    def _attached(self, cmd: str, d: dict) -> None:
        import ai_order_files as F
        a = self.atts.get(d.get("id"))
        if a is None or a.id in self.gone:
            return
        if cmd == "file_use":
            self.atts[a.id] = F.with_use(a, d.get("use"))
            self.update(files=self._files())
            return
        self.gone.add(a.id)
        self.update(files=self._files(), log=self._st.log + (
            Msg("me", f"Quitar «{a.title}»"),
            Msg("ai", "Quitado. Ya no lo uso" + (", aunque lo que ya había salido no se puede recoger."
                                                 if a.can_send and self._st.phase != ASKING else "."))))

    def _out(self, state: str) -> Egress:
        t = "lo que escribes y los textos, medidas y colores del cartel."
        if self.has_files:
            t = (t[:-1].replace(" y los textos", ", los textos") + " y 1 foto reducida, sin metadatos."
                 if self.photos and self.step > 0 else t + (" Tu foto, todavía no." if self.photos else " Tu foto, no."))
        return Egress(state, "Saliendo ahora a Anthropic:" if state == "now" else "Ha salido a Anthropic:", t)

    @staticmethod
    def _spend(v: float) -> Spend:
        return Spend("≈ " + money(v), money(.42 + v), "5 US$", (.42 + v) / 5)

    # -------------------------------------------------------- órdenes
    def send(self, cmd: str, **d) -> None:
        st = self._st
        if cmd == "say":
            new = [a for a in d.get("files") or () if hasattr(a, "payload")]
            self.atts.update({a.id: a for a in new})
            self.update(files=self._files(), log=st.log + (Msg("me", str(d.get("text", "")), tuple(a.id for a in new)),
                                                           Msg("ai", "Lo miro y lo tengo en cuenta." if new else "Apuntado.")))
        elif cmd in ("file_use", "detach"):
            self._attached(cmd, d)
        elif cmd == "answer" and st.phase == ASKING:
            v = {q.id: q.value for q in st.questions}
            v.update(d.get("values") or {})
            self.values = v
            self._ideas()
            if self.again:
                self.send("choose", idea=self.again)
        elif cmd == "correct":
            self.update(facts=tuple(replace(f, value=str(d.get("value", "")), assumed=False) if f.key == d.get("key") else f
                                    for f in st.facts))
        elif cmd == "choose" and st.phase == CHOOSING and any(i.id == d.get("idea") for i in st.ideas):
            idea = next(i for i in st.ideas if i.id == d["idea"])
            self.idea = idea.id
            self.step = 0
            self.update(phase=WORKING, log=st.log + (Msg("me", f"Hacer la {idea.title}"),
                                                     Msg("ai", "Voy con ella; la ves al lado según la hago.")),
                        questions=(), ideas=(), pieces=(Piece("poster", "Cartel Nochevieja", size="50 × 70 cm"),),
                        working_on="poster", photo=None)
            self._work()
        elif cmd == "no_photos":
            self.photos = self.with_photos = False
            self.update(photo=None, files=self._files(), egress=self._out("now" if st.phase == WORKING else "sent"))
        elif cmd == "stop" and st.phase == WORKING:
            self.update(phase=STOPPED, now="", egress=self._out("sent"),
                        log=st.log + (Msg("ai", "Parado. Lo hecho está guardado."),))
        elif cmd == "resume" and st.phase in (STOPPED, PROBLEM):
            self.update(phase=WORKING, problem=None)
            self._work()
        elif cmd == "keep" and st.phase == DONE:
            self.update(phase=KEPT, stages=tuple(replace(s, state="ok") for s in st.stages[:-1]) + (Step("Guardado", "ok"),),
                        log=st.log + (Msg("me", "Me lo quedo"), Msg("ai", "Guardado, con su PDF para la imprenta.")),
                        suggestion=Suggestion("same-design", "La fiesta es el día 31. ¿Te preparo también la historia y la "
                                              "publicación con el mismo diseño?", note="No ha salido nada: la ha pensado "
                                              "PhootFlow aquí y no cuesta."))
        elif cmd == "undo" and st.phase in (DONE, STOPPED, PROBLEM, ASKING, CHOOSING):
            self.before = st
            self.update(phase=UNDONE, pieces=(), now="", problem=None, delivery=None,
                        log=st.log + (Msg("ai", "Deshecho. El cartel está en la Papelera de PhootFlow."),))
        elif cmd == "restore" and st.phase == UNDONE and self.before is not None:
            b, self.before = self.before, None
            self.update(phase=b.phase, pieces=b.pieces, problem=b.problem, delivery=b.delivery, log=b.log)
        elif cmd == "suggestion":
            self.update(suggestion=None)
        elif cmd in ("editing", "edited"):
            on = cmd == "editing"
            self.update(phase=STOPPED if on and st.phase == WORKING else st.phase,
                        pieces=tuple(replace(p, open_ready=on) if p.id == d.get("piece") else p for p in st.pieces))

    def _ideas(self) -> None:
        self.update(phase=CHOOSING, stages=self._stages(1), questions=(), spend=self._spend(.03),
                    log=self._st.log[:1] + (Msg("ai", "Tres caminos. Elige uno o mézclalos: «la 1 con la letra de la 2»."),),
                    facts=(Fact("what", "Qué", "Cartel de la fiesta de Nochevieja"),
                           Fact("why", "Para qué", "Que la gente se entere y venga", True),
                           Fact("where", "Dónde", "Pegado en la calle"),
                           Fact("size", "Medida", "50 × 70 cm, vertical", True),
                           Fact("deliver", "Entrega", "PDF para la imprenta", True)),
                    ideas=(Idea("a", "1 · Medianoche", "Reloj de líneas doradas sobre tu foto. Es la que mejor se lee "
                                "desde la otra acera.", "idea-a"),
                           Idea("b", "2 · Cuenta atrás", "Solo letra: 3, 2, 1. Sin foto, gasta poca tinta.", "idea-b"),
                           Idea("c", "3 · Gran salón", "Abanico art déco en verde oscuro. Sin foto.", "idea-c")),
                    pieces=tuple(Piece("idea-" + k, t, status="idea") for k, t in
                                 (("a", "1 · Medianoche"), ("b", "2 · Cuenta atrás"), ("c", "3 · Gran salón"))))

    def _work(self) -> None:
        n = self.step
        photo = None
        if n == 1 and self.photos:
            photo = PhotoNotice("Tu foto sale a Anthropic", (("Qué", "sala-aurora.jpg, copia de 1024 px y sin metadatos. El "
                                "original no sale."), ("Para qué", "Ver dónde se lee mejor el texto"),
                                ("Antes", "Comprobado en tu equipo: no hay caras"), ("Coste", "≈ 0,02 US$")))
        self.update(steps=tuple(Step(t, "ok" if i < n else "now" if i == n else "no", d if i == n else "")
                                for i, (t, d) in enumerate(_STEPS)),
                    stages=self._stages(2, False, f"Cartel · paso {min(n + 1, len(_STEPS))} de {len(_STEPS)}"),
                    now=_STEPS[n][0] + (" · " + _STEPS[n][1].lower() if _STEPS[n][1] else ""), photo=photo,
                    egress=self._out("now"), spend=self._spend(self.spent()),
                    pieces=(Piece("poster", "Cartel Nochevieja", size="50 × 70 cm", rev=n,
                                  touched=(_TOUCH[n],) if _TOUCH[n] else ()),))

    def tick(self) -> bool:
        """Un paso de trabajo más; False si no hay nada que hacer."""
        if self._st.phase != WORKING:
            return False
        self.step += 1
        if self.step < len(_STEPS):
            self._work()
            return True
        self.update(phase=DONE, now="", steps=tuple(Step(t, "ok") for t, _d in _STEPS), stages=self._stages(3), photo=None,
                    egress=self._out("sent"), spend=self._spend(self.spent()),
                    pieces=(Piece("poster", "Cartel Nochevieja", size="50 × 70 cm", status="ok", rev=self.step),),
                    delivery=Delivery("El cartel está terminado.",
                                      ("He puesto un reloj dorado y el título grande para que se lea desde la otra acera. Sin "
                                       "confeti.", "Repasado: nada se sale del margen y todos los textos contrastan bien."),
                                      (Use("Para la imprenta", "PDF de 50 × 70 cm, con sangrado y marcas de corte"),
                                       Use("Para cambiarlo cuando quieras", "El diseño, con cada texto por separado", "layers")),
                                      ("Cartel Nochevieja: nuevo",), self.cost()))
        return False

    def spent(self) -> float:
        return .003 * min(self.level.ratio, 20 + self.level.ratio / 40) * self.step

    def cost(self) -> tuple:
        return (f"Ha costado {money(self.spent())} con {self.level.name}",
                f"{self.level.model} · {self.step} pasos · {self.seconds()} s")

    def seconds(self) -> int:
        return self.step * 6

    def repeat(self, first: "Simulator", other: bool) -> None:
        """Lo mismo que se contestó en `first`; con `other`, este nivel pregunta algo distinto y espera."""
        self.again = first.idea
        self.update(compare_of=first.state.compare_of or first.state.id)
        if other:
            self.update(questions=(Question("tone", "¿El fondo, con tu foto entera o solo una parte?",
                                            (("all", "Entera"), ("part", "Solo una parte"))),))
        else:
            self.send("answer", values=getattr(first, "values", {}))

    def fail(self, kind: str = "offline") -> None:
        p = {"offline": Problem("offline", "Sin conexión", f"Se ha cortado en el paso {self.step + 1} de {len(_STEPS)}. Lo hecho "
                                "está en el cartel y tu encargo, guardado.", "Lo hecho está guardado.",
                                (("resume", "Seguir desde ahí", True), ("undo", "Deshacer lo hecho", False))),
             "cap": Problem("cap", "Has llegado a tu tope", "Este mes llevas los 5,00 US$ que pusiste. He parado antes de gastar "
                            "más.", "El cartel está guardado.", (("settings", "Subir el tope ›", True), ("undo", "Deshacer lo hecho",
                                                                                                       False)))}[kind]
        self.update(phase=PROBLEM, problem=p, now="", egress=self._out("sent"))

    def preview(self, piece: str, side: int) -> bytes | None:
        return self.painter(piece, self.step, side) if self.painter else None


def _goes(f) -> bool:
    """¿Es una foto que saldría? (una ruta suelta se toma por foto)"""
    return f.kind == "image" and f.can_send if hasattr(f, "payload") else True


_AGAIN = "Vuelve a salir lo mismo a Anthropic: tu texto y, si la hay, tu foto reducida. Se paga aparte y cuenta en tu tope."
SIM_LEVELS = (
    Level("cheap", "Económico", "Para la mayoría de carteles y publicaciones.",
          "claude-haiku-5-5 · 0,1 / 0,5 US$ por millón de tokens", "claude-haiku-5-5", 1),
    Level("balanced", "Equilibrado", "Si Económico se queda corto.", "claude-sonnet-5-6 · 2 / 10 US$ por millón de tokens",
          "claude-sonnet-5-6", 20, out=_AGAIN),
    Level("best", "El mejor", "Para lo más difícil.", "claude-opus-5-6 · 4 / 20 US$ por millón de tokens", "claude-opus-5-6", 40,
          warn="Anthropic guarda los datos 30 días.", out=_AGAIN))


class SimService:
    """Servicio simulado: para pruebas y capturas, nunca en el programa."""

    attachments = True

    def __init__(self, on: bool = True, painter=None, extra: bool = False):
        self.on = on
        self.extra, self.default = extra, "cheap"       # extra: también el del equipo y el de solo pruebas
        self.painter = painter
        self.list: list[Simulator] = []
        self.other: set = set()                         # niveles que preguntan algo distinto al repetir

    def ready(self) -> bool:
        return self.on

    def compare(self, order, tier: str) -> Simulator:
        lv = next(x for x in self.tiers(order.atts.values()) if x.id == tier)
        if not lv.can:
            raise ValueError(lv.why)
        o = self.start(order.state.log[0].text, list(order.atts.values()), order.with_photos, tier)
        o.repeat(order, tier in self.other)
        return o

    def comparison(self, order) -> list:
        return [{"id": o.state.id, "tier": o.level.name, "model": o.level.model, "phase": o.state.phase,
                 "spent": money(o.spent()), "spent_value": o.spent(), "steps": o.step, "time": f"{o.seconds()} s",
                 "piece": "poster" if o.state.piece("poster") else "", "order": o, "restore": o.before is not None}
                for o in self._group(order)]

    def discard_others(self, order) -> None:
        for o in self._group(order):
            if o is not order and o.state.phase not in (KEPT, UNDONE):
                o.send("stop")
                o.send("undo")

    def _group(self, order) -> list:
        k = order.state.compare_of or order.state.id
        return [o for o in self.list if k in (o.state.id, o.state.compare_of)]

    def tiers(self, files=(), order=None) -> tuple:
        if order is not None:
            used = {o.level.id for o in self._group(order)}
            return tuple(x for x in self.tiers(order.atts.values()) if x.id not in used)
        out = list(SIM_LEVELS)
        if self.extra:
            private = any(hasattr(f, "payload") for f in files)
            out += [Level("local", "En tu equipo", "Más lento y más sencillo. Nada sale de tu equipo.", "qwen3.5-9b · en este PC",
                          "qwen3.5-9b", tag="gratis", out="No sale nada de tu equipo y no cuesta."),
                    Level("deepseek:cheap", "DeepSeek", "Para comparar, con encargos inventados.",
                          "deepseek-flash · precio de prueba", "deepseek-flash", tag="solo pruebas",
                          warn="Los datos se guardan en China.", out="Irá a DeepSeek solo lo que escribiste.", can=not private,
                          why="No admite adjuntos: es solo para pruebas." if private else "")]
        return tuple(out)

    def tier(self) -> str:
        return self.default

    def draft(self, text: str, files=(), tier: str = "") -> Draft:
        import ai_order_files as F
        if any(w in text.lower() for w in ("edita las fotos", "revela")):
            return Draft(False, "Esto aún no sé hacerlo. De momento hago carteles, publicaciones y otros diseños.")
        n = sum(map(_goes, files))
        docs = sum(1 for f in files if hasattr(f, "payload") and f.can_send and f.kind != "image")
        t = "Al encargar irá a Anthropic lo que has escrito" + (
            (" y el texto de lo que has añadido" if docs else "")
            + (f" y, si hace falta, {n} foto{'s' * (n > 1)}: copia reducida, sin metadatos. El original no sale." if n else "."))
        return Draft(True, "", "", Egress("none", "Aún no ha salido nada.", t), bool(n), "0,42 US$", "5 US$",
                     F.files_of([f for f in files if hasattr(f, "payload")]))

    def start(self, text: str, files=(), with_photos: bool = True, tier: str = "") -> Simulator:
        o = Simulator(text, files, with_photos, self.painter, f"sim-{len(self.list) + 1}")
        o.level = next(x for x in self.tiers() if x.id == (tier or self.default))
        self.list.append(o)
        return o

    def orders(self) -> list:
        return list(self.list)
