"""AIDOGUI MVP Workbench core — headless architecture kernel.

Layers: adapters (source -> IR) -> ir (single source of truth) ->
generator/templates (IR -> C) -> packager (bundle). No GUI dependencies here.
"""

__all__ = ["IR_VERSION"]

IR_VERSION = 1
