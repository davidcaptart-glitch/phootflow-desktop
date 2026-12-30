"""Lo común a todos los módulos: la entrada, Inicio en sus tres formas, Ajustes, Library, Academy, Historial, Colaboración y tu clave.
Todo inventado y dibujado."""
import os
import time
import traceback
from types import SimpleNamespace

ENVIRONMENT, MODULE, LIMIT = "Comun", "Pantallas", 1500


def run(c) -> None:
    import app_settings as AS
    import shell_welcome as WL
    import shell_welcome_host as WH
    import shell_wiring as SW
    import usuario as U
    from tools import escenas_dibujadas as D
    from tools.capturas import pump
    from tools.capturas_recetas import torneo
    import license as LIC
    import storage_settings_ui as SSU
    LIC.machine_name = lambda: "Estudio de Ana"           # nunca el nombre ni las carpetas de este equipo
    show = SSU.Storage.refresh

    def refresh(self, *a, **k):
        out = show(self, *a, **k)
        self.r_folder.title.setText(os.path.join("Fotos", "PhootFlow"))
        self.r_folder.desc.setText("226 GB libres en ese disco. Aquí irán tus trabajos nuevos.")
        return out
    SSU.Storage.refresh = refresh
    sh = c.start("PF-PHO")
    u = sh.user
    u.watch.stop()
    u.show_snapshot(U.Snapshot("Ana Ribera", "ana@ejemplo.com", U.OK, [
        U.Row("licence", U.OK, "Licencia activa", "PhootFlow Completo"), U.Row("cloud", U.OK, "Google Drive", "Conectado"),
        U.Row("copies", U.OK, "Todo copiado", "Última copia, hace 5 minutos")]))
    sh.s.setValue("user_name", "Ana Ribera")
    pump(.4)

    def part(name, fn):                                   # una parte que falla no se lleva las demás: queda dicha
        try:
            fn()
        except Exception:
            traceback.print_exc()
            print("NO HA SALIDO:", name)

    def entry():
        import entrada as EN
        WH.show_entry(sh, "review")
        for key, title in EN.steps(WH._cfg(sh)):
            sh.first_run.go(key)
            pump(.7)
            c.save("entrada_" + key, "La entrada: " + title, key in ("where", "look"))
        WH._drop_first_run(sh)

    def home():
        torneo.last_works(sh, "events")
        for k in [s[0] for s in WL.STYLES]:
            sh.s.setValue(WL.STYLE_KEY, k)
            WH.show(sh)
            pump(1)
            c.save("inicio_" + k, "Inicio, con el estilo elegido", True)

    def settings():
        for key, title, _s in AS.SECTIONS:
            SW.show_settings(sh, key)
            pump(.5)
            c.save("ajustes_" + key, "Ajustes · " + title, key in ("general", "storage"))

    def library():
        folder = os.path.join(c.tmp, "Boda en la finca")
        D.camera(folder, "wedding", 12)
        SW.show_library(sh)
        pump(1)
        v = sh.library_screen
        v.sync_refresh = True
        v.cat.index_folder(folder)
        who = v.cat.create_entity("client", "Clara y Hugo", "La boda de primavera en la finca")["ref"]
        v.cat.create_entity("company", "Pan de la Plaza", "Cartas y fotos de producto")
        camp = v.cat.create_entity("campaign", "Boda de primavera", "")["ref"]
        for a in v.cat.find()[:12]:
            v.cat.relate("asset:" + a["id"], "belongs_to", camp)
        v.cat.relate(who, "owns", camp)
        v.reload_workspaces()
        pump(1)
        v.show_entity(who)
        pump(1)
        c.save("library_cliente", "Un cliente con su proyecto", True)
        for p, t in (("explore", "Explorar todo lo que tienes"), ("pending", "Lo que espera tu decisión")):
            v.go(p)
            pump(1)
            if p == "explore":
                v.results.setCurrentRow(1)
                pump(.8)
            c.save("library_" + p, t, p == "explore")

    def academy():
        sh.switch("studio", quiet=True)
        w = sh.open_academy()
        pump(1)
        ts = w.store.tutorials()
        for i, t in enumerate(ts[:3]):
            w.store.mark_opened(t["id"], (.4, .7, 1.0)[i])
        for k, t in (("discover", "Descubrir"), ("tutorials", "Tutoriales"), ("learning", "Mi aprendizaje")):
            w.go(k)
            pump(.7)
            c.save("academy_" + k, "Academy · " + t, k == "discover")
        w.go("tutorials")
        w.open_tutorial(ts[0]["id"])
        pump(.7)
        c.save("academy_ficha", "Academy · una guía abierta")
        w.close()

    def history():
        import graphics_engine as G
        import graphics_templates  # noqa: F401
        sh.switch("graphics", quiet=True)
        pump(.6)
        v = sh.graphics
        d = G.new_design(1080, 1350, name="Cartel de otoño")
        G.apply_template(d, "Post de evento")
        v.load_design(d)
        v.open_editor()
        pump(.6)
        texts = [e for e in v.d["elements"] if e["type"] == "text"]
        for e, change, what in ((texts[0], {"text": "Otoño"}, "Cambiar el texto"), (texts[0], {"color": "#F2B705"}, "Cambiar el color"),
                                (texts[-1], {"text": "Del 3 al 28 de noviembre"}, "Cambiar el texto")):
            e.update(change)
            v.commit(what)
            pump(.4)
        pump(.5)
        sh.history_host.toggle()
        pump(1)
        c.save("historial", "El historial del trabajo abierto", True)
        sh.history_host.toggle()
        pump(.4)
        from collab import review as RV
        photo = os.path.join(c.tmp, "Cartel de otoño.jpg")
        D.scene("portrait", 3).convert("RGB").save(photo)
        rv = RV.Reviews.for_cfg(WH._cfg(sh))
        q = rv.create("Cartel de otoño", items=[{"path": photo, "version": "v1"}], approvers=["Laura"])
        rv.submit(q["id"])
        rv.comment(q["id"], "Laura", "¿Puede ir el precio un poco más grande?", key=rv.items(q["id"])[0]["key"])
        rv.close()
        sh.history_host.show_collab(True)
        pump(1)
        c.save("colaboracion", "El panel de Colaboración")
        sh.history_host.show_collab(False)
        pump(.3)
        sh.frame_c.b_keys.click()
        pump(.6)
        c.save("atajos", "Tus atajos")
        sh.frame_c.b_keys.click()

    def spaces():
        SW.show_spaces(sh)
        pump(.8)
        c.save("espacios", "Todos los espacios de trabajo", True)
        sh.switch("graphics", quiet=True)
        f = sh.frame_c
        f.toggle("env")
        pump(.6)
        c.save("entorno", "Elegir entorno y espacio", True)
        f.c_add.click()
        pump(.6)
        c.save("anadir_espacio", "Añadir un espacio a tu entorno")
        f.close_pop()

    def key():
        import usuario_clave_ui as UK
        from storage import vault as V
        folder = os.path.join(c.tmp, "clave de prueba")          # una llave inventada: nunca la del equipo
        os.makedirs(folder, exist_ok=True)
        new = V.Vault(folder, "ana")
        c.over("clave_crear", "Crear tu clave", lambda: UK.KeyDialog(new, "Ana Ribera", page="create", parent=sh).exec())
        new.create("clave-inventada-de-ana")
        for page, what in (("unlock", "Entrar con tu clave"), ("forgot", "He olvidado mi clave")):
            c.over("clave_" + page, what, lambda page=page: UK.KeyDialog(V.Vault(folder, "ana"), "Ana Ribera", page=page, parent=sh).exec(), page == "unlock")

    def account():
        import cuenta_phootflow as CP
        import license as LIC
        import usuario_cuenta_ui as UC
        folder = os.path.join(c.tmp, "cuenta de prueba")          # un servidor que no existe: no sale nada a la red
        os.makedirs(folder, exist_ok=True)
        acc = CP.Account(folder, server="http://127.0.0.1:9")
        c.over("cuenta_entrar", "Entrar en PhootFlow", lambda: UC.EntryDialog(LIC.Estado(False, "sin_licencia", ""), sh, account=acc, open_url=lambda _u: None).exec(), True)
        people = [{"id": "ana", "name": "Ana Ribera", "last": time.time()}, {"id": "leo", "name": "Leo Prats", "last": time.time() - 86400}]
        c.over("cuenta_personas", "Quién va a trabajar", lambda: UC.PeopleDialog(people, "ana", "Ana Ribera", (12, 48_000_000), sh).exec())
        c.over("cuenta_salir", "Salir con archivos por subir", lambda: UC.LeaveDialog(SimpleNamespace(cfg=folder, offline=False), 12, 48_000_000, sh).exec())

    only = os.environ.get("SOLO", "")
    for n, fn in (("inicio", home), ("ajustes", settings), ("library", library), ("academy", academy), ("historial", history), ("espacios", spaces),
                  ("entrada", entry), ("clave", key), ("cuenta", account)):
        if not only or n in only.split(","):
            part(n, fn)
