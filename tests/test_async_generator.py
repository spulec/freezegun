import asyncio
import contextlib
import datetime
import functools
import gc
import inspect
import sys
import time
from typing import Any, AsyncGenerator, AsyncIterator, Generator, List, Optional, Tuple, Union

import pytest

from freezegun import api, freeze_time
from freezegun.api import (
    FakeDatetime,
    FrozenDateTimeFactory,
    StepTickTimeFactory,
    TickingDateTimeFactory,
)


def test_async_generator_preserves_inspection_and_freezes_time() -> None:
    @freeze_time("2020-01-14 12:00:00")
    async def frozen_gen() -> AsyncIterator[datetime.datetime]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    assert inspect.isasyncgenfunction(frozen_gen)
    assert not inspect.iscoroutinefunction(frozen_gen)
    assert not inspect.isgeneratorfunction(frozen_gen)

    async def runner() -> List[datetime.datetime]:
        return [dt async for dt in frozen_gen()]

    results = asyncio.run(runner())
    assert results == [
        datetime.datetime(2020, 1, 14, 12, 0, 0),
        datetime.datetime(2020, 1, 14, 12, 0, 0),
    ]
    assert datetime.datetime.now() != datetime.datetime(2020, 1, 14, 12, 0, 0)
    assert not api.freeze_factories


def test_async_generator_asend_athrow_and_aclose() -> None:
    events: List[Tuple[str, Any]] = []

    @freeze_time("2021-05-01 08:30:00")
    async def interactive_gen() -> AsyncGenerator[Tuple[str, datetime.datetime], Any]:
        try:
            sent = yield ("first", datetime.datetime.now())
            events.append(("sent", sent))
            try:
                yield ("second", datetime.datetime.now())
            except ValueError as exc:
                events.append(("caught", (str(exc), datetime.datetime.now())))
                yield ("recovered", datetime.datetime.now())
        finally:
            events.append(("finally", datetime.datetime.now()))

    async def runner() -> None:
        ag = interactive_gen()
        # Unstarted async generator must not freeze time prematurely.
        assert not api.freeze_factories

        first = await ag.__anext__()
        assert first == ("first", datetime.datetime(2021, 5, 1, 8, 30, 0))

        second = await ag.asend("payload")
        assert second == ("second", datetime.datetime(2021, 5, 1, 8, 30, 0))

        recovered = await ag.athrow(ValueError("boom"))
        assert recovered == ("recovered", datetime.datetime(2021, 5, 1, 8, 30, 0))

        await ag.aclose()
        assert not api.freeze_factories

    asyncio.run(runner())
    assert events == [
        ("sent", "payload"),
        ("caught", ("boom", datetime.datetime(2021, 5, 1, 8, 30, 0))),
        ("finally", datetime.datetime(2021, 5, 1, 8, 30, 0)),
    ]
    assert not api.freeze_factories


def test_async_generator_athrow_causes_clean_stop_or_propagates() -> None:
    @freeze_time("2022-03-04")
    async def swallow_and_return() -> AsyncGenerator[datetime.datetime, None]:
        try:
            yield datetime.datetime.now()
        except KeyError:
            return

    @freeze_time("2022-03-04")
    async def propagate_error() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()

    async def runner() -> None:
        ag1 = swallow_and_return()
        assert await ag1.__anext__() == datetime.datetime(2022, 3, 4)
        with pytest.raises(StopAsyncIteration):
            await ag1.athrow(KeyError("handled"))
        assert not api.freeze_factories

        ag2 = propagate_error()
        assert await ag2.__anext__() == datetime.datetime(2022, 3, 4)
        err = RuntimeError("unhandled")
        with pytest.raises(RuntimeError, match="unhandled") as exc_info:
            await ag2.athrow(err)
        assert exc_info.value is err
        assert exc_info.value.__context__ is None
        assert not api.freeze_factories

        # Closing or misusing an unstarted async generator must not leak frozen time
        ag3 = propagate_error()
        await ag3.aclose()
        assert not api.freeze_factories

        ag4 = propagate_error()
        with pytest.raises(TypeError, match="can't send non-None"):
            await ag4.asend("bad")  # type: ignore[arg-type]
        await ag4.aclose()
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories


def test_async_generator_unfreezes_on_exception_and_bad_close() -> None:
    @freeze_time("2023-06-07")
    async def raises_before_yield() -> AsyncGenerator[datetime.datetime, None]:
        if True:
            raise ValueError("before-yield")
        yield datetime.datetime.now()  # pragma: no cover

    @freeze_time("2023-06-07")
    async def ignores_generator_exit() -> AsyncGenerator[datetime.datetime, None]:
        try:
            yield datetime.datetime.now()
        except GeneratorExit:
            yield datetime.datetime.now()

    @freeze_time("2023-06-07")
    async def raises_in_finally() -> AsyncGenerator[datetime.datetime, None]:
        try:
            yield datetime.datetime.now()
        finally:
            raise RuntimeError("cleanup-error")

    async def runner() -> None:
        with pytest.raises(ValueError, match="before-yield"):
            async for _ in raises_before_yield():
                pass
        assert not api.freeze_factories

        ag_ignore = ignores_generator_exit()
        assert await ag_ignore.__anext__() == datetime.datetime(2023, 6, 7)
        with pytest.raises(RuntimeError, match="ignored GeneratorExit"):
            await ag_ignore.aclose()
        with pytest.raises(StopAsyncIteration):
            await ag_ignore.__anext__()
        assert not api.freeze_factories

        ag_cleanup = raises_in_finally()
        assert await ag_cleanup.__anext__() == datetime.datetime(2023, 6, 7)
        with pytest.raises(RuntimeError, match="cleanup-error"):
            await ag_cleanup.aclose()
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories


def test_async_generator_as_arg_as_kwarg_and_func_param_name() -> None:
    @freeze_time("2020-01-14", as_arg=True)
    async def with_arg(
        frozen_time: Optional[
            Union[FrozenDateTimeFactory, TickingDateTimeFactory, StepTickTimeFactory]
        ] = None,
        func: str = "x",
    ) -> AsyncIterator[Tuple[str, datetime.datetime]]:
        assert frozen_time is not None
        yield (func, datetime.datetime.now())
        frozen_time.tick(datetime.timedelta(days=1))
        yield (func, datetime.datetime.now())

    @freeze_time("2020-01-14", as_kwarg="frozen_time")
    async def with_kwarg(
        func: str,
        frozen_time: Optional[
            Union[FrozenDateTimeFactory, TickingDateTimeFactory, StepTickTimeFactory]
        ] = None,
    ) -> AsyncIterator[Tuple[str, datetime.datetime]]:
        assert frozen_time is not None
        yield (func, datetime.datetime.now())
        frozen_time.move_to("2020-02-01")
        yield (func, datetime.datetime.now())

    @freeze_time("2020-01-14", as_arg=True, as_kwarg="frozen_time")
    async def with_both(
        *args: Any, **kwargs: Any
    ) -> AsyncIterator[datetime.datetime]:
        yield datetime.datetime.now()  # pragma: no cover

    async def runner() -> None:
        r1 = [item async for item in with_arg(func="ok")]
        assert r1 == [
            ("ok", datetime.datetime(2020, 1, 14)),
            ("ok", datetime.datetime(2020, 1, 15)),
        ]

        r2 = [item async for item in with_kwarg(func="kw")]
        assert r2 == [
            ("kw", datetime.datetime(2020, 1, 14)),
            ("kw", datetime.datetime(2020, 2, 1)),
        ]

        with pytest.raises(AssertionError, match="as_arg and as_kwarg"):
            async for _ in with_both():
                pass
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories


def test_async_generator_with_asynccontextmanager_and_real_asyncio() -> None:
    teardown_times: List[datetime.datetime] = []

    @contextlib.asynccontextmanager
    @freeze_time("2024-07-08 09:10:11", real_asyncio=True)
    async def frozen_cm() -> AsyncIterator[datetime.datetime]:
        try:
            yield datetime.datetime.now()
        finally:
            await asyncio.sleep(0.02)
            teardown_times.append(datetime.datetime.now())

    async def runner() -> None:
        before = time.time()
        async with frozen_cm() as entered:
            assert entered == datetime.datetime(2024, 7, 8, 9, 10, 11)
            await asyncio.sleep(0.02)
            assert datetime.datetime.now() == datetime.datetime(2024, 7, 8, 9, 10, 11)
        assert not api.freeze_factories
        assert time.time() - before >= 0.02

        with pytest.raises(ValueError, match="body-err"):
            async with frozen_cm():
                raise ValueError("body-err")
        assert not api.freeze_factories

    asyncio.run(runner())
    assert teardown_times == [
        datetime.datetime(2024, 7, 8, 9, 10, 11),
        datetime.datetime(2024, 7, 8, 9, 10, 11),
    ]


def test_async_generator_class_decorator_stacked_and_partial() -> None:
    @freeze_time("2022-10-01")
    class WithAsyncGen:
        async def stream(self) -> AsyncIterator[datetime.datetime]:
            yield datetime.datetime.now()

    @freeze_time("2020-01-01")
    @freeze_time("2021-02-03")
    async def stacked() -> AsyncIterator[datetime.datetime]:
        yield datetime.datetime.now()

    async def base_gen(prefix: str) -> AsyncIterator[Tuple[str, datetime.datetime]]:
        yield (prefix, datetime.datetime.now())

    wrapped_partial = freeze_time("2019-08-09")(functools.partial(base_gen, "p"))

    async def runner() -> None:
        obj = WithAsyncGen()
        assert inspect.isasyncgenfunction(WithAsyncGen.stream)
        assert [dt async for dt in obj.stream()] == [FakeDatetime(2022, 10, 1, 0, 0)]
        assert not api.freeze_factories

        assert inspect.isasyncgenfunction(stacked)
        assert [dt async for dt in stacked()] == [datetime.datetime(2021, 2, 3)]
        assert not api.freeze_factories

        assert inspect.isasyncgenfunction(wrapped_partial)
        assert [item async for item in wrapped_partial()] == [
            ("p", datetime.datetime(2019, 8, 9))
        ]
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories


def test_async_generator_break_cleans_up_on_loop_shutdown() -> None:
    @freeze_time("2025-01-02")
    async def infinite() -> AsyncIterator[datetime.datetime]:
        while True:
            yield datetime.datetime.now()

    async def runner() -> datetime.datetime:
        async for dt in infinite():
            return dt
        raise AssertionError("unreachable")  # pragma: no cover

    result = asyncio.run(runner())
    assert result == datetime.datetime(2025, 1, 2)
    # asyncio.run() calls shutdown_asyncgens(), closing the paused generator.
    assert not api.freeze_factories
    assert datetime.datetime.now() != datetime.datetime(2025, 1, 2)


def test_async_generator_stop_async_iteration_and_task_cancellation() -> None:
    cleanup_times: List[datetime.datetime] = []

    @freeze_time("2025-06-07")
    async def catches_stop_async_iter() -> AsyncGenerator[Tuple[str, datetime.datetime], None]:
        try:
            yield ("first", datetime.datetime.now())
        except StopAsyncIteration:
            yield ("caught", datetime.datetime.now())

    @freeze_time("2025-06-07")
    async def uncaught_stop_async_iter() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()

    @freeze_time("2025-06-07", real_asyncio=True)
    async def slow_gen(started: asyncio.Event) -> AsyncIterator[datetime.datetime]:
        try:
            started.set()
            await asyncio.sleep(10)
            yield datetime.datetime.now()  # pragma: no cover
        finally:
            cleanup_times.append(datetime.datetime.now())

    async def runner() -> None:
        ag1 = catches_stop_async_iter()
        assert await ag1.__anext__() == ("first", datetime.datetime(2025, 6, 7))
        assert await ag1.athrow(StopAsyncIteration()) == (
            "caught",
            datetime.datetime(2025, 6, 7),
        )
        with pytest.raises(StopAsyncIteration):
            await ag1.__anext__()
        assert not api.freeze_factories

        ag2 = uncaught_stop_async_iter()
        assert await ag2.__anext__() == datetime.datetime(2025, 6, 7)
        with pytest.raises(RuntimeError, match="StopAsyncIteration"):
            await ag2.athrow(StopAsyncIteration())
        assert not api.freeze_factories

        started = asyncio.Event()

        async def consumer() -> None:
            async for _ in slow_gen(started):
                pass  # pragma: no cover

        task = asyncio.create_task(consumer())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not api.freeze_factories

    asyncio.run(runner())
    assert cleanup_times == [datetime.datetime(2025, 6, 7)]
    assert not api.freeze_factories


def test_async_generator_pytest_fixture_on_decorated_class() -> None:
    @freeze_time("2022-10-01")
    class ClassWithAsyncFixture:
        @pytest.fixture
        async def async_yield_ff(self) -> AsyncIterator[datetime.datetime]:
            yield datetime.datetime.now()

    fixture_def: Any = ClassWithAsyncFixture.async_yield_ff
    wrapped = getattr(fixture_def, "_fixture_function", None)
    if wrapped is None:  # pragma: no cover
        wrapped = fixture_def.__pytest_wrapped__.obj

    assert inspect.isasyncgenfunction(wrapped)

    async def runner() -> List[datetime.datetime]:
        return [dt async for dt in wrapped(ClassWithAsyncFixture())]

    assert asyncio.run(runner()) == [FakeDatetime(2022, 10, 1, 0, 0)]
    assert not api.freeze_factories


def test_async_generator_non_lifo_interleaving() -> None:
    real_time_fn = time.time
    real_datetime_cls = datetime.datetime

    async def ticks() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    gen_a = freeze_time("2001-01-01")(ticks)
    gen_b = freeze_time("2002-01-01")(ticks)

    async def runner() -> None:
        a = gen_a()
        b = gen_b()
        assert await a.__anext__() == datetime.datetime(2001, 1, 1)
        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        await a.aclose()
        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        await b.aclose()

    asyncio.run(runner())
    assert not api.freeze_factories
    assert not api.tz_offsets
    assert not api.ignore_lists
    assert not api.tick_flags
    assert time.time is real_time_fn
    assert datetime.datetime is real_datetime_cls
    assert datetime.datetime.now() != datetime.datetime(2001, 1, 1)
    assert datetime.datetime.now() != datetime.datetime(2002, 1, 1)

    # Re-entrant same-instance freeze_time and unstarted stop()
    reentrant = freeze_time("2003-03-03")
    with reentrant:
        with reentrant:
            assert datetime.datetime.now() == datetime.datetime(2003, 3, 3)
        assert datetime.datetime.now() == datetime.datetime(2003, 3, 3)
    assert not api.freeze_factories
    with pytest.raises(IndexError):
        reentrant.stop()


def test_async_generator_shutdown_asyncgens_no_concurrent_aclose() -> None:
    for _ in range(5):
        cleanup_times: List[datetime.datetime] = []
        loop_errors: List[Any] = []
        nested_tracked: List[bool] = []

        async def user_nested() -> AsyncGenerator[int, None]:
            yield 1

        @freeze_time("2024-04-05", real_asyncio=True)
        async def gen_with_async_cleanup() -> AsyncGenerator[datetime.datetime, None]:
            inner = user_nested()
            assert await inner.__anext__() == 1
            loop = asyncio.get_running_loop()
            tracked = getattr(loop, "_asyncgens", None)
            if tracked is not None:
                nested_tracked.append(inner in tracked)
            await inner.aclose()
            await asyncio.sleep(0)
            try:
                yield datetime.datetime.now()
            finally:
                await asyncio.sleep(0)
                cleanup_times.append(datetime.datetime.now())

        async def runner_single() -> Any:
            loop = asyncio.get_running_loop()
            loop.set_exception_handler(lambda _loop, ctx: loop_errors.append(ctx))
            g1 = gen_with_async_cleanup()
            assert await g1.__anext__() == datetime.datetime(2024, 4, 5)
            tracked = getattr(loop, "_asyncgens", None)
            if tracked is not None:
                wrapped_tracked = [
                    g
                    for g in tracked
                    if g is g1
                    or getattr(g, "__name__", None) == "gen_with_async_cleanup"
                ]
                assert g1 in tracked
                assert len(wrapped_tracked) == 1
            return g1

        held_single = asyncio.run(runner_single())
        assert held_single is not None
        assert loop_errors == []
        assert nested_tracked == [True]
        assert cleanup_times == [datetime.datetime(2024, 4, 5)]
        assert not api.freeze_factories

        # Also verify two unclosed generators shut down concurrently without errors.
        cleanup_times.clear()

        @freeze_time("2025-05-06", real_asyncio=True)
        async def second_unclosed() -> AsyncGenerator[datetime.datetime, None]:
            try:
                yield datetime.datetime.now()
            finally:
                await asyncio.sleep(0)
                cleanup_times.append(datetime.datetime.now())

        async def runner_two() -> Tuple[Any, Any]:
            loop = asyncio.get_running_loop()
            loop.set_exception_handler(lambda _loop, ctx: loop_errors.append(ctx))
            g1 = gen_with_async_cleanup()
            g2 = second_unclosed()
            assert await g1.__anext__() == datetime.datetime(2024, 4, 5)
            assert await g2.__anext__() == datetime.datetime(2025, 5, 6)
            return g1, g2

        held_two = asyncio.run(runner_two())
        assert held_two is not None
        assert loop_errors == []
        assert len(cleanup_times) == 2
        assert set(cleanup_times) <= {
            datetime.datetime(2024, 4, 5),
            datetime.datetime(2025, 5, 6),
        }
        assert not api.freeze_factories


def test_async_generator_athrow_generator_exit_protocol() -> None:
    @freeze_time("2024-08-09")
    async def uncaught_exit() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()

    @freeze_time("2024-08-09")
    async def catch_and_return() -> AsyncGenerator[datetime.datetime, None]:
        try:
            yield datetime.datetime.now()
        except GeneratorExit:
            return

    @freeze_time("2024-08-09")
    async def catch_and_yield() -> AsyncGenerator[Tuple[str, datetime.datetime], None]:
        try:
            yield ("first", datetime.datetime.now())
        except GeneratorExit:
            yield ("recovered", datetime.datetime.now())

    async def runner() -> None:
        g1 = uncaught_exit()
        assert await g1.__anext__() == datetime.datetime(2024, 8, 9)
        with pytest.raises(GeneratorExit):
            await g1.athrow(GeneratorExit())
        assert not api.freeze_factories

        g2 = catch_and_return()
        assert await g2.__anext__() == datetime.datetime(2024, 8, 9)
        with pytest.raises(StopAsyncIteration):
            await g2.athrow(GeneratorExit())
        assert not api.freeze_factories

        g3 = catch_and_yield()
        assert await g3.__anext__() == ("first", datetime.datetime(2024, 8, 9))
        assert await g3.athrow(GeneratorExit()) == (
            "recovered",
            datetime.datetime(2024, 8, 9),
        )
        with pytest.raises(StopAsyncIteration):
            await g3.__anext__()
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories


def test_async_generator_same_instance_interleaving() -> None:
    async def ticks() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    one = freeze_time("2001-01-01")(ticks)
    two = freeze_time("2002-01-01")(ticks)

    async def runner() -> None:
        a = one()
        b = two()
        c = one()
        assert await a.__anext__() == datetime.datetime(2001, 1, 1)
        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        assert await c.__anext__() == datetime.datetime(2001, 1, 1)

        await a.aclose()
        assert await c.__anext__() == datetime.datetime(2001, 1, 1)
        await c.aclose()
        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        await b.aclose()

    asyncio.run(runner())
    assert not api.freeze_factories

    def sync_ticks() -> Generator[datetime.datetime, None, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    sync_one = freeze_time("2001-01-01")(sync_ticks)
    sync_two = freeze_time("2002-01-01")(sync_ticks)
    sa = sync_one()
    sb = sync_two()
    sc = sync_one()
    assert next(sa) == datetime.datetime(2001, 1, 1)
    assert next(sb) == datetime.datetime(2002, 1, 1)
    assert next(sc) == datetime.datetime(2001, 1, 1)
    sa.close()
    assert next(sc) == datetime.datetime(2001, 1, 1)
    sc.close()
    assert next(sb) == datetime.datetime(2002, 1, 1)
    sb.close()
    assert not api.freeze_factories


def test_async_generator_failed_aclose_gc_restores_time() -> None:
    real_time_fn = time.time
    real_datetime_cls = datetime.datetime

    @freeze_time("2000-01-01")
    async def bad() -> AsyncGenerator[int, None]:
        try:
            yield 1
        except GeneratorExit:
            yield 2
        finally:
            await asyncio.sleep(0)

    async def runner() -> Any:
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _loop, _ctx: None)
        g = bad()
        assert await g.__anext__() == 1
        with pytest.raises(RuntimeError, match="ignored GeneratorExit"):
            await g.aclose()
        return g

    prev_unraisable = sys.unraisablehook
    unraisable: List[Any] = []
    sys.unraisablehook = lambda args: unraisable.append(type(args.exc_value))
    try:
        held = asyncio.run(runner())
        del held
        gc.collect()
    finally:
        sys.unraisablehook = prev_unraisable

    assert not api.freeze_factories
    assert time.time is real_time_fn
    assert datetime.datetime is real_datetime_cls
    assert datetime.datetime.now().year != 2000


def test_async_generator_inner_real_asyncio_does_not_stall() -> None:
    async def ticks() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    gen_a = freeze_time("2001-01-01")(ticks)
    gen_b = freeze_time("2002-01-01", real_asyncio=True)(ticks)
    gen_c = freeze_time("2003-01-01", real_asyncio=True)(ticks)

    async def runner() -> None:
        loop_cls = type(asyncio.get_running_loop())
        orig_loop_time = loop_cls.time

        a = gen_a()
        b = gen_b()
        c = gen_c()
        assert await a.__anext__() == datetime.datetime(2001, 1, 1)
        assert loop_cls.time is orig_loop_time

        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        assert loop_cls.time is not orig_loop_time

        assert await c.__anext__() == datetime.datetime(2003, 1, 1)
        await a.aclose()
        await c.aclose()
        # b (real_asyncio=True) is still active, so asyncio.sleep must not stall.
        await asyncio.wait_for(asyncio.sleep(0.05), timeout=1.0)
        assert await b.__anext__() == datetime.datetime(2002, 1, 1)
        await b.aclose()
        assert loop_cls.time is orig_loop_time

        # Restores loop.time when inner real_asyncio=True stops while outer real_asyncio=False remains.
        outer = gen_a()
        inner = gen_b()
        assert await outer.__anext__() == datetime.datetime(2001, 1, 1)
        assert await inner.__anext__() == datetime.datetime(2002, 1, 1)
        assert loop_cls.time is not orig_loop_time
        await inner.aclose()
        assert loop_cls.time is orig_loop_time
        await outer.aclose()
        assert loop_cls.time is orig_loop_time

    asyncio.run(runner())
    assert not api.freeze_factories


def test_shared_freezer_disjoint_ownership() -> None:
    f = freeze_time("2001-01-01")

    @f
    async def async_ticks() -> AsyncGenerator[datetime.datetime, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    @f
    def sync_ticks() -> Generator[datetime.datetime, None, None]:
        yield datetime.datetime.now()
        yield datetime.datetime.now()

    @f
    async def coro_returning_started_gen() -> AsyncGenerator[datetime.datetime, None]:
        g = async_ticks()
        assert await g.__anext__() == datetime.datetime(2001, 1, 1)
        return g

    @f
    class Foo:
        async def async_stream(self) -> AsyncGenerator[datetime.datetime, None]:
            yield datetime.datetime.now()
            yield datetime.datetime.now()

        def sync_stream(self) -> Generator[datetime.datetime, None, None]:
            yield datetime.datetime.now()
            yield datetime.datetime.now()

        def start_sync_stream(self) -> Generator[datetime.datetime, None, None]:
            g = self.sync_stream()
            assert next(g) == datetime.datetime(2001, 1, 1)
            return g

        async def start_async_stream(self) -> AsyncGenerator[datetime.datetime, None]:
            g = self.async_stream()
            assert await g.__anext__() == datetime.datetime(2001, 1, 1)
            return g

    async def runner() -> None:
        # 1. Context manager `with f:` + `@f` async generator
        with f:
            g1 = async_ticks()
            assert await g1.__anext__() == datetime.datetime(2001, 1, 1)
        assert await g1.__anext__() == datetime.datetime(2001, 1, 1)
        await g1.aclose()
        assert not api.freeze_factories

        # 2. Context manager `with f:` + `@f` sync generator
        with f:
            sg1 = sync_ticks()
            assert next(sg1) == datetime.datetime(2001, 1, 1)
        assert next(sg1) == datetime.datetime(2001, 1, 1)
        sg1.close()
        assert not api.freeze_factories

        # 3. Decorated class methods returning started sync & async generators
        foo = Foo()
        sg2 = foo.start_sync_stream()
        assert next(sg2) == datetime.datetime(2001, 1, 1)
        sg2.close()
        assert not api.freeze_factories

        g2 = await foo.start_async_stream()
        assert await g2.__anext__() == datetime.datetime(2001, 1, 1)
        await g2.aclose()
        assert not api.freeze_factories

        # 4. Manual f.start()/f.stop() + `@f` async generator
        f.start()
        g3 = async_ticks()
        assert await g3.__anext__() == datetime.datetime(2001, 1, 1)
        f.stop()
        assert await g3.__anext__() == datetime.datetime(2001, 1, 1)
        await g3.aclose()
        assert not api.freeze_factories

        # 5. `@f` coroutine returning a started `@f` async generator
        g4 = await coro_returning_started_gen()
        assert await g4.__anext__() == datetime.datetime(2001, 1, 1)
        await g4.aclose()
        assert not api.freeze_factories

    asyncio.run(runner())
    assert not api.freeze_factories
