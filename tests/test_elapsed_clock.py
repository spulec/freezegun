import datetime
import time
from typing import cast

import pytest

from freezegun import api, freeze_time


@pytest.mark.parametrize(
    ("clock", "second"),
    [("monotonic", 1), ("monotonic_ns", 10**9),
     ("perf_counter", 1), ("perf_counter_ns", 10**9)],
)
def test_rewind_does_not_delay_timers(clock: str, second: int) -> None:
    def read() -> float:
        return cast(float, getattr(time, clock)())

    with freeze_time("2026-01-01", monotonic=True) as frozen:
        started = read()
        frozen.tick(3)
        frozen.move_to("2001-01-01")
        assert datetime.date.today() == datetime.date(2001, 1, 1)
        assert read() - started == 3 * second
        frozen.tick(-100)
        assert datetime.date.today() == datetime.date(2000, 12, 31)
        assert read() - started == 3 * second
        frozen.tick(2)
        assert read() - started == 5 * second

    with freeze_time("1999-01-01", monotonic=True):
        assert read() - started == 5 * second


def test_nested_freeze_changes_wall_date_without_resetting_elapsed() -> None:
    with freeze_time("2026-01-01", monotonic=True) as outer:
        start = time.monotonic_ns()
        outer.tick(2)
        with freeze_time("1999-01-01") as inner:
            assert datetime.date.today() == datetime.date(1999, 1, 1)
            assert time.monotonic_ns() - start == 2 * 10**9
            inner.tick(3)
        assert datetime.datetime.now() == datetime.datetime(2026, 1, 1, 0, 0, 2)
        assert time.monotonic_ns() - start == 5 * 10**9
        outer.tick()
        assert time.monotonic_ns() - start == 6 * 10**9



def test_tick_on_suspended_outer_freeze_only_changes_its_wall_time() -> None:
    with freeze_time("2026-01-01", monotonic=True) as outer:
        with freeze_time("1999-01-01"):
            started = time.monotonic_ns()
            outer.tick(3)
            assert datetime.datetime.now() == datetime.datetime(1999, 1, 1)
            assert time.monotonic_ns() == started

        assert datetime.datetime.now() == datetime.datetime(2026, 1, 1, 0, 0, 3)
        assert time.monotonic_ns() == started
        outer.tick(2)
        assert time.monotonic_ns() - started == 2 * 10**9


def test_auto_tick_applies_once_per_read() -> None:
    with freeze_time("2026-01-01", monotonic=True, auto_tick_seconds=0.25) as clock:
        start = time.monotonic_ns()
        assert datetime.datetime.now().microsecond == 250000
        assert time.perf_counter_ns() - start == 500000000
        clock.move_to("2001-01-01")
        assert time.monotonic_ns() - start == 750000000


def test_real_ticking_uses_elapsed_not_wall_time(monkeypatch: pytest.MonkeyPatch) -> None:
    actual = 0

    def real_elapsed_ns() -> int:
        return actual

    monkeypatch.setattr(api, "real_monotonic_ns", real_elapsed_ns)
    with freeze_time("2026-01-01", monotonic=True, tick=True) as clock:
        start = time.monotonic_ns()
        actual += 5 * 10**9
        clock.move_to("1999-01-01")
        assert time.monotonic_ns() - start == 5 * 10**9
        with freeze_time("2077-01-01"):
            actual += 12 * 10**9
            assert time.monotonic_ns() - start == 5 * 10**9
        actual += 1 * 10**9
        assert time.monotonic_ns() - start == 6 * 10**9


def test_clock_setting_cannot_change_in_middle_of_legacy_freeze() -> None:
    with freeze_time("2026-01-01"):
        with pytest.raises(ValueError, match="outermost"):
            with freeze_time("2011-01-01", monotonic=True):
                pass
        assert datetime.date.today() == datetime.date(2026, 1, 1)


def test_factory_inputs_keep_elapsed_mode() -> None:
    def target() -> datetime.date:
        return datetime.date(2026, 1, 1)

    dates = (date for date in [datetime.datetime(2026, 1, 1)])
    for source in (target, dates):
        with freeze_time(source, monotonic=True) as clock:
            started = time.monotonic_ns()
            clock.move_to("2011-01-01")
            clock.tick(1)
            assert time.monotonic_ns() - started == 10**9
