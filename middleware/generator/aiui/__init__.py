"""aiui — design-first LVGL MVP component toolchain.

The package is deliberately standard-library only so that an agent can run it
in a bare checkout (no pip install, no venv, no network) once the component is
cloned.  The fixed-format HTML prototype in :mod:`aiui.proto` is the design
source of truth; the generator projects it into C.
"""

__version__ = "0.3.0"

#: Version of the fixed-format prototype specification (HTML-PROTO).
PROTO_VERSION = 1

#: Version of the machine-readable IR produced by extraction.
IR_VERSION = 1

#: Version of the message contract (subjects / commands / events).
CONTRACT_VERSION = 2

#: Version of the simulator pipe protocol.
PIPE_VERSION = 2

#: Minimum Python interpreter.
PYTHON_MIN = (3, 10)


def version_string() -> str:
    return f"aiui {__version__} (proto {PROTO_VERSION}, ir {IR_VERSION}, contract {CONTRACT_VERSION})"
