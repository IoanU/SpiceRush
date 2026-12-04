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
        if _lib.spice_abi_version() >= 2:
            for fn in (_lib.spice_run_one, _lib.spice_eval):
                fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
                fn.restype = ctypes.c_int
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


def _call_json_in(fn, payload: dict, cap: int = 1 << 20) -> dict:
    """Call ``fn(json_in, out, cap)``; grows the buffer on -3 (too small); raises on errors."""
    data = json.dumps(payload).encode("utf-8")
    while True:
        buf = ctypes.create_string_buffer(cap)
        rc = fn(data, buf, cap)
        if rc == -3:
            cap *= 4
            continue
        out = json.loads(buf.value.decode("utf-8")) if buf.value else {}
        if rc != 0:
            raise RuntimeError(f"engine call failed rc={rc}: {out.get('error', '')}")
        return out


def run_one(config: dict) -> dict:
    """One game in the C++ engine (ABI >= 2).

    config: ``{"map": "default" | {zones, stores, suppliers}, "settings": {...GameSettings fields,
    "auction": "SEQUENTIAL" | "ZONE_PARALLEL"}, "policies": ["fixed", {"name", "params"}, ...],
    "seed": int, "trace": bool}``. Returns the GameResult as a dict: game_seed, scores,
    stores_won, store_profit (by store index), store_ids, auction rows, ticks (if trace).
    """
    return _call_json_in(lib().spice_run_one, config)


def eval_kernel(request: dict) -> dict:
    """Call one engine kernel directly (parity tests): op = refund | allocate | shop |
    max_duration | default_map | batches (see engine/src/capi.cpp)."""
    return _call_json_in(lib().spice_eval, request)
