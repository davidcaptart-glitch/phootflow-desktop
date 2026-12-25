"""El motor de encargos visto por la ventana (D-253): `Service` y `EngineOrder` con el contrato de `ai_order`.

La ventana (`ai_order_ui`, de la sesión de diseño) solo enseña un `ai_order.OrderState` y manda órdenes. Todo lo
demás es de aquí: si se ofrece la IA, qué sale y a quién, el gasto (en dólares, como cobra el proveedor), los
avisos y los errores, ya escritos en llano.

- `Service(cfg_dir, settings, mode=, ent=)` se da de alta con `ai_order.set_service`. `ready()` y `draft()` son
  rápidos y sin red. `start()` deja el encargo en marcha en su hilo y vuelve enseguida. `orders()` recupera los
  encargos sin cerrar del disco (también al reabrir PhootFlow); no llama a nadie hasta que la persona lo pide.
- `EngineOrder.send(orden, **datos)` nunca bloquea: lo que tarda (parar, guardar, deshacer) va en un hilo.
- `preview(pieza, lado)` pinta la última copia guardada del diseño (`Runner.latest`), nunca el que está cambiando.
"""
from __future__ import annotations

import os
import threading
from dataclasses import replace

import ai_order as AO
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import keys as KY

STAGES = ("Preguntas", "Idea", "Diseño", "Tu visto bueno")
CANNOT = "Esto aún no sé hacerlo. De momento hago carteles, publicaciones, invitaciones, tarjetas y otros diseños."
PHASE = {ER.CONFIRM_SEND: AO.WORKING, ER.WORKING: AO.WORKING, ER.ASKING: AO.ASKING, ER.CHOOSING: AO.CHOOSING,
         ER.AWAITING: AO.DONE, ER.PAUSED: AO.STOPPED, ER.STOPPED: AO.STOPPED, ER.CANCELLED: AO.STOPPED,
         ER.KEPT: AO.KEPT, ER.UNDONE: AO.UNDONE}
STEP_IN, STEP_OUT = 20_000, 1_500     # un paso típico, para comparar precios entre niveles (`Level.ratio`)
GOES = "lo que escribes, los textos, medidas y colores del diseño y miniaturas con las fotos tapadas en gris"


def duration(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec} s" if sec < 60 else f"{sec // 60} min {sec % 60:02d} s"


def cost_of(e) -> tuple:
    """Lo que ha costado de verdad, medido, para `Delivery.cost`: («Ha costado 0,021 US$ con Económico»,
    «claude-haiku-5-5 · 14 pasos · 1 min 02 s»)."""
    from ai_system import tiers as TI
    name = TI.NAMES.get(e.tier, "")
    if e.provider == "local":
        name = "En tu equipo"
    who = f" con {name}" if name else (f" con {e.model}" if e.model else "")
    return (f"Ha costado {BU.money(e.spent)}{who}",
            " · ".join(x for x in (e.model, f"{e.steps} pasos", duration(e.seconds)) if x))


def cost_line(e) -> str:
    """Lo que ha costado de verdad, medido: «Ha costado 0,031 US$ con Económico (claude-haiku-5-5) · 12 pasos ·
    1 min 05 s»."""
    from ai_system import tiers as TI
    name = TI.NAMES.get(e.tier, "")
    who = f" con {name} ({e.model})" if name else (f" con {e.model}" if e.model else "")
    return f"Ha costado {BU.money(e.spent)}{who} · {e.steps} pasos · {duration(e.seconds)} trabajando."


def _num(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def AO_norm(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return " ".join("".join(c for c in t if c.isalnum() or c.isspace()).split())


def _designs_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "diseños")


class EngineOrder(AO.BaseOrder):
    def __init__(self, service: "Service", runner):
        self.svc = service
        self.r = runner
        self.dest = runner.p.destination() if runner.p is not None else ""
        self.now = ""
        self.touched = ()
        self.no_photos = False
        self.busy = threading.Lock()
        super().__init__(AO.OrderState(runner.e.id))
        runner.on_event = self._event
        self._refresh()

    # ------------------------------------------------------------------ del motor a la ventana
    def _event(self, ev: dict) -> None:
        k = ev.get("kind")
        if k == "step":
            self.now = ev.get("text", "")
            self.touched = self._boxes(ev.get("changed") or [])
        elif k in ("status", "stopped", "done"):
            self.now = "" if self.r.e.state != ER.WORKING else self.now
        self._refresh()
        if self.r.e.compare_of and self.r.e.compare_of != self.r.e.id and not self.r.e.differs \
                and self.r.e.state in (ER.ASKING, ER.CHOOSING):
            threading.Thread(target=self._replay, name="ia-repetir", daemon=True).start()

    # ------------------------------------------------------------------ repetir con otro nivel (D-263)
    def _qsig(self) -> list:
        q = self.r.e.question or {}
        if q.get("questions"):
            return sorted(str(x["id"]) for x in q["questions"])
        return [AO_norm(q.get("question", ""))]

    def _note(self, kind: str, q=None, **data) -> None:
        """Apunta lo que contesta la persona, para repetirlo igual con otro nivel."""
        self.r.e.replies.append(dict(kind=kind, q=q if q is not None else self._qsig(), **data))

    def _replay(self) -> None:
        """Una repetición contesta como se contestó en el primero; si pregunta otra cosa, se para y contesta la
        persona («Te pregunta algo distinto»): nunca se inventa la respuesta."""
        r, e = self.r, self.r.e
        t = r.thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(30)
        with self.busy:
            if e.state not in (ER.ASKING, ER.CHOOSING) or e.differs or (r.thread is not None and r.thread.is_alive()):
                return                                # otro aviso ya lo ha contestado
            while e.replay:
                x = e.replay[0]
                if e.state == ER.CHOOSING and x["kind"] == "answer":
                    e.replay.pop(0)                   # el primero preguntó más; este ya propone: se salta
                    continue
                if e.state == ER.CHOOSING and x["kind"] == "choose":
                    e.replay.pop(0)
                    self._say(f"La misma idea que en el primero: «{x['title']}»")
                    r.start({"chosen": x["title"], "description": x.get("description", "")})
                    return
                if e.state == ER.ASKING and x["kind"] == "answer" and x.get("q") == self._qsig():
                    e.replay.pop(0)
                    self._say("Lo mismo que contestaste en el primero.")
                    r.start(x["value"])
                    return
                break
            e.differs = True
            e.replay = []
            e.log.append({"kind": "say", "t": 0, "text": "Te pregunta algo distinto que el primero: contéstale tú."})
            e.save(self.svc.cfg)
        self._refresh()

    def _boxes(self, changed: list) -> tuple:
        d = self.r.latest or {}
        W, H = float(d.get("w") or 1), float(d.get("h") or 1)
        ids = {c.get("id") for c in changed}
        out = []
        for el in d.get("elements", []):
            if el.get("id") in ids:
                out.append((max(0.0, el.get("x", 0) / W), max(0.0, el.get("y", 0) / H),
                            min(1.0, el.get("w", 0) / W), min(1.0, el.get("h", 0) / H)))
        return tuple(out)

    def _refresh(self) -> None:
        self.update(**self._fields())

    def _fields(self) -> dict:
        e = self.r.e
        phase = PHASE.get(e.state, AO.STOPPED)
        if e.state == ER.STOPPED and e.problem:
            phase = AO.PROBLEM
        first = tuple(self.r.atts) or tuple(f"{f.get('kind', 'archivo')} {f.get('n', '')}".strip() for f in e.files)
        log = [AO.Msg("me", e.text, first)]
        for x in e.log:
            if x.get("kind") in ("say", "ask", "ideas", "done", "stopped"):
                if x.get("text"):
                    log.append(AO.Msg("ai", x["text"]))
            elif x.get("kind") == "me":
                log.append(AO.Msg("me", x["text"], tuple(x.get("files") or ())))
        facts = tuple(AO.Fact(f["key"], f.get("label") or f["key"],
                              f.get("value", "") or ("Falta" if f.get("source") == "missing" else ""),
                              f.get("source") == "guess", **({"source": f.get("source", "")}
                                                             if "source" in AO.Fact.__dataclass_fields__ else {}))
                      for f in e.facts)
        q = e.question or {}
        questions = ()
        if phase == AO.ASKING:
            if q.get("questions"):
                questions = tuple(AO.Question(x["id"], x["text"], tuple((o["value"], o["label"]) for o in x["options"]),
                                              x.get("value", ""), x.get("free", "")) for x in q["questions"])
            elif q.get("question"):
                questions = (AO.Question("q", q["question"], tuple((o, o) for o in q.get("options") or ()), "",
                                         "Escribe tu respuesta"),)
        ideas = ()
        if phase == AO.CHOOSING:
            ideas = tuple(AO.Idea(str(i + 1), f"{i + 1} · {x['title']}", x.get("description", ""))
                          for i, x in enumerate(q.get("ideas") or ()))
        d = self.r.latest
        pieces = ()
        if d:
            h = self.r.host
            n, cur = h.pages(), int(getattr(h.ctx, "page", d.get("page", 0)) or 0)
            pieces = (AO.Piece("doc", d.get("name") or "Diseño", e.module, h.size_label(),
                               "ok" if phase in (AO.DONE, AO.KEPT) else "now",
                               f"{ER.words(e.module)['page']} {cur + 1} de {n}" if n > 1 else "",
                               e.steps, self.touched if phase == AO.WORKING else (),
                               e.handed.get("path", "") or (e.results[0].get("path", "") if e.results else ""),
                               bool(e.handed)),)
        steps = tuple(AO.Step(x["text"], "ok") for x in e.log if x.get("kind") == "step")[-8:]
        if phase == AO.WORKING and steps:
            steps = steps[:-1] + (replace(steps[-1], state="now"),)
        n = {AO.ASKING: 0, AO.CHOOSING: 1, AO.WORKING: 2, AO.STOPPED: 2, AO.PROBLEM: 2, AO.DONE: 3}.get(phase, 4)
        stages = tuple(AO.Step(t, "ok" if i < n else ("wait" if phase in AO.WAITING or phase == AO.DONE else "now")
                               if i == n else "no") for i, t in enumerate((*STAGES[:2], ER.words(e.module)["stage"], *STAGES[3:])))
        extra = {}
        if "files" in AO.OrderState.__dataclass_fields__ and self.r.atts:
            import ai_order_files as AF
            extra["files"] = tuple(
                AF.file_of(a, False if (a.kind == "image" and not e.photos) else None,
                           AF.NO_PHOTOS if (a.kind == "image" and not e.photos and a.can_send) else "",
                           a.id in e.gone) for a in self.r.atts.values())
        if "compare_of" in AO.OrderState.__dataclass_fields__:
            extra["compare_of"] = e.compare_of
        return dict(extra, title=(d or {}).get("name") or e.text[:60], phase=phase, log=tuple(log), stages=stages,
                    facts=facts, questions=questions, ideas=ideas, steps=steps, pieces=pieces,
                    working_on="doc" if pieces else "", now=self.now if phase == AO.WORKING else "",
                    egress=self._egress(phase), photo=None, spend=self._spend(), problem=self._problem(phase),
                    delivery=self._delivery(phase))

    def _egress(self, phase: str) -> AO.Egress:
        goes = ER.words(self.r.e.module)["goes"] or GOES
        if not self.r.e.messages:
            return AO.Egress("none", "Aún no ha salido nada.", f"Al empezar irá a {self.dest}: {goes}.")
        extra = (". De tus adjuntos: " + "; ".join(self.r.sent_files)) if self.r.sent_files else ""
        if phase == AO.WORKING:
            return AO.Egress("now", f"Saliendo ahora a {self.dest}:", goes + extra + ".")
        return AO.Egress("sent", f"Ha salido a {self.dest}:", goes + extra + ".")

    def _spend(self) -> AO.Spend:
        b = self.svc.budget()
        lim = b.limits()
        month = b.spent_month()
        cap = lim.get("per_month", 0.0)
        return AO.Spend("≈ " + BU.money(self.r.e.spent), BU.money(month), BU.money(cap),
                        (month / cap) if cap else 0.0, bool(cap) and month >= cap)

    def _problem(self, phase: str) -> AO.Problem | None:
        e = self.r.e
        if phase != AO.PROBLEM:
            return None
        left = "Lo hecho está guardado." if self.r.latest else "Aún no había nada hecho."
        undo = ("undo", "Deshacer lo hecho", False)
        if e.problem == "cap":
            return AO.Problem("cap", "Has llegado a tu tope", e.reason, left, (("settings", "Subir el tope ›", True), undo))
        if e.problem == "key":
            return AO.Problem("key", "La clave no vale", e.reason, left, (("settings", "Revisar la clave ›", True), undo))
        if e.problem in ("credit", "spend"):
            from ai_system import providers as PV
            who = getattr(self.r.p, "name", "") or "el proveedor"
            url = PV.BILLING.get(getattr(self.r.p, "id", ""), "")
            kw = {"url": url} if url and "url" in AO.Problem.__dataclass_fields__ else {}
            if e.problem == "credit":
                return AO.Problem("credit", f"Te has quedado sin crédito en {who}",
                                  "Recarga tu cuenta en su web y sigue desde donde lo dejé.", "Lo hecho está guardado.",
                                  (("resume", "Seguir desde ahí", True), undo), **kw)
            return AO.Problem("spend", f"Has llegado al tope de gasto de tu cuenta de {who}",
                              "Es el que pusiste en su web, no el de PhootFlow. Súbelo allí y sigue desde donde lo dejé.",
                              "Lo hecho está guardado.", (("resume", "Seguir desde ahí", True), undo), **kw)
        if e.problem == "offline":
            return AO.Problem("offline", "Sin conexión", e.reason, left, (("resume", "Seguir desde ahí", True), undo))
        return AO.Problem("other", "Se ha parado", e.reason, left, (("resume", "Volver a intentarlo", True), undo))

    def _delivery(self, phase: str) -> AO.Delivery | None:
        e = self.r.e
        if phase not in (AO.DONE, AO.KEPT) or not self.r.latest:
            return None
        d = self.r.latest
        mm = d.get("unit") == "mm"
        uses = ((AO.Use("Para la imprenta", "PDF con sangrado y marcas de corte. El papel y el acabado los "
                        "confirmas con la imprenta.") if mm else
                 AO.Use("Para compartir", "PDF del diseño, a su tamaño")),
                AO.Use("Para cambiarlo cuando quieras", "El diseño, con cada texto y cada foto por separado", "layers"))
        res = e.results[0] if e.results else {}
        uses = tuple(AO.Use(*u) for u in self.r.host.uses(d)) or uses
        title = "Guardado." if phase == AO.KEPT else "Está terminado. Míralo y decide."
        lines = tuple(x for x in (e.summary,) if x)
        if phase == AO.KEPT and res.get("pdf"):
            lines += (ER.words(e.module)["kept"],)
        elif phase == AO.KEPT and res.get("no_file"):
            lines += (res["no_file"],)
        more = self.r.host.extra_outputs()
        if more:
            names = ", ".join(f"«{x.get('name') or 'Sin título'}»" for x in more[:6]) + ("…" if len(more) > 6 else "")
            uses += (AO.Use("Además", f"{len(more)} documento{'s' * (len(more) > 1)} nuevo{'s' * (len(more) > 1)}: "
                            f"{names}. Se guarda{'n' * (len(more) > 1)} al quedártelo.", "layers"),)
        kw = {"cost": cost_of(e)} if "cost" in AO.Delivery.__dataclass_fields__ else {}
        if not kw:
            lines += (cost_line(e),)
        return AO.Delivery(title, lines, uses, (f"{d.get('name') or 'Diseño'}: nuevo",), **kw)

    # ------------------------------------------------------------------ de la ventana al motor
    def _bg(self, fn, *a) -> None:
        def run():
            with self.busy:
                try:
                    fn(*a)
                except Exception as ex:  # noqa: BLE001 — la ventana nunca recibe una excepción
                    self.r.e.reason = self.r.scrub(f"No se ha podido: {ex}")
                    self.r.e.problem = "other"
                self._refresh()
        threading.Thread(target=run, name="ia-orden", daemon=True).start()

    def _say(self, text: str, files=()) -> None:
        self.r.e.log.append({"kind": "me", "text": text, "t": 0, "files": list(files)})

    def send(self, cmd: str, **d) -> None:
        r, e, ph = self.r, self.r.e, self._st.phase
        if cmd == "answer" and ph == AO.ASKING:
            vals = {str(k): str(v) for k, v in (d.get("values") or {}).items()}
            if (e.question or {}).get("question") and not (e.question or {}).get("questions"):
                ans = vals.get("q") or next(iter(vals.values()), "")
            else:
                ans = {"values": vals, "decide_the_rest": bool(d.get("rest"))}
            self._note("answer", value=ans)
            r.start(ans)
        elif cmd == "correct":
            for f in e.facts:
                if f["key"] == d.get("key"):
                    f.update(value=str(d.get("value", "")), source="said")
            note = f"Corrige la ficha: {d.get('key')} = {d.get('value')}"
            if ph == AO.WORKING:
                r.inbox.append(note)
            elif ph in (AO.ASKING, AO.CHOOSING, AO.DONE, AO.STOPPED):
                r.inbox.append(note)
            self._refresh()
        elif cmd == "say":
            text = str(d.get("text", "")).strip()
            atts = [a for a in d.get("files") or () if hasattr(a, "payload")]
            if not text and not atts:
                return
            self._say(text, [a.id for a in atts])
            if atts:
                r.attach(atts)
                if not text:
                    self._refresh()
                    return
            if ph == AO.WORKING:
                r.inbox.append(text)
                self._refresh()
            elif ph == AO.DONE:
                r.change(text)                                    # «Pedir un cambio»
            elif ph in (AO.ASKING, AO.CHOOSING, AO.STOPPED, AO.PROBLEM):
                if ph == AO.ASKING:
                    self._note("answer", value=text)
                elif ph == AO.CHOOSING:
                    self._note("mix", value=text)             # «la 1 con la letra de la 2»: no se repite igual
                r.start(text)
        elif cmd == "choose" and ph == AO.CHOOSING:
            ideas = (e.question or {}).get("ideas") or []
            try:
                idea = ideas[int(d.get("idea")) - 1]
            except (TypeError, ValueError, IndexError):
                return
            self._say(f"Hacer la {d.get('idea')} · {idea['title']}")
            self._note("choose", title=idea["title"], description=idea.get("description", ""))
            r.start({"chosen": idea["title"]})
        elif cmd == "more_ideas" and ph == AO.CHOOSING:
            r.start("Ninguna me convence: dame otras ideas distintas.")
        elif cmd == "no_photos":
            e.photos = False                                      # desde ahora ninguna imagen sale
            r.inbox.append("La persona ha pedido «Sin fotos»: desde ahora no recibes ninguna imagen suya.")
            e.save(self.svc.cfg)
            self._refresh()
        elif cmd == "file_use":
            if r.set_use(str(d.get("id", "")), str(d.get("use", ""))):
                self._refresh()
        elif cmd == "detach":
            aid = str(d.get("id", ""))
            a = r.atts.get(aid)
            if a is not None and r.detach(aid):
                gone = any(x.startswith(a.payload.get("label", "\0")) for x in r.sent_files) if a.payload else False
                e.log.append({"kind": "say", "t": 0, "text": f"Quitado «{a.title}». Ya no lo uso"
                              + (", aunque lo que ya había salido no se puede recoger." if gone else ".")})
                self._refresh()
        elif cmd == "stop" and ph == AO.WORKING:
            r.pause()
        elif cmd == "resume" and ph in (AO.STOPPED, AO.PROBLEM):
            e.problem = ""
            r.start()
        elif cmd == "keep" and ph == AO.DONE:
            self._bg(r.keep, _designs_dir(self.svc.cfg))
        elif cmd == "undo" and ph in (AO.DONE, AO.STOPPED, AO.PROBLEM, AO.ASKING, AO.CHOOSING):
            self._bg(r.undo_all)
        elif cmd == "restore" and ph == AO.UNDONE and r.can_restore():
            self._bg(r.restore)
        elif cmd == "suggestion":
            self.update(suggestion=None)
        elif cmd == "editing" and self.r.latest:
            self._bg(r.hand_over, _designs_dir(self.svc.cfg))
        elif cmd == "edited" and e.handed:
            was = ph

            def back():
                r.take_back()
                if was == AO.WORKING:
                    r.start()
            self._bg(back)

    def preview(self, piece: str, side: int) -> bytes | None:
        d = self.r.latest
        if piece != "doc" or not d:
            return None
        return self.r.host.preview_png(-1, max(64, min(int(side), 2048)), d=d)


class Service:
    attachments = True          # la ventana me pasa `ai_attachments.Attachment` ya leídos (D-254)

    """El servicio de encargos de PhootFlow. `settings`: QSettings (o un objeto con `value`); `mode()`: el modo de la
    IA (manual/hybrid/autonomous); `provider_fn(settings, cfg)`: para las pruebas (por defecto, el de Ajustes)."""

    def __init__(self, cfg_dir: str, settings, mode=lambda: "hybrid", ent=None, provider_fn=None, battery_ok=None,
                 provider_of=None, local_ok=None):
        self.cfg = cfg_dir
        self.settings = settings
        self.mode = mode
        self.ent = ent
        self.provider_fn = provider_fn or EN.provider_for
        self.provider_of = provider_of or (lambda pid, cfg: EN.provider_by_id(pid, cfg))   # comparador
        self.battery_ok = battery_ok
        self.local_ok = local_ok
        self._local = None
        self._orders: dict[str, EngineOrder] = {}
        self._loaded = False
        self._lock = threading.RLock()

    def budget(self) -> BU.Budget:
        return BU.Budget(self.cfg)

    def _passed(self, module: str) -> bool:
        from ai_system import battery as BT
        return self.battery_ok(module) if self.battery_ok is not None else BT.passed(self.cfg, module)

    def ready(self) -> bool:
        try:
            if not EN.trial_on(self.settings) or self.mode() == "manual":
                return False
            pid = str(self.settings.value(EN.PROVIDER_KEY, "anthropic"))
            return (KY.Keys(self.cfg).has(pid) and self.budget().configured()
                    and any(self._passed(m) for m in EN.TRIAL_MODULES))
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------ niveles (D-263)
    def _pid(self) -> str:
        return str(self.settings.value(EN.PROVIDER_KEY, "anthropic") or "anthropic")

    def _split(self, level: str) -> tuple[str, str]:
        """«openai:best» → (openai, best); «best» → (el de Ajustes, best); «» → el de Ajustes."""
        from ai_system import tiers as TI
        level = str(level or "")
        pid, _, t = level.rpartition(":") if ":" in level else ("", "", level)
        return pid or self._pid(), TI.clean(t or TI.get(self.settings))

    def _prov(self, pid: str):
        return self.provider_fn(self.settings, self.cfg) if pid == self._pid() else self.provider_of(pid, self.cfg)

    def tier(self) -> str:
        from ai_system import tiers as TI
        return f"{self._pid()}:{TI.get(self.settings)}"

    def _local_ready(self) -> bool:
        if self.local_ok is not None:
            return bool(self.local_ok())
        if self._local is None:
            try:
                from ai_system import local_api as LA
                from ai_system import local_check as LC
                self._local = LA.installed(self.cfg) and LC.check(LA.home(self.cfg)).ok
            except Exception:  # noqa: BLE001
                self._local = False
        return self._local

    def tiers(self, files=(), order=None) -> tuple:
        """Lo que se puede elegir ahora, sin red. Con `order`, lo que queda por probar en esa comparación."""
        from ai_system import tiers as TI
        if order is not None:
            used = {f"{o.r.e.provider}:{o.r.e.tier}" for o in self._group(order)}
            e = order.r.e
            atts = [a for k, a in order.r.atts.items() if k not in e.gone]
            return tuple(x for x in self._levels(atts, e.photos) if x.id not in used)
        return self._levels([f for f in files or () if hasattr(f, "payload")], True)

    def _levels(self, atts, photos: bool) -> tuple:
        from ai_system import tiers as TI
        pids = [self._pid()] + [p for p in ("anthropic", "openai", "local", "deepseek") if p != self._pid()]
        raw = []
        for pid in pids:
            try:
                prov = self._prov(pid)
            except Exception:  # noqa: BLE001
                prov = None
            if prov is None or (pid == "local" and not self._local_ready()) or not EN.notice_ok(self.settings, prov):
                continue
            seen = set()
            for t in TI.ORDER:
                model = TI.model_for(pid, t, prov) or prov.default_model
                if model in seen:
                    continue
                seen.add(model)
                raw.append((pid, t, prov, model))
        ref = lambda pr: (STEP_IN * pr.input + STEP_OUT * pr.output) / 1e6 if pr else 0.0
        paid = [ref(p.price(m)) for _pid, _t, p, m in raw if not getattr(p, "local", False) and p.price(m)]
        low = min((x for x in paid if x > 0), default=0.0)
        n = sum(1 for a in atts if a.kind == "image" and a.can_send) if photos else 0
        out = []
        for pid, t, prov, model in raw:
            pr = prov.price(model)
            local = getattr(prov, "local", False)
            mine = pid == self._pid()
            name = ("En tu equipo" if local else
                    ("DeepSeek" + (" pro" if t != TI.CHEAP else "")) if pid == "deepseek" else
                    TI.NAMES[t] if mine else f"{TI.NAMES[t]} · {prov.name}")
            if local:
                text, small, tag = ("Más lento y más sencillo. Nada sale de tu equipo.", f"{model} · en este PC",
                                    "gratis")
                again = "No sale nada de tu equipo y no cuesta."
            else:
                text = {TI.CHEAP: "Para la mayoría de carteles y publicaciones.",
                        TI.BALANCED: "Si Económico se queda corto.", TI.BEST: "Para lo más difícil."}[t]
                if pid == "deepseek":
                    text = "Para comparar, con encargos inventados."
                small = (f"{model} · {_num(pr.input)} / {_num(pr.output)} US$ por millón de tokens"
                         + (" (precio de punta)" if pid == "deepseek" else "")) if pr else model
                tag = "solo pruebas" if getattr(prov, "test_only", False) else ""
                what = "tu texto" + (f" y {n} foto{'s' * (n > 1)} reducida{'s' * (n > 1)}" if n else "")
                if getattr(prov, "restricted", False):
                    what = "solo lo que escribiste"
                again = f"Vuelve a salir lo mismo a {prov.name}: {what}. Se paga aparte y cuenta en tu tope."
            why = EN.restricted_refusal(prov, atts, [], photos) if getattr(prov, "restricted", False) else ""
            if not why and not getattr(prov, "tools", True):
                why = "Este modelo no sabe usar herramientas, así que no puede diseñar."
            ratio = round(ref(pr) / low, 1) if (pr and low and not local) else 0.0
            out.append(AO.Level(f"{pid}:{t}", name, text, small, model, ratio, tag, TI.NOTES.get(model, ""), again,
                                not why, why))
        return tuple(out)

    def draft(self, text: str, files=(), tier: str = "") -> AO.Draft:
        import module_cards as MC
        b = self.budget()
        lim = b.limits()
        month, cap = BU.money(b.spent_month()), BU.money(lim.get("per_month", 0.0))
        if lim.get("per_task", 0.0) > 0:                 # lo más que puede costar este, antes de pulsar «Encargar»
            cap += "\n" + f"Este encargo, como mucho {BU.money(lim['per_task'])}"
        try:
            r = MC.route(text or "", {}, self.ent)
        except Exception:  # noqa: BLE001
            r = None
        mod, rest = EN.scope(r, text) if r is not None else ("", "")
        if text.strip() and not mod:
            return AO.Draft(can=False, why=CANNOT, month=month, cap=cap)
        pid, _t = self._split(tier)
        prov = self._prov(pid) if tier else self.provider_fn(self.settings, self.cfg)
        dest = getattr(prov, "destination", lambda: "el proveedor")()
        t = f"Al encargar irá a {dest} {ER.words(mod)['goes'] or GOES}."
        if getattr(prov, "local", False):
            t = "Al encargar no sale nada de tu equipo: lo hace la IA que tienes instalada."
        atts = [f for f in files or () if hasattr(f, "payload")]
        kw = {}
        if atts:
            import ai_order_files as AF
            from ai_system import attach as AX
            goes = [a for a in atts if AX.gate(a)]
            if goes:
                t += f" De tus adjuntos irá lo que dice cada ficha."
            if "files" in AO.Draft.__dataclass_fields__:
                kw["files"] = tuple(AF.file_of(a) for a in atts)
        elif files:
            t += " Lo que sueltas no sale: solo «foto 1, horizontal»."
        photos = any(a.kind == "image" and a.can_send for a in atts)
        notes = [f"{rest[:1].upper()}{rest[1:]}, aún no."] if rest else []
        out = MC.out_of_scope(text or "", short=True)
        if out:                                         # «…y mándalo por correo»: antes de encargar, no después
            notes.append(out)
        what = " ".join([ER.words(mod)["do"] + "."] + notes) if notes else ""   # lámina IAChat8: corto, en gris
        return AO.Draft(can=True, what=what, egress=AO.Egress("none", "Aún no ha salido nada.", t), photos=photos,
                        month=month, cap=cap, **kw)

    def start(self, text: str, files=(), with_photos: bool = True, tier: str = "") -> EngineOrder:
        pid, t = self._split(tier)
        prov = self._prov(pid) if tier else self.provider_fn(self.settings, self.cfg)
        s = EN.begin(self.cfg, text, files, self.settings, self.ent, self.mode(), prov,
                     battery_ok=self._passed, photos=with_photos, tier=t if tier else "")
        if not s.ok:
            e = ER.new_errand(text, EN.describe_files(files), s.module or "graphics")
            e.state, e.problem, e.reason = ER.STOPPED, "cannot", s.reason or CANNOT
            runner = EN.make_runner(self.cfg, e, prov, ent=self.ent)
            o = EngineOrder(self, runner)
            o.update(phase=AO.PROBLEM, problem=AO.Problem("cannot", "Así no puedo", e.reason))
            return o
        runner = EN.make_runner(self.cfg, s.errand, prov, mode=self.mode(), ent=self.ent)
        o = EngineOrder(self, runner)
        with self._lock:
            self._orders[s.errand.id] = o
        EN.confirm(runner)          # la persona ya vio en la ventana qué sale y a quién (`draft`) y pulsó encargar
        return o

    # ------------------------------------------------------------------ comparador
    def compare(self, order, level: str, provider: str = "") -> EngineOrder:
        """El mismo encargo con otro nivel («anthropic:balanced», o `level` + `provider`), como encargo nuevo:
        mismo texto y adjuntos, y luego las mismas respuestas y la misma idea; nada del primero se toca. Si no se
        puede, ValueError con el motivo en llano."""
        e = order.r.e
        pid, tier = self._split(f"{provider}:{level}" if provider else level)
        lv = next((x for x in self._levels([a for k, a in order.r.atts.items() if k not in e.gone], e.photos)
                   if x.id == f"{pid}:{tier}"), None)
        if lv is not None and not lv.can:
            raise ValueError(lv.why)
        atts = [a for k, a in order.r.atts.items() if k not in e.gone]
        prov = self._prov(pid)
        if prov is None:
            raise ValueError("Falta la clave de ese proveedor en Ajustes › IA y modelos.")
        s = EN.begin(self.cfg, e.text, atts, self.settings, self.ent, self.mode(), prov,
                     battery_ok=self._passed, photos=e.photos, tier=tier)
        if not s.ok:
            raise ValueError(s.reason or CANNOT)
        if not e.compare_of:                    # el primero lleva su propio id en cuanto se repite
            e.compare_of = e.id
            e.save(self.cfg)
            order._refresh()
        s.errand.compare_of = e.compare_of
        s.errand.replay = [dict(x) for x in e.replies]
        s.errand.save(self.cfg)
        runner = EN.make_runner(self.cfg, s.errand, prov, mode=self.mode(), ent=self.ent)
        o = EngineOrder(self, runner)
        with self._lock:
            self._orders[s.errand.id] = o
        EN.confirm(runner)
        return o

    def _group(self, order) -> list:
        root = order.r.e.compare_of or order.r.e.id
        out = []
        for o in self.orders() + [order]:
            e = o.r.e
            if (e.id == root or e.compare_of == root) and all(x is not o for x in out):
                out.append(o)
        return sorted(out, key=lambda o: o.r.e.created)    # en el orden en que se encargaron

    def comparison(self, order) -> list[dict]:
        """El encargo y sus repeticiones, lado a lado: nivel, modelo, estado, coste real, pasos, tiempo, la pieza
        (para pedir su vista previa con `preview`) y si se puede recuperar."""
        from ai_system import tiers as TI
        rows = []
        for o in self._group(order):
            e = o.r.e
            rows.append({"id": e.id, "tier": "En tu equipo" if e.provider == "local" else TI.NAMES.get(e.tier, ""),
                         "model": e.model, "provider": e.provider, "phase": o.state.phase, "spent": BU.money(e.spent),
                         "spent_value": e.spent, "steps": e.steps, "time": duration(e.seconds),
                         "piece": "doc" if o.r.latest else "", "order": o, "restore": o.r.can_restore()})
        return rows

    def discard_others(self, order) -> None:
        """Quedarse con uno: los demás primero se paran y luego se apartan (nada se borra; se recuperan con
        «restore»). La ventana la llama cuando el elegido ya está guardado."""
        others = [o for o in self._group(order) if o is not order and o.r.e.state not in (ER.KEPT, ER.UNDONE)]
        for o in others:
            o.r.pause()
        for o in others:
            with o.busy:
                o.r.undo_all()
            o._refresh()

    def orders(self) -> list:
        with self._lock:
            if not self._loaded:
                self._loaded = True
                prov = None
                for eid in ER.Errand.pending(self.cfg):
                    if eid in self._orders:
                        continue
                    try:
                        prov = prov or self.provider_fn(self.settings, self.cfg)
                        runner = EN.resume(self.cfg, eid, prov, self.mode(), ent=self.ent)
                        if runner.e.state == ER.WORKING:             # se cerró a medias: queda parado (D-174)
                            runner.e.state = ER.PAUSED
                        self._orders[eid] = EngineOrder(self, runner)
                    except Exception:  # noqa: BLE001 — uno dañado no tumba los demás
                        import traceback
                        traceback.print_exc()
            return list(self._orders.values())


def install(cfg_dir: str, settings, mode=lambda: "hybrid", ent=None) -> Service:
    """Da de alta el motor en `ai_order` (la ventana lo encuentra con `ai_order.service()`). Sin red: hasta que la
    persona encarga algo no se llama a nadie. Con la prueba apagada, `ready()` es False y todo sigue como hoy."""
    s = Service(cfg_dir, settings, mode, ent)
    AO.set_service(s)
    return s


def install_for_shell(shell) -> Service | None:
    """Lo mismo para el Shell: su carpeta de ajustes, sus QSettings y el modo de la IA de la barra. Una línea para quien
    monta la bienvenida (después, `shell_welcome_host.refresh(shell)`). Sin red; con la prueba apagada no cambia
    nada de lo que se ve."""
    try:
        from PySide6.QtCore import QSettings
        import ai_mode as AM
        import ai_order_host as AOH
        st = QSettings("PhootFlow", "PhootFlow")
        ent = getattr(shell, "_entitlements", None)
        return install(AOH.cfg_of(shell), st, mode=lambda: AM.get(st), ent=ent() if callable(ent) else None)
    except Exception:  # noqa: BLE001 — sin motor, la bienvenida es la de siempre
        import traceback
        traceback.print_exc()
        return None
