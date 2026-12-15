"""AI VECTORIZATION ENGINE (PHOOTFLOW AI CORE). API pública: `get_engine()`, `VectorizeEngine`, `PROFILES`.
Proveedor actual: solo «Clásico» (local). Ver docs/vectorizar_ia_arquitectura.md."""
from .engine import MODULES, TARGETS, VectorizeEngine, VectorizeError, get_engine  # noqa: F401
from .profiles import PROFILES  # noqa: F401
from .sanitize import SvgRejected, sanitize  # noqa: F401
