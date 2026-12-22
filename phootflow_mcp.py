"""Servidor MCP de PhootFlow por stdio: lo lanza el agente (Claude Desktop, Claude Code, ChatGPT…), no la persona.

Solo hace de relevo con el PhootFlow abierto (Ajustes › IA y modelos › «Agentes externos»). Detalle en
`ai_system/mcp_server.py` e instrucciones en `docs/ai_system/agentes_externos.md`.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ai_system.mcp_server import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
