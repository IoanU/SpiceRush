"""ADR-2: the C++ engine loads and answers through ctypes on Windows and Linux."""

import pytest

from sim import engine


def test_engine_binding():
    if not engine.lib_path().exists():
        pytest.skip("C++ engine not built (cmake -S engine -B engine/build && cmake --build engine/build)")
    assert engine.abi_version() >= 2
    assert "fixed" in engine.policy_names()
