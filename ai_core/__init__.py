"""PHOOTFLOW AI CORE: servicios de IA compartidos por todos los entornos (sin Qt).

Hoy: `ai_core.jobs` (cola de trabajos en segundo plano) y `ai_core.vectorize` (AI Vectorization Engine).
Los entornos (Vector, Graphics, Edits, Studio, Events, FLOW, FASHION) son consumidores: solo usan la API pública
de cada servicio y no saben qué modelo hay detrás. Diseño en docs/vectorizar_ia_arquitectura.md.
"""
