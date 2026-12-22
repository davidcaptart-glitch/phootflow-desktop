# Mascotas del asistente

Generado con Gemini (Google), 18/12/2026. Vídeos de David (Pula, DIXI y VALLY, antes MALL-E), decisión D-170
«Usar las generadas» del 22/12/2026. Llevan la marca de agua invisible SynthID de Google; ningún clip tiene la marca
visible «Veo».

Recortados el 22/12/2026 con IS-Net general (Apache-2.0) en este equipo y guardados como WebP animado con
transparencia, 288 px de alto, ≤ 1,6 MB por clip. El fondo gris de los originales se quita también del borde
(descontaminación del color).

- `pula/`: idle (sentado y jadeando), working (teclea), speaking (ladra) y las transiciones `to_working`,
  `from_working` y `to_speaking` (al revés para volver a idle).
- `dixi/` y `vally/`: solo idle; el resto de poses están en preparación (D-169).

Formato de cada paquete: `mascota.json`, contrato §7.1 de `docs/ai_system/19_AI_API_CONTRACTS.md`. Un paquete en
`%APPDATA%\PhootFlow\ia\mascotas\<id>\` sustituye al incluido.
