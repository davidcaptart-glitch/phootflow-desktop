"""Specialized Workspaces de PhootFlow: especializaciones sobre los entornos (sin motores propios).

Ver workspaces/registry.py y docs/tattoo_studio_arquitectura.md §2.
"""
from workspaces.registry import Access, Workspace, access, all_workspaces, get, load_builtin, register

__all__ = ["Access", "Workspace", "access", "all_workspaces", "get", "load_builtin", "register"]
