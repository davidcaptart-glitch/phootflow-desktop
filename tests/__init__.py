"""Las pruebas, siempre aisladas del equipo de quien las pasa (ver aislar.py)."""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import aislar  # noqa: E402

aislar.activate(temp=True)
