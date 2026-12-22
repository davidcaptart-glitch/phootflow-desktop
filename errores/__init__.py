"""Registro de errores de PhootFlow (fase 2 de docs/registro_errores.md): captura local, sin Qt y sin envío.

    import errores
    errores.install()                                  # en main(), antes de la ventana
    errores.report(exc, nivel="aviso", accion="events.export")   # en un except amplio que interesa
    errores.manual("lo que pasó")                      # «Informar de un problema»
    raise errores.privado(KeyError(nombre))            # el mensaje se guarda como <privado>
    errores.set_context(entorno="studio")              # rastro y contexto (solo ids de PhootFlow)
    errores.closed_well()                              # al salir bien de main()

Todo queda en `%APPDATA%\\PhootFlow\\errores\\` ya limpio (sin rutas, nombres, correos ni variables). Nada sale del
equipo todavía: «Enviar» solo lo marca para cuando haya servidor (fase 3)."""
from __future__ import annotations

from . import cola
from .captura import (add_listener, check_previous, closed_well, context, install, manual, qt_message,
                      remove_listener, set_context, trace, uninstall)
from .captura import S as _S
from .captura import capture as _capture
from .cola import (delete, delete_all, mark_to_send, new_report_id, pending, report_id, send_mode,
                   set_send_mode)

__all__ = ["install", "uninstall", "closed_well", "report", "manual", "privado", "set_context", "trace",
           "qt_message", "add_listener", "remove_listener", "pending", "delete", "delete_all", "mark_to_send",
           "report_id", "new_report_id", "send_mode", "set_send_mode", "previous_crash", "selftest", "cola",
           "context", "check_previous"]


def report(exc, nivel: str = "aviso", accion: str | None = None) -> dict | None:
    """Apunta un error controlado. `nivel` aviso (sin aviso en pantalla) o error. Nunca lanza."""
    return _capture(exc, nivel, None, accion, notify=(nivel != "aviso"))


def privado(exc):
    """Marca una excepción cuyo mensaje puede llevar datos de personas: se guardará como `<privado>`."""
    try:
        exc.__phootflow_privado__ = True
    except Exception:
        pass
    return exc


def previous_crash() -> dict | None:
    """Informe del cierre en seco de la ejecución anterior (si lo hubo), para avisar al arrancar."""
    return _S.native


def selftest(log=print) -> list[str]:
    """Comprobación de `python app.py --selftest` en una carpeta temporal: ganchos, hilo, limpieza, faulthandler.

    Devuelve la lista de problemas (vacía = bien) y deja los ganchos como estaban."""
    import os
    import sys
    import tempfile
    import threading

    problems = []
    old = os.environ.get("PHOOTFLOW_ERRORES_DIR")
    folder = os.path.join(tempfile.gettempdir(), "phootflow_selftest_errores")
    os.environ["PHOOTFLOW_ERRORES_DIR"] = folder
    prev_hook, prev_thread = sys.excepthook, threading.excepthook
    try:
        delete_all()
        uninstall()
        if not install():
            problems.append("no se instaló")
        if sys.excepthook is prev_hook or threading.excepthook is prev_thread:
            problems.append("ganchos sin poner")
        _S.prev_thread_hook = lambda args: None       # el hilo de prueba no se imprime en el log
        secret = os.path.join(os.path.expanduser("~"), "Cliente Secreto", "DSC_selftest.ARW")

        def boom():
            raise FileNotFoundError("no se puede abrir '%s'" % secret)
        th = threading.Thread(target=boom, name="selftest-errores")
        th.start()
        th.join()
        reps = pending()
        if not reps:
            problems.append("la excepción del hilo no llegó a pendientes")
        else:
            import json
            text = json.dumps(reps, ensure_ascii=False)
            user = os.path.basename(os.path.expanduser("~"))
            for bad in ("Cliente Secreto", "DSC_selftest", "\\" + user + "\\"):
                if bad in text:
                    problems.append("sin limpiar: %s" % bad)
        if _S.fault_file is None:
            problems.append("faulthandler sin archivo")
    except Exception as e:
        problems.append("%s: %s" % (type(e).__name__, e))
    finally:
        uninstall()
        sys.excepthook, threading.excepthook = prev_hook, prev_thread
        try:
            delete_all()
        except Exception:
            pass
        if old is None:
            os.environ.pop("PHOOTFLOW_ERRORES_DIR", None)
        else:
            os.environ["PHOOTFLOW_ERRORES_DIR"] = old
    log("errores: %s" % ("bien" if not problems else "; ".join(problems)))
    return problems
