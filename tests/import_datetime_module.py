"""
Helper that uses ``import datetime`` then ``datetime.datetime.now()`` /
``utcnow()``, matching botocore and other libs (freezegun issue #331).

Modules that do ``from datetime import datetime`` can keep a pre-freeze
alias when ignored; this style always goes through the patched
``datetime.datetime`` class, so ignore only works if FakeDatetime.now /
utcnow (and related methods) consult ``_should_use_real_time()``.
"""
import datetime


def get_now() -> datetime.datetime:
    return datetime.datetime.now()


def get_utcnow() -> datetime.datetime:
    return datetime.datetime.utcnow()


def get_today() -> datetime.date:
    return datetime.date.today()


def get_datetime_today() -> datetime.datetime:
    return datetime.datetime.today()


def get_fromtimestamp(t: float) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(t)


def get_timestamp(dt: datetime.datetime) -> float:
    return dt.timestamp()
