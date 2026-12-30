"""El proceso de la mesa (lo lanza `link.Desk`): abre las cámaras y los micrófonos del plató y atiende las órdenes. Sin ventana.
Si PhootFlow se cierra, guarda lo que se esté grabando y se va."""
from __future__ import annotations

import json
import os
import sys
import time


def main(job_path: str) -> int:
    from PySide6.QtCore import QCoreApplication, Qt, QTimer

    import broadcast.board as B
    import broadcast.track as TR
    import sistema
    import temporales
    from broadcast.desk import Desk
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    table, orders = B.paths(os.path.dirname(job_path))
    board, inbox = B.Board(table), B.Orders(orders)
    pid = int(job["pid"])
    born = temporales._started(pid)
    app = QCoreApplication(sys.argv[:1])
    if not TR.supported():
        board.say({"state": "error", "error": "Este equipo no puede guardar vídeo H.264."})
        return 1
    desk = Desk(job["plato"], board)
    look = [time.monotonic()]
    sistema.keep_awake(True)

    def turn():
        try:
            for d in inbox.take():
                desk.order(d)
            desk.tick()
            if time.monotonic() - look[0] > 1:
                look[0] = time.monotonic()
                if temporales._started(pid) != born:           # la ventana ya no está
                    if desk.rec is None:
                        desk.over = True
                    else:
                        desk.stop("PhootFlow se cerró mientras se grababa. Lo grabado hasta ahí está guardado.")
        except Exception as e:  # noqa: BLE001 - dentro de una señal de Qt se perdería
            import traceback
            with open(os.path.join(os.path.dirname(job_path), "salida.txt"), "a", encoding="utf-8") as f:
                traceback.print_exc(file=f)
            board.say({"state": "error", "error": f"La mesa se ha parado ({type(e).__name__}). Lo grabado hasta ahí está guardado."})
            app.exit(2)
        if desk.over and desk.rec is None:
            app.quit()
        elif desk.over:
            desk.stop()
    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(turn)
    timer.start(4)
    code = app.exec()
    timer.stop()
    desk.close()
    sistema.keep_awake(False)
    os._exit(code)                                              # el grabador deja hilos que a veces tardan en irse


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
