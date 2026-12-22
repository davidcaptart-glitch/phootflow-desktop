# Agentes externos: conectar Claude (u otro programa de IA) con PhootFlow

A2 (D-225, D-248). Un programa de IA instalado en **este mismo PC** puede usar las herramientas de PhootFlow mientras
PhootFlow está abierto. No hay servidor nuestro ni puertos de red: el programa lanza `phootflow_mcp.py`, y este habla
con el PhootFlow abierto por una tubería de Windows que solo puede abrir tu cuenta.

> **Estas instrucciones no las ha seguido nadie todavía con un Claude o un ChatGPT de verdad.** Las pruebas usan un
> cliente propio. Lo hace David cuando quiera, a mano. PhootFlow nunca toca la configuración de esos programas.

## 1. Encenderlo en PhootFlow

Ajustes › **IA y modelos** › «Agentes externos» › «Dejar que un programa de IA de este PC use PhootFlow».

- Viene **apagado**. Al encenderlo se crea un secreto nuevo en `%APPDATA%\PhootFlow\ia\puente.json`; al apagarlo, al
  pulsar «Cortar ya» o al cerrar PhootFlow, se borra.
- Con algo conectado, arriba a la derecha sale «● *nombre* conectado». Un clic lleva a Ajustes.
- «Lo que ha hecho» enseña las últimas llamadas, que se guardan 30 días en `ia.db`.

## 2. Qué puede y qué no

| Puede | No puede |
|---|---|
| Ver la lista de herramientas (las acciones con `ai=True`) | Borrar, enviar, compartir, publicar, fabricar ni pagar |
| Mirar y cambiar la vista (zoom, antes/después…) | Ver rutas completas, caras, Personas, menores ni lo privado de LIBRARY |
| Cambiar el documento abierto, **si tú lo apruebas en PhootFlow** | Aprobar nada por ti: lo que diga el agente no cuenta |
| | Hacer nada en el modo Manual (solo consultar) |

Cada cambio del documento abre la tarjeta de aprobación de siempre en PhootFlow. «Confía en esta tarea» no vale para
un agente: se pregunta cada vez. Crear archivos nuevos lo permite D-225, pero hoy ninguna herramienta lo hace.

## 3. El Python que hay que usar

El mismo con el que se abre PhootFlow (instalación «source»). En PowerShell:

```powershell
(Get-Command python).Source
```

Abajo sale como `PYTHON`. La carpeta de PhootFlow sale como `PHOOTFLOW`, por ejemplo `C:\Proyectos\PhootFlow`.

### Con el `.exe` (sin probar, por hacer)

El `.exe` de PhootFlow no trae un `python` que el agente pueda lanzar. Propuesta: que el propio programa lleve el
relevo, sin ventana.

- **A (recomendada):** un segundo ejecutable de consola en el mismo paquete, `phootflow-mcp.exe`, que solo importa
  `ai_system/mcp_server.py`: sin Qt, unos pocos MB. El agente lo lanza sin consola visible (Claude Desktop y Claude Code
  abren los servidores así). Se añade a `build.yml` y al selftest.
- **B:** `PhootFlow.exe --mcp`. Es un solo archivo, pero el `.exe` es de ventana (PyInstaller `--windowed`) y en ese
  caso stdin y stdout pueden llegar a Python como `None`. Además cargaría todo PhootFlow para hacer de relevo.

Sin probar en los dos casos: que el `.exe` reciba bien stdin y stdout por tuberías y que **Smart App Control** lo deje
arrancar. En el PC de David bloquea los `.exe` sin firmar (CLAUDE.md), y por eso hoy solo vale la instalación «source».
`app.py` y el build no se han tocado.

## 4. Claude Desktop

Archivo `%APPDATA%\Claude\claude_desktop_config.json`. Lo abre Claude › Ajustes › Desarrollador › «Editar
configuración». Añade dentro de `mcpServers`:

```json
{
  "mcpServers": {
    "phootflow": {
      "command": "PYTHON",
      "args": ["-I", "PHOOTFLOW\\phootflow_mcp.py"]
    }
  }
}
```

Reinicia Claude Desktop. Las herramientas salen con los ids de PhootFlow (`graphics.object.group`…).

## 5. Claude Code

```powershell
claude mcp add --scope user phootflow -- PYTHON -I PHOOTFLOW\phootflow_mcp.py
```

## 6. ChatGPT

Con lo que se ha comprobado hasta ahora (22/12/2026, `docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md` §3),
ChatGPT solo admite servidores MCP **accesibles desde Internet**. Este servidor es local a propósito, así que con
ChatGPT hace falta A3 (acceso remoto, que decide David). No está comprobado si su aplicación de escritorio admite
servidores locales.

## 7. Límite de seguridad de esta fase (escrito a propósito)

El secreto de `puente.json` y la tubería protegen de **otras cuentas de Windows** y de otros equipos, **no de otro
programa de la misma cuenta**. Cualquier proceso de tu usuario puede leer `%APPDATA%` y conectarse como si fuera el
agente.

Por eso la barrera de verdad sigue siendo **la aprobación en PhootFlow**:

- todo cambio del documento abre la tarjeta y solo el clic de la persona lo aprueba;
- borrar, enviar, compartir, fabricar y pagar no están al alcance de ningún agente;
- solo hay un cliente a la vez y la píldora de la barra dice quién está conectado;
- «Cortar ya» lo corta y borra el secreto.

Lo que sí puede hacer un programa de tu cuenta sin aprobación: ver la lista de herramientas, mirar o cambiar la vista
(zoom, antes/después) y leer lo que devuelvan las herramientas de lectura, que hoy no hay. Nada más. Para cerrar este
hueco haría falta identificar el programa que se conecta (firma del ejecutable, o un permiso que la persona dé la
primera vez). Queda para A3.

## 8. «Crear archivos nuevos»: candidatas (sin hacer; las deciden David y el coordinador)

D-225 lo permite, pero hoy ninguna herramienta lo hace. Para que una entre, `ai_system/agent_gate.NEW_FILE_TOOLS` tiene
que nombrarla.

| Candidata | Qué hace | Regla |
|---|---|---|
| Exportar una copia del diseño abierto (Graphics, Vector, Flow) en PNG o PDF | Archivo nuevo en una carpeta de PhootFlow para el agente (`…\Exportado por IA\`) | Nombre que nunca pisa (« (2)»); nunca fuera de esa carpeta; ni rutas ni carpetas elegidas por el agente; CONFIRM con la tarjeta |
| Guardar el documento como una versión con nombre | Versión nueva en el historial; el documento no cambia | Solo añade; nunca sustituye ni borra versiones; CONFIRM |
| Duplicar el documento abierto | Copia nueva junto a él, con «(copia)» | Nunca pisa; el original no se toca; CONFIRM |
| Exportar la entrega de una sesión de Events a JPG | Lo que ya hace «Exportar» | Solo si no existen los JPG; nunca mueve descartadas, nunca ZIP ni nube; CONFIRM y con plazo; es la más pesada |

Ninguna envía, comparte ni sobrescribe, y todas siguen pasando por la aprobación en PhootFlow.

## 9. Si algo falla

- «PhootFlow no está abierto, o no tiene encendida la conexión…»: abre PhootFlow y enciende el interruptor.
- «Ya hay otro programa conectado»: solo cabe uno a la vez. Cierra el otro o pulsa «Cortar ya».
- Después de «Cortar ya» el agente ya no entra: el secreto se ha borrado. Para volver a dejarle, enciende el interruptor.
- Los avisos del relevo salen por stderr. Claude Desktop los guarda en su carpeta de registros (`mcp-server-phootflow.log`).

## 10. Protocolo

MCP **2026-07-28** (la versión vigente: `server/discover`, `_meta` por petición, sin `initialize`) y, para los
clientes de antes, **2025-11-25** con `initialize` y `ping`. versioning.md permite atender las dos. Por stdio, una línea
por mensaje. Detalle y límites en `ai_system/mcp_server.py`.
