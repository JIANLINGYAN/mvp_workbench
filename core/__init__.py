"""AIDOGUI middleware workbench: headless visual verification.

Only the parts that do not depend on a UI designer live here:

* ``core.vision``  pixel-exact PNG compare + HTML reference rendering
* ``core.cli``     command line wrapper (JSON in / JSON out)

The UI/app side is the ``middleware/`` SDK plus ``examples/``; the SDL
simulator is built from ``engine/``.
"""

__all__ = ["vision"]

__version__ = "0.2.0"
