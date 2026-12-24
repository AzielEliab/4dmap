"""4DMap Workbench 2.0 presentation engine (4DM-WORKBENCH-2.0).

Additive UI contract. Does not rewrite receipts, invent coordinates, or
open a second execution door. Author: Aziel Eliab only.
"""

from .catalog import (
    UI_OPS,
    dispatch_ui,
    ui_catalog,
    ui_export,
    ui_load,
    ui_query,
    ui_registry,
    ui_save,
)
from .spec import SPEC, WORKSPACE_SCHEMA

__all__ = [
    "SPEC",
    "WORKSPACE_SCHEMA",
    "ui_catalog",
    "ui_export",
    "ui_load",
    "ui_query",
    "ui_registry",
    "ui_save",
    "dispatch_ui",
    "UI_OPS",
]
