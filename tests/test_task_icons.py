"""Los dibujos de la barra solo llevan los tonos que `shell_buttons.task_icon` cambia de noche a día: uno suelto no se ve de día."""
import glob
import os
import re
import unittest

import shell_buttons as B

FACES = {"#EEF0F6", "#A9B0C2", "#6B738A", "#0B0E17", "#FF883C", "#3ED598", "#FF6B6B"}


class Dibujos(unittest.TestCase):
    def test_solo_los_tonos_que_cambian(self):
        for p in glob.glob(os.path.join(B.TASKS, "*.svg")):
            with open(p, encoding="utf-8") as f:
                self.assertLessEqual({c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}\b", f.read())}, FACES, os.path.basename(p))


if __name__ == "__main__":
    unittest.main()
