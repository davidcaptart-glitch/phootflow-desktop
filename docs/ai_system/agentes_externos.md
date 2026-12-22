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

## 7. Si algo falla

- «PhootFlow no está abierto, o no tiene encendida la conexión…»: abre PhootFlow y enciende el interruptor.
- «Ya hay otro programa conectado»: solo cabe uno a la vez. Cierra el otro o pulsa «Cortar ya».
- Después de «Cortar ya» el agente ya no entra: el secreto se ha borrado. Para volver a dejarle, enciende el interruptor.
- Los avisos del relevo salen por stderr. Claude Desktop los guarda en su carpeta de registros (`mcp-server-phootflow.log`).

## 8. Protocolo

MCP **2026-07-28** (la versión vigente: `server/discover`, `_meta` por petición, sin `initialize`) y, para los
clientes de antes, **2025-11-25** con `initialize` y `ping`. versioning.md permite atender las dos. Por stdio, una línea
por mensaje. Detalle y límites en `ai_system/mcp_server.py`.
