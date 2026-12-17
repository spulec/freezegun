"""Public freeze state, including nested contexts and exception unwinding."""

import pytest

import freezegun


def test_active_freeze_state_through_nested_contexts():
    assert freezegun.is_time_frozen() is False
    with freezegun.freeze_time("2020-01-01"):
        assert freezegun.is_time_frozen() is True
        with freezegun.freeze_time("2021-01-01"):
            assert freezegun.is_time_frozen() is True
        assert freezegun.is_time_frozen() is True
    assert freezegun.is_time_frozen() is False


def test_active_freeze_state_with_explicit_start_stop():
    freezer = freezegun.freeze_time("2020-01-01")
    assert freezegun.is_time_frozen() is False
    freezer.start()
    try:
        assert freezegun.is_time_frozen() is True
    finally:
        freezer.stop()
    assert freezegun.is_time_frozen() is False


def test_active_freeze_state_unwinds_after_exception():
    with pytest.raises(RuntimeError, match="expected"):
        with freezegun.freeze_time("2020-01-01", auto_tick_seconds=1, real_asyncio=True):
            assert freezegun.is_time_frozen() is True
            raise RuntimeError("expected")
    assert freezegun.is_time_frozen() is False
