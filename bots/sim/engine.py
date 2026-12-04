"""ctypes binding to the C++ engine (ADR-2): one code path for Windows (.dll) and Linux (.so).

Build first:  cmake -S engine -B engine/build && cmake --build engine/build -j
(Windows/MinGW: add -G "MinGW Makefiles"). Override the library path with SPICESIM_LIB.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_LIB_NAME = "spicesim.dll" if sys.platform == "win32" else "spicesim.so"


def lib_path() -> Path:
    env = os.environ.get("SPICESIM_LIB")
    return Path(env) if env else REPO / "engine" / "build" / _LIB_NAME


_lib: ctypes.CDLL | None = None


def lib() -> ctypes.CDLL:
    global _lib
    if _lib is None:
        p = lib_path()
        if not p.exists():
            raise FileNotFoundError(f"{p} not built — see the module docstring")
        _lib = ctypes.CDLL(str(p))
        _lib.spice_abi_version.restype = ctypes.c_int
        _lib.spice_policy_names.argtypes = [ctypes.c_char_p, ctypes.c_int]
        _lib.spice_policy_names.restype = ctypes.c_int
    return _lib


def _call_json(fn, cap: int = 1 << 16) -> dict:
    buf = ctypes.create_string_buffer(cap)
    rc = fn(buf, cap)
    if rc != 0:
        raise RuntimeError(f"engine call failed rc={rc}")
    return json.loads(buf.value.decode("utf-8"))


def abi_version() -> int:
    return lib().spice_abi_version()


def policy_names() -> list[str]:
    return _call_json(lib().spice_policy_names)["policies"]
