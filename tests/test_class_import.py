import time
import sys
from .fake_module import (
    fake_date_function,
    fake_datetime_function,
    fake_gmtime_function,
    fake_localtime_function,
    fake_strftime_function,
    fake_time_function,
)
from . import fake_module
from freezegun import freeze_time
from freezegun.api import (
    FakeDatetime,
    FakeDate,
    fake_time,
    fake_localtime,
    fake_gmtime,
    fake_strftime,
)
import datetime


@freeze_time("2012-01-14")
def test_import_datetime_works() -> None:
    assert fake_datetime_function().day == 14


@freeze_time("2012-01-14")
def test_import_date_works() -> None:
    assert fake_date_function().day == 14


@freeze_time("2012-01-14")
def test_import_time() -> None:
    local_time = datetime.datetime(2012, 1, 14)
    utc_time = local_time - datetime.timedelta(seconds=time.timezone)
    expected_timestamp = time.mktime(utc_time.timetuple())
    assert fake_time_function() == expected_timestamp


def test_start_and_stop_works() -> None:
    freezer = freeze_time("2012-01-14")

    result = fake_datetime_function()
    assert result.__class__ == datetime.datetime
    assert result.__class__ != FakeDatetime

    freezer.start()
    assert fake_datetime_function().day == 14
    assert isinstance(fake_datetime_function(), datetime.datetime)
    assert isinstance(fake_datetime_function(), FakeDatetime)

    freezer.stop()
    result = fake_datetime_function()
    assert result.__class__ == datetime.datetime
    assert result.__class__ != FakeDatetime


def test_isinstance_works() -> None:
    date = datetime.date.today()
    now = datetime.datetime.now()

    freezer = freeze_time('2011-01-01')
    freezer.start()
    assert isinstance(date, datetime.date)
    assert not isinstance(date, datetime.datetime)
    assert isinstance(now, datetime.datetime)
    assert isinstance(now, datetime.date)
    freezer.stop()


def test_issubclass_works() -> None:
    real_date = datetime.date
    real_datetime = datetime.datetime

    freezer = freeze_time('2011-01-01')
    freezer.start()
    assert issubclass(real_date, datetime.date)
    assert issubclass(real_datetime, datetime.datetime)
    freezer.stop()


def test_fake_uses_real_when_ignored() -> None:
    real_time_before = time.time()
    with freeze_time('2012-01-14', ignore=['tests.fake_module']):
        real_time = fake_time_function()
    real_time_after = time.time()
    assert real_time_before <= real_time <= real_time_after


def test_ignore_honors_datetime_now_and_utcnow() -> None:
    """Regression for https://github.com/spulec/freezegun/issues/331

    Libraries like botocore call ``datetime.datetime.utcnow()`` via
    ``import datetime``. Ignore must apply to FakeDatetime.now / utcnow,
    not only to time.* fakes or rewritten ``from datetime import …`` aliases.
    """
    from . import import_datetime_module

    frozen = datetime.datetime(2012, 1, 14)
    before = datetime.datetime.now()
    before_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    before_date = datetime.date.today()

    with freeze_time(frozen, ignore=['tests.import_datetime_module']):
        ignored_now = import_datetime_module.get_now()
        ignored_utcnow = import_datetime_module.get_utcnow()
        ignored_today = import_datetime_module.get_today()
        ignored_datetime_today = import_datetime_module.get_datetime_today()

        assert datetime.datetime.now() == frozen
        assert datetime.datetime.utcnow() == frozen
        assert datetime.date.today() == frozen.date()

        assert ignored_now != frozen
        assert ignored_utcnow != frozen
        assert ignored_today != frozen.date()
        assert ignored_datetime_today != frozen

    after = datetime.datetime.now()
    after_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    after_date = datetime.date.today()
    assert before <= ignored_now <= after
    assert before_utc <= ignored_utcnow <= after_utc
    assert before_date <= ignored_today <= after_date
    assert before <= ignored_datetime_today <= after


def test_import_datetime_module_is_frozen_without_ignore() -> None:
    from . import import_datetime_module

    frozen = datetime.datetime(2012, 1, 14)
    with freeze_time(frozen):
        assert import_datetime_module.get_now() == frozen
        assert import_datetime_module.get_utcnow() == frozen
        assert import_datetime_module.get_today() == frozen.date()
        assert import_datetime_module.get_datetime_today() == frozen


def test_ignore_honors_fromtimestamp_and_timestamp() -> None:
    """Parity with https://github.com/spulec/freezegun/pull/391

    Under a large tz_offset (unlikely to match the host TZ), ignored callers
    should use real local timezone conversion rather than freezegun's fake offset.
    """
    from . import import_datetime_module

    epoch = 1_579_602_312.0  # fixed instant for stable assertions
    real_from_ts = datetime.datetime.fromtimestamp(epoch)
    # +14h is outside normal civil offsets for most hosts, so frozen != real reliably
    tz_offset_hours = 14

    with freeze_time('2012-01-14', tz_offset=tz_offset_hours, ignore=['tests.import_datetime_module']):
        ignored_from_ts = import_datetime_module.get_fromtimestamp(epoch)
        frozen_from_ts = datetime.datetime.fromtimestamp(epoch)

        assert ignored_from_ts == real_from_ts
        assert frozen_from_ts != real_from_ts

        # .timestamp() from an ignored caller should round-trip with real local offset
        ignored_ts = import_datetime_module.get_timestamp(ignored_from_ts)
        assert abs(ignored_ts - epoch) < 1e-6


def test_fromtimestamp_uses_freezegun_offset_without_ignore() -> None:
    from . import import_datetime_module

    epoch = 1_579_602_312.0
    real_from_ts = datetime.datetime.fromtimestamp(epoch)

    with freeze_time('2012-01-14', tz_offset=14):
        assert import_datetime_module.get_fromtimestamp(epoch) != real_from_ts
        assert datetime.datetime.fromtimestamp(epoch) != real_from_ts


def test_can_ignore_email_module() -> None:
    from email.utils import formatdate
    with freeze_time('2012-01-14'):
        faked_date_str = formatdate()

    before_date_str = formatdate()
    with freeze_time('2012-01-14', ignore=['email']):
        date_str = formatdate()

    after_date_str = formatdate()
    assert date_str != faked_date_str
    assert before_date_str <= date_str <= after_date_str


@freeze_time('2011-01-01')
def test_avoid_replacing_equal_to_anything() -> None:
    assert fake_module.equal_to_anything.description == 'This is the equal_to_anything object'


@freeze_time("2012-01-14 12:00:00")
def test_import_localtime() -> None:
    struct = fake_localtime_function()
    assert struct.tm_year == 2012
    assert struct.tm_mon == 1
    assert struct.tm_mday >= 13  # eg. GMT+14
    assert struct.tm_mday <= 15  # eg. GMT-14


@freeze_time("2012-01-14 12:00:00")
def test_fake_gmtime_function() -> None:
    struct = fake_gmtime_function()
    assert struct.tm_year == 2012
    assert struct.tm_mon == 1
    assert struct.tm_mday == 14


@freeze_time("2012-01-14")
def test_fake_strftime_function() -> None:
    assert fake_strftime_function() == '2012'


def test_import_after_start() -> None:
    with freeze_time('2012-01-14'):
        assert 'tests.another_module' not in sys.modules.keys()
        from tests import another_module

        # Reals
        assert another_module.get_datetime() is datetime.datetime
        assert another_module.get_datetime() is FakeDatetime
        assert another_module.get_date() is datetime.date
        assert another_module.get_date() is FakeDate
        assert another_module.get_time() is time.time
        assert another_module.get_time() is fake_time
        assert another_module.get_localtime() is time.localtime
        assert another_module.get_localtime() is fake_localtime
        assert another_module.get_gmtime() is time.gmtime
        assert another_module.get_gmtime() is fake_gmtime
        assert another_module.get_strftime() is time.strftime
        assert another_module.get_strftime() is fake_strftime

        # Fakes
        assert another_module.get_fake_datetime() is FakeDatetime
        assert another_module.get_fake_date() is FakeDate
        assert another_module.get_fake_time() is fake_time
        assert another_module.get_fake_localtime() is fake_localtime
        assert another_module.get_fake_gmtime() is fake_gmtime
        assert another_module.get_fake_strftime() is fake_strftime

    # Reals
    assert another_module.get_datetime() is datetime.datetime
    assert not another_module.get_datetime() is FakeDatetime
    assert another_module.get_date() is datetime.date
    assert not another_module.get_date() is FakeDate
    assert another_module.get_time() is time.time
    assert not another_module.get_time() is fake_time
    assert another_module.get_localtime() is time.localtime
    assert not another_module.get_localtime() is fake_localtime
    assert another_module.get_gmtime() is time.gmtime
    assert not another_module.get_gmtime() is fake_gmtime
    assert another_module.get_strftime() is time.strftime
    assert not another_module.get_strftime() is fake_strftime

    # Fakes
    assert another_module.get_fake_datetime() is FakeDatetime
    assert another_module.get_fake_date() is FakeDate
    assert another_module.get_fake_time() is fake_time
    assert another_module.get_fake_localtime() is fake_localtime
    assert another_module.get_fake_gmtime() is fake_gmtime
    assert another_module.get_fake_strftime() is fake_strftime
    del sys.modules['tests.another_module']

def test_none_as_initial() -> None:
    with freeze_time() as ft:
        ft.move_to('2012-01-14')
        assert fake_strftime_function() == '2012'
