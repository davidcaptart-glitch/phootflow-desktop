"""Lo que tarda y va en su hilo (Qt, sin ventana): exportar el WAV y leer archivos de sonido."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QThread

import music.export as E
import music.mix as X
import music.model as M
import music.sounds as S
import qt_threads as QTH


class Export(threading.Thread):
    """Con el trato que espera `video.room.Room.run_job`: state (running, done, failed, cancelled), progress, stage, error, path."""

    def __init__(self, doc: dict, path: str, cfg: str, piece=None, bits: int = 24):
        super().__init__(daemon=True)
        self.doc, self.path, self.cfg, self.piece, self.bits = M.clone(doc), path, cfg, piece, bits
        self.state, self.progress, self.stage, self.error, self.over, self.out = "running", 0.0, "Exportando la canción", "", False, {}

    def start(self) -> "Export":
        super().start()
        return self

    def cancel(self) -> None:
        self.over = True

    def wait(self, s: float) -> None:
        self.join(s)

    def run(self) -> None:
        import free_export as FE
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            self.out = E.wav(self.doc, self.path, X.files(self.cfg), self.bits, lambda f: setattr(self, "progress", f), lambda: self.over, self.piece)
            self.state = "done"
        except E.Cancelled:
            self.state = "cancelled"
        except (M.MusicError, FE.LimitError) as e:
            self.error, self.state = str(e), "failed"
        except OSError:
            self.error, self.state = "No se ha podido guardar ahí: comprueba la carpeta y el espacio del disco.", "failed"
        except Exception as e:  # noqa: BLE001 - se dice y el programa sigue
            import errores
            errores.report(e, accion="music.exportar")
            self.error, self.state = "No se ha podido exportar la canción.", "failed"


class Read(QThread):
    """Lee archivos de sonido a la caché común. `got` = [(ruta, ficha o None, por qué no)]."""

    def __init__(self, cfg: str, paths, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg, self.paths, self.got, self.over = cfg, list(paths), [], False

    def run(self) -> None:
        from sound_core.read_qt import Cancelled
        for p in self.paths:
            if self.over:
                return
            try:
                self.got.append((p, S.take_in(self.cfg, p, None, lambda: self.over), ""))
            except M.MusicError as e:
                self.got.append((p, None, str(e)))
            except Cancelled:
                return
            except Exception as e:  # noqa: BLE001 - un archivo raro no cierra el programa
                import errores
                errores.report(e, accion="music.traer")
                self.got.append((p, None, f"No se ha podido leer «{os.path.basename(p)}»."))
